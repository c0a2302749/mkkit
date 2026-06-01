"""設定スキーマバリデーションのテスト"""

from src.config_validator import (
    validate_agents_config,
    validate_scenarios_config,
    validate_simulation_config,
    validate_incentives_config,
)


class TestAgentsConfig:
    def test_valid_agents_passes(self):
        config = {"agents": [
            {"agent_id": "a1", "persona": "A", "action_probabilities": {
                "create_post": 0.3, "vote_post": 0.6, "do_nothing": 0.1,
            }, "opinion_params": {}},
        ]}
        warnings = validate_agents_config(config)
        assert len(warnings) == 0

    def test_missing_agent_id(self):
        config = {"agents": [
            {"persona": "A", "action_probabilities": {}, "opinion_params": {}},
        ]}
        warnings = validate_agents_config(config)
        assert any("agent_id" in w for w in warnings)

    def test_missing_action_probability_key(self):
        config = {"agents": [
            {"agent_id": "a1", "persona": "A",
             "action_probabilities": {"create_post": 1.0},
             "opinion_params": {}},
        ]}
        warnings = validate_agents_config(config)
        assert any("vote_post" in w for w in warnings)

    def test_wrong_type_returns_warning(self):
        config = {"agents": [{"agent_id": 123, "persona": "A",
                               "action_probabilities": {"create_post": 0.3, "vote_post": 0.3, "do_nothing": 0.4},
                               "opinion_params": {}}]}
        warnings = validate_agents_config(config)
        assert any("str" in w for w in warnings)


class TestScenariosConfig:
    def test_valid_scenarios_passes(self):
        config = {"scenarios": [
            {"symbol": "test", "name": "Test", "decision_mode": "llm"},
        ]}
        warnings = validate_scenarios_config(config)
        assert len(warnings) == 0

    def test_duplicate_symbols(self):
        config = {"scenarios": [
            {"symbol": "dup", "name": "A", "decision_mode": "llm"},
            {"symbol": "dup", "name": "B", "decision_mode": "mock"},
        ]}
        warnings = validate_scenarios_config(config)
        assert any("Duplicate" in w for w in warnings)

    def test_missing_symbol(self):
        config = {"scenarios": [{"name": "NoSymbol", "decision_mode": "llm"}]}
        warnings = validate_scenarios_config(config)
        assert any("symbol" in w for w in warnings)


class TestSimulationConfig:
    def test_valid_params_passes(self):
        config = {"parameters": {
            "inaction_threshold": 5,
            "vote_reward_threshold": 5,
            "llm_concurrency": 5,
            "risk_threshold_caution": 0.3,
            "risk_threshold_warning": 0.6,
            "security_intervention_reward": False,
            "dynamic_network": False,
        }, "network_defaults": {"topology": "small_world"}}
        warnings = validate_simulation_config(config)
        assert len(warnings) == 0

    def test_wrong_param_type(self):
        config = {"parameters": {"inaction_threshold": "five"}}
        warnings = validate_simulation_config(config)
        assert any("int" in w for w in warnings)

    def test_invalid_topology(self):
        config = {"parameters": {}, "network_defaults": {"topology": "invalid_topo"}}
        warnings = validate_simulation_config(config)
        assert any("topology" in w for w in warnings)

    def test_missing_recommended(self):
        config = {"parameters": {}, "network_defaults": {"topology": "small_world"}}
        warnings = validate_simulation_config(config)
        assert len(warnings) > 0


class TestIncentivesConfig:
    def test_valid_incentives_passes(self):
        config = {"incentives": {"actions": {"vote": {"cost": -0.5}},
                                  "rewards": {"post_author": {"per_vote": 1.5}}}}
        warnings = validate_incentives_config(config)
        assert len(warnings) == 0

    def test_missing_cost(self):
        config = {"incentives": {"actions": {"vote": {}}}}
        warnings = validate_incentives_config(config)
        assert any("cost" in w for w in warnings)
