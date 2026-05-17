from math import isclose
from src.opinion_dynamics import OpinionDynamicsEngine
from src.models import Agent, PersonaType, OpinionParams


def _make_agent(persona=PersonaType.RATIONAL, **overrides) -> Agent:
    params = OpinionParams(
        alpha=overrides.get("alpha", 0.3),
        beta=overrides.get("beta", 0.2),
        gamma=overrides.get("gamma", 0.15),
        lambda_=overrides.get("lambda_", 0.5),
        w_sys=overrides.get("w_sys", 0.4),
        w_sns=overrides.get("w_sns", 0.4),
        b=overrides.get("b", 0.1),
    )
    return Agent(
        agent_id="test_agent", persona=persona,
        balance=100, reputation=50, opinion_params=params,
    )


class TestRiskPerception:
    def test_zero_inputs(self):
        R = OpinionDynamicsEngine.compute_risk_raw(W=0.0, S_R=0.0, params=_make_agent().opinion_params)
        expected = 1.0 / (1.0 + 1.0 / 2.71828**0.1)
        assert isclose(R, expected, rel_tol=1e-3)

    def test_high_system_warning(self):
        agent = _make_agent(w_sys=0.8, b=0.0)
        R = OpinionDynamicsEngine.compute_risk_raw(W=1.0, S_R=0.0, params=agent.opinion_params)
        assert R > 0.5

    def test_high_social_risk(self):
        agent = _make_agent(w_sns=0.8, b=0.0)
        R = OpinionDynamicsEngine.compute_risk_raw(W=0.0, S_R=1.0, params=agent.opinion_params)
        assert R > 0.5

    def test_risk_update_smoothing(self):
        R_new = OpinionDynamicsEngine.update_risk_perception(0.0, 1.0, 0.2)
        assert isclose(R_new, 0.2, rel_tol=1e-3)

    def test_risk_update_no_smoothing(self):
        R_new = OpinionDynamicsEngine.update_risk_perception(0.0, 0.85, 1.0)
        assert isclose(R_new, 0.85, rel_tol=1e-3)

    def test_risk_update_no_change(self):
        R_new = OpinionDynamicsEngine.update_risk_perception(0.7, 0.2, 0.0)
        assert isclose(R_new, 0.7, rel_tol=1e-3)


class TestOpinionUpdate:
    def test_no_change_when_all_zero(self):
        O = OpinionDynamicsEngine.compute_opinion_update(
            prev_O=0.5, initial_O=0.5, peer_pressure=0.0, risk=0.0,
            effective_alpha=0.0, effective_beta=0.0, gamma=0.0,
        )
        assert isclose(O, 0.5, rel_tol=1e-3)

    def test_peer_pressure_increases_opinion(self):
        O = OpinionDynamicsEngine.compute_opinion_update(
            prev_O=0.5, initial_O=0.5, peer_pressure=0.8, risk=0.0,
            effective_alpha=0.5, effective_beta=0.0, gamma=0.0,
        )
        assert O > 0.5

    def test_risk_reduces_opinion(self):
        O = OpinionDynamicsEngine.compute_opinion_update(
            prev_O=0.7, initial_O=0.5, peer_pressure=0.0, risk=0.8,
            effective_alpha=0.0, effective_beta=0.5, gamma=0.0,
        )
        assert O < 0.7

    def test_belief_resistance_pulls_back(self):
        O = OpinionDynamicsEngine.compute_opinion_update(
            prev_O=0.9, initial_O=0.5, peer_pressure=0.0, risk=0.0,
            effective_alpha=0.0, effective_beta=0.0, gamma=0.5,
        )
        assert 0.5 < O < 0.9

    def test_clipping_upper(self):
        O = OpinionDynamicsEngine.compute_opinion_update(
            prev_O=0.95, initial_O=0.5, peer_pressure=2.0, risk=0.0,
            effective_alpha=1.0, effective_beta=0.0, gamma=0.0,
        )
        assert O <= 1.0

    def test_clipping_lower(self):
        O = OpinionDynamicsEngine.compute_opinion_update(
            prev_O=0.05, initial_O=0.5, peer_pressure=0.0, risk=2.0,
            effective_alpha=0.0, effective_beta=1.0, gamma=0.0,
        )
        assert O >= 0.0


class TestEmotionModulation:
    def test_anxiety_amplifies_beta(self):
        agent = _make_agent(beta=0.3)
        _, eff_b = OpinionDynamicsEngine.adjust_params_by_emotion(
            agent.opinion_params, anxiety=0.8, conformity=0.0,
        )
        assert eff_b > agent.opinion_params.beta

    def test_conformity_amplifies_alpha(self):
        agent = _make_agent(alpha=0.3)
        eff_a, _ = OpinionDynamicsEngine.adjust_params_by_emotion(
            agent.opinion_params, anxiety=0.0, conformity=0.8,
        )
        assert eff_a > agent.opinion_params.alpha


class TestInitialOpinion:
    def test_rational_default(self):
        agent = _make_agent(PersonaType.RATIONAL)
        O = OpinionDynamicsEngine.get_initial_opinion(agent.persona, agent.opinion_params)
        assert isclose(O, 0.5, abs_tol=0.3)

    def test_security_skeptical_distribution(self):
        """Security Expert は過半数のケースで O_i <= 0.5（やや懐疑的）"""
        results = [OpinionDynamicsEngine.get_initial_opinion(
            PersonaType.SECURITY_EXPERT, _make_agent().opinion_params
        ) for _ in range(200)]
        assert sum(1 for r in results if r <= 0.5) > len(results) * 0.5

    def test_authority_favorable_distribution(self):
        """AuthorityFollower は過半数のケースで O_i >= 0.5（やや好意的）"""
        results = [OpinionDynamicsEngine.get_initial_opinion(
            PersonaType.AUTHORITY_FOLLOWER, _make_agent().opinion_params
        ) for _ in range(200)]
        assert sum(1 for r in results if r >= 0.5) > len(results) * 0.5

    def test_agitator_default_opinion(self):
        """Agitator は過半数のケースで O_i >= 0.5（やや高め）"""
        results = [OpinionDynamicsEngine.get_initial_opinion(
            PersonaType.AGITATOR, _make_agent().opinion_params
        ) for _ in range(200)]
        assert sum(1 for r in results if r >= 0.5) > len(results) * 0.5
        assert sum(1 for r in results if r >= 0.6) > len(results) * 0.3
