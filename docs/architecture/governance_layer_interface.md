# Governance Layer Interface

## What It Is

The `GovernanceLayer` (`src/governance.py`) is the **immune system** of the DAO simulation.
It scans every turn's proposals + discussion messages, computes a system risk score
W ∈ [0, 1], and injects a text warning into all agent prompts.

It does **not** override agent actions directly. Instead, it shapes agent
decisions indirectly through the opinion dynamics pipeline:

```
Governance W
   │
   ▼
Risk perception R_i = sigmoid(w_sys · W + w_sns · S_R + b)   (per agent)
   │
   ▼
Opinion O_i = clip(O + α·S_O − β·R − γ·(O−O₀))               (per agent)
   │
   ▼
Each agent decides action based on O_i + system_warning text
```

## Lifecycle Within a Turn

```
Turn N (N ≥ 2):

  [Start Turn]
       │
       ▼
  ┌─────────────────────────────────────────────────┐
  │  Governance                                     │
  │  compute_system_risk_score(state, social_graph)  │──► W (float)
  │  build_system_warning(W)                        │──► warning text
  └─────────────────────────────────────────────────┘
       │
       ▼
  ┌──────────────────────────┐
  │  Opinion Dynamics        │
  │  W → R_i(t) → O_i(t+1)  │──► R_i, O_i (per agent, per proposal)
  └──────────────────────────┘
       │
       ▼
  ┌─────────────────────────────┐
  │  Agent Decisions            │
  │  decide_action(O_i, warn)   │──► Action (propose / vote / comment / …)
  └─────────────────────────────┘
       │
       ▼
  ┌────────────────────────────────┐
  │  Apply Actions → Update SNS    │
  │  proposals / discussion / vote │
  └────────────────────────────────┘
       │
       ▼
  [End Turn N — start Turn N+1]

Turn 1 (special case):
  • No proposals exist yet → risk score W = 0
  • Agents create first proposals (governance runs AFTER, to seed W for turn 2)
  • First meaningful governance output appears at Turn 2
```

## Risk Score Pipeline (端から端まで)

```
proposals[] + discussion_messages[]
         │
         ├── Keyword Risk ─────────────────────────────┐
         │   ratio of proposals containing              │
         │   RISKY_KEYWORDS (governance.py:18)          │
         │   weighted by intensity_factor                │
         │   contribution: keyword_risk × 0.5           │
         │                    + intensity × 0.5         │
         │                                              │
         ├── Message Keyword Risk ──────────────────────┤
         │   ratio of discussion messages containing     │
         │   RISKY_KEYWORDS                              │
         │   contribution: × 0.6                        │
         │                                              │
         ├── Concentration ─────────────────────────────┤
         │   max(speaker_msg_count) / total_messages     │
         │   contribution: × 0.8                        │
         │                                              │
         └── Hub Dominance ────────────────────────────┤
             (requires SocialGraph)                     │
             max(hub_followers) / total_agents          │
             contribution: × 0.3                        │
                                                        │
              ┌─────────────────────────────────────────┘
              ▼
        average of all sub-scores
              │
              ▼
        Trend Boost (if score rose > 0.1 vs recent avg)
        base += (delta × 0.5)
              │
              ▼
        clamp [0.0, 1.0], round to 4 decimals
              │
              ▼
        W (final risk score)
```

### Scoring formula (simplified pseudocode)

```
keyword_risk     = count(RISKY in proposals) / len(proposals)
intensity        = min(1, total_keyword_hits / (len(proposals) × 2 + 1))
msg_keyword_risk = count(RISKY in messages) / len(messages)
concentration    = max_speaker_msgs / total_msgs
hub_dominance    = max_followers / total_agents

sub_scores = [
    keyword_risk × 0.5 + intensity × 0.5,    # if proposals exist
    msg_keyword_risk × 0.6,                   # if messages exist
    concentration × 0.8,                      # if messages exist
    hub_dominance × 0.3,                      # if social_graph available
]

base = average(sub_scores)

# Trend boost
if recent_avg(base[-3:]) and base - recent_avg > 0.1:
    base += (base - recent_avg) × 0.5

W = clamp(base, 0.0, 1.0)
```

## Public API Reference

### `__init__`

```python
def __init__(
    self,
    enabled: bool = True,
    risk_threshold_caution: float = 0.3,
    risk_threshold_warning: float = 0.6,
) -> None
```

| Parameter | Default | Meaning |
|---|---|---|
| `enabled` | `True` | `False` → all methods return 0 / "" |
| `risk_threshold_caution` | `0.3` | W below this → no warning |
| `risk_threshold_warning` | `0.6` | W between caution & this → "Caution"; above → "WARNING" |

### `compute_system_risk_score`

| Item | Description |
|---|---|
| **Signature** | `compute_system_risk_score(state: SimulationState, social_graph: SocialGraph | None = None) → float` |
| **Input** | `state` has `.proposals` dict + `.discussion_messages` list; `social_graph` for hub analysis |
| **Output** | `W ∈ [0.0, 1.0]` |
| **Called from** | `src/simulation_engine.py:591` (turn ≥ 2) and `:633` (turn 1, after first proposals created) |
| **Returns when disabled** | `0.0` |

### `build_system_warning`

| Item | Description |
|---|---|
| **Signature** | `build_system_warning(risk_score: float, details: dict | None = None) → str` |
| **Input** | `risk_score` is typically the output of `compute_system_risk_score`; `details` can contain `keyword_risk` / `concentration` keys for richer messages |
| **Output** | empty string (low risk), `"[SYSTEM] Caution: …"` (medium), or `"[SYSTEM WARNING] High Risk Score: …"` (high) |
| **Called from** | `src/simulation_engine.py:165` → injected into every agent's `decide_action` call |
| **Threshold logic** | `risk_score < caution` → `""` ; `caution ≤ risk_score < warning` → Caution ; `risk_score ≥ warning` → WARNING |

### `get_summary`

| Item | Description |
|---|---|
| **Signature** | `get_summary() → dict` |
| **Output** | `{"enabled": bool, "current_risk_score": float, "risk_score_history": [float, …]}` |
| **Called from** | `src/simulation_engine.py:772` → logged in simulation summary |

## Configuration

All governance parameters live in `config/simulation_config.json`:

```json
{
  "simulation": {
    "max_agents": 100,
    …
  },
  "parameters": {
    "risk_threshold_caution": 0.3,
    "risk_threshold_warning": 0.6,
    "llm_concurrency": 5
  }
}
```

Scenarios can enable/disable governance and override thresholds via `scenarios_config.json`:

```json
{
  "symbol": "governance",
  "name": "With Governance Warning",
  "governance_enabled": true,
  "decision_mode": "rule"
}
```

`governance_enabled: false` → `GovernanceLayer.enabled = False` → everything returns 0 / "".

`RISKY_KEYWORDS` is a module-level constant in `src/governance.py:18`:

```python
RISKY_KEYWORDS = [
    "exploit", "vulnerability", "backdoor",
    "hack", "phish", "drain", "pump", "dump",
]
```

To add new keywords, edit this list. The keyword scan is case-insensitive
(because `.lower()` is applied to both text and keywords).

## Extension Points

The file `src/extension_points.py` provides two lightweight registries that
governance-adjacent code can use:

### `register_risk_detector(name, callable)`

```python
from src.extension_points import register_risk_detector

def my_detector(item: dict) -> dict:
    # item = {"turn": 5, "proposals": [...], "messages": [...], …}
    return {"my_score": 0.42, "detail": "…"}

register_risk_detector("my_detector", my_detector)
```

Registered detectors are not yet called by default in `compute_system_risk_score`.
This is the intended hook for phase-2 multi-axis detection (frequency, relationship
structure, semantic content).

### `register_graph_provider(name, provider)`

```python
from src.extension_points import register_graph_provider

class MyGraphAnalyzer:
    def analyze(self, proposals, discussion_messages, agents) -> dict:
        return {"hub_score": 0.7}

register_graph_provider("my_analyzer", MyGraphAnalyzer())
```

## Try It Yourself

```python
from src.governance import GovernanceLayer, RISKY_KEYWORDS

# 1. Create governance with custom thresholds
gov = GovernanceLayer(enabled=True, risk_threshold_caution=0.2, risk_threshold_warning=0.5)

# 2. See what keywords are monitored
print("Keywords:", RISKY_KEYWORDS)

# 3. Build a warning for a given risk score
for score in [0.1, 0.35, 0.8]:
    warn = gov.build_system_warning(score)
    print(f"Score {score:.1f} → '{warn}'")
```

### Running a full simulation with custom governance

```bash
uv run main.py --llm mock --turns 20 --agents 10 --seed 42
```

This loads `governance_enabled: true` from the `governance` scenario in
`scenarios_config.json`. Outputs appear in `logs/…/` — look for
`simulation_summary_{symbol}.json` which includes `governance_summary`.

## Common Gotchas

| Q | A |
|---|---|
| **Why is turn 1 special?** | No proposals exist at turn 1 start → `compute_system_risk_score` returns 0. After agents create first proposals, governance runs to compute W for turn 2. |
| **Who can issue system warnings?** | **Only** `GovernanceLayer.build_system_warning()`. Security Expert is a normal agent with no privileged warning ability. |
| **What happens when governance is disabled?** | `compute_system_risk_score` returns `0.0`, `build_system_warning` returns `""`, opinion dynamics receive W=0. Agents behave as if governance does not exist. |
| **Does governance directly override agent actions?** | No. It uses opinion dynamics (W → R_i → O_i) as an indirect lever. The final decision is always the agent's (LLM or mock). |
| **How do I add a new risk dimension?** | Add the calculation inside `compute_system_risk_score()`, append the score to the `scores` list, and optionally add detail keys for `build_system_warning()`. |
| **What is the trend boost?** | If the current score is > 0.1 higher than the average of the last 3 turns, an extra `0.5 × delta` is added. This amplifies sudden risk spikes. |
| **Why are there duplicate `compute_system_risk_score` calls (lines 591 and 633)?** | Line 591 runs at turn start (uses previous turn's data). Line 633 is turn 1 only — computes initial risk from the first batch of proposals so turn 2 starts with meaningful W. |
