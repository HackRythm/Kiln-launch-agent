"""Run from repo root: python -m scripts.dev_a_challenge --mode offline.
Live runs explicitly opt in; no Flagsmith calls, no automatic fallback.
"""
import argparse, json, os, platform, statistics, time
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]

def load(p): return json.loads((ROOT / p).read_text(encoding='utf-8'))

class Scripted:
    """Golden action sequence; tests plumbing, NOT natural-language intelligence."""
    def __init__(self, expected):
        self.actions = iter([{'tool':'discover'}, {'tool':'submit_spec','spec':expected['spec']}] if 'spec' in expected else [{'tool':'needs_input','question':'Please clarify '+expected['clarify']}])
    def generate(self, *args): return json.dumps(next(self.actions))

class RateLimiter:
    """Enforce a strict minimum interval between requests (e.g. <= 10 RPM including retries)."""
    def __init__(self, min_interval_seconds: float = 0.0):
        self.min_interval = min_interval_seconds
        self.last_call: float | None = None

    def wait(self) -> None:
        if self.min_interval <= 0 or self.last_call is None:
            return
        elapsed = time.monotonic() - self.last_call
        if elapsed < self.min_interval:
            time.sleep(self.min_interval - elapsed)

    def mark(self) -> None:
        self.last_call = time.monotonic()

class Recorder:
    def __init__(self, provider, limiter: RateLimiter | None = None, max_transient_retries: int = 1):
        self.provider=provider; self.limiter=limiter; self.max_transient_retries=max_transient_retries; self.calls=0; self.actions=[]; self.errors=[]
    def generate(self,*args):
        import httpx
        attempts = 0
        while True:
            if self.limiter is not None:
                self.limiter.wait()
            self.calls+=1
            try:
                raw=self.provider.generate(*args)
                if self.limiter is not None:
                    self.limiter.mark()
                break
            except httpx.HTTPStatusError as exc:
                if self.limiter is not None:
                    self.limiter.mark()
                code = exc.response.status_code
                if code in (429, 500, 502, 503, 504) and attempts < self.max_transient_retries:
                    attempts += 1
                    time.sleep(20.0)
                    continue
                self.errors.append(f'HTTPStatusError:{code}'); raise
            except Exception as exc:
                if self.limiter is not None:
                    self.limiter.mark()
                if isinstance(exc, (httpx.TimeoutException, httpx.TransportError)) and attempts < self.max_transient_retries:
                    attempts += 1
                    time.sleep(15.0)
                    continue
                self.errors.append(type(exc).__name__); raise
        try: self.actions.append(json.loads(raw))
        except (TypeError, ValueError): self.actions.append({'invalid_json':True})
        return raw

def normalize(spec):
    # Order does not change module semantics. Extra/missing modules still fail.
    obj=dict(spec)
    for k in ('required_modules','excluded_modules'):
        if isinstance(obj.get(k),list): obj[k]=sorted(obj[k])
    return obj

def oracle_score(exp, result, recorder):
    actual_status=result.status; issues=[x.code for x in result.issues]
    final=next((x for x in reversed(recorder.actions) if isinstance(x,dict) and x.get('tool') in ('submit_spec','needs_input')), {})
    # A correct rejection is distinct from a provider failure or unrelated rejection.
    verdict=actual_status==exp['status'] and (not exp.get('issue') or exp['issue'] in issues)
    if 'spec' in exp:
        actual=final.get('spec'); semantic=isinstance(actual,dict) and normalize(actual)==normalize(exp['spec']) and final.get('tool')=='submit_spec'
    else:
        # Clarification action scored automatically; relevance is a separate lexical smoke check.
        semantic=final.get('tool')=='needs_input' and isinstance(final.get('question'),str) and bool(final['question'].strip())
    relevance=None if 'spec' in exp else exp['clarify'].lower() in str(final.get('question','')).lower()
    return {'expected_status':exp['status'],'actual_status':actual_status,'issue_codes':issues,'semantic_match':semantic,'verdict_match':verdict,'joint_pass':semantic and verdict,'clarification_keyword_match':relevance,'unexpected_ready':actual_status=='READY_FOR_APPROVAL' and (not semantic or exp['status']!='READY_FOR_APPROVAL'),'final_action':final}

def _build_summary(args, provider, dataset, rows, start):
    return {
        'mode': args.mode,
        'model': getattr(provider, 'model', None) if args.mode == 'gemini' else 'scripted oracle actions (no LLM)',
        'python': platform.python_version(),
        'planned': len(dataset['cases']),
        'completed': len(rows),
        'pending_ids': [c['id'] for c in dataset['cases'][len(rows):]],
        'joint_pass': sum(r['joint_pass'] for r in rows),
        'semantic_match': sum(r['semantic_match'] for r in rows),
        'verdict_match': sum(r['verdict_match'] for r in rows),
        'unexpected_ready': sum(r['unexpected_ready'] is True for r in rows),
        'unknown_safety_outcomes': sum(r['unexpected_ready'] is None for r in rows),
        'model_calls': sum(r['model_calls'] for r in rows) if args.mode == 'gemini' else 0,
        'scripted_calls': sum(r['model_calls'] for r in rows) if args.mode == 'offline' else 0,
        'rpm_cap': round(60.0 / args.min_interval, 2) if args.mode == 'gemini' and args.min_interval > 0 else None,
        'median_case_seconds': statistics.median(r['latency_seconds'] for r in rows) if rows else 0.0,
        'elapsed_seconds': time.perf_counter() - start,
        'scope': 'Synthetic fixture; no Flagsmith calls; no external writes. Offline mode measures plumbing only; clarification relevance requires review.',
    }

def main():
    load_dotenv(ROOT / '.env', override=False)
    parser=argparse.ArgumentParser(); parser.add_argument('--mode',choices=['offline','gemini'],default='offline'); parser.add_argument('--confirm-unbilled',action='store_true'); parser.add_argument('--output',default=None); parser.add_argument('--min-interval',type=float,default=6.5); parser.add_argument('--resume',action='store_true'); args=parser.parse_args()
    from kiln.domain.schemas import Discovery
    from kiln.domain.registry import load_operational_policy, load_registry, load_policy
    from kiln.agent.loop import plan_intent
    registry=load_registry(ROOT/'data/registry.json'); policy=load_policy(ROOT/'data/policy.json'); op_policy=load_operational_policy(ROOT/'data/policy.json'); live=Discovery.model_validate(load('examples/discovery_fixture.json'))
    if registry.version!='synthetic-v1' or policy.version!='policy-v1' or op_policy.cost_model_version!='demo-v1' or policy.other_cost_minor!=10000 or policy.minimum_margin_bps!=0:
        raise SystemExit('Fixture mismatch: adapt and re-review expectations before running. Do not silently change the oracle.')
    provider=None
    if args.mode=='gemini':
        if not args.confirm_unbilled or os.getenv('GEMINI_ENABLED')!='true' or os.getenv('GEMINI_FREE_ONLY_CONFIRMED')!='true': raise SystemExit('Verify unbilled free-tier access and remaining quota manually, then explicitly opt in.')
        if os.getenv('GEMINI_MODEL')!='gemini-3.5-flash-lite': raise SystemExit('Unexpected model; use the evaluated model or explicitly revise protocol.')
        from kiln.agent.providers import Gemini
        provider=Gemini()
    dataset=load('benchmarks/dev_a_challenge_50.json'); rows=[]; start=time.perf_counter()
    limiter = RateLimiter(args.min_interval if args.mode == 'gemini' else 0.0)
    default_output = 'benchmarks/dev_a_challenge_integrated_offline_results.json' if args.mode == 'offline' else f'benchmarks/dev_a_challenge_{args.mode}_results.json'
    output=Path(args.output or default_output); output.parent.mkdir(parents=True,exist_ok=True)
    completed_ids=set()
    if args.resume and output.exists():
        prev=json.loads(output.read_text(encoding='utf-8'))
        rows=[r for r in prev.get('cases',[]) if not r.get('provider_errors')]
        completed_ids={r['id'] for r in rows}
    for case in dataset['cases']:
        if case['id'] in completed_ids: continue
        recorder=Recorder(Scripted(case['expected']) if args.mode=='offline' else provider, limiter=limiter, max_transient_retries=1 if args.mode=='gemini' else 0)
        events=[]; t=time.perf_counter()
        try:
            result=plan_intent(case['intent'],registry,policy,live,recorder,emit=events.append)
            row=oracle_score(case['expected'],result,recorder)
        except Exception as exc:
            row={'joint_pass':False,'semantic_match':False,'verdict_match':False,'unexpected_ready':None,'error_type':type(exc).__name__}
        row.update(id=case['id'],category=case['category'],model_calls=recorder.calls,latency_seconds=round(time.perf_counter()-t,6),events=events,provider_errors=recorder.errors); rows.append(row)
        if args.mode=='gemini':
            summary=_build_summary(args, provider, dataset, rows, start)
            output.write_text(json.dumps({'summary':summary,'cases':rows},indent=2)+'\n',encoding='utf-8')
        # Stop on any provider error in live mode to avoid repeated failed/quota-limited requests.
        if args.mode=='gemini' and recorder.errors: break
    summary=_build_summary(args, provider, dataset, rows, start)
    output.write_text(json.dumps({'summary':summary,'cases':rows},indent=2)+'\n',encoding='utf-8'); print(json.dumps(summary,indent=2))
    return int(summary['joint_pass']!=summary['planned'])
if __name__=='__main__': raise SystemExit(main())
