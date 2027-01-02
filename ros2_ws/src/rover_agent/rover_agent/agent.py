"""The agent: connects the model to the robot's tools.

Flow: mission -> model picks a tool -> tool moves the robot -> result goes back
to the model -> repeat until the model replies with text instead of a tool call.
"""

import json
import os
import time
from collections import Counter
from collections.abc import Callable

import httpx
from langchain.agents import create_agent
from langchain.agents.middleware import after_model, wrap_tool_call
from langchain_core.messages import HumanMessage, ToolMessage
from langchain_ollama import ChatOllama
from langgraph.errors import GraphRecursionError
from ollama import ResponseError

from rover_agent.tools import Robot, make_tools

CONTEXT_TOKENS = 8192  # how much conversation the model can see at once
REQUEST_TIMEOUT = 120  # seconds; the first call also has to load the model
KEEP_ALIVE = "1h"  # how long Ollama keeps an unused model loaded; loading it is slow
MAX_STEPS = 15  # model replies per mission, so a confused model can't loop forever

SYSTEM_PROMPT = """\
You are the mission controller of a small wheeled robot indoors. You can only \
act by calling your tools.

Units and directions:
- Distances are in meters and angles in degrees.
- Positions are x, y on the map. Heading 0 faces +x and heading 90 faces +y.
- Positive angles turn left, negative angles turn right.

How to work:
- Call get_state first.
- Make one move at a time and check its result before the next one.
- Use drive and rotate for short moves, and navigate_to for longer trips or a \
given position.
- Do only what the mission asks.

When something is off:
- Being off by a few centimeters or degrees is normal. Do not correct it.
- If drive returns a warning, something is in the way. Do not repeat the same \
call: choose another way, or stop and report it.

When the mission is done or clearly impossible:
- Call get_state one last time. Never work out the position or heading yourself.
- Then stop calling tools and reply with a short, honest report: what you did, \
where the robot is now according to get_state, and anything that went wrong.
- If any tool failed or returned a warning, say so in the report, even if you \
found another way.
"""


def read_reasoning() -> bool | None:
    """Read LLM_REASONING: should the model think before it answers?

    Empty means "not set", which also works for models that can't think.
    """
    value = os.environ.get("LLM_REASONING", "").strip().lower()
    choices = {"": None, "true": True, "false": False}
    if value not in choices:
        raise ValueError(f"LLM_REASONING must be true, false or empty, not {value!r}")
    return choices[value]


BLANK_REPLY = "Your reply was empty. Tell the user the result."


# LangChain runs this after every reply from the model. Thinking models sometimes
# write the answer in their private notes and then send an empty message.
@after_model(can_jump_to=["model"])
def ask_again_if_blank(state, runtime):
    """If the model replies with nothing, ask once more for its answer."""
    messages = state["messages"]
    reply = messages[-1]
    if reply.tool_calls or reply.text.strip():
        return None  # a normal reply
    if any(message.text == BLANK_REPLY for message in messages):
        return None  # we already asked once: give up
    return {"messages": [HumanMessage(BLANK_REPLY)], "jump_to": "model"}


# LangChain runs this around every tool call. Without it, a robot failure (e.g.
# navigation isn't running) would end the mission with a crash.
@wrap_tool_call
def report_tool_errors(request, run_tool):
    """If a tool fails, tell the model instead of crashing."""
    try:
        return run_tool(request)
    except Exception as error:
        call = request.tool_call
        return ToolMessage(
            f"{call['name']} failed: {type(error).__name__}: {error}",
            tool_call_id=call["id"],
            name=call["name"],
            status="error",
            artifact=error,  # not sent to the model: marks a robot failure
        )


def make_model() -> ChatOllama:
    """Return the model chosen in the environment variables."""
    return ChatOllama(
        base_url=os.environ["LLM_BASE_URL"],
        model=os.environ["LLM_MODEL"],
        num_ctx=CONTEXT_TOKENS,
        keep_alive=KEEP_ALIVE,
        reasoning=read_reasoning(),
        client_kwargs={"timeout": REQUEST_TIMEOUT},
    )


def make_agent(robot: Robot, *extra_middleware):
    """Return an agent that controls the given robot."""
    return create_agent(
        make_model(),
        make_tools(robot),
        system_prompt=SYSTEM_PROMPT,
        middleware=[ask_again_if_blank, *extra_middleware],
    )


def run_mission(mission: str, robot: Robot, log: Callable[[str], None] = print) -> str:
    """Carry out one mission and return the report, or why it gave up.

    The model may leave problems out of its report or get the position wrong, so
    we add both at the end.
    Every mission starts fresh: the agent doesn't remember earlier ones. `log`
    receives one line for every model reply and every tool result.
    """
    log(f"Mission: {mission}")
    updates = make_agent(robot, report_tool_errors).stream(
        {"messages": [("user", mission)]},
        config={
            # Each step is three turns of the loop: the model, the blank-reply
            # check, then the tools
            "recursion_limit": 3 * MAX_STEPS,
            # If the model asks for several moves at once, do them in order
            "max_concurrency": 1,
        },
        stream_mode="updates",
    )
    report = ""
    problems = Counter()  # what went wrong -> how many times
    started = time.monotonic()
    try:
        for update in updates:
            for node in update.values():
                # The blank-reply check sends None when it has nothing to add
                for message in (node or {}).get("messages", []):
                    log_message(message, time.monotonic() - started, log)
                    if message.type == "ai":
                        report = message.text.strip()
                    elif problem := find_problem(message):
                        problems[problem] += 1
            started = time.monotonic()
    except GraphRecursionError:
        report = "Gave up: step limit reached."
    except httpx.TimeoutException:
        report = "Gave up: the model took too long to reply."
    except (ConnectionError, httpx.TransportError) as error:
        report = f"Gave up: lost contact with the model ({error})."
    except ResponseError as error:
        report = f"Gave up: Ollama reported an error ({error})."
    report = report or "Gave up: the model gave no report."
    for problem, times in problems.items():
        report += f"\nProblem: {problem} ({times}x)"
    report += f"\nPosition: {describe_position(robot)}"
    log(f"Report: {report}")
    return report


def describe_position(robot: Robot) -> str:
    """Ask the robot itself where it is. Never fails, so the report gets out."""
    try:
        state = robot.get_state()
        return f"({state['x']}, {state['y']}), facing {state['heading_degrees']}°"
    except Exception as error:
        return f"unknown ({type(error).__name__}: {error})"


def find_problem(message) -> str | None:
    """Return what went wrong for the robot in this tool result, if anything.

    A call rejected for bad arguments is the model's mistake, not a problem: the
    robot never saw it, and the model can try again.
    """
    if message.type != "tool":
        return None
    robot_failed = message.artifact is not None  # set by report_tool_errors
    if robot_failed:
        return message.text
    if message.status == "error":
        return None  # rejected call
    result = json.loads(message.text)
    if "warning" in result:
        return f"{message.name}: {result['warning']}"
    if result.get("status", "SUCCEEDED") != "SUCCEEDED":
        return f"{message.name}: {result['status']}"
    return None


def log_message(message, seconds: float, log: Callable[[str], None]) -> None:
    """Log one model reply, tool result or reminder."""
    if message.type == "human":
        log(f"Asked again: {message.text}")
    elif message.type == "tool":
        log(f"  {'ERROR' if message.status == 'error' else '->'} {message.text}")
    else:
        for call in message.tool_calls:
            log(f"[{seconds:.1f}s] {call['name']}({call['args']})")
        for call in message.invalid_tool_calls:
            log(f"[{seconds:.1f}s] unreadable call: {call}")
        if message.text.strip():
            log(f"[{seconds:.1f}s] says: {message.text}")
