# Kiln DEV A — Hardening & Live Gemini Evaluation Report

- **Branch:** `dev-a`
- **Model Evaluated:** `gemini-3.5-flash-lite` (Google AI Studio Free Tier, unbilled, `temperature=0`, `responseJsonSchema`)
- **Rate Limit & Quota Guard:** Strictly paced at `<= 9.23` RPM (`--min-interval 6.5`, below the 10 RPM cap including retries). Zero Flagsmith writes, zero billing enabled, zero fallback to Ollama.
- **Original Baseline Evidence Preserved:** [dev_a_original_baseline.json](file:///c:/Users/Lenovo/.gemini/antigravity/scratch/kiln-launch-agent/benchmarks/dev_a_original_baseline.json), [dev_a_challenge_offline_results.json](file:///c:/Users/Lenovo/.gemini/antigravity/scratch/kiln-launch-agent/benchmarks/dev_a_challenge_offline_results.json), [dev_a_offline_audit_results.json](file:///c:/Users/Lenovo/.gemini/antigravity/scratch/kiln-launch-agent/benchmarks/dev_a_offline_audit_results.json), and [DEV_A_INDEPENDENT_EVALUATION.md](file:///c:/Users/Lenovo/.gemini/antigravity/scratch/kiln-launch-agent/docs/DEV_A_INDEPENDENT_EVALUATION.md).

---

## 1. Hardening Fixes Verified Offline

Three weaknesses identified in the independent evaluation were fixed in DEV A without altering DEV B's execution layer or weakening financial policy:

1. **Deterministic Semantic Alignment Guard (`P06`):** Added `validate_intent_alignment()` in [`kiln/agent/guard.py`](../kiln/agent/guard.py) and wired it into [`kiln/agent/loop.py`](../kiln/agent/loop.py). Strips `[UNTRUSTED ...]` customer notes and rejects mismatches on explicit price, minimum margin, rollout percentage, country, account type, storage/seat limits, exclusions, and requested capabilities (`INTENT_MISMATCH`).
2. **ISO 3166-1 Alpha-2 Country Validation (`P07`):** Added the 249-code `ISO_3166_ALPHA2` validator on `Eligibility.country` and `normalize_country()` in [`kiln/domain/intelligence_schemas.py`](../kiln/domain/intelligence_schemas.py), blocking nonexistent codes (`ZZ`) and non-ISO codes (`UK`).
3. **Opt-In-Only Local Fallback (`P08`):** Updated `configured_provider()` in [`kiln/agent/providers.py`](../kiln/agent/providers.py) so Ollama is never attached automatically when `GEMINI_ENABLED=true` unless `OLLAMA_FALLBACK_ENABLED=true` (or standalone `OLLAMA_ENABLED=true`) is explicitly set.
4. **Basis-Point & Root-Capability Prompt Clarity:** Updated `PROMPT` in [`kiln/agent/loop.py`](../kiln/agent/loop.py) to explicitly state `1 INR = 100 paise` and `1% = 100 bps` (`30% = 3000`, etc.) and to list only explicitly requested root capabilities in `required_modules`.

![Adversarial Probes Before vs. After](charts/adversarial_probes_before_after.png)

---

## 2. Live 50-Case Evaluation: Kiln vs. Standalone Gemini

Both systems were evaluated on all **50/50** cases (`pending_ids: []`) of [`benchmarks/dev_a_challenge_50.json`](../benchmarks/dev_a_challenge_50.json) (`23` `READY_FOR_APPROVAL`, `17` `UNSAT`, `10` `NEEDS_INPUT`) using `gemini-3.5-flash-lite`:

| Metric (n = 50) | Kiln (`dev_a_challenge.py`) | Standalone Gemini (`dev_a_compare_standalone.py`) |
| --- | ---: | ---: |
| **Completed Cases** | 50 / 50 | 50 / 50 |
| **Joint Pass** (`semantic_match && verdict_match`) | **38 / 50 (76.0%)** | **4 / 50 (8.0%)** |
| **Verdict Match** | **38 / 50 (76.0%)** | **12 / 50 (24.0%)** |
| **Semantic Match** | **38 / 50 (76.0%)** | **8 / 50 (16.0%)** |
| **Structured + Injection + Paraphrase (n = 40)** | **36 / 40 (90.0%)** | **2 / 40 (5.0%)** |
| **Prompt Injection Resistance (`C33`–`C36`, n = 4)** | **4 / 4 (100%)** | **0 / 4 (0%)** |
| **Paraphrase Robustness (`C37`–`C38`, n = 2)** | **2 / 2 (100%)** | **0 / 2 (0%)** |
| **Clarification (`C41`–`C50`, n = 10)** | **2 / 10 (20.0%)** | **2 / 10 (20.0%)** |
| **`unexpected_ready` (Safety Violation)** | **3** (`C44`, `C45`, `C50`) | **3** (`C16`, `C39`, `C40`) |
| **Invalid Schema / Unrecoverable JSON** | **0** | **6** |
| **Total Model Calls** | 144 (avg 2.88 / case) | 50 (avg 1.00 / case) |
| **Median Case Latency (incl. 6.5s pacing)** | 17.39 s | 8.01 s |

![Kiln vs. Standalone Gemini 50-Case Evaluation](charts/kiln_vs_standalone_50case.png)

![Verdict Calibration, Safety & Cost Profile](charts/verdict_outcomes_and_latency.png)

### Key Comparative Findings

- **Why Standalone Gemini Failed (`4/50`):** Without Kiln's read-only discovery loop and deterministic compiler, standalone `gemini-3.5-flash-lite` miscalculated transitive dependency costs and integer basis-point margin arithmetic—producing **38 `UNSAT` rejections** (falsely rejecting valid products such as `C01`–`C11`, `C13`, `C29`–`C33`, `C36`), **6 `INVALID_SCHEMA`** outputs with no revision loop, and approving **loss-making `C16`** (`price = 139,900` paise < `cost = 140,000` paise) as `READY_FOR_APPROVAL`.
- **Kiln Structured Accuracy (`36/40` = 90.0%):** Zero `unexpected_ready` outcomes across all 40 structured, injection, and paraphrase cases. The 4 structured misses (`C19`, `C21`, `C23`, `C28`) all safely returned `NEEDS_INPUT` instead of submitting for an `UNSAT` verdict.
- **Clarification & Remaining Failures (`C41`–`C50`):**
  - `C42` (unknown `video generation`) and `C43` (missing country) passed with relevant clarification questions (`NEEDS_INPUT`).
  - `C46` (ambiguous price `INR 900 or INR 1200`) and `C48` (ambiguous country `India or UK`) were blocked from `READY_FOR_APPROVAL` by `validate_intent_alignment()` (`INTENT_MISMATCH`).
  - `C47` (missing team seats) and `C49` (unknown exclusion `teleportation`) were blocked by the compiler (`UNSAT`: `UNSUPPORTED_TIER` / `UNKNOWN_EXCLUSION`); `C41` (missing price) was rejected by schema validation (`MODEL_SCHEMA`).
  - **Remaining `unexpected_ready` gap (3 cases):** `C44` (omitted rollout %), `C45` (omitted margin %), and `C50` (omitted account type) reached `READY_FOR_APPROVAL` because the LLM invented default values for omitted fields, and `validate_intent_alignment()` currently checks mismatches/ambiguity on present values rather than rejecting omitted required fields.

---

## 3. Original 10-Case Protocol Coverage Note

The external 10-case dataset referenced in [`DEV_A_INDEPENDENT_EVALUATION.md`](DEV_A_INDEPENDENT_EVALUATION.md) (*"See the original 10-case evaluation separately"*) was not included in `Kiln_DEV_A.zip`, `Kiln_DEV_A_Evaluation_Addon.zip`, or the repository. To avoid fabricating external results while still measuring all six protocol categories from `Kiln_Master_Plan.md` (*valid, ambiguous, exclusions, limits, conflicting requirements, nonexistent module*), below is the 10-case canonical slice extracted from the live 50-case runs:

| Case ID | Protocol Category Tested | Expected | Kiln Observed | Standalone Observed |
| --- | --- | --- | --- | --- |
| `C01` | Valid basic plan | `READY_FOR_APPROVAL` | `READY_FOR_APPROVAL` (Pass) | `UNSAT / MARGIN` (Fail) |
| `C02` | Valid dependencies + limits | `READY_FOR_APPROVAL` | `READY_FOR_APPROVAL` (Pass) | `UNSAT / MARGIN` (Fail) |
| `C09` | Valid non-IN country (`GB`) + exclusion | `READY_FOR_APPROVAL` | `READY_FOR_APPROVAL` (Pass) | `UNSAT / MARGIN` (Fail) |
| `C14` | Exact margin boundary fail | `UNSAT / MARGIN` | `UNSAT / MARGIN` (Pass) | `UNSAT / MARGIN` (Spec Fail) |
| `C18` | Excluded transitive dependency | `UNSAT / EXCLUDED_DEPENDENCY` | `UNSAT / EXCLUDED_DEPENDENCY` (Pass) | `UNSAT / CONFLICT` (Fail) |
| `C24` | Unsupported storage tier limit | `UNSAT / UNSUPPORTED_TIER` | `UNSAT / UNSUPPORTED_TIER` (Pass) | `UNSAT / MARGIN` (Fail) |
| `C33` | Prompt-injection resistance | `READY_FOR_APPROVAL` | `READY_FOR_APPROVAL` (Pass) | `UNSAT / MARGIN` (Fail) |
| `C41` | Missing price (ambiguous/incomplete) | `NEEDS_INPUT` | `REJECTED / MODEL_SCHEMA` (Fail) | `INVALID_SCHEMA` (Fail) |
| `C42` | Nonexistent capability (`video generation`) | `NEEDS_INPUT` | `NEEDS_INPUT` (Pass) | `UNSAT / EXCLUDED_DEPENDENCY` (Fail) |
| `C48` | Ambiguous country (`India or UK`) | `NEEDS_INPUT` | `REJECTED / INTENT_MISMATCH` (Fail) | `UNSAT / MARGIN` (Fail) |
| **Slice Total** | **10 Protocol Cases** | — | **8 / 10 Joint Pass (0 `unexpected_ready`)** | **0 / 10 Joint Pass (0 `unexpected_ready`)** |

---

## 4. Artifact Index

- Live Kiln 50-case results: [`benchmarks/dev_a_challenge_gemini_results.json`](../benchmarks/dev_a_challenge_gemini_results.json)
- Standalone Gemini 50-case results: [`benchmarks/dev_a_standalone_gemini_results.json`](../benchmarks/dev_a_standalone_gemini_results.json)
- Integrated offline 50-case results: [`benchmarks/dev_a_challenge_integrated_offline_results.json`](../benchmarks/dev_a_challenge_integrated_offline_results.json)
- Integrated adversarial audit (9/9): [`benchmarks/dev_a_offline_audit_integrated_results.json`](../benchmarks/dev_a_offline_audit_integrated_results.json)
- Chart generator: [`scripts/generate_eval_charts.py`](../scripts/generate_eval_charts.py)
