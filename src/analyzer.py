"""
分析インタフェース（StreamAnalyzer protocol）

将来の Apache Flink によるリアルタイムストリーム分析への置き換えを
見据えた抽象化。現状は SyncAnalyzer（同期的な統計計算）がデフォルト。
"""

from __future__ import annotations

from typing import Dict, Any, List, Optional, Protocol
from dataclasses import dataclass, field


@dataclass
class AnalysisResult:
    turn: int
    risk_score: float = 0.0
    opinion_divergence: float = 0.0
    avg_opinion: float = 0.5
    avg_risk_perception: float = 0.0
    avg_anxiety: float = 0.0
    avg_conformity: float = 0.0
    network_density: float = 0.0
    details: Dict[str, Any] = field(default_factory=dict)


class StreamAnalyzer(Protocol):
    def analyze_turn(self, turn_data: Dict) -> AnalysisResult: ...


class SyncAnalyzer:
    """同期的な統計計算（現状のデフォルト実装）"""

    def analyze_turn(self, turn_data: Dict) -> AnalysisResult:
        agents = turn_data.get("agents", {})
        if not agents:
            return AnalysisResult(turn=turn_data.get("turn", 0))

        opinions = []
        risk_perceptions = []
        anxieties = []
        conformities = []

        for agent in agents.values():
            if hasattr(agent, "opinions"):
                for state in agent.opinions.values():
                    opinions.append(state.opinion)
                    risk_perceptions.append(state.risk_perception)
                    anxieties.append(state.anxiety)
                    conformities.append(state.conformity)
            if hasattr(agent, "global_risk"):
                risk_perceptions.append(agent.global_risk)
            if hasattr(agent, "last_anxiety"):
                anxieties.append(agent.last_anxiety)
                conformities.append(agent.last_conformity)

        def safe_avg(vals):
            return sum(vals) / len(vals) if vals else 0.0

        def safe_var(vals):
            if len(vals) < 2:
                return 0.0
            avg = safe_avg(vals)
            return sum((v - avg) ** 2 for v in vals) / len(vals)

        result = AnalysisResult(
            turn=turn_data.get("turn", 0),
            opinion_divergence=safe_var(opinions) ** 0.5 if opinions else 0.0,
            avg_opinion=safe_avg(opinions) if opinions else 0.5,
            avg_risk_perception=safe_avg(risk_perceptions),
            avg_anxiety=safe_avg(anxieties),
            avg_conformity=safe_avg(conformities),
            details={
                "num_agents": len(agents),
                "num_opinions": len(opinions),
            },
        )
        return result
