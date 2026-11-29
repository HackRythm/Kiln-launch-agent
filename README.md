# Kiln — Launch OS for Flagsmith

> **"Business intent → constrained composition → approval-ready manifest"**
> Forge commercial business intent into a live, verified product on Flagsmith with zero-trust safety.

Kiln is an autonomous commercial product launch system designed for Toggle Wars Track 02. It compiles business intent into constrained feature sets, enforces strict financial unit economics, mandates cryptographic terminal approval, and executes staged rollouts on Flagsmith with automated 400-tenant SDK verification and instant gate-OFF undo containment.

---

## Judge quickstart (2 minutes)

Run the full Kiln demonstration in under 2 minutes completely offline. This judge quickstart requires **NO Docker**, **NO Ollama / LLM installations**, **NO API keys**, and makes **zero external network calls**. It exercises all 6 core lifecycle scenarios (valid planning, conflict refusal, margin policy refusal, remote drift rejection, staged execution with 400-tenant verification, and launch receipt generation).

### Windows (PowerShell)
```powershell
# 1. Clone repository & enter workspace
git clone -b main https://github.com/HackRythm/Kiln-launch-agent.git
cd Kiln-launch-agent

# 2. Create and activate virtual environment (Python 3.12+)
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 3. Install Kiln dependencies in editable mode
pip install -e ".[dev]"

# 4. Run the 2-minute offline judge quickstart demo
kiln demo

# 5. Inspect the generated launch receipt
Get-Content receipts/lnch_demo_hero.md
```

### macOS / Linux (Bash / Zsh)
```bash
# 1. Clone repository & enter workspace
git clone -b main https://github.com/HackRythm/Kiln-launch-agent.git
cd Kiln-launch-agent

# 2. Create and activate virtual environment (Python 3.12+)
python3 -m venv .venv
source .venv/bin/activate

# 3. Install Kiln dependencies in editable mode
pip install -e ".[dev]"

# 4. Run the 2-minute offline judge quickstart demo
kiln demo

# 5. Inspect the generated launch receipt
cat receipts/lnch_demo_hero.md
```

> **Live Deployment Note**: The production live path requires running Docker with the local Flagsmith engine (`compose.flagsmith.yml`) and configuring environment variables in `.env`. See [DEV_A_README.md](DEV_A_README.md) and [INTEGRATION_REPORT.md](INTEGRATION_REPORT.md) for full live setup and Docker instructions.

---

## Key Commands

* `kiln demo` (or `python -m kiln.demo`): Run the 6-scenario offline judge walkthrough.
* `kiln receipt <launch_id>`: Generate an immutable, redacted audit receipt in `receipts/<launch_id>.md`.
* `kiln doctor`: Check environment, model config, Flagsmith connectivity, and seeded data.
* `kiln discover`: Intersect live Flagsmith features with capability registry.
* `kiln plan --spec examples/hero.json`: Compile a product manifest without AI (pure deterministic compiler).
* `kiln approve <launch_id>`: Operator terminal approval gate requiring typed plan hash.
* `kiln verify <launch_id>`: Run the 400-tenant Flagsmith SDK verification matrix.
* `kiln undo <launch_id>`: Immediate gate-OFF containment disabling availability flags.

---

## Running the Test Suite

```bash
pytest -v
```
All 52 tests execute completely offline in ~2 seconds with zero network calls.
