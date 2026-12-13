import logging

from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel

from app import config

log = logging.getLogger(__name__)


class StructuredOutputError(RuntimeError):
    pass


def get_llm(model: str | None = None) -> ChatGoogleGenerativeAI:
    return ChatGoogleGenerativeAI(model=model or config.GEMINI_MODEL)


def structured_call(schema: type[BaseModel], messages: list, primary_attempts: int = 2) -> BaseModel:
    """Call the LLM with a Pydantic schema. Bounded retries: primary model x2, then fallback model x1."""
    plan = [config.GEMINI_MODEL] * primary_attempts + [config.GEMINI_FALLBACK_MODEL]
    last: Exception | None = None
    for i, model in enumerate(plan, start=1):
        try:
            result = get_llm(model).with_structured_output(schema).invoke(messages)
            if isinstance(result, schema):
                return result
            if isinstance(result, dict):
                return schema.model_validate(result)
            raise ValueError("model returned no structured output")
        except Exception as e:  # noqa: BLE001 - we re-raise a typed error after the bounded loop
            last = e
            log.warning("structured_call attempt %d/%d (%s) failed: %s", i, len(plan), model, type(e).__name__)
    raise StructuredOutputError(f"{schema.__name__} failed after {len(plan)} attempts: {type(last).__name__}: {last}")