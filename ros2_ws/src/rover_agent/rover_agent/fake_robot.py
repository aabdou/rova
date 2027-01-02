import math
from dataclasses import dataclass

STOP_DISTANCE = 0.30  # never get closer than this to an obstacle (meters)
BLOCKED_RATIO = 0.8  # warn if the robot moved less than this share of the request


@dataclass
class FakeRobot:
    # Where the robot is (meters, meters, degrees; positive angle = left)
    x: float = 0.0
    y: float = 0.0
    angle: float = 0.0

    # Distance from the robot to the nearest obstacle on each side (meters)
    ahead: float = 5.0
    left: float = 5.0
    right: float = 5.0
    behind: float = 5.0

    # What navigate_to will report; set to "ABORTED" or "TIMEOUT" to test failures
    nav_result: str = "SUCCEEDED"

    def get_state(self) -> dict:
        """Report the robot's position and surroundings. Changes nothing."""
        return {
            "x": round(self.x, 2),
            "y": round(self.y, 2),
            "heading_degrees": round(self.angle, 1),
            "ahead": round(self.ahead, 2),
            "left": round(self.left, 2),
            "right": round(self.right, 2),
            "behind": round(self.behind, 2),
        }

    def drive(self, meters: float) -> dict:
        """Move forward (+) or backward (-), stopping early before an obstacle."""
        # 1. How far can it go in that direction?
        obstacle = self.ahead if meters >= 0 else self.behind
        free_space = max(0.0, obstacle - STOP_DISTANCE)

        # 2. Limit the move to the free space, keeping the direction
        moved = math.copysign(min(abs(meters), free_space), meters)

        # 3. Update the position
        heading = math.radians(self.angle)
        self.x += moved * math.cos(heading)
        self.y += moved * math.sin(heading)

        # 4. Update the distances (a negative move does the opposite)
        self.ahead -= moved
        self.behind += moved

        # 5. Report what happened
        result = {
            "requested_meters": meters,
            "measured_meters": round(moved, 2),
        }
        if abs(moved) < BLOCKED_RATIO * abs(meters):
            result["warning"] = "Blocked by an obstacle: stopped early."
        return result

    def rotate(self, degrees: float) -> dict:
        """Turn on the spot: left (+) or right (-). Turning is never blocked."""
        # 1. Update the angle
        old_angle = self.angle
        new_angle = old_angle + degrees

        # 2. Keep it between -180 and 180 (e.g. 260 becomes -100)
        self.angle = 180 - (180 - new_angle) % 360

        # 3. The walls stay put, so each quarter turn left shifts the distances
        quarter_turns = round(new_angle / 90) - round(old_angle / 90)
        for _ in range(quarter_turns % 4):
            self.ahead, self.left, self.behind, self.right = (
                self.left,
                self.behind,
                self.right,
                self.ahead,
            )

        # 4. Report what happened (a real robot would measure the turn)
        return {"requested_degrees": degrees, "measured_degrees": degrees}

    def navigate_to(self, x: float, y: float, yaw_degrees: float = 0.0) -> dict:
        """Go to a position and face yaw_degrees, or fail if the test says so."""
        if self.nav_result == "SUCCEEDED":
            self.x = x
            self.y = y
            self.angle = yaw_degrees
            # Somewhere new: assume open space all around
            self.ahead = self.left = self.right = self.behind = 5.0

        return {
            "status": self.nav_result,
            "x": round(self.x, 2),
            "y": round(self.y, 2),
        }
