#!/usr/bin/env python3
"""Generate repeated-trial statistics for dynamic depth tracking."""
import argparse
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np


def load(path):
    with path.open(newline='') as stream:
        rows = list(csv.DictReader(stream))
    if not rows or rows[-1]['phase'] != 'COMPLETE':
        raise ValueError('Incomplete trial: {}'.format(path))
    def values(key):
        return np.asarray([float(row[key]) for row in rows])
    detected = values('vision_detected') > 0.5
    tracked = values('vision_range') > 0
    errors = values('vision_range')[detected] - values('separation')[detected]
    active = np.flatnonzero(tracked)
    active_window = np.zeros(len(rows), dtype=bool)
    if len(active):
        active_window[active[0]:active[-1] + 1] = True
    return {
        'path': str(path), 'time': values('time'), 'detected': detected, 'tracked': tracked,
        'active_window': active_window, 'errors': errors,
        'detection_rate': float(np.mean(detected)),
        'track_rate': float(np.mean(tracked)),
        'active_detection_rate': float(np.mean(detected[active_window])) if active_window.any() else 0.0,
        'active_track_rate': float(np.mean(tracked[active_window])) if active_window.any() else 0.0,
        'mae': float(np.mean(np.abs(errors))) if len(errors) else float('nan'),
        'rmse': float(np.sqrt(np.mean(errors ** 2))) if len(errors) else float('nan'),
        'confidence': float(np.mean(values('vision_confidence')[detected])) if detected.any() else 0.0,
        'completion_time': float(values('time')[-1]),
        'detection_count': int(np.sum(detected)), 'track_count': int(np.sum(tracked)),
    }


parser = argparse.ArgumentParser(description='Repeated dynamic vision tracking statistics')
parser.add_argument('data_dir', type=Path)
parser.add_argument('--output', type=Path, default=Path('dynamic_vision_batch_statistics.png'))
parser.add_argument('--summary-output', type=Path, default=None)
args = parser.parse_args()
trials = [load(path) for path in sorted(args.data_dir.glob('vision_[0-9][0-9].csv'))]
if len(trials) != 5:
    raise ValueError('Expected 5 complete trials, got {}'.format(len(trials)))

summary = {'runs': len(trials), 'trials': [], 'aggregate': {}}
for index, trial in enumerate(trials, 1):
    summary['trials'].append({key: trial[key] for key in
                              ('path', 'detection_rate', 'track_rate', 'active_detection_rate',
                               'active_track_rate', 'mae', 'rmse', 'confidence',
                               'completion_time', 'detection_count', 'track_count')})
for field in ('detection_rate', 'track_rate', 'active_detection_rate', 'active_track_rate',
              'mae', 'rmse', 'confidence', 'completion_time', 'detection_count', 'track_count'):
    array = np.asarray([trial[field] for trial in trials], dtype=float)
    summary['aggregate'][field] = {'mean': float(np.nanmean(array)),
                                   'std': float(np.nanstd(array, ddof=1)),
                                   'min': float(np.nanmin(array)), 'max': float(np.nanmax(array))}

plt.rcParams.update({'font.size': 9.2, 'axes.titlesize': 10.7,
                     'font.family': 'sans-serif', 'font.sans-serif': ['DejaVu Sans'],
                     'pdf.fonttype': 42, 'ps.fonttype': 42,
                     'axes.spines.top': False, 'axes.spines.right': False,
                     'axes.facecolor': '#fbfcfd', 'figure.facecolor': 'white'})
fig = plt.figure(figsize=(15.5, 11), constrained_layout=True)
grid = fig.add_gridspec(3, 2)

ax = fig.add_subplot(grid[0, 0])
progress = np.linspace(0, 100, 240)
curves = []
for trial in trials:
    curves.append(np.interp(progress, np.linspace(0, 100, len(trial['tracked'])),
                             trial['tracked'].astype(float)))
curves = np.asarray(curves)
ax.plot(progress, curves.mean(axis=0), color='#2a9d8f', linewidth=2, label='Mean track-valid signal')
ax.fill_between(progress, np.percentile(curves, 10, axis=0), np.percentile(curves, 90, axis=0),
                color='#2a9d8f', alpha=0.18, label='10-90% band')
ax.set(title='(a) Dynamic track availability across trials', xlabel='Normalized mission progress / %',
       ylabel='Track valid / 0-1')
ax.grid(alpha=0.2); ax.legend(fontsize=8)

ax = fig.add_subplot(grid[0, 1])
metrics = ['active_detection_rate', 'active_track_rate']
means = [summary['aggregate'][m]['mean'] for m in metrics]
stds = [summary['aggregate'][m]['std'] for m in metrics]
bars = ax.bar(['Measurement update', 'Kalman track'], means, yerr=stds, capsize=5,
              color=['#d65f3c', '#2a9d8f'], alpha=0.85)
for bar, value in zip(bars, means):
    ax.text(bar.get_x() + bar.get_width() / 2, value + 0.035, '{:.1%}'.format(value), ha='center')
ax.set(title='(b) Active-window coverage', ylabel='Coverage', ylim=(0, 1.15))
ax.grid(axis='y', alpha=0.2)

ax = fig.add_subplot(grid[1, 0])
for trial in trials:
    ax.scatter(trial['time'][trial['detected']] - trial['time'][0],
               trial['errors'], s=14, alpha=0.45)
ax.axhline(0, color='#4f5962', linestyle='--', linewidth=1)
ax.set(title='(c) Visual range error samples', xlabel='Mission time / s', ylabel='Vision range - truth / m')
ax.grid(alpha=0.2)

ax = fig.add_subplot(grid[1, 1])
for trial, color in zip(trials, plt.cm.viridis(np.linspace(0.15, 0.85, len(trials)))):
    if len(trial['errors']):
        ax.hist(trial['errors'], bins=16, density=True, alpha=0.25, color=color)
ax.axvline(summary['aggregate']['mae']['mean'], color='#d65f3c', linewidth=2,
           label='Mean absolute error')
ax.axvline(0, color='#4f5962', linestyle='--', linewidth=1)
ax.set(title='(d) Range-error distribution', xlabel='Vision range - truth / m', ylabel='Density')
ax.grid(axis='y', alpha=0.2); ax.legend(fontsize=8)

ax = fig.add_subplot(grid[2, 0])
for field, label, color in [('mae', 'MAE', '#d65f3c'), ('rmse', 'RMSE', '#76528f')]:
    values = [trial[field] for trial in trials]
    ax.plot(range(1, 6), values, 'o-', color=color, linewidth=1.8, label=label)
ax.set(title='(e) Error stability over repeated trials', xlabel='Trial index', ylabel='Range error / m', xticks=range(1, 6))
ax.grid(alpha=0.2); ax.legend(fontsize=8)

ax = fig.add_subplot(grid[2, 1])
confidence = [trial['confidence'] for trial in trials]
completion = [trial['completion_time'] for trial in trials]
scatter = ax.scatter(completion, confidence, c=range(1, 6), cmap='plasma', s=72,
                     edgecolor='white', linewidth=0.6)
for index, (x, y) in enumerate(zip(completion, confidence), 1):
    ax.annotate(str(index), (x, y), xytext=(5, 4), textcoords='offset points', fontsize=8)
ax.set(title='(f) Confidence versus mission completion time', xlabel='Completion time / s', ylabel='Mean confidence', ylim=(0, 1))
ax.grid(alpha=0.2)

fig.suptitle('Repeated dynamic visual tracking validation at urban intersection', fontsize=15,
             fontweight='semibold')
args.output.parent.mkdir(parents=True, exist_ok=True)
fig.savefig(args.output, dpi=240, bbox_inches='tight')
fig.savefig(args.output.with_suffix('.pdf'), bbox_inches='tight')
plt.close(fig)
summary_path = args.summary_output or args.output.with_name(args.output.stem + '_summary.json')
summary_path.parent.mkdir(parents=True, exist_ok=True)
with summary_path.open('w') as stream:
    json.dump(summary, stream, indent=2)
print(json.dumps(summary, indent=2))
print('saved {}'.format(args.output))
print('saved {}'.format(args.output.with_suffix('.pdf')))
print('saved {}'.format(summary_path))
