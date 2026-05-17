# mkkit — Agentic DAO Governance Simulator

**mkkit** simulates how AI agents debate, vote, and influence each other in a
decentralized autonomous organization (DAO). It models opinion dynamics under
the pressure of risky content and governance warnings, and records everything
for audit and visualization.

Think of it as a **social laboratory for Web3 governance**: you configure the
agents (personalities, biases, token holdings), set the rules (risk thresholds,
incentives), and let the simulation run. The output shows how opinions shift,
which proposals pass, and whether governance intervention stabilizes the system.

---

## Architecture at a Glance

```
                            Governance Layer
                         (risk scan → warning)
                               │
                               ▼
                     ┌───────────────────┐
   SNS Data ───────► │  Opinion Dynamics │──► agent opinions O_i
   (proposals,       │  W → R_i → O_i    │
    messages)        └───────────────────┘
                               │
                               ▼
                     ┌───────────────────┐
                     │  Agent Decisions  │──► actions (propose / vote / comment / …)
                     │  (LLM or mock)    │
                     └───────────────────┘
                               │
                               ▼
                     ┌───────────────────┐
                     │  Apply to SNS     │──► new proposals, discussion, votes
                     └───────────────────┘
```

One turn = one round of this cycle. A full simulation runs 10–100 turns.

---

## What You Can Do

- **Run simulations** with 3–100 agents, each with a distinct personality (rational, conformist, apathetic, agitator, …)
- **Inject agitators** to test governance resilience (set `agitator_ratio: 0.3` → 30% of agents post risky content)
- **Toggle governance** on/off per scenario to measure its effect on opinion polarization
- **Generate paper-quality plots** — risk score over time, opinion distributions, Oᵢ vs action correlation
- **Visualize the social network** — who follows whom, how influence spreads
- **Export events** for external stream processing (Kafka / Flink)

---

## Quick Start

```bash
# 1. Run a quick simulation (5 turns, 3 agents, no external API needed)
uv run main.py --llm mock --turns 5 --agents 3

# 2. Run a larger one (20 turns, 10 agents)
uv run main.py --llm mock --turns 20 --agents 10

# 3. With governance enabled (default scenarios)
uv run main.py --llm mock --turns 20 --agents 10 --seed 42
```

Output lands in `logs/{run_id}/` — look for `simulation_summary_{symbol}.json`.

---

## Key Concepts

### Agents

Each agent has a **persona** that determines its behavior:

| Type | Code | Traits |
|---|---|---|
| Rational | A | Balanced, evidence-based |
| Authority Follower | B | Defers to perceived authority |
| Conformist | C | Follows the crowd |
| Information Seeker | D | Actively creates and explores |
| Apathetic | E | Low engagement |
| Whale | W | Large token holder, high influence |
| Security Expert | S | Risk-sensitive (but normal agent) |
| **Agitator** | **X** | Creates divisive/risky content |

Agents decide via **LLM** (Azure / local / ollama) or **mock rules**
(probabilistic by persona). LLM failures fall back to mock per-agent.

### Governance

The `GovernanceLayer` scans every turn's proposals and discussion messages for
risky keywords, posting concentration, and hub dominance. It produces a system
warning when risk exceeds a threshold, injected into every agent's prompt on the
next turn. This is the simulation's "immune system" — it shapes behavior
indirectly through opinion dynamics, never by overriding agents directly.

### Opinion Dynamics

Each agent maintains an **opinion Oᵢ ∈ [0, 1]** on every proposal, updated
each turn by:

- Social influence from peers (followees' opinions)
- Risk perception Rᵢ driven by governance's system risk score W
- Inertia / belief resistance pulling back toward initial opinion
- Emotion modulation (anxiety amplifies risk aversion, conformity amplifies social influence)

---

## Commands

```bash
# Run with different LLM backends
uv run main.py --llm mock             # No external API needed (default fallback)
uv run main.py --llm azure            # Requires .env with AZURE_OPENAI_*
uv run main.py --llm local            # Ollama or LM Studio

# Common flags
uv run main.py --turns 50 --agents 20 --seed 12345
uv run main.py --stream               # Print events to stdout
uv run main.py --run-id 051301        # Reuse a specific run ID
```

---

## Plots & Visualizations

```bash
# Paper-quality graphs (risk score, opinion, action correlation, …)
uv run plot_paper.py --run-id 051301

# Compare two runs (e.g. 0% vs 30% agitators)
uv run plot_paper.py --run-id 051301 051302 --stress-labels "0%" "30%"

# Social network PDF
python plot_network.py --run-id 051413
python plot_network.py --run-id 051413 --symbol governance --max-turn 3

# Quick summary plot from any run
uv run plot.py --run-id 051301
```

---

## Tests

```bash
python -m pytest tests/ -v
```

61 tests covering: opinion dynamics equations, governance risk thresholds, mock
agent decisions, config schema validation, simulation phase routing, social
graph opinion similarity, and agitator behavior.

---

## Project Structure

```
mkkit/
├── main.py                  # Entry point
├── plot_paper.py            # Paper-quality PDF plots
├── plot_network.py          # Network graph PDF
├── plot.py                  # Quick summary plots
├── analyze_*.py             # Analysis scripts
├── audit_*.py               # Audit report scripts
│
├── src/
│   ├── simulation_engine.py # Turn lifecycle coordinator
│   ├── agent_manager.py     # Agent decision logic (LLM + mock)
│   ├── governance.py        # Risk detection & warning generation
│   ├── opinion_dynamics.py  # W → R_i → O_i equations
│   ├── social_graph.py      # Follow/unfollow network
│   ├── timeline.py          # Proposals, discussion, votes
│   ├── config_loader.py     # JSON config loading + validation
│   ├── config_validator.py  # Schema validation per config file
│   ├── network_viz.py       # Node/edge JSON builder
│   ├── models.py            # Data classes (Agent, Proposal, …)
│   ├── ledger.py            # Balance & reputation ledger
│   ├── incentives.py        # Reward/penalty logic
│   ├── prompt_engine.py     # LLM prompt templates (per persona)
│   ├── runner.py            # CLI → scenario iteration
│   ├── cli.py               # Argument parser
│   ├── streams.py           # Event producer abstraction
│   ├── extension_points.py  # Plugin registries
│   └── storage.py / analyzer.py  # Forward-looking abstractions
│
├── config/
│   ├── agents_config.json       # Persona definitions
│   ├── simulation_config.json   # Global parameters
│   ├── incentives_config.json   # Costs & rewards
│   └── scenarios_config.json    # Scenario definitions
│
├── logs/                    # Per-run JSON/CSV output
├── outputs/                 # Generated plots
├── tests/                   # pytest suite (61 tests)
├── docs/                    # Design & interface docs
└── AGENTS.md                # Agent-specific command reference
```

---

## Where to Go Next

| Document | What It Covers |
|---|---|
| [Governance Layer Interface](docs/architecture/governance_layer_interface.md) | Full API, thresholds, risk pipeline, extensions |
| [Overall Architecture](docs/architecture/overall_architecture.md) | Deployment, scaling, streaming integration |
| [Agent Interface Spec](docs/architecture/agent_interface_spec.md) | Layer roles, data contracts, priorities |
| [Detailed Interface Spec](docs/architecture/agent_interface_spec_detailed.md) | Kafka schemas, event topics, API contracts |
| [Responsibility Matrix](docs/architecture/responsibility_matrix.md) | Who owns what (sim vs monitoring) |
| [Network Visualization Handoff](docs/architecture/network_visualization_handoff.md) | Node/edge JSON schema |
| [Kafka Integration](docs/integration/kafka_event_schema.md) | Event topics, partitions, schema |
| [AGENTS.md](AGENTS.md) | Developer command reference, config keys, test details |
