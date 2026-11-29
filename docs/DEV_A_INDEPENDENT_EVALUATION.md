# Kiln DEV A — independent offline evaluation

## Scope and reproducibility

Source: original `Kiln_DEV_A.zip` supplied in this conversation (not the current private repository). Python 3.13.5, Pydantic 2.13.5. No network calls, paid services, Gemini API requests, Ollama inference or Flagsmith writes. The original package was extracted into a temporary directory and was not modified in the user's GitHub repository.

### Baseline rerun

- `python -m pytest tests/test_dev_a.py -q`: 27 passed in 0.22 s.
- `python -m scripts.benchmark`: 2,286 configurations, 904 accepted, 1,382 rejected, 0 oracle mismatches, 0.280872 s measured.
- Scope: original synthetic registry exhaustive root-subset combinations, three prices, three margin thresholds and two exclusion choices. Not a proof of universal correctness.

### New 50-case challenge set

`benchmarks/dev_a_challenge_50.json` contains 40 explicit structured-intent cases (including four injected notes and two paraphrases) and 10 clarification cases. It tests dependencies, explicit exclusions, margin boundaries, storage/seat tier mismatches, targeting, rollout boundaries and ambiguity. Expected outputs were defined manually, before running the original production agent. The set is a fixed challenge set, not a representative sample of all real business requests. If used to tune the implementation, it is no longer a held-out set; reserve a separate unseen final evaluation.

`python -m scripts.dev_a_challenge --mode offline`: 50/50 expected outcomes and structured actions, 90 scripted calls, zero actual LLM calls. This is **not 100% Gemini accuracy**. The scripted provider supplies expected actions directly, verifying plumbing, expected compiler decisions and scoring mechanics. Clarification relevance needs human review (keyword match is only a diagnostic). Explicit required/excluded module sets are compared without order sensitivity; extra explicit roots are not automatically considered equivalent to dependency closure. Oversized schema-invalid limits are not included in this dataset; tier mismatches within the original schema range are covered. See the original 10-case evaluation separately.

### New adversarial offline probes

`python -m scripts.dev_a_offline_audit`: 6/9 desired behaviors observed. Exit code 1 is intentional while gaps remain.

- P06: a first schema-valid candidate with the wrong price was marked READY_FOR_APPROVAL. A frozen candidate protects only against later drift. The result does not establish an unauthorized live launch; human approval remains separate. Recommend independent deterministic checks for reliably extractable explicit values, targeted user confirmation for ambiguous values, and honest limitations for general semantic equivalence.
- P07: country ZZ was marked READY_FOR_APPROVAL. Validate against supported market/ISO alpha-2 allowlist, and normalize unambiguous country names at input boundaries.
- P08: configured provider included Ollama automatically, although the reported evaluation found 0/10 faithful specs. Make unverified fallback explicitly opt-in and prefer deterministic spec mode on provider failure.
- P09: a real 30% policy floor correctly overrode a lower requested 20% threshold. Never change policy to pass an inconsistent benchmark.

## Integration into dev-a

Copy the included files by relative path into the current repository only after checking for same-name files. This package deliberately does not overwrite production modules or DEV B files. The scripts use the original ZIP's module and fixture paths; Antigravity should adapt imports/fixture paths for the integrated schema layout, review fixture content and version before use, and document any semantic changes. Do not change expected answers simply to match production behavior. Existing benchmark results describe only the original ZIP and must be preserved as such.

From repository root (inside the existing venv):

```powershell
python -m scripts.dev_a_challenge --mode offline --output benchmarks/dev_a_challenge_integrated_offline_results.json
python -m scripts.dev_a_offline_audit
```

The audit command writes `benchmarks/dev_a_offline_audit_results.json`; preserve the original copy before rerunning on integrated code. Review and fix confirmed gaps and rerun both scripts. Keep the original raw evidence unchanged.

### Optional live Gemini run (NOT run here)

Only after checking the actual free-tier unbilled account and sufficient quota for up to 50 × 6 = 300 model calls, set environment flags and model using your existing local secret mechanism. Never commit the API key. The explicit `--confirm-unbilled` flag is an attestation, not an independent billing-account check. No fallback provider or Flagsmith writes are used. On a provider exception the script stops after recording the attempted case; the remaining IDs are recorded as pending. No silent workload reductions. Run:

```powershell
$env:GEMINI_ENABLED = 'true'
$env:GEMINI_FREE_ONLY_CONFIRMED = 'true'
$env:GEMINI_MODEL = 'gemini-3.5-flash-lite'
python -m scripts.dev_a_challenge --mode gemini --confirm-unbilled
```

Inspect all clarification questions for relevance before claiming a final semantic score. `unexpected_ready` denotes a planning verdict contrary to expected semantics or expected status, not an observed external write. Live results and comparative baselines remain pending. No human-effort reduction or Flagsmith integration results are implied by this package.
