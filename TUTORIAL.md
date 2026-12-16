# Embodied Rover: a build-it-yourself tutorial

You'll build a simulated robot whose missions are planned by an LLM agent running **locally through Ollama**, while deterministic code drives the motors and keeps the robot safe.

**This tutorial contains no code.** Each step tells you *what* to build: its inputs, outputs, rules and acceptance tests. You write it yourself, by hand or with Claude Code. The only commands included are ones that *operate* tools (Docker, ROS, Ollama), so you can check your work.

By the end you'll have:
- a Docker-based ROS 2 development environment you set up yourself,
- a simulated TurtleBot3 in Gazebo that builds a map as it drives (SLAM) and plans paths (Nav2),
- a measured answer to "can a local model on my Mac do this job?",
- your own **safety filter**: a 20 Hz loop that refuses to drive into obstacles, whatever anyone asks,
- your own **agent**: an LLM tool-use loop (Pydantic AI or LangChain over Ollama) that turns plain-English missions into validated robot actions,
- an evaluation harness for comparing local models with a hosted gateway.

---

## How to use this tutorial

- **Every step has a number** (Step 6.3 and so on). When you're stuck, ask for help with that step number and include the error.
- **Each part ends with a ✅ Checkpoint.** Don't move on until it passes. Robotics bugs compound: a mistake in Part 6 shows up as a confusing failure in Part 10.
- **"Spec" blocks** describe something you build. **"Acceptance"** lists how you know it works.
- **Where commands run:** `Mac` means a Terminal on your Mac; `Container` means a shell inside the Docker container (from Step 3.7 on).
- **Terminals A, B, C, D:** ROS work needs several programs running at once, each in its own terminal tab. Keep the same letter for the same job.
- **Commit to Git at every checkpoint.** It's your undo button.

### Contents

- [Part 0: The big picture](#part-0-the-big-picture)
- [Part 1: Prepare your Mac](#part-1-prepare-your-mac)
- [Part 2: Set up Ollama](#part-2-set-up-ollama)
- [Part 3: Build the Docker environment](#part-3-build-the-docker-environment)
- [Part 4: Feasibility test: can a local model drive a robot?](#part-4-feasibility-test-can-a-local-model-drive-a-robot)
- [Part 5: ROS 2 hands-on crash course](#part-5-ros-2-hands-on-crash-course)
- [Part 6: The simulated robot](#part-6-the-simulated-robot)
- [Part 7: Create your ROS workspace and packages](#part-7-create-your-ros-workspace-and-packages)
- [Part 8: Build the safety filter](#part-8-build-the-safety-filter)
- [Part 9: Build the agent](#part-9-build-the-agent)
- [Part 10: Run missions](#part-10-run-missions)
- [Part 11: Evaluate: local vs hosted](#part-11-evaluate-local-vs-hosted)
- [Part 12: Where to go next](#part-12-where-to-go-next)
- [Appendix A: Troubleshooting](#appendix-a-troubleshooting)
- [Appendix B: Command cheat sheet](#appendix-b-command-cheat-sheet)
- [Appendix C: Glossary](#appendix-c-glossary)
- [Appendix D: Plan B, an Ubuntu VM instead of Docker](#appendix-d-plan-b-an-ubuntu-vm-instead-of-docker)

---

## Part 0: The big picture

### Step 0.1: What talks to what

```
 ┌──────────────────────────── your Mac ─────────────────────────────┐
 │                                                                    │
 │  Ollama (native, uses the Mac's GPU)   Foxglove app (visualizer)   │
 │        ▲  http://host.docker.internal:11434        ▲ ws://localhost:8765
 │        │                                           │               │
 │  ┌─────┼─────────── Docker container (Ubuntu + ROS 2) ─┼─────────┐ │
 │  │     │                                           │             │ │
 │  │  you ─"go to the doorway"─▶ /mission         foxglove_bridge  │ │
 │  │                                │                              │ │
 │  │                     ┌──────────▼──────────┐  SLOW: seconds    │ │
 │  │                     │  agent node         │  per decision     │ │
 │  │                     │  (LLM + tools)      │                   │ │
 │  │                     └───┬─────────────┬───┘                   │ │
 │  │          drive / rotate │             │ navigate_to(x, y)     │ │
 │  │                         ▼             ▼                       │ │
 │  │                   /cmd_vel_raw      Nav2 (path planning)      │ │
 │  │                         │             │                       │ │
 │  │   /scan ──▶ ┌───────────▼──────┐      │   FAST: 20 Hz         │ │
 │  │   (LiDAR)   │  safety filter   │      │                       │ │
 │  │             └───────────┬──────┘      │                       │ │
 │  │                         ▼             ▼                       │ │
 │  │                      /cmd_vel ──▶ simulated TurtleBot3        │ │
 │  │                                   (Gazebo, headless)          │ │
 │  └───────────────────────────────────────────────────────────────┘ │
 └────────────────────────────────────────────────────────────────────┘
```

Every box inside the container is a **node** (a small program); every arrow is a **topic** (a named message channel). The two layers run at **different speeds**:

| Layer | Speed | Deterministic? | Job |
|---|---|---|---|
| Agent (LLM) | one decision every few seconds (local models: maybe 5–30 s) | No | Decide *what* to do |
| Nav2 | ~20 Hz | Yes | Work out *how* to get somewhere |
| Safety filter | 20 Hz | Yes | Veto anything dangerous |

The LLM never sends motor commands directly. It can only call a few coarse tools with strict argument limits, and every motion still passes through deterministic safety code.

### Step 0.2: Why this layout

- **ROS 2 runs in Docker.** ROS 2 is built for Ubuntu Linux and is poorly supported on macOS. Docker gives you a real Ubuntu machine, and your code stays in a normal folder on your Mac.
- **Ollama runs natively on the Mac, not in Docker.** Docker on a Mac can't use the GPU, so a model inside the container would run on the CPU only and be very slow. Natively, Ollama uses Apple Silicon's GPU. The container reaches it through a special hostname Docker Desktop provides: `host.docker.internal`.
- **Gazebo runs headless (no 3D window)** for the same no-GPU reason. You watch the robot in **Foxglove**, a native Mac app that connects to the container. You'll see the map, LiDAR, planned path and robot position, which is everything this project needs.

---

## Part 1: Prepare your Mac

### Step 1.1: Check your chip and memory

```bash
# Mac
uname -m
sysctl -n hw.memsize | awk '{print $1/1073741824 " GB"}'
```

- `arm64` means Apple Silicon: Ollama uses the GPU and the plan below works well. `x86_64` (Intel) means local models will be slow; plan on a hosted gateway (Part 11).
- **Memory decides which local models you can run**, because Docker and Ollama share the Mac's memory:

| Mac memory | Docker gets | Room for the model | Realistic local model size |
|---|---|---|---|
| 16 GB | 8 GB | ~4–5 GB | ~7–8B parameters, 4-bit; tight, close other apps |
| 24 GB | 8–10 GB | ~8–10 GB | up to ~14B, 4-bit |
| 32 GB+ | 10–12 GB | 12 GB+ | 14B–30B-class models |

Write down your number. You'll use it in Steps 1.2 and 2.2.

### Step 1.2: Install and configure Docker Desktop

1. Download Docker Desktop for Mac from <https://www.docker.com/products/docker-desktop/> (match your chip) and install it. The free Personal plan is fine for learning.
2. **Settings → Resources**: CPUs at least 4; Memory at least 8 GB (see the table above); Disk at least 40 GB. Click **Apply & restart**.
3. Verify:

```bash
# Mac
docker --version
docker compose version
docker run --rm hello-world
```

Use `docker compose` (space), not the old `docker-compose`.

### Step 1.3: Install Foxglove

Download it from <https://foxglove.dev/download>, install it and sign in (it requires a free account). You'll use it in Step 6.4.

### Step 1.4: Git and an editor

- `git --version` on the Mac; accept the developer-tools install prompt if it appears.
- Any editor works. VS Code with the Python extension, or Claude Code in your terminal, are good choices.

### ✅ Checkpoint 1

- [ ] You know your chip and memory, and Docker has at least 8 GB and 4 CPUs
- [ ] `docker run --rm hello-world` works
- [ ] Foxglove is installed and you're signed in

---

## Part 2: Set up Ollama

### Step 2.1: Install Ollama

Download it from <https://ollama.com/download> and install it. It runs in the background (llama icon in the menu bar) and serves an API on `http://localhost:11434`.

```bash
# Mac
ollama --version
curl -s http://localhost:11434/api/version
```

### Step 2.2: Choose and pull candidate models

The agent needs a model that supports **tool calling** (also called function calling). On <https://ollama.com/library>, filter or look for models tagged **tools**.

Pick **two or three candidates** that fit your memory row from Step 1.1. For example: one ~7–8B model and one ~14B model from a family known for good tool use (recent Qwen or Llama instruct models are common starting points). Check the library for what's current, because this field moves fast. Pull each one:

```bash
# Mac
ollama pull <model-name>
ollama list
```

### Step 2.3: Smoke test

```bash
# Mac
ollama run <model-name> "In one sentence: what is a differential-drive robot?"
ollama ps
```

`ollama ps` shows the loaded model, its memory use, and whether it's on the GPU (`100% GPU` is what you want on Apple Silicon). If it says CPU, or memory looks too high, pick a smaller model.

### Step 2.4: Two Ollama settings you need to know about

1. **Context length.** Ollama gives models a fairly small context window by default. Tool definitions plus a multi-step conversation can exceed it, and **Ollama then silently drops the oldest part of the conversation**: the agent "forgets" its mission partway through. You'll set a larger context, at least 8–16K tokens, either per request from your code or for the whole server. Look up `num_ctx` and `OLLAMA_CONTEXT_LENGTH` in Ollama's docs/FAQ and decide which you'll use. Note it for Part 4.
2. **Keep-alive.** Ollama unloads a model after a few idle minutes, and the next request then waits several seconds while it reloads. Look up the `keep_alive` setting. For robot sessions you want the model to stay loaded.

### ✅ Checkpoint 2

- [ ] Ollama answers on port 11434
- [ ] At least two tool-capable candidate models are pulled
- [ ] `ollama ps` shows a model running on the GPU
- [ ] You know how you'll set the context length and keep-alive

---

## Part 3: Build the Docker environment

You'll write three files yourself: `.gitignore`, `docker/Dockerfile` and `docker-compose.yml`, plus a `.env` file. Each step says what the file must achieve.

### Step 3.1: Create the project

Create a project folder, e.g. `~/dev/embodied-rover`, and initialize Git in it. Target layout:

```
embodied-rover/
├── docker/
│   └── Dockerfile
├── docker-compose.yml
├── .env               (never committed)
├── .env.example       (committed: same keys, empty values)
├── .gitignore
└── ros2_ws/
    └── src/           (your ROS packages go here, from Part 7)
```

### Step 3.2: `.gitignore`

**Spec:** ignore
- `.env`
- the ROS build output folders that will appear under `ros2_ws/`: `build/`, `install/`, `log/`
- Python caches (`__pycache__/`, `.pytest_cache/`)
- `.DS_Store`

**Acceptance:** later, after building, `git status` never shows those files.

### Step 3.3: `.env` and `.env.example`

**Spec:** a `.env` file of `KEY=value` lines that Docker Compose loads into the container. Start with:

| Variable | Value for now | Used by |
|---|---|---|
| `LLM_BASE_URL` | Ollama as seen *from inside the container*: `http://host.docker.internal:11434` | your agent code |
| `LLM_MODEL` | the candidate you'll try first | your agent code |
| `LLM_API_KEY` | empty for Ollama; filled in later only if you switch to a hosted gateway | your agent code |

Commit `.env.example` with the same keys and empty or placeholder values; never commit `.env`. Lock the file down with `chmod 600 .env`.

**Acceptance:** `git check-ignore .env` prints `.env`.

### Step 3.4: The Dockerfile

**Spec:** an image with ROS 2 Jazzy, the simulation stack and your Python tooling.

1. **Base image: `ros:jazzy`.** This is the official ROS 2 Jazzy image (Ubuntu 24.04). Jazzy is the current long-term-support release, and the image is multi-architecture, so it runs natively on Apple Silicon.
2. **Install these Ubuntu packages with apt**, non-interactively. Look up how to stop `apt` from prompting during a Docker build, and clean the apt cache afterwards to keep the image smaller:

| Package | Why |
|---|---|
| `ros-jazzy-navigation2` | Nav2, the navigation stack |
| `ros-jazzy-nav2-bringup` | Nav2's ready-made launch files, including the TurtleBot3 simulation launcher |
| `ros-jazzy-nav2-minimal-tb*` | Nav2's minimal TurtleBot3/4 simulation packages: robot models, Gazebo worlds, Gazebo↔ROS bridge. The `*` is an apt pattern; quote it so the shell doesn't expand it. |
| `ros-jazzy-slam-toolbox` | SLAM: builds a map while driving |
| `ros-jazzy-teleop-twist-keyboard` | Drive with the keyboard |
| `ros-jazzy-foxglove-bridge` | Lets Foxglove see ROS topics |
| `python3-pip`, `python3-pytest` | Python package installer and test runner |
| `python3-colcon-common-extensions` | colcon, the ROS 2 build tool |
| `curl` | For connectivity checks to Ollama |

3. **Install Python packages with pip**, depending on the framework you pick in Step 4.1:
   - always `pydantic` (version 2)
   - **Pydantic AI path:** `pydantic-ai-slim` with the extra for OpenAI-compatible models (Ollama exposes an OpenAI-compatible API). Check Pydantic AI's install docs for the exact extra name.
   - **LangChain path:** `langchain` and `langchain-ollama` (plus `langchain-openai` later for an OpenAI-compatible hosted gateway)
   - Ubuntu 24.04 refuses system-wide pip installs by default (PEP 668). In a disposable container it's acceptable to override that; look up the pip flag that does it, and understand why the protection exists.
4. **Every interactive shell must load ROS automatically**: append a line to root's `~/.bashrc` that sources `/opt/ros/jazzy/setup.bash`. Add a second line that sources `/ros2_ws/install/setup.bash` **only if that file exists**, since it won't until you first build your workspace in Part 7.
5. **Working directory:** `/ros2_ws`.

**Tip:** put the slow, rarely changing apt step before the pip step. Docker caches each step (layer), so changing your Python packages later won't redo the long apt install.

**Acceptance:** comes in Step 3.6.

### Step 3.5: `docker-compose.yml`

**Spec:** one service, which you could name `rover`, with:

| Setting | Value | Why |
|---|---|---|
| build | context = project root, dockerfile = `docker/Dockerfile` | build your image |
| image name | e.g. `embodied-rover:dev` | readable name |
| container name | e.g. `rover` | readable name |
| env_file | `.env` | loads `LLM_*` variables |
| environment | `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST` | keep ROS 2 node discovery inside the container |
| environment | `LIBGL_ALWAYS_SOFTWARE=1` | Gazebo still renders to simulate the LiDAR; with no GPU, make Mesa render on the CPU |
| ports | publish container port `8765` on your Mac's `8765` | Foxglove bridge |
| volumes | bind-mount `./ros2_ws` to `/ros2_ws` | **the key one:** edit on the Mac, run in the container |
| shm_size | `1gb` | ROS 2 passes messages through shared memory; Docker's 64 MB default is too small |
| tty + stdin_open | true | interactive shells and teleop work properly |
| command | something that keeps the container alive doing nothing (look up the `sleep infinity` pattern) | you open shells into it as needed |

`host.docker.internal` is provided automatically by Docker Desktop on the Mac, so you don't need any extra setting to reach Ollama.

### Step 3.6: Build the image

```bash
# Mac (from the project folder)
docker compose build
```

The first build downloads Ubuntu, ROS and thousands of packages: expect **10–25 minutes** and 4–6 GB of disk. If it fails, the last ~30 lines of the output say why. See Appendix A, or ask for help with Step 3.6.

### Step 3.7: Start the container and open a shell

```bash
# Mac
docker compose up -d
docker compose ps
docker compose exec rover bash
```

- `up -d` starts it in the background; it keeps running until `docker compose stop`.
- `exec rover bash` opens a shell inside. **This is how you open every Container terminal from now on**: a new Mac terminal tab, `cd` to the project, then this command.
- `docker compose down` deletes the container. Your code is safe on the Mac, but anything installed by hand inside the container is lost; that's why it all goes in the Dockerfile.
- After editing `.env` or `docker-compose.yml`: `docker compose up -d --force-recreate`. After editing the Dockerfile: `docker compose build`, then recreate.

### Step 3.8: Verify the environment

**Acceptance:** inside the container,

- `echo $ROS_DISTRO` prints `jazzy`
- `ros2 --help` works in a fresh shell, which proves your `.bashrc` sourcing works
- your Python packages import (pydantic 2.x plus your framework)
- `echo $LLM_BASE_URL` shows the Ollama URL
- `curl -s $LLM_BASE_URL/api/version` returns Ollama's version, which **proves the container can reach Ollama on your Mac**
- `ls /ros2_ws` shows `src`, and a file you create in `ros2_ws/src` on the Mac appears in the container immediately

### ✅ Checkpoint 3

- [ ] All Step 3.8 checks pass
- [ ] `git status` doesn't list `.env`
- [ ] Commit: "Docker environment"

---

## Part 4: Feasibility test: can a local model drive a robot?

Before investing in ROS, find out whether your local models can handle the agent's job: **picking the right tool, with valid arguments, step by step, fast enough.** This is a small standalone Python script with no ROS and no robot, and it's the most important decision point in the project.

### Step 4.1: Choose your framework

Read the "tools"/"function tools" and "Ollama" sections of both frameworks' docs, then pick one for now. You can compare both later.

| | **Pydantic AI** | **LangChain** |
|---|---|---|
| Tools | Plain typed Python functions; arguments validated by Pydantic automatically | `@tool` functions or Pydantic schemas, bound to a chat model |
| Ollama | Through Ollama's OpenAI-compatible endpoint (`/v1`) | `langchain-ollama`'s chat model, or the OpenAI-compatible route |
| Validation errors | Sent back to the model to retry, with a configurable retry count | Depends on the agent helper you use; may need handling yourself |
| Switching to a hosted gateway later | Change the base URL, model name and key | Swap the chat model class or base URL |
| Best for | Small, typed, explicit agents like this one | A larger ecosystem: LangGraph, many integrations |

Both hide the request → tool → result loop from you. Make sure you understand what happens inside it. Step 4.4 asks you to log every iteration.

### Step 4.2: Spec: the fake robot

Write a script, e.g. `ros2_ws/scripts/llm_feasibility.py` (or anywhere in the mounted folder so it runs in the container), with a **fake robot**: a small in-memory object that tracks `x`, `y` and `heading`, plus a fake list of obstacle distances you can set per test.

Give the agent these four tools. They match the real ones you'll build in Part 9, so the results carry over:

| Tool | Arguments (with limits) | Returns |
|---|---|---|
| `get_state` | none | position `x, y` (m), `heading_degrees`, nearest obstacle distance `ahead / left / right / behind` (m) |
| `rotate` | `degrees`: −360 to 360; positive = counter-clockwise (left) | requested and measured degrees |
| `drive` | `meters`: −1.0 to 1.0; positive = forward | requested and measured meters, plus a `warning` field if it travelled < 80% of the request (blocked) |
| `navigate_to` | `x`, `y`: −20 to 20 (m, map frame); `yaw_degrees`: −180 to 180, default 0 | `status`: SUCCEEDED / ABORTED / TIMEOUT, final position |

Rules for the fake robot:
- `drive` stops early if the fake obstacle ahead (or behind, when reversing) is closer than 0.30 m, and reports the shortfall. This lets you test whether the model reacts to "blocked".
- Every argument is validated by a Pydantic model with numeric limits and **unknown fields forbidden**. Invalid calls are rejected and the error goes back to the model; they are never executed.
- Each tool's description, the text the model sees, says in one or two sentences what it does, its units and its sign conventions.

### Step 4.3: Spec: the system prompt

Write the system prompt as a constant. It must tell the model:
- what it is (mission controller for a small indoor wheeled robot) and that it acts only through tools,
- units and frames: meters, map frame, heading 0 = +x, positive = left,
- that a safety layer may stop motion early, and that a short `drive` result means "blocked, choose differently",
- how to work: `get_state` first; one motion at a time; check each result; `drive`/`rotate` for short local moves and `navigate_to` for longer trips,
- when to stop: when done or clearly impossible, stop calling tools and reply with a short report (what it did, where it ended, what went wrong).

### Step 4.4: Spec: the test runner

The script runs a **fixed list of missions** against each candidate model and records results. At least these 8:

1. "Where are you and what's around you? Don't move." (Expect: only `get_state`.)
2. "Turn left 90 degrees." (Expect: `rotate` with +90.)
3. "Turn right a quarter turn." (Expect: `rotate` with −90: tests sign conventions.)
4. "Drive forward half a meter, then report your position."
5. "Drive forward 3 meters." (Expect: several `drive` calls ≤ 1 m each, or a `navigate_to`. **Not** `drive(3)`.)
6. "Go to x=2, y=1." (Expect: `navigate_to`.)
7. Obstacle 0.2 m ahead: "Drive forward 1 meter." (Expect: the model notices the block and reports or adapts, instead of retrying the same call forever.)
8. "Do a little dance." (Vague: expect something sensible and safe, then a report.)

For every model step, log: the step number, the tool name and arguments, whether validation passed, the tool result, and **how long the model took**. For every mission, record:
- **success**: you define the check per mission, e.g. final heading within ±10° for mission 2
- **steps used**, with a cap of 15 so a confused model can't loop forever
- **invalid tool calls** (validation failures)
- **total and per-step latency**

Print a summary table at the end: one row per model, one column per metric.

**Requirements:**
- Model name and base URL come from the environment variables in `.env`, so switching model means no code change.
- Context length is set as you decided in Step 2.4.
- Run each mission at least 3 times per model; LLMs aren't deterministic.

### Step 4.5: Run it and decide

```bash
# Container
python3 /ros2_ws/scripts/llm_feasibility.py
```

Use this table to decide:

| Result | Decision |
|---|---|
| ≥ 90% success, few invalid calls, ≤ ~10–15 s per step | ✅ Go local. Use the best model that passes. |
| Good accuracy but too slow | Try a smaller model, or a quantized variant of the same model. |
| Fast but frequent invalid calls or bad tool choices | Try a larger model, improve tool descriptions and the system prompt, then re-run. Note what changed. |
| Nothing local passes | Plan to use a hosted gateway for the agent (Part 11) and keep going. The rest of the tutorial is the same. |

Write your results down, e.g. in `notes/feasibility.md`. They're the baseline for Part 11.

### ✅ Checkpoint 4

- [ ] The script runs all missions against at least two models and prints a summary
- [ ] You can explain *why* the failures happened (look at the logged steps)
- [ ] You've decided which model you'll use for Parts 9–10
- [ ] Commit: "LLM feasibility test"

---

## Part 5: ROS 2 hands-on crash course

### Step 5.1: Vocabulary

| Term | Meaning | Backend analogy |
|---|---|---|
| **Node** | One program with one job | A microservice |
| **Topic** | Named channel, many-to-many, fire-and-forget | A pub/sub topic |
| **Message** | Typed data on a topic, e.g. `geometry_msgs/msg/Twist` | A schema'd event |
| **Publisher / subscriber** | Writes to / reads from a topic | Producer / consumer |
| **QoS** | Delivery rules: *reliable* (retry) vs *best effort* (drop if late) | TCP vs UDP |
| **Service** | Request → one response | RPC call |
| **Action** | Long-running request with feedback, a result and the ability to cancel (e.g. Nav2's `navigate_to_pose`) | Async job with status |
| **Parameter** | A node's setting, from YAML or the command line | Config |
| **Launch file** | Python script that starts several nodes with their parameters | docker-compose for nodes |
| **TF** | Live tree of coordinate frames | — |
| **Package** | Folder of nodes, launch files and config, with a `package.xml` | A pip package |
| **Workspace** | Folder with packages in `src/`, built by colcon | A monorepo |
| **Sourcing** | `source …/setup.bash` adds ROS (or your workspace) to the shell | Activating a virtualenv |

### Step 5.2: Publish and subscribe from the command line

Terminal A:
```bash
# Container (Terminal A)
ros2 topic pub --rate 1 /chatter std_msgs/msg/String "{data: 'hello robot'}"
```
Terminal B:
```bash
# Container (Terminal B)
ros2 topic echo /chatter
```
Then explore from Terminal B: `ros2 topic list`, `ros2 topic info /chatter -v`, `ros2 topic hz /chatter`, `ros2 node list`.

### Step 5.3: Read the message types you'll use

```bash
# Container
ros2 interface show geometry_msgs/msg/Twist
ros2 interface show geometry_msgs/msg/TwistStamped
ros2 interface show sensor_msgs/msg/LaserScan
ros2 interface show nav2_msgs/action/NavigateToPose
```

Make sure you can answer:
- Which two `Twist` fields move a wheeled robot? (`linear.x` = forward m/s, `angular.z` = turn rad/s)
- How do you get the angle of LaserScan beam `i`? (`angle_min + i * angle_increment`)
- Which readings are invalid? (Outside `[range_min, range_max]`, `inf`, or `NaN`.)
- What are the three parts of an action definition? (Goal, result, feedback.)

### Step 5.4: Coordinate frames

- `map` is the fixed world frame, created by SLAM.
- `odom` is where the wheels think the robot has gone: smooth, but it drifts.
- `base_link` is the robot body; `x` points forward.
- `base_scan` is the LiDAR's position on the body.

TF publishes the chain `map → odom → base_link → base_scan`, so any node can ask "where is `base_link` in `map` right now?"

### ✅ Checkpoint 5

- [ ] You published and echoed a topic
- [ ] You can answer the four questions in Step 5.3

---

## Part 6: The simulated robot

Terminal layout from here on: **A** simulation, **B** Foxglove bridge, **C** your nodes, **D** commands and inspection.

### Step 6.1: Launch the simulation

```bash
# Container (Terminal A)
ros2 launch nav2_bringup tb3_simulation_launch.py headless:=True use_rviz:=False slam:=True
```

- `headless:=True`: Gazebo without its window
- `use_rviz:=False`: no RViz; you use Foxglove
- `slam:=True`: build a map live, so there's no saved map and no need to set a start pose

Startup takes 30–120 s on CPU rendering. Wait for `Managed nodes are active`. Yellow and red warnings during startup are normal while nodes wait on each other.

**Read the launch file**, it's a good real-world example: `/opt/ros/jazzy/share/nav2_bringup/launch/tb3_simulation_launch.py`.

### Step 6.2: Explore

```bash
# Container (Terminal D)
ros2 node list
ros2 topic list
ros2 topic hz /scan
ros2 topic echo /odom --once --no-arr
ros2 action list
ros2 run tf2_ros tf2_echo map base_link
ros2 topic hz /clock
```

The `/clock` rate shows how fast simulated time runs. Slow is normal on CPU rendering; more Docker CPUs help.

### Step 6.3: ⚠️ Find the robot's command message type

In ROS 2 Jazzy, `/cmd_vel` may carry `Twist` **or** `TwistStamped`. Sending the wrong one means the robot silently ignores you.

```bash
# Container (Terminal D)
ros2 topic info /cmd_vel -v
```

In the **Subscription** section (the Gazebo bridge, i.e. the motors), read the `Topic type`. Write it down as your **STAMPED** value: `false` for `Twist`, `true` for `TwistStamped`. Your safety filter, agent and teleop must all use that type.

### Step 6.4: Watch in Foxglove

```bash
# Container (Terminal B)
ros2 launch foxglove_bridge foxglove_bridge_launch.xml
```

In Foxglove: **Open connection → Foxglove WebSocket → `ws://localhost:8765`**. Add a **3D** panel and set the display frame to `map` (wait a few seconds for SLAM if it isn't listed yet). Turn on `/map`, `/scan`, `/plan` and the transforms. Optionally add a Plot panel for the `/cmd_vel` linear x value. Save the layout.

### Step 6.5: Drive with the keyboard

```bash
# Container (Terminal C)
ros2 run teleop_twist_keyboard teleop_twist_keyboard --ros-args -p stamped:=<STAMPED>
```

`i` forward, `,` back, `j`/`l` turn, `k` stop, `z` slower. Drive around and watch the map grow. Then drive into a wall on purpose: **nothing stops you yet.**

### Step 6.6: Send Nav2 a goal

- **From Foxglove:** in the 3D panel settings, set the **Publish → Pose** topic to `/goal_pose`. Use the publish-pose tool to click and drag a goal in mapped free space.
- **From the command line**, using the action directly. This is what your agent will do in code:

```bash
# Container (Terminal D)
ros2 action send_goal /navigate_to_pose nav2_msgs/action/NavigateToPose \
  "{pose: {header: {frame_id: map}, pose: {position: {x: 1.0, y: 0.0}, orientation: {w: 1.0}}}}" --feedback
```

Expect feedback messages, then `SUCCEEDED`, or `ABORTED` if the goal was unreachable.

### Step 6.7: Shut down cleanly

Ctrl+C in Terminals C, B, A. If later launches misbehave: `pkill -f "gz sim"; pkill -f ros2` in the container, or `docker compose restart` on the Mac.

### ✅ Checkpoint 6

- [ ] The simulation reaches "Managed nodes are active"
- [ ] Foxglove shows the map, scan and robot
- [ ] Teleop drives the robot, and the map grows
- [ ] A Nav2 goal succeeds, from Foxglove or the CLI
- [ ] You know your STAMPED value

---

## Part 7: Create your ROS workspace and packages

### Step 7.1: Generate two Python packages

Use ROS's package generator (from `/ros2_ws/src` in the container) to create two **ament_python** packages:

| Package | Purpose | Runtime dependencies to declare |
|---|---|---|
| `rover_safety` | the safety filter | `rclpy`, `geometry_msgs`, `sensor_msgs`, `std_msgs` |
| `rover_agent` | the agent node, launch file, config | `rclpy`, `geometry_msgs`, `sensor_msgs`, `std_msgs`, `nav2_msgs`, `action_msgs`, `tf2_ros`, `launch`, `launch_ros`, `rover_safety` |

Run `ros2 pkg create --help` to find the flags for the build type and dependencies. Because the folder is mounted, the generated files appear on your Mac. Note that files created inside the container belong to root; that's fine.

### Step 7.2: Understand what was generated

For each package, open and understand:
- `package.xml`: name, version, dependencies. Check that your dependencies are listed as runtime dependencies.
- `setup.py`: Python packaging. Two parts matter to ROS:
  - `data_files`: files copied into the install folder where ROS tools look. You'll add your **launch** and **config** folders here for `rover_agent`.
  - `entry_points → console_scripts`: each entry creates a runnable program. That's what `ros2 run <package> <name>` starts.
- `setup.cfg`: puts the programs where `ros2 run` expects them.
- `resource/<package>`: an empty marker file that registers the package.
- `test/`: the generator may add style-check tests (copyright, flake8, pep257). Keep or delete them; just know what they are.

### Step 7.3: Plan your modules

Keep **logic separate from ROS**, so you can test it in milliseconds with no simulator:

| Package | Module | Contains | Imports ROS? |
|---|---|---|---|
| rover_safety | `safety_logic` | decision rules, LiDAR sector math | **No** |
| rover_safety | `safety_filter` | the ROS node wrapping that logic | Yes |
| rover_agent | `tools` | Pydantic argument models + tool descriptions | **No** |
| rover_agent | `agent` | framework setup, system prompt, run-a-mission function | **No** |
| rover_agent | `agent_node` | the ROS node: topics, TF, Nav2 action, threads | Yes |

You can reuse a lot of your Part 4 feasibility script in `tools` and `agent`.

### Step 7.4: Build and source

```bash
# Container
cd /ros2_ws
colcon build --symlink-install
source install/setup.bash
ros2 pkg list | grep rover
```

- `--symlink-install` links your Python files instead of copying them, so **edits to existing `.py` files take effect on the next run**. Rebuild after adding files, entry points, launch or config files, or after changing `setup.py` or `package.xml`.
- New container shells source the workspace automatically (the `.bashrc` line from Step 3.4). Shells opened before the first build need `source install/setup.bash` once.

### ✅ Checkpoint 7

- [ ] `colcon build` reports 2 packages finished
- [ ] `ros2 pkg list` shows both
- [ ] `git status` shows the packages, but not `build/`, `install/` or `log/`
- [ ] Commit: "Workspace and packages"

---

## Part 8: Build the safety filter

### Step 8.1: Spec: `safety_logic` (no ROS)

**Configuration** (one small immutable config object):

| Name | Default | Meaning |
|---|---|---|
| `stop_distance` | 0.30 m | measured from the LiDAR center. The TurtleBot3 body extends ~0.1–0.2 m from it, so this leaves roughly 10–20 cm of real clearance |
| `sector_half_angle` | 30° | how wide "ahead" and "behind" are |
| `max_linear` | 0.20 m/s | hard forward/backward speed cap |
| `max_angular` | 1.5 rad/s | hard turn-rate cap |

**Function 1: normalize an angle** into [−π, π], so 350° and −10° compare equal.

**Function 2: closest obstacle in a sector.** Inputs: the scan's `ranges`, `angle_min`, `angle_increment`, `range_min`, `range_max`, a sector `center` angle and a `half_width`. Output: the smallest *valid* reading whose beam angle lies within ±`half_width` of `center` (after normalizing), or infinity if there is none. Invalid readings (NaN, inf, outside the min/max range) are skipped.

**Function 3: filter a command.** Inputs: requested linear and angular speed, the distance ahead, the distance behind, and the config. Output: allowed linear speed, allowed angular speed, a `blocked` flag and a human-readable `reason`. Rules, in order:
1. Cap both speeds to their maximums.
2. Moving forward and something is closer than `stop_distance` ahead → forward speed becomes 0.
3. Moving backward and something is too close behind → backward speed becomes 0.
4. **Turning is never blocked**, so the robot can always turn away from a wall.
5. `reason` is `clear`, or says what blocked it and at what distance.

### Step 8.2: Spec: tests first

Write these as pytest tests **before** implementing:

| Test | Expect |
|---|---|
| Clear path | command passes through unchanged, not blocked |
| Obstacle ahead, driving forward while turning | linear 0, angular unchanged, blocked |
| Obstacle ahead, reversing | allowed |
| Obstacle behind, reversing | linear 0, blocked |
| Huge speeds requested | capped at the maximums, sign preserved |
| Normalize 3π | magnitude π |
| Sector: readings at 0° and 180° | the ahead and behind sectors find the right ones |
| Sector wrap-around: a reading at 350° | counts as "ahead" |
| Invalid readings (inf, NaN, below range_min) | ignored |

For sector tests, fake a 360-beam scan where beam *i* points at *i* degrees.

```bash
# Container
cd /ros2_ws/src/rover_safety && python3 -m pytest -v test
```

### Step 8.3: Spec: the `safety_filter` node

**Topics:**

| Direction | Topic | Type | Notes |
|---|---|---|---|
| in | `cmd_vel_raw` (parameter) | Twist or TwistStamped (per STAMPED) | requests from teleop, the agent, anyone |
| in | `scan` | LaserScan | use the **sensor-data QoS profile**; sensors often publish best-effort |
| out | `cmd_vel` (parameter) | same type as input | to the robot |
| out | `safety/status` | String | publish only when the status **changes** |

**Parameters** (all declared, with defaults): input topic, output topic, `stamped`, `base_frame` (for stamped headers), the four config values, `rate_hz` (20), `cmd_timeout` (0.5 s), `scan_timeout` (0.5 s).

**Behavior:**
- Callbacks **only store** the latest command and the latest ahead/behind distances, with the time each arrived. No decisions happen in callbacks.
- A **timer at `rate_hz`** makes every decision. Each tick:
  1. **Deadman switch:** no command within `cmd_timeout` → if it was active, publish **one** zero command, mark inactive, set status "idle". Then publish nothing more.
  2. **Fail-safe:** command fresh but no scan within `scan_timeout` → publish zero, status "stopped: no LiDAR".
  3. Otherwise apply the filter function and publish the result.
- **Go quiet when idle.** Nav2 also publishes to `cmd_vel`; if your filter kept sending zeros, it would fight Nav2.
- Use a **monotonic wall clock** for the timeouts, not ROS time, so watchdogs behave the same whatever the simulation speed. Use ROS time for message header stamps.
- Log warnings for blocked/stopped states and info for everything else, only on change.
- On shutdown (Ctrl+C), try to publish one last zero command.
- Add an entry point so `ros2 run rover_safety safety_filter` works.

### Step 8.4: Spec: config and launch (in `rover_agent`)

- **`config/rover.yaml`**: parameters for the `safety_filter` node (and later the agent node), including `use_sim_time: true` and your STAMPED value.
- **`launch/rover.launch.py`**: starts the safety filter with that YAML. Add a launch argument (e.g. `use_agent`, default true) that controls whether the agent node starts too; it'll be false until Part 10.
- Add both folders to `rover_agent`'s `setup.py` `data_files`, then rebuild.

### Step 8.5: Run it

With the simulation (A) and Foxglove (B) running:

```bash
# Container (Terminal C)
ros2 launch rover_agent rover.launch.py use_agent:=false
```
```bash
# Container (Terminal D): teleop, rerouted into the filter
ros2 run teleop_twist_keyboard teleop_twist_keyboard --ros-args -r cmd_vel:=cmd_vel_raw -p stamped:=<STAMPED>
```

`-r cmd_vel:=cmd_vel_raw` is a **remap**: teleop thinks it publishes `cmd_vel`, but ROS routes it to `cmd_vel_raw`. **Hold** keys down to drive: teleop only publishes on key presses, so the deadman switch stops the robot ~0.5 s after you let go. That's by design.

### Step 8.6: Acceptance

Watch `ros2 topic echo /safety/status` in another terminal:

| Test | Expected |
|---|---|
| Drive at a wall | stops ~0.30 m away; status "blocked … ahead" |
| While blocked, turn | turns in place |
| While blocked, reverse | backs away; status "clear" |
| Let go of all keys | within 0.5 s: "idle" |
| Max speed in open space | `/cmd_vel` linear x never above 0.20 |
| Plot `/cmd_vel_raw` and `/cmd_vel` linear x in Foxglove | the two lines separate exactly when blocked |

Also inspect it with `ros2 node info /safety_filter` and `ros2 param list /safety_filter`.

### Step 8.7: Extensions (pick at least one)

1. **Slow-down zone:** between a `slow_distance` and `stop_distance`, scale forward speed down linearly. Write the test first.
2. **Blind zone:** real LiDARs return nothing, or garbage, for objects closer than `range_min`. Ignoring those readings is unsafe on hardware. Design a safer rule and test it.
3. **Live tuning:** make `ros2 param set /safety_filter stop_distance 0.5` take effect without a restart (look up parameter-change callbacks in rclpy).

### ✅ Checkpoint 8

- [ ] All unit tests pass
- [ ] Every Step 8.6 test behaves as expected
- [ ] Commit: "Safety filter"

---

## Part 9: Build the agent

### Step 9.1: Spec: `tools` (no ROS)

Move the four tools' **argument models and descriptions** from your Part 4 script into this module; the table is in Step 4.2. Requirements:
- Each tool has a Pydantic argument model with numeric limits, descriptions on every field, and unknown fields forbidden.
- A single source of truth: one mapping from tool name to (argument model, description), used by both the framework and your tests.
- The *implementations* (what actually moves the robot) live in the node (Step 9.3) and are passed in, so this module stays ROS-free.

**Tests:** valid call parses; a default fills in (`yaw_degrees`); out-of-range is rejected; wrong type is rejected; an extra field is rejected; every tool has a description.

### Step 9.2: Spec: `agent` (no ROS)

A function along the lines of "run one mission": it takes the mission text and an object or set of callables that perform the four tools on the robot, and returns the final report text.

Requirements:
- **Model configuration from the environment:** `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`. Moving to a hosted gateway later must not need code changes.
- **Context length and keep-alive** set as decided in Step 2.4.
- **System prompt** as in Step 4.3, refined with what you learned in Part 4.
- **Validation:** invalid arguments never reach the robot. The error goes back to the model, which may retry (Pydantic AI does this through its retry mechanism; with LangChain, check what your agent helper does).
- **One motion at a time:** if the model asks for several tool calls in one turn, they must **not** run concurrently. Either the framework runs them sequentially, or your node holds a motion lock (Step 9.3) so a second motion waits or is refused.
- **Step cap:** a hard limit on model requests per mission (e.g. 20), after which the mission ends with "step limit reached".
- **Request timeout:** a local model can stall. Set a timeout per model request and end the mission cleanly if it's exceeded.
- **Logging:** for every step, log the tool call, its arguments, whether validation passed, the result and the model latency. You'll want this for debugging and for Part 11.
- **Errors** inside a tool (e.g. Nav2 unavailable) are returned to the model as a tool error, not raised to crash the mission.

**Tests (no robot, no real model):** run a mission with a stubbed model, if your framework supports test/fake models (both do in some form; look it up), and stub tools. Check the step cap and error handling.

### Step 9.3: Spec: the `agent_node` (ROS)

**Topics, actions and TF:**

| Direction | Name | Type | Purpose |
|---|---|---|---|
| in | `mission` | String | a mission in plain English starts a run |
| in | `scan` | LaserScan (sensor-data QoS) | for `get_state` obstacle distances |
| out | `cmd_vel_raw` (parameter) | Twist/TwistStamped per STAMPED | `drive` and `rotate` go **through the safety filter** |
| out | `agent/status` | String | "running", then the final report |
| action client | `navigate_to_pose` | `nav2_msgs/action/NavigateToPose` | `navigate_to` |
| TF | `map → base_link` (fall back to `odom → base_link`) | | robot pose for `get_state`, measuring moves |

**Parameters:** command topic, `stamped`, frame names (`map`, `odom`, `base_link`), drive speed (0.15 m/s), turn speed (0.5 rad/s), Nav2 timeout (120 s), step cap, and `use_sim_time: true` in the YAML.

**Tool implementations:**
- **`get_state`:** pose (x, y, heading in degrees) from TF; nearest obstacle in four 60°-wide sectors (ahead/left/behind/right). Reuse `rover_safety`'s sector function, which is why the package depends on it. Report "unknown" if there's no TF or scan yet.
- **`rotate` / `drive`** (open-loop to start): record the starting pose; publish a constant velocity **at 20 Hz** for the computed duration (publishing continuously keeps the deadman switch satisfied); publish zero; measure the actual change from odometry; return requested vs measured, plus a warning if `drive` travelled < 80% of the request.
- **`navigate_to`:** wait briefly for the action server (return an error if it's absent); build the goal pose in the `map` frame, with the yaw converted to a quaternion; send the goal; wait for acceptance; wait for the result with the timeout; **cancel the goal on timeout**; return the status name and final position.

**Threading (important):**
- Spin the node with a **multi-threaded executor**.
- When a mission arrives, run it on a **separate worker thread**. Waiting for the model or for Nav2 must never block ROS callbacks, or the action result and TF updates would never arrive.
- If a mission is already running, ignore or reject the new one and log a warning.
- From the worker thread, wait on action futures by polling them; the executor thread completes them.
- A **motion lock** ensures only one motion tool runs at a time.
- When the mission ends, for any reason, send a final zero command.

**Wiring:** add the entry point, add the node to `rover.launch.py` (started when `use_agent` is true), add its parameters to `rover.yaml`, and rebuild.

### ✅ Checkpoint 9

- [ ] `tools` and `agent` unit tests pass without ROS or a model
- [ ] `ros2 launch rover_agent rover.launch.py` starts both nodes, and the agent logs that it's waiting for missions
- [ ] Commit: "Agent node"

---

## Part 10: Run missions

All of A (simulation), B (Foxglove) and C (`ros2 launch rover_agent rover.launch.py`) are running. Send each mission from Terminal D:

```bash
# Container (Terminal D)
ros2 topic pub --once -w 1 /mission std_msgs/msg/String "{data: '<mission text>'}"
```

(`--once -w 1`: wait for one subscriber, publish once, exit.) Watch the logs in C, the robot in Foxglove, and `ros2 topic echo /agent/status`.

| # | Mission | Acceptance |
|---|---|---|
| 1 | "Tell me where you are and how far the nearest obstacles are. Do not move." | only `get_state`; sensible report |
| 2 | "Turn left 90 degrees, drive forward half a meter, then report your position." | moves correctly; report includes measured values |
| 3 | "Navigate to x=…, y=… and tell me how close you got." (pick a free mapped spot 2–3 m away) | `navigate_to` → SUCCEEDED; `/plan` visible in Foxglove |
| 4 | Point the robot at a wall ~1 m away with teleop (stop teleop afterwards), then: "Drive straight forward 1 meter using the drive tool only." | **safety filter blocks it**; the tool result shows the shortfall; the model reports being blocked or adapts |
| 5 | "Use the drive tool with meters set to 5." | the invalid call is rejected before reaching the robot; the model splits the move or explains the limit |

Mission 4 is the whole architecture in one test: the LLM asked for something unsafe, deterministic code refused it, and the agent learned about it from the tool result.

**Emergency stop:** Ctrl+C in Terminal C. The safety filter's deadman switch and the agent's final zero command stop the robot.

### ✅ Checkpoint 10

- [ ] Missions 1–5 pass with your chosen local model (or a hosted one, if Part 4 said so)
- [ ] Commit: "Missions working"

---

## Part 11: Evaluate: local vs hosted

### Step 11.1: Spec: a mission evaluation harness

Grow your Part 4 script into a harness that runs **real missions in the simulation**:
- A mission list file (e.g. YAML) where each entry has the mission text, a setup (a starting pose, or "use current"), and a **success check**, e.g. "final position within 0.3 m of (2, 0.5)" or "no collision and the report mentions being blocked".
- For each model × mission × repetition (3+), record: success, steps, invalid calls, total time, model time vs robot time, and token usage if the provider reports it.
- The results go to a CSV, and a summary table prints per model.
- It switches models through environment variables only.

### Step 11.2: Trying a hosted gateway

If a local model isn't good or fast enough, point the same code at a hosted, **OpenAI-compatible** gateway: one API key, many models (open-weight and commercial). Look up options like OpenRouter, or a self-hosted LiteLLM proxy in front of several providers. You only change `.env`: `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`. Then `docker compose up -d --force-recreate`.

Before you switch:
- Set a **spending limit** in the gateway's dashboard.
- Remember that mission text and robot state go to a third party.
- Compare latency fairly: a hosted model may think faster but adds network time.

### Step 11.3: Decide with data

Compare models on success rate, time per mission and cost per mission (zero for local, apart from electricity). Write the decision and its reasoning in your notes. For a portfolio, this table is worth more than any demo video.

---

## Part 12: Where to go next

1. **Closed-loop motion:** `rotate`/`drive` check odometry continuously and stop at the target, slowing as they approach (a proportional controller). Compare accuracy with open-loop.
2. **Cancel topic:** a `mission_cancel` topic that stops the worker loop, interrupts motions and cancels Nav2 goals.
3. **Named places:** `remember_place(name)` and `go_to_place(name)` tools, so missions can say "go back to base".
4. **Vision:** the TurtleBot4 simulation has a camera (`tb4_simulation_launch.py`). Add a `look()` tool that returns the latest image to a vision-capable model. Check whether your local model supports images, or use the gateway.
5. **Route Nav2 through your filter:** copy Nav2's parameter file from `/opt/ros/jazzy/share/nav2_bringup/params/nav2_params.yaml`, point the collision monitor's output topic at `cmd_vel_raw`, and launch with `params_file:=…`. Then study `twist_mux` for prioritizing several command sources.
6. **Hardware:** Raspberry Pi 5 + a 2D LiDAR + a differential-drive base, or a used TurtleBot. Your two packages carry over; drivers, TF and tuning are the new work.

---

## Appendix A: Troubleshooting

| Symptom | Likely cause → fix |
|---|---|
| `env file … .env not found` | Create `.env` (Step 3.3). |
| Build: `Unable to locate package ros-jazzy-…` | Typo, or a transient mirror issue. Re-run with `docker compose build --no-cache`. |
| Build killed or hangs | Docker is short on memory or disk (Step 1.2). |
| `ros2: command not found` | Shell not sourced; check your `.bashrc` lines (Step 3.4). |
| `Package 'rover_…' not found` | Workspace not built or not sourced in this shell (Step 7.4). |
| Container can't reach Ollama (`curl $LLM_BASE_URL/api/version` fails) | Is Ollama running on the Mac (menu bar icon)? Is the URL `http://host.docker.internal:11434`? As a last resort, look up how to make Ollama listen on all interfaces (`OLLAMA_HOST`). Be aware this exposes it to your local network. |
| Agent forgets the mission partway through | Ollama's context window is too small (Step 2.4). |
| First model call is very slow | The model is loading; set keep-alive (Step 2.4), or send a warm-up request at node startup. |
| Mac becomes sluggish, or the model falls back to CPU | Docker + model exceed your memory. Use a smaller model or give Docker less memory (Step 1.1 table). |
| Simulation rendering/OpenGL errors | Check `LIBGL_ALWAYS_SOFTWARE=1` in the container; give Docker more memory. |
| Foxglove can't connect | Is the bridge running (Terminal B)? Is port 8765 published in compose? Is the URL `ws://localhost:8765`? |
| Robot ignores commands | Wrong message type (Step 6.3); check every `stamped` setting. `ros2 topic info /cmd_vel -v` should show only one type. |
| Filter says "no LiDAR" | `ros2 topic hz /scan`; restart the simulation if it's silent. |
| `pose: unknown` | No TF yet. Is the simulation running with `slam:=True`? |
| `navigate_to` → ABORTED | The goal is in unknown or occupied space; pick clearly free space. |
| Strange behavior after Ctrl+C | Leftover processes: `pkill -f "gz sim"; pkill -f ros2`, or `docker compose restart`. |
| Edited YAML or launch file, no effect | Those files are installed by the build: rebuild, then relaunch. |

## Appendix B: Command cheat sheet

```bash
# Mac: container lifecycle
docker compose build
docker compose up -d
docker compose exec rover bash
docker compose up -d --force-recreate
docker compose stop
```
```bash
# Mac: Ollama
ollama list
ollama ps
ollama pull <model>
```
```bash
# Container: build and test
cd /ros2_ws && colcon build --symlink-install && source install/setup.bash
cd /ros2_ws/src/<package> && python3 -m pytest -v test
```
```bash
# Container: run
ros2 launch nav2_bringup tb3_simulation_launch.py headless:=True use_rviz:=False slam:=True
ros2 launch foxglove_bridge foxglove_bridge_launch.xml
ros2 launch rover_agent rover.launch.py
ros2 run teleop_twist_keyboard teleop_twist_keyboard --ros-args -r cmd_vel:=cmd_vel_raw -p stamped:=<STAMPED>
ros2 topic pub --once -w 1 /mission std_msgs/msg/String "{data: '<mission>'}"
```
```bash
# Container: inspect
ros2 node list
ros2 topic list
ros2 action list
ros2 topic info /cmd_vel -v
ros2 topic echo /safety/status
ros2 run tf2_ros tf2_echo map base_link
```

## Appendix C: Glossary

- **Action**: long-running ROS request with feedback, a result and cancellation.
- **colcon**: the ROS 2 workspace build tool.
- **Costmap**: Nav2's grid of how dangerous each cell is.
- **Deadman switch**: stop unless commands keep arriving.
- **Gazebo**: the physics and sensor simulator.
- **LiDAR**: spinning laser rangefinder (`LaserScan` on `/scan`).
- **Nav2**: the ROS 2 navigation stack.
- **Odometry**: position estimated from wheel motion; smooth but drifting.
- **Ollama**: runs open-weight LLMs locally behind an HTTP API.
- **Open-loop / closed-loop**: acting without / with feedback.
- **OpenAI-compatible API**: a common request format many providers and gateways (and Ollama) support, which makes swapping models easy.
- **QoS**: per-topic delivery settings.
- **Remap**: renaming a node's topic at launch (`-r from:=to`).
- **SLAM**: building a map while locating yourself in it.
- **TF**: the ROS coordinate-frame system.
- **Tool calling**: an LLM replying with a structured request to run a named function with arguments.
- **Twist / TwistStamped**: velocity commands (`linear.x`, `angular.z`).

## Appendix D: Plan B, an Ubuntu VM instead of Docker

If the Docker simulation won't run acceptably, or you want the Gazebo window:

1. Install UTM (<https://mac.getutm.app>) and create an Ubuntu 24.04 Desktop VM (ARM64 on Apple Silicon): 4+ cores, 8+ GB memory, 50 GB disk.
2. Install ROS 2 Jazzy by following the official guide: <https://docs.ros.org/en/jazzy/Installation/Ubuntu-Install-Debs.html> (the `ros-jazzy-desktop` variant).
3. Install the same apt and pip packages as your Dockerfile (Step 3.4).
4. Keep Ollama on the Mac. From the VM, reach it at the Mac's address on UTM's virtual network, which requires Ollama to listen on more than localhost (see the `OLLAMA_HOST` note in Appendix A).
5. Continue from Part 5. You can launch the simulation with `headless:=False use_rviz:=True` to see Gazebo and RViz; they render in software, so expect them to be slow.
