"""
Web3 シミュレーション基盤のメインエントリポイント

このスクリプトを実行してシミュレーションを開始します：
    uv run main.py --turns 50 --agents 5 --verbose
    uv run main.py --llm local --turns 10 --agents 3
    uv run main.py --llm azure --turns 10 --agents 3
"""

import asyncio
import sys
from pathlib import Path

# .env ファイルを読み込む
try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    # dotenv が未インストールでも動作するようフォールバック
    pass

# src モジュールをインポート可能にするため、プロジェクトルートを sys.path に追加
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

from src.cli import CLIArgumentParser
from src.runner import SimulationRunner


def main():
    """メインエントリポイント"""
    args = CLIArgumentParser.parse_args()
    
    # 非同期処理を実行
    asyncio.run(run_simulation_async(args))


async def run_simulation_async(args):
    """シミュレーション実行"""
    project_root = Path(__file__).parent
    logs_root = project_root / "logs"
    
    runner = SimulationRunner(project_root, args)
    await runner.run_scenarios(logs_root)


if __name__ == "__main__":
    main()
