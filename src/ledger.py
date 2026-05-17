"""
トークン台帳管理モジュール

エージェントの残高（balance）とレピュテーション（reputation）を中央管理し、
すべてのトランザクション（コスト・報酬・ペナルティ）を記録します。
スマートコントラクトのロジックに相当します。
"""

from typing import Dict, List, Optional, Tuple
from src.models import (
    Agent, Transaction, TransactionType, PersonaType, OpinionParams, SimulationState, PERSONA_DEFAULT_PARAMS
)


class Ledger:
    """
    トークン台帳（スマートコントラクト相当）
    
    責務:
    - エージェントの残高・レピュテーション管理
    - すべてのトランザクション記録（監査ログ）
    - ペナルティ・報酬の自動実行
    """

    def __init__(self, state: SimulationState):
        """
        Ledger の初期化
        
        Args:
            state: SimulationState インスタンス
        """
        self.state = state

    def initialize_agents(
        self,
        agent_definitions: List[Dict],
        initial_balance: int = 100,
        initial_reputation: int = 50
    ) -> None:
        """
        エージェントの初期化と登録
        
        Args:
            agent_definitions: エージェント定義リスト（agents_config.json から）
            initial_balance: 初期トークン残高
            initial_reputation: 初期レピュテーション
        """
        for agent_def in agent_definitions:
            bal = agent_def.get("initial_balance", initial_balance)
            rep = agent_def.get("initial_reputation", initial_reputation)

            persona = PersonaType(agent_def["persona"])
            params_dict = agent_def.get("opinion_params", {})

            defaults = PERSONA_DEFAULT_PARAMS.get(persona, OpinionParams())
            opinion_params = OpinionParams(
                alpha=params_dict.get("alpha", defaults.alpha),
                beta=params_dict.get("beta", defaults.beta),
                gamma=params_dict.get("gamma", defaults.gamma),
                lambda_=params_dict.get("lambda", defaults.lambda_),
                w_sys=params_dict.get("w_sys", defaults.w_sys),
                w_sns=params_dict.get("w_sns", defaults.w_sns),
                b=params_dict.get("b", defaults.b),
                default_anxiety=params_dict.get("default_anxiety", defaults.default_anxiety),
                default_conformity=params_dict.get("default_conformity", defaults.default_conformity),
            )

            mock_emotion = agent_def.get("mock_emotion", {})
            if "anxiety" in mock_emotion:
                opinion_params.default_anxiety = mock_emotion["anxiety"]
            if "conformity" in mock_emotion:
                opinion_params.default_conformity = mock_emotion["conformity"]

            agent = Agent(
                agent_id=agent_def["agent_id"],
                persona=persona,
                balance=bal,
                reputation=rep,
                consecutive_inaction=0,
                opinion_params=opinion_params,
            )
            self.state.add_agent(agent)

    def apply_cost(
        self,
        turn: int,
        agent_id: str,
        cost: int,
        reason: str,
        tx_type: TransactionType
    ) -> bool:
        """
        コストを適用（残高から引く）
        
        Args:
            turn: 現在のターン
            agent_id: エージェントID
            cost: コスト額（負数）
            reason: 実行理由
            tx_type: トランザクションタイプ
            
        Returns:
            成功時 True、残高不足時 False
        """
        agent = self.state.get_agent(agent_id)
        if not agent:
            return False

        if agent.balance + cost < 0:  # 残高不足チェック
            return False

        # 残高変更
        agent.balance += cost

        # トランザクション記録
        tx = Transaction(
            turn=turn,
            agent_id=agent_id,
            tx_type=tx_type,
            amount=cost,
            reason=reason
        )
        self.state.add_transaction(tx)

        return True

    def apply_reward(
        self,
        turn: int,
        agent_id: str,
        reward: int,
        reason: str,
        tx_type: TransactionType
    ) -> bool:
        """
        報酬を適用（残高に加える）
        
        Args:
            turn: 現在のターン
            agent_id: エージェントID
            reward: 報酬額（正数）
            reason: 実行理由
            tx_type: トランザクションタイプ
            
        Returns:
            成功時 True、エージェント不在時 False
        """
        agent = self.state.get_agent(agent_id)
        if not agent:
            return False

        # 残高変更
        agent.balance += reward

        # トランザクション記録
        tx = Transaction(
            turn=turn,
            agent_id=agent_id,
            tx_type=tx_type,
            amount=reward,
            reason=reason
        )
        self.state.add_transaction(tx)

        return True

    def apply_reputation_change(
        self,
        agent_id: str,
        delta: int,
        reason: str
    ) -> bool:
        """
        レピュテーション変更
        
        Args:
            agent_id: エージェントID
            delta: 変更量（負数で低下）
            reason: 実行理由
            
        Returns:
            成功時 True
        """
        agent = self.state.get_agent(agent_id)
        if not agent:
            return False

        agent.reputation = max(0, min(100, agent.reputation + delta))
        return True

    def apply_slashing(
        self,
        turn: int,
        agent_id: str,
        slashing_amount: int,
        reputation_penalty: int,
        reason: str
    ) -> bool:
        """
        ペナルティ（Slashing）を実行：残高の一部没収 + レピュテーション低下
        
        Args:
            turn: 現在のターン
            agent_id: エージェントID
            slashing_amount: 没収金額（正数）
            reputation_penalty: レピュテーション低下量（正数）
            reason: 実行理由
            
        Returns:
            成功時 True
        """
        agent = self.state.get_agent(agent_id)
        if not agent:
            return False

        # 残高没収（ただし非負を保持）
        actual_slashing = min(abs(slashing_amount), agent.balance)
        agent.balance -= actual_slashing

        # レピュテーション低下
        agent.reputation = max(0, agent.reputation - abs(reputation_penalty))

        # トランザクション記録
        tx = Transaction(
            turn=turn,
            agent_id=agent_id,
            tx_type=TransactionType.PENALTY_SLASHING,
            amount=-actual_slashing,
            reason=reason
        )
        self.state.add_transaction(tx)

        return True

    def increment_inaction_counter(self, agent_id: str) -> None:
        """
        エージェントの無活動カウンターをインクリメント
        
        Args:
            agent_id: エージェントID
        """
        agent = self.state.get_agent(agent_id)
        if agent:
            agent.consecutive_inaction += 1

    def reset_inaction_counter(self, agent_id: str) -> None:
        """
        エージェントの無活動カウンターをリセット
        
        Args:
            agent_id: エージェントID
        """
        agent = self.state.get_agent(agent_id)
        if agent:
            agent.consecutive_inaction = 0

    def get_agent_state(self, agent_id: str) -> Optional[Dict]:
        """
        エージェント状態を取得（監査用）
        
        Args:
            agent_id: エージェントID
            
        Returns:
            エージェント状態辞書、存在しない場合 None
        """
        agent = self.state.get_agent(agent_id)
        if not agent:
            return None
        return agent.to_dict()

    def get_all_states(self) -> Dict[str, Dict]:
        """
        全エージェント状態を取得（ジニ係数計算等に使用）
        
        Returns:
            {agent_id: agent_state} の辞書
        """
        return {
            agent_id: agent.to_dict()
            for agent_id, agent in self.state.agents.items()
        }

    def get_transaction_log(self, agent_id: Optional[str] = None) -> List[Dict]:
        """
        トランザクションログを取得
        
        Args:
            agent_id: 特定のエージェントのみフィルタ（None = 全て）
            
        Returns:
            トランザクション辞書のリスト
        """
        transactions = self.state.transactions
        if agent_id:
            transactions = [tx for tx in transactions if tx.agent_id == agent_id]
        return [tx.to_dict() for tx in transactions]

    def get_balance_distribution(self) -> Dict[str, int]:
        """
        残高分布を取得（ジニ係数計算用）
        
        Returns:
            {agent_id: balance} の辞書
        """
        return {
            agent_id: agent.balance
            for agent_id, agent in self.state.agents.items()
        }

    def calculate_gini_coefficient(self) -> float:
        """
        ジニ係数を計算（ラッパー: StatisticsCalculator を使用）
        """
        balances = list(self.get_balance_distribution().values())
        from src.statistics import StatisticsCalculator
        return StatisticsCalculator.calculate_gini_coefficient(balances)

    def validate_action_cost(self, agent_id: str, cost: int) -> bool:
        """
        アクション実行可能性を検証（残高確認）
        
        Args:
            agent_id: エージェントID
            cost: アクションコスト（負数）
            
        Returns:
            実行可能時 True
        """
        agent = self.state.get_agent(agent_id)
        if not agent:
            return False
        return agent.balance + cost >= 0

    def get_rich_agents(self, top_n: int = 3) -> List[Tuple[str, int]]:
        """
        最も裕福なエージェントを取得
        
        Args:
            top_n: 上位何位まで取得するか
            
        Returns:
            [(agent_id, balance), ...] のリスト
        """
        balances = self.get_balance_distribution()
        return sorted(balances.items(), key=lambda x: x[1], reverse=True)[:top_n]

    def get_poor_agents(self, bottom_n: int = 3) -> List[Tuple[str, int]]:
        """
        最も貧困なエージェントを取得
        
        Args:
            bottom_n: 下位何位まで取得するか
            
        Returns:
            [(agent_id, balance), ...] のリスト
        """
        balances = self.get_balance_distribution()
        return sorted(balances.items(), key=lambda x: x[1])[:bottom_n]

    def get_inaction_candidates(self, threshold: int) -> List[str]:
        """
        ペナルティ対象候補（無活動カウンター >= threshold）を取得
        
        Args:
            threshold: 無活動閾値
            
        Returns:
            該当するエージェントIDのリスト
        """
        return [
            agent_id
            for agent_id, agent in self.state.agents.items()
            if agent.consecutive_inaction >= threshold
        ]
