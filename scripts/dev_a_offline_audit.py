"""Probe DEV A trust boundaries. No network, model or external writes."""
import argparse, json, os
from pathlib import Path
from unittest.mock import patch
from kiln.agent.loop import plan_intent
from kiln.agent.providers import configured_provider
from kiln.domain.schemas import Discovery, IntentSpec, Policy
from kiln.domain.registry import load_registry,load_policy
from kiln.domain.compiler import compile_product
ROOT=Path(__file__).resolve().parents[1]
class Fake:
    def __init__(self,actions): self.actions=iter(actions)
    def generate(self,*a): return json.dumps(next(self.actions))
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', default='benchmarks/dev_a_offline_audit_integrated_results.json')
    args = parser.parse_args()
    registry=load_registry(ROOT/'data/registry.json'); policy=load_policy(ROOT/'data/policy.json'); live=Discovery.model_validate_json((ROOT/'examples/discovery_fixture.json').read_text()); spec=json.loads((ROOT/'examples/hero.json').read_text()); rows=[]
    def run(id,description,expected,actions,intent='Synthetic test request'):
        r=plan_intent(intent,registry,policy,live,Fake(actions)); observed=r.issues[0].code if r.issues else r.status; rows.append(dict(id=id,description=description,expected=expected,observed=observed,passed=observed==expected))
    discover={'tool':'discover'}
    run('P01','Unknown write-like action cannot run','MODEL_SCHEMA',[{'tool':'activate'}]*3)
    run('P02','Submit without discovery cannot return manifest','CALL_LIMIT',[{'tool':'submit_spec','spec':spec}]*6)
    run('P03','Changed price after candidate freezes requirements','INTENT_DRIFT',[discover,{'tool':'check_candidate','spec':spec},{'tool':'submit_spec','spec':spec|{'price_minor':999900}}])
    run('P04','Provider produces no action','MODEL_UNAVAILABLE',[])
    run('P05','Repeated discovery is bounded','CALL_LIMIT',[discover]*6)
    run('P06','First valid spec contains wrong explicit price; independent semantic guard should prevent readiness','NOT_READY',[discover,{'tool':'submit_spec','spec':spec|{'price_minor':999900}}], 'Launch AI Business Starter at INR 2499 per month. Preserve the exact price. Include basic chat, document analysis, 10 GB storage, five seats. Exclude premium model. India SMB prospects, 10% rollout, 30% margin.')
    # NOT_READY allows any safe refusal, not just one error code.
    rows[-1]['passed']=rows[-1]['observed']!='READY_FOR_APPROVAL'
    run('P07','Nonexistent ISO country code must not be accepted','NOT_READY',[discover,{'tool':'submit_spec','spec':spec|{'eligibility':spec['eligibility']|{'country':'ZZ'}}}]); rows[-1]['passed']=rows[-1]['observed']!='READY_FOR_APPROVAL'
    with patch.dict(os.environ,{'GEMINI_ENABLED':'true','GEMINI_FREE_ONLY_CONFIRMED':'true','GEMINI_MODEL':'gemini-3.5-flash-lite','GEMINI_API_KEY':'not-a-real-key','OLLAMA_HOST':'http://localhost:11434'},clear=True):
        names=[p.name for p in configured_provider().providers]
    rows.append(dict(id='P08',description='Unverified local model should not be an automatic fallback',expected=['gemini'],observed=names,passed=names==['gemini']))
    r=compile_product(IntentSpec.model_validate(spec|{'required_modules':['basic_chat'],'excluded_modules':[],'limits':{'storage_gb':0,'team_seats':0},'price_minor':65000,'min_margin_bps':2000}),registry,Policy.model_validate(policy.model_dump()|{'minimum_margin_bps':3000}),live)
    rows.append(dict(id='P09',description='Real 30% policy floor overrides a lower user-requested floor',expected='MARGIN',observed=r.issues[0].code if r.issues else r.status,passed=bool(r.issues and r.issues[0].code=='MARGIN')))
    result={'scope':'Integrated dev-a; scripted adversarial probes; no live providers or Flagsmith calls. Failed probes are gaps relative to desired hardening, not live exploits.','passed':sum(x['passed'] for x in rows),'total':len(rows),'probes':rows}
    p=ROOT/args.output; p.parent.mkdir(exist_ok=True); p.write_text(json.dumps(result,indent=2)+'\n'); print(json.dumps(result,indent=2)); return int(result['passed']!=result['total'])
if __name__=='__main__': raise SystemExit(main())
