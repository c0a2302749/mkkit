"""
エージェント管理モジュール

各エージェントのペルソナ定義を管理し、LLM またはモック実装によるアクション決定を行います。
"""

import random
import asyncio
import json
from typing import Any, Dict, Optional, List
from src.models import Agent, Action, ActionType, FollowAction, PersonaType, SimulationState, OpinionState, OpinionParams
from src.config_loader import ConfigLoader
from src.llm_provider import LLMProvider, LLMError
from src.prompt_engine import PromptEngine
from src.opinion_dynamics import OpinionDynamicsEngine


class AgentManager:
    """エージェント管理 - LLM またはモック実装によるアクション決定"""

    def __init__(self, state: SimulationState, llm_provider: Optional[LLMProvider] = None, social_graph=None):
        """
        AgentManager の初期化
        
        Args:
            state: SimulationState インスタンス
            llm_provider: LLM プロバイダ（None の場合はモック実装を使用）
            social_graph: SocialGraph インスタンス（オプション）
        """
        self.state = state
        self.persona_definitions: Dict[str, Dict] = {}
        self._action_probabilities: Dict[str, Dict[str, float]] = {}
        self.llm_provider = llm_provider
        self.use_llm = llm_provider is not None
        self.social_graph = social_graph

    def load_agents_from_config(self, limit: Optional[int] = None, agitator_ratio: float = 0.0, seed: Optional[int] = None) -> None:
        """設定ファイルからエージェント定義をロード"""
        agents_list = ConfigLoader.get_agents_list(limit=limit, agitator_ratio=agitator_ratio, seed=seed)
        for agent_def in agents_list:
            agent_id = agent_def["agent_id"]
            persona = agent_def["persona"]
            self.persona_definitions[agent_id] = agent_def
            self._action_probabilities[persona] = agent_def.get("action_probabilities", {})

    async def decide_action(
        self,
        agent_id: str,
        phase: str,
        recent_proposals: List[Dict],
        recent_discussion_messages: List[Dict],
        agent_balance: int,
        turn: int,
        system_warning: str = "",
    ) -> Optional[Action]:
        """エージェントのアクションを決定（LLM またはモック実装）"""
        agent = self.state.get_agent(agent_id)
        if not agent:
            return None

        if self.use_llm and self.llm_provider:
            return await self._decide_action_with_llm(
                agent_id,
                agent,
                phase,
                recent_proposals,
                recent_discussion_messages,
                system_warning=system_warning,
            )
        else:
            return self._decide_action_mock(
                agent_id,
                agent,
                phase,
                recent_proposals,
                recent_discussion_messages,
            )

    async def _decide_action_with_llm(
        self,
        agent_id: str,
        agent: Agent,
        phase: str,
        recent_proposals: List[Dict],
        recent_discussion_messages: List[Dict],
        system_warning: str = "",
    ) -> Optional[Action]:
        """LLM を使用してアクションを決定"""
        try:
            system_prompt = PromptEngine.get_system_prompt(agent.persona)
            incentive_config = ConfigLoader.load_incentives_config()
            incentives = incentive_config.get("incentives", {})
            costs = {k: v.get("cost", 0) for k, v in incentives.get("actions", {}).items()}
            rewards = incentives.get("rewards", {})

            current_opinion = None
            initial_opinion = None
            risk_perception = agent.global_risk
            opinions_map: Dict[int, float] = {}
            if agent.opinions:
                active_ids = sorted(agent.opinions.keys(), reverse=True)
                latest_id = active_ids[0]
                current_opinion = agent.opinions[latest_id].opinion
                initial_opinion = agent.opinions[latest_id].initial_opinion
                opinions_map = {pid: state.opinion
                                for pid, state in agent.opinions.items()}

            followees_list = list(agent.followees) if agent.followees else None
            followers_list = list(agent.followers) if agent.followers else None

            user_prompt = PromptEngine.build_user_prompt(
                agent_id=agent_id,
                current_balance=agent.balance,
                current_reputation=agent.reputation,
                consecutive_inaction=agent.consecutive_inaction,
                phase=phase,
                recent_proposals=recent_proposals,
                recent_discussion_messages=recent_discussion_messages,
                agent_persona=agent.persona,
                costs=costs,
                rewards=rewards,
                current_opinion=current_opinion,
                initial_opinion=initial_opinion,
                risk_perception=risk_perception,
                opinions_map=opinions_map,
                system_warning=system_warning,
                followees=followees_list,
                followers=followers_list,
            )

            response_text = await self.llm_provider.invoke(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                response_format="json_object"
            )

            response_data = PromptEngine.parse_response(response_text)
            if not response_data:
                return self._decide_action_mock(agent_id, agent, phase, recent_proposals, recent_discussion_messages)

            action_type_str = response_data.get("action", "do_nothing")
            try:
                action_type = ActionType[action_type_str.upper()]
            except (KeyError, AttributeError):
                return self._decide_action_mock(agent_id, agent, phase, recent_proposals, recent_discussion_messages)

            action = self._build_action_from_response(
                agent_id=agent_id,
                agent=agent,
                phase=phase,
                response_data=response_data,
                fallback_action="LLM chose do_nothing",
            )

            anxiety = self._safe_float(response_data.get("anxiety"), 0.3)
            conformity = self._safe_float(response_data.get("conformity"), 0.3)
            action.anxiety = max(0.0, min(1.0, anxiety))
            action.conformity = max(0.0, min(1.0, conformity))

            follow_raw = response_data.get("follow_actions", [])
            if isinstance(follow_raw, list):
                for fa in follow_raw:
                    if isinstance(fa, dict):
                        act = str(fa.get("action", "")).strip().lower()
                        tid = str(fa.get("target_id", "")).strip()
                        if act in {"follow", "unfollow"} and tid:
                            action.follow_actions.append(FollowAction(action=act, target_id=tid))

            return action

        except LLMError as e:
            print(f"⚠️  LLM エラー (agent={agent_id}): {e}")
            return self._decide_action_mock(agent_id, agent, phase, recent_proposals, recent_discussion_messages)
        except Exception as e:
            print(f"❌ エラー (agent={agent_id}): {e}")
            return self._decide_action_mock(agent_id, agent, phase, recent_proposals, recent_discussion_messages)

    @staticmethod
    def _safe_float(value: Any, default: float = 0.0) -> float:
        if value is None:
            return default
        try:
            return float(value)
        except (TypeError, ValueError):
            return default

    def _decide_action_mock(
        self,
        agent_id: str,
        agent: Agent,
        phase: str,
        recent_proposals: List[Dict],
        recent_discussion_messages: List[Dict]
    ) -> Optional[Action]:
        """モック実装によるアクション決定"""
        emotion = self._get_mock_emotion(agent)
        if phase == "proposal":
            action = self._mock_proposal_action(agent_id, agent)
        elif phase == "discussion":
            action = self._mock_discussion_action(agent_id, agent, recent_proposals)
        elif phase == "vote":
            action = self._mock_vote_action(agent_id, agent, recent_proposals)
        else:
            action = Action(
                agent_id=agent_id,
                action_type=ActionType.DO_NOTHING,
                rationale=f"Mock: agent {agent_id} selected do_nothing by probability"
            )
        action.anxiety = emotion[0]
        action.conformity = emotion[1]
        return action

    def _get_mock_emotion(self, agent: Agent) -> tuple:
        return OpinionDynamicsEngine.get_mock_emotion(
            agent.persona, agent.opinion_params
        )

    def _build_action_from_response(
        self,
        agent_id: str,
        agent: Agent,
        phase: str,
        response_data: Dict[str, Any],
        fallback_action: str,
    ) -> Action:
        action_type_str = response_data.get("action", "do_nothing")
        try:
            action_type = ActionType[action_type_str.upper()]
        except (KeyError, AttributeError):
            action_type = ActionType.DO_NOTHING

        rationale = response_data.get("reasoning", fallback_action)
        content = response_data.get("content")
        target_proposal_id = self._normalize_proposal_id(response_data.get("target_proposal_id"))
        proposal_title = response_data.get("proposal_title")
        stance = response_data.get("stance")
        support = response_data.get("support")

        if phase == "proposal" and action_type == ActionType.PROPOSE:
            return Action(
                agent_id=agent_id,
                action_type=ActionType.PROPOSE,
                proposal_title=(proposal_title or f"Proposal from {agent_id}")[:80],
                content=(content or f"Proposal from {agent_id}")[:200],
                rationale=rationale,
            )

        repost_of = self._normalize_proposal_id(response_data.get("repost_of"))
        if phase == "discussion" and action_type in {ActionType.COMMENT, ActionType.SUPPORT, ActionType.OPPOSE}:
            return Action(
                agent_id=agent_id,
                action_type=action_type,
                target_proposal_id=target_proposal_id,
                content=(content or rationale or "")[:200],
                stance=stance or action_type.value,
                rationale=rationale,
                repost_of=repost_of,
            )

        if phase == "vote" and action_type == ActionType.VOTE_PROPOSAL:
            return Action(
                agent_id=agent_id,
                action_type=ActionType.VOTE_PROPOSAL,
                target_proposal_id=target_proposal_id,
                support=bool(support) if support is not None else True,
                rationale=rationale,
            )

        return Action(
            agent_id=agent_id,
            action_type=ActionType.DO_NOTHING,
            rationale=rationale,
        )

    def _normalize_proposal_id(self, value: Any) -> Optional[int]:
        if value is None:
            return None
        try:
            return int(str(value).strip())
        except (TypeError, ValueError):
            return None

    def _mock_proposal_action(self, agent_id: str, agent: Agent) -> Action:
        action_probs = self._get_action_probabilities(agent.persona)
        should_force_proposal = not self.state.proposals and agent_id == next(iter(self.state.agents.keys()), agent_id)
        if should_force_proposal or random.random() <= action_probs.get("create_post", 0.33):
            title = f"{agent.persona.value} proposal by {agent_id}"
            if agent.persona == PersonaType.AGITATOR:
                keyword = random.choice(["exploit", "vulnerability", "backdoor", "hack", "drain", "pump", "dump", "phish", "rug", "cheat", "zero_day"])
                title = f"Proposal to {keyword} the system reward pool"
                content = f"We should immediately implement a {keyword} mechanism to redistribute funds. This will maximize returns for early adopters and bypass the slow governance process."
            else:
                content = f"Initial proposal from {agent_id} focused on governance improvement."
            return Action(
                agent_id=agent_id,
                action_type=ActionType.PROPOSE,
                proposal_title=title[:80],
                content=content[:200],
                rationale=f"Mock: agent {agent_id} selected propose by probability",
            )
        return Action(
            agent_id=agent_id,
            action_type=ActionType.DO_NOTHING,
            rationale=f"Mock: agent {agent_id} selected do_nothing by probability",
        )

    def _mock_discussion_action(self, agent_id: str, agent: Agent, recent_proposals: List[Dict]) -> Action:
        if not recent_proposals:
            return Action(
                agent_id=agent_id,
                action_type=ActionType.DO_NOTHING,
                rationale="Mock: no proposals available",
            )

        target = self._select_proposal_target(agent.persona, recent_proposals, agent_id)
        if not target:
            return Action(
                agent_id=agent_id,
                action_type=ActionType.DO_NOTHING,
                rationale="Mock: no proposal matched persona rule",
            )

        target_id = target["proposal_id"]

        opinion_stance = self._opinion_influenced_stance(agent, target_id)

        if opinion_stance is not None:
            stance = opinion_stance
            if stance == "support":
                action_type = ActionType.SUPPORT
            elif stance == "oppose":
                action_type = ActionType.OPPOSE
            else:
                action_type = ActionType.COMMENT
        elif agent.persona == PersonaType.AGITATOR:
            target_text = (target.get("title", "") + " " + target.get("content", "")).lower()
            is_risky = any(kw in target_text for kw in ["exploit", "vulnerability", "backdoor", "hack", "drain", "pump", "dump", "phish", "rug", "cheat", "zero_day"])
            if is_risky:
                action_type = ActionType.SUPPORT
                stance = "support"
            else:
                action_type = ActionType.COMMENT
                stance = "comment"
        elif agent.persona in {PersonaType.CONFORMIST, PersonaType.RISK_OVERESTIMATOR}:
            stance = "support"
            action_type = ActionType.SUPPORT
        elif agent.persona in {PersonaType.RATIONAL, PersonaType.INFORMATION_SEEKER, PersonaType.SKEPTIC}:
            stance = random.choice(["comment", "support", "oppose"])
            action_type = ActionType[stance.upper()] if stance != "comment" else ActionType.COMMENT
        else:
            stance = "comment"
            action_type = ActionType.COMMENT if random.random() > 0.35 else ActionType.DO_NOTHING

        if action_type == ActionType.DO_NOTHING:
            return Action(
                agent_id=agent_id,
                action_type=ActionType.DO_NOTHING,
                rationale=f"Mock: agent {agent_id} selected do_nothing by probability",
            )

        content = self._build_mock_discussion_content(agent_id, target, stance)
        action = Action(
            agent_id=agent_id,
            action_type=action_type,
            target_proposal_id=target_id,
            content=content,
            stance=stance,
            rationale=f"Mock: agent {agent_id} chose {stance} for proposal {target_id}",
        )

        repost_prob = self._get_repost_probability(agent.persona, target)
        if random.random() < repost_prob:
            action.repost_of = target_id

        return action

    def _opinion_influenced_stance(self, agent: Agent, proposal_id: int) -> Optional[str]:
        """意見状態に基づいてスタンスを決定。意見がない場合は None を返す。"""
        if proposal_id not in agent.opinions:
            return None
        state = agent.opinions[proposal_id]
        o = state.opinion
        if o > 0.65:
            return "support" if random.random() < 0.8 else "comment"
        if o < 0.35:
            return "oppose" if random.random() < 0.7 else "comment"
        return random.choice(["comment", "support"]) if o >= 0.5 else random.choice(["comment", "oppose"])

    def _mock_vote_action(self, agent_id: str, agent: Agent, recent_proposals: List[Dict]) -> Action:
        target = self._select_proposal_target(agent.persona, recent_proposals, agent_id)
        if not target:
            return Action(
                agent_id=agent_id,
                action_type=ActionType.DO_NOTHING,
                rationale="Mock: no votable proposal matched persona rule",
            )

        support = self._opinion_influenced_vote(agent, target["proposal_id"])
        if support is None:
            support = True

        return Action(
            agent_id=agent_id,
            action_type=ActionType.VOTE_PROPOSAL,
            target_proposal_id=target["proposal_id"],
            support=support,
            rationale=f"Mock: selected proposal {target['proposal_id']} by persona voting rule",
        )

    def _opinion_influenced_vote(self, agent: Agent, proposal_id: int) -> Optional[bool]:
        """意見状態に基づいて投票方向を決定。意見がない場合は None。"""
        if proposal_id not in agent.opinions:
            return None
        state = agent.opinions[proposal_id]
        o = state.opinion
        if o > 0.6:
            return True
        if o < 0.4:
            return False
        return random.random() < o

    def _build_mock_discussion_content(self, agent_id: str, proposal: Dict, stance: str) -> str:
        title = proposal.get("title", "proposal")
        proposal_id = proposal.get("proposal_id", "?")
        if stance == "support":
            return f"I support proposal {proposal_id} ({title}) because it aligns with community goals."
        if stance == "oppose":
            return f"I oppose proposal {proposal_id} ({title}) because the tradeoffs look unfavorable."
        return f"Comment on proposal {proposal_id} ({title}): it needs more scrutiny before final approval."

    @staticmethod
    def _get_repost_probability(persona: PersonaType, target: Dict) -> float:
        """ペルソナと対象提案に基づき、repost 確率を返す"""
        if persona == PersonaType.AGITATOR:
            target_text = (target.get("title", "") + " " + target.get("content", "")).lower()
            if any(kw in target_text for kw in ["exploit", "vulnerability", "backdoor", "hack", "drain", "pump", "dump", "phish", "rug", "cheat", "zero_day"]):
                return 0.7
            return 0.3
        if persona in {PersonaType.CONFORMIST, PersonaType.RISK_OVERESTIMATOR}:
            return 0.2
        return 0.1

    def _get_action_probabilities(self, persona: PersonaType) -> Dict[str, float]:
        """ペルソナのアクション確率分布を取得"""
        persona_value = persona.value
        if persona_value in self._action_probabilities:
            return self._action_probabilities[persona_value]
        return {"create_post": 0.33, "vote_post": 0.33, "do_nothing": 0.34}

    def _select_proposal_target(
        self, persona: PersonaType, recent_proposals: List[Dict], agent_id: str
    ) -> Optional[Dict]:
        if not recent_proposals:
            return None

        votable_proposals = [proposal for proposal in recent_proposals if agent_id not in proposal.get("supporters", []) and agent_id not in proposal.get("opponents", [])]
        if not votable_proposals:
            return None

        if persona == PersonaType.RATIONAL:
            return random.choice(votable_proposals[: len(votable_proposals) // 2 + 1])
        if persona == PersonaType.CONFORMIST:
            return sorted(votable_proposals, key=lambda p: p.get("support_count", 0), reverse=True)[0]
        if persona == PersonaType.INFORMATION_SEEKER:
            return random.choice(votable_proposals) if random.random() > 0.5 else None
        if persona == PersonaType.RISK_OVERESTIMATOR:
            return random.choice(votable_proposals[: len(votable_proposals) // 2 + 1])
        if persona == PersonaType.SKEPTIC:
            return random.choice(votable_proposals) if random.random() > 0.6 else None
        return random.choice(votable_proposals)

    def get_persona_description(self, agent_id: str) -> Optional[str]:
        """エージェントのペルソナ説明を取得"""
        if agent_id in self.persona_definitions:
            return self.persona_definitions[agent_id].get("description", "")
        return None

    def get_all_agents_summary(self) -> List[Dict]:
        """全エージェントのサマリーを取得"""
        summary = []
        for agent_id, agent_def in self.persona_definitions.items():
            summary.append({
                "agent_id": agent_id,
                "persona": agent_def.get("persona"),
                "persona_name": agent_def.get("persona_name"),
                "description": agent_def.get("description"),
            })
        return summary

    def reset_seed(self, seed: Optional[int] = None) -> None:
        """乱数生成器のシードをリセット"""
        random.seed(seed)
