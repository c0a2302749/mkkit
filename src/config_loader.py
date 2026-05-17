"""
設定ロードモジュール

JSON 設定ファイルからシミュレーションパラメータを読み込みます。
"""

import json
import logging
from pathlib import Path
from typing import Dict, Any, List, Optional

from src.config_validator import validate_all

logger = logging.getLogger(__name__)


class ConfigLoader:
    """
    JSON 設定ファイルのローダー
    """

    CONFIG_DIR = Path(__file__).parent.parent / "config"

    @classmethod
    def load_agents_config(cls) -> Dict[str, Any]:
        """
        agents_config.json をロード
        
        Returns:
            エージェント定義の辞書
        """
        config_path = cls.CONFIG_DIR / "agents_config.json"
        return cls._load_json(config_path)

    @classmethod
    def load_simulation_config(cls) -> Dict[str, Any]:
        """
        simulation_config.json をロード
        
        Returns:
            シミュレーション設定の辞書
        """
        config_path = cls.CONFIG_DIR / "simulation_config.json"
        return cls._load_json(config_path)

    @classmethod
    def load_incentives_config(cls) -> Dict[str, Any]:
        """
        incentives_config.json をロード
        
        Returns:
            インセンティブ設定の辞書
        """
        config_path = cls.CONFIG_DIR / "incentives_config.json"
        return cls._load_json(config_path)

    @classmethod
    def load_scenarios_config(cls) -> Dict[str, Any]:
        """
        scenarios_config.json をロード

        Returns:
            シナリオ設定の辞書
        """
        config_path = cls.CONFIG_DIR / "scenarios_config.json"
        if not config_path.exists():
            return {
                "scenarios": [
                    {
                        "symbol": "default",
                        "name": "Default Proposal Scenario",
                        "enabled": True,
                        "decision_mode": "llm",
                        "incentives_override": {},
                        "ab_group": "A",
                        "agitator_ratio": 0.0,
                    }
                ]
            }
        return cls._load_json(config_path)

    @classmethod
    def load_all_configs(cls) -> Dict[str, Any]:
        """
        全設定ファイルをロードし、スキーマ検証を実行します。

        Returns:
            {agents, simulation, incentives, scenarios} の辞書
        """
        configs = {
            "agents": cls.load_agents_config(),
            "simulation": cls.load_simulation_config(),
            "incentives": cls.load_incentives_config(),
            "scenarios": cls.load_scenarios_config(),
        }
        try:
            validate_all(configs)
        except Exception as exc:
            logger.warning("Config validation crashed (non-fatal): %s", exc)
        return configs

    @classmethod
    def get_scenarios_list(cls) -> List[Dict[str, Any]]:
        """
        実行シナリオ定義のリストを取得

        Returns:
            シナリオ定義リスト
        """
        config = cls.load_scenarios_config()
        scenarios = config.get("scenarios", [])
        return [s for s in scenarios if s.get("enabled", True)]

    @classmethod
    def get_agents_list(cls, limit: Optional[int] = None, agitator_ratio: float = 0.0, seed: Optional[int] = None) -> List[Dict]:
        """
        エージェント定義リストを取得

        Args:
            limit: 返却上限数（None = 全て）
            agitator_ratio: 扇動者の割合（0.0〜1.0）
            seed: 扇動者選択の乱数シード

        Returns:
            エージェント定義のリスト
        """
        config = cls.load_agents_config()
        agents = config.get("agents", [])
        if not agents:
            return []

        if limit:
            # 定義数より多い場合 → 循環させる
            result = []
            base_id = agents[0]["agent_id"].split("_")[0]  # "agent"
            for i in range(limit):
                agent = agents[i % len(agents)].copy()
                agent["agent_id"] = f"{base_id}_{i:03d}"
                result.append(agent)
        else:
            result = [a.copy() for a in agents]

        # 扇動者注入
        if agitator_ratio > 0 and result:
            import random as _random
            rng = _random.Random(seed)
            num_agitators = max(1, min(int(len(result) * agitator_ratio), len(result)))
            agitator_indices = set(rng.sample(range(len(result)), num_agitators))
            for idx in agitator_indices:
                result[idx]["persona"] = "X"
                result[idx]["is_agitator"] = True

        return result

    @classmethod
    def get_agent_action_probabilities(cls, persona: str) -> Dict[str, float]:
        """
        ペルソナのアクション確率分布を取得
        
        Args:
            persona: ペルソナタイプ（A-E）
            
        Returns:
            {action: probability} の辞書
        """
        config = cls.load_agents_config()
        agents = config.get("agents", [])
        
        for agent_def in agents:
            if agent_def.get("persona") == persona:
                return agent_def.get("action_probabilities", {})
        
        # デフォルト: 均等分布
        return {"create_post": 0.33, "vote_post": 0.33, "do_nothing": 0.34}

    @classmethod
    def get_simulation_parameters(cls) -> Dict[str, Any]:
        """
        シミュレーション基本パラメータを取得
        
        Returns:
            パラメータ辞書
        """
        config = cls.load_simulation_config()
        return config.get("parameters", {})

    @classmethod
    def get_incentive_parameters(cls) -> Dict[str, Any]:
        """
        インセンティブパラメータを取得
        
        Returns:
            インセンティブ辞書
        """
        config = cls.load_incentives_config()
        return config.get("incentives", {})

    @classmethod
    def _load_json(cls, file_path: Path) -> Dict[str, Any]:
        """
        JSON ファイルをロード

        Args:
            file_path: ファイルパス

        Returns:
            パースされた辞書。エラー時は空 dict を返し、警告をログ出力。
        """
        if not file_path.exists():
            logger.warning("Config file not found, using defaults: %s", file_path)
            return {}

        try:
            with open(file_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except json.JSONDecodeError as e:
            logger.exception("Failed to parse JSON config (using defaults): %s", file_path)
            return {}
        except OSError as e:
            logger.exception("Failed to read config file (using defaults): %s", file_path)
            return {}

    @classmethod
    def save_json(cls, data: Dict, file_path: Path) -> None:
        """
        JSON ファイルに保存
        
        Args:
            data: 保存するデータ
            file_path: ファイルパス
        """
        file_path.parent.mkdir(parents=True, exist_ok=True)
        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
