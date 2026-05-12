"""
外部拡張ポイント

グラフ解析やリスク検知を別担当が差し込めるようにするための軽量レジストリ。
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Protocol


class GraphProvider(Protocol):
    def analyze(
        self,
        proposals: List[Dict[str, Any]],
        discussion_messages: List[Dict[str, Any]],
        agents: Dict[str, Dict[str, Any]],
    ) -> Dict[str, Any]:
        ...


_graph_providers: Dict[str, GraphProvider] = {}
_risk_detectors: Dict[str, Callable[[Dict[str, Any]], Dict[str, Any]]] = {}


def register_graph_provider(name: str, provider: GraphProvider) -> None:
    _graph_providers[name] = provider


def register_risk_detector(name: str, detector: Callable[[Dict[str, Any]], Dict[str, Any]]) -> None:
    _risk_detectors[name] = detector


def get_graph_providers() -> Dict[str, GraphProvider]:
    return dict(_graph_providers)


def get_risk_detectors() -> Dict[str, Callable[[Dict[str, Any]], Dict[str, Any]]]:
    return dict(_risk_detectors)


def analyze_with_graph_providers(
    proposals: List[Dict[str, Any]],
    discussion_messages: List[Dict[str, Any]],
    agents: Dict[str, Dict[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    results: Dict[str, Dict[str, Any]] = {}
    for name, provider in _graph_providers.items():
        results[name] = provider.analyze(proposals, discussion_messages, agents)
    return results


def run_risk_detectors(item: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    results: Dict[str, Dict[str, Any]] = {}
    for name, detector in _risk_detectors.items():
        results[name] = detector(item)
    return results