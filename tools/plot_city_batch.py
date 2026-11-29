#!/usr/bin/env python3
"""Generate publication-style statistics for repeated city-scene trials."""
import argparse
import csv
import json
import math
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np


COLORS = {'baseline': '#35618f', 'yopo': '#d05a38'}
LABELS = {'baseline': 'Depth-reactive baseline', 'yopo': 'YOPO'}
GOALS = {'baseline': 45.0, 'yopo': 48.0}


def load_csv(path):
    with path.open(newline='') as stream:
        rows = list(csv.DictReader(stream))
    if not rows:
        raise ValueError('空CSV: {}'.format(path))
    result = {}
    for key in rows[0]:
        values = []
        for row in rows:
            value = row[key]
            values.append(float(value) if value not in ('', 'nan') else np.nan)
        result[key] = np.asarray(values, dtype=float)
    return result


def moving_average(values, window):
    window = max(1, int(window))
    if window == 1:
        return values
    kernel = np.ones(window) / window
    padded = np.pad(values, (window // 2, window - 1 - window // 2), mode='edge')
    return np.convolve(padded, kernel, mode='valid')


def summarize(path, method):
    data = load_csv(path)
    goal = GOALS[method]
    starts = np.flatnonzero(data['z'] >= 4.5)
    start = int(starts[0]) if starts.size else 0
    reaches = np.flatnonzero(data['x'][start:] >= goal)
    success = bool(reaches.size)
    end = start + int(reaches[0]) if success else len(data['x']) - 1
    sliced = {key: value[start:end + 1] for key, value in data.items()}
    t = sliced['time'] - sliced['time'][0]
    dt = max(float(np.nanmedian(np.diff(t))), 1e-3) if len(t) > 1 else 0.05
    vx = np.column_stack([moving_average(sliced[k], max(3, int(round(0.5 / dt))))
                          for k in ('vx', 'vy', 'vz')])
    acceleration = np.linalg.norm(np.gradient(vx, dt, axis=0), axis=1)
    segment = np.sqrt(np.diff(sliced['x']) ** 2 + np.diff(sliced['y']) ** 2 + np.diff(sliced['z']) ** 2)
    tracking = np.sqrt(sum((sliced[k] - sliced['setpoint_' + k]) ** 2 for k in ('x', 'y', 'z')))
    front = np.nan_to_num(sliced['front_distance'], nan=18.0, posinf=18.0)
    return sliced, {
        'file': path.name, 'success': success,
        'duration_s': float(t[-1]), 'final_x_m': float(sliced['x'][-1]),
        'path_length_m': float(np.sum(segment)), 'min_clearance_m': float(np.min(front)),
        'p05_clearance_m': float(np.percentile(front, 5)),
        'p95_acceleration_mps2': float(np.percentile(acceleration, 95)),
        'tracking_rms_m': float(np.sqrt(np.nanmean(tracking ** 2))),
        'lateral_rms_m': float(np.sqrt(np.nanmean(sliced['y'] ** 2))),
        'max_altitude_m': float(np.nanmax(sliced['z'])),
        'safety_violation': bool(np.min(front) < 3.0),
    }


def wilson(successes, total, z=1.96):
    if not total:
        return 0.0, 0.0
    p = successes / total
    denominator = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denominator
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return center - half, center + half


def bootstrap_difference(a, b, seed=2026, samples=4000):
    rng = np.random.default_rng(seed)
    values = []
    for _ in range(samples):
        values.append(np.mean(rng.choice(b, len(b), replace=True)) -
                      np.mean(rng.choice(a, len(a), replace=True)))
    return np.percentile(values, [2.5, 97.5])


parser = argparse.ArgumentParser()
parser.add_argument('batch_dir', type=Path)
parser.add_argument('--output', type=Path, required=True)
parser.add_argument('--summary-output', type=Path, required=True)
args = parser.parse_args()

records, flights = {}, {}
for method in ('baseline', 'yopo'):
    paths = sorted(args.batch_dir.glob('{}_??.csv'.format(method)))
    if not paths:
        raise ValueError('未找到 {} 试验'.format(method))
    pairs = [summarize(path, method) for path in paths]
    flights[method] = [pair[0] for pair in pairs]
    records[method] = [pair[1] for pair in pairs]

plt.rcParams.update({'font.size': 9.0, 'axes.titlesize': 10.5,
                     'font.family': 'sans-serif', 'font.sans-serif': ['DejaVu Sans', 'Noto Sans CJK SC'],
                     'pdf.fonttype': 42, 'ps.fonttype': 42,
                     'axes.spines.top': False, 'axes.spines.right': False,
                     'axes.facecolor': '#fbfcfd', 'figure.facecolor': 'white'})
fig, axes = plt.subplots(2, 3, figsize=(16, 9.5), constrained_layout=True)

# (a) trajectory ensemble
ax = axes[0, 0]
for method in ('baseline', 'yopo'):
    grid = np.linspace(0, GOALS[method], 180)
    curves = []
    for flight in flights[method]:
        unique_x, indices = np.unique(flight['x'], return_index=True)
        if len(unique_x) > 1:
            curves.append(np.interp(grid, unique_x, flight['y'][indices]))
            ax.plot(flight['x'], flight['y'], color=COLORS[method], alpha=0.16, linewidth=0.8)
    if curves:
        values = np.asarray(curves)
        ax.fill_between(grid, np.percentile(values, 2.5, axis=0), np.percentile(values, 97.5, axis=0),
                        color=COLORS[method], alpha=0.14)
        ax.plot(grid, np.mean(values, axis=0), color=COLORS[method], linewidth=2.2, label=LABELS[method])
ax.axhline(0, color='#66717b', linewidth=0.6)
ax.set(title='(a) Trial trajectories with 95% envelope', xlabel='Forward position x / m', ylabel='Lateral position y / m')
ax.grid(alpha=0.2); ax.legend(fontsize=8)

# (b) completion and safety with Wilson intervals
ax = axes[0, 1]
labels, positions = [], []
for i, method in enumerate(('baseline', 'yopo')):
    for j, (label, field) in enumerate((('完成率', 'success'), ('安全率', 'safety'))):
        values = [int(r['success']) if field == 'success' else int(not r['safety_violation']) for r in records[method]]
        low, high = wilson(sum(values), len(values)); rate = np.mean(values)
        x = i * 2 + j
        ax.errorbar(x, rate, yerr=[[rate - low], [high - rate]], fmt='o', capsize=4,
                    color=COLORS[method], markersize=7)
        labels.append('{}\n{}'.format(LABELS[method], {'完成率': 'completion', '安全率': 'safety'}[label])); positions.append(x)
ax.set_xticks(positions, labels); ax.set_ylim(-0.05, 1.12)
ax.set(title='(b) Completion and safety rate (Wilson 95% CI)', ylabel='Observed proportion')
ax.grid(axis='y', alpha=0.2)

# (c) clearance ECDF
ax = axes[0, 2]
grid = np.linspace(0.5, 18, 180)
for method in ('baseline', 'yopo'):
    pooled = np.concatenate([np.nan_to_num(f['front_distance'], nan=18.0, posinf=18.0) for f in flights[method]])
    ax.plot(grid, [np.mean(pooled <= value) for value in grid], color=COLORS[method], linewidth=2,
            label=LABELS[method])
ax.axvline(3, color='#a23b45', linestyle='--', linewidth=1.1, label='3 m safety threshold')
ax.set(title='(c) Empirical CDF of front clearance', xlabel='Front clearance / m', ylabel='Cumulative probability', ylim=(0, 1.02))
ax.grid(alpha=0.2); ax.legend(fontsize=8)

# (d) time/path distributions
ax = axes[1, 0]
metrics = [('duration_s', 'Completion time / s'), ('path_length_m', 'Path length / m')]
x = np.arange(2)
width = 0.33
for offset, method in ((-width / 2, 'baseline'), (width / 2, 'yopo')):
    means = [np.mean([r[key] for r in records[method]]) for key, _ in metrics]
    stds = [np.std([r[key] for r in records[method]], ddof=1) if len(records[method]) > 1 else 0 for key, _ in metrics]
    ax.bar(x + offset, means, width, yerr=stds, capsize=4, color=COLORS[method], alpha=0.82, label=LABELS[method])
    for i, r in enumerate(records[method]):
        ax.scatter(x + offset + np.random.default_rng(100 + i).uniform(-0.08, 0.08),
                   [r[key] for key, _ in metrics], color='#222222', s=16, zorder=3)
ax.set_xticks(x, [label for _, label in metrics]); ax.set(title='(d) Efficiency metrics: mean +/- SD and trials', ylabel='Value')
ax.grid(axis='y', alpha=0.2); ax.legend(fontsize=8)

# (e) trial progress / timeout visibility
ax = axes[1, 1]
for method in ('baseline', 'yopo'):
    values = [r['final_x_m'] for r in records[method]]
    ax.scatter(np.arange(1, len(values) + 1), values, s=58, color=COLORS[method], label=LABELS[method])
    for i, value in enumerate(values, 1):
        ax.text(i, value + 0.45, 'success' if records[method][i - 1]['success'] else 'timeout', ha='center',
                fontsize=8, color=COLORS[method])
ax.axhline(45, color='#66717b', linestyle=':', label='Baseline goal 45 m')
ax.axhline(48, color='#a23b45', linestyle='--', label='YOPO goal 48 m')
ax.set(title='(e) Final progress and goal lines', xlabel='Trial index', ylabel='Final forward position x / m', xticks=[1, 2, 3])
ax.grid(alpha=0.2); ax.legend(fontsize=7, loc='lower right')

# (f) effect plot
ax = axes[1, 2]
spec = [('Completion time', 'duration_s', -1), ('Path length', 'path_length_m', -1), ('Minimum clearance', 'min_clearance_m', 1),
        ('Lateral RMS', 'lateral_rms_m', -1), ('Tracking RMS', 'tracking_rms_m', -1), ('95% acceleration', 'p95_acceleration_mps2', -1)]
effects, lows, highs = [], [], []
for _, field, direction in spec:
    a = np.asarray([r[field] for r in records['baseline']]); b = np.asarray([r[field] for r in records['yopo']])
    denominator = max(abs(np.mean(a)), 1e-6)
    effects.append(direction * 100 * (np.mean(b) - np.mean(a)) / denominator)
    ci = bootstrap_difference(a, b)
    lows.append(direction * 100 * (ci[0] / denominator)); highs.append(direction * 100 * (ci[1] / denominator))
y = np.arange(len(spec))
ax.errorbar(effects, y, xerr=[np.asarray(effects) - lows, np.asarray(highs) - effects], fmt='none',
            ecolor='#59636b', capsize=3, linewidth=1.1)
ax.scatter(effects, y, c=['#2a8f7b' if value >= 0 else '#bd4b42' for value in effects], s=42, zorder=3)
ax.axvline(0, color='#59636b', linewidth=0.9); ax.set_yticks(y, [item[0] for item in spec]); ax.invert_yaxis()
ax.set(title='(f) YOPO change relative to baseline', xlabel='Relative improvement / % (positive is better)'); ax.grid(axis='x', alpha=0.2)

fig.suptitle('City static-scene repeated trials (real records; YOPO includes one timeout)', fontsize=14, fontweight='semibold')
args.output.parent.mkdir(parents=True, exist_ok=True)
fig.savefig(args.output, dpi=240, bbox_inches='tight'); fig.savefig(args.output.with_suffix('.pdf'), bbox_inches='tight')
plt.close(fig)

summary = {'trial_count': {method: len(items) for method, items in records.items()}, 'methods': {}}
for method in ('baseline', 'yopo'):
    summary['methods'][method] = {'trials': records[method]}
    values = [int(r['success']) for r in records[method]]
    summary['methods'][method]['success'] = {'count': int(sum(values)), 'rate': float(np.mean(values)),
                                             'wilson_ci95': list(map(float, wilson(sum(values), len(values))))}
    values = [int(not r['safety_violation']) for r in records[method]]
    summary['methods'][method]['safety_rate'] = {'count': int(sum(values)), 'rate': float(np.mean(values)),
                                                 'wilson_ci95': list(map(float, wilson(sum(values), len(values))))}
for method in ('baseline', 'yopo'):
    for field in ('duration_s', 'path_length_m', 'min_clearance_m', 'final_x_m', 'tracking_rms_m'):
        values = [r[field] for r in records[method]]
        summary['methods'][method][field] = {'mean': float(np.mean(values)), 'std': float(np.std(values, ddof=1))}
args.summary_output.parent.mkdir(parents=True, exist_ok=True)
with args.summary_output.open('w') as stream:
    json.dump(summary, stream, indent=2, ensure_ascii=False)
print('saved {}'.format(args.output)); print('saved {}'.format(args.output.with_suffix('.pdf'))); print('saved {}'.format(args.summary_output))
