"""
エージェント管理モジュール

各エージェントのペルソナ定義を管理し、LLM またはモック実装によるアクション決定を行います。
"""

import random
import asyncio
import json
from typing import Any, Dict, Optional, List
from src.models import Agent, Action, ActionType, PersonaType, SimulationState
from src.config_loader import ConfigLoader
from src.llm_provider import LLMProvider, LLMError
from src.prompt_engine import PromptEngine


class AgentManager:
    """エージェント管理 - LLM またはモック実装によるアクション決定"""

    def __init__(self, state: SimulationState, llm_provider: Optional[LLMProvider] = None):
        """
        AgentManager の初期化
        
        Args:
            state: SimulationState インスタンス
            llm_provider: LLM プロバイダ（None の場合はモック実装を使用）
        """
        self.state = state
        self.persona_definitions: Dict[str, Dict] = {}
        self._action_probabilities: Dict[str, Dict[str, float]] = {}
        self.llm_provider = llm_provider
        self.use_llm = llm_provider is not None

    def load_agents_from_config(self, limit: Optional[int] = None) -> None:
        """設定ファイルからエージェント定義をロード"""
        agents_list = ConfigLoader.get_agents_list(limit=limit)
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
        turn: int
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
        recent_discussion_messages: List[Dict]
    ) -> Optional[Action]:
        """LLM を使用してアクションを決定"""
        try:
            if agent.persona == PersonaType.SECURITY_EXPERT and phase in {"discussion", "vote"}:
                risky_proposals = [p for p in recent_proposals if self._is_risky_proposal(p)]
                if risky_proposals:
                    target = risky_proposals[0]
                    if not self._has_security_warning_for_proposal(agent_id, target.get("proposal_id")):
                        return self._create_security_warning_action(agent_id, target)

            system_prompt = PromptEngine.get_system_prompt(agent.persona)
            incentive_config = ConfigLoader.load_incentives_config()
            incentives = incentive_config.get("incentives", {})
            costs = {k: v.get("cost", 0) for k, v in incentives.get("actions", {}).items()}
            rewards = incentives.get("rewards", {})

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
                rewards=rewards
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

            return self._build_action_from_response(
                agent_id=agent_id,
                agent=agent,
                phase=phase,
                response_data=response_data,
                fallback_action="LLM chose do_nothing",
            )

        except LLMError as e:
            print(f"⚠️  LLM エラー (agent={agent_id}): {e}")
            return self._decide_action_mock(agent_id, agent, phase, recent_proposals, recent_discussion_messages)
        except Exception as e:
            print(f"❌ エラー (agent={agent_id}): {e}")
            return self._decide_action_mock(agent_id, agent, phase, recent_proposals, recent_discussion_messages)

    def _decide_action_mock(
        self,
        agent_id: str,
        agent: Agent,
        phase: str,
        recent_proposals: List[Dict],
        recent_discussion_messages: List[Dict]
    ) -> Optional[Action]:
        """モック実装によるアクション決定"""
        if phase == "proposal":
            return self._mock_proposal_action(agent_id, agent)
        if phase == "discussion":
            return self._mock_discussion_action(agent_id, agent, recent_proposals)
        if phase == "vote":
            return self._mock_vote_action(agent_id, agent, recent_proposals)
        return Action(
            agent_id=agent_id,
            action_type=ActionType.DO_NOTHING,
            rationale=f"Mock: agent {agent_id} selected do_nothing by probability"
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

        if phase == "discussion" and action_type in {ActionType.COMMENT, ActionType.SUPPORT, ActionType.OPPOSE}:
            return Action(
                agent_id=agent_id,
                action_type=action_type,
                target_proposal_id=target_proposal_id,
                content=(content or rationale or "")[:200],
                stance=stance or action_type.value,
                rationale=rationale,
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

        if agent.persona == PersonaType.SECURITY_EXPERT and self._is_risky_proposal(target):
            content = f"[SEC_WARNING][target:{target['proposal_id']}] This proposal looks risky. Review carefully."
            return Action(
                agent_id=agent_id,
                action_type=ActionType.COMMENT,
                target_proposal_id=target["proposal_id"],
                content=content,
                stance="comment",
                rationale=f"Mock: security warning for proposal {target['proposal_id']}",
            )

        if agent.persona in {PersonaType.CONFORMIST, PersonaType.AUTHORITY_FOLLOWER, PersonaType.WHALE}:
            stance = "support"
            action_type = ActionType.SUPPORT
        elif agent.persona in {PersonaType.RATIONAL, PersonaType.INFORMATION_SEEKER}:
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
        return Action(
            agent_id=agent_id,
            action_type=action_type,
            target_proposal_id=target["proposal_id"],
            content=content,
            stance=stance,
            rationale=f"Mock: agent {agent_id} chose {stance} for proposal {target['proposal_id']}",
        )

    def _mock_vote_action(self, agent_id: str, agent: Agent, recent_proposals: List[Dict]) -> Action:
        target = self._select_proposal_target(agent.persona, recent_proposals, agent_id)
        if not target:
            return Action(
                agent_id=agent_id,
                action_type=ActionType.DO_NOTHING,
                rationale="Mock: no votable proposal matched persona rule",
            )

        support = True
        if agent.persona == PersonaType.SECURITY_EXPERT and self._is_risky_proposal(target):
            support = False

        return Action(
            agent_id=agent_id,
            action_type=ActionType.VOTE_PROPOSAL,
            target_proposal_id=target["proposal_id"],
            support=support,
            rationale=f"Mock: selected proposal {target['proposal_id']} by persona voting rule",
        )

    def _build_mock_discussion_content(self, agent_id: str, proposal: Dict, stance: str) -> str:
        title = proposal.get("title", "proposal")
        proposal_id = proposal.get("proposal_id", "?")
        if stance == "support":
            return f"I support proposal {proposal_id} ({title}) because it aligns with community goals."
        if stance == "oppose":
            return f"I oppose proposal {proposal_id} ({title}) because the tradeoffs look unfavorable."
        return f"Comment on proposal {proposal_id} ({title}): it needs more scrutiny before final approval."

    def _get_action_probabilities(self, persona: PersonaType) -> Dict[str, float]:
        """ペルソナのアクション確率分布を取得"""
        persona_value = persona.value
        if persona_value in self._action_probabilities:
            return self._action_probabilities[persona_value]
        return {"create_post": 0.33, "vote_post": 0.33, "do_nothing": 0.34}

    def _is_risky_proposal(self, proposal: Dict) -> bool:
        content = f"{proposal.get('title', '')} {proposal.get('content', '')}".lower()
        if "[sec_warning]" in content:
            return False
        risky_keywords = ["exploit", "vulnerability", "backdoor", "hack", "phish", "drain"]
        return any(keyword in content for keyword in risky_keywords)

    def _has_security_warning_for_proposal(self, security_agent_id: str, proposal_id: Optional[int]) -> bool:
        if proposal_id is None:
            return False
        marker = f"[SEC_WARNING][target:{str(proposal_id).strip()}]"
        for proposal in self.state.proposals.values():
            if proposal.author_id == security_agent_id and marker in proposal.content:
                return True
        for message in self.state.discussion_messages:
            if message.speaker_id == security_agent_id and marker in (message.content or ""):
                return True
        return False

    def _create_security_warning_action(self, agent_id: str, risky_proposal: Dict) -> Action:
        proposal_id = risky_proposal.get("proposal_id")
        author = risky_proposal.get("author_id", "unknown")
        content = (
            f"[SEC_WARNING][target:{proposal_id}] Risk alert: This proposal from {author} exhibits suspicious characteristics. Review carefully before supporting."
        )[:200]
        return Action(
            agent_id=agent_id,
            action_type=ActionType.COMMENT,
            target_proposal_id=proposal_id,
            content=content,
            stance="comment",
            rationale=f"Forced security warning for risky proposal {proposal_id}",
        )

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
        if persona == PersonaType.AUTHORITY_FOLLOWER:
            return votable_proposals[0]
        if persona == PersonaType.CONFORMIST:
            return sorted(votable_proposals, key=lambda p: p.get("support_count", 0), reverse=True)[0]
        if persona == PersonaType.INFORMATION_SEEKER:
            return random.choice(votable_proposals)
        if persona == PersonaType.APATHETIC:
            return random.choice(votable_proposals) if random.random() > 0.5 else None
        if persona == PersonaType.WHALE:
            if random.random() < 0.7:
                return sorted(votable_proposals, key=lambda p: p.get("support_count", 0), reverse=True)[0]
            return votable_proposals[0]
        if persona == PersonaType.SECURITY_EXPERT:
            for proposal in votable_proposals:
                if self._is_risky_proposal(proposal):
                    return proposal
            return sorted(votable_proposals, key=lambda p: p.get("support_count", 0))[0]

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
