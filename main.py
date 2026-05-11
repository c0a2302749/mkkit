"""
Web3 シミュレーション基盤のメインエントリポイント

このスクリプトを実行してシミュレーションを開始します：
    uv run main.py --turns 50 --agents 5 --verbose
    uv run main.py --llm local --turns 10 --agents 3
    uv run main.py --llm azure --turns 10 --agents 3
"""

import asyncio
import argparse
import sys
import copy
import json
import shutil
from pathlib import Path
from datetime import datetime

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

from src.simulation_engine import SimulationEngine
from src.logger_detailed import DetailedTransactionLogger
from src.logger_stats import StatisticsLogger
from src.logger_posts import PostTimelineLogger
from src.utils import (
    setup_logging, print_header, print_section, print_progress,
    save_json_result
)
from src.config_loader import ConfigLoader
from plot import generate_run_plots


def deep_merge_dict(base: dict, override: dict) -> dict:
    """辞書を再帰的にマージ（override 優先）"""
    merged = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge_dict(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def generate_run_id(logs_root: Path) -> str:
    """MMDD + 2桁連番（例: 051001）の run_id を生成"""
    date_code = datetime.now().strftime("%m%d")
    max_seq = 0

    if logs_root.exists():
        for entry in logs_root.iterdir():
            if not entry.is_dir():
                continue

            # 新レイアウト: logs/{run_id}/
            run_name = entry.name
            if len(run_name) == 6 and run_name.startswith(date_code) and run_name.isdigit():
                seq = int(run_name[-2:])
                max_seq = max(max_seq, seq)
                continue

            # 旧レイアウト互換: logs/{symbol}/{run_id}/
            for nested in entry.iterdir():
                if not nested.is_dir():
                    continue
                nested_name = nested.name
                if len(nested_name) == 6 and nested_name.startswith(date_code) and nested_name.isdigit():
                    seq = int(nested_name[-2:])
                    max_seq = max(max_seq, seq)

    return f"{date_code}{max_seq + 1:02d}"


def build_scenario_output_prefix(symbol: str, run_id: str) -> str:
    """ログ保存のプレフィックス（logs配下相対）を返す"""
    return f"{run_id}"


def copy_base_config_snapshots(output_dir: Path) -> None:
    """基本設定ファイル（全シナリオ共通）を一度だけ保存"""
    config_dir = project_root / "config"
    output_dir.mkdir(parents=True, exist_ok=True)

    # 全シナリオで同一のファイルをコピー（_{symbol}サフィックスなし）
    for name in ["agents_config.json", "simulation_config.json"]:
        src = config_dir / name
        dst = output_dir / name
        if not dst.exists():  # 既に存在する場合はスキップ
            shutil.copy2(src, dst)


def copy_scenario_config_snapshot(
    output_dir: Path,
    scenario: dict,
    effective_incentives: dict,
    args,
    requested_mode: str,
    applied_mode: str,
) -> None:
    """シナリオ個別の実効設定（override反映後）を保存"""
    output_dir.mkdir(parents=True, exist_ok=True)

    scenario_snapshot = {
        "symbol": scenario.get("symbol"),
        "name": scenario.get("name"),
        "ab_group": scenario.get("ab_group"),
        "decision_mode_requested": requested_mode,
        "decision_mode_applied": applied_mode,
        "executed_at": datetime.now().isoformat(),
        "runtime_args": {
            "turns": args.turns,
            "agents": args.agents,
            "balance": args.balance,
            "llm": args.llm,
            "seed": args.seed,
        },
        "scenario": scenario,
        "effective_incentives": effective_incentives,
    }
    with open(output_dir / f"scenario_config_{scenario.get('symbol')}.json", "w", encoding="utf-8") as f:
        json.dump(scenario_snapshot, f, indent=2, ensure_ascii=False)


def calculate_average_turn_metrics(stats_per_turn: list[dict]) -> dict:
    """ターン別統計から平均値を算出する"""
    if not stats_per_turn:
        return {}

    keys = [
        "risky_posts_created",
        "risky_votes_recorded",
        "risky_vote_share",
        "security_active_actions",
        "security_participation_rate",
        "security_risky_votes",
        "whale_votes_recorded",
    ]
    averages = {}
    for key in keys:
        values = [float(row.get(key, 0) or 0) for row in stats_per_turn]
        averages[key] = round(sum(values) / len(values), 4) if values else 0.0
    return averages


def main():
    """メインエントリポイント"""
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
    """登録シナリオを順番に実行"""
    
    # --- パラメータ検証 ---
    num_turns = max(1, min(1000, args.turns))
    num_agents = max(1, min(10, args.agents))
    initial_balance = max(10, args.balance)

    # --- ロギング設定 ---
    log_level = "DEBUG" if args.verbose else "INFO"
    logger = setup_logging(log_level)

    # --- 実行番号作成 ---
    logs_root = project_root / "logs"
    run_id = generate_run_id(logs_root)

    # --- ベース設定ロード ---
    base_incentives = ConfigLoader.get_incentive_parameters()
    registered_scenarios = ConfigLoader.get_scenarios_list()

    if not registered_scenarios:
        raise ValueError("有効なシナリオがありません。config/scenarios_config.json を確認してください。")

    # --- ベース設定スナップショットを一度だけ保存 ---
    copy_base_config_snapshots(logs_root / run_id)

    # --- ヘッダー表示 ---
    print_header("Web3 シミュレーション基盤 - DAO ガバナンスシミュレータ")

    print(f"📋 実行設定:")
    print(f"   期間: {num_turns} ターン")
    print(f"   エージェント数: {num_agents} 体")
    print(f"   初期残高: {initial_balance} Token")
    print(f"   実行番号: {run_id}")
    print(f"   登録シナリオ数: {len(registered_scenarios)}")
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
                llm_provider = AzureOpenAIProvider({})
                ok = await llm_provider.test_connection()
                if not ok:
                    raise Exception("Azure OpenAI 接続テストに失敗しました")
                print("✓ Azure OpenAI 接続確認完了")
            elif args.llm == "local":
                from src.llm_local import LocalLLMProvider
                print("🔌 ローカルLLMプロバイダを初期化中...")
                # まずデフォルト（自動検出含む）で初期化してテスト
                llm_provider = LocalLLMProvider({})
                ok = await llm_provider.test_connection()
                if not ok:
                    # ollama に失敗したら LM Studio を明示的に試す（env が設定されていれば優先）
                    import os
                    lm_env = os.getenv("LM_STUDIO_BASE_URL")
                    if llm_provider.provider != "lm_studio" and (lm_env or True):
                        print("🔁 ollama に失敗したため LM Studio を試行します...")
                        try:
                            llm_provider = LocalLLMProvider({"provider": "lm_studio"})
                            ok2 = await llm_provider.test_connection()
                            if not ok2:
                                raise Exception("LM Studio 接続テスト失敗")
                        except Exception:
                            raise Exception(f"ローカルLLM ({llm_provider.get_provider_name()}) 接続テストに失敗しました")
                    else:
                        raise Exception(f"ローカルLLM ({llm_provider.get_provider_name()}) 接続テストに失敗しました")
                print("✓ ローカルLLM 接続確認完了")
        except Exception as e:
            raise RuntimeError(
                f"LLM 接続エラー: {e} / --llm {args.llm} が要求されているため停止します"
            )
    
    if llm_provider:
        print(f"   LLM プロバイダ: {llm_provider.get_provider_name()}")
    else:
        print(f"   LLM プロバイダ: モック実装")
    print()

    # --- 登録シナリオを順番に実行 ---
    ab_comparison_rows = []
    for idx, scenario in enumerate(registered_scenarios, start=1):
        symbol = scenario["symbol"]
        scenario_name = scenario.get("name", symbol)
        requested_mode = str(scenario.get("decision_mode", "rule")).lower()
        if requested_mode not in {"rule", "llm"}:
            requested_mode = "rule"

        applied_mode = requested_mode
        if requested_mode == "llm" and not llm_provider:
            raise RuntimeError(
                f"シナリオ {symbol} は decision_mode=llm ですが LLM が利用できません。"
                " --llm azure（または local）で接続可能な状態にしてください。"
            )

        effective_incentives = deep_merge_dict(
            base_incentives,
            scenario.get("incentives_override", {})
        )

        print_section(
            f"シナリオ実行中 [{idx}/{len(registered_scenarios)}]: "
            f"{symbol} ({scenario_name}) / mode={applied_mode}"
        )
        # シミュレーション初期化
        engine = SimulationEngine()
        engine.initialize_simulation(
            num_turns=num_turns,
            num_agents=num_agents,
            initial_balance=initial_balance,
            random_seed=args.seed,
            scenario_config=scenario,
        )

        # シナリオごとのインセンティブ設定を適用
        engine.state.config["incentives"] = copy.deepcopy(effective_incentives)

        # シナリオごとに意思決定モードを切り替え
        if applied_mode == "llm" and llm_provider:
            engine.agent_manager.llm_provider = llm_provider
            engine.agent_manager.use_llm = True
        else:
            engine.agent_manager.llm_provider = None
            engine.agent_manager.use_llm = False

        # エージェント情報を表示（最初のシナリオのみ）
        if idx == 1:
            print(f"✓ エージェント初期化完了: {num_agents} 体")
            for agent_summary in engine.agent_manager.get_all_agents_summary():
                print(
                    f"  - {agent_summary['agent_id']} "
                    f"({agent_summary['persona']}型: {agent_summary['persona_name']})"
                )
            print()

        turn_summaries = []
        stats_per_turn = []
        rationale_logs = []
        belief_updates = []

        try:
            for turn_idx in range(num_turns):
                turn_summary = await engine.run_turn()
                turn_summaries.append(turn_summary)
                rationale_logs.extend(turn_summary.get("action_rationales", []))
                belief_updates.extend(turn_summary.get("belief_updates", []))

                balances = engine.ledger.get_balance_distribution()
                posting_dist = engine.timeline.get_posting_distribution()
                voting_dist = engine.timeline.get_voting_distribution()
                stats_record = StatisticsLogger.build_statistics_record(
                    turn=turn_idx + 1,
                    balances=balances,
                    posting_dist=posting_dist,
                    voting_dist=voting_dist,
                    turn_summary=turn_summary,
                    extra_fields={
                        "scenario_symbol": symbol,
                        "scenario_name": scenario_name,
                        "ab_group": scenario.get("ab_group", ""),
                        "decision_mode_requested": requested_mode,
                        "decision_mode_applied": applied_mode,
                        "llm_backend": args.llm if applied_mode == "llm" else "none",
                    },
                )
                stats_per_turn.append(stats_record)

                if args.verbose:
                    stats = turn_summary["statistics"]
                    print(
                        f"[{symbol}] Turn {turn_idx + 1:3d}/{num_turns}: "
                        f"posts={turn_summary['posts_created']:2d}, "
                        f"votes={turn_summary['votes_recorded']:2d}, "
                        f"gini={stats.get('gini_coefficient', 0):.4f}"
                    )
                else:
                    print_progress(turn_idx + 1, num_turns, prefix=f"{symbol} 進捗")

        except KeyboardInterrupt:
            print("\n\n⚠️  シミュレーション中断")
            sys.exit(1)
        except Exception as e:
            print(f"\n\n❌ エラー発生: {e}")
            logger.exception("Simulation error")
            sys.exit(1)

        print("\n")

        # 最終統計
        final_stats = engine.get_final_statistics()
        average_turn_metrics = calculate_average_turn_metrics(stats_per_turn)
        final_stats["average_turn_metrics"] = average_turn_metrics
        output_prefix = build_scenario_output_prefix(symbol, run_id)

        # ログ保存
        transactions = engine.export_transaction_log()
        tx_log_path = DetailedTransactionLogger.save_transaction_log(
            transactions,
            filename=f"{output_prefix}/detailed_transactions_{symbol}.csv"
        )
        stats_log_path = StatisticsLogger.save_statistics_log(
            stats_per_turn,
            filename=f"{output_prefix}/statistics_per_turn_{symbol}.csv"
        )
        posts = engine.export_posts_timeline()
        posts_log_path = PostTimelineLogger.save_posts_timeline(
            posts,
            filename=f"{output_prefix}/posts_timeline_{symbol}.json"
        )
        rationale_path = save_json_result(
            rationale_logs,
            f"{output_prefix}/action_rationales_{symbol}.json"
        )
        belief_updates_path = save_json_result(
            belief_updates,
            f"{output_prefix}/belief_updates_{symbol}.json"
        )
        summary_path = save_json_result(
            final_stats,
            f"{output_prefix}/simulation_summary_{symbol}.json"
        )

        # config スナップショットを保存
        copy_scenario_config_snapshot(
            logs_root / output_prefix,
            scenario,
            effective_incentives,
            args,
            requested_mode=requested_mode,
            applied_mode=applied_mode,
        )

        # 結果表示
        print(f"✓ [{symbol}] 詳細トランザクションログ: {tx_log_path}")
        print(f"✓ [{symbol}] ターン別統計ログ: {stats_log_path}")
        print(f"✓ [{symbol}] 投稿タイムラインログ: {posts_log_path}")
        print(f"✓ [{symbol}] 意思決定理由ログ: {rationale_path}")
        print(f"✓ [{symbol}] 信念更新ログ: {belief_updates_path}")
        print(f"✓ [{symbol}] 最終統計サマリー: {summary_path}")
        print(f"   [{symbol}] ジニ係数: {final_stats['gini_coefficient']:.4f}")

        ab_comparison_rows.append({
            "symbol": symbol,
            "name": scenario_name,
            "ab_group": scenario.get("ab_group", ""),
            "decision_mode_requested": requested_mode,
            "decision_mode_applied": applied_mode,
            "gini_coefficient": final_stats.get("gini_coefficient", 0),
            **average_turn_metrics,
        })
        print()

    print_header("シミュレーション完了")
    print("✅ 全シナリオの実行が完了しました")
    print(f"   実行番号: {run_id}")
    print(f"   出力形式: logs/{run_id}/{{ファイル名}}_{{シナリオ記号}}.{{拡張子}}")

    if ab_comparison_rows:
        ab_summary_path = save_json_result(
            {"run_id": run_id, "scenarios": ab_comparison_rows},
            f"{run_id}/ab_comparison_summary.json"
        )
        print(f"✓ A/B 比較サマリー: {ab_summary_path}")

    # --- 可視化を自動実行 ---
    try:
        print_section("可視化グラフを自動生成中...")
        plot_paths = generate_run_plots(run_id=run_id, logs_root="logs", outputs_root="outputs")
        print(f"✓ 出力先: ./outputs/{run_id}/")
        for p in plot_paths:
            print(f"  - {p}")
    except Exception as e:
        print(f"⚠️  プロット生成をスキップ: {e}")

    print()


if __name__ == "__main__":
    main()
