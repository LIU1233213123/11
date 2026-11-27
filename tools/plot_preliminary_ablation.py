#!/usr/bin/env python3
"""Plot a transparent single-run ablation before repeated trials are available."""
import argparse
import csv
import json
import os

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
import numpy as np


def load_csv(path):
    with open(path, newline='') as stream:
        rows = list(csv.DictReader(stream))
    return {key: np.asarray([float(row[key]) if row[key] != 'inf' else 18.0 for row in rows])
            for key in rows[0]}


def flight(data, altitude=4.5, goal_x=45.0):
    starts = np.flatnonzero(data['z'] >= altitude)
    start = int(starts[0]) if starts.size else 0
    ends = np.flatnonzero(data['x'][start:] >= goal_x)
    end = start + int(ends[0]) if ends.size else len(data['x']) - 1
    return {key: values[start:end + 1] for key, values in data.items()}


def smooth(values, window=11):
    if len(values) < window:
        return values
    kernel = np.ones(window) / window
    return np.convolve(np.pad(values, (window // 2, window // 2), mode='edge'), kernel, mode='valid')


def progress(data):
    distance = np.concatenate([[0.0], np.cumsum(np.sqrt(np.diff(data['x']) ** 2 +
                                                       np.diff(data['y']) ** 2 +
                                                       np.diff(data['z']) ** 2))])
    return 100.0 * distance / max(distance[-1], 1e-6)


def corridor(ax):
    style = dict(facecolor='#7b848c', edgecolor='#343a40', alpha=0.24, linewidth=0.7)
    for x, y, w, h in [(-5, 4, 70, 2), (-5, -6, 70, 2),
                        (18.5, -4, 3, 3), (33.5, 1, 3, 3), (45.5, -4, 3, 3)]:
        ax.add_patch(Rectangle((x, y), w, h, **style))


parser = argparse.ArgumentParser()
parser.add_argument('raw_csv')
parser.add_argument('shield_csv')
parser.add_argument('raw_metrics')
parser.add_argument('shield_metrics')
parser.add_argument('--output', default='preliminary_ablation.png')
args = parser.parse_args()

raw = flight(load_csv(args.raw_csv))
shield = flight(load_csv(args.shield_csv))
with open(args.raw_metrics) as stream:
    raw_metrics = json.load(stream)
with open(args.shield_metrics) as stream:
    shield_metrics = json.load(stream)

colors = {'raw': '#466b9f', 'shield': '#d35d36'}
plt.rcParams.update({
    'font.size': 9.5, 'axes.titlesize': 11, 'axes.labelsize': 9.5,
    'font.family': 'sans-serif', 'font.sans-serif': ['DejaVu Sans', 'Noto Sans CJK SC'],
    'pdf.fonttype': 42, 'ps.fonttype': 42,
    'axes.spines.top': False, 'axes.spines.right': False,
    'axes.facecolor': '#fbfcfd', 'figure.facecolor': 'white',
})
fig, axes = plt.subplots(3, 2, figsize=(14, 13), constrained_layout=True)

ax = axes[0, 0]
corridor(ax)
ax.plot(raw['x'], raw['y'], color=colors['raw'], linewidth=2.0, label='YOPO')
ax.plot(shield['x'], shield['y'], color=colors['shield'], linewidth=2.0, label='YOPO + shield')
ax.plot([0, 45], [0, 0], '--', color='#6c757d', linewidth=1.0, label='Reference')
ax.set(title='(a) Trajectory ablation in identical corridor', xlabel='Forward x / m', ylabel='Lateral y / m',
       xlim=(-2, 48), ylim=(-6.5, 6.5))
ax.grid(alpha=0.22)
ax.legend(fontsize=8)

ax = axes[0, 1]
ax.plot(progress(raw), raw['z'], color=colors['raw'], linewidth=1.8, label='YOPO')
ax.plot(progress(shield), shield['z'], color=colors['shield'], linewidth=1.8, label='YOPO + shield')
ax.axhline(6.5, color='#d35d36', linestyle=':', linewidth=1.1, label='Shield altitude limit')
ax.axhline(8.0, color='#466b9f', linestyle=':', linewidth=1.1, label='Global altitude limit')
ax.set(title='(b) Altitude over normalized path progress', xlabel='Path progress / %', ylabel='Altitude / m')
ax.grid(alpha=0.22)
ax.legend(ncol=2, fontsize=8)

ax = axes[1, 0]
for data, label, color in [(raw, 'YOPO', colors['raw']), (shield, 'YOPO + shield', colors['shield'])]:
    values = np.sort(data['front_distance'])
    ecdf = np.arange(1, len(values) + 1) / len(values)
    ax.step(values, ecdf, where='post', color=color, linewidth=1.9, label=label)
ax.axvline(3.0, color='#b23a48', linestyle='--', linewidth=1.2, label='Safety threshold')
ax.set(title='(c) Empirical CDF of perceived clearance', xlabel='Front distance / m', ylabel='Cumulative probability',
       xlim=(0, 18.5), ylim=(0, 1.02))
ax.grid(alpha=0.22)
ax.legend(fontsize=8)

ax = axes[1, 1]
ax.plot(progress(raw), smooth(raw['speed']), color=colors['raw'], linewidth=1.7, label='YOPO')
ax.plot(progress(shield), smooth(shield['speed']), color=colors['shield'], linewidth=1.7, label='YOPO + shield')
ax.set(title='(d) Speed profile over normalized progress', xlabel='Path progress / %', ylabel='Speed / (m s$^{-1}$)')
ax.grid(alpha=0.22)
ax.legend(fontsize=8)

metric_spec = [
    ('Duration', 'duration_s', False),
    ('Path length', 'path_length_m', False),
    ('Minimum clearance', 'minimum_front_distance_m', True),
    ('Lateral RMS', 'rms_lateral_deviation_m', False),
    ('Maximum altitude', None, False),
    ('P95 acceleration', 'p95_acceleration_mps2', False),
    ('P95 jerk', 'p95_jerk_mps3', False),
    ('Tracking RMS', 'rms_tracking_error_m', False),
]
names, changes = [], []
for name, key, higher_is_better in metric_spec:
    if key is None:
        base, filtered = raw_metrics['altitude_range_m'][1], shield_metrics['altitude_range_m'][1]
    else:
        base, filtered = raw_metrics[key], shield_metrics[key]
    change = 100.0 * (filtered - base) / max(abs(base), 1e-6)
    changes.append(change if higher_is_better else -change)
    names.append(name)

ax = axes[2, 0]
y = np.arange(len(names))
bar_colors = ['#2a9d8f' if value >= 0 else '#c44536' for value in changes]
ax.barh(y, changes, color=bar_colors, alpha=0.88)
ax.axvline(0, color='#495057', linewidth=0.9)
ax.set_yticks(y)
ax.set_yticklabels(names)
ax.invert_yaxis()
ax.set(title='(e) Relative improvement from safety shield', xlabel='Improvement / %  (positive is better)')
ax.grid(axis='x', alpha=0.22)
for yi, value in zip(y, changes):
    ax.text(value + (2 if value >= 0 else -2), yi, '{:+.0f}%'.format(value),
            va='center', ha='left' if value >= 0 else 'right', fontsize=8)

ax = axes[2, 1]
t = shield['time'] - shield['time'][0]
if 'lateral_correction' in shield and 'speed_scale' in shield:
    ax.plot(t, shield['lateral_correction'], color='#7a5195', linewidth=1.4, label='Lateral correction / m')
    ax.plot(t, shield['speed_scale'], color='#e17c05', linewidth=1.4, label='Horizontal speed scale')
    ax.fill_between(t, 0, 1, where=shield['speed_scale'] < 0.99, color='#e17c05', alpha=0.08,
                    label='Active deceleration')
ax.axhline(0, color='#6c757d', linewidth=0.8)
ax.set(title='(f) Safety-filter interventions', xlabel='Time / s', ylabel='Filter command', ylim=(-1.3, 1.3))
ax.grid(alpha=0.22)
ax.legend(fontsize=8)

fig.suptitle('Preliminary narrow-corridor ablation (single run per configuration)',
             fontsize=15, fontweight='semibold')
fig.savefig(args.output, dpi=220, bbox_inches='tight')
pdf_path = os.path.splitext(args.output)[0] + '.pdf'
fig.savefig(pdf_path, bbox_inches='tight')
plt.close(fig)
print('saved {}'.format(args.output))
print('saved {}'.format(pdf_path))
