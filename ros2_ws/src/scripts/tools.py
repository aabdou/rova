"""The tools the model can call to control a robot.

Flow: model -> tool (checks the arguments) -> robot -> result back to the model.
"""

from typing import Protocol


class Robot(Protocol):
    """What any robot, fake or real, must be able to do."""

    def get_state(self) -> dict: ...

    def drive(self, meters: float) -> dict: ...

    def rotate(self, degrees: float) -> dict: ...

    def navigate_to(self, x: float, y: float, yaw_degrees: float = 0.0) -> dict: ...


def make_tools(robot: Robot) -> list:
    """Return the tools, connected to the given robot."""
    return []
