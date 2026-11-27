#!/usr/bin/env python3
"""Track compact moving obstacles from a monocular depth stream with a Kalman filter."""
import math

import cv2
import numpy as np
import rospy
from cv_bridge import CvBridge
from sensor_msgs.msg import CameraInfo, Image
from std_msgs.msg import Float32MultiArray


class DynamicDepthTracker(object):
    def __init__(self):
        self.minimum_depth = rospy.get_param('~minimum_depth', 0.5)
        self.maximum_depth = rospy.get_param('~maximum_depth', 18.0)
        self.foreground_margin = rospy.get_param('~foreground_margin', 0.55)
        self.background_kernel = rospy.get_param('~background_kernel', 51)
        self.minimum_area = rospy.get_param('~minimum_area', 18)
        self.maximum_area = rospy.get_param('~maximum_area', 1800)
        self.maximum_aspect_ratio = rospy.get_param('~maximum_aspect_ratio', 4.0)
        self.association_gate = rospy.get_param('~association_gate', 2.5)
        self.track_timeout = rospy.get_param('~track_timeout', 0.8)
        self.publish_annotated = rospy.get_param('~publish_annotated', False)
        self.bridge = CvBridge()
        self.fx = None
        self.cx = None
        self.last_stamp = None
        self.last_measurement_stamp = rospy.Time(0)
        self.initialized = False
        # State: bearing, range, bearing rate, range rate.
        self.state = np.zeros((4, 1), dtype=np.float64)
        self.covariance = np.diag([0.08, 2.0, 0.5, 4.0]).astype(np.float64)
        self.process_noise = np.diag([0.002, 0.08, 0.04, 0.5]).astype(np.float64)
        self.measurement_noise = np.diag([0.008, 0.35]).astype(np.float64)
        self.track_pub = rospy.Publisher(rospy.get_param('~track_topic'), Float32MultiArray,
                                         queue_size=2)
        self.annotated_pub = rospy.Publisher(rospy.get_param('~annotated_topic'), Image,
                                             queue_size=1)
        rospy.Subscriber(rospy.get_param('~camera_info_topic'), CameraInfo,
                         self.camera_info_cb, queue_size=1)
        rospy.Subscriber(rospy.get_param('~depth_topic'), Image, self.depth_cb,
                         queue_size=1, buff_size=2**24)

    def camera_info_cb(self, message):
        self.fx = float(message.K[0]) if message.K[0] > 0 else None
        self.cx = float(message.K[2]) if message.K[2] > 0 else None

    def predict(self, dt):
        transition = np.asarray([[1.0, 0.0, dt, 0.0],
                                 [0.0, 1.0, 0.0, dt],
                                 [0.0, 0.0, 1.0, 0.0],
                                 [0.0, 0.0, 0.0, 1.0]])
        self.state = transition.dot(self.state)
        self.covariance = transition.dot(self.covariance).dot(transition.T) + self.process_noise * max(dt, 0.02)

    def correct(self, bearing, distance):
        measurement = np.asarray([[bearing], [distance]])
        observation = np.asarray([[1.0, 0.0, 0.0, 0.0],
                                  [0.0, 1.0, 0.0, 0.0]])
        innovation = measurement - observation.dot(self.state)
        innovation_covariance = observation.dot(self.covariance).dot(observation.T) + self.measurement_noise
        gain = self.covariance.dot(observation.T).dot(np.linalg.inv(innovation_covariance))
        self.state += gain.dot(innovation)
        self.covariance = (np.eye(4) - gain.dot(observation)).dot(self.covariance)

    def bearing_from_pixel(self, u, width):
        fx = self.fx if self.fx is not None else width / (2.0 * math.tan(math.radians(60.0) / 2.0))
        cx = self.cx if self.cx is not None else width / 2.0
        return math.atan2(u - cx, fx)

    def candidates(self, depth):
        height, width = depth.shape
        with np.errstate(invalid='ignore'):
            valid = (np.isfinite(depth) & (depth >= self.minimum_depth) &
                     (depth <= self.maximum_depth))
        filled = np.where(valid, depth, self.maximum_depth).astype(np.float32)
        # A compact obstacle is closer than the farthest surface in its neighborhood.
        # Large static structures are rejected later by component area and shape.
        kernel_size = max(3, int(self.background_kernel) | 1)
        background_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE,
                                                       (kernel_size, kernel_size))
        local_background = cv2.dilate(filled, background_kernel)
        foreground = (valid & (filled < local_background - self.foreground_margin)).astype(np.uint8) * 255
        foreground[:int(height * 0.12), :] = 0
        foreground[int(height * 0.88):, :] = 0
        foreground = cv2.morphologyEx(foreground, cv2.MORPH_OPEN,
                                      cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
        foreground = cv2.morphologyEx(foreground, cv2.MORPH_CLOSE,
                                      cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5)))
        count, labels, stats, centroids = cv2.connectedComponentsWithStats(foreground, 8)
        output = []
        for label in range(1, count):
            x, y, box_width, box_height, area = stats[label]
            if area < self.minimum_area or area > self.maximum_area:
                continue
            aspect = max(box_width / max(box_height, 1), box_height / max(box_width, 1))
            if aspect > self.maximum_aspect_ratio:
                continue
            values = depth[(labels == label) & valid]
            if values.size < self.minimum_area:
                continue
            u, v = centroids[label]
            distance = float(np.percentile(values, 35))
            bearing = self.bearing_from_pixel(u, width)
            centrality = abs(u - width / 2.0) / (width / 2.0)
            compactness = float(area) / max(box_width * box_height, 1)
            confidence = float(np.clip(0.55 * compactness + 0.45 * (1.0 - centrality), 0.0, 1.0))
            output.append((bearing, distance, confidence, float(u), float(v), float(area),
                           (int(x), int(y), int(box_width), int(box_height))))
        return output, foreground

    def choose_candidate(self, candidates):
        if not candidates:
            return None
        if not self.initialized:
            return max(candidates, key=lambda item: item[2] / max(item[1], 1.0))
        predicted_bearing, predicted_range = self.state[0, 0], self.state[1, 0]
        scored = []
        for candidate in candidates:
            bearing_error = (candidate[0] - predicted_bearing) / 0.18
            range_error = (candidate[1] - predicted_range) / 2.0
            distance = math.sqrt(bearing_error ** 2 + range_error ** 2)
            if distance <= self.association_gate:
                scored.append((distance - 0.25 * candidate[2], candidate))
        return min(scored, key=lambda item: item[0])[1] if scored else None

    def publish(self, detected, candidate, message, depth, mask):
        bearing, distance, bearing_rate, range_rate = self.state[:, 0]
        ttc = distance / max(-range_rate, 1e-3) if range_rate < -0.05 else 999.0
        confidence = candidate[2] if candidate is not None else 0.0
        u = candidate[3] if candidate is not None else -1.0
        v = candidate[4] if candidate is not None else -1.0
        area = candidate[5] if candidate is not None else 0.0
        self.track_pub.publish(Float32MultiArray(data=[float(detected), float(bearing), float(distance),
                                                       float(bearing_rate), float(range_rate), float(ttc),
                                                       confidence, u, v, area]))
        if self.publish_annotated and self.annotated_pub.get_num_connections() > 0:
            normalized = np.clip(depth / self.maximum_depth, 0.0, 1.0)
            image = cv2.applyColorMap((255 * (1.0 - normalized)).astype(np.uint8), cv2.COLORMAP_TURBO)
            if candidate is not None:
                x, y, width, height = candidate[6]
                cv2.rectangle(image, (x, y), (x + width, y + height), (255, 255, 255), 2)
                cv2.putText(image, 'track {:.1f} m'.format(distance), (x, max(18, y - 6)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
            output = self.bridge.cv2_to_imgmsg(image, encoding='bgr8')
            output.header = message.header
            self.annotated_pub.publish(output)

    def depth_cb(self, message):
        try:
            depth = self.bridge.imgmsg_to_cv2(message, desired_encoding='passthrough').astype(np.float32)
            if message.encoding == '16UC1':
                depth *= 0.001
            stamp = message.header.stamp if message.header.stamp != rospy.Time(0) else rospy.Time.now()
            dt = 0.05 if self.last_stamp is None else np.clip((stamp - self.last_stamp).to_sec(), 0.01, 0.25)
            self.last_stamp = stamp
            if self.initialized:
                self.predict(float(dt))
            candidates, mask = self.candidates(depth)
            candidate = self.choose_candidate(candidates)
            if candidate is not None:
                if not self.initialized:
                    self.state[:, 0] = [candidate[0], candidate[1], 0.0, 0.0]
                    self.initialized = True
                else:
                    self.correct(candidate[0], candidate[1])
                self.last_measurement_stamp = stamp
            fresh = (self.initialized and self.last_measurement_stamp != rospy.Time(0) and
                     (stamp - self.last_measurement_stamp).to_sec() <= self.track_timeout)
            if self.initialized and not fresh:
                self.initialized = False
                self.state[:] = 0.0
            self.publish(bool(candidate is not None and fresh), candidate, message, depth, mask)
        except Exception as exc:
            rospy.logwarn_throttle(2.0, 'Dynamic depth tracker failed: %s', exc)


if __name__ == '__main__':
    rospy.init_node('dynamic_depth_tracker')
    DynamicDepthTracker()
    rospy.spin()

