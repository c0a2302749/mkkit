#!/usr/bin/env python3
"""Generate an audit report proving belief updates emerged from agent conversations.

This script reads one run directory under logs/ and verifies:
1) belief update influencer references point to real discussion messages,
2) changed opinions can be traced to concrete prior messages,
3) run mode was LLM-based and does not show mock fallback markers.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

RISK_KEYWORDS = [
    "risk",
    "suspicious",
    "backdoor",
    "vulnerability",
    "phish",
    "drain",
    "exploit",
    "hack",
]


@dataclass
class SourceFiles:
    run_dir: Path
    belief_updates: Path
    discussion_log: Path
    action_rationales: Path
    scenario_config: Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audit emergent belief updates from run logs")
    parser.add_argument(
        "--run-dir",
        type=Path,
        default=None,
        help="Path to logs/<run_id>. Defaults to latest run directory.",
    )
    return parser.parse_args()


def latest_run_dir(logs_root: Path) -> Path:
    run_dirs = sorted([p for p in logs_root.iterdir() if p.is_dir()], reverse=True)
    if not run_dirs:
        raise FileNotFoundError(f"No run directories found in {logs_root}")
    return run_dirs[0]


def detect_sources(run_dir: Path) -> SourceFiles:
    return SourceFiles(
        run_dir=run_dir,
        belief_updates=run_dir / "belief_updates_default.json",
        discussion_log=run_dir / "discussion_log_default.json",
        action_rationales=run_dir / "action_rationales_default.json",
        scenario_config=run_dir / "scenario_config_default.json",
    )


def load_json(path: Path) -> Any:
    if not path.exists():
        raise FileNotFoundError(f"Missing required file: {path}")
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def has_risk_signal(text: str | None) -> bool:
    if not text:
        return False
    lowered = text.lower()
    return any(keyword in lowered for keyword in RISK_KEYWORDS)


def summarize_changed_traces(changed_updates: list[dict[str, Any]], message_map: dict[int, dict[str, Any]]) -> list[dict[str, Any]]:
    traces: list[dict[str, Any]] = []
    for row in changed_updates:
        influencers = []
        for ref in row.get("influenced_by") or []:
            msg_id = ref.get("message_id")
            msg = message_map.get(msg_id)
            influencers.append(
                {
                    "message_id": msg_id,
                    "speaker_id": ref.get("speaker_id"),
                    "score": ref.get("score"),
                    "stance": ref.get("stance"),
                    "content_from_belief": ref.get("content"),
                    "exists_in_discussion_log": msg is not None,
                    "discussion_turn": msg.get("turn") if msg else None,
                    "discussion_content": msg.get("content") if msg else None,
                }
            )

        traces.append(
            {
                "turn": row.get("turn"),
                "agent_id": row.get("agent_id"),
                "target_proposal_id": row.get("target_proposal_id"),
                "prior_action": row.get("prior_action"),
                "posterior_action": row.get("posterior_action"),
                "trigger": row.get("trigger"),
                "primary_influencer": row.get("primary_influencer"),
                "evidence": row.get("evidence"),
                "risk_signal_in_evidence": has_risk_signal(row.get("evidence")),
                "influencers": influencers,
            }
        )
    return traces


def build_report(sources: SourceFiles) -> dict[str, Any]:
    belief_updates = load_json(sources.belief_updates)
    discussion_log = load_json(sources.discussion_log)
    action_rationales = load_json(sources.action_rationales)
    scenario_config = load_json(sources.scenario_config)

    message_ids = {int(row["message_id"]) for row in discussion_log}
    message_map = {int(row["message_id"]): row for row in discussion_log}

    referenced_message_ids = set()
    influencer_mentions = 0
    for row in belief_updates:
        for ref in row.get("influenced_by") or []:
            influencer_mentions += 1
            msg_id = ref.get("message_id")
            if isinstance(msg_id, int):
                referenced_message_ids.add(msg_id)

    missing_refs = sorted(referenced_message_ids - message_ids)

    changed_updates = [row for row in belief_updates if bool(row.get("is_changed"))]
    changed_with_primary = [row for row in changed_updates if row.get("primary_influencer")]

    risk_updates = [row for row in belief_updates if has_risk_signal(row.get("evidence"))]
    changed_risk_updates = [row for row in changed_updates if has_risk_signal(row.get("evidence"))]

    mock_in_belief = sum(1 for row in belief_updates if "mock:" in str(row.get("evidence", "")).lower())
    mock_in_action = sum(1 for row in action_rationales if "mock:" in str(row.get("rationale", "")).lower())

    primary_influencer_dist = Counter(
        row.get("primary_influencer") for row in belief_updates if row.get("primary_influencer")
    )

    changed_traces = summarize_changed_traces(changed_updates, message_map)

    output_files = [
        sources.belief_updates,
        sources.discussion_log,
        sources.action_rationales,
        sources.scenario_config,
    ]
    source_hashes = {path.name: sha256_of(path) for path in output_files}

    decision_mode = scenario_config.get("decision_mode_applied")
    llm_backend = (scenario_config.get("runtime_args") or {}).get("llm")

    verdict_conditions = {
        "llm_mode_applied": decision_mode == "llm",
        "influencer_links_present": influencer_mentions > 0,
        "no_missing_message_refs": len(missing_refs) == 0,
        "changed_updates_exist": len(changed_updates) > 0,
        "no_mock_marker_in_logs": (mock_in_belief + mock_in_action) == 0,
    }
    verdict_pass = all(verdict_conditions.values())

    return {
        "audit_time_utc": datetime.now(timezone.utc).isoformat(),
        "run_dir": str(sources.run_dir),
        "inputs": {
            "belief_updates": sources.belief_updates.name,
            "discussion_log": sources.discussion_log.name,
            "action_rationales": sources.action_rationales.name,
            "scenario_config": sources.scenario_config.name,
        },
        "source_sha256": source_hashes,
        "execution_mode": {
            "decision_mode_applied": decision_mode,
            "runtime_llm": llm_backend,
        },
        "metrics": {
            "total_belief_updates": len(belief_updates),
            "total_discussion_messages": len(discussion_log),
            "changed_belief_updates": len(changed_updates),
            "changed_updates_with_primary_influencer": len(changed_with_primary),
            "belief_rows_with_primary_influencer": sum(1 for row in belief_updates if row.get("primary_influencer")),
            "influencer_mentions_total": influencer_mentions,
            "influencer_message_ids_unique": len(referenced_message_ids),
            "risk_related_belief_updates": len(risk_updates),
            "risk_related_changed_updates": len(changed_risk_updates),
            "mock_marker_count_belief": mock_in_belief,
            "mock_marker_count_action_rationales": mock_in_action,
        },
        "integrity_checks": {
            "missing_influencer_message_ids": missing_refs,
            "all_influencer_references_resolve": len(missing_refs) == 0,
        },
        "primary_influencer_distribution": dict(primary_influencer_dist),
        "changed_update_traces": changed_traces,
        "verdict": {
            "pass": verdict_pass,
            "conditions": verdict_conditions,
            "summary": (
                "Evidence supports emergent conversation-driven belief updates."
                if verdict_pass
                else "Evidence is inconclusive or failed one or more integrity conditions."
            ),
        },
    }


def write_markdown(report: dict[str, Any], output_path: Path) -> None:
    metrics = report["metrics"]
    checks = report["integrity_checks"]
    mode = report["execution_mode"]
    verdict = report["verdict"]

    lines: list[str] = []
    lines.append("# Emergent Influence Audit Report")
    lines.append("")
    lines.append(f"- Run directory: {report['run_dir']}")
    lines.append(f"- Audit time (UTC): {report['audit_time_utc']}")
    lines.append(f"- Decision mode applied: {mode.get('decision_mode_applied')}")
    lines.append(f"- LLM backend: {mode.get('runtime_llm')}")
    lines.append("")
    lines.append("## Key Findings")
    lines.append("")
    lines.append(f"1. Belief updates: {metrics['total_belief_updates']}")
    lines.append(f"2. Discussion messages: {metrics['total_discussion_messages']}")
    lines.append(f"3. Changed belief updates: {metrics['changed_belief_updates']}")
    lines.append(f"4. Belief rows with primary influencer: {metrics['belief_rows_with_primary_influencer']}")
    lines.append(f"5. Total influencer mentions: {metrics['influencer_mentions_total']}")
    lines.append(f"6. Unique referenced message IDs: {metrics['influencer_message_ids_unique']}")
    lines.append(f"7. Missing referenced IDs: {len(checks['missing_influencer_message_ids'])}")
    lines.append(f"8. Risk-related belief updates: {metrics['risk_related_belief_updates']}")
    lines.append(f"9. Risk-related changed updates: {metrics['risk_related_changed_updates']}")
    lines.append(f"10. Mock markers in logs: {metrics['mock_marker_count_belief'] + metrics['mock_marker_count_action_rationales']}")
    lines.append("")
    lines.append("## Verdict")
    lines.append("")
    lines.append(f"- Pass: {verdict['pass']}")
    lines.append(f"- Summary: {verdict['summary']}")
    lines.append("")
    lines.append("## Conditions")
    lines.append("")
    for key, val in verdict["conditions"].items():
        lines.append(f"- {key}: {val}")

    lines.append("")
    lines.append("## Changed Update Examples")
    lines.append("")
    for row in report["changed_update_traces"][:6]:
        lines.append(
            f"- Turn {row['turn']} | {row['agent_id']} | proposal {row['target_proposal_id']} | "
            f"{row['prior_action']} -> {row['posterior_action']} | primary={row['primary_influencer']}"
        )
        for inf in row["influencers"]:
            lines.append(
                f"  - msg#{inf['message_id']} by {inf['speaker_id']} "
                f"(exists={inf['exists_in_discussion_log']}, turn={inf['discussion_turn']})"
            )

    lines.append("")
    lines.append("## Source File Hashes (SHA-256)")
    lines.append("")
    for name, digest in report["source_sha256"].items():
        lines.append(f"- {name}: {digest}")

    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    args = parse_args()
    logs_root = Path("logs")
    run_dir = args.run_dir if args.run_dir else latest_run_dir(logs_root)
    sources = detect_sources(run_dir)

    report = build_report(sources)

    json_out = run_dir / "emergent_influence_audit.json"
    md_out = run_dir / "emergent_influence_audit.md"

    json_out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    write_markdown(report, md_out)

    print(f"Generated: {json_out}")
    print(f"Generated: {md_out}")
    print(f"Verdict pass: {report['verdict']['pass']}")


if __name__ == "__main__":
    main()
