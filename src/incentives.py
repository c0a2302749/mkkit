"""
インセンティブエンジンモジュール

報酬・ペナルティのロジックを実装します。
スマートコントラクトのビジネスロジック部分に相当します。
"""

from typing import Dict, List, Tuple
from src.models import SimulationState, TransactionType
from src.ledger import Ledger
from src.timeline import TimelineManager


class IncentiveEngine:
    """
    インセンティブエンジン
    
    責務:
    - 投稿著者への報酬分配
    - 投票者へのキュレーション報酬
    - フリーライダーへのペナルティ（Slashing）
    """

    def __init__(
        self,
        state: SimulationState,
        ledger: Ledger,
        timeline: TimelineManager
    ):
        """
        IncentiveEngine の初期化
        
        Args:
            state: SimulationState インスタンス
            ledger: Ledger インスタンス
            timeline: TimelineManager インスタンス
        """
        self.state = state
        self.ledger = ledger
        self.timeline = timeline

    def distribute_creation_rewards(
        self,
        turn: int,
        vote_reward_threshold: int = 5,
        reward_per_vote: float = 0.5
    ) -> Dict[str, int]:
        """
        投稿著者への報酬を分配
        投票数が閾値以上の投稿著者に報酬を付与（1回限り）
        
        Args:
            turn: 現在のターン
            vote_reward_threshold: 報酬発生最小投票数
            reward_per_vote: 1投票あたりの報酬
            
        Returns:
            {author_id: reward_amount} の辞書
        """
        rewards = {}

        for proposal in self.state.proposals.values():
            # 既に報酬配布済みならスキップ
            if proposal.reward_distributed_turn is not None:
                continue

            vote_count = proposal.get_vote_count()

            if vote_count >= vote_reward_threshold:
                author_id = proposal.author_id
                reward_amount = int(vote_count * reward_per_vote)

                # 報酬付与
                self.ledger.apply_reward(
                    turn=turn,
                    agent_id=author_id,
                    reward=reward_amount,
                    reason=f"Reward for proposal {proposal.proposal_id} with {vote_count} votes",
                    tx_type=TransactionType.REWARD_PROPOSAL_AUTHOR
                )

                rewards[author_id] = rewards.get(author_id, 0) + reward_amount
                
                # 報酬配布済みマークを設定
                proposal.reward_distributed_turn = turn

        return rewards

    def distribute_curation_rewards(
        self,
        turn: int,
        vote_reward_threshold: int = 5,
        curation_reward: int = 1
    ) -> Dict[str, int]:
        """
        投票者へのキュレーション報酬を分配
        高投票に貢献した投票者に報酬を付与（1回限り）
        
        Args:
            turn: 現在のターン
            vote_reward_threshold: キュレーション報酬発生最小投票数
            curation_reward: キュレーション報酬額
            
        Returns:
            {voter_id: reward_amount} の辞書
        """
        rewards = {}

        for proposal in self.state.proposals.values():
            # 既に報酬配布済みならスキップ
            if proposal.reward_distributed_turn is not None:
                continue

            if proposal.get_vote_count() >= vote_reward_threshold:
                # この提案に投票した全投票者に報酬
                supporters = proposal.get_supporters()
                opponents = proposal.get_opponents()
                for voter_id in supporters + opponents:
                    self.ledger.apply_reward(
                        turn=turn,
                        agent_id=voter_id,
                        reward=curation_reward,
                        reason=f"Curation reward for voting on proposal {proposal.proposal_id}",
                        tx_type=TransactionType.REWARD_PROPOSAL_SUPPORTER
                    )

                    rewards[voter_id] = rewards.get(voter_id, 0) + curation_reward
                
                # 報酬配布済みマークを設定（投稿著者報酬と同時にマーク）
                proposal.reward_distributed_turn = turn

        return rewards

    def apply_inaction_penalties(
        self,
        turn: int,
        inaction_threshold: int = 2,
        reputation_penalty: int = 10,
        slashing_amount: int = 20
    ) -> Dict[str, Tuple[int, int]]:
        """
        無活動フリーライダーにペナルティを適用
        連続無活動が閾値を超えたエージェントに punishment を実施
        
        Args:
            turn: 現在のターン
            inaction_threshold: ペナルティ対象の無活動カウンター閾値
            reputation_penalty: reputation 低下量
            slashing_amount: 没収トークン額
            
        Returns:
            {agent_id: (reputation_delta, balance_delta)} の辞書
        """
        penalties = {}

        inaction_candidates = self.ledger.get_inaction_candidates(inaction_threshold)

        for agent_id in inaction_candidates:
            # Slashing を実行
            self.ledger.apply_slashing(
                turn=turn,
                agent_id=agent_id,
                slashing_amount=slashing_amount,
                reputation_penalty=reputation_penalty,
                reason=f"Inaction penalty: {inaction_threshold}+ consecutive turns of do_nothing"
            )

            agent = self.state.get_agent(agent_id)
            if agent:
                penalties[agent_id] = (-reputation_penalty, -slashing_amount)

        return penalties

    def finalize_turn_incentives(
        self,
        turn: int,
        vote_reward_threshold: int = 5,
        reward_per_vote: float = 0.5,
        curation_reward: int = 1,
        inaction_threshold: int = 5,
        reputation_penalty: int = 10,
        slashing_amount: int = 20
    ) -> Dict[str, Dict]:
        """
        ターン末にすべてのインセンティブを確定
        
        Args:
            turn: 現在のターン
            vote_reward_threshold: 報酬閾値
            reward_per_vote: 投稿報酬レート
            curation_reward: キュレーション報酬額
            inaction_threshold: ペナルティ対象閾値
            reputation_penalty: reputation ペナルティ
            slashing_amount: slashing 額
            
        Returns:
            {agent_id: {creation_reward, curation_reward, penalties}} の辞書
        """
        summary = {}

        # 1. 投稿著者への報酬
        creation_rewards = self.distribute_creation_rewards(
            turn, vote_reward_threshold, reward_per_vote
        )

        # 2. 投票者へのキュレーション報酬
        curation_rewards = self.distribute_curation_rewards(
            turn, vote_reward_threshold, curation_reward
        )

        # 3. 無活動ペナルティ
        inaction_penalties = self.apply_inaction_penalties(
            turn, inaction_threshold, reputation_penalty, slashing_amount
        )

        # サマリーを構築
        all_agents = set(self.state.agents.keys())
        for agent_id in all_agents:
            summary[agent_id] = {
                "creation_reward": creation_rewards.get(agent_id, 0),
                "curation_reward": curation_rewards.get(agent_id, 0),
                "inaction_penalty": inaction_penalties.get(agent_id, (0, 0)),
            }

        return summary

    def get_incentive_summary(self, agent_id: str, turn: int) -> Dict:
        """
        特定エージェントのインセンティブサマリーを取得
        
        Args:
            agent_id: エージェントID
            turn: ターン（このターンのトランザクションをフィルタ）
            
        Returns:
            サマリー辞書
        """
        agent = self.state.get_agent(agent_id)
        if not agent:
            return {}

        # このターンのトランザクションをフィルタ
        turn_transactions = [
            tx for tx in self.state.transactions
            if tx.turn == turn and tx.agent_id == agent_id
        ]

        summary = {
            "agent_id": agent_id,
            "turn": turn,
            "current_balance": agent.balance,
            "current_reputation": agent.reputation,
            "consecutive_inaction": agent.consecutive_inaction,
            "transactions": [tx.to_dict() for tx in turn_transactions],
        }

        return summary
