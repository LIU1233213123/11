#!/usr/bin/env python3
"""Compare one uncoordinated and one coordinated intersection trial."""
import argparse
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
import numpy as np


def load_csv(path):
    rows = list(csv.DictReader(path.open(newline='')))
    end = next((i for i, row in enumerate(rows) if row['conflict_state'] == 'COMPLETE'), len(rows) - 1)
    rows = rows[:end + 1]
    data = {key: np.asarray([float(row[key]) for row in rows])
            for key in rows[0] if key not in ('phase', 'conflict_state')}
    data['state'] = np.asarray([row['conflict_state'] for row in rows])
    data['time'] -= data['time'][0]
    return data


parser = argparse.ArgumentParser()
parser.add_argument('uncoordinated_csv', type=Path)
parser.add_argument('coordinated_csv', type=Path)
parser.add_argument('--output', type=Path, default=Path('intersection_preliminary_comparison.png'))
parser.add_argument('--summary-output', type=Path, default=None)
parser.add_argument('--threshold', type=float, default=2.5)
args = parser.parse_args()
raw = load_csv(args.uncoordinated_csv)
coordinated = load_csv(args.coordinated_csv)
colors = {'raw': '#466b9f', 'coordinated': '#d35d36'}
plt.rcParams.update({'font.size': 9.3, 'axes.titlesize': 10.8,
                     'font.family': 'sans-serif',
                     'font.sans-serif': ['DejaVu Sans', 'Noto Sans CJK SC'],
                     'pdf.fonttype': 42, 'ps.fonttype': 42,
                     'axes.spines.top': False, 'axes.spines.right': False,
                     'axes.facecolor': '#fbfcfd', 'figure.facecolor': 'white'})
fig, axes = plt.subplots(2, 2, figsize=(14, 10), constrained_layout=True)

ax = axes[0, 0]
for x, y in [(-12, 12), (12, 12), (-12, -12), (12, -12)]:
    ax.add_patch(Rectangle((x - 7, y - 7), 14, 14, facecolor='#66717b',
                           edgecolor='#343a40', alpha=0.18))
for data, key, label, style in [(raw, 'raw', 'Uncoordinated', '--'),
                                (coordinated, 'coordinated', 'TTC/CPA coordinated', '-')]:
    ax.plot(data['uav0_x'], data['uav0_y'], style, color=colors[key], linewidth=2,
            label=label + ' UAV 0')
    ax.plot(data['uav1_x'], data['uav1_y'], style, color=colors[key], linewidth=2,
            alpha=0.72, label=label + ' UAV 1')
ax.set(title='(a) Identical-route trajectory comparison', xlabel='World x / m', ylabel='World y / m',
       xlim=(-21, 21), ylim=(-21, 21), aspect='equal')
ax.grid(alpha=0.18); ax.legend(fontsize=7.6, ncol=2, loc='lower right')

ax = axes[0, 1]
ax.plot(raw['time'], raw['horizontal_separation'], '--', color=colors['raw'], linewidth=2,
        label='Uncoordinated')
ax.plot(coordinated['time'], coordinated['horizontal_separation'], color=colors['coordinated'],
        linewidth=2, label='TTC/CPA coordinated')
ax.axhline(args.threshold, color='#a23b45', linestyle=':', linewidth=1.3, label='Emergency threshold')
ax.fill_between(raw['time'], 0, args.threshold,
                where=raw['horizontal_separation'] < args.threshold,
                color='#a23b45', alpha=0.18, label='Baseline unsafe exposure')
ax.set(title='(b) Separation history and unsafe exposure', xlabel='Mission time / s',
       ylabel='Horizontal separation / m')
ax.grid(alpha=0.2); ax.legend(fontsize=8)

ax = axes[1, 0]
ax.plot(coordinated['time'], np.minimum(coordinated['ttc'], 13), color='#76528f', linewidth=1.8,
        label='TTC (clipped)')
ax.plot(coordinated['time'], coordinated['cpa'], color='#d47b35', linewidth=1.8,
        label='Predicted CPA')
yield_mask = coordinated['state'] == 'YIELD'
ax.fill_between(coordinated['time'], 0, 13, where=yield_mask, color='#d35d36', alpha=0.10,
                label='Latched yield')
ax.axhline(8, color='#76528f', linestyle='--', linewidth=1.0)
ax.axhline(4, color='#d47b35', linestyle=':', linewidth=1.1)
ax.set(title='(c) Coordinated run: prediction and intervention', xlabel='Mission time / s',
       ylabel='TTC / s or CPA / m', ylim=(0, 13))
ax.grid(alpha=0.2); ax.legend(fontsize=8)

ax = axes[1, 1]
raw_metrics = {'time': float(raw['time'][-1]), 'clearance': float(np.min(raw['horizontal_separation'])),
               'throughput': float(120 / raw['time'][-1])}
coord_metrics = {'time': float(coordinated['time'][-1]),
                 'clearance': float(np.min(coordinated['horizontal_separation'])),
                 'throughput': float(120 / coordinated['time'][-1])}
labels = ['Completion time', 'Minimum clearance', 'Throughput']
fields = ['time', 'clearance', 'throughput']
x = np.arange(3); width = 0.34
ratios = np.asarray([coord_metrics[field] / raw_metrics[field] for field in fields])
ax.bar(x - width / 2, np.ones(3), width, color=colors['raw'], alpha=0.82, label='Uncoordinated')
ax.bar(x + width / 2, ratios, width, color=colors['coordinated'], alpha=0.88,
       label='TTC/CPA coordinated')
for index, value in enumerate(ratios):
    ax.text(index + width / 2, value * 1.08, '{:.2f}x'.format(value), ha='center', fontsize=8)
ax.set_xticks(x)
ax.set_xticklabels(labels)
ax.set_yscale('log')
ax.set(title='(d) Normalized safety-efficiency trade-off',
       ylabel='Ratio to uncoordinated baseline (log scale)')
ax.grid(axis='y', alpha=0.2); ax.legend(fontsize=8)

summary = {
    'single_run_per_configuration': True,
    'uncoordinated': raw_metrics, 'coordinated': coord_metrics,
    'relative': {field: float(coord_metrics[field] / raw_metrics[field]) for field in fields},
    'uncoordinated_safety_violation': bool(raw_metrics['clearance'] < args.threshold),
    'coordinated_safety_violation': bool(coord_metrics['clearance'] < args.threshold),
}
fig.suptitle('Preliminary two-UAV intersection ablation (single run per configuration)',
             fontsize=14.5, fontweight='semibold')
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
