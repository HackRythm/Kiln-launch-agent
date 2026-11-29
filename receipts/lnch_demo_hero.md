# Kiln Launch Receipt

## 1. Launch Overview
- **Launch ID**: `lnch_demo_hero`
- **Product Name**: AI Business Starter (`ai-business-starter`)
- **Final State**: `LIVE`
- **Execution Mode**: Offline Stand-in (In-memory mock / fixture)
- **Intelligence Provider**: hero.json fixture

## 2. Cryptographic Hashes & Approval
- **Plan SHA-256 Hash**: `228c0511bb37f27e16b45a3987c1efd581dc2f0463b17914b4acc30b1bfc1b59`
- **Before Snapshot Hash**: `66b41720ce5ada938c697b6fa7ded68785d71f053cc54a2a2da4060919692cf7`
- **Approved By**: SCRIPTED APPROVAL (demo only). Real approval needs a human at a terminal.
- **Approved At**: `2026-11-29T11:47:13.136870+00:00`
- **Confirmation Method**: `APPROVE 228c0511 (Scripted Demo)`

## 3. Planned Operations & Staged Results
| # | Resource Type | Action | Target | After State | Result |
|---|---------------|--------|--------|-------------|--------|
| 1 | `feature` | `create` | `kiln_ai_business_starter_manifest` | `none` | SUCCESS (Verified Read-Back) |
| 2 | `feature` | `create` | `kiln_ai_business_starter_available` | `{"enabled": false}` | SUCCESS (Verified Read-Back OFF) |
| 3 | `segment` | `create` | `kiln_ai_business_starter_eligible` | `{"account_type": "SMB", "country": "IN", "rollout_pct": 10}` | SUCCESS (Verified Read-Back) |
| 4 | `segment_override` | `enable` | `kiln_ai_business_starter_available` | `none` | SUCCESS (Verified Live Override) |

## 4. Flagsmith Read-Back Verification
| Resource | Verified State | Status |
|----------|----------------|--------|
| Feature Flag: `kiln_ai_business_starter_manifest` | enabled=True, value=`cbee14b8deedc9a4e8c5a0acdda5034642be77c9616498be656310b064b3918e` | Verified |
| Feature Flag: `kiln_ai_business_starter_available` | enabled=True (Active Segment Override) | Verified |
| Segment: `kiln_ai_business_starter_eligible` | country=IN, type=SMB, rollout=10% | Verified |

## 5. Commercial Economics
- **Price**: ₹2,499.00 (249,900 paise) / month
- **COGS (Cost)**: ₹1,000.00 (100,000 paise) / month
- **Contribution Margin**: ₹1,499.00 (149,900 paise) / month
- **Margin**: 59.98% (5998 bps)
- **Minimum Policy Margin**: 30.00% (3000 bps)
- **Financial Status**: **PASS**

## 6. Verification Matrix (400 Synthetic Tenants)
| Cohort | Tested Count | Expected Range | Observed Count | Status |
|--------|--------------|----------------|----------------|--------|
| Eligible IN SMB Prospects | 200 | 8..32 | 20 | PASS |
| Wrong Country Cohort | 100 | 0 | 0 | PASS |
| Wrong Account Type Cohort | 100 | 0 | 0 | PASS |
| **Total / Overall** | **400** | — | **20** | **PASS** |

## 7. Rollback & Undo
- **Undo Status**: None (Offering remains active)

---
> **DISCLOSURE**: All cost figures, tenant identities, and workspace module executions recorded in this receipt are synthetic benchmarks generated for validation purposes. No actual financial charges, customer contracts, or billing transactions were incurred.
