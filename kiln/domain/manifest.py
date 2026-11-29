import hashlib, json
from pydantic import BaseModel

def canonical(value):
    if isinstance(value, BaseModel): value=value.model_dump(mode='json')
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode('utf-8')
def digest(value): return hashlib.sha256(canonical(value)).hexdigest()
