#!/usr/bin/env python3
"""Record pose, front depth and controller state for later plotting."""
import csv
import math
import os
import numpy as np
import rospy
from geometry_msgs.msg import PoseStamped
from mavros_msgs.msg import PositionTarget, State
from nav_msgs.msg import Odometry
from sensor_msgs.msg import Image
from std_msgs.msg import Float32MultiArray
from cv_bridge import CvBridge


class Recorder(object):
    def __init__(self):
        self.path = rospy.get_param('~record_path', '/tmp/obstacle_avoidance_run.csv')
        self.depth_topic = rospy.get_param('~depth_topic', '/iris_0/realsense/depth_camera/depth/image_raw')
        self.pose = None
        self.odom = None
        self.state = State()
        self.raw_setpoint = None
        self.position_setpoint = None
        self.safety_diagnostics = [float('nan')] * 5
        self.depth = float('inf')
        self.bridge = CvBridge()
        folder = os.path.dirname(self.path)
        if folder and not os.path.isdir(folder):
            os.makedirs(folder)
        self.file = open(self.path, 'w')
        self.writer = csv.writer(self.file)
        self.writer.writerow([
            'time', 'x', 'y', 'z', 'vx', 'vy', 'vz', 'speed',
            'front_distance', 'armed', 'offboard',
            'setpoint_x', 'setpoint_y', 'setpoint_z',
            'setpoint_vx', 'setpoint_vy', 'setpoint_vz',
            'corridor_front', 'corridor_left', 'corridor_right',
            'lateral_correction', 'speed_scale'
        ])
        rospy.Subscriber(rospy.get_param('~pose_topic', '/iris_0/mavros/local_position/pose'), PoseStamped, self.pose_cb, queue_size=1)
        rospy.Subscriber(rospy.get_param('~odom_topic', '/iris_0/mavros/local_position/odom'), Odometry, self.odom_cb, queue_size=1)
        rospy.Subscriber(rospy.get_param('~state_topic', '/iris_0/mavros/state'), State, self.state_cb, queue_size=1)
        rospy.Subscriber(rospy.get_param('~raw_setpoint_topic', '/iris_0/mavros/setpoint_raw/local'), PositionTarget, self.raw_setpoint_cb, queue_size=1)
        rospy.Subscriber(rospy.get_param('~position_setpoint_topic', '/iris_0/mavros/setpoint_position/local'), PoseStamped, self.position_setpoint_cb, queue_size=1)
        rospy.Subscriber(rospy.get_param('~safety_diagnostics_topic', '/corridor_safety/diagnostics'), Float32MultiArray, self.safety_diagnostics_cb, queue_size=1)
        rospy.Subscriber(self.depth_topic, Image, self.depth_cb, queue_size=1, buff_size=2**24)
        rospy.on_shutdown(self.close)

    def pose_cb(self, msg):
        self.pose = msg

    def odom_cb(self, msg):
        self.odom = msg

    def state_cb(self, msg):
        self.state = msg

    def raw_setpoint_cb(self, msg):
        self.raw_setpoint = msg

    def position_setpoint_cb(self, msg):
        self.position_setpoint = msg

    def safety_diagnostics_cb(self, msg):
        if len(msg.data) >= 5:
            self.safety_diagnostics = list(msg.data[:5])

    def depth_cb(self, msg):
        try:
            image = self.bridge.imgmsg_to_cv2(msg, desired_encoding='passthrough')
            h, w = image.shape[:2]
            roi = image[int(h*.325):int(h*.675), int(w*.35):int(w*.65)].astype('float32')
            if msg.encoding == '16UC1':
                roi *= 0.001
            depth_min = rospy.get_param('~depth_min', 0.5)
            depth_max = rospy.get_param('~depth_max', 18.0)
            values = np.nan_to_num(roi, nan=depth_max, posinf=depth_max, neginf=depth_max)
            values[(values < depth_min) | (values > depth_max)] = depth_max
            self.depth = float(np.percentile(values, rospy.get_param('~depth_percentile', 10.0))) if values.size else float('inf')
        except Exception as exc:
            rospy.logwarn_throttle(2.0, 'Recorder depth failed: %s', exc)

    def close(self):
        self.file.close()

    def run(self):
        rate = rospy.Rate(20)
        while not rospy.is_shutdown():
            if self.pose is not None:
                p = self.pose.pose.position
                velocity = self.odom.twist.twist.linear if self.odom is not None else None
                vx, vy, vz = ((velocity.x, velocity.y, velocity.z) if velocity is not None else
                              (float('nan'), float('nan'), float('nan')))
                speed = math.sqrt(vx * vx + vy * vy + vz * vz) if velocity is not None else float('nan')
                if self.raw_setpoint is not None:
                    sp = self.raw_setpoint.position
                    sv = self.raw_setpoint.velocity
                    sp_values = (sp.x, sp.y, sp.z, sv.x, sv.y, sv.z)
                elif self.position_setpoint is not None:
                    sp = self.position_setpoint.pose.position
                    sp_values = (sp.x, sp.y, sp.z, 0.0, 0.0, 0.0)
                else:
                    sp_values = (float('nan'),) * 6
                self.writer.writerow([
                    rospy.Time.now().to_sec(), p.x, p.y, p.z, vx, vy, vz, speed,
                    self.depth if math.isfinite(self.depth) else 'inf',
                    int(self.state.armed), int(self.state.mode == 'OFFBOARD')
                ] + list(sp_values) + self.safety_diagnostics)
                self.file.flush()
            try:
                rate.sleep()
            except rospy.ROSInterruptException:
                break


if __name__ == '__main__':
    rospy.init_node('flight_recorder')
    Recorder().run()
