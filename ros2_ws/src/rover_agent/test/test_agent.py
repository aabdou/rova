import pytest

from rover_agent.agent import read_reasoning


@pytest.mark.parametrize(
    "value, expected",
    [("true", True), ("False", False), ("", None)],
)
def test_read_reasoning(monkeypatch, value, expected):
    monkeypatch.setenv("LLM_REASONING", value)
    assert read_reasoning() is expected


def test_read_reasoning_when_missing(monkeypatch):
    monkeypatch.delenv("LLM_REASONING", raising=False)
    assert read_reasoning() is None


def test_read_reasoning_rejects_typos(monkeypatch):
    monkeypatch.setenv("LLM_REASONING", "ture")
    with pytest.raises(ValueError, match="LLM_REASONING"):
        read_reasoning()
