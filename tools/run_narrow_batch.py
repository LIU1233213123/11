#!/usr/bin/env python3
"""Run repeatable headless narrow-corridor trials and preserve every raw CSV."""
import argparse
import csv
import os
import signal
import subprocess
import time
from pathlib import Path


def latest_position(csv_path):
    try:
        with csv_path.open(newline='') as stream:
            rows = list(csv.DictReader(stream))
        if not rows:
            return None
        return float(rows[-1]['x']), float(rows[-1]['z']), int(rows[-1]['offboard'])
    except (OSError, ValueError, KeyError):
        return None


def px4_is_running():
    result = subprocess.run(['pgrep', '-x', 'px4'], stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, check=False)
    return result.returncode == 0


def cleanup_px4_ipc():
    if px4_is_running():
        return
    for name in ('/tmp/px4_lock-0', '/tmp/px4-sock-0'):
        try:
            os.unlink(name)
        except FileNotFoundError:
            pass


def stop_process_group(process):
    if process.poll() is not None:
        return
    os.killpg(process.pid, signal.SIGINT)
    try:
        process.wait(timeout=15)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=5)


def run_trial(method, index, output_dir, timeout, goal_x, settle_time):
    csv_path = output_dir / '{}_{:02d}.csv'.format(method, index)
    log_path = output_dir / '{}_{:02d}.log'.format(method, index)
    csv_path.unlink(missing_ok=True)
    cleanup_px4_ipc()

    command = [
        'roslaunch', 'obstacle_avoidance', 'narrow_yopo.launch',
        'gui:=false', 'auto_start:=true', 'visualize:=false',
        'record_path:={}'.format(csv_path),
    ]
    if method == 'raw':
        command.extend(['safety_filter:=false',
                        'adapter_command_topic:=/yopo/position_command'])

    print('[{} {:02d}] starting'.format(method, index), flush=True)
    environment = os.environ.copy()
    px4_root = Path.home() / 'PX4_Firmware'
    ros_paths = [item for item in environment.get('ROS_PACKAGE_PATH', '').split(':') if item]
    for required_path in (px4_root, px4_root / 'Tools' / 'sitl_gazebo'):
        required = str(required_path)
        if required not in ros_paths:
            ros_paths.append(required)
    environment['ROS_PACKAGE_PATH'] = ':'.join(ros_paths)

    with log_path.open('w') as log_stream:
        process = subprocess.Popen(command, stdout=log_stream, stderr=subprocess.STDOUT,
                                   start_new_session=True, env=environment)
        deadline = time.monotonic() + timeout
        reached_at = None
        status = 'timeout'
        try:
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    status = 'launch_exit_{}'.format(process.returncode)
                    break
                position = latest_position(csv_path)
                if position is not None and position[0] >= goal_x and position[1] >= 3.0:
                    if reached_at is None:
                        reached_at = time.monotonic()
                    if time.monotonic() - reached_at >= settle_time:
                        status = 'reached'
                        break
                time.sleep(0.5)
        finally:
            stop_process_group(process)
            time.sleep(2.0)
            cleanup_px4_ipc()

    position = latest_position(csv_path)
    print('[{} {:02d}] {} final={}'.format(method, index, status, position), flush=True)
    return status == 'reached'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--runs', type=int, default=5, help='Trials per configuration')
    parser.add_argument('--output-dir', default='results/02_窄通道场景/原始数据/批量试验')
    parser.add_argument('--methods', nargs='+', choices=['raw', 'shield'],
                        default=['raw', 'shield'])
    parser.add_argument('--timeout', type=float, default=150.0)
    parser.add_argument('--goal-x', type=float, default=45.0)
    parser.add_argument('--settle-time', type=float, default=1.0)
    args = parser.parse_args()

    output_dir = Path(args.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    if px4_is_running():
        raise RuntimeError('A PX4 process is already running; stop it before batch testing.')

    failures = []
    for method in args.methods:
        for index in range(1, args.runs + 1):
            if not run_trial(method, index, output_dir, args.timeout,
                             args.goal_x, args.settle_time):
                failures.append('{}_{:02d}'.format(method, index))

    print('Batch complete: {} trials, {} failures'.format(
        args.runs * len(args.methods), len(failures)))
    if failures:
        print('Review logs for: {}'.format(', '.join(failures)))
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
