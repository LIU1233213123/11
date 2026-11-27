#!/usr/bin/env python3
"""Minimal depth-based Offboard controller with a deterministic safety fallback."""
from __future__ import print_function
import math
import numpy as np
import rospy
from cv_bridge import CvBridge, CvBridgeError
from geometry_msgs.msg import PoseStamped
from mavros_msgs.msg import ParamValue, State
from mavros_msgs.srv import CommandBool, ParamSet, SetMode
from sensor_msgs.msg import Image


class DepthReactiveOffboard(object):
    def __init__(self):
        self.depth_topic = rospy.get_param('~depth_topic', '/iris_0/realsense/depth_camera/depth/image_raw')
        self.state_topic = rospy.get_param('~state_topic', '/iris_0/mavros/state')
        self.pose_topic = rospy.get_param('~pose_topic', '/iris_0/mavros/local_position/pose')
        self.setpoint_topic = rospy.get_param('~setpoint_topic', '/iris_0/mavros/setpoint_position/local')
        self.safe_distance = rospy.get_param('~safe_distance', 3.0)
        self.clear_distance = rospy.get_param('~clear_distance', 3.5)
        self.forward_speed = rospy.get_param('~forward_speed', 1.0)
        self.avoid_speed = rospy.get_param('~avoid_speed', 0.8)
        self.recovery_speed = rospy.get_param('~recovery_speed', 0.3)
        self.depth_max = rospy.get_param('~depth_max', 18.0)
        self.depth_min = rospy.get_param('~depth_min', 0.5)
        self.depth_percentile = rospy.get_param('~depth_percentile', 10.0)
        self.center_width_ratio = rospy.get_param('~center_width_ratio', 0.30)
        self.center_height_ratio = rospy.get_param('~center_height_ratio', 0.35)
        self.avoid_duration = rospy.get_param('~avoid_duration', 2.0)
        self.depth_timeout = rospy.get_param('~depth_timeout', 1.0)
        self.auto_start = rospy.get_param('~auto_start', False)
        self.goal_x = rospy.get_param('~goal_x', 30.0)
        self.goal_y = rospy.get_param('~goal_y', 0.0)
        self.goal_z = rospy.get_param('~goal_z', 5.0)
        self.state = State()
        self.pose = None
        self.front_distance = float('inf')
        self.last_depth_time = rospy.Time(0)
        self.avoid_until = rospy.Time(0)
        self.command_x = None
        self.command_y = None
        self.control_period = 0.05
        self.bridge = CvBridge()
        self.pub = rospy.Publisher(self.setpoint_topic, PoseStamped, queue_size=20)
        rospy.Subscriber(self.state_topic, State, self.state_cb, queue_size=1)
        rospy.Subscriber(self.pose_topic, PoseStamped, self.pose_cb, queue_size=1)
        rospy.Subscriber(self.depth_topic, Image, self.depth_cb, queue_size=1, buff_size=2**24)
        self.set_mode = rospy.ServiceProxy(rospy.get_param('~set_mode_service', '/iris_0/mavros/set_mode'), SetMode)
        self.arm = rospy.ServiceProxy(rospy.get_param('~arming_service', '/iris_0/mavros/cmd/arming'), CommandBool)
        self.set_param = rospy.ServiceProxy(rospy.get_param('~param_set_service', '/iris_0/mavros/param/set'), ParamSet)

    def configure_sitl_failsafe(self):
        """Ignore missing RC only while in Offboard, matching XTDrone's controller."""
        try:
            response = self.set_param('COM_RCL_EXCEPT', ParamValue(integer=4, real=0.0))
            if response.success:
                rospy.loginfo('PX4 COM_RCL_EXCEPT=%d configured for Offboard SITL', response.value.integer)
                return True
            else:
                rospy.logwarn_throttle(5.0, 'Waiting for MAVROS parameter synchronization')
        except rospy.ServiceException as exc:
            rospy.logwarn_throttle(5.0, 'Could not configure PX4 Offboard RC exception: %s', exc)
        return False

    def state_cb(self, msg):
        self.state = msg

    def pose_cb(self, msg):
        self.pose = msg

    def depth_cb(self, msg):
        try:
            image = self.bridge.imgmsg_to_cv2(msg, desired_encoding='passthrough')
            h, w = image.shape[:2]
            x0, x1 = int(w * (0.5 - self.center_width_ratio / 2.0)), int(w * (0.5 + self.center_width_ratio / 2.0))
            y0, y1 = int(h * (0.5 - self.center_height_ratio / 2.0)), int(h * (0.5 + self.center_height_ratio / 2.0))
            roi = image[y0:y1, x0:x1]
            values = roi.astype('float32')
            if msg.encoding == '16UC1':
                values *= 0.001
            values = np.nan_to_num(values, nan=self.depth_max, posinf=self.depth_max, neginf=self.depth_max)
            values[(values < self.depth_min) | (values > self.depth_max)] = self.depth_max
            self.front_distance = float(np.percentile(values, self.depth_percentile)) if values.size else float('inf')
            self.last_depth_time = rospy.Time.now()
            if (self.pose is not None and
                    self.pose.pose.position.z >= self.goal_z - 0.5 and
                    self.front_distance < self.safe_distance):
                self.avoid_until = rospy.Time.now() + rospy.Duration(self.avoid_duration)
        except (CvBridgeError, ValueError, IndexError) as exc:
            rospy.logwarn_throttle(2.0, 'Depth conversion failed: %s', exc)

    def make_setpoint(self):
        msg = PoseStamped()
        msg.header.stamp = rospy.Time.now()
        msg.pose.orientation.w = 1.0
        if self.pose is None:
            msg.pose.position.z = self.goal_z
            return msg
        if self.command_x is None:
            self.command_x = self.pose.pose.position.x
            self.command_y = self.pose.pose.position.y
        msg.pose.position.x = self.command_x
        msg.pose.position.y = self.command_y
        msg.pose.position.z = self.goal_z
        # Take off vertically before enabling horizontal obstacle avoidance.
        if self.pose.pose.position.z < self.goal_z - 0.5:
            return msg
        if not self.depth_is_fresh():
            return msg
        if rospy.Time.now() < self.avoid_until:
            # Local ENU y is left; negative y is a rightward sidestep.
            self.command_y -= self.avoid_speed * self.control_period
        else:
            self.command_x = min(self.goal_x, self.command_x + self.forward_speed * self.control_period)
            lateral_error = self.goal_y - self.command_y
            recovery_step = self.recovery_speed * self.control_period
            self.command_y += max(-recovery_step, min(recovery_step, lateral_error))
        msg.pose.position.x = self.command_x
        msg.pose.position.y = self.command_y
        return msg

    def depth_is_fresh(self):
        return self.last_depth_time != rospy.Time(0) and (rospy.Time.now() - self.last_depth_time).to_sec() < self.depth_timeout

    def run(self):
        rate = rospy.Rate(20)
        warmup = 0
        last_request = rospy.Time.now()
        last_param_request = rospy.Time(0)
        failsafe_configured = False
        while not rospy.is_shutdown():
            target = self.make_setpoint()
            self.pub.publish(target)
            if (self.state.connected and not failsafe_configured and
                    (rospy.Time.now() - last_param_request).to_sec() > 2.0):
                failsafe_configured = self.configure_sitl_failsafe()
                last_param_request = rospy.Time.now()
            if self.state.connected and warmup < 100:
                warmup += 1
            elif (self.auto_start and failsafe_configured and self.depth_is_fresh() and
                    self.state.connected and (rospy.Time.now() - last_request).to_sec() > 5.0):
                if self.state.mode != 'OFFBOARD':
                    try:
                        response = self.set_mode(custom_mode='OFFBOARD')
                        rospy.loginfo('OFFBOARD request sent: mode_sent=%s', response.mode_sent)
                    except rospy.ServiceException as exc:
                        rospy.logwarn('OFFBOARD request failed: %s', exc)
                elif not self.state.armed:
                    try:
                        response = self.arm(True)
                        rospy.loginfo('Arming request sent: success=%s result=%d', response.success, response.result)
                    except rospy.ServiceException as exc:
                        rospy.logwarn('Arming request failed: %s', exc)
                last_request = rospy.Time.now()
            rospy.loginfo_throttle(2.0, 'mode=%s armed=%s depth_ok=%s front=%.2fm avoid=%s', self.state.mode, self.state.armed, self.depth_is_fresh(), self.front_distance, rospy.Time.now() < self.avoid_until)
            try:
                rate.sleep()
            except rospy.ROSInterruptException:
                break


if __name__ == '__main__':
    rospy.init_node('depth_reactive_offboard')
    DepthReactiveOffboard().run()
