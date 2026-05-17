"""
Network visualization renderer.

Reads simulation logs, builds a NetworkX graph from
node/edge JSON (network_visualization_handoff.md spec),
and renders a static PDF.

Usage:
    python plot_network.py --run-id 052409
    python plot_network.py --run-id 052409 --symbol governance --max-turn 3
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Optional

import matplotlib.pyplot as plt
import networkx as nx

from src.network_viz import build_full_graph
from src.config_loader import ConfigLoader

PAGE_WIDTH_INCH = 6.8
LOGS_DIR = Path("logs")

NODE_COLORS = {
    "agent": {
        "A": "#4A90D9", "B": "#7B8D8E", "C": "#D4A574",
        "D": "#6B8E23", "E": "#B0B0B0", "W": "#2C3E50",
        "S": "#C0392B", "?": "#AAAAAA",
    }
}
EDGE_COLORS = {
    "discussion": {"support": "#27AE60", "oppose": "#E74C3C", "comment": "#7F8C8D"},
    "influence": "#8E44AD",
}
RISK_COLORS = {"low": "#2ECC71", "medium": "#F39C12", "high": "#E74C3C"}


def plot_network(
    run_dir: Path, symbol: str, output_path: Path,
    max_turn: Optional[int] = None, show: bool = False,
) -> Path:
    agents_config = ConfigLoader.load_agents_config().get("agents", [])
    graph_data = build_full_graph(
        run_dir, symbol, agents_config=agents_config, max_turn=max_turn,
    )

    G = nx.DiGraph()
    node_attrs = {}
    for node in graph_data["nodes"]:
        nid = node["node_id"]
        G.add_node(nid)
        node_attrs[nid] = node
    for edge in graph_data["edges"]:
        G.add_edge(edge["source_id"], edge["target_id"], **edge)

    if G.number_of_nodes() == 0:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        fig, ax = plt.subplots(figsize=(6, 4))
        ax.text(0.5, 0.5, "No data", ha="center", va="center", fontsize=14)
        fig.savefig(output_path)
        plt.close(fig)
        return output_path

    pos = nx.spring_layout(G, k=2.0, iterations=50, seed=42)

    agent_nodes = [n for n in G.nodes if node_attrs[n]["node_type"] == "agent"]
    proposal_nodes = [n for n in G.nodes if node_attrs[n]["node_type"] == "proposal"]

    fig, ax = plt.subplots(figsize=(PAGE_WIDTH_INCH * 1.2, PAGE_WIDTH_INCH * 0.9))

    for nid in proposal_nodes:
        attrs = node_attrs[nid]
        color = RISK_COLORS.get(attrs.get("risk_level", "low"), "#95A5A6")
        nx.draw_networkx_nodes(
            G, pos, nodelist=[nid], node_color=color,
            node_shape="s", node_size=400, edgecolors="black", linewidths=1.0, ax=ax,
        )
        x, y = pos[nid]
        ax.text(
            x, y - 0.12, attrs.get("label", nid), fontsize=7,
            ha="center", va="top", fontweight="bold",
        )

    for nid in agent_nodes:
        attrs = node_attrs[nid]
        color = NODE_COLORS["agent"].get(attrs.get("persona", "?"), "#AAAAAA")
        size = 300 + attrs.get("reputation", 50) * 3
        nx.draw_networkx_nodes(
            G, pos, nodelist=[nid], node_color=color,
            node_shape="o", node_size=size, edgecolors="black", linewidths=1.0, ax=ax,
        )
        x, y = pos[nid]
        ax.text(x, y - 0.12, attrs.get("label", nid), fontsize=6, ha="center", va="top")

    for u, v, data in G.edges(data=True):
        etype = data.get("edge_type", "discussion")
        if etype == "discussion":
            color = EDGE_COLORS["discussion"].get(data.get("label", "comment"), "#7F8C8D")
            style = "solid"
        else:
            color = EDGE_COLORS["influence"]
            style = "dashed"
        width = 0.5 + data.get("weight", 0.5) * 2.0
        nx.draw_networkx_edges(
            G, pos, edgelist=[(u, v)], edge_color=color,
            style=style, width=width, arrows=True, arrowsize=12,
            arrowstyle="-|>", connectionstyle="arc3,rad=0.1", ax=ax,
        )

    meta = graph_data["metadata"]
    ax.set_title(
        "Social & Influence Network -- " + meta["symbol"],
        fontweight="bold", fontsize=13, pad=12,
    )
    ax.text(
        0.5, -0.04,
        "Run: {} | {} | Turns: 1-{} | Nodes: {} | Edges: {}".format(
            meta["run_id"], meta["symbol"], meta["last_turn"],
            meta["num_nodes"], meta["num_edges"],
        ),
        fontsize=8, ha="center", va="top", transform=ax.transAxes, color="gray",
    )
    ax.axis("off")
    fig.tight_layout()
    fig.savefig(output_path, bbox_inches="tight")
    if show:
        plt.show()
    plt.close(fig)
    return output_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Network graph visualization")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--symbol", default=None)
    parser.add_argument("--max-turn", type=int, default=None)
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--show", action="store_true")
    args = parser.parse_args()

    run_dir = LOGS_DIR / args.run_id
    if not run_dir.exists():
        raise FileNotFoundError("Run directory not found: {}".format(run_dir))

    if args.symbol:
        symbols = [args.symbol]
    else:
        seen = set()
        symbols = []
        for p in sorted(run_dir.glob("action_rationales_*.json")):
            s = p.stem.replace("action_rationales_", "")
            if s not in seen:
                seen.add(s)
                symbols.append(s)

    if not symbols:
        print("No scenarios found")
        return

    out_dir = Path(args.output_dir) if args.output_dir else Path("outputs") / args.run_id
    out_dir.mkdir(parents=True, exist_ok=True)

    for symbol in symbols:
        print("[{}] Rendering network ... ".format(symbol), end="", flush=True)
        out_path = out_dir / "network_{}.pdf".format(symbol)
        plot_network(run_dir, symbol, out_path, max_turn=args.max_turn, show=args.show)
        print("OK -> {}".format(out_path))


if __name__ == "__main__":
    main()
