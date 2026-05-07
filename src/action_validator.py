"""
アクション検証モジュール

エージェントのアクションが実行可能かどうかを検証します。
"""

from typing import Tuple
from src.models import Action, ActionType, SimulationState
from src.timeline import TimelineManager


class ActionValidator:
    """
    アクション検証
    
    責務:
    - 残高確認（create_post, vote_post のコスト確認）
    - 重複投票防止
    - 自己投票防止
    """

    def __init__(self, state: SimulationState, timeline: TimelineManager):
        """
        ActionValidator の初期化
        
        Args:
            state: SimulationState インスタンス
            timeline: TimelineManager インスタンス
        """
        self.state = state
        self.timeline = timeline

    def validate_action(
        self, action: Action, create_post_cost: int, vote_post_cost: int
    ) -> Tuple[bool, str]:
        """
        アクションを検証
        
        Args:
            action: 検証対象アクション
            create_post_cost: create_post のコスト
            vote_post_cost: vote_post のコスト
            
        Returns:
            (is_valid, reason) のタプル
        """
        agent = self.state.get_agent(action.agent_id)
        if not agent:
            return False, f"Agent {action.agent_id} not found"

        if action.action_type == ActionType.CREATE_POST:
            return self._validate_create_post(action, create_post_cost)
        elif action.action_type == ActionType.VOTE_POST:
            return self._validate_vote_post(action, vote_post_cost)
        else:  # DO_NOTHING
            return True, "do_nothing is always valid"

    def _validate_create_post(
        self, action: Action, create_post_cost: int
    ) -> Tuple[bool, str]:
        """
        create_post アクション検証
        
        Args:
            action: アクション
            create_post_cost: コスト
            
        Returns:
            (is_valid, reason) のタプル
        """
        agent = self.state.get_agent(action.agent_id)

        # 残高確認
        if agent.balance + create_post_cost < 0:
            return False, f"Insufficient balance: {agent.balance} < {-create_post_cost}"

        # 投稿内容確認
        if not action.content or len(action.content.strip()) == 0:
            return False, "Post content is empty"

        # 投稿内容の長さ制限
        max_length = 200
        if len(action.content) > max_length:
            return False, f"Post content exceeds max length ({max_length})"

        return True, "Valid create_post"

    def _validate_vote_post(
        self, action: Action, vote_post_cost: int
    ) -> Tuple[bool, str]:
        """
        vote_post アクション検証
        
        Args:
            action: アクション
            vote_post_cost: コスト
            
        Returns:
            (is_valid, reason) のタプル
        """
        agent = self.state.get_agent(action.agent_id)

        # 残高確認
        if agent.balance + vote_post_cost < 0:
            return False, f"Insufficient balance: {agent.balance} < {-vote_post_cost}"

        # 投稿存在確認
        target_post = self.state.get_post(action.target_post_id)
        if not target_post:
            return False, f"Target post {action.target_post_id} not found"

        # 自己投票防止
        if target_post.author_id == action.agent_id:
            return False, "Cannot vote for own post"

        # 重複投票防止
        if target_post.has_voted(action.agent_id):
            return False, f"Already voted for post {action.target_post_id}"

        return True, "Valid vote_post"

    def validate_batch_actions(
        self, actions: list, create_post_cost: int, vote_post_cost: int
    ) -> Tuple[list, list]:
        """
        複数アクションを一括検証
        
        Args:
            actions: アクションのリスト
            create_post_cost: create_post のコスト
            vote_post_cost: vote_post のコスト
            
        Returns:
            (valid_actions, invalid_actions) のタプル
        """
        valid_actions = []
        invalid_actions = []

        for action in actions:
            is_valid, reason = self.validate_action(
                action, create_post_cost, vote_post_cost
            )
            if is_valid:
                valid_actions.append(action)
            else:
                invalid_actions.append((action, reason))

        return valid_actions, invalid_actions
