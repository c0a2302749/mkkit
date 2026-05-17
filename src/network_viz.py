"""
ネットワーク可視化用 Node/Edge JSON 生成モジュール

network_visualization_handoff.md のスキーマ仕様に従い、
シミュレーションログから可視化エンジン向けの JSON を構築します。
"""

import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional


def _event_id() -> str:
    return str(uuid.uuid4())


# ---------------------------------------------------------------------------
# Node builders
# ---------------------------------------------------------------------------


def build_agent_nodes(
    agent_ids: List[str],
    turn: int,
    agents_config: Optional[List[Dict]] = None,
    run_dir: Optional[Path] = None,
    symbol: str = "",
) -> List[Dict]:
    """
    エージェントノードリストを生成する。

    agents_config があれば persona / reputation / balance を埋める。
    なければ agent_id のみの最小構成。
    """
    nodes: List[Dict] = []

    # 最新の simulation_summary から最終状態を取得
    agent_balances: Dict[str, float] = {}
    agent_reputations: Dict[str, float] = {}
    if run_dir and symbol:
        summary_path = run_dir / f"simulation_summary_{symbol}.json"
        if summary_path.exists():
            with open(summary_path, encoding="utf-8") as f:
                summary = json.load(f)
            for a in summary.get("final_agent_states", []):
                aid = a.get("agent_id", "")
                if aid:
                    agent_balances[aid] = a.get("balance", 0)
                    agent_reputations[aid] = a.get("reputation", 50)

    # persona マッピング
    persona_map: Dict[str, str] = {}
    if agents_config:
        for a in agents_config:
            persona_map[a.get("agent_id", "")] = a.get("persona", "?")

    for aid in agent_ids:
        persona = persona_map.get(aid, "?")
        bal = agent_balances.get(aid, 100)
        rep = agent_reputations.get(aid, 50)
        nodes.append({
            "version": 1,
            "event_id": _event_id(),
            "node_type": "agent",
            "node_id": aid,
            "label": aid,
            "persona": persona,
            "reputation": rep,
            "balance": int(bal),
            "status": "active",
            "timestamp": datetime.now().isoformat(),
        })
    return nodes


def build_proposal_nodes(
    proposals: List[Dict],
) -> List[Dict]:
    """
    提案ノードリストを生成する。

    Args:
        proposals: proposals_timeline_{symbol}.json の proposals リスト
    """
    nodes: List[Dict] = []
    for p in proposals:
        pid = p.get("proposal_id")
        risk_level = "low"
        metadata = p.get("metadata", {})
        risk = metadata.get("risk_analysis", {})
        if risk and isinstance(risk, list):
            score = max(r.get("score", 0) for r in risk) if risk else 0
        elif isinstance(risk, dict):
            score = risk.get("score", 0)
        else:
            score = 0
        if score > 0.6:
            risk_level = "high"
        elif score > 0.3:
            risk_level = "medium"
        nodes.append({
            "version": 1,
            "event_id": _event_id(),
            "node_type": "proposal",
            "node_id": f"proposal_{pid}",
            "label": f"P{pid}",
            "author_id": p.get("author_id", ""),
            "title": p.get("title", "")[:40],
            "status": "active",
            "risk_level": risk_level,
            "timestamp": datetime.now().isoformat(),
        })
    return nodes


# ---------------------------------------------------------------------------
# Edge builders
# ---------------------------------------------------------------------------


def build_discussion_edges(
    messages: List[Dict],
) -> List[Dict]:
    """
    議論メッセージから Discussion Edge を生成する。

    Args:
        messages: discussion_log_{symbol}.json の全メッセージ
    """
    edges: List[Dict] = []
    for m in messages:
        weight = {
            "support": 0.8,
            "oppose": 0.9,
            "comment": 0.4,
        }.get(m.get("stance", ""), 0.5)
        edges.append({
            "version": 1,
            "event_id": _event_id(),
            "edge_type": "discussion",
            "source_id": m.get("speaker_id", ""),
            "target_id": f"proposal_{m.get('proposal_id')}",
            "label": m.get("stance", "comment"),
            "weight": weight,
            "confidence": m.get("confidence", "medium"),
            "timestamp": m.get("timestamp", datetime.now().isoformat()),
            "message_id": m.get("message_id"),
            "round_index": m.get("round_index", 1),
        })
    return edges


def build_influence_edges(
    belief_updates: List[Dict],
) -> List[Dict]:
    """
    信念更新ログから Influence Edge を生成する。

    Args:
        belief_updates: belief_updates_{symbol}.json の全レコード
    """
    edges: List[Dict] = []
    for b in belief_updates:
        primary = b.get("primary_influencer")
        if not primary:
            continue
        influenced_by = b.get("influenced_by", [])
        edges.append({
            "version": 1,
            "event_id": _event_id(),
            "edge_type": "influence",
            "source_id": primary,
            "target_id": b.get("agent_id", ""),
            "label": f"{b.get('prior_action','?')}->{b.get('posterior_action','?')}",
            "weight": 0.7,
            "confidence": "high",
            "timestamp": datetime.now().isoformat(),
            "proposal_id": b.get("target_proposal_id"),
            "primary_influencer": True,
        })
        total_score = sum(
            inf.get("score", 0) for inf in influenced_by
        )
        for inf in influenced_by:
            sid = inf.get("speaker_id")
            if sid and sid != primary:
                sc = inf.get("score", 0)
                edges.append({
                    "version": 1,
                    "event_id": _event_id(),
                    "edge_type": "influence",
                    "source_id": sid,
                    "target_id": b.get("agent_id", ""),
                    "label": "influenced",
                    "weight": round(sc / total_score, 3) if total_score > 0 else 0.1,
                    "confidence": "medium",
                    "timestamp": datetime.now().isoformat(),
                    "proposal_id": b.get("target_proposal_id"),
                    "primary_influencer": False,
                })
    return edges


# ---------------------------------------------------------------------------
# Aggregate builder
# ---------------------------------------------------------------------------


def build_full_graph(
    run_dir: Path,
    symbol: str,
    agents_config: Optional[List[Dict]] = None,
    max_turn: Optional[int] = None,
) -> Dict[str, Any]:
    """
    logs/{run_id}/ から全ノード・全エッジを収集し、
    network_visualization_handoff.md 準拠の JSON オブジェクトを返す。

    Returns:
        {"nodes": [...], "edges": [...], "metadata": {...}}
    """
    # proposals
    proposals_path = run_dir / f"proposals_timeline_{symbol}.json"
    all_proposals: List[Dict] = []
    if proposals_path.exists():
        with open(proposals_path, encoding="utf-8") as f:
            raw = json.load(f)
        all_proposals = raw.get("proposals", []) if isinstance(raw, dict) else raw

    # discussion messages
    messages_path = run_dir / f"discussion_log_{symbol}.json"
    all_messages: List[Dict] = []
    if messages_path.exists():
        with open(messages_path, encoding="utf-8") as f:
            all_messages = json.load(f)

    # belief_updates
    belief_path = run_dir / f"belief_updates_{symbol}.json"
    all_beliefs: List[Dict] = []
    if belief_path.exists():
        with open(belief_path, encoding="utf-8") as f:
            all_beliefs = json.load(f)

    # ターンフィルタ
    if max_turn is not None:
        all_messages = [m for m in all_messages if m.get("turn", 999) <= max_turn]
        all_beliefs = [b for b in all_beliefs if b.get("turn", 999) <= max_turn]

    # エージェントID収集
    agent_ids: set = set()
    for m in all_messages:
        agent_ids.add(m.get("speaker_id", ""))
    for b in all_beliefs:
        agent_ids.add(b.get("agent_id", ""))
        if b.get("primary_influencer"):
            agent_ids.add(b["primary_influencer"])
        for inf in b.get("influenced_by", []):
            agent_ids.add(inf.get("speaker_id", ""))
    for p in all_proposals:
        agent_ids.add(p.get("author_id", ""))
    agent_ids.discard("")

    # 最終ターン（ログから推定）
    last_turn = max(
        [m.get("turn", 0) for m in all_messages]
        + [b.get("turn", 0) for b in all_beliefs]
        + [0]
    )

    nodes = build_agent_nodes(
        sorted(agent_ids), turn=last_turn, agents_config=agents_config,
        run_dir=run_dir, symbol=symbol,
    )
    nodes += build_proposal_nodes(all_proposals)

    edges = build_discussion_edges(all_messages)
    edges += build_influence_edges(all_beliefs)

    return {
        "nodes": nodes,
        "edges": edges,
        "metadata": {
            "run_id": run_dir.name,
            "symbol": symbol,
            "num_nodes": len(nodes),
            "num_edges": len(edges),
            "num_agents": len(agent_ids),
            "num_proposals": len(all_proposals),
            "last_turn": last_turn,
            "generated_at": datetime.now().isoformat(),
        },
    }
