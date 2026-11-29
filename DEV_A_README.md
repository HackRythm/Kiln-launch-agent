# KILN | Intelligence core

**Business intent → constrained composition → approval-ready manifest**

DEV A contribution to Toggle Wars Track 02. Zero additional software/API expenditure is a hard requirement. This is a mergeable contribution, not the whole application.

## Quickstart (PowerShell, repository root)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev-a.txt
python -m pytest tests/test_dev_a.py -q
python -m scripts.benchmark
python -m scripts.plan_dev_a --spec examples/hero.json --discovery examples/discovery_fixture.json
```

The last command is explicitly **offline fixture / no AI**. It cannot launch a real product. For local AI install Ollama (free), run `ollama pull qwen3:4b`, and start Ollama. Then use:

```powershell
python -m scripts.plan_dev_a --intent "Launch AI Business Starter at INR 2499 per month for Indian SMB prospects, 10% rollout, basic chat, document analysis, 10 GB storage, 5 seats, exclude premium model, minimum margin 30%." --discovery examples/discovery_fixture.json
```

Optional Gemini: only use a verified unbilled Google AI Studio project with an available free model. Set `GEMINI_ENABLED=true`, `GEMINI_FREE_ONLY_CONFIRMED=true`, `GEMINI_MODEL` to your verified model ID and `GEMINI_API_KEY` in the local environment. Do not enable billing. If Gemini calls fail, Ollama is the only fallback. Never send real customer data or keys in prompts. No paid services are needed for deterministic tests.

## Evidence

See `evidence/` for actual offline test output, full synthetic compiler sweep, and hero spec output. Python 3.13 was available in the execution environment; Python 3.12 is the intended local version and still needs a smoke test. No actual LLM, live Flagsmith, customer access or manual-effort benchmark was run. The compiler sweep is not a benchmark of LLM accuracy or enterprise outcomes. No 80% savings claim is made.

## Handoff

Read `docs/DEV_A_HANDOFF.md` before integration. Preserve DEV B's CLI, approval and execution files. The real acceptance workflow must use live discovery, exact approval, real Flagsmith writes and SDK verification. Do not treat fixture IDs as real IDs.
