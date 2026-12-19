"""The tools the model can call to control a robot.

Flow: model -> tool (checks the arguments) -> robot -> result back to the model.
"""

from typing import Protocol

from langchain.tools import tool
from pydantic import BaseModel, ConfigDict, Field


class Robot(Protocol):
    """What any robot, fake or real, must be able to do."""

    def get_state(self) -> dict: ...

    def drive(self, meters: float) -> dict: ...

    def rotate(self, degrees: float) -> dict: ...

    def navigate_to(self, x: float, y: float, yaw_degrees: float = 0.0) -> dict: ...


class DriveArgs(BaseModel):
    """What the model may pass to drive. Anything else is rejected."""

    model_config = ConfigDict(extra="forbid")

    meters: float = Field(
        ge=-1.0,
        le=1.0,
        description="Distance in meters, -1.0 to 1.0. Positive = forward, negative = backward.",
    )


class RotateArgs(BaseModel):
    """What the model may pass to rotate. Anything else is rejected."""

    model_config = ConfigDict(extra="forbid")

    degrees: float = Field(
        ge=-360.0,
        le=360.0,
        description="Angle in degrees, -360 to 360. Positive = left (counter-clockwise), negative = right (clockwise).",
    )


class NavigateToArgs(BaseModel):
    """What the model may pass to navigate_to. Anything else is rejected."""

    model_config = ConfigDict(extra="forbid")

    x: float = Field(
        ge=-20.0, le=20.0, description="Target x on the map in meters, -20 to 20."
    )
    y: float = Field(
        ge=-20.0, le=20.0, description="Target y on the map in meters, -20 to 20."
    )
    yaw_degrees: float = Field(
        default=0.0,
        ge=-180.0,
        le=180.0,
        description="Direction to face on arrival in degrees, -180 to 180. 0 = +x, positive = left. Default 0.",
    )


def make_tools(robot: Robot) -> list:
    """Return the tools, connected to the given robot."""

    # The docstring of each tool is the description the model reads.
    # No arguments model here: LangChain drops any arguments sent to a tool that
    # takes none, so extra="forbid" would have no effect.
    @tool
    def get_state() -> dict:
        """Report where the robot is and what is around it. Does not move the robot.

        Returns the position x, y in meters, heading_degrees (0 = +x, positive =
        left), and the distance in meters to the nearest obstacle ahead, left,
        right and behind.
        """
        return robot.get_state()

    @tool(args_schema=DriveArgs)
    def drive(meters: float) -> dict:
        """Drive straight forward (+) or backward (-), at most 1 meter per call.

        Returns the requested and measured meters. A warning means an obstacle
        stopped the robot early.
        """
        return robot.drive(meters)

    @tool(args_schema=RotateArgs)
    def rotate(degrees: float) -> dict:
        """Turn on the spot: left (+) or right (-). The position does not change.

        Returns the requested and measured degrees.
        """
        return robot.rotate(degrees)

    @tool(args_schema=NavigateToArgs)
    def navigate_to(x: float, y: float, yaw_degrees: float = 0.0) -> dict:
        """Go to a position on the map, finding a route around obstacles.

        Use this for longer trips. Returns the final x, y and a status:
        SUCCEEDED (arrived), ABORTED (no way to get there) or TIMEOUT (took too
        long). Unless it SUCCEEDED, the robot is not at the target.
        """
        return robot.navigate_to(x, y, yaw_degrees)

    return [get_state, drive, rotate, navigate_to]
