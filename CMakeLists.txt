cmake_minimum_required(VERSION 3.0.2)
project(obstacle_avoidance)

find_package(catkin REQUIRED COMPONENTS
  rospy sensor_msgs nav_msgs geometry_msgs mavros_msgs cv_bridge std_msgs
)

catkin_package()

catkin_install_python(PROGRAMS
  scripts/depth_reactive_offboard.py
  scripts/dynamic_depth_tracker.py
  scripts/corridor_safety_filter.py
  scripts/flight_recorder.py
  scripts/intersection_coordinator.py
  scripts/yopo_mavros_adapter.py
  scripts/yopo_planner_node.py
  DESTINATION ${CATKIN_PACKAGE_BIN_DESTINATION}
)

install(DIRECTORY launch config tools
  DESTINATION ${CATKIN_PACKAGE_SHARE_DESTINATION}
)
