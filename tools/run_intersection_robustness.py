#!/usr/bin/env python3
"""批量运行带感知延迟和里程计噪声的双机交汇试验。"""
import argparse
import subprocess
import time
from pathlib import Path

from run_intersection_batch import (cleanup_px4_ipc, latest_state, px4_is_running,
                                    simulation_environment, stop_process_group)


PROFILES = {
    'moderate': {'delay': 0.20, 'position_noise': 0.25, 'velocity_noise': 0.10},
    'severe': {'delay': 0.50, 'position_noise': 0.60, 'velocity_noise': 0.25},
}


def run_trial(profile_name, index, output_dir, timeout, settle_time):
    profile = PROFILES[profile_name]
    csv_path = output_dir / '{}_{:02d}.csv'.format(profile_name, index)
    log_path = output_dir / '{}_{:02d}.log'.format(profile_name, index)
    csv_path.unlink(missing_ok=True)
    cleanup_px4_ipc()
    command = [
        'roslaunch', 'obstacle_avoidance', 'intersection_two_uav.launch',
        'gui:=false', 'auto_start:=true', 'dynamic_perception:=false',
        'coordination_enabled:=true',
        'measurement_delay:={}'.format(profile['delay']),
        'position_noise_std:={}'.format(profile['position_noise']),
        'velocity_noise_std:={}'.format(profile['velocity_noise']),
        'disturbance_seed:={}'.format(1000 * (1 + list(PROFILES).index(profile_name)) + index),
        'record_path:={}'.format(csv_path),
    ]
    print('[{} {:02d}] 开始 {}'.format(profile_name, index, profile), flush=True)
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
    print('[{} {:02d}] {} 末行={}'.format(profile_name, index, status,
                                         latest_state(csv_path)), flush=True)
    return status == '完成'


def main():
    parser = argparse.ArgumentParser(description='双机交汇扰动鲁棒性批量试验')
    parser.add_argument('--runs', type=int, default=5, help='每种扰动运行次数')
    parser.add_argument('--start-index', type=int, default=1, help='试验编号起点')
    parser.add_argument('--profiles', nargs='+', choices=sorted(PROFILES),
                        default=['moderate', 'severe'])
    parser.add_argument('--output-dir',
                        default='results/03_双机交汇场景/原始数据/鲁棒性试验')
    parser.add_argument('--timeout', type=float, default=110.0)
    parser.add_argument('--settle-time', type=float, default=1.0)
    args = parser.parse_args()
    output_dir = Path(args.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    if px4_is_running():
        raise RuntimeError('检测到PX4仍在运行，请先停止已有仿真。')

    failures = []
    for profile in args.profiles:
        for index in range(args.start_index, args.start_index + args.runs):
            if not run_trial(profile, index, output_dir, args.timeout, args.settle_time):
                failures.append('{}_{:02d}'.format(profile, index))
    print('鲁棒性试验结束：共{}次，失败{}次。'.format(
        args.runs * len(args.profiles), len(failures)))
    if failures:
        print('需要检查：{}'.format('、'.join(failures)))
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
