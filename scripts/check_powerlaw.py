"""
スケールフリーネットワークの次数分布がべき乗則に従うかを検証するスクリプト。

Usage:
    uv run python scripts/check_powerlaw.py
    uv run python scripts/check_powerlaw.py --agents 100 --m 3 --output powerlaw.png
"""

import argparse
import math
import random
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np

from src.social_graph import SocialGraph


def degree_sequence(g: SocialGraph):
    return [len(g.get_followers(a)) for a in g.get_all_agents()]


def power_law_alpha(values, x_min=None):
    """MLE estimate of power-law exponent alpha (for discrete data)."""
    vals = np.array(values, dtype=float)
    vals = vals[vals > 0]
    if len(vals) < 2:
        return None, None
    if x_min is None:
        x_min = int(np.percentile(vals, 10))
        x_min = max(x_min, 1)
    tail = vals[vals >= x_min]
    if len(tail) < 2:
        return None, None
    n = len(tail)
    alpha = 1 + n * (np.sum(np.log(tail / (x_min - 0.5))) ** -1)
    return alpha, x_min


def ks_statistic(values, alpha, x_min):
    """KS statistic between empirical and fitted power-law."""
    vals = np.array(values, dtype=float)
    tail = vals[vals >= x_min]
    if len(tail) < 2:
        return None
    sorted_tail = np.sort(tail)
    n = len(sorted_tail)
    # Empirical CDF
    emp = np.arange(1, n + 1) / n
    # Fitted CDF: P(X <= x) = 1 - (x/x_min)^(-alpha+1)
    # (continuous approximation for discrete)
    fit = 1.0 - (sorted_tail / x_min) ** (-alpha + 1)
    return float(np.max(np.abs(emp - fit)))


def main():
    parser = argparse.ArgumentParser(description="Check power-law fit of scale-free network")
    parser.add_argument("--agents", type=int, default=100, help="Number of agents (default: 100)")
    parser.add_argument("--m", type=int, default=2, help="Scale-free m parameter (default: 2)")
    parser.add_argument("--seed", type=int, default=42, help="Random seed")
    parser.add_argument("--output", type=str, default=None, help="Save plot to file (requires matplotlib)")
    args = parser.parse_args()

    random.seed(args.seed)
    np.random.seed(args.seed)

    agents = [f"a{i}" for i in range(args.agents)]

    sf = SocialGraph.generate("scale_free", agents, {"m": args.m})
    rd = SocialGraph.generate("random", agents, {"edge_prob": args.m * 2 / (args.agents - 1)})

    sf_deg = degree_sequence(sf)
    rd_deg = degree_sequence(rd)

    print(f"Scale-free (m={args.m}, N={args.agents}):")
    print(f"  Edges: {sf.num_edges}, Density: {sf.density:.4f}")
    print(f"  Degree: min={min(sf_deg)}, max={max(sf_deg)}, mean={np.mean(sf_deg):.2f}, std={np.std(sf_deg):.2f}")
    print(f"  CV: {np.std(sf_deg) / np.mean(sf_deg):.2f}")
    print(f"  Top-5 hubs: {sf.get_hub_agents(top_n=5)}")

    alpha_sf, x_min_sf = power_law_alpha(sf_deg)
    if alpha_sf:
        ks_sf = ks_statistic(sf_deg, alpha_sf, x_min_sf)
        print(f"  Power-law fit: alpha={alpha_sf:.2f}, x_min={x_min_sf}, KS={ks_sf:.4f}")

    print(f"\nRandom (edge_prob={args.m * 2 / (args.agents - 1):.4f}):")
    print(f"  Edges: {rd.num_edges}, Density: {rd.density:.4f}")
    print(f"  Degree: min={min(rd_deg)}, max={max(rd_deg)}, mean={np.mean(rd_deg):.2f}, std={np.std(rd_deg):.2f}")
    print(f"  CV: {np.std(rd_deg) / np.mean(rd_deg):.2f}")
    print(f"  Top-5 hubs: {rd.get_hub_agents(top_n=5)}")

    alpha_rd, x_min_rd = power_law_alpha(rd_deg)
    if alpha_rd:
        ks_rd = ks_statistic(rd_deg, alpha_rd, x_min_rd)
        print(f"  Power-law fit: alpha={alpha_rd:.2f}, x_min={x_min_rd}, KS={ks_rd:.4f}")

    # Distribution contrast
    sf_top3 = sorted(sf_deg, reverse=True)[:3]
    sf_bot3 = sorted([c for c in sf_deg if c > 0])[:3]
    rd_top3 = sorted(rd_deg, reverse=True)[:3]
    rd_bot3 = sorted([c for c in rd_deg if c > 0])[:3]
    print(f"\nContrast (top-3 / bottom-3):")
    print(f"  Scale-free: {sum(sf_top3) / max(sum(sf_bot3), 1):.1f}")
    print(f"  Random:     {sum(rd_top3) / max(sum(rd_bot3), 1):.1f}")
    print(f"\n{'PASS: Scale-free shows power-law characteristics' if alpha_sf and 1.5 < alpha_sf < 4.0 else 'Note: weak power-law signal'}")

    if args.output:
        try:
            import matplotlib.pyplot as plt
            fig, axes = plt.subplots(1, 2, figsize=(12, 5))
            for ax, deg, label in zip(axes, [sf_deg, rd_deg], ["Scale-Free", "Random"]):
                counts = np.bincount(deg)[1:]
                x = np.arange(1, len(counts) + 1)
                ax.loglog(x, counts, "o", markersize=4, alpha=0.7)
                ax.set_xlabel("Degree (followers)")
                ax.set_ylabel("Frequency")
                ax.set_title(f"{label} (N={args.agents})")
                ax.grid(True, which="both", alpha=0.3)
            plt.tight_layout()
            plt.savefig(args.output, dpi=150)
            print(f"\nPlot saved to {args.output}")
        except ImportError:
            print("\nmatplotlib not available, skipping plot")

    return 0


if __name__ == "__main__":
    sys.exit(main())
