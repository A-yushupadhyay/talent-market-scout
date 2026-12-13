import pytest

from app import config, nodes, skills
from app.llm import StructuredOutputError


def _no_llm(*args, **kwargs):
    raise StructuredOutputError("real LLM disabled in tests")


@pytest.fixture(autouse=True)
def no_real_calls(monkeypatch):
    monkeypatch.setattr(config, "ADZUNA_APP_ID", "")
    monkeypatch.setattr(config, "ADZUNA_APP_KEY", "")
    monkeypatch.setattr(config, "USE_MOCK_JOBS", False)
    monkeypatch.setenv("GOOGLE_API_KEY", "")
    monkeypatch.setattr(skills, "structured_call", _no_llm)
    monkeypatch.setattr(nodes, "structured_call", _no_llm)