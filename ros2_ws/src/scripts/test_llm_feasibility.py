"""Test the runner with a scripted stand-in for the model, so no Ollama is needed."""

import itertools

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from ollama import ResponseError

import llm_feasibility
from llm_feasibility import MAX_STEPS, run_all, run_mission
from rover_agent import agent
from rover_agent.fake_robot import FakeRobot


class ScriptedModel(GenericFakeChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


_ids = itertools.count()


def call(name, **args):
    return {"name": name, "args": args, "id": str(next(_ids))}


def calls(*tool_calls):
    return AIMessage("", tool_calls=list(tool_calls))


@pytest.fixture
def script(monkeypatch):
    """script(reply, reply, ...) sets what the model will say."""

    def set_replies(*replies):
        model = ScriptedModel(messages=iter(replies))
        monkeypatch.setattr(agent, "make_model", lambda: model)

    return set_replies


def test_records_calls_results_and_report(script):
    script(calls(call("rotate", degrees=90)), AIMessage("Done."))
    robot = FakeRobot()
    record = run_mission("Turn left.", robot)
    assert robot.angle == 90
    assert [(c.name, c.args) for c in record.run.calls] == [("rotate", {"degrees": 90})]
    assert record.run.calls[0].result["measured_degrees"] == 90
    assert record.run.report == "Done."
    assert len(record.step_seconds) == 2
    assert record.invalid_calls == 0


def test_counts_invalid_calls_and_lets_the_model_recover(script):
    script(
        calls(call("drive", meters=3)),  # too far
        calls(call("fly", height=1)),  # no such tool
        calls(call("get_state", side="left")),  # takes no arguments
        calls(call("drive", meters=1)),
        AIMessage("Done."),
    )
    robot = FakeRobot()
    record = run_mission("Drive.", robot)
    assert record.invalid_calls == 3
    assert record.run.calls[0].result == {}  # rejected
    assert robot.x == 1
    assert record.run.report == "Done."


def test_several_moves_in_one_reply_run_in_order(script):
    moves = [call("drive", meters=1), call("rotate", degrees=90), call("drive", meters=1)]
    script(calls(*moves), AIMessage("Done."))
    robot = FakeRobot()
    run_mission("Drive an L shape.", robot)
    assert (robot.x, robot.y) == pytest.approx((1, 1))


def test_stops_a_model_that_never_finishes(script):
    script(*(calls(call("get_state")) for _ in range(100)))
    record = run_mission("Look.", FakeRobot())
    assert len(record.step_seconds) == MAX_STEPS
    assert record.run.report == ""


def test_bugs_in_our_code_are_not_hidden(script):
    class BrokenRobot(FakeRobot):
        def drive(self, meters):
            raise RuntimeError("bug")

    script(calls(call("drive", meters=1)), AIMessage("Done."))
    with pytest.raises(RuntimeError, match="bug"):
        run_mission("Drive.", BrokenRobot())


def test_shows_the_thinking_behind_a_blank_reply(script, capsys):
    blank = AIMessage("", additional_kwargs={"reasoning_content": "I should report."})
    script(blank, AIMessage(""))
    record = run_mission("Look.", FakeRobot())
    assert record.run.report == ""
    assert "I should report." in capsys.readouterr().out


def test_asks_again_after_a_blank_reply(script):
    script(calls(call("drive", meters=0.5)), AIMessage(""), AIMessage("I'm at (0.5, 0)."))
    robot = FakeRobot()
    record = run_mission("Drive, then report.", robot)
    assert record.run.report == "I'm at (0.5, 0)."
    assert robot.x == 0.5  # asking again did not repeat the move
    assert len(record.step_seconds) == 3


def test_asks_again_only_once(script):
    script(AIMessage(""), AIMessage(" "), AIMessage("Too late."))
    record = run_mission("Look.", FakeRobot())
    assert record.run.report.strip() == ""
    assert len(record.step_seconds) == 2


class FailingModel(ScriptedModel):
    error: str

    def _generate(self, *args, **kwargs):
        raise ResponseError(self.error, 500)

    _stream = _generate


def use_failing_model(monkeypatch, error):
    model = FailingModel(messages=iter([]), error=error)
    monkeypatch.setattr(agent, "make_model", lambda: model)


def test_a_call_ollama_cannot_read_counts_against_the_model(monkeypatch):
    use_failing_model(monkeypatch, "error parsing tool call: raw='{meters:'")
    record = run_mission("Drive.", FakeRobot())
    assert record.invalid_calls == 1
    assert record.run.report == ""


def test_ollama_failures_stop_the_test(monkeypatch):
    use_failing_model(monkeypatch, "model runner has unexpectedly stopped")
    with pytest.raises(ResponseError, match="unexpectedly stopped"):
        run_mission("Drive.", FakeRobot())


def test_run_all_adds_a_row_to_the_results(monkeypatch, tmp_path, capsys):
    """A model that always turns left passes only the 'turn left' mission."""

    def always_left():
        replies = iter([calls(call("rotate", degrees=90)), AIMessage("Done.")])
        return ScriptedModel(messages=replies)

    results = tmp_path / "results.md"
    monkeypatch.setattr(agent, "make_model", always_left)
    monkeypatch.setattr(
        llm_feasibility, "make_model", lambda: ScriptedModel(messages=iter(["hi"]))
    )
    monkeypatch.setattr(llm_feasibility, "RESULTS_FILE", results)
    monkeypatch.setenv("LLM_MODEL", "lefty")
    monkeypatch.setenv("LLM_REASONING", "")
    run_all(runs=2)
    run_all(runs=1)
    rows = results.read_text().splitlines()
    assert len(rows) == 4  # two header lines, two results
    assert "| lefty | not set | 2 of 16 (12%) | 0 | 2.0 |" in rows[2]
    assert "1 of 8" in rows[3]
    assert "turn left      2 of 2" in capsys.readouterr().out
