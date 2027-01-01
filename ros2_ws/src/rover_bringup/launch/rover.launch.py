"""Starts Rova's own nodes. The simulator, Foxglove and the keyboard run separately."""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description():
    # Where the build puts this package's files
    folder = get_package_share_directory("rover_bringup")
    settings_file = os.path.join(folder, "config", "rover.yaml")

    return LaunchDescription([
        Node(
            package="rover_safety",
            executable="safety_filter",
            parameters=[settings_file],
            output="screen",  # print its messages in this tab
        ),
    ])
