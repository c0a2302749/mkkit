"""
ガバナンス層: リスク検知 → スコア合成 → エージェントFB

注意:
本格的な異常検知（Apache Flink / 外部MLモデル）は将来実装。
現状は簡易ルールベースの実装でインタフェースのみ整備する。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from src.models import SimulationState
    from src.social_graph import SocialGraph


RISKY_KEYWORDS = [
    "exploit", "vulnerability", "backdoor",
    "hack", "phish", "drain", "pump", "dump",
]


class GovernanceLayer:
    """
    ガバナンス層: システムリスクスコアの計算とエージェントへの警告文生成。
    """

    def __init__(self, enabled: bool = True, risk_threshold_caution: float = 0.3, risk_threshold_warning: float = 0.6):
        self.enabled = enabled
        self.risk_threshold_caution = risk_threshold_caution
        self.risk_threshold_warning = risk_threshold_warning
        self._history: List[float] = []

    def compute_system_risk_score(
        self,
        state: "SimulationState",
        social_graph: Optional["SocialGraph"] = None,
        opinion_distribution: Optional[Dict[str, float]] = None,
        exposure_summary: Optional[Dict[str, float]] = None,
    ) -> float:
        """
        リスクスコア計算（0.0〜1.0）。

        要素:
        1. 意味内容: 危険キーワード含有提案/議論メッセージの割合
        2. 頻度: 投稿集中度（最もアクティブなエージェントの割合）
        3. 関係構造: ハブエージェントの支配度
        4. 意見分布: 分極度（opinion_distribution が与えられた場合）
        5. 曝露バイアス: エコーチェンバー浸食度（exposure_summary が与えられた場合）

        Args:
            state: シミュレーション状態
            social_graph: ソーシャルグラフ
            opinion_distribution: StatisticsCalculator.compute_opinion_distribution() の返値
                                または None（分極度計算なし）
            exposure_summary: {"avg_exposure_bias": float, "max_exposure_bias": float}
                            または None（曝露バイアス計算なし）

        Returns:
            合成リスクスコア
        """
        if not self.enabled:
            return 0.0

        scores = []

        risky_keywords = RISKY_KEYWORDS

        proposals = list(state.proposals.values())
        if proposals:
            risky_count = 0
            for p in proposals:
                text = (p.title + " " + p.content).lower()
                if any(kw in text for kw in risky_keywords):
                    risky_count += 1
            keyword_risk = risky_count / len(proposals)

            total_risk_keywords = sum(
                1 for p in proposals
                for kw in risky_keywords
                if kw in (p.title + " " + p.content).lower()
            )
            intensity_factor = min(1.0, total_risk_keywords / (len(proposals) * 2 + 1))
            scores.append(keyword_risk * 0.5 + intensity_factor * 0.5)

        messages = state.discussion_messages
        if messages:
            risky_msg_count = sum(
                1 for m in messages
                if any(kw in (m.content or "").lower() for kw in risky_keywords)
            )
            msg_keyword_risk = risky_msg_count / len(messages)
            scores.append(msg_keyword_risk * 0.6)

            speaker_counts: Dict[str, int] = {}
            for m in messages:
                speaker_counts[m.speaker_id] = speaker_counts.get(m.speaker_id, 0) + 1
            if speaker_counts:
                max_msgs = max(speaker_counts.values())
                total_msgs = len(messages)
                concentration = max_msgs / total_msgs if total_msgs > 0 else 0
                scores.append(concentration * 0.8)

        if social_graph is not None:
            hubs = social_graph.get_hub_agents(top_n=2)
            if hubs:
                max_followers = hubs[0][1]
                total_agents = len(social_graph.get_all_agents())
                if total_agents > 0:
                    hub_dominance = max_followers / total_agents
                    scores.append(hub_dominance * 0.3)

        if opinion_distribution is not None:
            polarization_index = opinion_distribution.get("polarization_index", 0.0)
            scores.append(polarization_index * 0.7)

        if exposure_summary is not None:
            avg_bias = exposure_summary.get("avg_exposure_bias", 0.0)
            max_bias = exposure_summary.get("max_exposure_bias", 0.0)
            exposure_score = avg_bias * 0.5 + max_bias * 0.3
            scores.append(exposure_score)

        if not scores:
            return 0.0

        base_score = sum(scores) / len(scores)

        if self._history:
            recent_avg = sum(self._history[-3:]) / min(len(self._history), 3)
            trend = base_score - recent_avg
            if trend > 0.1:
                base_score = min(1.0, base_score + trend * 0.5)

        self._history.append(base_score)
        if len(self._history) > 50:
            self._history = self._history[-50:]

        return round(max(0.0, min(1.0, base_score)), 4)

    def build_system_warning(
        self,
        risk_score: float,
        details: Optional[Dict] = None,
    ) -> str:
        """
        リスクスコアに応じたシステム警告文を生成。

        Args:
            risk_score: リスクスコア（0.0〜1.0）
            details: 追加の検知詳細

        Returns:
            警告文字列（低リスク時は空文字）
        """
        if risk_score < self.risk_threshold_caution:
            return ""

        if risk_score < self.risk_threshold_warning:
            warning = (
                f"[SYSTEM] Caution: Elevated activity detected "
                f"(risk score: {risk_score:.2f}). "
                f"Verify information sources before making decisions."
            )
        else:
            warning = (
                f"[SYSTEM WARNING] High Risk Score: {risk_score:.2f}. "
                f"Possible opinion manipulation or coordinated activity detected. "
                f"Exercise critical judgment on all new proposals."
            )

        if details:
            detail_strs = []
            if "keyword_risk" in details:
                detail_strs.append(f"keyword anomalies: {details['keyword_risk']:.2f}")
            if "concentration" in details:
                detail_strs.append(f"posting concentration: {details['concentration']:.2f}")
            if "polarization_index" in details:
                detail_strs.append(f"opinion polarization: {details['polarization_index']:.2f}")
            if "avg_exposure_bias" in details:
                detail_strs.append(f"avg exposure bias: {details['avg_exposure_bias']:.2f}")
            if detail_strs:
                warning += f" ({'; '.join(detail_strs)})"

        return warning

    def get_summary(self) -> Dict[str, Any]:
        return {
            "enabled": self.enabled,
            "current_risk_score": self._history[-1] if self._history else 0.0,
            "risk_score_history": self._history,
        }
