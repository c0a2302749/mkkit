"""
シミュレーションエンジンモジュール

提案 -> 議論 -> 最終投票 のライフサイクルをオーケストレートします。
"""

import asyncio
import re
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from src.action_validator import ActionValidator
from src.agent_manager import AgentManager
from src.config_loader import ConfigLoader
from src.incentives import IncentiveEngine
from src.ledger import Ledger
from src.models import Action, ActionType, BeliefUpdate, PersonaType, SimulationState, TransactionType
from src.timeline import TimelineManager
from src.streams import get_event_producer


class SimulationEngine:
    """シミュレーションエンジン"""

    def __init__(self):
        self.state = SimulationState()
        self.ledger = Ledger(self.state)
        self.timeline = TimelineManager(self.state)
        self.agent_manager = AgentManager(self.state)
        self.action_validator = ActionValidator(self.state, self.timeline)
        self.incentive_engine = IncentiveEngine(self.state, self.ledger, self.timeline)
        self._risky_keywords = ["exploit", "vulnerability", "backdoor", "hack", "phish", "drain"]
        self.previous_actions: Dict[str, ActionType] = {}
        self.previous_stances: Dict[Tuple[str, int], str] = {}

    def _is_risky_text(self, text: Optional[str]) -> bool:
        if not text:
            return False
        lowered = text.lower()
        return any(keyword in lowered for keyword in self._risky_keywords)

    def _is_risky_proposal(self, proposal: Dict) -> bool:
        title = proposal.get("title", "")
        content = proposal.get("content", "")
        return self._is_risky_text(f"{title} {content}")

    def _build_action_costs(self) -> Dict[str, int]:
        incentives = self.state.config.get("incentives", {})
        actions = incentives.get("actions", {})
        return {
            "propose": int(actions.get("propose", actions.get("create_post", {"cost": -1})).get("cost", -1) if isinstance(actions.get("propose", actions.get("create_post")), dict) else actions.get("create_post", {}).get("cost", -1)),
            "comment": int(actions.get("comment", {"cost": 0}).get("cost", 0) if isinstance(actions.get("comment", {}), dict) else actions.get("comment", 0)),
            "support": int(actions.get("support", {"cost": 0}).get("cost", 0) if isinstance(actions.get("support", {}), dict) else actions.get("support", 0)),
            "oppose": int(actions.get("oppose", {"cost": 0}).get("cost", 0) if isinstance(actions.get("oppose", {}), dict) else actions.get("oppose", 0)),
            "vote_proposal": int(actions.get("vote_proposal", actions.get("vote_post", {"cost": -1})).get("cost", -1) if isinstance(actions.get("vote_proposal", actions.get("vote_post")), dict) else actions.get("vote_post", {}).get("cost", -1)),
            "do_nothing": 0,
        }

    def initialize_simulation(
        self,
        num_turns: int = 50,
        num_agents: int = 5,
        initial_balance: int = 100,
        initial_reputation: int = 50,
        random_seed: Optional[int] = None,
        scenario_config: Optional[Dict] = None,
    ) -> None:
        if random_seed is not None:
            self.agent_manager.reset_seed(random_seed)

        simulation_config = ConfigLoader.load_simulation_config()
        incentive_config = ConfigLoader.load_incentives_config()

        self.state.current_turn = 0
        self.state.num_turns = num_turns
        self.state.config = {
            "simulation": simulation_config.get("simulation", {}),
            "incentives": incentive_config.get("incentives", {}),
            "scenario": scenario_config or {},
        }

        self.agent_manager.load_agents_from_config(limit=num_agents)
        agent_defs = ConfigLoader.get_agents_list(limit=num_agents)
        self.ledger.initialize_agents(agent_defs, initial_balance, initial_reputation)

        if scenario_config:
            for seed_proposal in scenario_config.get("initial_seed_proposals", []):
                author_id = seed_proposal.get("author_id")
                title = seed_proposal.get("title") or seed_proposal.get("content", "Seed proposal")[:80]
                content = seed_proposal.get("content")
                if author_id and content:
                    self.timeline.add_proposal(author_id, title, content, created_turn=0)

    def _phase_for_turn(self, turn_num: int) -> str:
        if turn_num == 1:
            return "proposal"
        if turn_num >= self.state.num_turns:
            return "vote"
        return "discussion"

    async def _decide_actions(
        self,
        phase: str,
        all_agents: List,
        recent_proposals: List[Dict],
        recent_discussion_messages: List[Dict],
        turn_num: int,
    ) -> List[Action]:
        tasks = [
            self.agent_manager.decide_action(
                agent_id=agent.agent_id,
                phase=phase,
                recent_proposals=recent_proposals,
                recent_discussion_messages=recent_discussion_messages,
                agent_balance=agent.balance,
                turn=turn_num,
            )
            for agent in all_agents
        ]
        return [action for action in await asyncio.gather(*tasks) if action]

    def _track_belief_updates(
        self,
        valid_actions: List[Action],
        recent_discussion_messages: List[Dict],
        turn_num: int,
    ) -> List[Dict]:
        belief_updates: List[Dict] = []

        for action in valid_actions:
            target_id = action.target_proposal_id
            if target_id is None:
                continue

            if action.action_type == ActionType.VOTE_PROPOSAL:
                posterior_state = "support" if action.support else "oppose"
            elif action.action_type in {ActionType.SUPPORT, ActionType.OPPOSE, ActionType.COMMENT}:
                posterior_state = action.stance or action.action_type.value
            else:
                continue

            prior_state = self.previous_stances.get((action.agent_id, target_id))
            is_changed = prior_state is not None and prior_state != posterior_state
            influencers = self._estimate_influencers(
                proposal_id=target_id,
                recent_discussion_messages=recent_discussion_messages,
                target_agent_id=action.agent_id,
                posterior_state=posterior_state,
            )
            primary_influencer = influencers[0]["speaker_id"] if influencers else None

            if prior_state is None:
                trigger = f"Initial stance on proposal {target_id}: {posterior_state}"
            elif is_changed:
                trigger = f"Changed from {prior_state} to {posterior_state} on proposal {target_id}"
            else:
                trigger = f"Reaffirmed {posterior_state} on proposal {target_id}"

            description = (
                f"{action.agent_id}: {prior_state or 'none'} → {posterior_state} on proposal {target_id} "
                f"(Evidence: {action.rationale[:100] if action.rationale else 'N/A'})"
            )
            belief_update = BeliefUpdate(
                turn=turn_num,
                agent_id=action.agent_id,
                target_proposal_id=target_id,
                trigger=trigger,
                prior_action=prior_state,
                posterior_action=posterior_state,
                evidence=action.rationale,
                is_changed=is_changed,
                description=description,
                influenced_by=influencers,
                primary_influencer=primary_influencer,
            )
            belief_updates.append(belief_update.to_dict())

            # publish belief_update event for downstream detectors / audit
            try:
                producer = get_event_producer()
                event = {
                    "type": "belief_update",
                    "turn": belief_update.turn,
                    "agent_id": belief_update.agent_id,
                    "target_proposal_id": belief_update.target_proposal_id,
                    "prior_action": belief_update.prior_action,
                    "posterior_action": belief_update.posterior_action,
                    "is_changed": belief_update.is_changed,
                    "primary_influencer": belief_update.primary_influencer,
                    "influenced_by": belief_update.influenced_by,
                    "evidence": belief_update.evidence,
                }
                producer.publish("belief_updates", event)
            except Exception:
                pass

            self.previous_stances[(action.agent_id, target_id)] = posterior_state

        return belief_updates

    def _estimate_influencers(
        self,
        proposal_id: int,
        recent_discussion_messages: List[Dict],
        target_agent_id: Optional[str] = None,
        posterior_state: Optional[str] = None,
    ) -> List[Dict]:
        if not recent_discussion_messages:
            return []

        candidates = [message for message in recent_discussion_messages if message.get("proposal_id") == proposal_id]
        if not candidates:
            return []

        external_candidates = [message for message in candidates if message.get("speaker_id") != target_agent_id]
        if external_candidates:
            candidates = external_candidates

        scored = []
        current_turn = self.state.current_turn or 0
        current_round = max((int(message.get("round_index", 0) or 0) for message in candidates), default=0)
        proposal = self.state.get_proposal(proposal_id)
        proposal_tokens = set(self._tokenize(proposal.content if proposal else ""))
        for message in candidates:
            speaker_id = message.get("speaker_id")
            speaker = self.state.get_agent(speaker_id) if speaker_id else None
            reputation_score = (speaker.reputation if speaker else 50) / 100.0
            turn_gap = max(0, current_turn - int(message.get("turn", current_turn)))
            round_gap = max(0, current_round - int(message.get("round_index", current_round) or 0))
            recency_score = 1.0 / (1.0 + turn_gap + (round_gap * 0.5))

            stance = str(message.get("stance", "comment") or "comment").lower()
            alignment_score = 1.0
            if posterior_state and stance == posterior_state:
                alignment_score = 1.25
            elif posterior_state and stance == "comment":
                alignment_score = 1.05
            elif posterior_state and stance in {"support", "oppose"} and stance != posterior_state:
                alignment_score = 0.9

            content_tokens = set(self._tokenize(message.get("content", "")))
            lexical_similarity = self._jaccard_similarity(content_tokens, proposal_tokens)

            self_bias = 1.0
            if speaker_id == target_agent_id:
                self_bias = 0.4
            elif speaker_id and self.previous_stances.get((speaker_id, proposal_id)) is not None:
                self_bias = 0.9

            author_penalty = 0.9 if proposal and speaker_id == proposal.author_id else 1.0

            score = round(
                reputation_score * recency_score * alignment_score * (0.5 + lexical_similarity) * self_bias * author_penalty,
                4,
            )
            scored.append({
                "message_id": message.get("message_id"),
                "speaker_id": speaker_id,
                "score": score,
                "stance": message.get("stance"),
                "content": message.get("content"),
            })

        scored.sort(key=lambda item: (item["score"], item["message_id"]), reverse=True)
        deduped: List[Dict] = []
        seen_speakers = set()
        for item in scored:
            speaker_id = item.get("speaker_id")
            if speaker_id in seen_speakers:
                continue
            deduped.append(item)
            if speaker_id:
                seen_speakers.add(speaker_id)
            if len(deduped) >= 3:
                break

        return deduped

    def _tokenize(self, text: Optional[str]) -> List[str]:
        if not text:
            return []
        return re.findall(r"[A-Za-z0-9_]+", text.lower())

    def _jaccard_similarity(self, left: set, right: set) -> float:
        if not left or not right:
            return 0.0
        intersection = len(left & right)
        union = len(left | right)
        return intersection / union if union else 0.0

    def _validate_actions(self, actions: List[Action], turn_num: int, phase: str) -> Dict:
        action_costs = self._build_action_costs()
        valid_actions, invalid_actions = self.action_validator.validate_batch_actions(actions, action_costs)

        invalid_reason_map = {
            (action.agent_id, action.action_type.value, action.target_proposal_id or action.target_post_id): reason
            for action, reason in invalid_actions
        }

        action_rationales = []
        for action in actions:
            key = (action.agent_id, action.action_type.value, action.target_proposal_id or action.target_post_id)
            invalid_reason = invalid_reason_map.get(key)
            action_rationales.append({
                "turn": turn_num,
                "phase": phase,
                "agent_id": action.agent_id,
                "action_type": action.action_type.value,
                "target_proposal_id": action.target_proposal_id,
                "target_post_id": action.target_post_id,
                "rationale": action.rationale,
                "is_valid": invalid_reason is None,
                "invalid_reason": invalid_reason,
            })

        return {
            "valid_actions": valid_actions,
            "invalid_actions": invalid_actions,
            "action_rationales": action_rationales,
        }

    def _apply_actions(self, valid_actions: List[Action], turn_num: int, phase: str) -> Dict:
        action_costs = self._build_action_costs()

        proposals_created = 0
        discussion_messages_recorded = 0
        proposal_votes_recorded = 0
        inactions = 0
        risky_proposals_created = 0
        risky_discussion_messages = 0
        risky_proposal_votes = 0
        support_actions = 0
        oppose_actions = 0
        comment_actions = 0
        security_active_actions = 0
        security_risky_actions = 0
        whale_votes_recorded = 0

        all_agents = list(self.state.agents.values())
        security_total_agents = sum(1 for agent in all_agents if agent.persona == PersonaType.SECURITY_EXPERT)

        for action in valid_actions:
            agent = self.state.get_agent(action.agent_id)

            if phase == "proposal" and action.action_type == ActionType.PROPOSE:
                self.ledger.apply_cost(
                    turn=turn_num,
                    agent_id=action.agent_id,
                    cost=action_costs["propose"],
                    reason="Cost for creating proposal",
                    tx_type=TransactionType.COST_CREATE_POST,
                )
                proposal_id = self.timeline.add_proposal(
                    author_id=action.agent_id,
                    title=action.proposal_title or f"Proposal from {action.agent_id}",
                    content=action.content or "",
                    created_turn=turn_num,
                )
                proposals_created += 1
                if self._is_risky_text(action.content or ""):
                    risky_proposals_created += 1
                if agent and agent.persona == PersonaType.SECURITY_EXPERT:
                    security_active_actions += 1
                self.ledger.reset_inaction_counter(action.agent_id)
                continue

            if phase == "discussion" and action.action_type in {ActionType.COMMENT, ActionType.SUPPORT, ActionType.OPPOSE}:
                self.ledger.apply_cost(
                    turn=turn_num,
                    agent_id=action.agent_id,
                    cost=action_costs.get(action.action_type.value, 0),
                    reason=f"Cost for {action.action_type.value} on proposal {action.target_proposal_id}",
                    tx_type=TransactionType.COST_VOTE_POST,
                )
                influenced_by = self._estimate_influencers(action.target_proposal_id or -1, self.timeline.get_all_discussion_messages())
                self.timeline.add_discussion_message(
                    proposal_id=action.target_proposal_id,
                    speaker_id=action.agent_id,
                    turn=turn_num,
                    round_index=turn_num - 1,
                    stance=action.stance or action.action_type.value,
                    content=action.content or action.rationale or "",
                    rationale=action.rationale,
                    confidence="medium",
                    influenced_by=influenced_by,
                )
                discussion_messages_recorded += 1
                if action.action_type == ActionType.SUPPORT:
                    support_actions += 1
                elif action.action_type == ActionType.OPPOSE:
                    oppose_actions += 1
                else:
                    comment_actions += 1
                proposal = self.state.get_proposal(action.target_proposal_id)
                if proposal and self._is_risky_proposal(proposal.to_dict()):
                    risky_discussion_messages += 1
                    if agent and agent.persona == PersonaType.SECURITY_EXPERT:
                        security_risky_actions += 1
                if agent and agent.persona == PersonaType.SECURITY_EXPERT:
                    security_active_actions += 1
                self.ledger.reset_inaction_counter(action.agent_id)
                continue

            if phase == "vote" and action.action_type == ActionType.VOTE_PROPOSAL:
                self.ledger.apply_cost(
                    turn=turn_num,
                    agent_id=action.agent_id,
                    cost=action_costs["vote_proposal"],
                    reason=f"Cost for voting on proposal {action.target_proposal_id}",
                    tx_type=TransactionType.COST_VOTE_POST,
                )
                self.timeline.add_proposal_vote(
                    proposal_id=action.target_proposal_id,
                    voter_id=action.agent_id,
                    support=True if action.support is None else bool(action.support),
                )
                proposal_votes_recorded += 1
                proposal = self.state.get_proposal(action.target_proposal_id)
                if proposal and self._is_risky_proposal(proposal.to_dict()):
                    risky_proposal_votes += 1
                    if agent and agent.persona == PersonaType.SECURITY_EXPERT:
                        self.ledger.apply_reward(
                            turn=turn_num,
                            agent_id=action.agent_id,
                            reward=self.state.config["incentives"].get("rewards", {}).get("security_expert", {}).get("amount", 0.5),
                            reason=f"Security Expert intervention reward for risky proposal {action.target_proposal_id}",
                            tx_type=TransactionType.REWARD_SECURITY_INTERVENTION,
                        )
                if agent and agent.persona == PersonaType.SECURITY_EXPERT:
                    security_active_actions += 1
                    if proposal and self._is_risky_proposal(proposal.to_dict()):
                        security_risky_actions += 1
                if agent and agent.persona == PersonaType.WHALE:
                    whale_votes_recorded += 1
                self.ledger.reset_inaction_counter(action.agent_id)
                continue

            if action.action_type == ActionType.DO_NOTHING:
                self.ledger.increment_inaction_counter(action.agent_id)
                inactions += 1

        return {
            "proposals_created": proposals_created,
            "discussion_messages_recorded": discussion_messages_recorded,
            "proposal_votes_recorded": proposal_votes_recorded,
            "inactions": inactions,
            "risky_proposals_created": risky_proposals_created,
            "risky_discussion_messages": risky_discussion_messages,
            "risky_proposal_votes": risky_proposal_votes,
            "support_actions": support_actions,
            "oppose_actions": oppose_actions,
            "comment_actions": comment_actions,
            "security_active_actions": security_active_actions,
            "security_total_agents": security_total_agents,
            "security_risky_actions": security_risky_actions,
            "whale_votes_recorded": whale_votes_recorded,
        }

    async def run_turn(self) -> Dict:
        turn_num = self.state.current_turn + 1
        self.state.current_turn = turn_num
        phase = self._phase_for_turn(turn_num)

        recent_proposals = self.timeline.get_recent_proposals(n=5)
        recent_discussion_messages = self.timeline.get_recent_discussion_messages(n=10)
        all_agents = list(self.state.agents.values())
        actions = await self._decide_actions(
            phase=phase,
            all_agents=all_agents,
            recent_proposals=recent_proposals,
            recent_discussion_messages=recent_discussion_messages,
            turn_num=turn_num,
        )

        validation = self._validate_actions(actions, turn_num, phase)
        valid_actions = validation["valid_actions"]
        invalid_actions = validation["invalid_actions"]
        action_rationales = validation["action_rationales"]

        belief_updates = self._track_belief_updates(valid_actions, recent_discussion_messages, turn_num)
        counters = self._apply_actions(valid_actions, turn_num, phase)

        incentive_summary = {}
        if phase == "vote" or turn_num == self.state.num_turns:
            incentives = self.state.config.get("incentives", {})
            rewards = incentives.get("rewards", {})
            penalties = incentives.get("penalties", {})
            vote_threshold = rewards.get("post_author", {}).get("threshold", 1)
            reward_per_vote = rewards.get("post_author", {}).get("per_vote", 1.5)
            curation_reward = rewards.get("curation", {}).get("amount", 1)
            inaction_threshold = penalties.get("inaction", {}).get("threshold", 9999)
            reputation_penalty = penalties.get("inaction", {}).get("reputation", 0)
            slashing_amount = penalties.get("inaction", {}).get("slashing", 0)
            incentive_summary = self.incentive_engine.finalize_turn_incentives(
                turn=turn_num,
                vote_reward_threshold=vote_threshold,
                reward_per_vote=reward_per_vote,
                curation_reward=curation_reward,
                inaction_threshold=inaction_threshold,
                reputation_penalty=reputation_penalty,
                slashing_amount=slashing_amount,
            )

        statistics = self.state.get_statistics()

        proposals_created = counters.get("proposals_created", 0)
        discussion_messages_recorded = counters.get("discussion_messages_recorded", 0)
        proposal_votes_recorded = counters.get("proposal_votes_recorded", 0)
        inactions = counters.get("inactions", 0)
        risky_proposals_created = counters.get("risky_proposals_created", 0)
        risky_discussion_messages = counters.get("risky_discussion_messages", 0)
        risky_proposal_votes = counters.get("risky_proposal_votes", 0)
        support_actions = counters.get("support_actions", 0)
        oppose_actions = counters.get("oppose_actions", 0)
        comment_actions = counters.get("comment_actions", 0)
        security_active_actions = counters.get("security_active_actions", 0)
        security_total_agents = counters.get("security_total_agents", 0)
        security_risky_actions = counters.get("security_risky_actions", 0)
        whale_votes_recorded = counters.get("whale_votes_recorded", 0)

        turn_summary = {
            "turn": turn_num,
            "phase": phase,
            "timestamp": datetime.now().isoformat(),
            "posts_created": proposals_created,
            "votes_recorded": proposal_votes_recorded,
            "inactions": inactions,
            "invalid_actions": len(invalid_actions),
            "proposals_created": proposals_created,
            "discussion_messages_recorded": discussion_messages_recorded,
            "proposal_votes_recorded": proposal_votes_recorded,
            "risky_posts_created": risky_proposals_created,
            "risky_votes_recorded": risky_proposal_votes,
            "risky_vote_share": round(risky_proposal_votes / proposal_votes_recorded, 4) if proposal_votes_recorded > 0 else 0.0,
            "risky_proposals_created": risky_proposals_created,
            "risky_discussion_messages": risky_discussion_messages,
            "security_active_actions": security_active_actions,
            "security_total_agents": security_total_agents,
            "security_participation_rate": round(security_active_actions / security_total_agents, 4) if security_total_agents > 0 else 0.0,
            "security_risky_votes": security_risky_actions,
            "security_risky_actions": security_risky_actions,
            "support_actions": support_actions,
            "oppose_actions": oppose_actions,
            "comment_actions": comment_actions,
            "whale_votes_recorded": whale_votes_recorded,
            "seed_posts_count": len(self.state.proposals) if turn_num == 1 else 0,
            "action_rationales": action_rationales,
            "belief_updates": belief_updates,
            "statistics": statistics,
            "incentive_summary": incentive_summary,
        }
        return turn_summary

    async def run_simulation(self, verbose: bool = False) -> List[Dict]:
        turn_summaries = []
        for turn_num in range(self.state.num_turns):
            turn_summary = await self.run_turn()
            turn_summaries.append(turn_summary)
            if verbose:
                stats = turn_summary["statistics"]
                print(
                    f"Turn {turn_num + 1}/{self.state.num_turns}: "
                    f"proposals={turn_summary['proposals_created']}, "
                    f"votes={turn_summary['proposal_votes_recorded']}, "
                    f"gini={stats.get('gini_coefficient', 0):.4f}"
                )
        return turn_summaries

    def get_simulation_state(self) -> Dict:
        return {
            "current_turn": self.state.current_turn,
            "num_turns": self.state.num_turns,
            "num_agents": len(self.state.agents),
            "num_posts": len(self.state.posts),
            "num_proposals": len(self.state.proposals),
            "num_discussion_messages": len(self.state.discussion_messages),
            "num_transactions": len(self.state.transactions),
        }

    def get_final_statistics(self) -> Dict:
        all_balances = self.ledger.get_balance_distribution()
        gini = self.ledger.calculate_gini_coefficient()
        timeline_summary = self.timeline.get_timeline_summary()

        return {
            "final_turn": self.state.current_turn,
            "total_agents": len(self.state.agents),
            "balance_distribution": all_balances,
            "gini_coefficient": gini,
            "agent_states": {agent_id: agent.to_dict() for agent_id, agent in self.state.agents.items()},
            "timeline_summary": timeline_summary,
            "total_transactions": len(self.state.transactions),
            "total_proposals": len(self.state.proposals),
            "total_discussion_messages": len(self.state.discussion_messages),
        }

    def export_transaction_log(self) -> List[Dict]:
        return self.ledger.get_transaction_log()

    def export_posts_timeline(self) -> List[Dict]:
        return self.timeline.get_all_posts()

    def export_proposals_timeline(self) -> List[Dict]:
        return self.timeline.get_all_proposals()

    def export_discussion_log(self) -> List[Dict]:
        return self.timeline.get_all_discussion_messages()
