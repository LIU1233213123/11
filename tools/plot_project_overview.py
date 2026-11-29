#!/usr/bin/env python3
"""Create a project-level overview from completed scenario summaries."""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np


ROOT = Path(__file__).resolve().parents[1]


def read(relative):
    with (ROOT / relative).open() as stream:
        return json.load(stream)


parser = argparse.ArgumentParser()
parser.add_argument('--output', type=Path, required=True)
parser.add_argument('--summary-output', type=Path, required=True)
args = parser.parse_args()

city = read('results/01_城市静态场景/指标/city_batch_statistics_summary.json')['methods']
narrow = read('results/02_窄通道场景/指标/narrow_batch_statistics_summary.json')['methods']
intersection = read('results/03_双机交汇场景/指标/intersection_batch_statistics_summary.json')['methods']
robust = read('results/03_双机交汇场景/指标/intersection_robustness_statistics_summary.json')['profiles']

groups = [
    ('City\nbaseline', city['baseline']), ('City\nYOPO', city['yopo']),
    ('Corridor\nYOPO', narrow['raw']), ('Corridor\nshield', narrow['shield']),
    ('Intersection\nno coordination', intersection['uncoordinated']),
    ('Intersection\nTTC/CPA', intersection['coordinated']),
]
labels = [item[0] for item in groups]
colors = ['#35618f', '#d05a38', '#35618f', '#2a8f7b', '#8c4b4b', '#2a8f7b']

def rate(record, key):
    if key in record and isinstance(record[key], dict) and 'rate' in record[key]:
        return record[key]['rate']
    if key == 'safe':
        return record['safe_runs'] / record['runs']
    return np.nan

safe = []
for _, record in groups:
    if 'safety_rate' in record:
        safe.append(rate(record, 'safety_rate'))
    elif 'safe_runs' in record:
        safe.append(record['safe_runs'] / record['runs'])
    else:
        safe.append(1.0 - record['safety_violation']['rate'])
completed = [rate(record, 'success') if 'success' in record else record['completed_runs'] / record['runs'] for _, record in groups]
def mean_metric(record, *keys):
    for key in keys:
        if key in record:
            value = record[key]
            return float(value.get('mean', np.nan)) if isinstance(value, dict) else float(value)
    return np.nan


clearance = [mean_metric(record, 'min_clearance_m', 'minimum_clearance') for _, record in groups]
time = [mean_metric(record, 'duration_s', 'completion_time', 'completion_time_s') for _, record in groups]

plt.rcParams.update({'font.size': 9.0, 'axes.titlesize': 10.5, 'font.family': 'sans-serif',
                     'font.sans-serif': ['DejaVu Sans'], 'pdf.fonttype': 42, 'ps.fonttype': 42,
                     'axes.spines.top': False, 'axes.spines.right': False,
                     'axes.facecolor': '#fbfcfd', 'figure.facecolor': 'white'})
fig, axes = plt.subplots(2, 2, figsize=(14, 9), constrained_layout=True)
x = np.arange(len(labels))

ax = axes[0, 0]
width = 0.36
ax.bar(x - width / 2, completed, width, label='Mission completion', color='#35618f')
ax.bar(x + width / 2, safe, width, label='Safety rate', color='#2a8f7b')
ax.set_ylim(0, 1.12); ax.set_xticks(x); ax.set_xticklabels(labels, rotation=25, ha='right')
ax.set(title='(a) Completion and safety across scenarios', ylabel='Observed proportion')
ax.grid(axis='y', alpha=0.2); ax.legend(fontsize=8)

ax = axes[0, 1]
ax.bar(x, clearance, color=colors, alpha=0.86)
ax.axhline(3.0, color='#a23b45', linestyle='--', linewidth=1.1, label='3 m safety threshold')
ax.set_xticks(x); ax.set_xticklabels(labels, rotation=25, ha='right'); ax.set(title='(b) Mean minimum clearance', ylabel='Minimum clearance / m')
ax.grid(axis='y', alpha=0.2); ax.legend(fontsize=8)

ax = axes[1, 0]
ax.bar(x, time, color=colors, alpha=0.86)
ax.set_xticks(x); ax.set_xticklabels(labels, rotation=25, ha='right'); ax.set(title='(c) Mean completion time', ylabel='Completion time / s')
ax.grid(axis='y', alpha=0.2)

ax = axes[1, 1]
profile_labels = ['Moderate\ndisturbance', 'Severe\ndisturbance']
profile_clearance = [robust[name]['minimum_clearance_m']['mean'] for name in ('moderate', 'severe')]
profile_rmse = [robust[name]['decision_range_rmse_m']['mean'] for name in ('moderate', 'severe')]
xx = np.arange(2)
ax2 = ax.twinx()
bars = ax.bar(xx - 0.18, profile_clearance, 0.36, color='#2a8f7b', label='Clearance')
line = ax2.plot(xx + 0.18, profile_rmse, 'o-', color='#d05a38', linewidth=2, label='Decision range RMSE')
ax.axhline(2.5, color='#a23b45', linestyle='--', linewidth=1.0)
ax.set_xticks(xx, profile_labels); ax.set_ylabel('Minimum clearance / m', color='#2a8f7b')
ax2.set_ylabel('Range RMSE / m', color='#d05a38')
ax.set(title='(d) Robustness under delay and observation noise')
ax.grid(axis='y', alpha=0.2)
ax.legend([bars, line[0]], ['Clearance', 'Decision range RMSE'], fontsize=8, loc='upper left')

fig.suptitle('Project-level evaluation overview (completed simulation trials)', fontsize=14, fontweight='semibold')
args.output.parent.mkdir(parents=True, exist_ok=True)
fig.savefig(args.output, dpi=240, bbox_inches='tight'); fig.savefig(args.output.with_suffix('.pdf'), bbox_inches='tight')
plt.close(fig)

summary = {
    'city': {'baseline': city['baseline'], 'yopo': city['yopo']},
    'corridor': {'yopo': narrow['raw'], 'shield': narrow['shield']},
    'intersection': {'uncoordinated': intersection['uncoordinated'], 'coordinated': intersection['coordinated']},
    'robustness': robust,
}
args.summary_output.parent.mkdir(parents=True, exist_ok=True)
with args.summary_output.open('w') as stream:
    json.dump(summary, stream, indent=2, ensure_ascii=False)
print('saved {}'.format(args.output)); print('saved {}'.format(args.output.with_suffix('.pdf'))); print('saved {}'.format(args.summary_output))
