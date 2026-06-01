"""
シミュレーション実行エンジン

シミュレーション全体の実行ロジック。
"""

import asyncio
import sys
import copy
from pathlib import Path
from typing import Dict, Any, List, Optional

from src.simulation_engine import SimulationEngine
from src.logger_detailed import DetailedTransactionLogger
from src.logger_stats import StatisticsLogger
from src.logger_posts import PostTimelineLogger
from src.utils import (
    setup_logging, print_header, print_section, print_progress
)
from src.config_loader import ConfigLoader
from src.io_manager import IOManager
from src.streams import set_event_producer, CLIStreamingProducer



class SimulationRunner:
    """シミュレーション実行エンジン"""

    def __init__(self, project_root: Path, args):
        """
        初期化
        
        Args:
            project_root: プロジェクトルート
            args: パースされたコマンドライン引数
        """
        self.project_root = project_root
        self.args = args
        self.logger = None
        self.llm_provider = None

    def _validate_parameters(self) -> tuple[int, int, int]:
        """
        パラメータを検証して正規化
        
        Returns:
            (num_turns, num_agents, initial_balance)
        """
        num_turns = max(1, min(1000, self.args.turns))
        from src.config_loader import ConfigLoader
        sim_config = ConfigLoader.load_simulation_config()
        max_agents = sim_config.get("simulation", {}).get("max_agents", 100)
        num_agents = max(1, min(max_agents, self.args.agents))
        initial_balance = max(10, self.args.balance)
        return num_turns, num_agents, initial_balance

    def _setup_logging(self) -> None:
        """ロギングを初期化"""
        log_level = "DEBUG" if self.args.verbose else "INFO"
        self.logger = setup_logging(log_level)

    async def _initialize_llm_provider(self) -> bool:
        """
        LLM プロバイダを初期化してテスト接続
        
        Returns:
            成功時 True、失敗時 False
        """
        if self.args.llm == "mock":
            print(f"   LLM プロバイダ: モック実装")
            return True

        try:
            if self.args.llm == "azure":
                from src.llm_azure import AzureOpenAIProvider
                print("🔌 Azure OpenAI プロバイダを初期化中...")
                self.llm_provider = AzureOpenAIProvider({})
                ok = await self.llm_provider.test_connection()
                if not ok:
                    raise Exception("Azure OpenAI 接続テストに失敗しました")
                print("✓ Azure OpenAI 接続確認完了")

            elif self.args.llm == "local":
                from src.llm_local import LocalLLMProvider
                print("🔌 ローカルLLMプロバイダを初期化中...")
                self.llm_provider = LocalLLMProvider({})
                ok = await self.llm_provider.test_connection()
                if not ok:
                    # ollama に失敗したら LM Studio を明示的に試す
                    import os
                    lm_env = os.getenv("LM_STUDIO_BASE_URL")
                    if self.llm_provider.provider != "lm_studio" and lm_env:
                        print("🔁 ollama に失敗したため LM Studio を試行します...")
                        try:
                            self.llm_provider = LocalLLMProvider({"provider": "lm_studio"})
                            ok2 = await self.llm_provider.test_connection()
                            if not ok2:
                                raise Exception("LM Studio 接続テスト失敗")
                        except Exception:
                            raise Exception(f"ローカルLLM ({self.llm_provider.get_provider_name()}) 接続テストに失敗しました")
                    else:
                        raise Exception(f"ローカルLLM ({self.llm_provider.get_provider_name()}) 接続テストに失敗しました")
                print("✓ ローカルLLM 接続確認完了")

            print(f"   LLM プロバイダ: {self.llm_provider.get_provider_name()}")
            return True

        except Exception as e:
            raise RuntimeError(
                f"LLM 接続エラー: {e} / --llm {self.args.llm} が要求されているため停止します"
            )

    def _print_execution_info(self, num_turns: int, num_agents: int, initial_balance: int, run_id: str, num_scenarios: int) -> None:
        """実行情報をプリント"""
        print_header("Web3 シミュレーション基盤 - DAO ガバナンスシミュレータ")

        print(f"📋 実行設定:")
        print(f"   期間: {num_turns} ターン")
        print(f"   エージェント数: {num_agents} 体")
        print(f"   初期残高: {initial_balance} Token")
        print(f"   実行番号: {run_id}")
        print(f"   登録シナリオ数: {num_scenarios}")
        if self.args.seed:
            print(f"   乱数シード: {self.args.seed}")
        print()

    def _deep_merge_dict(self, base: dict, override: dict) -> dict:
        """辞書を再帰的にマージ"""
        merged = copy.deepcopy(base)
        for key, value in (override or {}).items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key] = self._deep_merge_dict(merged[key], value)
            else:
                merged[key] = copy.deepcopy(value)
        return merged

    def _calculate_average_turn_metrics(self, stats_per_turn: List[Dict]) -> Dict[str, Any]:
        """ターン別統計から平均値を算出"""
        if not stats_per_turn:
            return {}

        keys = [
            "risky_posts_created",
            "risky_votes_recorded",
            "risky_vote_share",
            "whale_votes_recorded",
        ]
        averages = {}
        for key in keys:
            values = [float(row.get(key, 0) or 0) for row in stats_per_turn]
            averages[key] = round(sum(values) / len(values), 4) if values else 0.0
        return averages

    async def run_scenarios(self, logs_root: Path) -> str:
        """
        登録シナリオを順番に実行
        
        Args:
            logs_root: ログルートディレクトリ
            
        Returns:
            実行番号（run_id）
        """
        # パラメータ検証
        num_turns, num_agents, initial_balance = self._validate_parameters()

        # ロギング設定
        self._setup_logging()

        # 実行番号作成
        run_id = IOManager.generate_run_id(logs_root)

        # ベース設定ロード
        base_incentives = ConfigLoader.get_incentive_parameters()
        registered_scenarios = ConfigLoader.get_scenarios_list()

        if not registered_scenarios:
            raise ValueError("有効なシナリオがありません。config/scenarios_config.json を確認してください。")

        # ベース設定スナップショットを一度だけ保存
        IOManager.copy_base_config_snapshots(self.project_root, logs_root / run_id)

        # ヘッダー表示
        self._print_execution_info(num_turns, num_agents, initial_balance, run_id, len(registered_scenarios))

        # LLM 初期化
        await self._initialize_llm_provider()
        print()

        # CLI でのライブストリーミング出力を有効化
        if getattr(self.args, "stream", False):
            set_event_producer(CLIStreamingProducer())

        # 登録シナリオを順番に実行
        ab_comparison_rows = []
        for idx, scenario in enumerate(registered_scenarios, start=1):
            symbol = scenario["symbol"]
            scenario_name = scenario.get("name", symbol)
            requested_mode = str(scenario.get("decision_mode", "rule")).lower()
            if requested_mode not in {"rule", "llm"}:
                requested_mode = "rule"

            applied_mode = requested_mode
            if requested_mode == "llm" and not self.llm_provider:
                applied_mode = "rule"
                print(
                    f"⚠️  シナリオ {symbol} は decision_mode=llm ですが LLM が利用できないため rule にフォールバックします。"
                )

            effective_incentives = self._deep_merge_dict(
                base_incentives,
                scenario.get("incentives_override", {})
            )

            print_section(
                f"シナリオ実行中 [{idx}/{len(registered_scenarios)}]: "
                f"{symbol} ({scenario_name}) / mode={applied_mode}"
            )

            # シミュレーション実行
            scenario_result = await self._run_single_scenario(
                scenario, effective_incentives, num_turns, num_agents, initial_balance,
                requested_mode, applied_mode, symbol, scenario_name, logs_root, run_id, idx
            )

            # A/B比較行を追加
            ab_comparison_rows.append(scenario_result["ab_row"])
            print()

        # 完了メッセージ
        self._print_completion_info(run_id, logs_root, ab_comparison_rows)

        return run_id

    async def _run_single_scenario(
        self,
        scenario: Dict[str, Any],
        effective_incentives: Dict[str, Any],
        num_turns: int,
        num_agents: int,
        initial_balance: int,
        requested_mode: str,
        applied_mode: str,
        symbol: str,
        scenario_name: str,
        logs_root: Path,
        run_id: str,
        idx: int,
    ) -> Dict[str, Any]:
        """
        単一シナリオを実行
        
        Args:
            scenario: シナリオ設定
            ... (他の引数)
            
        Returns:
            シナリオ実行結果を含む辞書
        """
        # シミュレーション初期化
        engine = SimulationEngine()
        engine.initialize_simulation(
            num_turns=num_turns,
            num_agents=num_agents,
            initial_balance=initial_balance,
            random_seed=self.args.seed,
            scenario_config=scenario,
        )

        # インセンティブ設定を適用
        engine.state.config["incentives"] = copy.deepcopy(effective_incentives)

        # 意思決定モードを切り替え
        if applied_mode == "llm" and self.llm_provider:
            engine.agent_manager.llm_provider = self.llm_provider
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
                        "llm_backend": self.args.llm if applied_mode == "llm" else "none",
                    },
                )
                stats_per_turn.append(stats_record)

                if self.args.verbose:
                    stats = turn_summary["statistics"]
                    print(
                        f"[{symbol}] Turn {turn_idx + 1:3d}/{num_turns}: "
                        f"proposals={turn_summary['proposals_created']:2d}, "
                        f"votes={turn_summary['proposal_votes_recorded']:2d}, "
                        f"gini={stats.get('gini_coefficient', 0):.4f}"
                    )
                else:
                    print_progress(turn_idx + 1, num_turns, prefix=f"{symbol} 進捗")

        except KeyboardInterrupt:
            print("\n\n⚠️  シミュレーション中断")
            sys.exit(1)
        except Exception as e:
            print(f"\n\n❌ エラー発生: {e}")
            self.logger.exception("Simulation error")
            sys.exit(1)

        print("\n")

        # 最終統計
        final_stats = engine.get_final_statistics()
        average_turn_metrics = self._calculate_average_turn_metrics(stats_per_turn)
        final_stats["average_turn_metrics"] = average_turn_metrics
        output_prefix = IOManager.build_scenario_output_prefix(symbol, run_id)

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
        proposals = engine.export_proposals_timeline()
        proposals_log_path = IOManager.save_json_result(
            {"total_proposals": len(proposals), "proposals": proposals},
            logs_root,
            f"{output_prefix}/proposals_timeline_{symbol}.json"
        )
        discussion_log_path = IOManager.save_json_result(
            engine.export_discussion_log(),
            logs_root,
            f"{output_prefix}/discussion_log_{symbol}.json"
        )
        rationale_path = IOManager.save_json_result(
            rationale_logs,
            logs_root,
            f"{output_prefix}/action_rationales_{symbol}.json"
        )
        belief_updates_path = IOManager.save_json_result(
            belief_updates,
            logs_root,
            f"{output_prefix}/belief_updates_{symbol}.json"
        )
        repost_log_path = IOManager.save_json_result(
            engine.export_repost_log(),
            logs_root,
            f"{output_prefix}/information_flow_{symbol}.json"
        )
        summary_path = IOManager.save_json_result(
            final_stats,
            logs_root,
            f"{output_prefix}/simulation_summary_{symbol}.json"
        )

        # config スナップショットを保存
        IOManager.copy_scenario_config_snapshot(
            logs_root / output_prefix,
            scenario,
            effective_incentives,
            IOManager.format_runtime_args(self.args),
            requested_mode=requested_mode,
            applied_mode=applied_mode,
        )

        # 結果表示
        print(f"✓ [{symbol}] 詳細トランザクションログ: {tx_log_path}")
        print(f"✓ [{symbol}] ターン別統計ログ: {stats_log_path}")
        print(f"✓ [{symbol}] 投稿タイムラインログ: {posts_log_path}")
        print(f"✓ [{symbol}] 提案タイムラインログ: {proposals_log_path}")
        print(f"✓ [{symbol}] 議論ログ: {discussion_log_path}")
        print(f"✓ [{symbol}] 意思決定理由ログ: {rationale_path}")
        print(f"✓ [{symbol}] 信念更新ログ: {belief_updates_path}")
        print(f"✓ [{symbol}] 情報流ログ: {repost_log_path}")
        print(f"✓ [{symbol}] 最終統計サマリー: {summary_path}")
        print(f"   [{symbol}] ジニ係数: {final_stats['gini_coefficient']:.4f}")

        return {
            "ab_row": {
                "symbol": symbol,
                "name": scenario_name,
                "ab_group": scenario.get("ab_group", ""),
                "decision_mode_requested": requested_mode,
                "decision_mode_applied": applied_mode,
                "gini_coefficient": final_stats.get("gini_coefficient", 0),
                **average_turn_metrics,
            }
        }

    def _print_completion_info(self, run_id: str, logs_root: Path, ab_comparison_rows: List[Dict]) -> None:
        """完了情報をプリント"""
        print_header("シミュレーション完了")
        print("✅ 全シナリオの実行が完了しました")
        print(f"   実行番号: {run_id}")
        print(f"   出力形式: logs/{run_id}/{{ファイル名}}_{{シナリオ記号}}.{{拡張子}}")

        if ab_comparison_rows:
            ab_summary_path = IOManager.save_json_result(
                {"run_id": run_id, "scenarios": ab_comparison_rows},
                logs_root,
                f"{run_id}/ab_comparison_summary.json"
            )
            print(f"✓ A/B 比較サマリー: {ab_summary_path}")

        # 可視化を自動実行（遅延インポート）
        try:
            print_section("可視化グラフを自動生成中...")
            from plot import generate_run_plots
            plot_paths = generate_run_plots(run_id=run_id, logs_root="logs", outputs_root="outputs")
            print(f"✓ 出力先: ./outputs/{run_id}/")
            for p in plot_paths:
                print(f"  - {p}")
        except Exception as e:
            print(f"⚠️  プロット生成をスキップ: {e}")

        print()
