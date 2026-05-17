"""
数理モデルによる意見動学エンジン

以下の数式を実装:

【リスク認識更新】
  R̃_i(t) = w_sys · W_i(t) + w_sns · S_i^R(t) + b_i
  R_i^raw(t) = sigmoid(R̃_i(t))
  R_i(t) = (1 - λ_i) · R_i(t-1) + λ_i · R_i^raw(t)

【意見（スタンス）更新】
  O_i(t+1) = clip(O_i(t) + α_i · S_i^O(t) - β_i · R_i(t) - γ_i · (O_i(t) - O_i(0)), 0, 1)
"""

from __future__ import annotations

import math
import random
from typing import Dict, List, Optional, Tuple, TYPE_CHECKING

from src.models import Agent, OpinionState, OpinionParams, PersonaType

if TYPE_CHECKING:
    from src.social_graph import SocialGraph


class OpinionDynamicsEngine:
    """
    数理モデルに基づく意見更新エンジン。
    各エージェントの R_i(t), O_i(t) をターンごとに更新する。
    """

    @staticmethod
    def sigmoid(x: float) -> float:
        if x > 20:
            return 1.0
        if x < -20:
            return 0.0
        return 1.0 / (1.0 + math.exp(-x))

    @staticmethod
    def compute_risk_raw(
        W: float,
        S_R: float,
        params: OpinionParams,
    ) -> float:
        """
        R̃_i(t) = w_sys · W_i(t) + w_sns · S_i^R(t) + b_i
        → R_i^raw(t) = sigmoid(R̃_i(t))
        """
        raw = params.w_sys * W + params.w_sns * S_R + params.b
        return OpinionDynamicsEngine.sigmoid(raw)

    @staticmethod
    def update_risk_perception(
        prev_R: float,
        raw_R: float,
        lambda_: float,
    ) -> float:
        """
        R_i(t) = (1 - λ) · R_i(t-1) + λ · R_i^raw(t)
        """
        return (1.0 - lambda_) * prev_R + lambda_ * raw_R

    @staticmethod
    def compute_opinion_update(
        prev_O: float,
        initial_O: float,
        peer_pressure: float,
        risk: float,
        effective_alpha: float,
        effective_beta: float,
        gamma: float,
    ) -> float:
        """
        O_i(t+1) = clip(O_i(t) + α·S_O - β·R - γ·(O_i - O_i(0)), 0, 1)
        """
        new_O = prev_O + effective_alpha * peer_pressure - effective_beta * risk - gamma * (prev_O - initial_O)
        return max(0.0, min(1.0, new_O))

    @staticmethod
    def adjust_params_by_emotion(
        params: OpinionParams,
        anxiety: float,
        conformity: float,
    ) -> Tuple[float, float]:
        """
        LLM出力の感情値で実効パラメータを調整:
        - anxiety が高い → 実効 β（リスク回避）が増加
        - conformity が高い → 実効 α（同調性）が増加
        """
        eff_alpha = params.alpha * (1.0 + conformity * 0.5)
        eff_beta = params.beta * (1.0 + anxiety * 0.5)
        return eff_alpha, eff_beta

    @staticmethod
    def compute_social_signals(
        agent_id: str,
        proposal_id: int,
        social_graph: "SocialGraph",
        agents: Dict[str, Agent],
    ) -> Tuple[float, float]:
        """
        フォロー中のエージェントから S_R(t), S_O(t) を計算。
        - S_R(t): followeeの平均グローバルリスク認識
        - S_O(t): followeeの中で当該提案に意見を持つ人の平均意見値
        """
        neighbors = social_graph.get_followees(agent_id)
        if not neighbors:
            return 0.0, 0.0

        s_r_sum = 0.0
        s_o_sum = 0.0
        s_r_count = 0
        s_o_count = 0

        for nid in neighbors:
            neighbor = agents.get(nid)
            if neighbor is None:
                continue
            s_r_sum += neighbor.global_risk
            s_r_count += 1
            if proposal_id in neighbor.opinions:
                s_o_sum += neighbor.opinions[proposal_id].opinion
                s_o_count += 1

        avg_S_R = s_r_sum / s_r_count if s_r_count > 0 else 0.0
        avg_S_O = s_o_sum / s_o_count if s_o_count > 0 else 0.0
        return avg_S_R, avg_S_O

    @staticmethod
    def get_mock_emotion(
        persona: PersonaType,
        params: OpinionParams,
    ) -> Tuple[float, float]:
        """
        Mockモード用: ペルソナに基づく感情値の生成（多少のノイズを含む）
        """
        noise_a = random.uniform(-0.1, 0.1)
        noise_c = random.uniform(-0.1, 0.1)
        anxiety = max(0.0, min(1.0, params.default_anxiety + noise_a))
        conformity = max(0.0, min(1.0, params.default_conformity + noise_c))
        return anxiety, conformity

    @staticmethod
    def get_initial_opinion(
        persona: PersonaType,
        params: OpinionParams,
        proposal_content: str = "",
    ) -> float:
        """
        エージェントが初めて提案に触れた時の初期意見 O_i(0)。
        ペルソナに基づく。Mockではランダム要素を含む。
        """
        base = {
            PersonaType.RATIONAL: 0.5,
            PersonaType.AUTHORITY_FOLLOWER: 0.6,
            PersonaType.CONFORMIST: 0.5,
            PersonaType.INFORMATION_SEEKER: 0.5,
            PersonaType.APATHETIC: 0.5,
            PersonaType.WHALE: 0.6,
            PersonaType.SECURITY_EXPERT: 0.4,
            PersonaType.AGITATOR: 0.7,
        }.get(persona, 0.5)

        noise = random.uniform(-0.2, 0.2)
        return max(0.0, min(1.0, base + noise))

    @classmethod
    def update_agent_for_turn(
        cls,
        agent: Agent,
        proposal_ids: List[int],
        social_graph: "SocialGraph",
        agents: Dict[str, Agent],
        system_risk_score: float,
        turn: int,
    ) -> List[OpinionState]:
        """
        エージェントの全意見を1ターン分更新する。

        Args:
            agent: 更新対象エージェント
            proposal_ids: 更新対象の提案IDリスト
            social_graph: ソーシャルネットワーク
            agents: 全エージェント
            system_risk_score: ガバナンス層からのシステムリスクスコア W_i(t)
            turn: 現在のターン番号

        Returns:
            作成された OpinionState のリスト
        """
        params = agent.opinion_params
        updated_states = []

        W = system_risk_score

        for proposal_id in proposal_ids:
            if proposal_id not in agent.opinions:
                init_O = cls.get_initial_opinion(agent.persona, params)
                agent.opinions[proposal_id] = OpinionState(
                    turn=turn,
                    agent_id=agent.agent_id,
                    proposal_id=proposal_id,
                    opinion=init_O,
                    initial_opinion=init_O,
                )

            prev_state = agent.opinions[proposal_id]

            S_R, S_O = cls.compute_social_signals(
                agent.agent_id, proposal_id, social_graph, agents,
            )

            raw_R = cls.compute_risk_raw(W, S_R, params)
            new_R = cls.update_risk_perception(agent.global_risk, raw_R, params.lambda_)
            agent.global_risk = new_R

            eff_alpha, eff_beta = cls.adjust_params_by_emotion(
                params, agent.last_anxiety, agent.last_conformity,
            )

            new_O = cls.compute_opinion_update(
                prev_O=prev_state.opinion,
                initial_O=prev_state.initial_opinion,
                peer_pressure=S_O,
                risk=new_R,
                effective_alpha=eff_alpha,
                effective_beta=eff_beta,
                gamma=params.gamma,
            )

            new_state = OpinionState(
                turn=turn,
                agent_id=agent.agent_id,
                proposal_id=proposal_id,
                opinion=new_O,
                risk_perception=new_R,
                initial_opinion=prev_state.initial_opinion,
                anxiety=agent.last_anxiety,
                conformity=agent.last_conformity,
                effective_alpha=eff_alpha,
                effective_beta=eff_beta,
            )
            agent.opinions[proposal_id] = new_state
            updated_states.append(new_state)

        return updated_states
