"""
詳細トランザクションログモジュール

すべてのトランザクション（コスト・報酬・ペナルティ）を CSV にログします。
デバッグ・監査用です。
"""

from typing import List, Dict, Any
from pathlib import Path
import csv
from src.utils import ensure_logs_dir


class DetailedTransactionLogger:
    """
    詳細トランザクションログを CSV に記録
    """

    @staticmethod
    def save_transaction_log(
        transactions: List[Dict],
        filename: str = "detailed_transactions.csv"
    ) -> Path:
        """
        トランザクションログを CSV に保存
        
        Args:
            transactions: トランザクション辞書のリスト
            filename: 出力ファイル名
            
        Returns:
            保存されたファイルのパス
        """
        if not transactions:
            return None

        logs_dir = ensure_logs_dir()
        file_path = logs_dir / filename
        file_path.parent.mkdir(parents=True, exist_ok=True)

        fieldnames = [
            "turn",
            "timestamp",
            "agent_id",
            "tx_type",
            "amount",
            "reason"
        ]

        with open(file_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(transactions)

        return file_path

    @staticmethod
    def summarize_transactions_by_type(transactions: List[Dict]) -> Dict[str, int]:
        """
        トランザクションをタイプ別に集計
        
        Args:
            transactions: トランザクション辞書のリスト
            
        Returns:
            {tx_type: count} の辞書
        """
        summary = {}
        for tx in transactions:
            tx_type = tx.get("tx_type", "UNKNOWN")
            summary[tx_type] = summary.get(tx_type, 0) + 1
        return summary

    @staticmethod
    def summarize_transactions_by_agent(transactions: List[Dict]) -> Dict[str, Dict]:
        """
        トランザクションをエージェント別に集計
        
        Args:
            transactions: トランザクション辞書のリスト
            
        Returns:
            {agent_id: {tx_count, total_amount, ...}} の辞書
        """
        summary = {}
        for tx in transactions:
            agent_id = tx.get("agent_id", "UNKNOWN")
            amount = tx.get("amount", 0)

            if agent_id not in summary:
                summary[agent_id] = {
                    "tx_count": 0,
                    "total_amount": 0,
                    "rewards": 0,
                    "costs": 0,
                    "penalties": 0,
                }

            summary[agent_id]["tx_count"] += 1
            summary[agent_id]["total_amount"] += amount

            if amount > 0:
                summary[agent_id]["rewards"] += amount
            elif amount < 0:
                tx_type = tx.get("tx_type", "")
                if "PENALTY" in tx_type:
                    summary[agent_id]["penalties"] -= amount
                else:
                    summary[agent_id]["costs"] -= amount

        return summary
