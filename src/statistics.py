"""
統計計算モジュール

ジニ係数やハーフィンダール指数などの統計指標を計算します。
"""

from typing import Dict, List, Optional, TYPE_CHECKING
import math

if TYPE_CHECKING:
    from src.models import Agent


class StatisticsCalculator:
    """
    統計計算ユーティリティ
    """

    @staticmethod
    def calculate_gini_coefficient(values: List[int]) -> float:
        """
        ジニ係数を計算（不平等度指標）
        
        Args:
            values: 値のリスト（残高等）
            
        Returns:
            ジニ係数（0 = 完全平等、1 = 完全不平等）
        """
        if not values or sum(values) == 0:
            return 0.0

        n = len(values)
        sorted_values = sorted(values)
        cumsum = sum((i + 1) * v for i, v in enumerate(sorted_values))
        
        gini = (2 * cumsum) / (n * sum(sorted_values)) - (n + 1) / n
        return max(0.0, min(1.0, gini))

    @staticmethod
    def calculate_herfindahl_index(distribution: Dict[str, int]) -> float:
        """
        ハーフィンダール指数を計算（市場集中度）
        
        Args:
            distribution: {entity: count} の辞書
            
        Returns:
            ハーフィンダール指数（0 = 均等分布、1 = 完全集中）
        """
        total = sum(distribution.values())
        if total == 0:
            return 0.0

        hhi = sum((count / total) ** 2 for count in distribution.values())
        return hhi

    @staticmethod
    def calculate_entropy(distribution: Dict[str, int]) -> float:
        """
        シャノンエントロピーを計算（多様性指標）
        
        Args:
            distribution: {entity: count} の辞書
            
        Returns:
            エントロピー値（0 = 均一、log(n) = 最大多様性）
        """
        total = sum(distribution.values())
        if total == 0:
            return 0.0

        entropy = 0.0
        for count in distribution.values():
            if count > 0:
                p = count / total
                entropy -= p * math.log(p)

        return entropy

    @staticmethod
    def calculate_concentration_ratio(distribution: Dict[str, int], top_k: int = 3) -> float:
        """
        上位 k 者による集中度を計算
        
        Args:
            distribution: {entity: count} の辞書
            top_k: 上位何位までを集計するか
            
        Returns:
            上位 k 者による集計度（0-1）
        """
        total = sum(distribution.values())
        if total == 0:
            return 0.0

        sorted_counts = sorted(distribution.values(), reverse=True)
        top_sum = sum(sorted_counts[:top_k])

        return top_sum / total

    @staticmethod
    def compute_opinion_distribution(agents: Dict[str, "Agent"]) -> Optional[Dict[str, float]]:
        """
        エージェント群の意見分布（分極度）を計算。

        Returns:
            {"mean_opinion": 平均意見値, "std_dev": 標準偏差, "polarization_index": 分極度(0〜1)}
            または全エージェントに意見が1つもない場合 None
        """
        all_opinions = []
        for agent in agents.values():
            for state in agent.opinions.values():
                all_opinions.append(state.opinion)

        if not all_opinions:
            return None

        n = len(all_opinions)
        mean = sum(all_opinions) / n
        variance = sum((v - mean) ** 2 for v in all_opinions) / n
        std_dev = math.sqrt(variance)

        polarization_index = min(1.0, std_dev * 2.0)

        return {
            "mean_opinion": round(mean, 4),
            "std_dev": round(std_dev, 4),
            "polarization_index": round(polarization_index, 4),
        }

    @staticmethod
    def calculate_statistics_summary(
        balances: Dict[str, int],
        posting_dist: Dict[str, int],
        voting_dist: Dict[str, int]
    ) -> Dict:
        """
        複合統計サマリーを計算
        
        Args:
            balances: {agent_id: balance} の辞書
            posting_dist: {agent_id: post_count} の辞書
            voting_dist: {agent_id: vote_count} の辞書
            
        Returns:
            統計サマリー辞書
        """
        balance_values = list(balances.values())

        return {
            "balance": {
                "mean": sum(balance_values) / len(balance_values) if balance_values else 0,
                "median": sorted(balance_values)[len(balance_values) // 2] if balance_values else 0,
                "min": min(balance_values) if balance_values else 0,
                "max": max(balance_values) if balance_values else 0,
                "std_dev": StatisticsCalculator._calculate_std_dev(balance_values),
                "gini": StatisticsCalculator.calculate_gini_coefficient(balance_values),
            },
            "posting": {
                "hhi": StatisticsCalculator.calculate_herfindahl_index(posting_dist),
                "entropy": StatisticsCalculator.calculate_entropy(posting_dist),
                "cr3": StatisticsCalculator.calculate_concentration_ratio(posting_dist, 3),
            },
            "voting": {
                "hhi": StatisticsCalculator.calculate_herfindahl_index(voting_dist),
                "entropy": StatisticsCalculator.calculate_entropy(voting_dist),
                "cr3": StatisticsCalculator.calculate_concentration_ratio(voting_dist, 3),
            },
        }

    @staticmethod
    def _calculate_std_dev(values: List[float]) -> float:
        """
        標準偏差を計算
        
        Args:
            values: 値のリスト
            
        Returns:
            標準偏差
        """
        if not values or len(values) < 2:
            return 0.0

        mean = sum(values) / len(values)
        variance = sum((v - mean) ** 2 for v in values) / len(values)
        return math.sqrt(variance)

    @staticmethod
    def identify_power_dynamics(
        posting_dist: Dict[str, int],
        voting_dist: Dict[str, int],
        balances: Dict[str, int]
    ) -> Dict:
        """
        権力動学（権力集中パターン）を分析
        
        Args:
            posting_dist: {agent_id: post_count} の辞書
            voting_dist: {agent_id: vote_count} の辞書
            balances: {agent_id: balance} の辞書
            
        Returns:
            権力動学分析結果
        """
        # 最富裕層と最貧困層
        sorted_balances = sorted(balances.items(), key=lambda x: x[1], reverse=True)
        richest = sorted_balances[0] if sorted_balances else ("N/A", 0)
        poorest = sorted_balances[-1] if sorted_balances else ("N/A", 0)

        # 最活発な投稿者・投票者
        if posting_dist:
            top_poster = max(posting_dist.items(), key=lambda x: x[1])
        else:
            top_poster = ("N/A", 0)

        if voting_dist:
            top_voter = max(voting_dist.items(), key=lambda x: x[1])
        else:
            top_voter = ("N/A", 0)

        return {
            "richest_agent": richest[0],
            "richest_balance": richest[1],
            "poorest_agent": poorest[0],
            "poorest_balance": poorest[1],
            "balance_ratio": richest[1] / poorest[1] if poorest[1] > 0 else float("inf"),
            "top_poster": top_poster[0],
            "top_poster_count": top_poster[1],
            "top_voter": top_voter[0],
            "top_voter_count": top_voter[1],
        }
