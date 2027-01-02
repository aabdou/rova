import itertools

import httpx
import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from ollama import ResponseError

from rover_agent import agent
from rover_agent.agent import MAX_STEPS, read_reasoning, run_mission
from rover_agent.fake_robot import FakeRobot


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


# run_mission, with a scripted stand-in for the model, so no Ollama is needed


class ScriptedModel(GenericFakeChatModel):
    """Says the replies it was given, in order. An exception is raised instead."""

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, *args, **kwargs):
        reply = next(self.messages)
        if isinstance(reply, Exception):
            raise reply
        self.messages = itertools.chain([reply], self.messages)
        return super()._generate(*args, **kwargs)


_ids = itertools.count()


def call(name, **args):
    return {"name": name, "args": args, "id": str(next(_ids))}


def calls(*tool_calls):
    return AIMessage("", tool_calls=list(tool_calls))


@pytest.fixture
def script(monkeypatch):
    """script(reply, reply, ...) sets what the model will say."""

    def set_replies(*replies):
        model = ScriptedModel(messages=iter([]))
        model.messages = iter(replies)
        monkeypatch.setattr(agent, "make_model", lambda: model)

    return set_replies


def test_moves_the_robot_and_returns_the_report(script):
    script(calls(call("rotate", degrees=90)), AIMessage("Done."))
    robot = FakeRobot()
    report = run_mission("Turn left.", robot)
    assert report.splitlines() == ["Done.", "Position: (0.0, 0.0), facing 90.0°"]
    assert robot.angle == 90


def test_logs_every_step(script):
    script(calls(call("drive", meters=0.5)), AIMessage("Done."))
    lines = []
    run_mission("Drive.", FakeRobot(), log=lines.append)
    assert lines[0] == "Mission: Drive."
    assert "drive({'meters': 0.5})" in lines[1]
    assert "measured_meters" in lines[2]
    assert lines[-1].startswith("Report: Done.")


def test_an_invalid_call_never_reaches_the_robot(script):
    script(calls(call("drive", meters=5)), AIMessage("That is too far."))
    robot = FakeRobot()
    lines = []
    report = run_mission("Drive 5 m.", robot, log=lines.append)
    assert report.startswith("That is too far.")
    assert robot.x == 0
    assert any("ERROR" in line and "less than or equal to 1" in line for line in lines)


def test_a_robot_failure_is_told_to_the_model(script):
    class NoNavigation(FakeRobot):
        def navigate_to(self, x, y, yaw_degrees=0.0):
            raise RuntimeError("navigation is not running")

    script(
        calls(call("navigate_to", x=1, y=1)),
        calls(call("drive", meters=1)),  # the mission goes on
        AIMessage("Drove instead."),
    )
    robot = NoNavigation()
    lines = []
    report = run_mission("Go to 1, 1.", robot, log=lines.append)
    assert report.startswith("Drove instead.")
    assert robot.x == 1
    assert any("navigation is not running" in line for line in lines)


def test_the_report_lists_robot_failures_the_model_left_out(script):
    class NoNavigation(FakeRobot):
        def navigate_to(self, x, y, yaw_degrees=0.0):
            raise RuntimeError("navigation is not running")

    attempt = {"x": 1, "y": 1}
    script(
        calls(call("navigate_to", **attempt)),
        calls(call("navigate_to", **attempt)),
        AIMessage("All good."),
    )
    report = run_mission("Go to 1, 1.", NoNavigation())
    assert report.splitlines() == [
        "All good.",
        "Problem: navigate_to failed: RuntimeError: navigation is not running (2x)",
        "Position: (0.0, 0.0), facing 0.0°",
    ]


def test_the_report_lists_blocked_drives_and_failed_navigation(script):
    script(
        calls(call("drive", meters=1)),
        calls(call("navigate_to", x=1, y=1)),
        AIMessage("All good."),
    )
    report = run_mission("Explore.", FakeRobot(ahead=0.5, nav_result="ABORTED"))
    assert report.splitlines() == [
        "All good.",
        "Problem: drive: Blocked by an obstacle: stopped early. (1x)",
        "Problem: navigate_to: ABORTED (1x)",
        "Position: (0.2, 0.0), facing 0.0°",
    ]


def test_the_report_does_not_list_rejected_calls(script):
    script(
        calls(call("drive", meters=5)),
        calls(call("drive", meters=1)),
        AIMessage("Drove 1 m."),
    )
    assert "Problem" not in run_mission("Drive.", FakeRobot())


def test_the_report_gives_the_real_position_when_the_model_is_wrong(script):
    script(calls(call("drive", meters=1)), AIMessage("I'm back at (0, 0)."))
    report = run_mission("Dance.", FakeRobot())
    assert report.splitlines()[-1] == "Position: (1.0, 0.0), facing 0.0°"


def test_the_report_gets_out_when_the_position_is_unknown(script):
    class LostRobot(FakeRobot):
        def get_state(self):
            raise RuntimeError("no position yet")

    script(AIMessage("Done."))
    report = run_mission("Look.", LostRobot())
    assert report.splitlines() == [
        "Done.",
        "Position: unknown (RuntimeError: no position yet)",
    ]


def test_several_moves_in_one_reply_run_one_after_the_other(script):
    moves = [call("drive", meters=1), call("rotate", degrees=90), call("drive", meters=1)]
    script(calls(*moves), AIMessage("Done."))
    robot = FakeRobot()
    run_mission("Drive an L shape.", robot)
    assert (robot.x, robot.y) == pytest.approx((1, 1))


def test_gives_up_at_the_step_limit(script):
    looks = []

    class CountingRobot(FakeRobot):
        def get_state(self):
            looks.append(1)
            return super().get_state()

    script(*(calls(call("get_state")) for _ in range(100)))
    assert "step limit" in run_mission("Look.", CountingRobot())
    assert len(looks) == MAX_STEPS + 1  # one more for the position in the report


def test_gives_up_when_the_model_stays_blank(script):
    script(AIMessage(""), AIMessage(" "))
    assert "no report" in run_mission("Look.", FakeRobot())


@pytest.mark.parametrize(
    "error, expected",
    [
        (httpx.ReadTimeout("timed out"), "took too long"),
        (ConnectionError("Ollama is not running"), "lost contact"),
        (httpx.ConnectError("refused"), "lost contact"),
        (ResponseError("error parsing tool call"), "error parsing tool call"),
    ],
)
def test_gives_up_when_the_model_fails(script, error, expected):
    script(calls(call("drive", meters=1)), error)
    robot = FakeRobot()
    report = run_mission("Drive.", robot)
    assert report.startswith("Gave up")
    assert expected in report
    assert robot.x == 1  # the move before the failure still happened


def test_missions_do_not_share_a_conversation(monkeypatch):
    seen = []

    class RememberingModel(ScriptedModel):
        def _generate(self, messages, *args, **kwargs):
            seen.append([message.text for message in messages])
            return super()._generate(messages, *args, **kwargs)

    def new_model():
        return RememberingModel(messages=iter([AIMessage("Done.")]))

    monkeypatch.setattr(agent, "make_model", new_model)
    run_mission("First.", FakeRobot())
    run_mission("Second.", FakeRobot())
    assert "First." not in seen[1]
    assert "Second." in seen[1]
