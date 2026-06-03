# mkkit — Agent guidance

## Run simulation

```bash
uv run main.py --turns 50 --agents 5
uv run main.py --llm mock --turns 10 --agents 3
uv run main.py --seed 12345
```

## Run simulation with live web timeline

```bash
uv run serve_timeline.py --turns 50 --agents 10 --llm mock
uv run serve_timeline.py --seed 42 --turns 20 --agents 5 --port 8765
uv run serve_timeline.py --turns 100 --agents 50 --llm mock --no-browser
```

Opens a browser at `http://127.0.0.1:8765` showing real-time proposals & discussion messages as the simulation runs. Uses SSE for live updates. Auto-opens the browser unless `--no-browser` is set.

The default `--llm` is `azure` (requires `.env`). Pass `--llm mock` to avoid Azure dependency.

## Generate plots after a run

```bash
uv run plot.py --run-id 051301
```

## Analysis scripts
 
```bash
uv run analyze_belief_updates.py logs/<run_id>/belief_updates_<symbol>.json
uv run compare_belief_scenarios.py <rule_file>.json <llm_file>.json
uv run audit_emergent_influence.py --run-id <run_id>
```

## Paper-quality plots

```bash
# 単一ラン: Baseline vs Governance 比較（グラフ①②③）
uv run plot_paper.py --run-id <run_id>

# 閾値感度比較（グラフ④）
uv run plot_paper.py --run-id <run_id1> <run_id2> ... --threshold-labels "敏感" "標準" "鈍感"

# ストレステスト（グラフ⑤）
uv run plot_paper.py --run-id <run_id1> <run_id2> ... --stress-labels "扇動者0%" "扇動者30%"
```

出力: `outputs/paper_{run_id}/fig0*.pdf` (ベクターPDF、白黒印刷対応)

## Network visualization

```bash
# 静的 PDF 描画（NetworkX + matplotlib）
python plot_network.py --run-id 052409
python plot_network.py --run-id 052409 --symbol governance --max-turn 3
```

`src/network_viz.py` が `logs/{run_id}/` から node/edge JSON を構築し、
`network_visualization_handoff.md` のスキーマ仕様に従って出力します。
JSON は外部可視化エンジンに直接流すことも可能です。

## O_i vs Action correlation plot (added in plot_paper.py as graph 6)

## Running tests

```bash
python -m pytest tests/ -v
```

Tests cover: opinion dynamics (R_i/O_i equations, emotion modulation, initial opinion), governance layer (risk thresholds, warning generation), mock decision logic (opinion→stance mapping, persona-specific proposal targeting), config validation (schema checks, type checks, duplicate detection), and simulation engine (phase routing, risky text detection, action costs).

## Project structure

- `main.py` — entry point (injects project root into `sys.path`, loads `.env`, calls `src.runner.SimulationRunner`)
- `src/` — all implementation
- `config/` — JSON configs: `agents_config.json`, `simulation_config.json`, `incentives_config.json`, (optional) `scenarios_config.json`
- `logs/{run_id}/` — per-run CSV/JSON output
- `outputs/{run_id}/` — per-run PNG plots

## Core architecture

- Entry: `main.py` → `SimulationRunner.run_scenarios()` → iterates over registered scenarios → `SimulationEngine.run_turn()`
- Turn lifecycle: Governance computes W → opinion update (W → R_i → O_i) → agent decisions → actions applied → SNS state generated
  - Turn 1: proposal creation only; W=0 (default), opinion update runs without governance effect
  - Turns 2+: Governance scans proposals + discussion messages, injects W into opinion dynamics before decisions
  - Final turn: voting phase
- Three-layer architecture:
  - **Governance layer** (`governance.py`): `compute_system_risk_score()` → keyword/concentration/hub-risk → `build_system_warning()` → inject into all agents
  - **Agent layer** (`agent_manager.py`, `opinion_dynamics.py`): agents receive updated R_i, O_i + system_warning before deciding each turn
  - **SNS layer** (`timeline.py`, `ledger.py`): actions applied, transactions recorded, events published
- Agent action: `AgentManager.decide_action()` — either mock (probabilistic by persona) or LLM-driven (falls back to mock on error)
- Event system: lightweight producer abstraction (`streams.py`), `--stream` flag uses `CLIStreamingProducer`
- Extension points: `extension_points.py` — register risk detectors and graph providers at runtime
- Security Expert: no longer a privileged agent; behaves as normal agent with high beta / w_sys persona parameters. All system warnings issued solely by GovernanceLayer.

## Config-driven scenarios

`config_loader.py` loads `config/scenarios_config.json`. Each scenario has `symbol`, `decision_mode` (`rule`/`llm`), `incentives_override`, `initial_seed_proposals`, and `ab_group`. Missing file generates a default single scenario.

Key governance parameters in `config/simulation_config.json`:
- `parameters.risk_threshold_caution` — システム警告「Caution」発火点（デフォルト 0.3）
- `parameters.risk_threshold_warning` — システム警告「WARNING」発火点（デフォルト 0.6）
- `parameters.security_intervention_reward` — Security Expert へのリスク投票報酬トグル（デフォルト false）
- `parameters.llm_concurrency` — LLM API 同時呼び出し数の上限（デフォルト 5）

## Persona types

A=Rational, B=AuthorityFollower, C=Conformist, D=InformationSeeker, E=Apathetic, W=Whale, S=SecurityExpert, **X=Agitator**. Defined in `config/agents_config.json` with individual `initial_balance`/`initial_reputation` overrides and `action_probabilities`.

## Scale & agitator injection

`config/simulation_config.json` → `max_agents: 100` (up from 10). When `--agents N` > # of defined agents (8), the config loader cycles through the 8 base personas.

`config/scenarios_config.json` per-scenario field `agitator_ratio: 0.0` (0%–1.0). At load time, that fraction of agents get `persona: "X"` (Agitator). In mock mode, agitators produce risky-keyword proposals; in LLM mode, their system prompt instructs them to create divisive content. Preset stress scenarios (`stress0`, `stress30`) are in the config (disabled by default).

## Agent with no agitators (baseline)
```bash
uv run main.py --llm mock --turns 20 --agents 50
```

## Agent with 30% agitator injection
Enable and edit scenarios_config.json agitator_ratio in stress scenarios, or set on a scenario:

```json
{"symbol": "my_stress", "agitator_ratio": 0.3, "decision_mode": "rule", ...}
```

## LLM providers

- `mock` — no deps, probabilistic action selection per persona
- `local` — ollama (default) then LM Studio fallback
- `azure` — requires `AZURE_OPENAI_KEY`, `AZURE_OPENAI_ENDPOINT`, etc. in `.env`
- LLM errors silently fall back to mock behavior per-agent

## Output files per scenario

```
logs/{run_id}/statistics_per_turn_{symbol}.csv
logs/{run_id}/detailed_transactions_{symbol}.csv
logs/{run_id}/posts_timeline_{symbol}.json
logs/{run_id}/proposals_timeline_{symbol}.json
logs/{run_id}/discussion_log_{symbol}.json
logs/{run_id}/action_rationales_{symbol}.json
logs/{run_id}/belief_updates_{symbol}.json
logs/{run_id}/simulation_summary_{symbol}.json
logs/{run_id}/ab_comparison_summary.json
```

## Package manager

`uv` (uv.lock present). Use `uv run` and `uv add`; no pip/pipenv.
