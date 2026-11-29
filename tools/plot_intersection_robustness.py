#!/usr/bin/env python3
"""绘制双机交汇感知扰动鲁棒性统计图。"""
import argparse
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np


PROFILES = ('moderate', 'severe')
COLORS = {'moderate': '#2a9d8f', 'severe': '#d65f3c'}
LABELS = {'moderate': 'Moderate disturbance', 'severe': 'Severe disturbance'}


def load(path):
    with path.open(newline='') as stream:
        rows = list(csv.DictReader(stream))
    if not rows or rows[-1]['phase'] != 'COMPLETE':
        raise ValueError('试验未完成: {}'.format(path))
    def values(key):
        return np.asarray([float(row[key]) for row in rows])
    truth = values('horizontal_separation')
    decision = values('decision_separation')
    error = decision - values('separation')
    return {
        'path': str(path), 'time': values('time'), 'truth_clearance': truth,
        'decision_separation': decision, 'decision_error': error,
        'completion_time': values('time')[-1], 'minimum_clearance': truth.min(),
        'minimum_decision_separation': decision.min(),
        'max_abs_error': np.abs(error).max(), 'rmse_error': np.sqrt(np.mean(error ** 2)),
        'safe': bool(truth.min() >= 2.5), 'states': [row['conflict_state'] for row in rows],
    }


parser = argparse.ArgumentParser(description='双机交汇鲁棒性统计图')
parser.add_argument('data_dir', type=Path)
parser.add_argument('--output', type=Path, default=Path('intersection_robustness_statistics.png'))
parser.add_argument('--summary-output', type=Path, default=None)
args = parser.parse_args()

trials = {profile: [load(path) for path in sorted(args.data_dir.glob('{}_[0-9][0-9].csv'.format(profile)))]
          for profile in PROFILES}
for profile in PROFILES:
    if len(trials[profile]) != 5:
        raise ValueError('{}应有5次完整试验，实际{}'.format(profile, len(trials[profile])))

summary = {'profiles': {}, 'threshold_m': 2.5}
for profile, items in trials.items():
    summary['profiles'][profile] = {
        'runs': len(items), 'completed_runs': len(items), 'safe_runs': sum(item['safe'] for item in items),
        'completion_time_s': {'mean': float(np.mean([x['completion_time'] for x in items])),
                              'std': float(np.std([x['completion_time'] for x in items], ddof=1))},
        'minimum_clearance_m': {'mean': float(np.mean([x['minimum_clearance'] for x in items])),
                                'std': float(np.std([x['minimum_clearance'] for x in items], ddof=1)),
                                'min': float(np.min([x['minimum_clearance'] for x in items]))},
        'decision_range_rmse_m': {'mean': float(np.mean([x['rmse_error'] for x in items])),
                                  'std': float(np.std([x['rmse_error'] for x in items], ddof=1))},
        'maximum_observation_error_m': {'mean': float(np.mean([x['max_abs_error'] for x in items])),
                                        'max': float(np.max([x['max_abs_error'] for x in items]))},
    }

plt.rcParams.update({'font.size': 9.2, 'axes.titlesize': 10.7,
                     'font.family': 'sans-serif',
                     'font.sans-serif': ['DejaVu Sans', 'Noto Sans CJK SC'],
                     'pdf.fonttype': 42, 'ps.fonttype': 42,
                     'axes.spines.top': False, 'axes.spines.right': False,
                     'axes.facecolor': '#fbfcfd', 'figure.facecolor': 'white'})
fig = plt.figure(figsize=(15.5, 11), constrained_layout=True)
grid = fig.add_gridspec(3, 2)

ax = fig.add_subplot(grid[0, 0])
progress = np.linspace(0, 100, 240)
for profile, items in trials.items():
    curves = np.asarray([np.interp(progress, np.linspace(0, 100, len(x['truth_clearance'])),
                                   x['truth_clearance']) for x in items])
    ax.plot(progress, curves.mean(axis=0), color=COLORS[profile], linewidth=2,
            label=LABELS[profile])
    ax.fill_between(progress, np.percentile(curves, 10, axis=0),
                    np.percentile(curves, 90, axis=0), color=COLORS[profile], alpha=0.14)
ax.axhline(2.5, color='#9c2f45', linestyle='--', linewidth=1.2, label='Safety threshold')
ax.set(title='(a) Ground-truth clearance under disturbance', xlabel='Normalized mission progress / %', ylabel='Ground-truth horizontal clearance / m')
ax.grid(alpha=0.2); ax.legend(fontsize=8)

ax = fig.add_subplot(grid[0, 1])
for profile, items in trials.items():
    points = np.asarray([x['minimum_clearance'] for x in items])
    position = 0 if profile == 'moderate' else 1
    ax.scatter(np.random.default_rng(position + 9).normal(position, 0.045, len(points)), points,
               color=COLORS[profile], edgecolor='white', linewidth=0.5, s=42, label=LABELS[profile])
    ax.errorbar(position, points.mean(), yerr=points.std(ddof=1), fmt='D', color=COLORS[profile],
                capsize=5, markersize=7, linewidth=1.2)
ax.axhline(2.5, color='#9c2f45', linestyle='--', linewidth=1.2)
ax.set(title='(b) Minimum clearance across repeated trials', ylabel='Ground-truth minimum clearance / m',
       xticks=[0, 1], xticklabels=['Moderate', 'Severe'])
ax.grid(axis='y', alpha=0.2)

ax = fig.add_subplot(grid[1, 0])
for profile, items in trials.items():
    for item in items:
        ax.plot(item['time'], item['decision_error'], color=COLORS[profile], alpha=0.24, linewidth=0.8)
    combined = np.concatenate([x['decision_error'] for x in items])
    ax.axhline(combined.mean(), color=COLORS[profile], linewidth=2, label=LABELS[profile])
ax.axhline(0, color='#4f5962', linestyle='--', linewidth=1)
ax.set(title='(c) Disturbed observation range error', xlabel='Mission time / s', ylabel='Decision range - truth / m')
ax.grid(alpha=0.2); ax.legend(fontsize=8)

ax = fig.add_subplot(grid[1, 1])
for profile, items in trials.items():
    errors = np.concatenate([x['decision_error'] for x in items])
    ax.hist(errors, bins=24, density=True, alpha=0.42, color=COLORS[profile], label=LABELS[profile])
    ax.axvline(errors.mean(), color=COLORS[profile], linewidth=1.8)
ax.axvline(0, color='#4f5962', linestyle='--', linewidth=1)
ax.set(title='(d) Disturbed observation error distribution', xlabel='Decision range - truth / m', ylabel='Probability density')
ax.grid(axis='y', alpha=0.2); ax.legend(fontsize=8)

ax = fig.add_subplot(grid[2, 0])
profiles = list(PROFILES)
means = [summary['profiles'][p]['completion_time_s']['mean'] for p in profiles]
stds = [summary['profiles'][p]['completion_time_s']['std'] for p in profiles]
bars = ax.bar(profiles, means, yerr=stds, capsize=5, color=[COLORS[p] for p in profiles], alpha=0.84)
for bar, value in zip(bars, means):
    ax.text(bar.get_x() + bar.get_width() / 2, value + 0.15, '{:.2f} s'.format(value), ha='center')
ax.set(title='(e) Mission completion time under disturbance', ylabel='Completion time / s',
       xticks=profiles, xticklabels=['Moderate', 'Severe'])
ax.grid(axis='y', alpha=0.2)

ax = fig.add_subplot(grid[2, 1])
safe_rates = [summary['profiles'][p]['safe_runs'] / 5 for p in profiles]
bars = ax.bar(profiles, safe_rates, color=[COLORS[p] for p in profiles], alpha=0.84)
for bar, value in zip(bars, safe_rates):
    ax.text(bar.get_x() + bar.get_width() / 2, value + 0.04, '{}/5'.format(int(value * 5)), ha='center')
ax.set(title='(f) Ground-truth safety and completion rate', ylabel='Proportion', ylim=(0, 1.18),
       xticks=profiles, xticklabels=['Moderate', 'Severe'])
ax.grid(axis='y', alpha=0.2)
fig.suptitle('Two-UAV intersection robustness | latency and observation noise', fontsize=15, fontweight='semibold')
args.output.parent.mkdir(parents=True, exist_ok=True)
fig.savefig(args.output, dpi=240, bbox_inches='tight')
fig.savefig(args.output.with_suffix('.pdf'), bbox_inches='tight')
plt.close(fig)
path = args.summary_output or args.output.with_name(args.output.stem + '_summary.json')
path.parent.mkdir(parents=True, exist_ok=True)
with path.open('w') as stream:
    json.dump(summary, stream, ensure_ascii=False, indent=2)
print(json.dumps(summary, ensure_ascii=False, indent=2))
print('saved {}'.format(args.output))
print('saved {}'.format(args.output.with_suffix('.pdf')))
print('saved {}'.format(path))
