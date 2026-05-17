from pathlib import Path
from typing import Dict, List

import matplotlib.pyplot as plt
import pandas as pd


def _discover_scenario_stats(logs_run_dir: Path) -> Dict[str, pd.DataFrame]:
    """logs/{run_id}/ から scenario別 statistics CSV を読み込む"""
    result: Dict[str, pd.DataFrame] = {}

    for csv_path in sorted(logs_run_dir.glob("statistics_per_turn_*.csv")):
        stem = csv_path.stem
        prefix = "statistics_per_turn_"
        symbol = stem[len(prefix):] if stem.startswith(prefix) else stem
        df = pd.read_csv(csv_path)
        if "turn" not in df.columns:
            continue
        result[symbol] = df

    return result


def _plot_lines(
    data_map: Dict[str, pd.DataFrame],
    metric: str,
    title: str,
    y_label: str,
    output_path: Path,
    ylim_bottom: float | None = None,
) -> None:
    """シナリオ横断の折れ線グラフを保存"""
    plt.style.use("ggplot")
    plt.figure(figsize=(11, 6.5))

    for symbol in sorted(data_map.keys()):
        df = data_map[symbol]
        if metric not in df.columns:
            continue
        plt.plot(df["turn"], df[metric], label=f"Scenario {symbol}", linewidth=2.4)

    plt.title(title, fontsize=15, pad=12)
    plt.xlabel("Turn", fontsize=12)
    plt.ylabel(y_label, fontsize=12)
    if ylim_bottom is not None:
        plt.ylim(bottom=ylim_bottom)
    plt.legend(loc="best", fontsize=11)
    plt.grid(True, linestyle="--", alpha=0.7)
    plt.tight_layout()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(output_path, dpi=240)
    plt.close()


def _plot_single_scenario(df: pd.DataFrame, symbol: str, output_path: Path) -> None:
    """シナリオ単体の主要指標グラフを保存（経済＋意見動学）"""
    plt.style.use("ggplot")

    opinion_available = "avg_opinion" in df.columns
    n_cols = 3 if opinion_available else 2
    n_rows = 3

    fig, axes = plt.subplots(n_rows, n_cols, figsize=(n_cols * 4.5, n_rows * 3), sharex=True)

    plots = [
        ("gini_coefficient", "Gini Coefficient"),
        ("avg_balance", "Average Balance"),
        ("posts_created", "Posts Created"),
        ("proposal_votes_recorded", "Votes"),
        ("discussion_messages_recorded", "Discussion"),
        ("inactions", "Inactions"),
    ]

    for idx, (metric, label) in enumerate(plots):
        row, col = divmod(idx, n_cols)
        ax = axes[row, col]
        if metric in df.columns:
            ax.plot(df["turn"], df[metric], linewidth=2.2, color="#2c3e50")
        ax.set_title(label, fontsize=10)
        ax.grid(True, linestyle="--", alpha=0.7)

    if opinion_available:
        opinion_plots = [
            ("avg_opinion", "Avg Opinion (O_i)"),
            ("opinion_divergence", "Opinion Divergence"),
            ("avg_risk_perception", "Avg Risk (R_i)"),
        ]
        for idx, (metric, label) in enumerate(opinion_plots):
            row = 2
            col = idx
            ax = axes[row, col]
            if metric in df.columns:
                ax.plot(df["turn"], df[metric], linewidth=2.2, color="#e74c3c")
            ax.set_title(label, fontsize=10)
            ax.grid(True, linestyle="--", alpha=0.7)
    else:
        for col in range(n_cols):
            axes[2, col].set_visible(False)

    for row in range(n_rows):
        axes[row, 0].set_ylabel("Value", fontsize=8)
    for col in range(n_cols):
        axes[-1, col].set_xlabel("Turn", fontsize=9)

    fig.suptitle(f"Scenario {symbol} Overview", fontsize=14)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=240)
    plt.close(fig)


def generate_run_plots(run_id: str, logs_root: str = "logs", outputs_root: str = "outputs") -> List[Path]:
    """
    指定 run_id のシナリオ比較グラフを生成

    出力先: outputs/{run_id}/{file}.png
    """
    logs_run_dir = Path(logs_root) / run_id
    output_dir = Path(outputs_root) / run_id

    if not logs_run_dir.exists():
        raise FileNotFoundError(f"ログフォルダが見つかりません: {logs_run_dir}")

    data_map = _discover_scenario_stats(logs_run_dir)
    if not data_map:
        raise FileNotFoundError(
            f"statistics_per_turn_*.csv が見つかりません: {logs_run_dir}"
        )

    saved: List[Path] = []

    # 1) Gini 係数
    p = output_dir / "gini_coefficient_comparison.png"
    _plot_lines(
        data_map,
        metric="gini_coefficient",
        title="Gini Coefficient Comparison",
        y_label="Gini (0=Equality, 1=Inequality)",
        output_path=p,
        ylim_bottom=0,
    )
    saved.append(p)

    # 2) 残高系（平均・最小・最大）
    p = output_dir / "balance_metrics_comparison.png"
    plt.style.use("ggplot")
    fig, axes = plt.subplots(3, 1, figsize=(11, 12), sharex=True)
    metric_defs = [
        ("avg_balance", "Average Balance"),
        ("min_balance", "Minimum Balance"),
        ("max_balance", "Maximum Balance"),
    ]
    for i, (metric, label) in enumerate(metric_defs):
        ax = axes[i]
        for symbol in sorted(data_map.keys()):
            df = data_map[symbol]
            if metric not in df.columns:
                continue
            ax.plot(df["turn"], df[metric], label=f"Scenario {symbol}", linewidth=2.0)
        ax.set_ylabel(label)
        ax.grid(True, linestyle="--", alpha=0.7)
        if i == 0:
            ax.legend(loc="best", fontsize=10)
    axes[-1].set_xlabel("Turn")
    fig.suptitle("Balance Metrics Comparison", fontsize=15)
    fig.tight_layout(rect=(0, 0, 1, 0.98))
    p.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(p, dpi=240)
    plt.close(fig)
    saved.append(p)

    # 3) 行動系（投稿数・投票数・無活動）
    p = output_dir / "activity_metrics_comparison.png"
    plt.style.use("ggplot")
    fig, axes = plt.subplots(3, 1, figsize=(11, 12), sharex=True)
    metric_defs = [
        ("posts_created", "Posts Created"),
        ("votes_recorded", "Votes Recorded"),
        ("inactions", "Inactions"),
    ]
    for i, (metric, label) in enumerate(metric_defs):
        ax = axes[i]
        for symbol in sorted(data_map.keys()):
            df = data_map[symbol]
            if metric not in df.columns:
                continue
            ax.plot(df["turn"], df[metric], label=f"Scenario {symbol}", linewidth=2.0)
        ax.set_ylabel(label)
        ax.grid(True, linestyle="--", alpha=0.7)
        if i == 0:
            ax.legend(loc="best", fontsize=10)
    axes[-1].set_xlabel("Turn")
    fig.suptitle("Activity Metrics Comparison", fontsize=15)
    fig.tight_layout(rect=(0, 0, 1, 0.98))
    p.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(p, dpi=240)
    plt.close(fig)
    saved.append(p)

    # 4) 集中度系（HHI）
    p = output_dir / "concentration_metrics_comparison.png"
    plt.style.use("ggplot")
    fig, axes = plt.subplots(2, 1, figsize=(11, 9), sharex=True)
    metric_defs = [
        ("posting_hhi", "Posting HHI"),
        ("voting_hhi", "Voting HHI"),
    ]
    for i, (metric, label) in enumerate(metric_defs):
        ax = axes[i]
        for symbol in sorted(data_map.keys()):
            df = data_map[symbol]
            if metric not in df.columns:
                continue
            ax.plot(df["turn"], df[metric], label=f"Scenario {symbol}", linewidth=2.0)
        ax.set_ylabel(label)
        ax.grid(True, linestyle="--", alpha=0.7)
        if i == 0:
            ax.legend(loc="best", fontsize=10)
    axes[-1].set_xlabel("Turn")
    fig.suptitle("Concentration Metrics Comparison", fontsize=15)
    fig.tight_layout(rect=(0, 0, 1, 0.98))
    p.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(p, dpi=240)
    plt.close(fig)
    saved.append(p)

    # 5) リスク認識系（A/B比較向け）
    risk_metric_defs = [
        ("risky_posts_created", "Risky Posts Created"),
        ("risky_votes_recorded", "Votes on Risky Posts"),
        ("risky_vote_share", "Risky Vote Share"),
        ("security_participation_rate", "Security Expert Participation"),
    ]
    has_any_risk_metric = any(
        metric in df.columns
        for metric, _ in risk_metric_defs
        for df in data_map.values()
    )
    if has_any_risk_metric:
        p = output_dir / "risk_metrics_comparison.png"
        plt.style.use("ggplot")
        fig, axes = plt.subplots(2, 2, figsize=(12, 9), sharex=True)
        for ax, (metric, label) in zip(axes.flatten(), risk_metric_defs):
            for symbol in sorted(data_map.keys()):
                df = data_map[symbol]
                if metric not in df.columns:
                    continue
                ax.plot(df["turn"], df[metric], label=f"Scenario {symbol}", linewidth=2.0)
            ax.set_title(label)
            ax.grid(True, linestyle="--", alpha=0.7)

        axes[0, 0].legend(loc="best", fontsize=9)
        axes[1, 0].set_xlabel("Turn")
        axes[1, 1].set_xlabel("Turn")
        fig.suptitle("Risk Recognition Metrics Comparison", fontsize=15)
        fig.tight_layout(rect=(0, 0, 1, 0.97))
        p.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(p, dpi=240)
        plt.close(fig)
        saved.append(p)

    # 6) 平均値比較（A/B と risky pair の差分を俯瞰）
    average_metric_defs = [
        ("risky_votes_recorded", "Avg Risky Votes Recorded"),
        ("security_participation_rate", "Avg Security Participation Rate"),
        ("whale_votes_recorded", "Avg Whale Votes Recorded"),
    ]
    p = output_dir / "average_metrics_comparison.png"
    plt.style.use("ggplot")
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.8))
    for ax, (metric, title) in zip(axes, average_metric_defs):
        labels = []
        values = []
        for symbol in sorted(data_map.keys()):
            df = data_map[symbol]
            if metric not in df.columns:
                continue
            labels.append(symbol)
            values.append(float(df[metric].mean()))
        ax.bar(labels, values, color="#4c78a8")
        ax.set_title(title)
        ax.grid(True, axis="y", linestyle="--", alpha=0.7)
        ax.tick_params(axis="x", rotation=25)
    fig.suptitle("Average Metrics Comparison", fontsize=15)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    p.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(p, dpi=240)
    plt.close(fig)
    saved.append(p)

    # 7) 意見動学系（平均意見・乖離度・リスク認識）
    opinion_metrics = [
        ("avg_opinion", "Avg Opinion (O_i)"),
        ("opinion_divergence", "Opinion Divergence (Std Dev)"),
        ("avg_risk_perception", "Avg Risk Perception (R_i)"),
    ]
    has_any_opinion = any(
        metric in df.columns
        for metric, _ in opinion_metrics
        for df in data_map.values()
    )
    if has_any_opinion:
        p = output_dir / "opinion_metrics_comparison.png"
        plt.style.use("ggplot")
        fig, axes = plt.subplots(len(opinion_metrics), 1, figsize=(11, 10), sharex=True)
        if len(opinion_metrics) == 1:
            axes = [axes]
        for i, (metric, label) in enumerate(opinion_metrics):
            ax = axes[i]
            for symbol in sorted(data_map.keys()):
                df = data_map[symbol]
                if metric not in df.columns:
                    continue
                ax.plot(df["turn"], df[metric], label=f"Scenario {symbol}", linewidth=2.0)
            ax.set_ylabel(label)
            ax.grid(True, linestyle="--", alpha=0.7)
            if i == 0:
                ax.legend(loc="best", fontsize=10)
        axes[-1].set_xlabel("Turn")
        fig.suptitle("Opinion Dynamics Metrics Comparison", fontsize=15)
        fig.tight_layout(rect=(0, 0, 1, 0.97))
        p.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(p, dpi=240)
        plt.close(fig)
        saved.append(p)

    # 8) 感情指標（不安度・同調度）
    emotion_metrics = [
        ("avg_anxiety", "Avg Anxiety"),
        ("avg_conformity", "Avg Conformity"),
    ]
    has_any_emotion = any(
        metric in df.columns
        for metric, _ in emotion_metrics
        for df in data_map.values()
    )
    if has_any_emotion:
        p = output_dir / "emotion_metrics_comparison.png"
        plt.style.use("ggplot")
        fig, axes = plt.subplots(len(emotion_metrics), 1, figsize=(11, 7), sharex=True)
        if len(emotion_metrics) == 1:
            axes = [axes]
        for i, (metric, label) in enumerate(emotion_metrics):
            ax = axes[i]
            for symbol in sorted(data_map.keys()):
                df = data_map[symbol]
                if metric not in df.columns:
                    continue
                ax.plot(df["turn"], df[metric], label=f"Scenario {symbol}", linewidth=2.0)
            ax.set_ylabel(label)
            ax.grid(True, linestyle="--", alpha=0.7)
            if i == 0:
                ax.legend(loc="best", fontsize=10)
        axes[-1].set_xlabel("Turn")
        fig.suptitle("Agent Emotion Metrics Comparison", fontsize=15)
        fig.tight_layout(rect=(0, 0, 1, 0.97))
        p.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(p, dpi=240)
        plt.close(fig)
        saved.append(p)

    # 9) システムリスクスコア
    has_risk_score = any("system_risk_score" in df.columns for df in data_map.values())
    if has_risk_score:
        p = output_dir / "system_risk_score_comparison.png"
        _plot_lines(
            data_map,
            metric="system_risk_score",
            title="System Risk Score Comparison",
            y_label="Risk Score (0=Safe, 1=Dangerous)",
            output_path=p,
            ylim_bottom=0,
        )
        saved.append(p)

    # 10) ネットワーク密度
    has_density = any("network_density" in df.columns for df in data_map.values())
    if has_density:
        p = output_dir / "network_density_comparison.png"
        _plot_lines(
            data_map,
            metric="network_density",
            title="Social Network Density Comparison",
            y_label="Density (0=Sparse, 1=Complete)",
            output_path=p,
            ylim_bottom=0,
        )
        saved.append(p)

    # 11) シナリオ単体グラフ（A/B線が重なる場合でも確認可能）
    for symbol in sorted(data_map.keys()):
        p = output_dir / f"scenario_{symbol}_overview.png"
        _plot_single_scenario(data_map[symbol], symbol=symbol, output_path=p)
        saved.append(p)

    return saved


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="run_id 指定で比較グラフを生成")
    parser.add_argument("--run-id", type=str, required=True, help="例: 051002")
    parser.add_argument("--logs-root", type=str, default="logs")
    parser.add_argument("--outputs-root", type=str, default="outputs")
    args = parser.parse_args()

    saved_files = generate_run_plots(
        run_id=args.run_id,
        logs_root=args.logs_root,
        outputs_root=args.outputs_root,
    )
    print("✅ グラフ生成完了")
    for p in saved_files:
        print(f"  - {p}")