"""The agent: connects the model to the robot's tools.

Flow: mission -> model picks a tool -> tool moves the robot -> result goes back
to the model -> repeat until the model replies with text instead of a tool call.
"""

import os

from langchain.agents import create_agent
from langchain.agents.middleware import after_model
from langchain_core.messages import HumanMessage
from langchain_ollama import ChatOllama

from rover_agent.tools import Robot, make_tools

CONTEXT_TOKENS = 8192  # how much conversation the model can see at once
REQUEST_TIMEOUT = 120  # seconds; the first call also has to load the model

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


def make_model() -> ChatOllama:
    """Return the model chosen in the environment variables."""
    return ChatOllama(
        base_url=os.environ["LLM_BASE_URL"],
        model=os.environ["LLM_MODEL"],
        num_ctx=CONTEXT_TOKENS,
        reasoning=read_reasoning(),
        client_kwargs={"timeout": REQUEST_TIMEOUT},
    )


def make_agent(robot: Robot):
    """Return an agent that controls the given robot."""
    return create_agent(
        make_model(),
        make_tools(robot),
        system_prompt=SYSTEM_PROMPT,
        middleware=[ask_again_if_blank],
    )
