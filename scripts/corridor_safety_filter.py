#!/usr/bin/env python3
"""Deterministic depth safety layer for YOPO in narrow corridors."""
import copy
import math
import sys

import numpy as np
import rospy
from cv_bridge import CvBridge
from nav_msgs.msg import Odometry
from sensor_msgs.msg import Image
from std_msgs.msg import Float32MultiArray

sys.path.insert(0, rospy.get_param('~yopo_module_root', '/home/lcy/YOPO/YOPO'))
from control_msg import PositionCommand


class CorridorSafetyFilter(object):
    def __init__(self):
        self.target_altitude = rospy.get_param('~target_altitude', 5.0)
        self.min_altitude = rospy.get_param('~min_altitude', 4.0)
        self.max_altitude = rospy.get_param('~max_altitude', 6.5)
        self.slow_distance = rospy.get_param('~slow_distance', 4.0)
        self.stop_distance = rospy.get_param('~stop_distance', 1.5)
        self.side_depth_max = rospy.get_param('~side_depth_max', 10.0)
        self.max_lateral_offset = rospy.get_param('~max_lateral_offset', 1.2)
        self.max_lateral_velocity = rospy.get_param('~max_lateral_velocity', 0.35)
        self.depth_timeout = rospy.get_param('~depth_timeout', 0.5)
        self.bridge = CvBridge()
        self.odom = None
        self.depth_stamp = rospy.Time(0)
        self.front = self.side_depth_max
        self.left = self.side_depth_max
        self.right = self.side_depth_max

        self.command_pub = rospy.Publisher(rospy.get_param('~output_command_topic'), PositionCommand, queue_size=1)
        self.diagnostics_pub = rospy.Publisher(rospy.get_param('~diagnostics_topic'), Float32MultiArray, queue_size=1)
        rospy.Subscriber(rospy.get_param('~input_command_topic'), PositionCommand, self.command_cb, queue_size=1)
        rospy.Subscriber(rospy.get_param('~depth_topic'), Image, self.depth_cb, queue_size=1, buff_size=2**24)
        rospy.Subscriber(rospy.get_param('~odom_topic'), Odometry, self.odom_cb, queue_size=1)

    def odom_cb(self, msg):
        self.odom = msg

    @staticmethod
    def valid_percentile(image, percentile, maximum):
        finite = image[np.isfinite(image)]
        values = finite[(finite > 0.25) & (finite < maximum)]
        return float(np.percentile(values, percentile)) if values.size else maximum

    def depth_cb(self, msg):
        try:
            image = self.bridge.imgmsg_to_cv2(msg, desired_encoding='passthrough').astype(np.float32)
            if msg.encoding == '16UC1':
                image *= 0.001
            height, width = image.shape[:2]
            vertical = image[int(height * 0.28):int(height * 0.72)]
            self.left = self.valid_percentile(vertical[:, int(width * 0.08):int(width * 0.43)], 20, self.side_depth_max)
            self.right = self.valid_percentile(vertical[:, int(width * 0.57):int(width * 0.92)], 20, self.side_depth_max)
            center = vertical[:, int(width * 0.35):int(width * 0.65)]
            self.front = self.valid_percentile(center, 10, self.side_depth_max)
            self.depth_stamp = rospy.Time.now()
        except Exception as exc:
            rospy.logwarn_throttle(2.0, 'Corridor depth processing failed: %s', exc)

    def depth_is_fresh(self):
        return self.depth_stamp != rospy.Time(0) and (rospy.Time.now() - self.depth_stamp).to_sec() < self.depth_timeout

    def yaw(self):
        if self.odom is None:
            return 0.0
        q = self.odom.pose.pose.orientation
        return math.atan2(2.0 * (q.w * q.z + q.x * q.y),
                          1.0 - 2.0 * (q.y * q.y + q.z * q.z))

    def command_cb(self, source):
        if rospy.is_shutdown():
            return
        command = copy.deepcopy(source)
        lateral_offset = 0.0
        speed_scale = 1.0

        if self.depth_is_fresh() and self.odom is not None:
            imbalance = np.clip((self.left - self.right) / self.side_depth_max, -1.0, 1.0)
            lateral_offset = float(imbalance * self.max_lateral_offset)
            lateral_velocity = float(imbalance * self.max_lateral_velocity)
            yaw = self.yaw()
            world_left_x, world_left_y = -math.sin(yaw), math.cos(yaw)
            command.position.x += world_left_x * lateral_offset
            command.position.y += world_left_y * lateral_offset
            command.velocity.x += world_left_x * lateral_velocity
            command.velocity.y += world_left_y * lateral_velocity

            if self.front < self.slow_distance:
                span = max(self.slow_distance - self.stop_distance, 0.1)
                speed_scale = float(np.clip((self.front - self.stop_distance) / span, 0.15, 1.0))
                current = self.odom.pose.pose.position
                command.position.x = current.x + speed_scale * (command.position.x - current.x)
                command.position.y = current.y + speed_scale * (command.position.y - current.y)
                command.velocity.x *= speed_scale
                command.velocity.y *= speed_scale

        raw_z = command.position.z
        command.position.z = min(max(raw_z, self.min_altitude), self.max_altitude)
        if raw_z >= self.max_altitude:
            command.velocity.z = min(command.velocity.z, 0.0)
            command.acceleration.z = min(command.acceleration.z, 0.0)
        elif raw_z <= self.min_altitude:
            command.velocity.z = max(command.velocity.z, 0.0)
            command.acceleration.z = max(command.acceleration.z, 0.0)

        try:
            self.command_pub.publish(command)
            self.diagnostics_pub.publish(Float32MultiArray(
                data=[self.front, self.left, self.right, lateral_offset, speed_scale]))
        except rospy.ROSException:
            if not rospy.is_shutdown():
                raise
        rospy.loginfo_throttle(2.0, 'Corridor front=%.2f left=%.2f right=%.2f offset=%.2f scale=%.2f',
                               self.front, self.left, self.right, lateral_offset, speed_scale)


if __name__ == '__main__':
    rospy.init_node('corridor_safety_filter')
    CorridorSafetyFilter()
    rospy.spin()
