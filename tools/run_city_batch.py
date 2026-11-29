#!/usr/bin/env python3
"""批量运行城市静态场景基线和YOPO对照。"""
import argparse
import csv
import os
import signal
import subprocess
import time
from pathlib import Path

from run_intersection_batch import cleanup_px4_ipc, px4_is_running, simulation_environment, stop_process_group


def latest_x(path):
    try:
        with path.open(newline='') as stream:
            rows=list(csv.DictReader(stream))
        if not rows: return None
        return float(rows[-1]['x']), float(rows[-1]['z']), len(rows)
    except (OSError, ValueError, KeyError):
        return None


def run_trial(method, index, output_dir, timeout, goal_x):
    path=output_dir / '{}_{:02d}.csv'.format(method,index)
    log=output_dir / '{}_{:02d}.log'.format(method,index)
    path.unlink(missing_ok=True); cleanup_px4_ipc()
    launch='city_baseline.launch' if method=='baseline' else 'city_yopo.launch'
    command=['roslaunch','obstacle_avoidance',launch,'gui:=false','auto_start:=true',
             'record_path:={}'.format(path)]
    print('[{} {:02d}] 开始'.format(method,index),flush=True)
    with log.open('w') as stream:
        process=subprocess.Popen(command,stdout=stream,stderr=subprocess.STDOUT,
                                 start_new_session=True,env=simulation_environment())
        deadline=time.monotonic()+timeout; reached=None; status='超时'
        try:
            while time.monotonic()<deadline:
                latest=latest_x(path)
                if latest and latest[0]>=goal_x and latest[1]>=3.0:
                    reached=time.monotonic(); status='达到目标'
                    break
                if process.poll() is not None:
                    status='launch退出{}'.format(process.returncode); break
                time.sleep(.5)
        finally:
            stop_process_group(process); time.sleep(2); cleanup_px4_ipc()
    print('[{} {:02d}] {} 末行={}'.format(method,index,status,latest_x(path)),flush=True)
    return status=='达到目标'


def main():
    parser=argparse.ArgumentParser(description='城市静态场景重复试验')
    parser.add_argument('--runs',type=int,default=3)
    parser.add_argument('--start-index',type=int,default=1)
    parser.add_argument('--methods',nargs='+',choices=['baseline','yopo'],default=['baseline','yopo'])
    parser.add_argument('--output-dir',default='results/01_城市静态场景/原始数据/批量试验')
    parser.add_argument('--timeout',type=float,default=100)
    args=parser.parse_args(); out=Path(args.output_dir).expanduser().resolve(); out.mkdir(parents=True,exist_ok=True)
    if px4_is_running(): raise RuntimeError('检测到PX4仍在运行，请先停止仿真。')
    failures=[]
    goals={'baseline':45.0,'yopo':48.0}
    for method in args.methods:
        for index in range(args.start_index,args.start_index+args.runs):
            if not run_trial(method,index,out,args.timeout,goals[method]): failures.append('{}_{:02d}'.format(method,index))
    print('城市批量试验结束：共{}次，失败{}次。'.format(args.runs*len(args.methods),len(failures)))
    if failures: print('失败：{}'.format('、'.join(failures))); return 2
    return 0


if __name__=='__main__': raise SystemExit(main())
