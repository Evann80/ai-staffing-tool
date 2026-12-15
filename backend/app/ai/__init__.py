"""Public proposal functions used by the synchronous API routes."""

from app.ai.concessions import advise
from app.ai.drafts import analyze, answer_draft, plan_change
from app.ai.options import recommend

__all__ = ["advise", "analyze", "answer_draft", "plan_change", "recommend"]
