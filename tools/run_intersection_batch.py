#!/usr/bin/env python3
"""批量运行双机交汇对照试验，并保存每次CSV和启动日志。"""
import argparse
import csv
import os
import signal
import subprocess
import time
from pathlib import Path


def latest_state(csv_path):
    try:
        with csv_path.open(newline='') as stream:
            rows = list(csv.DictReader(stream))
        if not rows:
            return None
        row = rows[-1]
        return row['phase'], row['conflict_state'], float(row['time'])
    except (OSError, ValueError, KeyError):
        return None


def px4_is_running():
    result = subprocess.run(['pgrep', '-x', 'px4'], stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, check=False)
    return result.returncode == 0


def cleanup_px4_ipc():
    if px4_is_running():
        return
    for index in (0, 1):
        for pattern in ('/tmp/px4_lock-{}', '/tmp/px4-sock-{}'):
            try:
                os.unlink(pattern.format(index))
            except FileNotFoundError:
                pass


def stop_process_group(process):
    if process.poll() is not None:
        return
    os.killpg(process.pid, signal.SIGINT)
    for timeout, stop_signal in ((15, signal.SIGTERM), (8, signal.SIGKILL)):
        try:
            process.wait(timeout=timeout)
            return
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, stop_signal)
    process.wait(timeout=5)


def simulation_environment():
    environment = os.environ.copy()
    px4_root = Path.home() / 'PX4_Firmware'
    gazebo_build = px4_root / 'build' / 'px4_sitl_default' / 'build_gazebo'
    required = {
        'ROS_PACKAGE_PATH': [px4_root, px4_root / 'Tools' / 'sitl_gazebo'],
        'GAZEBO_MODEL_PATH': [px4_root / 'Tools' / 'sitl_gazebo' / 'models'],
        'GAZEBO_PLUGIN_PATH': [gazebo_build],
        'LD_LIBRARY_PATH': [gazebo_build],
    }
    for variable, paths in required.items():
        values = [item for item in environment.get(variable, '').split(':') if item]
        for path in paths:
            value = str(path)
            if value not in values:
                values.append(value)
        environment[variable] = ':'.join(values)
    return environment


def run_trial(method, index, output_dir, timeout, settle_time):
    csv_path = output_dir / '{}_{:02d}.csv'.format(method, index)
    log_path = output_dir / '{}_{:02d}.log'.format(method, index)
    csv_path.unlink(missing_ok=True)
    cleanup_px4_ipc()
    command = [
        'roslaunch', 'obstacle_avoidance', 'intersection_two_uav.launch',
        'gui:=false', 'auto_start:=true', 'dynamic_perception:=false',
        'coordination_enabled:={}'.format('true' if method == 'coordinated' else 'false'),
        'record_path:={}'.format(csv_path),
    ]
    print('[{} {:02d}] 开始'.format(method, index), flush=True)
    with log_path.open('w') as log_stream:
        process = subprocess.Popen(command, stdout=log_stream, stderr=subprocess.STDOUT,
                                   start_new_session=True, env=simulation_environment())
        deadline = time.monotonic() + timeout
        complete_at = None
        status = '超时'
        try:
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    status = 'launch退出{}'.format(process.returncode)
                    break
                state = latest_state(csv_path)
                if state is not None and state[0] == 'COMPLETE':
                    if complete_at is None:
                        complete_at = time.monotonic()
                    if time.monotonic() - complete_at >= settle_time:
                        status = '完成'
                        break
                time.sleep(0.5)
        finally:
            stop_process_group(process)
            time.sleep(2.0)
            cleanup_px4_ipc()
    print('[{} {:02d}] {} 末行={}'.format(method, index, status, latest_state(csv_path)),
          flush=True)
    return status == '完成'


def main():
    parser = argparse.ArgumentParser(description='双机交汇批量工程试验')
    parser.add_argument('--runs', type=int, default=5, help='每种配置运行次数')
    parser.add_argument('--output-dir',
                        default='results/03_双机交汇场景/原始数据/批量试验')
    parser.add_argument('--methods', nargs='+', choices=['uncoordinated', 'coordinated'],
                        default=['uncoordinated', 'coordinated'])
    parser.add_argument('--timeout', type=float, default=100.0)
    parser.add_argument('--settle-time', type=float, default=1.0)
    args = parser.parse_args()
    output_dir = Path(args.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    if px4_is_running():
        raise RuntimeError('检测到PX4仍在运行，请先停止已有仿真。')

    failures = []
    for method in args.methods:
        for index in range(1, args.runs + 1):
            if not run_trial(method, index, output_dir, args.timeout, args.settle_time):
                failures.append('{}_{:02d}'.format(method, index))
    total = args.runs * len(args.methods)
    print('批量试验结束：共{}次，失败{}次。'.format(total, len(failures)))
    if failures:
        print('需要检查：{}'.format('、'.join(failures)))
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
