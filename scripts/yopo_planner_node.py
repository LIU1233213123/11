#!/usr/bin/env python3
"""Configure and start the upstream YOPO ROS planner without modifying it."""
import argparse
import os
import sys


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument('--yopo-root', default='/home/lcy/YOPO')
    parser.add_argument('--python-path', default='/home/lcy/yopo_python')
    parser.add_argument('--weight', default='YOPO/saved/YOPO_1/epoch50.pth')
    parser.add_argument('--velocity', type=float, default=2.0)
    parser.add_argument('--goal-x', type=float, default=50.0)
    parser.add_argument('--goal-y', type=float, default=0.0)
    parser.add_argument('--goal-z', type=float, default=5.0)
    parser.add_argument('--visualize', action='store_true')
    return parser.parse_known_args()[0]


args = parse_args()
if args.python_path not in sys.path:
    sys.path.insert(0, args.python_path)
module_root = os.path.join(args.yopo_root, 'YOPO')
if module_root not in sys.path:
    sys.path.insert(0, module_root)

from config.config import cfg
cfg['velocity'] = args.velocity
from test_yopo_ros import YopoNet
import torch

# Upstream weights were saved from CUDA; map them explicitly on CPU-only hosts.
if not torch.cuda.is_available():
    _torch_load = torch.load

    def _cpu_load(*load_args, **load_kwargs):
        load_kwargs.setdefault('map_location', torch.device('cpu'))
        return _torch_load(*load_args, **load_kwargs)

    torch.load = _cpu_load

weight = args.weight if os.path.isabs(args.weight) else os.path.join(args.yopo_root, args.weight)
settings = {
    'use_tensorrt': 0,
    'goal': [args.goal_x, args.goal_y, args.goal_z],
    'pitch_angle_deg': 0,
    'odom_topic': '/iris_0/mavros/local_position/odom',
    'depth_topic': '/iris_0/realsense/depth_camera/depth/image_raw',
    'ctrl_topic': '/yopo/position_command',
    # Replan from measured odometry so takeoff-time predictions cannot advance
    # an internal reference before the adapter hands control to YOPO.
    'plan_from_reference': False,
    'verbose': False,
    'visualize': args.visualize,
}
YopoNet(settings, weight)
