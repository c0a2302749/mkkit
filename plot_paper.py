"""
論文用グラフ生成スクリプト（5種類）

Usage:
    # 単一ランの Baseline vs Governance 比較（グラフ①②③）
    uv run plot_paper.py --run-id 052306

    # 閾値感度比較（グラフ④）— 複数ランの governance シナリオを比較
    uv run plot_paper.py --run-id 052306 052307 052308 \\
        --threshold-labels "敏感(0.4)" "標準(0.6)" "鈍感(0.8)"

    # ストレステスト（グラフ⑤）— 複数ランの aggr 指定
    uv run plot_paper.py --run-id 052309 052310 052311 \\
        --stress-labels "扇動者0%" "扇動者10%" "扇動者30%"
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from matplotlib.lines import Line2D

# ── 論文用グローバル書式 ──────────────────────────────────

PAGE_WIDTH_INCH = 6.8  # 欧文論文2段組の1段分
GOLDEN_RATIO = (1 + 5**0.5) / 2

sns.set_theme(
    style="white",
    context="paper",
    font="serif",
    font_scale=1.0,
    rc={
        "text.usetex": False,
        "font.size": 11,
        "axes.labelsize": 14,
        "axes.titlesize": 16,
        "xtick.labelsize": 12,
        "ytick.labelsize": 12,
        "legend.fontsize": 11,
        "figure.dpi": 150,
        "savefig.dpi": 300,
        "savefig.format": "pdf",
        "pdf.fonttype": 42,          # テキストとして保存（編集可能）
        "ps.fonttype": 42,
        "font.family": "serif",
    },
)

# B/W 印刷対応の線スタイルとマーカーのペア
LINESTYLE_MARKER_CYCLE: List[Tuple[str, str, str]] = [
    ("-", "o", "black"),
    ("--", "^", "gray"),
    (":", "s", "dimgray"),
    ("-.", "D", "darkgray"),
    ("-", "v", "black"),
    ("--", "<", "gray"),
]

OUTPUT_DIR = Path("outputs")
LOGS_DIR = Path("logs")


# ── ユーティリティ ──────────────────────────────────────


def _discover_scenario_stats(run_dir: Path) -> Dict[str, pd.DataFrame]:
    """logs/{run_id}/ から statistics_per_turn_{scenario}.csv を読み込む"""
    result: Dict[str, pd.DataFrame] = {}
    for csv_path in sorted(run_dir.glob("statistics_per_turn_*.csv")):
        stem = csv_path.stem
        prefix = "statistics_per_turn_"
        symbol = stem[len(prefix):] if stem.startswith(prefix) else stem
        df = pd.read_csv(csv_path)
        if "turn" not in df.columns:
            continue
        result[symbol] = df
    return result


def _ensure_output_dir(run_id_or_label: str) -> Path:
    p = OUTPUT_DIR / f"paper_{run_id_or_label}"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _pretty_scenario_name(symbol: str) -> str:
    """シナリオ記号→表示用ラベル"""
    mapping = {
        "baseline": "Baseline (No Governance)",
        "governance": "With Governance Warning",
    }
    return mapping.get(symbol, f"Scenario {symbol}")


# ── グラフ①: Risk Perception Over Time ──────────────────


def plot_risk_perception_comparison(
    data_map: Dict[str, pd.DataFrame],
    output_dir: Path,
    show: bool = False,
) -> Path:
    """avg_risk_perception の推移: Baseline vs Governance"""
    fig, ax = plt.subplots(figsize=(PAGE_WIDTH_INCH, PAGE_WIDTH_INCH / GOLDEN_RATIO))

    # 優先順位: governance > baseline、なければ全シナリオ
    priority = ["governance", "baseline"] + sorted(
        s for s in data_map if s not in ("governance", "baseline")
    )

    for idx, symbol in enumerate(priority):
        df = data_map.get(symbol)
        if df is None or "avg_risk_perception" not in df.columns:
            continue
        ls, marker, color = LINESTYLE_MARKER_CYCLE[idx % len(LINESTYLE_MARKER_CYCLE)]
        label = _pretty_scenario_name(symbol)
        ax.plot(
            df["turn"], df["avg_risk_perception"],
            linestyle=ls, marker=marker, color=color,
            label=label, linewidth=2.0, markersize=6,
        )

    ax.set_xlabel("Turn")
    ax.set_ylabel("Average Risk Perception $\\bar{R}_i$")
    ax.set_title("Risk Perception Over Time", fontweight="bold", pad=10)
    ax.legend(loc="best", frameon=True, fancybox=False, edgecolor="black")
    ax.set_xlim(left=1)
    ax.set_ylim(bottom=0)

    fig.tight_layout()
    path = output_dir / "fig01_risk_perception.pdf"
    fig.savefig(path)
    if show:
        plt.show()
    plt.close(fig)
    return path


# ── グラフ②: Risky Vote Final Share ─────────────────────


def plot_risky_vote_final_share(
    data_map: Dict[str, pd.DataFrame],
    output_dir: Path,
    show: bool = False,
) -> Path:
    """最終ターンの risky_vote_share: Baseline vs Governance"""
    priority = ["governance", "baseline"] + sorted(
        s for s in data_map if s not in ("governance", "baseline")
    )

    labels: List[str] = []
    values: List[float] = []
    colors: List[str] = []
    hatches: List[Optional[str]] = []

    for idx, symbol in enumerate(priority):
        df = data_map.get(symbol)
        if df is None or "risky_vote_share" not in df.columns:
            continue
        last_val = float(df["risky_vote_share"].iloc[-1])
        labels.append(_pretty_scenario_name(symbol))
        values.append(last_val)
        colors.append("white" if idx % 2 == 0 else "lightgray")
        hatches.append("///" if idx % 2 == 0 else "\\\\\\")

    fig, ax = plt.subplots(figsize=(PAGE_WIDTH_INCH * 0.6, PAGE_WIDTH_INCH * 0.5))

    bars = ax.bar(
        labels, values,
        color=colors, edgecolor="black", linewidth=1.2,
        hatch=hatches, width=0.5,
    )
    for bar, val in zip(bars, values):
        ax.text(
            bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.01,
            f"{val:.3f}", ha="center", va="bottom", fontsize=12,
        )

    ax.set_ylabel("Risky Vote Share (Final Turn)")
    ax.set_title("Governance Effect on Voting", fontweight="bold", pad=10)
    upper = max(values) * 1.25 if values else 1.0
    ax.set_ylim(0, max(upper, 0.01))
    ax.tick_params(axis="x", rotation=15)

    fig.tight_layout()
    path = output_dir / "fig02_risky_vote_final.pdf"
    fig.savefig(path)
    if show:
        plt.show()
    plt.close(fig)
    return path


# ── グラフ③: System Risk Score vs Risk Perception (Dual Axis) ──


def plot_system_risk_correlation(
    data_map: Dict[str, pd.DataFrame],
    output_dir: Path,
    show: bool = False,
) -> Path:
    """Governance シナリオのみ: W (棒) + avg_risk_perception (折れ線) の2軸"""
    if "governance" in data_map:
        df = data_map["governance"]
    else:
        df = next(iter(data_map.values()), None)
    if df is None:
        raise ValueError("No governance scenario found")

    fig, ax1 = plt.subplots(figsize=(PAGE_WIDTH_INCH, PAGE_WIDTH_INCH / GOLDEN_RATIO))

    turns = df["turn"]
    risk_score_col = "system_risk_score"
    risk_perc_col = "avg_risk_perception"

    # 左軸: system_risk_score (棒)
    has_risk_score = risk_score_col in df.columns
    if has_risk_score:
        ax1.bar(
            turns, df[risk_score_col],
            color="lightgray", edgecolor="black", linewidth=0.8,
            width=0.6, label="System Risk Score $W$", zorder=2,
        )
    ax1.set_xlabel("Turn")
    ax1.set_ylabel("System Risk Score $W$", fontsize=14)
    ax1.set_ylim(bottom=0)
    ax1.tick_params(axis="y")

    # 右軸: avg_risk_perception (折れ線)
    ax2 = ax1.twinx()
    if risk_perc_col in df.columns:
        ax2.plot(
            turns, df[risk_perc_col],
            color="black", linestyle="--", marker="^",
            linewidth=2.0, markersize=7,
            label="Avg Risk Perception $\\bar{R}_i$", zorder=3,
        )
    ax2.set_ylabel("Avg Risk Perception $\\bar{R}_i$", fontsize=14)
    ax2.set_ylim(bottom=0)
    ax2.tick_params(axis="y")

    # 統合凡例
    lines1, labels1 = ax1.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax1.legend(
        lines1 + lines2, labels1 + labels2,
        loc="best", frameon=True, fancybox=False, edgecolor="black",
    )

    ax1.set_title("$W \\to \\bar{R}_i$: Governance Signal Propagation", fontweight="bold", pad=10)
    ax1.set_xlim(left=1)

    fig.tight_layout()
    path = output_dir / "fig03_risk_correlation.pdf"
    fig.savefig(path)
    if show:
        plt.show()
    plt.close(fig)
    return path


# ── グラフ④: Opinion Divergence by Threshold Sensitivity ──


def plot_opinion_divergence_threshold(
    run_ids: List[str],
    threshold_labels: List[str],
    output_dir: Path,
    show: bool = False,
) -> Path:
    """異なる警告閾値での opinion_divergence 推移"""
    if len(run_ids) != len(threshold_labels):
        raise ValueError("--run-id 数と --threshold-labels 数が一致しません")

    fig, ax = plt.subplots(figsize=(PAGE_WIDTH_INCH, PAGE_WIDTH_INCH / GOLDEN_RATIO))

    for idx, (rid, label) in enumerate(zip(run_ids, threshold_labels)):
        run_dir = LOGS_DIR / rid
        if not run_dir.exists():
            continue
        data_map = _discover_scenario_stats(run_dir)
        if "governance" in data_map:
            df = data_map["governance"]
        else:
            df = next(iter(data_map.values()), None)
        if df is None or "opinion_divergence" not in df.columns:
            continue
        ls, marker, color = LINESTYLE_MARKER_CYCLE[idx % len(LINESTYLE_MARKER_CYCLE)]
        ax.plot(
            df["turn"], df["opinion_divergence"],
            linestyle=ls, marker=marker, color=color,
            label=label, linewidth=2.0, markersize=6,
        )

    ax.set_xlabel("Turn")
    ax.set_ylabel("Opinion Divergence (Std Dev)")
    ax.set_title(
        "Impact of Warning Threshold on Opinion Convergence",
        fontweight="bold", pad=10,
    )
    ax.legend(loc="best", frameon=True, fancybox=False, edgecolor="black")
    ax.set_xlim(left=1)
    ax.set_ylim(bottom=0)

    fig.tight_layout()
    path = output_dir / "fig04_opinion_divergence_threshold.pdf"
    fig.savefig(path)
    if show:
        plt.show()
    plt.close(fig)
    return path


# ── グラフ⑤: Agitator Stress Test ──────────────────────


def plot_agitator_stress_test(
    run_ids: List[str],
    stress_labels: List[str],
    output_dir: Path,
    show: bool = False,
) -> Path:
    """扇動者割合ごとの Governance ON/OFF 比較（グループ化棒グラフ）"""
    if len(run_ids) != len(stress_labels):
        raise ValueError("--run-id 数と --stress-labels 数が一致しません")

    baseline_vals: List[float] = []
    governance_vals: List[float] = []

    for rid in run_ids:
        run_dir = LOGS_DIR / rid
        if not run_dir.exists():
            baseline_vals.append(0.0)
            governance_vals.append(0.0)
            continue
        data_map = _discover_scenario_stats(run_dir)

        # Baseline の最終 risky_vote_share
        df_b = data_map.get("baseline")
        if df_b is not None and "risky_vote_share" in df_b.columns:
            baseline_vals.append(float(df_b["risky_vote_share"].iloc[-1]))
        else:
            baseline_vals.append(0.0)

        # Governance の最終 risky_vote_share
        df_g = data_map.get("governance")
        if df_g is not None and "risky_vote_share" in df_g.columns:
            governance_vals.append(float(df_g["risky_vote_share"].iloc[-1]))
        else:
            governance_vals.append(0.0)

    x = np.arange(len(stress_labels))
    width = 0.35

    fig, ax = plt.subplots(figsize=(PAGE_WIDTH_INCH, PAGE_WIDTH_INCH / GOLDEN_RATIO * 0.85))

    bars1 = ax.bar(
        x - width / 2, baseline_vals, width,
        color="white", edgecolor="black", linewidth=1.2,
        hatch="///", label="Governance OFF",
    )
    bars2 = ax.bar(
        x + width / 2, governance_vals, width,
        color="gray", edgecolor="black", linewidth=1.2,
        hatch="", label="Governance ON",
    )

    ax.set_xlabel("Agitator Ratio")
    ax.set_ylabel("Risky Vote Share (Final Turn)")
    ax.set_title("DAO Resilience Under Agitator Attack", fontweight="bold", pad=10)
    ax.set_xticks(x)
    ax.set_xticklabels(stress_labels)
    ax.legend(loc="best", frameon=True, fancybox=False, edgecolor="black")
    ax.set_ylim(bottom=0)

    # 各棒に数値ラベル
    for bars in (bars1, bars2):
        for bar in bars:
            h = bar.get_height()
            if h > 0.001:
                ax.text(
                    bar.get_x() + bar.get_width() / 2, h + 0.01,
                    f"{h:.3f}", ha="center", va="bottom", fontsize=10,
                )

    fig.tight_layout()
    path = output_dir / "fig05_agitator_stress_test.pdf"
    fig.savefig(path)
    if show:
        plt.show()
    plt.close(fig)
    return path


# ── OLS 回帰ヘルパー（pure numpy、scipy 不要） ──────────


def _ols_stats(x: np.ndarray, y: np.ndarray) -> Tuple[float, float, float, float]:
    """(slope, intercept, r_squared, p_value) を pure numpy で計算"""
    n = len(x)
    sx, sy = x.sum(), y.sum()
    sxx = (x * x).sum()
    sxy = (x * y).sum()
    slope = (n * sxy - sx * sy) / (n * sxx - sx * sx)
    intercept = (sy - slope * sx) / n
    y_pred = slope * x + intercept
    ss_res = ((y - y_pred) ** 2).sum()
    ss_tot = ((y - y.mean()) ** 2).sum()
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 0.0
    # p-value from t-distribution → normal approximation for large df
    if n > 2:
        mse = ss_res / (n - 2)
        se_slope = np.sqrt(mse / (sxx - sx * sx / n))
        t_stat = slope / se_slope if se_slope > 0 else 0.0
        from math import erfc
        p = erfc(abs(t_stat) / np.sqrt(2))  # normal approximation
    else:
        p = 1.0
    return slope, intercept, r2, p


# ── グラフ⑥: O_i vs Action Choice（相関）─────────────────

ACTION_VALUE_MAP: Dict[str, float] = {
    "support": 1.0,
    "oppose": 0.0,
    "vote_proposal": 0.5,
    "comment": 0.5,
    "propose": 0.5,
}


def _load_action_rationales(run_dir: Path, symbol: str) -> List[Dict]:
    path = run_dir / f"action_rationales_{symbol}.json"
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def plot_opinion_action_correlation(
    run_dir: Path,
    symbol: str,
    output_dir: Path,
    show: bool = False,
) -> Path:
    """
    エージェントの意見スコア O_i と選択したアクションの相関をプロット。

    横軸: O_i(t) — 意見スコア [0, 1]
    縦軸: アクション値 — support=1.0 / comment=0.5 / oppose=0.0
    回帰直線 + R² + p-value を表示。
    ペルソナ別色分け、R_i 三分位でパネル分割。
    """
    records = _load_action_rationales(run_dir, symbol)
    if not records:
        raise ValueError(f"No action rationales found for {symbol} in {run_dir}")

    df = pd.DataFrame(records)
    df = df.dropna(subset=["opinion", "risk_perception"])
    df = df[df["action_type"].isin(ACTION_VALUE_MAP)]
    df["action_value"] = df["action_type"].map(ACTION_VALUE_MAP)
    # ペルソナ情報は action_rationales にない → simulation_summary か agents_config から取得
    # ここでは agent_id のプレフィックスから推測する簡易マッピング
    def _guess_persona(aid: str) -> str:
        m = {"_A": "A", "_B": "B", "_C": "C", "_D": "D", "_E": "E", "_whale": "W", "_sec": "S"}
        for suffix, p in m.items():
            if suffix in aid:
                return p
        return "?"
    df["persona"] = df["agent_id"].apply(_guess_persona)

    if df.empty:
        raise ValueError("No valid records with O_i/R_i after filtering")

    # R_i 三分位でパネル分割
    _, q_bins = pd.qcut(df["risk_perception"], q=3, labels=["Low", "Medium", "High"], retbins=True)
    df["risk_tier"] = pd.cut(df["risk_perception"], bins=q_bins, labels=["Low", "Medium", "High"], include_lowest=True)

    persona_colors = {
        "A": ("A (Rational)", "black", "o"),
        "B": ("B (Authority)", "gray", "^"),
        "C": ("C (Conformist)", "dimgray", "s"),
        "D": ("D (InfoSeeker)", "darkgray", "D"),
        "E": ("E (Apathetic)", "lightgray", "v"),
        "W": ("W (Whale)", "black", "<"),
        "S": ("S (Security)", "gray", ">"),
    }

    tiers = ["Low", "Medium", "High"]
    fig, axes = plt.subplots(1, 3, figsize=(PAGE_WIDTH_INCH * 1.5, PAGE_WIDTH_INCH * 0.6),
                             sharex=True, sharey=True)

    for idx, tier in enumerate(tiers):
        ax = axes[idx]
        subset = df[df["risk_tier"] == tier]
        if subset.empty:
            ax.set_title(f"$R_i$ = {tier}\n(n=0)")
            continue

        # ペルソナ別散布図
        for persona, (label, color, marker) in persona_colors.items():
            psub = subset[subset["persona"] == persona]
            if psub.empty:
                continue
            ax.scatter(
                psub["opinion"], psub["action_value"],
                c=color, marker=marker, s=12, alpha=0.5, label=label,
                edgecolors="none",
            )

        # 全体の回帰直線
        x_all = subset["opinion"].values.astype(float)
        y_all = subset["action_value"].values.astype(float)
        slope, intercept, r2, p = _ols_stats(x_all, y_all)
        x_line = np.linspace(0, 1, 100)
        y_line = slope * x_line + intercept
        ax.plot(x_line, y_line, color="black", linewidth=2.0, linestyle="-",
                label=f"OLS (R²={r2:.3f})")

        # 95% CI shading (simplified: ±1.96 * SE)
        n = len(x_all)
        if n > 2:
            y_pred = slope * x_all + intercept
            ss_res = ((y_all - y_pred) ** 2).sum()
            mse = ss_res / (n - 2)
            se_fit = np.sqrt(mse * (1.0 / n + (x_line - x_all.mean()) ** 2 /
                                     ((x_all ** 2).sum() - x_all.sum() ** 2 / n)))
            ax.fill_between(x_line, y_line - 1.96 * se_fit, y_line + 1.96 * se_fit,
                            color="black", alpha=0.08, label="95% CI")

        ax.set_title(f"$R_i$ = {tier}\n(n={len(subset)})", fontsize=12)
        ax.set_xlim(-0.02, 1.02)
        ax.set_ylim(-0.05, 1.05)
        ax.set_yticks([0.0, 0.5, 1.0])
        ax.set_yticklabels(["Oppose", "Comment", "Support"])
        if idx == 0:
            ax.set_ylabel("Action Choice")
        ax.set_xlabel("$O_i$ (Opinion Score)")

        if idx == 2:
            ax.legend(loc="lower right", frameon=True, fancybox=False,
                      edgecolor="black", fontsize=8, ncol=1)

    fig.suptitle(f"Opinion–Action Correlation ({_pretty_scenario_name(symbol)})",
                 fontweight="bold", fontsize=14, y=1.02)
    fig.tight_layout()
    path = output_dir / f"fig06_opinion_action_corr_{symbol}.pdf"
    fig.savefig(path, bbox_inches="tight")
    if show:
        plt.show()
    plt.close(fig)
    return path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="論文用5種グラフを生成する",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--run-id", nargs="+", required=True,
        help="ログの run_id（複数指定可）",
    )
    parser.add_argument(
        "--threshold-labels", nargs="*", default=None,
        help="グラフ④用: 閾値ラベル（--run-id の各runに対応）",
    )
    parser.add_argument(
        "--stress-labels", nargs="*", default=None,
        help="グラフ⑤用: 扇動者割合ラベル（--run-id の各runに対応）",
    )
    parser.add_argument(
        "--show", action="store_true",
        help="グラフを表示（省略時は保存のみ）",
    )
    parser.add_argument(
        "--output-suffix", type=str, default="",
        help="出力ディレクトリ名のサフィックス（デフォルトは最初のrun_id）",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    run_ids = args.run_id
    suffix = args.output_suffix or run_ids[0]
    out_dir = _ensure_output_dir(suffix)

    generated: List[Path] = []

    # 単一ラン時: 通常の①②③ + ⑥
    if len(run_ids) == 1:
        run_dir = LOGS_DIR / run_ids[0]
        if not run_dir.exists():
            raise FileNotFoundError(f"Run directory not found: {run_dir}")
        data_map = _discover_scenario_stats(run_dir)

        print(f"[1/5] Risk Perception Over Time ... ", end="", flush=True)
        p = plot_risk_perception_comparison(data_map, out_dir, show=args.show)
        generated.append(p)
        print("OK")

        print(f"[2/5] Risky Vote Final Share ... ", end="", flush=True)
        p = plot_risky_vote_final_share(data_map, out_dir, show=args.show)
        generated.append(p)
        print("OK")

        print(f"[3/5] System Risk Correlation ... ", end="", flush=True)
        p = plot_system_risk_correlation(data_map, out_dir, show=args.show)
        generated.append(p)
        print("OK")

        print(f"[6/5] O_i vs Action Correlation ... ", end="", flush=True)
        for symbol in data_map:
            p = plot_opinion_action_correlation(run_dir, symbol, out_dir, show=args.show)
            generated.append(p)
        print("OK")

    # ラベル付き複数ラン: ④ か ⑤ を同時に
    # ④ と ⑤ は排他的ではない（両方実行可能）

    if args.threshold_labels is not None and len(args.threshold_labels) > 0:
        if len(run_ids) != len(args.threshold_labels):
            print("⚠️  --run-id と --threshold-labels の数が一致しません。グラフ④をスキップ")
        else:
            print(f"[4/5] Opinion Divergence by Threshold ... ", end="", flush=True)
            p = plot_opinion_divergence_threshold(
                run_ids, args.threshold_labels, out_dir, show=args.show,
            )
            generated.append(p)
            print("OK")

    if args.stress_labels is not None and len(args.stress_labels) > 0:
        if len(run_ids) != len(args.stress_labels):
            print("⚠️  --run-id と --stress-labels の数が一致しません。グラフ⑤をスキップ")
        else:
            print(f"[5/5] Agitator Stress Test ... ", end="", flush=True)
            p = plot_agitator_stress_test(
                run_ids, args.stress_labels, out_dir, show=args.show,
            )
            generated.append(p)
            print("OK")

    # 複数ラン・ラベルなし: グラフ④として各ランの governance をプロット
    if len(run_ids) > 1 and not args.threshold_labels and not args.stress_labels:
        labels = [f"Run {rid}" for rid in run_ids]
        print(f"[4/5] Opinion Divergence by Run (multi-run) ... ", end="", flush=True)
        p = plot_opinion_divergence_threshold(run_ids, labels, out_dir, show=args.show)
        generated.append(p)
        print("OK")

    print(f"\n✅ Paper graphs saved to {out_dir}")
    for p in generated:
        print(f"  - {p}")


if __name__ == "__main__":
    main()
