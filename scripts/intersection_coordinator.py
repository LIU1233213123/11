#!/usr/bin/env python3
"""Two-UAV intersection coordinator using TTC/CPA conflict prediction."""
import csv
import math
import os
from collections import deque

import numpy as np
import rospy
from geometry_msgs.msg import PoseStamped
from mavros_msgs.msg import PositionTarget, State
from mavros_msgs.srv import CommandBool, ParamSet, SetMode
from mavros_msgs.msg import ParamValue
from nav_msgs.msg import Odometry
from std_msgs.msg import Float32MultiArray, String


class Vehicle(object):
    def __init__(self, namespace, spawn, route_velocity):
        self.namespace = namespace
        self.spawn = np.asarray(spawn, dtype=float)
        self.route_velocity = np.asarray(route_velocity, dtype=float)
        self.state = State()
        self.pose = None
        self.odom = None
        self.connected_since = rospy.Time(0)
        self.publisher = rospy.Publisher('/{}/mavros/setpoint_raw/local'.format(namespace),
                                         PositionTarget, queue_size=20)
        self.set_mode = rospy.ServiceProxy('/{}/mavros/set_mode'.format(namespace), SetMode)
        self.arm = rospy.ServiceProxy('/{}/mavros/cmd/arming'.format(namespace), CommandBool)
        self.set_param = rospy.ServiceProxy('/{}/mavros/param/set'.format(namespace), ParamSet)
        rospy.Subscriber('/{}/mavros/state'.format(namespace), State, self.state_cb, queue_size=1)
        rospy.Subscriber('/{}/mavros/local_position/pose'.format(namespace), PoseStamped,
                         self.pose_cb, queue_size=1)
        rospy.Subscriber('/{}/mavros/local_position/odom'.format(namespace), Odometry,
                         self.odom_cb, queue_size=1)

    def state_cb(self, message):
        if message.connected and not self.state.connected:
            self.connected_since = rospy.Time.now()
        elif not message.connected:
            self.connected_since = rospy.Time(0)
        self.state = message

    def pose_cb(self, message):
        self.pose = message

    def odom_cb(self, message):
        self.odom = message

    def local_position(self):
        if self.pose is None:
            return np.zeros(3)
        p = self.pose.pose.position
        return np.asarray([p.x, p.y, p.z])

    def world_position(self):
        return self.spawn + self.local_position()

    def velocity(self):
        if self.odom is None:
            return np.zeros(3)
        v = self.odom.twist.twist.linear
        body_velocity = np.asarray([v.x, v.y, v.z])
        q = self.odom.pose.pose.orientation
        yaw = math.atan2(2.0 * (q.w * q.z + q.x * q.y),
                         1.0 - 2.0 * (q.y * q.y + q.z * q.z))
        rotation = np.asarray([[math.cos(yaw), -math.sin(yaw), 0.0],
                               [math.sin(yaw), math.cos(yaw), 0.0],
                               [0.0, 0.0, 1.0]])
        return rotation.dot(body_velocity)

    def configure_rc_exception(self):
        try:
            return self.set_param('COM_RCL_EXCEPT',
                                  ParamValue(integer=4, real=0.0)).success
        except rospy.ServiceException:
            return False

    @staticmethod
    def target(position=None, velocity=None, yaw=0.0):
        message = PositionTarget()
        message.header.stamp = rospy.Time.now()
        message.coordinate_frame = PositionTarget.FRAME_LOCAL_NED
        message.type_mask = (PositionTarget.IGNORE_AFX | PositionTarget.IGNORE_AFY |
                             PositionTarget.IGNORE_AFZ | PositionTarget.IGNORE_YAW_RATE)
        if position is None:
            message.type_mask |= (PositionTarget.IGNORE_PX | PositionTarget.IGNORE_PY)
            message.position.z = 5.0
        else:
            message.type_mask |= (PositionTarget.IGNORE_VX | PositionTarget.IGNORE_VY |
                                  PositionTarget.IGNORE_VZ)
            message.position.x, message.position.y, message.position.z = position
        if velocity is not None:
            message.velocity.x, message.velocity.y, message.velocity.z = velocity
        message.yaw = yaw
        return message


class IntersectionCoordinator(object):
    NORMAL = 'NORMAL'
    WARNING = 'WARNING'
    YIELD = 'YIELD'
    EMERGENCY = 'EMERGENCY'
    RECOVERY = 'RECOVERY'
    COMPLETE = 'COMPLETE'

    def __init__(self):
        self.auto_start = rospy.get_param('~auto_start', False)
        self.coordination_enabled = rospy.get_param('~coordination_enabled', True)
        self.cruise_speed = rospy.get_param('~cruise_speed', 1.2)
        self.takeoff_altitude = rospy.get_param('~takeoff_altitude', 5.0)
        self.takeoff_tolerance = rospy.get_param('~takeoff_tolerance', 0.35)
        self.route_length = rospy.get_param('~route_length', 24.0)
        self.warning_ttc = rospy.get_param('~warning_ttc', 8.0)
        self.warning_cpa = rospy.get_param('~warning_cpa', 4.0)
        self.emergency_distance = rospy.get_param('~emergency_distance', 2.5)
        self.recovery_clearance = rospy.get_param('~recovery_clearance', 5.0)
        self.intersection_clear_position = rospy.get_param('~intersection_clear_position', 3.5)
        self.vehicle_yaws = [rospy.get_param('~uav0_yaw', -math.pi / 4.0),
                             rospy.get_param('~uav1_yaw', math.pi / 2.0)]
        self.measurement_delay = max(0.0, rospy.get_param('~measurement_delay', 0.0))
        self.position_noise_std = max(0.0, rospy.get_param('~position_noise_std', 0.0))
        self.velocity_noise_std = max(0.0, rospy.get_param('~velocity_noise_std', 0.0))
        self.disturbance_seed = int(rospy.get_param('~disturbance_seed', 0))
        self.random = np.random.RandomState(self.disturbance_seed)
        self.observation_buffer = deque(maxlen=1200)
        self.vehicles = [
            Vehicle('iris_0', (-12.0, 0.0, 0.0), (self.cruise_speed, 0.0, 0.0)),
            Vehicle('iris_1', (0.0, -12.0, 0.0), (0.0, self.cruise_speed, 0.0)),
        ]
        self.phase = 'TAKEOFF'
        self.conflict_state = self.NORMAL
        self.state_enter_time = rospy.Time.now()
        self.configured = [False, False]
        self.last_param_request = [rospy.Time(0), rospy.Time(0)]
        self.warmup = 0
        self.last_mode_request = rospy.Time(0)
        self.start_time = None
        self.yield_start = None
        self.total_yield_time = 0.0
        self.minimum_separation = float('inf')
        self.visual_track = [0.0] * 10
        self.state_pub = rospy.Publisher('/intersection/conflict_state', String, queue_size=1)
        self.diagnostics_pub = rospy.Publisher('/intersection/diagnostics', Float32MultiArray,
                                               queue_size=1)
        rospy.Subscriber('/iris_0/dynamic_tracker/track', Float32MultiArray,
                         self.visual_track_cb, queue_size=2)
        self.setup_recorder()
        rospy.on_shutdown(self.close)

    def setup_recorder(self):
        path = rospy.get_param('~record_path', '/tmp/intersection_run.csv')
        folder = os.path.dirname(path)
        if folder and not os.path.isdir(folder):
            os.makedirs(folder)
        self.file = open(path, 'w')
        self.writer = csv.writer(self.file)
        self.writer.writerow([
            'time', 'phase', 'conflict_state', 'uav0_x', 'uav0_y', 'uav0_z',
            'uav0_vx', 'uav0_vy', 'uav0_vz', 'uav1_x', 'uav1_y', 'uav1_z',
            'uav1_vx', 'uav1_vy', 'uav1_vz', 'separation', 'horizontal_separation',
            'ttc', 'cpa', 'uav0_command_speed', 'uav1_command_speed', 'yield_time',
            'vision_detected', 'vision_bearing', 'vision_range', 'vision_bearing_rate',
            'vision_range_rate', 'vision_ttc', 'vision_confidence', 'vision_u',
            'vision_v', 'vision_area', 'decision_separation', 'decision_ttc',
            'decision_cpa', 'measurement_delay', 'position_noise_std',
            'velocity_noise_std'
        ])

    def visual_track_cb(self, message):
        if len(message.data) >= 10:
            self.visual_track = list(message.data[:10])

    def close(self):
        if getattr(self, 'file', None) and not self.file.closed:
            self.file.close()

    def set_conflict_state(self, new_state):
        if new_state == self.conflict_state:
            return
        now = rospy.Time.now()
        if self.conflict_state == self.YIELD and self.yield_start is not None:
            self.total_yield_time += (now - self.yield_start).to_sec()
            self.yield_start = None
        if new_state == self.YIELD:
            self.yield_start = now
        rospy.loginfo('Intersection state %s -> %s', self.conflict_state, new_state)
        self.conflict_state = new_state
        self.state_enter_time = now

    @staticmethod
    def metrics_from_relative(relative_position, relative_velocity):
        horizontal_position = relative_position[:2]
        horizontal_velocity = relative_velocity[:2]
        speed_squared = float(np.dot(horizontal_velocity, horizontal_velocity))
        if speed_squared < 1e-4:
            ttc = float('inf')
            cpa = float(np.linalg.norm(horizontal_position))
        else:
            ttc = max(0.0, -float(np.dot(horizontal_position, horizontal_velocity)) / speed_squared)
            cpa = float(np.linalg.norm(horizontal_position + ttc * horizontal_velocity))
        separation = float(np.linalg.norm(relative_position))
        horizontal = float(np.linalg.norm(horizontal_position))
        return separation, horizontal, ttc, cpa

    def relative_state(self):
        relative_position = self.vehicles[1].world_position() - self.vehicles[0].world_position()
        relative_velocity = self.vehicles[1].velocity() - self.vehicles[0].velocity()
        return relative_position, relative_velocity

    def observed_conflict_metrics(self, now, relative_position, relative_velocity):
        stamp = now.to_sec()
        self.observation_buffer.append((stamp, relative_position.copy(), relative_velocity.copy()))
        target_stamp = stamp - self.measurement_delay
        selected = self.observation_buffer[0]
        for snapshot in reversed(self.observation_buffer):
            if snapshot[0] <= target_stamp:
                selected = snapshot
                break
        observed_position = selected[1].copy()
        observed_velocity = selected[2].copy()
        if self.position_noise_std > 0.0:
            observed_position += self.random.normal(0.0, self.position_noise_std, 3)
        if self.velocity_noise_std > 0.0:
            observed_velocity += self.random.normal(0.0, self.velocity_noise_std, 3)
        return self.metrics_from_relative(observed_position, observed_velocity)

    def update_state_machine(self, separation, ttc, cpa):
        if self.conflict_state == self.COMPLETE:
            return
        priority_x = self.vehicles[0].world_position()[0]
        if separation < self.emergency_distance:
            self.set_conflict_state(self.EMERGENCY)
        elif self.conflict_state == self.EMERGENCY:
            if separation >= self.recovery_clearance:
                self.set_conflict_state(self.RECOVERY)
        elif priority_x > self.intersection_clear_position:
            self.set_conflict_state(self.RECOVERY)
        elif self.conflict_state in (self.YIELD, self.RECOVERY):
            return
        elif self.conflict_state == self.WARNING:
            if (rospy.Time.now() - self.state_enter_time).to_sec() >= 1.0:
                self.set_conflict_state(self.YIELD)
        elif ttc <= self.warning_ttc and cpa <= self.warning_cpa:
            self.set_conflict_state(self.WARNING)

    def route_commands(self):
        speed0 = self.cruise_speed
        speed1 = self.cruise_speed
        if self.conflict_state == self.WARNING:
            speed1 *= 0.45
        elif self.conflict_state == self.YIELD:
            speed1 = 0.0
        elif self.conflict_state == self.EMERGENCY:
            speed0 = speed1 = 0.0
        elif self.conflict_state == self.RECOVERY:
            speed1 = self.cruise_speed
        if self.vehicles[0].local_position()[0] >= self.route_length:
            speed0 = 0.0
        if self.vehicles[1].local_position()[1] >= self.route_length:
            speed1 = 0.0
        command0 = self.vehicles[0].target(velocity=(speed0, 0.0, 0.0),
                                          yaw=self.vehicle_yaws[0])
        command1 = self.vehicles[1].target(velocity=(0.0, speed1, 0.0),
                                          yaw=self.vehicle_yaws[1])
        command0.position.z = command1.position.z = self.takeoff_altitude
        return command0, command1, speed0, speed1

    def record(self, truth, decision, speeds):
        if self.start_time is None:
            return
        separation, horizontal, ttc, cpa = truth
        now = rospy.Time.now()
        elapsed = (now - self.start_time).to_sec()
        values = [elapsed, self.phase, self.conflict_state]
        for vehicle in self.vehicles:
            values.extend(vehicle.world_position())
            values.extend(vehicle.velocity())
        yield_time = self.total_yield_time
        if self.yield_start is not None:
            yield_time += (now - self.yield_start).to_sec()
        values.extend([separation, horizontal, ttc if math.isfinite(ttc) else 999.0,
                       cpa, speeds[0], speeds[1], yield_time] + self.visual_track)
        decision_separation, _, decision_ttc, decision_cpa = decision
        values.extend([decision_separation,
                       decision_ttc if math.isfinite(decision_ttc) else 999.0,
                       decision_cpa, self.measurement_delay, self.position_noise_std,
                       self.velocity_noise_std])
        self.writer.writerow(values)
        self.file.flush()

    def run(self):
        rate = rospy.Rate(20)
        while not rospy.is_shutdown():
            now = rospy.Time.now()
            connected = all(vehicle.state.connected for vehicle in self.vehicles)
            for index, vehicle in enumerate(self.vehicles):
                connection_ready = (vehicle.connected_since != rospy.Time(0) and
                                    (now - vehicle.connected_since).to_sec() >= 10.0)
                if (connection_ready and not self.configured[index] and
                        (now - self.last_param_request[index]).to_sec() > 2.0):
                    self.configured[index] = vehicle.configure_rc_exception()
                    self.last_param_request[index] = now

            takeoff_commands = [vehicle.target(position=(0.0, 0.0, self.takeoff_altitude),
                                                       yaw=self.vehicle_yaws[index])
                                for index, vehicle in enumerate(self.vehicles)]
            airborne = all(vehicle.pose is not None and
                           vehicle.local_position()[2] >= self.takeoff_altitude - self.takeoff_tolerance
                           for vehicle in self.vehicles)

            if self.phase == 'TAKEOFF':
                commands = takeoff_commands
                speeds = (0.0, 0.0)
                if airborne:
                    self.phase = 'ROUTE'
                    self.start_time = now
                    rospy.loginfo('Both vehicles airborne; starting intersection route')
            else:
                relative_position, relative_velocity = self.relative_state()
                truth = self.metrics_from_relative(relative_position, relative_velocity)
                decision = self.observed_conflict_metrics(now, relative_position,
                                                          relative_velocity)
                separation, horizontal, ttc, cpa = truth
                decision_separation, _, decision_ttc, decision_cpa = decision
                self.minimum_separation = min(self.minimum_separation, separation)
                if self.phase == 'ROUTE':
                    if self.coordination_enabled:
                        self.update_state_machine(decision_separation, decision_ttc,
                                                  decision_cpa)
                    route = self.route_commands()
                    commands, speeds = route[:2], route[2:]
                    if (self.vehicles[0].local_position()[0] >= self.route_length and
                            self.vehicles[1].local_position()[1] >= self.route_length):
                        self.phase = self.COMPLETE
                        self.set_conflict_state(self.COMPLETE)
                if self.phase == self.COMPLETE:
                    commands = [vehicle.target(position=tuple(vehicle.local_position()),
                                                       yaw=self.vehicle_yaws[index])
                                for index, vehicle in enumerate(self.vehicles)]
                    speeds = (0.0, 0.0)
                self.state_pub.publish(self.conflict_state)
                self.diagnostics_pub.publish(Float32MultiArray(
                    data=[separation, horizontal, ttc if math.isfinite(ttc) else 999.0,
                          cpa, speeds[0], speeds[1], decision_separation,
                          decision_ttc if math.isfinite(decision_ttc) else 999.0,
                          decision_cpa]))
                self.record(truth, decision, speeds)

            for vehicle, command in zip(self.vehicles, commands):
                vehicle.publisher.publish(command)

            if connected and self.warmup < 120:
                self.warmup += 1
            elif (self.auto_start and all(self.configured) and
                  (now - self.last_mode_request).to_sec() > 5.0):
                for vehicle in self.vehicles:
                    try:
                        if vehicle.state.mode != 'OFFBOARD':
                            vehicle.set_mode(custom_mode='OFFBOARD')
                        elif not vehicle.state.armed:
                            vehicle.arm(True)
                    except rospy.ServiceException as exc:
                        rospy.logwarn('Multi-UAV mode request failed: %s', exc)
                self.last_mode_request = now

            rospy.loginfo_throttle(2.0, 'phase=%s state=%s connected=%s airborne=%s',
                                   self.phase, self.conflict_state, connected, airborne)
            try:
                rate.sleep()
            except rospy.ROSInterruptException:
                break


if __name__ == '__main__':
    rospy.init_node('intersection_coordinator')
    IntersectionCoordinator().run()

