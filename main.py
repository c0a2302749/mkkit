"""
Web3 シミュレーション基盤のメインエントリポイント

このスクリプトを実行してシミュレーションを開始します：
    python3 main.py --turns 50 --agents 5 --verbose
    python3 main.py --llm local --turns 10 --agents 3
    python3 main.py --llm azure --turns 10 --agents 3
"""

import asyncio
import argparse
import sys
from pathlib import Path

# src モジュールをインポート可能にするため、プロジェクトルートを sys.path に追加
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

from src.simulation_engine import SimulationEngine
from src.logger_detailed import DetailedTransactionLogger
from src.logger_stats import StatisticsLogger
from src.logger_posts import PostTimelineLogger
from src.utils import (
    setup_logging, print_header, print_section, print_progress,
    summarize_statistics, ensure_logs_dir, save_json_result
)
from src.statistics import StatisticsCalculator


def main():
    """メインエントリポイント"""
    parser = argparse.ArgumentParser(
        description="Web3 シミュレーション基盤 - DAO ガバナンスシミュレータ",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
例:
  python3 main.py --turns 50 --agents 5 --verbose
  python3 main.py --turns 100 --agents 10
  python3 main.py --llm local --turns 10 --agents 3
  python3 main.py --llm azure --turns 10 --agents 3
  python3 main.py --seed 12345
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
        default="mock",
        choices=["mock", "local", "azure"],
        help="LLMプロバイダ: mock=モック, local=ollama, azure=Azure OpenAI。デフォルト: mock"
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="詳細ログを出力"
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="乱数シード（再現性確保用）"
    )

    args = parser.parse_args()
    
    # 非同期処理を実行
    asyncio.run(run_simulation_async(args))


async def run_simulation_async(args):
    """非同期でシミュレーションを実行"""
    
    # --- パラメータ検証 ---
    num_turns = max(1, min(1000, args.turns))
    num_agents = max(1, min(10, args.agents))
    initial_balance = max(10, args.balance)

    # --- ロギング設定 ---
    log_level = "DEBUG" if args.verbose else "INFO"
    logger = setup_logging(log_level)

    # --- ヘッダー表示 ---
    print_header("Web3 シミュレーション基盤 - DAO ガバナンスシミュレータ")

    print(f"📋 シミュレーション設定:")
    print(f"   期間: {num_turns} ターン")
    print(f"   エージェント数: {num_agents} 体")
    print(f"   初期残高: {initial_balance} Token")
    if args.seed:
        print(f"   乱数シード: {args.seed}")
    print()

    # --- LLM プロバイダの初期化 ---
    llm_provider = None
    if args.llm != "mock":
        try:
            if args.llm == "azure":
                from src.llm_azure import AzureOpenAIProvider
                print("🔌 Azure OpenAI プロバイダを初期化中...")
                llm_provider = AzureOpenAIProvider()
                await llm_provider.test_connection()
                print("✓ Azure OpenAI 接続確認完了")
            elif args.llm == "local":
                from src.llm_local import LocalLLMProvider
                print("🔌 ローカルLLMプロバイダを初期化中...")
                llm_provider = LocalLLMProvider()
                await llm_provider.test_connection()
                print("✓ ローカルLLM 接続確認完了")
        except Exception as e:
            print(f"⚠️  LLM 接続エラー: {e}")
            print("   モック実装にフォールバックします")
            llm_provider = None
    
    if llm_provider:
        print(f"   LLM プロバイダ: {llm_provider.get_provider_name()}")
    else:
        print(f"   LLM プロバイダ: モック実装")
    print()

    # --- シミュレーション初期化 ---
    print_section("シミュレーション初期化中...")
    engine = SimulationEngine()
    engine.initialize_simulation(
        num_turns=num_turns,
        num_agents=num_agents,
        initial_balance=initial_balance,
        random_seed=args.seed
    )

    # LLM プロバイダを AgentManager に設定
    if llm_provider:
        engine.agent_manager.llm_provider = llm_provider
        engine.agent_manager.use_llm = True

    # エージェント情報を表示
    print(f"✓ エージェント初期化完了: {num_agents} 体")
    for agent_summary in engine.agent_manager.get_all_agents_summary():
        print(
            f"  - {agent_summary['agent_id']} "
            f"({agent_summary['persona']}型: {agent_summary['persona_name']})"
        )
    print()

    # --- シミュレーション実行 ---
    print_section("シミュレーション実行中...")
    print()

    turn_summaries = []
    stats_per_turn = []

    try:
        for turn_idx in range(num_turns):
            # ターン実行（非同期）
            turn_summary = await engine.run_turn()
            turn_summaries.append(turn_summary)

            # ターン別統計を構築
            balances = engine.ledger.get_balance_distribution()
            posting_dist = engine.timeline.get_posting_distribution()
            voting_dist = engine.timeline.get_voting_distribution()
            stats_record = StatisticsLogger.build_statistics_record(
                turn=turn_idx + 1,
                balances=balances,
                posting_dist=posting_dist,
                voting_dist=voting_dist,
                turn_summary=turn_summary
            )
            stats_per_turn.append(stats_record)

            # プログレス表示
            if args.verbose:
                stats = turn_summary["statistics"]
                print(
                    f"Turn {turn_idx + 1:3d}/{num_turns}: "
                    f"posts={turn_summary['posts_created']:2d}, "
                    f"votes={turn_summary['votes_recorded']:2d}, "
                    f"gini={stats.get('gini_coefficient', 0):.4f}"
                )
            else:
                print_progress(turn_idx + 1, num_turns, prefix="進捗")

    except KeyboardInterrupt:
        print("\n\n⚠️  シミュレーション中断")
        sys.exit(1)
    except Exception as e:
        print(f"\n\n❌ エラー発生: {e}")
        logger.exception("Simulation error")
        sys.exit(1)

    print("\n")

    # --- 最終統計の取得 ---
    print_section("最終統計を計算中...")
    final_stats = engine.get_final_statistics()

    # --- ログの保存 ---
    print_section("ログファイルを保存中...")

    ensure_logs_dir()

    # 1. 詳細トランザクションログ
    transactions = engine.export_transaction_log()
    tx_log_path = DetailedTransactionLogger.save_transaction_log(transactions)
    print(f"✓ 詳細トランザクションログ: {tx_log_path}")

    # 2. ターン末統計ログ
    stats_log_path = StatisticsLogger.save_statistics_log(stats_per_turn)
    print(f"✓ ターン別統計ログ: {stats_log_path}")

    # 3. 投稿タイムラインログ
    posts = engine.export_posts_timeline()
    posts_log_path = PostTimelineLogger.save_posts_timeline(posts)
    print(f"✓ 投稿タイムラインログ: {posts_log_path}")

    # 4. 最終統計サマリー
    summary_path = save_json_result(final_stats, "simulation_summary.json")
    print(f"✓ 最終統計サマリー: {summary_path}")

    print()

    # --- 結果表示 ---
    print_header("シミュレーション完了")

    print("📊 最終統計:")
    print(f"   総ターン数: {final_stats['final_turn']}")
    print(f"   エージェント数: {final_stats['total_agents']}")
    print(f"   総投稿数: {final_stats['timeline_summary']['total_posts']}")
    print(f"   総投票数: {final_stats['timeline_summary']['total_votes']}")
    print(f"   総トランザクション数: {final_stats['total_transactions']}")
    print()

    print("💰 残高分布:")
    print(f"   ジニ係数: {final_stats['gini_coefficient']:.4f} (0=平等, 1=不平等)")
    print()

    print("👥 権力動学:")
    power_dynamics = StatisticsCalculator.identify_power_dynamics(
        engine.timeline.get_posting_distribution(),
        engine.timeline.get_voting_distribution(),
        engine.ledger.get_balance_distribution()
    )
    print(f"   最富裕層: {power_dynamics['richest_agent']} ({power_dynamics['richest_balance']} Token)")
    print(f"   最貧困層: {power_dynamics['poorest_agent']} ({power_dynamics['poorest_balance']} Token)")
    print(f"   残高比: {power_dynamics['balance_ratio']:.2f}x")
    print(f"   最活発投稿者: {power_dynamics['top_poster']} ({power_dynamics['top_poster_count']} posts)")
    print(f"   最活発投票者: {power_dynamics['top_voter']} ({power_dynamics['top_voter_count']} votes)")
    print()

    print("✅ シミュレーション完了！")
    print(f"   ログディレクトリ: ./logs/")
    print()


if __name__ == "__main__":
    main()
