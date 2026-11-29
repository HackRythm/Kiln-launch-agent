"""Reproducible deterministic compiler workload; not an LLM or human-effort benchmark."""
import itertools,json,time
from pathlib import Path
from kiln.domain.schemas import IntentSpec,Discovery
from kiln.domain.registry import load_registry,load_policy
from kiln.domain.compiler import compile_product

def main():
    registry=load_registry('data/registry.json'); policy=load_policy('data/policy.json'); live=Discovery.model_validate_json(Path('examples/discovery_fixture.json').read_text()); base=json.loads(Path('examples/hero.json').read_text()); names=sorted(registry.capabilities); counts={'cases':0,'accepted':0,'rejected':0,'oracle_mismatches':0}; start=time.perf_counter()
    # All nonempty subsets, three prices, three margin targets, two exclusion choices.
    for bits in itertools.product((False,True),repeat=len(names)):
        roots={n for n,b in zip(names,bits) if b}
        if not roots: continue
        for price,threshold,excluded in itertools.product((100000,249900,399900),(0,3000,6000),(set(),{'storage'})):
            # independent fixed-point closure oracle
            required=set(roots); prev=None
            while prev!=required:
                prev=set(required); required |= {d for n in required for d in registry.capabilities[n].dependencies}
            cost=sum(registry.capabilities[n].cost_minor for n in required)+policy.other_cost_minor
            expected=not bool(required&excluded) and (price-cost)*10000>=threshold*price
            s=IntentSpec.model_validate(base|{'required_modules':sorted(roots),'excluded_modules':sorted(excluded),'price_minor':price,'min_margin_bps':threshold,'limits':{'storage_gb':10 if 'storage' in required else 0,'team_seats':5 if 'collaboration' in required else 0}})
            result=compile_product(s,registry,policy,live); accepted=result.manifest is not None
            counts['cases']+=1; counts['accepted' if accepted else 'rejected']+=1
            counts['oracle_mismatches']+=int(accepted!=expected or (accepted and (set(result.manifest.resolved_modules)!=required or result.manifest.cost_minor!=cost)))
    counts['elapsed_seconds']=round(time.perf_counter()-start,6); counts['scope']='synthetic registry, exhaustive required subsets × prices × margins × exclusions; offline only'; print(json.dumps(counts,indent=2)); return int(counts['oracle_mismatches']!=0)
if __name__=='__main__': raise SystemExit(main())
