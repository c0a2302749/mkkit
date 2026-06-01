"""
設定スキーマバリデーションモジュール

設定ファイル (JSON) が期待される構造に従っているかを検証し、
問題があれば警告ログを出力します。
"""

import logging
from typing import Any, Dict, List, Optional, Set

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Schema definitions (field name → expected Python type or callable)
# ---------------------------------------------------------------------------

AGENT_FIELDS: Dict[str, Any] = {
    "agent_id": str,
    "persona": str,
    "action_probabilities": dict,
    "opinion_params": dict,
}

SCENARIO_FIELDS: Dict[str, Any] = {
    "symbol": str,
    "name": str,
    "decision_mode": str,
}

SIMULATION_PARAM_FIELDS: Dict[str, Any] = {
    "inaction_threshold": (int, float),
    "vote_reward_threshold": (int, float),
    "llm_concurrency": int,
    "risk_threshold_caution": (int, float),
    "risk_threshold_warning": (int, float),
    "security_intervention_reward": bool,
    "dynamic_network": bool,
}

INCENTIVE_PARAM_FIELDS: Dict[str, Any] = {
    "actions": dict,
    "rewards": dict,
}


def _check_type(value: Any, expected: Any, path: str) -> Optional[str]:
    if isinstance(expected, type) or isinstance(expected, tuple):
        if not isinstance(value, expected):
            expected_name = expected.__name__ if isinstance(expected, type) else " | ".join(t.__name__ for t in expected)
            return f"{path}: expected {expected_name}, got {type(value).__name__}"
    return None


def validate_agents_config(config: Dict[str, Any]) -> List[str]:
    warnings: List[str] = []
    agents: List[Dict] = config.get("agents", [])
    if not isinstance(agents, list):
        warnings.append("agents_config: key 'agents' must be a list")
        return warnings
    for i, agent in enumerate(agents):
        prefix = f"agents_config.agents[{i}]"
        for field, expected_type in AGENT_FIELDS.items():
            if field not in agent:
                warnings.append(f"{prefix}: missing required field '{field}'")
            else:
                err = _check_type(agent[field], expected_type, f"{prefix}.{field}")
                if err:
                    warnings.append(err)
        ap = agent.get("action_probabilities", {})
        for action in ("create_post", "vote_post", "do_nothing"):
            if action not in ap:
                warnings.append(f"{prefix}.action_probabilities: missing '{action}'")
    return warnings


def validate_scenarios_config(config: Dict[str, Any]) -> List[str]:
    warnings: List[str] = []
    scenarios: List[Dict] = config.get("scenarios", [])
    if not isinstance(scenarios, list):
        warnings.append("scenarios_config: key 'scenarios' must be a list")
        return warnings
    for i, scenario in enumerate(scenarios):
        prefix = f"scenarios_config.scenarios[{i}]"
        for field, expected_type in SCENARIO_FIELDS.items():
            if field not in scenario:
                warnings.append(f"{prefix}: missing required field '{field}'")
            else:
                err = _check_type(scenario[field], expected_type, f"{prefix}.{field}")
                if err:
                    warnings.append(err)
    symbols: List[str] = []
    for s in scenarios:
        sym = s.get("symbol", "")
        if sym in symbols:
            warnings.append(f"Duplicate scenario symbol: '{sym}'")
        symbols.append(sym)
    return warnings


def validate_simulation_config(config: Dict[str, Any]) -> List[str]:
    warnings: List[str] = []
    params = config.get("parameters", {})
    if not isinstance(params, dict):
        warnings.append("simulation_config: key 'parameters' must be a dict")
        return warnings
    for field, expected_type in SIMULATION_PARAM_FIELDS.items():
        if field not in params:
            warnings.append(f"parameters: missing recommended field '{field}'")
        else:
            err = _check_type(params[field], expected_type, f"parameters.{field}")
            if err:
                warnings.append(err)
    valid_topos = {"small_world", "random", "barabasi_albert"}
    net = config.get("network_defaults", {})
    if isinstance(net, dict) and net.get("topology") not in valid_topos:
        warnings.append(
            f"network_defaults.topology: unsupported '{net.get('topology')}' "
            f"(expected one of {valid_topos})"
        )
    return warnings


def validate_incentives_config(config: Dict[str, Any]) -> List[str]:
    warnings: List[str] = []
    incentives = config.get("incentives", {})
    if not isinstance(incentives, dict):
        warnings.append("incentives_config: key 'incentives' must be a dict")
        return warnings
    actions = incentives.get("actions", {})
    for action_name, action_def in actions.items():
        if isinstance(action_def, dict) and "cost" not in action_def:
            warnings.append(f"incentives.actions.{action_name}: missing 'cost'")
    for field, expected_type in INCENTIVE_PARAM_FIELDS.items():
        if field in incentives:
            err = _check_type(incentives[field], expected_type, f"incentives.{field}")
            if err:
                warnings.append(err)
    return warnings


def validate_all(configs: Dict[str, Any]) -> None:
    validators = {
        "agents": validate_agents_config,
        "simulation": validate_simulation_config,
        "incentives": validate_incentives_config,
        "scenarios": validate_scenarios_config,
    }
    total_warnings = 0
    for key, validator in validators.items():
        cfg = configs.get(key, {})
        warnings = validator(cfg)
        for w in warnings:
            logger.warning("Config validation: %s", w)
            total_warnings += 1
    if total_warnings == 0:
        logger.info("Config validation: all schemas OK")
