from kiln.domain.compiler import compile_product
class ReadTools:
    def __init__(self,registry,policy,live): self.registry,self.policy,self.live=registry,policy,live
    def discover(self): return [n for n,c in sorted(self.registry.capabilities.items()) if self.live.flag_ids.get(c.flag)]
    def describe(self,name):
        if name not in self.discover(): return {'error':'Capability unavailable'}
        return self.registry.capabilities[name].model_dump(mode='json')
    def check(self,spec): return compile_product(spec,self.registry,self.policy,self.live)
