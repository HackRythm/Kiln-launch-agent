from typing import Literal
from pydantic import Field, model_validator
from kiln.domain.schemas import Strict, IntentSpec, Id
class Action(Strict):
    tool: Literal['discover','describe_capability','check_candidate','submit_spec','needs_input']
    capability: Id | None = None
    spec: IntentSpec | None = None
    question: str | None = Field(default=None,max_length=500)
    @model_validator(mode='after')
    def args(self):
        expected={'discover':set(),'describe_capability':{'capability'},'check_candidate':{'spec'},'submit_spec':{'spec'},'needs_input':{'question'}}[self.tool]
        actual={k for k in ('capability','spec','question') if getattr(self,k) is not None}
        if actual!=expected or ('question' in actual and not self.question.strip()): raise ValueError('Invalid tool arguments')
        return self
