#!/usr/bin/env python3
"""Capture one ROS depth frame, print ROI statistics, and save a preview."""
import argparse
import cv2
import numpy as np
import rospy
from cv_bridge import CvBridge
from sensor_msgs.msg import Image

parser = argparse.ArgumentParser()
parser.add_argument('--topic', default='/iris_0/realsense/depth_camera/depth/image_raw')
parser.add_argument('--output', default='/tmp/depth_preview.png')
args = parser.parse_args()
rospy.init_node('inspect_depth', anonymous=True)
msg = rospy.wait_for_message(args.topic, Image, timeout=10.0)
depth = CvBridge().imgmsg_to_cv2(msg, desired_encoding='passthrough').astype(np.float32)
if msg.encoding == '16UC1':
    depth *= 0.001
h, w = depth.shape[:2]
roi = depth[int(h * .325):int(h * .675), int(w * .35):int(w * .65)]
valid = roi[np.isfinite(roi)]
valid = valid[valid > .05]
print('encoding={} size={}x{} valid={}/{}'.format(msg.encoding, w, h, valid.size, roi.size))
if valid.size:
    print('center percentiles [min,1,5,10,25,50,75,95,max]:')
    print(np.percentile(valid, [0, 1, 5, 10, 25, 50, 75, 95, 100]))
preview = np.nan_to_num(depth, nan=10.0, posinf=10.0, neginf=0.0)
preview = np.clip(preview, 0.0, 10.0)
preview = cv2.applyColorMap((preview / 10.0 * 255).astype(np.uint8), cv2.COLORMAP_TURBO)
cv2.rectangle(preview, (int(w * .35), int(h * .325)), (int(w * .65), int(h * .675)), (255, 255, 255), 2)
cv2.imwrite(args.output, preview)
print('saved {}'.format(args.output))
