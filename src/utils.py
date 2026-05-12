"""
ユーティリティモジュール

ロギング、確率計算、統計処理などの汎用関数
"""

import json
import logging
from pathlib import Path
from typing import Dict, List, Any, Optional
from datetime import datetime


def setup_logging(log_level: str = "INFO") -> logging.Logger:
    """
    ロギングを初期化
    
    Args:
        log_level: ログレベル（DEBUG, INFO, WARNING, ERROR）
        
    Returns:
        Logger インスタンス
    """
    logger = logging.getLogger("mkkit_simulation")
    logger.setLevel(getattr(logging, log_level))

    # コンソールハンドラー
    console_handler = logging.StreamHandler()
    console_handler.setLevel(getattr(logging, log_level))

    # フォーマッター
    formatter = logging.Formatter(
        "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    )
    console_handler.setFormatter(formatter)

    logger.addHandler(console_handler)
    return logger


def ensure_logs_dir() -> Path:
    """
    logs ディレクトリが存在することを確認
    
    Returns:
        logs ディレクトリのパス
    """
    logs_dir = Path(__file__).parent.parent / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    return logs_dir


def save_json_result(data: Dict[str, Any], filename: str) -> Path:
    """
    JSON 結果をファイルに保存
    
    Args:
        data: 保存するデータ
        filename: ファイル名
        
    Returns:
        保存されたファイルのパス
    """
    logs_dir = ensure_logs_dir()
    file_path = logs_dir / filename
    file_path.parent.mkdir(parents=True, exist_ok=True)
    
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    
    return file_path


def save_csv_result(rows: List[Dict[str, Any]], filename: str) -> Path:
    """
    CSV 結果をファイルに保存
    
    Args:
        rows: 行データのリスト（各行は辞書）
        filename: ファイル名
        
    Returns:
        保存されたファイルのパス
    """
    import csv
    
    if not rows:
        return None
    
    logs_dir = ensure_logs_dir()
    file_path = logs_dir / filename
    file_path.parent.mkdir(parents=True, exist_ok=True)
    
    # ヘッダーを最初の行のキーから取得
    fieldnames = list(rows[0].keys())
    
    with open(file_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    
    return file_path


from src.statistics import StatisticsCalculator


def calculate_gini_coefficient(values: List[int]) -> float:
    """
    互換ラッパー: `StatisticsCalculator.calculate_gini_coefficient` を呼ぶ
    """
    return StatisticsCalculator.calculate_gini_coefficient(values)


def calculate_herfindahl_index(distribution: Dict[str, int]) -> float:
    """
    互換ラッパー: `StatisticsCalculator.calculate_herfindahl_index` を呼ぶ
    """
    return StatisticsCalculator.calculate_herfindahl_index(distribution)


def format_balance_distribution(balances: Dict[str, int]) -> str:
    """
    残高分布を見やすくフォーマット
    
    Args:
        balances: {agent_id: balance} の辞書
        
    Returns:
        フォーマットされた文字列
    """
    if not balances:
        return "No agents"

    sorted_items = sorted(balances.items(), key=lambda x: x[1], reverse=True)
    lines = []
    for agent_id, balance in sorted_items:
        lines.append(f"  {agent_id}: {balance} Token")

    return "\n".join(lines)


def get_timestamp_iso() -> str:
    """
    ISO 形式のタイムスタンプを取得
    
    Returns:
        タイムスタンプ文字列
    """
    return datetime.now().isoformat()


def parse_turn_count(user_input: Optional[str]) -> int:
    """
    ユーザー入力からターン数をパース
    
    Args:
        user_input: ユーザーの入力文字列
        
    Returns:
        ターン数（デフォルト: 50）
    """
    if not user_input:
        return 50

    try:
        turn_count = int(user_input)
        return max(1, min(1000, turn_count))  # 1-1000 ターン
    except ValueError:
        return 50


def parse_agent_count(user_input: Optional[str]) -> int:
    """
    ユーザー入力からエージェント数をパース
    
    Args:
        user_input: ユーザーの入力文字列
        
    Returns:
        エージェント数（デフォルト: 5、最大: 10）
    """
    if not user_input:
        return 5

    try:
        agent_count = int(user_input)
        return max(1, min(10, agent_count))  # 1-10 エージェント
    except ValueError:
        return 5


def print_header(text: str) -> None:
    """
    ターミナル出力用のヘッダーをプリント
    
    Args:
        text: ヘッダーテキスト
    """
    line = "=" * 60
    print(f"\n{line}")
    print(f"  {text}")
    print(f"{line}\n")


def print_section(text: str) -> None:
    """
    セクションヘッダーをプリント
    
    Args:
        text: セクションテキスト
    """
    print(f"\n--- {text} ---")


def print_progress(current: int, total: int, prefix: str = "") -> None:
    """
    プログレスバーをプリント
    
    Args:
        current: 現在の進捗
        total: 総数
        prefix: プレフィックステキスト
    """
    percentage = (current / total) * 100
    bar_length = 40
    filled = int((current / total) * bar_length)
    bar = "█" * filled + "░" * (bar_length - filled)
    
    print(f"\r{prefix} [{bar}] {percentage:.1f}% ({current}/{total})", end="", flush=True)


def summarize_statistics(stats: Dict[str, Any]) -> str:
    """
    統計情報をサマリーとしてフォーマット
    
    Args:
        stats: 統計情報辞書
        
    Returns:
        フォーマットされた文字列
    """
    lines = []
    lines.append(f"Turn: {stats.get('turn', 'N/A')}")
    lines.append(f"Avg Balance: {stats.get('avg_balance', 'N/A')} Token")
    lines.append(f"Gini Coefficient: {stats.get('gini_coefficient', 'N/A'):.4f}")
    lines.append(f"Min/Max Balance: {stats.get('min_balance', 'N/A')} / {stats.get('max_balance', 'N/A')} Token")
    lines.append(f"Total Posts: {stats.get('total_posts', 'N/A')}")
    lines.append(f"Total Votes: {stats.get('total_votes', 'N/A')}")
    lines.append(f"Active Agents: {stats.get('active_agents', 'N/A')} / {stats.get('inactive_agents', 0) + stats.get('active_agents', 0)}")

    return " | ".join(lines)
