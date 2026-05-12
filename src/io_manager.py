"""
入出力管理モジュール

ファイル保存、ログ出力の統一インターフェース。
"""

import shutil
import json
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, List, Optional


class IOManager:
    """入出力マネージャー"""

    @staticmethod
    def generate_run_id(logs_root: Path) -> str:
        """
        MMDD + 2桁連番（例: 051001）の run_id を生成
        
        Args:
            logs_root: ログルートディレクトリ
            
        Returns:
            生成された run_id
        """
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

    @staticmethod
    def build_scenario_output_prefix(symbol: str, run_id: str) -> str:
        """
        ログ保存のプレフィックス（logs配下相対）を返す
        
        Args:
            symbol: シナリオシンボル
            run_id: 実行番号
            
        Returns:
            プレフィックス
        """
        return f"{run_id}"

    @staticmethod
    def copy_base_config_snapshots(project_root: Path, output_dir: Path) -> None:
        """
        基本設定ファイル（全シナリオ共通）を一度だけ保存
        
        Args:
            project_root: プロジェクトルート
            output_dir: 出力ディレクトリ
        """
        config_dir = project_root / "config"
        output_dir.mkdir(parents=True, exist_ok=True)

        # 全シナリオで同一のファイルをコピー（_{symbol}サフィックスなし）
        for name in ["agents_config.json", "simulation_config.json"]:
            src = config_dir / name
            dst = output_dir / name
            if not dst.exists():  # 既に存在する場合はスキップ
                shutil.copy2(src, dst)

    @staticmethod
    def copy_scenario_config_snapshot(
        output_dir: Path,
        scenario: Dict[str, Any],
        effective_incentives: Dict[str, Any],
        runtime_args: Dict[str, Any],
        requested_mode: str,
        applied_mode: str,
    ) -> None:
        """
        シナリオ個別の実効設定（override反映後）を保存
        
        Args:
            output_dir: 出力ディレクトリ
            scenario: シナリオ設定
            effective_incentives: インセンティブ設定
            runtime_args: ランタイム引数
            requested_mode: リクエストされた意思決定モード
            applied_mode: 適用された意思決定モード
        """
        output_dir.mkdir(parents=True, exist_ok=True)

        scenario_snapshot = {
            "symbol": scenario.get("symbol"),
            "name": scenario.get("name"),
            "ab_group": scenario.get("ab_group"),
            "decision_mode_requested": requested_mode,
            "decision_mode_applied": applied_mode,
            "executed_at": datetime.now().isoformat(),
            "runtime_args": runtime_args,
            "scenario": scenario,
            "effective_incentives": effective_incentives,
        }
        with open(
            output_dir / f"scenario_config_{scenario.get('symbol')}.json",
            "w",
            encoding="utf-8"
        ) as f:
            json.dump(scenario_snapshot, f, indent=2, ensure_ascii=False)

    @staticmethod
    def save_json_result(data: Dict[str, Any], logs_root: Path, filename: str) -> Path:
        """
        JSON 結果をファイルに保存
        
        Args:
            data: 保存するデータ
            logs_root: ログルートディレクトリ
            filename: ファイル名
            
        Returns:
            保存されたファイルのパス
        """
        file_path = logs_root / filename
        file_path.parent.mkdir(parents=True, exist_ok=True)

        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

        return file_path

    @staticmethod
    def format_runtime_args(args) -> Dict[str, Any]:
        """
        ランタイム引数を辞書に変換
        
        Args:
            args: パースされた引数（Namespace）
            
        Returns:
            引数辞書
        """
        return {
            "turns": args.turns,
            "agents": args.agents,
            "balance": args.balance,
            "llm": args.llm,
            "seed": args.seed,
        }
