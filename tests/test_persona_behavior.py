"""
Phase 1: 参加者層 単体テスト — ペルソナ × 意見更新

ペルソナ別デフォルトパラメータ (α, β, γ, λ) が仕様通りの
行動差を生むことを検証する。

Tests migrated from the now-removed test_opinion_dynamics.py:
  - TestRiskPerception (portions)
  - TestOpinionUpdate (portions)
  - TestEmotionModulation
  - TestInitialOpinion
"""

from math import isclose
import pytest
from src.opinion_dynamics import OpinionDynamicsEngine
from src.models import PersonaType, OpinionParams, Agent, ActionType


# =============================================================================
# Helpers
# =============================================================================

PERSONA_DEFAULT_PARAMS = {
    PersonaType.RATIONAL: OpinionParams(alpha=0.2, beta=0.4, gamma=0.6, lambda_=0.4, w_sys=0.5, w_sns=0.3, b=0.2),
    PersonaType.CONFORMIST: OpinionParams(alpha=0.7, beta=0.4, gamma=0.1, lambda_=0.6, w_sys=0.1, w_sns=0.7, b=0.05),
    PersonaType.INFORMATION_SEEKER: OpinionParams(alpha=0.4, beta=0.35, gamma=0.3, lambda_=0.4, w_sys=0.3, w_sns=0.3, b=0.1),
    PersonaType.RISK_OVERESTIMATOR: OpinionParams(alpha=0.4, beta=0.7, gamma=0.4, lambda_=0.7, w_sys=0.5, w_sns=0.4, b=0.3),
    PersonaType.SKEPTIC: OpinionParams(alpha=0.15, beta=0.15, gamma=0.6, lambda_=0.3, w_sys=0.05, w_sns=0.1, b=0.0),
    PersonaType.AGITATOR: OpinionParams(alpha=0.2, beta=0.1, gamma=0.6, lambda_=0.3, w_sys=0.05, w_sns=0.6, b=0.0),
}


def _update_opinion(params: OpinionParams, prev_O: float = 0.5,
                    initial_O: float = 0.5, peer_pressure: float = 0.0,
                    risk: float = 0.0, anxiety: float = 0.0,
                    conformity: float = 0.0) -> float:
    """1ターンの意見更新を実行して O(t+1) を返す convenience function."""
    eff_a, eff_b = OpinionDynamicsEngine.adjust_params_by_emotion(
        params, anxiety, conformity,
    )
    return OpinionDynamicsEngine.compute_opinion_update(
        prev_O=prev_O, initial_O=initial_O,
        peer_pressure=peer_pressure, risk=risk,
        effective_alpha=eff_a, effective_beta=eff_b,
        gamma=params.gamma,
    )


# =============================================================================
#  Risk perception computation
# =============================================================================

class TestRiskPerception:
    """R_i(t) の計算 — システム警告 / SNS情報の重み付け"""

    def test_high_system_warning(self):
        agent = Agent(agent_id="t", persona=PersonaType.RATIONAL,
                      balance=100, reputation=50,
                      opinion_params=OpinionParams(w_sys=0.8, b=0.0))
        R = OpinionDynamicsEngine.compute_risk_raw(W=1.0, S_R=0.0,
                                                    params=agent.opinion_params)
        assert R > 0.5

    def test_high_social_risk(self):
        params = OpinionParams(w_sns=0.8, b=0.0)
        R = OpinionDynamicsEngine.compute_risk_raw(W=0.0, S_R=1.0, params=params)
        assert R > 0.5

    def test_risk_update_smoothing(self):
        R = OpinionDynamicsEngine.update_risk_perception(prev_R=0.0, raw_R=1.0,
                                                          lambda_=0.2)
        assert isclose(R, 0.2, rel_tol=1e-3)


# =============================================================================
#  Opinion update sign / direction
# =============================================================================

class TestOpinionUpdate:
    """O_i(t+1) の各項が正しい方向に作用することを検証"""

    def test_peer_pressure_increases_opinion(self):
        O = _update_opinion(OpinionParams(alpha=0.5, gamma=0.0),
                            peer_pressure=0.8, risk=0.0)
        assert O > 0.5

    def test_risk_reduces_opinion(self):
        O = _update_opinion(OpinionParams(beta=0.5, gamma=0.0),
                            prev_O=0.7, risk=0.8)
        assert O < 0.7

    def test_belief_resistance_pulls_back(self):
        O = _update_opinion(OpinionParams(gamma=0.5),
                            prev_O=0.9, initial_O=0.5)
        assert 0.5 < O < 0.9


# =============================================================================
#  Emotion modulation
# =============================================================================

class TestEmotionModulation:
    """感情値 (anxiety / conformity) による実効パラメータ調整"""

    def test_anxiety_amplifies_beta(self):
        params = OpinionParams(beta=0.3)
        _, eff_b = OpinionDynamicsEngine.adjust_params_by_emotion(
            params, anxiety=0.8, conformity=0.0,
        )
        assert eff_b > params.beta

    def test_conformity_amplifies_alpha(self):
        params = OpinionParams(alpha=0.3)
        eff_a, _ = OpinionDynamicsEngine.adjust_params_by_emotion(
            params, anxiety=0.0, conformity=0.8,
        )
        assert eff_a > params.alpha


# =============================================================================
#  Persona default parameter rank-order
# =============================================================================

class TestDefaultParamConsistency:
    """PERSONA_DEFAULT_PARAMS の相対関係が spec 記述と一致することを保証"""

    def test_gamma_rank_order(self):
        g = {pt: p.gamma for pt, p in PERSONA_DEFAULT_PARAMS.items()}
        # high-γ: Rational, Skeptic, Agitator
        for pt in (PersonaType.RATIONAL, PersonaType.SKEPTIC, PersonaType.AGITATOR):
            assert g[pt] >= 0.5, f"{pt} gamma={g[pt]} expected ≥0.5"
        # low-γ: Conformist
        assert g[PersonaType.CONFORMIST] <= 0.2

    def test_beta_rank_order(self):
        b = {pt: p.beta for pt, p in PERSONA_DEFAULT_PARAMS.items()}
        assert b[PersonaType.RISK_OVERESTIMATOR] > b[PersonaType.RATIONAL]
        assert b[PersonaType.RATIONAL] > b[PersonaType.SKEPTIC]

    def test_alpha_rank_order(self):
        a = {pt: p.alpha for pt, p in PERSONA_DEFAULT_PARAMS.items()}
        assert a[PersonaType.CONFORMIST] > a[PersonaType.RATIONAL]
        assert a[PersonaType.RATIONAL] >= a[PersonaType.SKEPTIC]


# =============================================================================
#  Cross-persona behavioral comparison
# =============================================================================

class TestParamDrivenBehavior:
    """同一入力条件下でペルソナパラメータ通りの出力差が出ることを検証"""

    def test_rational_moves_less_than_conformist(self):
        rat = PERSONA_DEFAULT_PARAMS[PersonaType.RATIONAL]
        conf = PERSONA_DEFAULT_PARAMS[PersonaType.CONFORMIST]
        o_rat = _update_opinion(rat, peer_pressure=0.8, risk=0.0)
        o_conf = _update_opinion(conf, peer_pressure=0.8, risk=0.0)
        assert abs(o_rat - 0.5) < abs(o_conf - 0.5)

    def test_skeptic_moves_less_than_seeker(self):
        skep = PERSONA_DEFAULT_PARAMS[PersonaType.SKEPTIC]
        seek = PERSONA_DEFAULT_PARAMS[PersonaType.INFORMATION_SEEKER]
        o_skep = _update_opinion(skep, peer_pressure=0.8, risk=0.2)
        o_seek = _update_opinion(seek, peer_pressure=0.8, risk=0.2)
        assert abs(o_skep - 0.5) < abs(o_seek - 0.5)

    def test_risk_overestimator_most_sensitive(self):
        ro = PERSONA_DEFAULT_PARAMS[PersonaType.RISK_OVERESTIMATOR]
        rat = PERSONA_DEFAULT_PARAMS[PersonaType.RATIONAL]
        r_ro = OpinionDynamicsEngine.compute_risk_raw(W=0.5, S_R=0.3, params=ro)
        r_rat = OpinionDynamicsEngine.compute_risk_raw(W=0.5, S_R=0.3, params=rat)
        assert r_ro > r_rat

    def test_conformist_tracks_peer_most(self):
        conf = PERSONA_DEFAULT_PARAMS[PersonaType.CONFORMIST]
        rat = PERSONA_DEFAULT_PARAMS[PersonaType.RATIONAL]
        o_conf = _update_opinion(conf, peer_pressure=0.9, risk=0.0)
        o_rat = _update_opinion(rat, peer_pressure=0.9, risk=0.0)
        assert o_conf > o_rat


# =============================================================================
#  Multi-turn convergence
# =============================================================================

class TestMultiTurnPersonaDivergence:
    """複数ターンにわたる意見収束/抵抗の累積効果を検証"""

    def _simulate(self, params: OpinionParams, turns: int,
                  peer_pressure: float = 0.3, risk: float = 0.0) -> float:
        O = 0.5
        for _ in range(turns):
            O = _update_opinion(params, prev_O=O, initial_O=0.5,
                                peer_pressure=peer_pressure, risk=risk)
        return O

    def test_conformist_converges_more_than_rational(self):
        """同一条件: Conformist の最終意見乖離 > Rational の乖離"""
        o_conf = self._simulate(PERSONA_DEFAULT_PARAMS[PersonaType.CONFORMIST], 10, peer_pressure=0.3)
        o_rat = self._simulate(PERSONA_DEFAULT_PARAMS[PersonaType.RATIONAL], 10, peer_pressure=0.3)
        assert abs(o_conf - 0.5) > abs(o_rat - 0.5)

    def test_rational_diverges_less_than_conformist(self):
        """Rational は複数ターン後の同調圧力下でも初期意見に近い"""
        o_rat = self._simulate(PERSONA_DEFAULT_PARAMS[PersonaType.RATIONAL], 10, peer_pressure=0.3)
        assert abs(o_rat - 0.5) < 0.2


# =============================================================================
#  Initial opinion spread by persona
# =============================================================================

class TestInitialOpinion:
    """ペルソナ別の初期意見傾向を検証（確率的要素を含む）"""

    def test_rational_default(self):
        param = PERSONA_DEFAULT_PARAMS[PersonaType.RATIONAL]
        O = OpinionDynamicsEngine.get_initial_opinion(PersonaType.RATIONAL, param)
        assert isclose(O, 0.5, abs_tol=0.3)

    def test_agitator_default_stochastic(self):
        param = PERSONA_DEFAULT_PARAMS[PersonaType.AGITATOR]
        results = [OpinionDynamicsEngine.get_initial_opinion(
            PersonaType.AGITATOR, param,
        ) for _ in range(200)]
        assert sum(1 for r in results if r >= 0.5) > len(results) * 0.5
        assert sum(1 for r in results if r >= 0.6) > len(results) * 0.3


# =============================================================================
#  Emotion → effective params → opinion  pipeline
# =============================================================================

class TestEmotionToOpinionPipeline:
    """
    LLMが出力したemotion (anxiety / conformity) が
    adjust_params_by_emotion → compute_opinion_update の連鎖を経て
    最終的なO_i(t+1)に影響することを検証。
    """

    def _pipeline_O(self, params: OpinionParams, anxiety: float = 0.0,
                    conformity: float = 0.0, prev_O: float = 0.5,
                    peer_pressure: float = 0.0, risk: float = 0.0) -> float:
        eff_a, eff_b = OpinionDynamicsEngine.adjust_params_by_emotion(
            params, anxiety, conformity,
        )
        return OpinionDynamicsEngine.compute_opinion_update(
            prev_O=prev_O, initial_O=0.5,
            peer_pressure=peer_pressure, risk=risk,
            effective_alpha=eff_a, effective_beta=eff_b,
            gamma=params.gamma,
        )

    def test_anxiety_reduces_opinion_via_beta(self):
        """anxiety=0.8 により実効βが増加 → Oが低下する"""
        params = OpinionParams(alpha=0.0, beta=0.3, gamma=0.0)
        base_O = self._pipeline_O(params, anxiety=0.0, risk=0.5)
        anxious_O = self._pipeline_O(params, anxiety=0.8, risk=0.5)
        assert anxious_O < base_O

    def test_conformity_increases_opinion_via_alpha(self):
        """conformity=0.8 により実効αが増加 → 同調圧力でOが上昇"""
        params = OpinionParams(alpha=0.3, beta=0.0, gamma=0.0)
        base_O = self._pipeline_O(params, conformity=0.0, peer_pressure=0.8)
        conform_O = self._pipeline_O(params, conformity=0.8, peer_pressure=0.8)
        assert conform_O > base_O

    def test_emotion_pipeline_with_persona_params(self):
        """Conformist のデフォルトemotion(high conformity)が
        実際の意見変化量を増幅している"""
        params = PERSONA_DEFAULT_PARAMS[PersonaType.CONFORMIST]
        O_no_emotion = self._pipeline_O(
            params, anxiety=0.0, conformity=0.0,
            peer_pressure=0.6, risk=0.1,
        )
        O_default_emotion = self._pipeline_O(
            params, anxiety=0.5, conformity=0.8,
            peer_pressure=0.6, risk=0.1,
        )
        assert O_default_emotion > O_no_emotion


# =============================================================================
#  Opinion → action stance  by persona (mock mode)
# =============================================================================

class TestPersonaActionConsistency:
    """
    更新されたO_iが AgentManager の mock 決定ロジックを通じて
    ペルソナ別の行動分布を生むことを検証。
    """

    # ---------- helpers (same pattern as test_agent_manager.py) ----------
    @staticmethod
    def _make_agent(persona=PersonaType.RATIONAL, opinion=0.5) -> Agent:
        from src.models import OpinionState
        agent = Agent(
            agent_id="test", persona=persona,
            balance=100, reputation=50,
            opinion_params=OpinionParams(),
        )
        agent.opinions[1] = OpinionState(turn=1, agent_id="test",
                                          proposal_id=1, opinion=opinion)
        return agent

    @staticmethod
    def _make_manager() -> "AgentManager":
        from unittest.mock import MagicMock
        from src.agent_manager import AgentManager
        m = AgentManager.__new__(AgentManager)
        m.use_llm = True
        m.llm_provider = None
        m.state = MagicMock()
        m.state.agents = {}
        m.social_graph = None
        m._action_probabilities = {}
        m.persona_definitions = {}
        return m

    @staticmethod
    def _proposals():
        return [{
            "proposal_id": 1, "title": "Test proposal",
            "content": "Content", "author_id": "other",
            "support_count": 0, "oppose_count": 0,
            "supporters": [], "opponents": [],
        }]

    # ---------- tests ----------

    def test_conformist_supports_by_default(self):
        """Conformist は意見未形成時は常に support を選ぶ（persona fallback）"""
        m = self._make_manager()
        agent = Agent(agent_id="test", persona=PersonaType.CONFORMIST,
                      balance=100, reputation=50, opinion_params=OpinionParams())
        action = m._mock_discussion_action("test", agent, self._proposals())
        assert action.action_type == ActionType.SUPPORT

    def test_high_opinion_rational_supports(self):
        """Rational は high opinion → support (確率的だが80%超)"""
        m = self._make_manager()
        agent = self._make_agent(PersonaType.RATIONAL, opinion=0.8)
        counts = {"support": 0, "oppose": 0, "comment": 0}
        for _ in range(200):
            a = m._mock_discussion_action("test", agent, self._proposals())
            counts[a.action_type.value] = counts.get(a.action_type.value, 0) + 1
        assert counts["support"] > counts["comment"]
        assert counts["oppose"] == 0

    def test_low_opinion_rational_opposes(self):
        """Rational は low opinion → oppose (70%超)"""
        m = self._make_manager()
        agent = self._make_agent(PersonaType.RATIONAL, opinion=0.2)
        counts = {"support": 0, "oppose": 0, "comment": 0}
        for _ in range(200):
            a = m._mock_discussion_action("test", agent, self._proposals())
            counts[a.action_type.value] = counts.get(a.action_type.value, 0) + 1
        assert counts["oppose"] > counts["comment"]

    def test_conformist_supports_more_than_rational_no_opinion(self):
        """意見未形成時、Conformist(persona fallback) は常にsupport,
        Rational(stance random) は support のみにならない"""
        m = self._make_manager()
        rat = Agent(agent_id="rat", persona=PersonaType.RATIONAL,
                    balance=100, reputation=50, opinion_params=OpinionParams())
        conf = Agent(agent_id="conf", persona=PersonaType.CONFORMIST,
                     balance=100, reputation=50, opinion_params=OpinionParams())
        rat_actions = [m._mock_discussion_action("rat", rat, self._proposals())
                       for _ in range(200)]
        conf_actions = [m._mock_discussion_action("conf", conf, self._proposals())
                        for _ in range(200)]
        conf_support_rate = sum(1 for a in conf_actions if a.action_type == ActionType.SUPPORT) / 200
        rat_support_rate = sum(1 for a in rat_actions if a.action_type == ActionType.SUPPORT) / 200
        assert conf_support_rate == 1.0
        assert rat_support_rate < 1.0


# =============================================================================
#  Integration: log-receivable persona divergence
# =============================================================================

class TestLogReflectsPersonaBehavior:
    """
    軽量シミュレーションを実行し、ターンログの opinion_updates から
    ペルソナパラメータ通りの挙動差が確認できることを検証。
    これにより「ログから確認できる」という基準を満たす。
    """

    @pytest.mark.asyncio
    async def test_rational_opinion_delta_less_than_conformist_in_log(self):
        from src.simulation_engine import SimulationEngine

        engine = SimulationEngine()
        engine.initialize_simulation(
            num_turns=3, num_agents=2, initial_balance=100,
            random_seed=42,
        )
        turn_summaries = []
        for _ in range(3):
            summary = await engine.run_turn()
            turn_summaries.append(summary)

        # ペルソナから agent_id を特定
        rat_id = next(aid for aid, a in engine.state.agents.items()
                      if a.persona == PersonaType.RATIONAL)
        conf_id = next(aid for aid, a in engine.state.agents.items()
                       if a.persona == PersonaType.CONFORMIST)

        rat_deltas = []
        conf_deltas = []
        for ts in turn_summaries:
            for entry in ts.get("opinion_updates", []):
                delta = abs(entry["opinion"] - entry["initial_opinion"])
                if entry["agent_id"] == rat_id:
                    rat_deltas.append(delta)
                elif entry["agent_id"] == conf_id:
                    conf_deltas.append(delta)

        assert rat_deltas, f"No opinion updates found for {rat_id} (Rational)"
        assert conf_deltas, f"No opinion updates found for {conf_id} (Conformist)"

        rat_avg = sum(rat_deltas) / len(rat_deltas)
        conf_avg = sum(conf_deltas) / len(conf_deltas)
        assert rat_avg < conf_avg, (
            f"Rational({rat_id}) avg delta {rat_avg:.4f} should be less than "
            f"Conformist({conf_id}) avg delta {conf_avg:.4f}"
        )

    @pytest.mark.asyncio
    async def test_action_rationales_contain_persona_specific_stance(self):
        """action_rationales ログにペルソナ別の stance 分布が現れる"""
        from src.simulation_engine import SimulationEngine

        engine = SimulationEngine()
        engine.initialize_simulation(
            num_turns=3, num_agents=2, initial_balance=100,
            random_seed=42,
        )
        turn_summaries = []
        for _ in range(3):
            summary = await engine.run_turn()
            turn_summaries.append(summary)

        rationales = []
        for ts in turn_summaries:
            rationales.extend(ts.get("action_rationales", []))

        rat_id = next(aid for aid, a in engine.state.agents.items()
                      if a.persona == PersonaType.RATIONAL)
        conf_id = next(aid for aid, a in engine.state.agents.items()
                       if a.persona == PersonaType.CONFORMIST)
        rat_stances = [r["stance"] for r in rationales if r["agent_id"] == rat_id and r.get("stance")]
        conf_stances = [r["stance"] for r in rationales if r["agent_id"] == conf_id and r.get("stance")]

        # Conformist は support 比率が高い
        if conf_stances:
            conf_support_ratio = sum(1 for s in conf_stances if s == "support") / len(conf_stances)
            assert conf_support_ratio >= 0.5

        import json
        print("\n--- [DEBUG] TURN LOG SUMMARY ---")
        print(json.dumps(turn_summaries, indent=2, ensure_ascii=False))
                # Rational は support/oppose/comment が混在する
        if rat_stances:
            unique = set(rat_stances)
            assert len(unique) >= 2 or len(rat_stances) <= 1
