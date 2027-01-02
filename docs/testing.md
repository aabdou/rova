# Running the tests

Run every command from the project folder on your Mac, `~/dev/rova`.

| Tests | Mac | Container |
|---|---|---|
| Agent, tools and fake robot (`rover_agent`) | yes | yes |
| Missions and model scoring (`scripts`) | yes | yes |
| Safety rules (`rover_safety`, `test_safety_logic.py`) | yes | yes |
| Safety filter node (`rover_safety`, `test_safety_filter.py`) | **skipped** | yes |

The node's tests need ROS, which is only installed in the container.

## On your Mac

Quick, for while you are writing code.

```bash
uv run pytest ros2_ws/src/rover_agent ros2_ws/src/scripts
```

```bash
uv run --directory ros2_ws/src/rover_safety python -m pytest test
```

The second one should end with `1 skipped`. That is the node's test file.

## In the container

Everything runs here, so do this before you commit. Start the container if it isn't
running:

```bash
docker compose up -d
```

```bash
docker compose exec -w /ros2_ws/src/rover_agent rova bash -ic "python3 -m pytest test"
```

```bash
docker compose exec -w /ros2_ws/src/scripts rova bash -ic "python3 -m pytest"
```

```bash
docker compose exec -w /ros2_ws/src/rover_safety rova bash -ic "python3 -m pytest test"
```

Nothing should be skipped. If the node's tests are, ROS wasn't loaded: `bash -ic` is
what loads it, so don't leave it out. The simulator doesn't need to be running.

## Adding tests

- **Needs ROS** (it imports `rclpy` or a message type like `Twist`): put this before
  those imports, so your Mac skips the file instead of failing:

  ```python
  rclpy = pytest.importorskip("rclpy", reason="needs ROS, run it in the container")
  ```

- **Doesn't need ROS:** nothing special, it runs in both places.

## Not covered by these tests

- **The language model.** `ros2_ws/src/scripts/llm_feasibility.py` tests that, and it
  needs Ollama running.
- **The simulated robot.** Drive it yourself to check that it really stops.
