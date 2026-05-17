"""
コマンドラインインターフェース（CLI）パーサ

コマンドライン引数を定義・パースします。
"""

import argparse
from typing import Optional


class CLIArgumentParser:
    """CLI 引数パーサ"""

    @staticmethod
    def create_parser() -> argparse.ArgumentParser:
        """
        引数パーサを作成
        
        Returns:
            ArgumentParser インスタンス
        """
        parser = argparse.ArgumentParser(
            description="Web3 シミュレーション基盤 - DAO ガバナンスシミュレータ",
            formatter_class=argparse.RawDescriptionHelpFormatter,
            epilog="""
例:
  uv run main.py --turns 50 --agents 5 --verbose
  uv run main.py --turns 100 --agents 10
  uv run main.py --llm local --turns 10 --agents 3
  uv run main.py --llm azure --turns 10 --agents 3
  uv run main.py --seed 12345
            """
        )
        parser.add_argument(
            "--turns",
            type=int,
            default=50,
            help="シミュレーション期間（ターン数）。デフォルト: 50"
        )
        parser.add_argument(
            "--agents",
            type=int,
            default=5,
            help="エージェント数（1-10）。デフォルト: 5"
        )
        parser.add_argument(
            "--balance",
            type=int,
            default=100,
            help="初期トークン残高。デフォルト: 100"
        )
        parser.add_argument(
            "--llm",
            type=str,
            default="azure",
            choices=["mock", "local", "azure"],
            help="LLMプロバイダ: mock=モック, local=ollama, azure=Azure OpenAI。デフォルト: azure"
        )
        parser.add_argument(
            "--verbose",
            action="store_true",
            help="詳細ログを出力"
        )
        parser.add_argument(
            "--stream",
            action="store_true",
            help="議論メッセージを実行中にCLIでライブ表示する"
        )
        parser.add_argument(
            "--seed",
            type=int,
            default=None,
            help="乱数シード（再現性確保用）"
        )
        return parser

    @staticmethod
    def parse_args(args: Optional[list] = None) -> argparse.Namespace:
        """
        コマンドライン引数をパース
        
        Args:
            args: 引数リスト（None の場合は sys.argv から取得）
            
        Returns:
            パースされた引数（Namespace）
        """
        parser = CLIArgumentParser.create_parser()
        return parser.parse_args(args)
