"""
エージェント管理モジュール

各エージェントのペルソナ定義を管理し、モック実装によるアクション決定を行います。
実装当初は固定確率分布に基づくアクション選択を行い、
後の段階で LLM を統合することを想定しています。
"""

import random
from typing import Dict, Optional, List
from src.models import (
    Agent, Action, ActionType, PersonaType, SimulationState
)
from src.config_loader import ConfigLoader


class AgentManager:
    """
    エージェント管理
    
    責務:
    - エージェントペルソナの定義・ロード
    - モック LLM に基づくアクション決定
    - アクションの妥当性判定
    """

    def __init__(self, state: SimulationState):
        """
        AgentManager の初期化
        
        Args:
            state: SimulationState インスタンス
        """
        self.state = state
        self.persona_definitions: Dict[str, Dict] = {}
        self._action_probabilities: Dict[str, Dict[str, float]] = {}

    def load_agents_from_config(self, limit: Optional[int] = None) -> None:
        """
        設定ファイルからエージェント定義をロード
        
        Args:
            limit: ロード最大数（None = 全て）
        """
        agents_list = ConfigLoader.get_agents_list(limit=limit)
        
        for agent_def in agents_list:
            agent_id = agent_def["agent_id"]
            persona = agent_def["persona"]
            
            self.persona_definitions[agent_id] = agent_def
            self._action_probabilities[persona] = agent_def.get(
                "action_probabilities", {}
            )

    def decide_action(
        self,
        agent_id: str,
        recent_posts: List[Dict],
        agent_balance: int,
        turn: int
    ) -> Optional[Action]:
        """
        エージェントのアクションを決定（モック実装）
        
        Args:
            agent_id: エージェントID
            recent_posts: 直近投稿リスト（文脈）
            agent_balance: エージェント現在残高
            turn: 現在のターン
            
        Returns:
            決定されたアクション、またはエラー時 None
        """
        agent = self.state.get_agent(agent_id)
        if not agent:
            return None

        # ペルソナに基づくアクション確率を取得
        action_probs = self._get_action_probabilities(agent.persona)

        # 確率に基づいてアクションを選択
        action_type = random.choices(
            list(ActionType),
            weights=[
                action_probs.get(ActionType.CREATE_POST.value, 0.33),
                action_probs.get(ActionType.VOTE_POST.value, 0.33),
                action_probs.get(ActionType.DO_NOTHING.value, 0.34),
            ]
        )[0]

        # アクションの詳細を決定
        action = None
        if action_type == ActionType.CREATE_POST:
            action = self._create_post_action(agent_id, turn)
        elif action_type == ActionType.VOTE_POST:
            action = self._vote_post_action(agent_id, recent_posts)
        else:  # DO_NOTHING
            action = Action(
                agent_id=agent_id,
                action_type=ActionType.DO_NOTHING
            )

        return action

    def _get_action_probabilities(
        self, persona: PersonaType
    ) -> Dict[str, float]:
        """
        ペルソナのアクション確率分布を取得
        
        Args:
            persona: ペルソナタイプ
            
        Returns:
            {action_name: probability} の辞書
        """
        persona_value = persona.value
        
        if persona_value in self._action_probabilities:
            return self._action_probabilities[persona_value]

        # デフォルト: 均等分布
        return {
            "create_post": 0.33,
            "vote_post": 0.33,
            "do_nothing": 0.34,
        }

    def _create_post_action(self, agent_id: str, turn: int) -> Action:
        """
        投稿作成アクションを生成（モック内容）
        
        Args:
            agent_id: エージェントID
            turn: 現在のターン
            
        Returns:
            create_post アクション
        """
        # モック投稿内容（簡略版）
        persona = self.state.get_agent(agent_id).persona.value
        content = f"[Agent {persona}-{agent_id[-1]}] Opinion at turn {turn}"

        return Action(
            agent_id=agent_id,
            action_type=ActionType.CREATE_POST,
            content=content
        )

    def _vote_post_action(
        self, agent_id: str, recent_posts: List[Dict]
    ) -> Optional[Action]:
        """
        投票アクションを生成
        
        Args:
            agent_id: エージェントID
            recent_posts: 直近投稿リスト（文脈）
            
        Returns:
            vote_post アクション、またはポストがない場合 None
        """
        if not recent_posts:
            # 投稿がない場合は投票できない
            return Action(
                agent_id=agent_id,
                action_type=ActionType.DO_NOTHING
            )

        agent = self.state.get_agent(agent_id)
        persona = agent.persona

        # ペルソナに応じた投票対象選択戦略
        target_post = self._select_vote_target(persona, recent_posts, agent_id)

        if not target_post:
            return Action(
                agent_id=agent_id,
                action_type=ActionType.DO_NOTHING
            )

        return Action(
            agent_id=agent_id,
            action_type=ActionType.VOTE_POST,
            target_post_id=target_post["post_id"]
        )

    def _select_vote_target(
        self, persona: PersonaType, recent_posts: List[Dict], agent_id: str
    ) -> Optional[Dict]:
        """
        ペルソナに応じた投票対象を選択
        
        Args:
            persona: ペルソナタイプ
            recent_posts: 直近投稿リスト
            agent_id: エージェントID
            
        Returns:
            対象投稿、または選択不可能な場合 None
        """
        if not recent_posts:
            return None

        # 投票済みでない投稿のみフィルタ
        votable_posts = [
            p for p in recent_posts
            if agent_id not in p.get("voters", [])
        ]

        if not votable_posts:
            return None

        if persona == PersonaType.RATIONAL:
            # A型: 投票数が多めの投稿を選択（バランス型）
            return random.choice(votable_posts[:len(votable_posts)//2 + 1])

        elif persona == PersonaType.AUTHORITY_FOLLOWER:
            # B型: 最新投稿（最初の1-2件）に集中
            return votable_posts[0] if votable_posts else None

        elif persona == PersonaType.CONFORMIST:
            # C型: 投票数の多い投稿に追従
            if votable_posts:
                sorted_by_votes = sorted(
                    votable_posts,
                    key=lambda p: p.get("vote_count", 0),
                    reverse=True
                )
                return sorted_by_votes[0]

        elif persona == PersonaType.INFORMATION_SEEKER:
            # D型: ランダムに選択（多様な投稿を探索）
            return random.choice(votable_posts)

        elif persona == PersonaType.APATHETIC:
            # E型: 低確率でランダム選択（興味なし）
            return random.choice(votable_posts) if random.random() > 0.5 else None

        return random.choice(votable_posts)

    def get_persona_description(self, agent_id: str) -> Optional[str]:
        """
        エージェントのペルソナ説明を取得
        
        Args:
            agent_id: エージェントID
            
        Returns:
            ペルソナ説明文、存在しない場合 None
        """
        if agent_id in self.persona_definitions:
            return self.persona_definitions[agent_id].get("description", "")
        return None

    def get_all_agents_summary(self) -> List[Dict]:
        """
        全エージェントのサマリーを取得
        
        Returns:
            {agent_id, persona, description} のリスト
        """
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
        """
        乱数生成器のシードをリセット（再現性確保用）
        
        Args:
            seed: シード値（None = ランダム）
        """
        random.seed(seed)
