"""
統計ログモジュール

各ターン末の統計（残高分布、ジニ係数、投票集中度、意見動学指標等）を CSV に記録します。
分析・可視化用です。
"""

import math
from typing import List, Dict, Any, Optional
from pathlib import Path
import csv
from src.statistics import StatisticsCalculator


class StatisticsLogger:
    """
    ターン末統計を CSV に記録
    """

    @staticmethod
    def save_statistics_log(
        stats_per_turn: List[Dict],
        filename: str = "statistics_per_turn.csv"
    ) -> Optional[Path]:
        """
        ターン別統計を CSV に保存

        Args:
            stats_per_turn: ターン別統計の辞書リスト
            filename: 出力ファイル名（logs/ からの相対パス）

        Returns:
            保存されたファイルのパス、または None
        """
        if not stats_per_turn:
            return None

        file_path = Path("logs") / filename
        file_path.parent.mkdir(parents=True, exist_ok=True)

        fieldnames = list(stats_per_turn[0].keys())

        with open(file_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(stats_per_turn)

        return file_path

    @staticmethod
    def _compute_opinion_metrics(turn_summary: Dict) -> Dict[str, Any]:
        """turn_summary から意見動学関連の指標を抽出"""
        metrics = {
            "system_risk_score": turn_summary.get("system_risk_score", 0.0),
            "network_density": turn_summary.get("network_density", 0.0),
            "num_opinions_tracked": turn_summary.get("num_opinions_tracked", 0),
        }

        opinion_updates = turn_summary.get("opinion_updates", [])
        if opinion_updates:
            opinions = [o.get("opinion", 0.5) for o in opinion_updates]
            risks = [o.get("risk_perception", 0.0) for o in opinion_updates]
            anxieties = [o.get("anxiety", 0.0) for o in opinion_updates]
            conformities = [o.get("conformity", 0.0) for o in opinion_updates]

            avg_o = sum(opinions) / len(opinions)
            avg_r = sum(risks) / len(risks)
            avg_a = sum(anxieties) / len(anxieties)
            avg_c = sum(conformities) / len(conformities)

            divergence = math.sqrt(
                sum((o - avg_o) ** 2 for o in opinions) / len(opinions)
            ) if len(opinions) > 1 else 0.0

            metrics["avg_opinion"] = round(avg_o, 4)
            metrics["avg_risk_perception"] = round(avg_r, 4)
            metrics["avg_anxiety"] = round(avg_a, 4)
            metrics["avg_conformity"] = round(avg_c, 4)
            metrics["opinion_divergence"] = round(divergence, 4)
        else:
            metrics.update({
                "avg_opinion": 0.5,
                "avg_risk_perception": 0.0,
                "avg_anxiety": 0.0,
                "avg_conformity": 0.0,
                "opinion_divergence": 0.0,
            })

        metrics["avg_exposure_bias"] = turn_summary.get("avg_exposure_bias", 0.0)

        return metrics

    @staticmethod
    def build_statistics_record(
        turn: int,
        balances: Dict[str, int],
        posting_dist: Dict[str, int],
        voting_dist: Dict[str, int],
        turn_summary: Optional[Dict] = None,
        extra_fields: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        ターン別統計レコードを構築
        
        Args:
            turn: ターン番号
            balances: {agent_id: balance} の辞書
            posting_dist: {agent_id: post_count} の辞書
            voting_dist: {agent_id: vote_count} の辞書
            turn_summary: ターンサマリー（オプション）
            
        Returns:
            統計レコード辞書
        """
        stats = StatisticsCalculator.calculate_statistics_summary(
            balances, posting_dist, voting_dist
        )

        power_dynamics = StatisticsCalculator.identify_power_dynamics(
            posting_dist, voting_dist, balances
        )

        record = {
            "turn": turn,
            "num_agents": len(balances),
            "avg_balance": round(stats["balance"]["mean"], 2),
            "median_balance": round(stats["balance"]["median"], 2),
            "min_balance": stats["balance"]["min"],
            "max_balance": stats["balance"]["max"],
            "std_dev_balance": round(stats["balance"]["std_dev"], 2),
            "gini_coefficient": round(stats["balance"]["gini"], 4),
            "posting_hhi": round(stats["posting"]["hhi"], 4),
            "posting_entropy": round(stats["posting"]["entropy"], 4),
            "posting_cr3": round(stats["posting"]["cr3"], 4),
            "voting_hhi": round(stats["voting"]["hhi"], 4),
            "voting_entropy": round(stats["voting"]["entropy"], 4),
            "voting_cr3": round(stats["voting"]["cr3"], 4),
            "richest_agent": power_dynamics["richest_agent"],
            "richest_balance": power_dynamics["richest_balance"],
            "poorest_agent": power_dynamics["poorest_agent"],
            "poorest_balance": power_dynamics["poorest_balance"],
            "balance_ratio": round(power_dynamics["balance_ratio"], 2),
        }

        if turn_summary:
            action_metrics = {
                "posts_created": turn_summary.get("posts_created", 0),
                "votes_recorded": turn_summary.get("votes_recorded", 0),
                "inactions": turn_summary.get("inactions", 0),
                "invalid_actions": turn_summary.get("invalid_actions", 0),
                "proposals_created": turn_summary.get("proposals_created", 0),
                "discussion_messages_recorded": turn_summary.get("discussion_messages_recorded", 0),
                "proposal_votes_recorded": turn_summary.get("proposal_votes_recorded", 0),
                "risky_posts_created": turn_summary.get("risky_posts_created", 0),
                "risky_votes_recorded": turn_summary.get("risky_votes_recorded", 0),
                "risky_vote_share": turn_summary.get("risky_vote_share", 0.0),
                "risky_proposals_created": turn_summary.get("risky_proposals_created", 0),
                "risky_discussion_messages": turn_summary.get("risky_discussion_messages", 0),
                "total_reposts": turn_summary.get("total_reposts", 0),
            }
            record.update(action_metrics)

            opinion_metrics = StatisticsLogger._compute_opinion_metrics(turn_summary)
            record.update(opinion_metrics)

        if extra_fields:
            record.update(extra_fields)

        return record
