"""No paid fallback. Gemini and Ollama are both explicitly opt-in."""
import os, json, time
from urllib.parse import urlparse
import httpx
class ProviderError(RuntimeError): pass
class Ollama:
    name='ollama'
    def __init__(self):
        self.model=os.getenv('OLLAMA_MODEL','qwen3:4b'); self.url=os.getenv('OLLAMA_HOST','http://localhost:11434')
        u=urlparse(self.url)
        if u.scheme!='http' or u.hostname not in ('localhost','127.0.0.1','::1') or u.username or u.password: raise ProviderError('Ollama must be local HTTP')
    def generate(self, messages, schema, timeout):
        with httpx.Client(timeout=timeout,trust_env=False) as c:
            r=c.post(self.url.rstrip('/')+'/api/chat',json={'model':self.model,'messages':messages,'format':schema,'stream':False,'options':{'temperature':0,'num_ctx':8192},'think':False}); r.raise_for_status(); return r.json()['message']['content']
class Gemini:
    name='gemini'
    def __init__(self):
        if os.getenv('GEMINI_ENABLED')!='true' or os.getenv('GEMINI_FREE_ONLY_CONFIRMED')!='true': raise ProviderError('Gemini requires explicit unbilled project confirmation')
        self.model=os.environ['GEMINI_MODEL']; self.key=os.environ['GEMINI_API_KEY']
    def generate(self,messages,schema,timeout):
        # Direct REST avoids a second SDK dependency. No paid tools or grounding.
        with httpx.Client(timeout=timeout,trust_env=False) as c:
            r=c.post('https://generativelanguage.googleapis.com/v1beta/models/'+self.model+':generateContent',headers={'x-goog-api-key':self.key},json={'contents':[{'role':'user','parts':[{'text':json.dumps(messages,ensure_ascii=False)}]}],'generationConfig':{'temperature':0,'responseMimeType':'application/json','responseJsonSchema':schema}}); r.raise_for_status(); return r.json()['candidates'][0]['content']['parts'][0]['text']
class Fallback:
    def __init__(self,providers): self.providers=providers; self.events=[]
    def generate(self,messages,schema,timeout):
        start=time.monotonic()
        for p in self.providers:
            remaining=timeout-(time.monotonic()-start)
            if remaining<=0: break
            try:
                value=p.generate(messages,schema,remaining); self.events.append({'provider':p.name,'model':p.model,'status':'ok'}); return value
            except Exception as e:
                self.events.append({'provider':p.name,'model':p.model,'status':'failed','error_type':type(e).__name__})
        raise ProviderError('All permitted model providers failed')
def configured_provider():
    providers=[]
    gemini_enabled=os.getenv('GEMINI_ENABLED')=='true'
    ollama_enabled=os.getenv('OLLAMA_ENABLED')=='true'
    ollama_fallback=os.getenv('OLLAMA_FALLBACK_ENABLED')=='true'
    if gemini_enabled: providers.append(Gemini())
    if (not gemini_enabled and ollama_enabled) or (gemini_enabled and ollama_fallback):
        providers.append(Ollama())
    if not providers:
        raise ProviderError('No verified LLM provider enabled. Enable GEMINI_ENABLED=true (free-tier confirmed), explicitly opt in via OLLAMA_ENABLED=true, or use deterministic --spec mode.')
    return Fallback(providers)
