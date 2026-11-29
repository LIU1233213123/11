#!/usr/bin/env python3
"""批量运行交汇场景动态视觉跟踪重复试验。"""
import argparse
import subprocess
import time
from pathlib import Path

from run_intersection_batch import (cleanup_px4_ipc, latest_state, px4_is_running,
                                    simulation_environment, stop_process_group)


def run_trial(index, output_dir, timeout, settle_time):
    csv_path = output_dir / 'vision_{:02d}.csv'.format(index)
    log_path = output_dir / 'vision_{:02d}.log'.format(index)
    csv_path.unlink(missing_ok=True)
    cleanup_px4_ipc()
    command = [
        'roslaunch', 'obstacle_avoidance', 'intersection_two_uav.launch',
        'gui:=false', 'auto_start:=true', 'dynamic_perception:=true',
        'publish_annotated:=false', 'coordination_enabled:=true',
        'record_path:={}'.format(csv_path),
    ]
    print('[vision {:02d}] 开始'.format(index), flush=True)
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
    print('[vision {:02d}] {} 末行={}'.format(index, status, latest_state(csv_path)), flush=True)
    return status == '完成'


def main():
    parser = argparse.ArgumentParser(description='动态视觉跟踪重复试验')
    parser.add_argument('--runs', type=int, default=5)
    parser.add_argument('--start-index', type=int, default=1)
    parser.add_argument('--output-dir', default='results/03_双机交汇场景/原始数据/动态视觉重复试验')
    parser.add_argument('--timeout', type=float, default=110.0)
    parser.add_argument('--settle-time', type=float, default=1.0)
    args = parser.parse_args()
    output_dir = Path(args.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    if px4_is_running():
        raise RuntimeError('检测到PX4仍在运行，请先停止已有仿真。')
    failures = []
    for index in range(args.start_index, args.start_index + args.runs):
        if not run_trial(index, output_dir, args.timeout, args.settle_time):
            failures.append(index)
    print('动态视觉重复试验结束：共{}次，失败{}次。'.format(args.runs, len(failures)))
    if failures:
        print('失败编号：{}'.format('、'.join(str(x) for x in failures)))
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
