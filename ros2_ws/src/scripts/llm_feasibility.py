"""Test how well a model controls the fake robot.

    python llm_feasibility.py                      all missions, 3 times each
    python llm_feasibility.py --runs 1             all missions, once each
    python llm_feasibility.py "Turn around."       one mission of your own, no scoring

The model comes from LLM_BASE_URL, LLM_MODEL and LLM_REASONING. Each scored test
adds one row to results.md, so you can compare models.
"""

import argparse
import json
import os
import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import httpx
from langgraph.errors import GraphRecursionError
from missions import MISSIONS, Run, ToolCall, why_failed
from ollama import ResponseError
from rover_agent.agent import make_agent, make_model
from rover_agent.fake_robot import FakeRobot

MAX_STEPS = 15  # model replies per mission, so a confused model can't loop forever
RESULTS_FILE = Path(__file__).with_name("results.md")
RESULTS_HEADER = """\
| Date | Model | Thinking | Passed | Invalid calls | Steps per mission | Seconds per step | Slowest step |
|---|---|---|---|---|---|---|---|
"""


@dataclass
class Record:
    """One attempt at a mission: what happened, and the numbers we compare."""

    run: Run
    step_seconds: list[float] = field(default_factory=list)  # one per model reply
    invalid_calls: int = 0


def run_mission(instruction: str, robot: FakeRobot) -> Record:
    """Let the model carry out one mission, printing and recording every step."""
    record = Record(Run(robot, calls=[], report=""))
    calls = {}  # tool call id -> ToolCall, to match each result with its call
    updates = make_agent(robot).stream(
        {"messages": [("user", instruction)]},
        config={
            # Each step is three turns of the loop: the model, the blank-reply
            # check, then the tools
            "recursion_limit": 3 * MAX_STEPS,
            # If the model asks for several moves at once, do them in order
            "max_concurrency": 1,
        },
        stream_mode="updates",
    )
    started = time.monotonic()
    try:
        for update in updates:
            for node in update.values():
                # The blank-reply check sends None when it has nothing to add
                for message in (node or {}).get("messages", []):
                    if message.type == "human":
                        print(f"        asked again: {message.text}")
                    elif message.type == "tool":
                        record_result(record, calls[message.tool_call_id], message)
                    else:
                        seconds = time.monotonic() - started
                        record_reply(record, calls, message, seconds)
            started = time.monotonic()
    except GraphRecursionError:
        print(f"    gave up after {MAX_STEPS} steps")
    except httpx.TimeoutException:
        record.step_seconds.append(time.monotonic() - started)
        print("    gave up: the model took too long to reply")
    except ResponseError as error:
        # Ollama reports calls it can't read as "error parsing tool call: ...".
        # Anything else is not the model's fault, so stop instead of scoring it.
        if "tool call" not in str(error).lower():
            raise
        record.invalid_calls += 1
        print(f"    gave up: Ollama could not read the model's reply ({error})")
    return record


def record_reply(record: Record, calls: dict, message, seconds: float) -> None:
    """The model replied: with tool calls, or with its final report."""
    record.step_seconds.append(seconds)
    step = f"    {len(record.step_seconds):2}. [{seconds:5.1f}s]"
    for call in message.tool_calls:
        calls[call["id"]] = ToolCall(call["name"], call["args"])
        record.run.calls.append(calls[call["id"]])
        print(f"{step} {call['name']}({call['args']})")
        # LangChain drops these without an error, so count them here
        if call["name"] == "get_state" and call["args"]:
            record.invalid_calls += 1
            print("        INVALID: get_state takes no arguments")
    for call in message.invalid_tool_calls:
        record.invalid_calls += 1
        print(f"{step} INVALID: unreadable call {call}")
    if message.text:
        print(f"{step} says: {message.text}")
    if not message.tool_calls:
        record.run.report = message.text
        if not message.text.strip():
            thinking = message.additional_kwargs.get("reasoning_content") or "(none)"
            print(f"{step} replied with nothing. End of its thinking: {thinking[-300:]}")


def record_result(record: Record, call: ToolCall, message) -> None:
    """A tool finished, or rejected the call."""
    if message.status == "error":
        record.invalid_calls += 1
        print(f"        INVALID: {message.text}")
    else:
        call.result = json.loads(message.text)
        print(f"        -> {message.text}")


def run_all(runs: int) -> None:
    """Run every mission several times, then print and save the results."""
    model = os.environ["LLM_MODEL"]
    print(f"Loading {model}...")
    make_model().invoke("Say hi.")  # so loading doesn't count as a slow first step

    records, table = [], []
    for mission in MISSIONS:
        passes = 0
        for number in range(1, runs + 1):
            print(f"\n{mission.name} ({number} of {runs}): {mission.instruction}")
            record = run_mission(mission.instruction, mission.new_robot())
            reason = why_failed(mission, record.run)
            print(f"    robot: {record.run.robot.get_state()}")
            print(f"    FAIL: {reason}" if reason else "    PASS")
            records.append(record)
            passes += not reason
        table.append((mission.name, passes))

    print(f"\n{'Mission':<15}Passed")
    for name, passes in table:
        print(f"{name:<15}{passes} of {runs}")

    row = results_row(model, sum(passes for _, passes in table), records)
    if not RESULTS_FILE.exists():
        RESULTS_FILE.write_text(RESULTS_HEADER)
    with RESULTS_FILE.open("a") as file:
        file.write(row)
    print(f"\nAll results so far ({RESULTS_FILE.name}):\n\n{RESULTS_FILE.read_text()}")


def results_row(model: str, passes: int, records: list[Record]) -> str:
    seconds = [s for record in records for s in record.step_seconds]
    cells = [
        date.today().isoformat(),
        model,
        os.environ.get("LLM_REASONING") or "not set",
        f"{passes} of {len(records)} ({passes / len(records):.0%})",
        str(sum(record.invalid_calls for record in records)),
        f"{len(seconds) / len(records):.1f}",
        f"{sum(seconds) / len(seconds):.1f}",
        f"{max(seconds):.1f}",
    ]
    return f"| {' | '.join(cells)} |\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Test a model on the fake robot.")
    parser.add_argument("mission", nargs="?", help="try one mission of your own")
    parser.add_argument("--runs", type=int, default=3, help="times to run each mission")
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be at least 1")
    if args.mission:
        robot = run_mission(args.mission, FakeRobot()).run.robot
        print(f"\nRobot: {robot.get_state()}")
    else:
        run_all(args.runs)


if __name__ == "__main__":
    main()
