"""Run one mission with a real model and the fake robot, printing every step."""

import sys
import time

from agent import make_agent
from fake_robot import FakeRobot

MAX_STEPS = 15  # model replies per mission, so a confused model can't loop forever


def run_mission(mission: str, robot: FakeRobot) -> None:
    print(f"Mission: {mission}\n")
    updates = make_agent(robot).stream(
        {"messages": [("user", mission)]},
        # Each step is two turns of the loop: the model, then its tool
        config={"recursion_limit": 2 * MAX_STEPS},
        stream_mode="updates",
    )
    started = time.monotonic()
    for update in updates:
        seconds = time.monotonic() - started
        for node in update.values():
            for message in node["messages"]:
                if message.type == "tool":
                    print(f"         result: {message.text}")
                    continue
                for call in message.tool_calls:
                    print(f"[{seconds:5.1f}s] model calls {call['name']}({call['args']})")
                if message.text:
                    print(f"[{seconds:5.1f}s] model says: {message.text}")
        started = time.monotonic()
    print(f"\nRobot: {robot.get_state()}")


if __name__ == "__main__":
    run_mission(" ".join(sys.argv[1:]) or "Turn left 90 degrees.", FakeRobot())
