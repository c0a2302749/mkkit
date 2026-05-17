"""
永続化インタフェース（StorageBackend protocol）

将来の PostgreSQL + pgvector への置き換えを見据えた抽象化。
現状は InMemoryStorage（SimulationState ラッパー）がデフォルト実装。
"""

from __future__ import annotations

from typing import Dict, List, Optional, Any, Protocol
from src.models import Agent, OpinionState, SimulationState


class StorageBackend(Protocol):
    def save_agent(self, agent: Agent) -> None: ...
    def load_agent(self, agent_id: str) -> Optional[Agent]: ...
    def save_opinion_state(self, state: OpinionState) -> None: ...
    def get_opinion_history(self, agent_id: str, proposal_id: int) -> List[OpinionState]: ...
    def save_social_graph(self, graph: Dict) -> None: ...
    def get_all_agents(self) -> Dict[str, Agent]: ...


class InMemoryStorage:
    """SimulationState をラップするインメモリ実装"""

    def __init__(self, state: SimulationState):
        self._state = state
        self._opinion_history: List[OpinionState] = []
        self._graph_snapshot: Optional[Dict] = None

    def save_agent(self, agent: Agent) -> None:
        self._state.agents[agent.agent_id] = agent

    def load_agent(self, agent_id: str) -> Optional[Agent]:
        return self._state.agents.get(agent_id)

    def save_opinion_state(self, state: OpinionState) -> None:
        self._opinion_history.append(state)

    def get_opinion_history(self, agent_id: str, proposal_id: int) -> List[OpinionState]:
        return [
            s for s in self._opinion_history
            if s.agent_id == agent_id and s.proposal_id == proposal_id
        ]

    def save_social_graph(self, graph: Dict) -> None:
        self._graph_snapshot = graph

    def get_all_agents(self) -> Dict[str, Agent]:
        return dict(self._state.agents)

    def get_opinion_history_all(self) -> List[OpinionState]:
        return list(self._opinion_history)
