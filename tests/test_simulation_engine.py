from src.simulation_engine import SimulationEngine
from src.models import ActionType


class TestPhaseRouting:
    def test_turn_1_is_proposal(self):
        assert SimulationEngine()._phase_for_turn(1) == "proposal"

    def test_middle_turn_is_discussion(self):
        engine = SimulationEngine()
        engine.state.num_turns = 10
        for t in range(2, 10):
            assert engine._phase_for_turn(t) == "discussion"

    def test_final_turn_is_vote(self):
        engine = SimulationEngine()
        engine.state.num_turns = 10
        assert engine._phase_for_turn(10) == "vote"


class TestRiskyTextDetection:
    def test_detects_risky_keywords(self):
        engine = SimulationEngine()
        assert engine._is_risky_text("exploit vulnerability in contract")

    def test_safe_text(self):
        engine = SimulationEngine()
        assert not engine._is_risky_text("community governance improvement")

    def test_empty_text(self):
        engine = SimulationEngine()
        assert not engine._is_risky_text(None)
        assert not engine._is_risky_text("")


class TestActionCosts:
    def test_propose_cost_negative(self):
        engine = SimulationEngine()
        from src.config_loader import ConfigLoader
        engine.state.config["incentives"] = ConfigLoader.load_incentives_config().get("incentives", {})
        costs = engine._build_action_costs()
        assert costs["propose"] < 0

    def test_do_nothing_cost_zero(self):
        engine = SimulationEngine()
        costs = engine._build_action_costs()
        assert costs["do_nothing"] == 0
