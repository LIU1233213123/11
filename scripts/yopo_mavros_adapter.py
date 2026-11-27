#!/usr/bin/env python3
"""Bridge YOPO PositionCommand trajectories to PX4 Offboard setpoints."""
import math
import sys

import rospy
from geometry_msgs.msg import PoseStamped
from mavros_msgs.msg import ParamValue, PositionTarget, State
from mavros_msgs.srv import CommandBool, ParamSet, SetMode

sys.path.insert(0, rospy.get_param('~yopo_module_root', '/home/lcy/YOPO/YOPO'))
from control_msg import PositionCommand


class YopoMavrosAdapter(object):
    def __init__(self):
        self.takeoff_altitude = rospy.get_param('~takeoff_altitude', 5.0)
        self.takeoff_tolerance = rospy.get_param('~takeoff_tolerance', 0.5)
        self.min_altitude = rospy.get_param('~min_altitude', 3.0)
        self.max_altitude = rospy.get_param('~max_altitude', 8.0)
        self.command_timeout = rospy.get_param('~command_timeout', 0.5)
        self.auto_start = rospy.get_param('~auto_start', False)
        self.state = State()
        self.pose = None
        self.command = None
        self.command_stamp = rospy.Time(0)
        self.hold_x = None
        self.hold_y = None
        self.hold_z = None
        self.connected_since = rospy.Time(0)

        rospy.Subscriber(rospy.get_param('~state_topic'), State, self.state_cb, queue_size=1)
        rospy.Subscriber(rospy.get_param('~pose_topic'), PoseStamped, self.pose_cb, queue_size=1)
        rospy.Subscriber(rospy.get_param('~yopo_command_topic'), PositionCommand, self.command_cb, queue_size=1)
        self.pub = rospy.Publisher(rospy.get_param('~setpoint_raw_topic'), PositionTarget, queue_size=20)
        self.set_mode = rospy.ServiceProxy(rospy.get_param('~set_mode_service'), SetMode)
        self.arm = rospy.ServiceProxy(rospy.get_param('~arming_service'), CommandBool)
        self.set_param = rospy.ServiceProxy(rospy.get_param('~param_set_service'), ParamSet)

    def state_cb(self, msg):
        if msg.connected and not self.state.connected:
            self.connected_since = rospy.Time.now()
        elif not msg.connected:
            self.connected_since = rospy.Time(0)
        self.state = msg

    def pose_cb(self, msg):
        self.pose = msg
        if self.hold_x is None:
            self.hold_x = msg.pose.position.x
            self.hold_y = msg.pose.position.y
            self.hold_z = msg.pose.position.z

    def command_cb(self, msg):
        if msg.trajectory_flag == msg.TRAJECTORY_STATUS_READY and self.command_is_finite(msg):
            self.command = msg
            self.command_stamp = rospy.Time.now()

    @staticmethod
    def command_is_finite(msg):
        values = [msg.position.x, msg.position.y, msg.position.z,
                  msg.velocity.x, msg.velocity.y, msg.velocity.z,
                  msg.acceleration.x, msg.acceleration.y, msg.acceleration.z,
                  msg.yaw, msg.yaw_dot]
        return all(math.isfinite(value) for value in values)

    def command_is_fresh(self):
        return (self.command is not None and self.command_stamp != rospy.Time(0) and
                (rospy.Time.now() - self.command_stamp).to_sec() < self.command_timeout)

    def position_hold(self, z=None):
        msg = PositionTarget()
        msg.header.stamp = rospy.Time.now()
        msg.coordinate_frame = PositionTarget.FRAME_LOCAL_NED
        msg.type_mask = (PositionTarget.IGNORE_VX | PositionTarget.IGNORE_VY | PositionTarget.IGNORE_VZ |
                         PositionTarget.IGNORE_AFX | PositionTarget.IGNORE_AFY | PositionTarget.IGNORE_AFZ |
                         PositionTarget.IGNORE_YAW_RATE)
        if self.pose is not None:
            msg.position.x = self.pose.pose.position.x if self.hold_x is None else self.hold_x
            msg.position.y = self.pose.pose.position.y if self.hold_y is None else self.hold_y
            msg.position.z = self.hold_z if z is None else z
        else:
            msg.position.z = self.takeoff_altitude if z is None else z
        return msg

    def yopo_setpoint(self):
        cmd = self.command
        msg = PositionTarget()
        msg.header.stamp = rospy.Time.now()
        msg.coordinate_frame = PositionTarget.FRAME_LOCAL_NED
        msg.type_mask = 0
        msg.position.x = cmd.position.x
        msg.position.y = cmd.position.y
        msg.position.z = cmd.position.z
        msg.velocity.x = cmd.velocity.x
        msg.velocity.y = cmd.velocity.y
        msg.velocity.z = cmd.velocity.z
        msg.acceleration_or_force.x = cmd.acceleration.x
        msg.acceleration_or_force.y = cmd.acceleration.y
        msg.acceleration_or_force.z = cmd.acceleration.z
        msg.yaw = cmd.yaw
        msg.yaw_rate = cmd.yaw_dot

        raw_z = msg.position.z
        msg.position.z = min(max(raw_z, self.min_altitude), self.max_altitude)
        measured_z = self.pose.pose.position.z if self.pose is not None else raw_z
        if raw_z >= self.max_altitude or measured_z >= self.max_altitude:
            msg.velocity.z = min(msg.velocity.z, 0.0)
            msg.acceleration_or_force.z = min(msg.acceleration_or_force.z, 0.0)
        elif raw_z <= self.min_altitude or measured_z <= self.min_altitude:
            msg.velocity.z = max(msg.velocity.z, 0.0)
            msg.acceleration_or_force.z = max(msg.acceleration_or_force.z, 0.0)

        # A stale/empty YOPO trajectory must hover at its last accepted target.
        self.hold_x = msg.position.x
        self.hold_y = msg.position.y
        self.hold_z = msg.position.z
        return msg

    def configure_offboard_exception(self):
        try:
            response = self.set_param('COM_RCL_EXCEPT', ParamValue(integer=4, real=0.0))
            return response.success
        except rospy.ServiceException:
            return False

    def run(self):
        rate = rospy.Rate(20)
        warmup = 0
        configured = False
        last_param_request = rospy.Time(0)
        last_mode_request = rospy.Time.now()
        while not rospy.is_shutdown():
            airborne = self.pose is not None and self.pose.pose.position.z >= self.takeoff_altitude - self.takeoff_tolerance
            if airborne and self.command_is_fresh():
                target = self.yopo_setpoint()
            else:
                target = self.position_hold(self.takeoff_altitude if not airborne else None)
            self.pub.publish(target)

            now = rospy.Time.now()
            connection_ready = (self.connected_since != rospy.Time(0) and
                                (now - self.connected_since).to_sec() >= 10.0)
            if (self.state.connected and connection_ready and not configured and
                    (now - last_param_request).to_sec() > 2.0):
                configured = self.configure_offboard_exception()
                last_param_request = now
                if configured:
                    rospy.loginfo('PX4 Offboard RC-loss exception configured for YOPO')

            if self.state.connected and warmup < 100:
                warmup += 1
            elif (self.auto_start and configured and self.command_is_fresh() and
                  (now - last_mode_request).to_sec() > 5.0):
                try:
                    if self.state.mode != 'OFFBOARD':
                        response = self.set_mode(custom_mode='OFFBOARD')
                        rospy.loginfo('YOPO OFFBOARD request: mode_sent=%s', response.mode_sent)
                    elif not self.state.armed:
                        response = self.arm(True)
                        rospy.loginfo('YOPO arming request: success=%s', response.success)
                except rospy.ServiceException as exc:
                    rospy.logwarn('YOPO flight-mode request failed: %s', exc)
                last_mode_request = now

            rospy.loginfo_throttle(2.0, 'YOPO mode=%s armed=%s command_ok=%s airborne=%s',
                                   self.state.mode, self.state.armed, self.command_is_fresh(), airborne)
            try:
                rate.sleep()
            except rospy.ROSInterruptException:
                break


if __name__ == '__main__':
    rospy.init_node('yopo_mavros_adapter')
    YopoMavrosAdapter().run()
