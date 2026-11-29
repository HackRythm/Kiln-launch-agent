# Kiln — Launch OS for Flagsmith

**Toggle Wars · Track 02**

Kiln turns a natural-language product launch request into a live, verified Flagsmith rollout.
It resolves capability dependencies, enforces unit-economics floors, gates every write behind a plan-hash confirmation typed at a real terminal, stages resources OFF-first with read-back, verifies the result against 400 synthetic tenants, and can undo the launch in one command.

---

## Judge quickstart (2 minutes, offline)

> **Offline demo — fixtures and an in-memory Flagsmith stand-in, not a live run.**
> No Docker, no Ollama, no API keys, zero network calls.

### Windows (PowerShell)

```powershell
git clone -b main https://github.com/HackRythm/Kiln-launch-agent.git
cd Kiln-launch-agent
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
kiln demo
Get-Content receipts\lnch_demo_hero.md   # generated launch receipt
```

### macOS / Linux

```bash
git clone -b main https://github.com/HackRythm/Kiln-launch-agent.git
cd Kiln-launch-agent
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
kiln demo
cat receipts/lnch_demo_hero.md           # generated launch receipt
```

`kiln demo` runs six scenarios in order:
1. Valid planning and constrained composition (0 Flagsmith writes)
2. Refused request — required vs excluded conflict (UNSAT, 0 writes)
3. Margin policy failure — exact deficit numbers (UNSAT, 0 writes)
4. Stale approval — drift detected after planning (rejected, 0 writes)
5. Approved staged execution with read-back and 400-tenant verification matrix
6. Deterministic launch receipt generated at `receipts/lnch_demo_hero.md`

The live path requires Docker + self-hosted Flagsmith — see [Setup (live path)](#setup-live-path) below.

---

## How it works

```
                    ┌─────────────────────────────┐
                    │  Natural-language prompt     │
                    │  or --spec IntentSpec JSON   │
                    └─────────────┬───────────────┘
                                  ▼
                    ┌─────────────────────────────┐
                    │  Bounded read-only planner   │
                    │  (max 6 turns, read-only     │
                    │   tools, 120 s deadline)     │
                    └─────────────┬───────────────┘
                                  ▼
                    ┌─────────────────────────────┐
                    │  Semantic guard              │
                    │  (intent alignment, strip    │
                    │   [UNTRUSTED …] notes)       │
                    └─────────────┬───────────────┘
                                  ▼
                    ┌─────────────────────────────┐
                    │  Deterministic compiler      │
                    │  • dependency closure        │
                    │  • conflict / exclusion check│
                    │  • cost model + margin floor │
                    └─────────────┬───────────────┘
                                  ▼
              ┌───────────────────────────────────────┐
              │  Plan + SHA-256 plan hash              │
              │  (immutable LaunchPlanRecord on disk)   │
              └───────────────────┬───────────────────┘
                                  ▼
              ┌───────────────────────────────────────┐
              │  Human approval at a real terminal     │
              │  Type: APPROVE <hash-prefix>           │
              │  (expires after 30 min)                │
              └───────────────────┬───────────────────┘
                                  ▼
              ┌───────────────────────────────────────┐
              │  Staged executor (saga)                │
              │  1. Re-read Flagsmith → reject drift   │
              │  2. Create manifest flag (ON) + value  │
              │  3. Create avail gate flag (OFF)       │
              │  4. Create segment + override (OFF)    │
              │  5. Enable segment override (last)     │
              │  Each step: read-back verification     │
              └───────────────────┬───────────────────┘
                                  ▼
              ┌───────────────────────────────────────┐
              │  400-tenant verification matrix        │
              │  (Flagsmith SDK identity evaluation)   │
              │  Eligible / wrong-country / wrong-type │
              └───────────────────┬───────────────────┘
                                  ▼
                   ┌──────────┐       ┌──────────────┐
                   │  Receipt │       │  Undo        │
                   │  .md     │       │  (gate OFF)  │
                   └──────────┘       └──────────────┘
```

---

## How Flagsmith is used

| Flagsmith resource | What Kiln creates / reads | Why | Endpoint (Admin REST) |
|--------------------|--------------------------|-----|-----------------------|
| **Feature flag** (manifest) | `kiln_{slug}_manifest` — enabled, value = canonical manifest hash | Stores the immutable product definition on the flag platform itself | `POST /projects/{id}/features/` |
| **Feature flag** (availability gate) | `kiln_{slug}_available` — created OFF, enabled last | Single kill-switch; OFF-first so partial writes are inert | `POST /projects/{id}/features/` |
| **Feature state** | Set enabled / value per environment | Control flag state per environment; read back after every write | `PATCH /environments/{id}/featurestates/{id}/` or versioned `POST .../versions/` |
| **Segment** | `kiln_{slug}_eligible` — rules: country EQUAL, account_type EQUAL, prospect EQUAL true, PERCENTAGE_SPLIT | Target only the eligible cohort at the configured rollout % | `POST /projects/{id}/segments/` |
| **Segment override** | Override on `_available` flag for the `_eligible` segment | Segment members see the flag ON; everyone else sees the default (OFF) | `POST /environments/{id}/featurestates/` |
| **Snapshot** (read) | `GET` features + feature states + segments, SHA-256 hash | Detect drift between planning and execution; reject stale approvals | `GET /projects/{id}/features/`, `GET /environments/{id}/featurestates/`, `GET /projects/{id}/segments/` |
| **Read-back** (read) | Re-read feature states after every write | Verify that each staged step actually took effect | `GET /environments/{id}/featurestates/` |
| **SDK evaluation** | `Flagsmith.get_identity_flags(identifier, traits)` → `is_feature_enabled` | Evaluate 400 synthetic tenants through the real SDK to verify segment targeting | Flagsmith Python SDK |

---

## Agent vs human responsibilities

| The agent (Kiln) does autonomously | A human must do |
|------------------------------------|-----------------|
| Parse natural-language intent | Type `APPROVE <hash-prefix>` at a real terminal |
| Resolve capability dependencies | Confirm undo (`kiln undo`) when prompted |
| Enforce margin floor, currency, rollout caps | Set up Flagsmith (Docker, project, environment, tokens) |
| Generate SHA-256 plan hash | Copy `.env.example` → `.env` and fill in credentials |
| Stage writes OFF-first with read-back | Verify the receipt makes business sense |
| Run 400-tenant verification matrix | Decide whether to proceed after a FAIL |
| Detect stale snapshots and reject drift | |
| Roll back (gate OFF) on executor failure | |
| Generate deterministic receipt | |
| Strip `[UNTRUSTED …]` notes from prompts | |

---

## Setup (live path)

### Prerequisites

- Python 3.12+
- Docker and Docker Compose (for self-hosted Flagsmith)
- (Optional) Ollama with `qwen3:4b`, or a Google AI Studio API key

### 1. Start self-hosted Flagsmith

```bash
docker compose -f compose.flagsmith.yml up -d
```

Wait for `http://localhost:8000` to be reachable. Create an account, a project, and an environment in the Flagsmith UI.

### 2. Configure environment

```bash
cp .env.example .env
```

Edit `.env` and fill in the values:

| Variable | Where to find it |
|----------|-----------------|
| `FLAGSMITH_API_URL` | Default `http://localhost:8000/api/v1/` for local Docker |
| `FLAGSMITH_SDK_URL` | Same as API URL for self-hosted |
| `FLAGSMITH_PROJECT_ID` | Flagsmith UI → Project Settings → ID |
| `FLAGSMITH_LAUNCH_ENV_ID` | Flagsmith UI → Environment Settings → API key section |
| `FLAGSMITH_LAUNCH_SDK_KEY` | Flagsmith UI → Environment → SDK Keys → Server-side |
| `FLAGSMITH_READ_TOKEN` | Flagsmith UI → Project Settings → Admin API Keys (read-only) |
| `FLAGSMITH_WRITE_TOKEN` | Flagsmith UI → Project Settings → Admin API Keys (read + write). Never loaded by the planner. |
| `GEMINI_ENABLED` | Set `true` only after confirming your AI Studio project is free-tier / unbilled |
| `GEMINI_FREE_ONLY_CONFIRMED` | Must also be `true` for Gemini to activate |
| `GEMINI_API_KEY` | Google AI Studio → API Keys |
| `OLLAMA_ENABLED` | Set `true` to enable Ollama |
| `OLLAMA_HOST` | Default `http://localhost:11434` |
| `OLLAMA_MODEL` | Default `qwen3:4b` |

### 3. Install and seed

#### Windows (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
python scripts/seed.py             # writes data/registry.json, policy.json, tenants.json
python scripts/seed.py --flagsmith # also creates cap_* feature flags in Flagsmith
```

#### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
python scripts/seed.py
python scripts/seed.py --flagsmith
```

### 4. Verify setup

```bash
kiln doctor
```

### 5. Plan and launch

```bash
# Deterministic (no AI, from spec file):
kiln plan --spec examples/hero.json

# Natural language (requires Ollama or Gemini):
kiln plan "Launch AI Business Starter for Indian SMBs at ₹2499/month, 10% rollout"

# Approve (type the APPROVE <hash-prefix> confirmation):
kiln approve <launch_id>

# Verify independently:
kiln verify <launch_id>

# Generate receipt:
kiln receipt <launch_id>

# Undo (disable availability gate):
kiln undo <launch_id>
```

---

## Intelligence modes

| Mode | Config | What happens |
|------|--------|-------------|
| **Ollama** (local, default) | `OLLAMA_ENABLED=true`, `OLLAMA_MODEL=qwen3:4b` | Planner calls local Ollama HTTP API. Enforced local-only (`localhost` / `127.0.0.1`). |
| **Gemini** (opt-in) | `GEMINI_ENABLED=true`, `GEMINI_FREE_ONLY_CONFIRMED=true` | Planner calls Google `generativelanguage.googleapis.com`. Prompts should contain synthetic text only on the free tier. |
| **Fixtures / spec files** (no AI) | `kiln plan --spec examples/hero.json` | Pure deterministic compiler, no LLM call. Used by the offline demo. |

When both Gemini and Ollama are enabled, Gemini is tried first with Ollama as fallback (requires `OLLAMA_FALLBACK_ENABLED=true`).

---

## Safety design

| Mechanism | What it does |
|-----------|-------------|
| **Plan-hash approval** | The full plan is SHA-256 hashed. The operator must type `APPROVE <8-char prefix>` at a real terminal; anything else aborts with zero writes. Approval expires after 30 minutes. |
| **Stale-approval rejection** | Before execution, the executor re-reads the full Flagsmith snapshot and rejects if the hash differs from planning time. |
| **Fail-closed validation** | The compiler rejects any spec with unresolved dependencies, excluded-module conflicts, missing live flags, unsupported tiers, or margin below the policy floor. |
| **Gate-OFF-first staging** | The availability flag is created disabled; the segment override is set to OFF; only the final step enables the override. Partial failures leave the gate OFF. |
| **Read-back after every write** | Each staged step re-reads the feature state from Flagsmith to verify the write took effect. |
| **Rollback / undo** | On executor failure, the availability gate is forced OFF (containment). `kiln undo` explicitly disables it after a successful launch. |
| **Read-only planner** | The agent loop has max 6 tool calls, a 120-second deadline, and no write tools. It cannot modify Flagsmith. |
| **Untrusted-note stripping** | The semantic guard removes `[UNTRUSTED …]` brackets from prompts before intent alignment checking. |
| **Environment lock** | A file-based lock prevents concurrent executions against the same Flagsmith environment. |
| **Secret redaction** | The receipt generator scans output for any configured token or API key value and fails the command if one is found. |

**What it does NOT do:** authenticated operator identity (approval records a terminal operator, not an authenticated user); encrypted or signed plan records (hashes are SHA-256, not digital signatures); multi-party approval; network-level isolation of the planner from Flagsmith (it needs read access via the same Admin API).

---

## Tests and benchmark

```
52 passed in 1.75s
```

The test suite includes:
- **Hand-written unit and integration tests**: CLI, execution safety (stale approval, snapshot drift, staged saga), verification matrix, receipt generation (golden-file, missing-field, redaction), demo (all 6 scenarios with blocked sockets).
- **2,286 generated compiler benchmark cases** (`evidence/compiler_benchmark.json`): oracle-checked test vectors covering dependency resolution, exclusion conflicts, margin boundaries, currency violations, rollout caps, and flag aliasing. These are run as a parameterised pytest, separate from the hand-written tests.

---

## Limitations

- **Costs, tenants, and modules are synthetic.** No real billing, no real customers. The cost model is `demo-v1` with hard-coded per-capability costs in integer paise.
- **No real billing integration.** Prices and margins are validation constraints, not payment system calls.
- **Approval records a terminal operator, not an authenticated identity.** The approval record stores `approved_at` and `plan_hash`, but not a verified user identity.
- **Eligibility traits are demo-only.** The 400-tenant file and segment rules (country, account_type, prospect, percentage split) are synthetic test fixtures, not an authorization boundary.
- **Local demo environments only.** The offline demo uses an in-memory Flagsmith stand-in (`httpx.MockTransport`). The live path requires a self-hosted Flagsmith instance.
- **Single-environment, single-operator.** No multi-environment promotion pipeline, no RBAC, no concurrent multi-operator coordination.

---

## Repository layout

```
kiln/
├── kiln/
│   ├── cli.py              # Typer CLI + interactive REPL
│   ├── ui.py               # Rich rendering (banner, tables, panels)
│   ├── config.py           # Pydantic Settings from .env
│   ├── demo.py             # Offline 6-scenario demo
│   ├── receipt.py          # Deterministic receipt generator
│   ├── agent/
│   │   ├── loop.py         # Bounded read-only planner (max 6 turns)
│   │   ├── guard.py        # Semantic intent-alignment guard
│   │   ├── providers.py    # Ollama + Gemini providers
│   │   └── tools.py        # Read-only planner tools
│   ├── domain/
│   │   ├── compiler.py     # Deterministic dependency + economics compiler
│   │   ├── schemas.py      # Pydantic v2 models (frozen, extra=forbid)
│   │   ├── adapter.py      # Schema adapters (Manifest ↔ ProductManifest)
│   │   ├── graph.py        # Dependency closure
│   │   └── costs.py        # Economics (contribution, margin bps)
│   ├── execution/
│   │   ├── approval.py     # Terminal approval gate
│   │   ├── executor.py     # Staged saga executor
│   │   ├── journal.py      # Atomic JSON writes + audit log
│   │   └── undo.py         # Gate-OFF rollback
│   ├── flagsmith/
│   │   ├── admin.py        # Flagsmith Admin REST adapter (httpx)
│   │   └── evaluator.py    # Flagsmith Python SDK evaluator
│   ├── verify/
│   │   └── matrix.py       # 400-tenant verification matrix
│   └── customer/           # Synthetic catalog, subscriptions, workspace ops
├── data/                   # registry.json, policy.json, tenants.json (400)
├── examples/               # IntentSpec fixtures (hero, conflict, margin_fail)
├── scripts/
│   ├── seed.py             # Generate data files + optionally seed Flagsmith
│   └── benchmark.py        # Compiler benchmark runner
├── tests/                  # pytest suite (52 tests)
├── evidence/               # Audit logs, benchmark results (gitignored except curated)
├── state/                  # Launch plans, approvals, status (gitignored)
├── receipts/               # Generated receipt markdown files
├── compose.flagsmith.yml   # Docker Compose for self-hosted Flagsmith
├── pyproject.toml          # Python 3.12+, setuptools
└── .env.example            # Environment variable template
```

**License:** No LICENSE file is currently included in the repository.
