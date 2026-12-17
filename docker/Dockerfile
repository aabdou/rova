FROM ros:jazzy
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y \
      ros-jazzy-navigation2 \
      ros-jazzy-nav2-bringup \
      'ros-jazzy-nav2-minimal-tb*' \
      ros-jazzy-slam-toolbox \
      ros-jazzy-teleop-twist-keyboard \
      ros-jazzy-foxglove-bridge \
      python3-pip python3-pytest python3-colcon-common-extensions curl \
    && rm -rf /var/lib/apt/lists/*
RUN pip3 install --no-cache-dir --break-system-packages \
      "pydantic>=2,<3" langchain langchain-ollama
RUN echo 'source /opt/ros/jazzy/setup.bash' >> /root/.bashrc && \
    echo '[ -f /ros2_ws/install/setup.bash ] && source /ros2_ws/install/setup.bash' >> /root/.bashrc
WORKDIR /ros2_ws