"""
アクション検証モジュール

エージェントのアクションが実行可能かどうかを検証します。
"""

from typing import Dict, Tuple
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
        self, action: Action, action_costs: Dict[str, int]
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

        if action.action_type in {ActionType.PROPOSE, ActionType.CREATE_POST}:
            return self._validate_proposal(action, action_costs)
        if action.action_type in {ActionType.COMMENT, ActionType.SUPPORT, ActionType.OPPOSE}:
            return self._validate_discussion_action(action, action_costs)
        if action.action_type in {ActionType.VOTE_PROPOSAL, ActionType.VOTE_POST}:
            return self._validate_vote_proposal(action, action_costs)
        return True, "do_nothing is always valid"

    def _get_cost(self, action: Action, action_costs: Dict[str, int], default_action_type: str) -> int:
        return int(action_costs.get(action.action_type.value, action_costs.get(default_action_type, 0)))

    def _validate_proposal(
        self, action: Action, action_costs: Dict[str, int]
    ) -> Tuple[bool, str]:
        """提案アクション検証"""
        agent = self.state.get_agent(action.agent_id)
        proposal_cost = self._get_cost(action, action_costs, "create_post")

        if agent.balance + proposal_cost < 0:
            return False, f"Insufficient balance: {agent.balance} < {-proposal_cost}"

        if not action.content or len(action.content.strip()) == 0:
            return False, "Proposal content is empty"

        max_length = 200
        if len(action.content) > max_length:
            return False, f"Proposal content exceeds max length ({max_length})"

        if not action.proposal_title or len(action.proposal_title.strip()) == 0:
            return False, "Proposal title is empty"

        if len(action.proposal_title) > 80:
            return False, "Proposal title exceeds max length (80)"

        return True, "Valid propose"

    def _validate_discussion_action(
        self, action: Action, action_costs: Dict[str, int]
    ) -> Tuple[bool, str]:
        """議論アクション検証"""
        proposal = self.state.get_proposal(action.target_proposal_id) if action.target_proposal_id else None
        if not proposal:
            return False, f"Target proposal {action.target_proposal_id} not found"

        discussion_cost = self._get_cost(action, action_costs, "comment")
        agent = self.state.get_agent(action.agent_id)
        if agent.balance + discussion_cost < 0:
            return False, f"Insufficient balance: {agent.balance} < {-discussion_cost}"

        if not action.content or len(action.content.strip()) == 0:
            return False, "Discussion content is empty"

        if len(action.content) > 200:
            return False, "Discussion content exceeds max length (200)"

        return True, f"Valid {action.action_type.value}"

    def _validate_vote_proposal(
        self, action: Action, action_costs: Dict[str, int]
    ) -> Tuple[bool, str]:
        """最終投票アクション検証"""
        agent = self.state.get_agent(action.agent_id)
        vote_cost = self._get_cost(action, action_costs, "vote_post")

        if agent.balance + vote_cost < 0:
            return False, f"Insufficient balance: {agent.balance} < {-vote_cost}"

        target_proposal = self.state.get_proposal(action.target_proposal_id)
        if not target_proposal:
            return False, f"Target proposal {action.target_proposal_id} not found"

        if target_proposal.has_voted(action.agent_id):
            return False, f"Already voted for proposal {action.target_proposal_id}"

        return True, "Valid vote_proposal"

    def validate_batch_actions(
        self, actions: list, action_costs: Dict[str, int]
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
            is_valid, reason = self.validate_action(action, action_costs)
            if is_valid:
                valid_actions.append(action)
            else:
                invalid_actions.append((action, reason))

        return valid_actions, invalid_actions
