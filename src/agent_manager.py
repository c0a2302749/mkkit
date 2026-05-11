"""
エージェント管理モジュール

各エージェントのペルソナ定義を管理し、LLM またはモック実装によるアクション決定を行います。
"""

import random
import asyncio
import json
from typing import Dict, Optional, List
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
        recent_posts: List[Dict],
        agent_balance: int,
        turn: int
    ) -> Optional[Action]:
        """エージェントのアクションを決定（LLM またはモック実装）"""
        agent = self.state.get_agent(agent_id)
        if not agent:
            return None

        if self.use_llm and self.llm_provider:
            return await self._decide_action_with_llm(agent_id, agent, recent_posts)
        else:
            return self._decide_action_mock(agent_id, agent, recent_posts)

    async def _decide_action_with_llm(
        self,
        agent_id: str,
        agent: Agent,
        recent_posts: List[Dict]
    ) -> Optional[Action]:
        """LLM を使用してアクションを決定"""
        try:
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
                recent_posts=recent_posts,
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
                return self._decide_action_mock(agent_id, agent, recent_posts)

            action_type_str = response_data.get("action", "do_nothing")
            try:
                action_type = ActionType[action_type_str.upper()]
            except (KeyError, AttributeError):
                return self._decide_action_mock(agent_id, agent, recent_posts)

            if action_type == ActionType.CREATE_POST:
                content = response_data.get("content", f"Post by {agent_id}")[:200]
                return Action(
                    agent_id=agent_id,
                    action_type=ActionType.CREATE_POST,
                    content=content
                )
            elif action_type == ActionType.VOTE_POST:
                target_post_id = response_data.get("target_post_id")
                if target_post_id:
                    return Action(
                        agent_id=agent_id,
                        action_type=ActionType.VOTE_POST,
                        target_post_id=target_post_id
                    )
            return Action(agent_id=agent_id, action_type=ActionType.DO_NOTHING)

        except LLMError as e:
            print(f"⚠️  LLM エラー (agent={agent_id}): {e}")
            return self._decide_action_mock(agent_id, agent, recent_posts)
        except Exception as e:
            print(f"❌ エラー (agent={agent_id}): {e}")
            return self._decide_action_mock(agent_id, agent, recent_posts)

    def _decide_action_mock(
        self,
        agent_id: str,
        agent: Agent,
        recent_posts: List[Dict]
    ) -> Optional[Action]:
        """モック実装によるアクション決定"""
        action_probs = self._get_action_probabilities(agent.persona)
        action_type = random.choices(
            list(ActionType),
            weights=[
                action_probs.get(ActionType.CREATE_POST.value, 0.33),
                action_probs.get(ActionType.VOTE_POST.value, 0.33),
                action_probs.get(ActionType.DO_NOTHING.value, 0.34),
            ]
        )[0]

        if action_type == ActionType.CREATE_POST:
            return self._create_post_action(agent_id)
        elif action_type == ActionType.VOTE_POST:
            return self._vote_post_action(agent_id, recent_posts)
        else:
            return Action(agent_id=agent_id, action_type=ActionType.DO_NOTHING)

    def _get_action_probabilities(self, persona: PersonaType) -> Dict[str, float]:
        """ペルソナのアクション確率分布を取得"""
        persona_value = persona.value
        if persona_value in self._action_probabilities:
            return self._action_probabilities[persona_value]
        return {"create_post": 0.33, "vote_post": 0.33, "do_nothing": 0.34}

    def _create_post_action(self, agent_id: str) -> Action:
        """投稿作成アクションを生成"""
        persona = self.state.get_agent(agent_id).persona.value
        content = f"[Agent {persona}] Contribution from {agent_id}"
        return Action(
            agent_id=agent_id,
            action_type=ActionType.CREATE_POST,
            content=content
        )

    def _vote_post_action(
        self, agent_id: str, recent_posts: List[Dict]
    ) -> Optional[Action]:
        """投票アクションを生成"""
        if not recent_posts:
            return Action(agent_id=agent_id, action_type=ActionType.DO_NOTHING)

        agent = self.state.get_agent(agent_id)
        target_post = self._select_vote_target(agent.persona, recent_posts, agent_id)

        if not target_post:
            return Action(agent_id=agent_id, action_type=ActionType.DO_NOTHING)

        return Action(
            agent_id=agent_id,
            action_type=ActionType.VOTE_POST,
            target_post_id=target_post["post_id"]
        )

    def _select_vote_target(
        self, persona: PersonaType, recent_posts: List[Dict], agent_id: str
    ) -> Optional[Dict]:
        """ペルソナに応じた投票対象を選択"""
        if not recent_posts:
            return None

        votable_posts = [p for p in recent_posts if agent_id not in p.get("voters", [])]
        if not votable_posts:
            return None

        if persona == PersonaType.RATIONAL:
            return random.choice(votable_posts[:len(votable_posts)//2 + 1])
        elif persona == PersonaType.AUTHORITY_FOLLOWER:
            return votable_posts[0] if votable_posts else None
        elif persona == PersonaType.CONFORMIST:
            sorted_by_votes = sorted(votable_posts, key=lambda p: p.get("vote_count", 0), reverse=True)
            return sorted_by_votes[0]
        elif persona == PersonaType.INFORMATION_SEEKER:
            return random.choice(votable_posts)
        elif persona == PersonaType.APATHETIC:
            return random.choice(votable_posts) if random.random() > 0.5 else None

        elif persona == PersonaType.WHALE:
            # Whale prefers high-impact targets (popular posts) but may also push influence by voting early.
            # Choose top post by votes or, with some probability, the most recent to sway trends.
            if random.random() < 0.7:
                sorted_by_votes = sorted(votable_posts, key=lambda p: p.get("vote_count", 0), reverse=True)
                return sorted_by_votes[0]
            else:
                return votable_posts[0]

        elif persona == PersonaType.SECURITY_EXPERT:
            # Security expert prefers to vote against risky/low-quality posts: pick posts with low vote_count
            # or posts containing keywords that suggest risk. If none, act conservatively.
            risky_keywords = ["exploit", "vulnerability", "backdoor", "hack", "phish"]
            for p in votable_posts:
                content = p.get("content", "").lower()
                if any(k in content for k in risky_keywords):
                    return p
            # otherwise prefer posts with low support to flag or downvote (here we select the min-vote post)
            sorted_by_votes_asc = sorted(votable_posts, key=lambda p: p.get("vote_count", 0))
            return sorted_by_votes_asc[0]

        return random.choice(votable_posts)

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
