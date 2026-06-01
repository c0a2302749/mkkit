"""
シミュレーションエンジンモジュール

提案 -> 議論 -> 最終投票 のライフサイクルをオーケストレートします。
意見動学モデル（R_i, O_i更新）とソーシャルネットワーク、ガバナンス層を含む。
"""

import asyncio
import logging
import math
import uuid
import re
from datetime import datetime
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger("mkkit_simulation")

from src.action_validator import ActionValidator
from src.agent_manager import AgentManager
from src.config_loader import ConfigLoader
from src.incentives import IncentiveEngine
from src.ledger import Ledger
from src.models import Action, ActionType, BeliefUpdate, PersonaType, OpinionState, SimulationState, TransactionType
from src.timeline import TimelineManager
from src.streams import get_event_producer
from src.social_graph import SocialGraph
from src.opinion_dynamics import OpinionDynamicsEngine
from src.governance import GovernanceLayer, RISKY_KEYWORDS
from src.statistics import StatisticsCalculator


class SimulationEngine:
    """シミュレーションエンジン - 意見動学 + ソーシャルグラフ + ガバナンス統合"""

    def __init__(self):
        self.state = SimulationState()
        self.ledger = Ledger(self.state)
        self.timeline = TimelineManager(self.state)
        self.agent_manager = AgentManager(self.state)
        self.action_validator = ActionValidator(self.state, self.timeline)
        self.incentive_engine = IncentiveEngine(self.state, self.ledger, self.timeline)
        self._risky_keywords = RISKY_KEYWORDS
        self.previous_actions: Dict[str, ActionType] = {}
        self.previous_stances: Dict[Tuple[str, int], str] = {}

        self.social_graph: Optional[SocialGraph] = None
        self.opinion_dynamics: Optional[OpinionDynamicsEngine] = None
        self.governance: Optional[GovernanceLayer] = None
        self._opinion_state_log: List[Dict] = []
        self._repost_log: List[Dict] = []
        self._system_risk_score: float = 0.0
        self._llm_semaphore = asyncio.Semaphore(
            self.state.config.get("parameters", {})
            .get("llm_concurrency", 5)
        )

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
        if random_seed is None:
            sim_params = ConfigLoader.load_simulation_config().get("parameters", {})
            random_seed = sim_params.get("random_seed")
        if random_seed is not None:
            self.agent_manager.reset_seed(random_seed)

        simulation_config = ConfigLoader.load_simulation_config()
        incentive_config = ConfigLoader.load_incentives_config()

        self.state.current_turn = 0
        self.state.num_turns = num_turns
        self.state.config = {
            "simulation": simulation_config.get("simulation", {}),
            "parameters": simulation_config.get("parameters", {}),
            "incentives": incentive_config.get("incentives", {}),
            "scenario": scenario_config or {},
        }

        agitator_ratio = (scenario_config or {}).get("agitator_ratio", 0.0)
        random_seed_for_agents = random_seed or 42
        self.agent_manager.load_agents_from_config(limit=num_agents, agitator_ratio=agitator_ratio, seed=random_seed_for_agents)
        agent_defs = ConfigLoader.get_agents_list(limit=num_agents, agitator_ratio=agitator_ratio, seed=random_seed_for_agents)
        self.ledger.initialize_agents(agent_defs, initial_balance, initial_reputation)

        # ソーシャルネットワーク初期化
        topology = (scenario_config or {}).get("network_topology", "small_world")
        network_params = (scenario_config or {}).get("network_params", {})
        agent_ids = list(self.state.agents.keys())
        self.social_graph = SocialGraph.generate(topology, agent_ids, network_params)

        # ソーシャルグラフを AgentManager と TimelineManager に設定
        self.agent_manager.social_graph = self.social_graph
        self.timeline.social_graph = self.social_graph

        # 意見動学エンジン
        self.opinion_dynamics = OpinionDynamicsEngine()

        # ガバナンス層
        governance_enabled = (scenario_config or {}).get("governance_enabled", True)
        params = self.state.config.get("parameters", {})
        self.governance = GovernanceLayer(
            enabled=governance_enabled,
            risk_threshold_caution=params.get("risk_threshold_caution", 0.3),
            risk_threshold_warning=params.get("risk_threshold_warning", 0.6),
        )

        # エージェントにソーシャルグラフの接続情報を反映
        for aid in agent_ids:
            agent = self.state.get_agent(aid)
            if agent:
                agent.followees = self.social_graph.get_followees(aid)
                agent.followers = self.social_graph.get_followers(aid)

        if scenario_config:
            for seed_proposal in scenario_config.get("initial_seed_proposals", []):
                author_id = seed_proposal.get("author_id")
                title = seed_proposal.get("title") or seed_proposal.get("content", "Seed proposal")[:80]
                content = seed_proposal.get("content")
                if author_id and content:
                    self.timeline.add_proposal(author_id, title, content, created_turn=0, risk_score=0.0)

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
        system_warning = ""
        if self.governance:
            system_warning = self.governance.build_system_warning(self._system_risk_score)

        tasks = []
        for agent in all_agents:
            filtered_proposals = self.timeline.get_recent_proposals(n=5, agent_id=agent.agent_id)
            filtered_messages = self.timeline.get_recent_discussion_messages(n=10, agent_id=agent.agent_id)

            async def _decide_with_semaphore(agent=agent, fp=filtered_proposals, fm=filtered_messages):
                async with self._llm_semaphore:
                    return await self.agent_manager.decide_action(
                        agent_id=agent.agent_id,
                        phase=phase,
                        recent_proposals=fp,
                        recent_discussion_messages=fm,
                        agent_balance=agent.balance,
                        turn=turn_num,
                        system_warning=system_warning,
                    )

            tasks.append(_decide_with_semaphore())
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
                    "event_id": str(uuid.uuid4()),
                    "turn": belief_update.turn,
                    "agent_id": belief_update.agent_id,
                    "target_proposal_id": belief_update.target_proposal_id,
                    "prior_action": belief_update.prior_action,
                    "posterior_action": belief_update.posterior_action,
                    "is_changed": belief_update.is_changed,
                    "primary_influencer": belief_update.primary_influencer,
                    "influenced_by": belief_update.influenced_by,
                    "confidence": "medium",
                    "evidence": belief_update.evidence,
                }
                producer.publish("belief_updates", event)
            except Exception as e:
                logger.warning("Event publish failed (belief_updates): %s", e)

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
        total_reposts = 0
        security_reward_enabled = (
            self.state.config
            .get("parameters", {})
            .get("security_intervention_reward", False)
        )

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
                    risk_score=self._system_risk_score,
                )
                proposals_created += 1
                if self._is_risky_text(action.content or ""):
                    risky_proposals_created += 1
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
                if action.repost_of is not None:
                    reposted = self.state.get_proposal(action.repost_of)
                    if reposted:
                        reposted.repost_count += 1
                        reposted.reposted_by.add(action.agent_id)
                        total_reposts += 1
                        self._repost_log.append({
                            "turn": turn_num,
                            "reposter": action.agent_id,
                            "proposal_id": reposted.proposal_id,
                            "proposal_author": reposted.author_id,
                        })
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
                    if security_reward_enabled and agent and agent.persona == PersonaType.RISK_OVERESTIMATOR:
                        self.ledger.apply_reward(
                            turn=turn_num,
                            agent_id=action.agent_id,
                            reward=self.state.config["incentives"].get("rewards", {}).get("security_expert", {}).get("amount", 0.5),
                            reason=f"Risk Overestimator intervention reward for risky proposal {action.target_proposal_id}",
                            tx_type=TransactionType.REWARD_SECURITY_INTERVENTION,
                        )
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
            "total_reposts": total_reposts,
        }

    def _build_exposure_summary(self) -> Dict[str, float]:
        """ターン終了時の曝露バイアス統計を集計して返す"""
        agents = list(self.state.agents.values())
        if not agents:
            return {"avg_exposure_bias": 0.0, "max_exposure_bias": 0.0}
        biases = [a.exposure_bias for a in agents]
        return {
            "avg_exposure_bias": round(sum(biases) / len(biases), 4),
            "max_exposure_bias": round(max(biases), 4),
        }

    def _store_action_emotions(self, actions: List[Action]) -> None:
        """アクションから anxiety/conformity をエージェントに保存"""
        for action in actions:
            agent = self.state.get_agent(action.agent_id)
            if agent is None:
                continue
            if action.anxiety is not None:
                agent.last_anxiety = max(0.0, min(1.0, action.anxiety))
            if action.conformity is not None:
                agent.last_conformity = max(0.0, min(1.0, action.conformity))

    def _update_opinions(self, turn_num: int) -> List[Dict]:
        """
        意見動学モデルに基づき全エージェントの R_i(t), O_i(t) を更新。
        ガバナンス層の W (system_risk_score) を数式に組み込んでから、
        エージェントの意思決定フェーズに進む。
        """
        if self.opinion_dynamics is None or self.social_graph is None:
            return []

        all_agents = self.state.agents
        proposal_ids = list(self.state.proposals.keys())
        if not proposal_ids:
            return []

        updated_states = []
        for agent in all_agents.values():
            new_states = OpinionDynamicsEngine.update_agent_for_turn(
                agent=agent,
                proposal_ids=proposal_ids,
                social_graph=self.social_graph,
                agents=all_agents,
                system_risk_score=self._system_risk_score,
                turn=turn_num,
            )
            updated_states.extend(new_states)

        log_entries = [s.to_dict() for s in updated_states]
        self._opinion_state_log.extend(log_entries)
        return log_entries

    def _update_social_network(self, valid_actions: List[Action]) -> Dict:
        """
        アクション中の follow_actions をソーシャルグラフに反映。
        意見類似度に基づく自動フォロー/アンフォローも実行。
        """
        if self.social_graph is None:
            return {"follows": 0, "unfollows": 0}

        action_dicts = [a.to_dict() for a in valid_actions if a.follow_actions]
        result = self.social_graph.process_follow_actions(action_dicts)

        dynamic_network = (
            self.state.config
            .get("parameters", {})
            .get("dynamic_network", False)
        )
        if dynamic_network:
            all_opinions: Dict[str, Dict[int, float]] = {}
            for aid, agent in self.state.agents.items():
                all_opinions[aid] = {
                    pid: state.opinion
                    for pid, state in agent.opinions.items()
                }

            all_follow_actions: List[Dict] = []
            for aid in self.state.agents:
                agent_actions = self.social_graph.compute_follow_actions_by_similarity(
                    agent_id=aid,
                    opinions=all_opinions.get(aid, {}),
                    all_agent_opinions=all_opinions,
                )
                if agent_actions:
                    all_follow_actions.append({
                        "agent_id": aid,
                        "follow_actions": agent_actions,
                    })

            if all_follow_actions:
                auto_result = self.social_graph.process_follow_actions(all_follow_actions)
                result["follows"] += auto_result["follows"]
                result["unfollows"] += auto_result["unfollows"]

        for agent in self.state.agents.values():
            if agent.followees != self.social_graph.get_followees(agent.agent_id):
                agent.followees = self.social_graph.get_followees(agent.agent_id)
            if agent.followers != self.social_graph.get_followers(agent.agent_id):
                agent.followers = self.social_graph.get_followers(agent.agent_id)

        return result

    async def run_turn(self) -> Dict:
        """
        1ターンのシミュレーションを実行。

        論文の3層アーキテクチャに従った順序:
        1. [ガバナンス層] 前ターンのSNSデータから W を算出（ターン1はスキップ）
        2. [エージェント層]   W を R_i(t) と O_i(t+1) に反映（意見更新）
        3. [エージェント層]   更新された意見 + システム警告に基づき意思決定
        4. [SNS層]          アクションを適用し新しいSNS状態を生成
        """
        turn_num = self.state.current_turn + 1
        self.state.current_turn = turn_num
        phase = self._phase_for_turn(turn_num)

        # Step 1: Governance — compute W from previous turn's SNS data
        if turn_num > 1 and self.governance:
            opinion_dist = StatisticsCalculator.compute_opinion_distribution(
                self.state.agents
            )
            exposure_summary = self._build_exposure_summary()
            self._system_risk_score = self.governance.compute_system_risk_score(
                self.state, self.social_graph,
                opinion_distribution=opinion_dist,
                exposure_summary=exposure_summary,
            )

        # Step 2: Opinion dynamics — inject W into R_i(t), O_i(t+1)
        opinion_updates = self._update_opinions(turn_num)

        # Step 3: Agent decisions — with updated opinions + system warning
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

        self._store_action_emotions(actions)

        validation = self._validate_actions(actions, turn_num, phase)
        valid_actions = validation["valid_actions"]
        invalid_actions = validation["invalid_actions"]
        action_rationales = validation["action_rationales"]

        # Enrich action_rationales with O_i(t) and R_i(t) for correlation analysis
        for record in action_rationales:
            pid = record.get("target_proposal_id")
            agent_id = record.get("agent_id", "")
            opinion_state = None
            if pid and agent_id in self.state.agents:
                opinion_state = self.state.agents[agent_id].opinions.get(pid)
            record["opinion"] = round(opinion_state.opinion, 4) if opinion_state else None
            record["risk_perception"] = round(opinion_state.risk_perception, 4) if opinion_state else None

        # Step 4: Apply actions → new SNS state
        belief_updates = self._track_belief_updates(valid_actions, recent_discussion_messages, turn_num)
        counters = self._apply_actions(valid_actions, turn_num, phase)

        # Turn 1: compute initial risk after first proposals are created
        if turn_num == 1 and self.governance:
            opinion_dist = StatisticsCalculator.compute_opinion_distribution(
                self.state.agents
            )
            exposure_summary = self._build_exposure_summary()
            self._system_risk_score = self.governance.compute_system_risk_score(
                self.state, self.social_graph,
                opinion_distribution=opinion_dist,
                exposure_summary=exposure_summary,
            )

        # Compute per-agent exposure bias from their timeline
        for agent in self.state.agents.values():
            reachable_proposals = self.timeline.get_recent_proposals(n=5, agent_id=agent.agent_id)
            opinions = []
            for p in reachable_proposals:
                pid = p.get("proposal_id")
                if pid in agent.opinions:
                    opinions.append(agent.opinions[pid].opinion)
            if opinions:
                avg = sum(opinions) / len(opinions)
                agent.exposure_bias = round(abs(avg - 0.5) * 2, 4)
            else:
                agent.exposure_bias = 0.0

        network_updates = self._update_social_network(valid_actions)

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
            "support_actions": support_actions,
            "oppose_actions": oppose_actions,
            "comment_actions": comment_actions,
            "total_reposts": counters.get("total_reposts", 0),
            "avg_exposure_bias": round(
                sum(a.exposure_bias for a in self.state.agents.values()) / len(self.state.agents)
                if self.state.agents else 0.0, 4
            ),
            "seed_posts_count": len(self.state.proposals) if turn_num == 1 else 0,
            "action_rationales": action_rationales,
            "belief_updates": belief_updates,
            "statistics": statistics,
            "incentive_summary": incentive_summary,
            "opinion_updates": opinion_updates,
            "network_updates": network_updates,
            "system_risk_score": self._system_risk_score,
            "num_opinions_tracked": sum(1 for a in all_agents if a.opinions),
            "network_density": round(self.social_graph.density, 4) if self.social_graph else 0.0,
            "repost_log": list(self._repost_log),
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

        avg_opinion = 0.0
        avg_risk = 0.0
        avg_anxiety = 0.0
        avg_conformity = 0.0
        opinion_count = 0
        for agent in self.state.agents.values():
            avg_anxiety += agent.last_anxiety
            avg_conformity += agent.last_conformity
            avg_risk += agent.global_risk
            opinion_count += 1
        n = max(1, opinion_count)

        hub_agents = []
        if self.social_graph:
            hub_agents = self.social_graph.get_hub_agents(top_n=3)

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
            "opinion_dynamics_summary": {
                "avg_risk_perception": round(avg_risk / n, 4),
                "avg_anxiety": round(avg_anxiety / n, 4),
                "avg_conformity": round(avg_conformity / n, 4),
                "total_opinion_states_logged": len(self._opinion_state_log),
                "opinion_state_log": self._opinion_state_log,
            },
            "social_network_summary": self.social_graph.to_dict() if self.social_graph else {},
            "governance_summary": self.governance.get_summary() if self.governance else {},
            "hub_agents": hub_agents,
        }

    def export_transaction_log(self) -> List[Dict]:
        return self.ledger.get_transaction_log()

    def export_posts_timeline(self) -> List[Dict]:
        return self.timeline.get_all_posts()

    def export_proposals_timeline(self) -> List[Dict]:
        return self.timeline.get_all_proposals()

    def export_discussion_log(self) -> List[Dict]:
        return self.timeline.get_all_discussion_messages()

    def export_opinion_state_log(self) -> List[Dict]:
        return list(self._opinion_state_log)

    def export_repost_log(self) -> List[Dict]:
        return list(self._repost_log)

    def export_social_graph(self) -> Dict:
        return self.social_graph.to_dict() if self.social_graph else {}
