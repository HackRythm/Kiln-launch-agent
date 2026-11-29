import argparse,json
from pathlib import Path
from kiln.domain.schemas import IntentSpec,Discovery
from kiln.domain.registry import load_registry,load_policy
from kiln.domain.compiler import compile_product
from kiln.agent.providers import configured_provider
from kiln.agent.loop import plan_intent

def main():
    p=argparse.ArgumentParser(); g=p.add_mutually_exclusive_group(required=True); g.add_argument('--spec'); g.add_argument('--intent'); p.add_argument('--discovery',required=True); p.add_argument('--registry',default='data/registry.json'); p.add_argument('--policy',default='data/policy.json'); a=p.parse_args()
    r=load_registry(a.registry); pol=load_policy(a.policy); live=Discovery.model_validate_json(Path(a.discovery).read_text())
    events=[]; provider=None
    if a.spec: result=compile_product(IntentSpec.model_validate_json(Path(a.spec).read_text()),r,pol,live)
    else: provider=configured_provider(); result=plan_intent(a.intent,r,pol,live,provider,events.append)
    print(json.dumps({'mode':'SPEC_NO_AI' if a.spec else 'AI','discovery_source':a.discovery,'events':events,'provider_events':provider.events if provider else [],'result':result.model_dump(mode='json')},indent=2)); return 0 if result.manifest else 2
if __name__=='__main__': raise SystemExit(main())
