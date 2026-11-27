#!/usr/bin/env python3
"""Create publication-style repeated-trial statistics for the narrow corridor."""
import argparse
import csv
import json
import math
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Ellipse, Rectangle
import numpy as np


COLORS = {'raw': '#35618f', 'shield': '#d05a38'}
LABELS = {'raw': 'YOPO', 'shield': 'YOPO + safety shield'}


def load_csv(path):
    with path.open(newline='') as stream:
        rows = list(csv.DictReader(stream))
    if not rows:
        raise ValueError('Empty CSV: {}'.format(path))
    return {key: np.asarray([float(row[key]) if row[key] != 'inf' else 18.0
                             for row in rows]) for key in rows[0]}


def moving_average(values, window):
    window = max(1, int(window))
    if window == 1:
        return values
    kernel = np.ones(window) / window
    return np.convolve(np.pad(values, (window // 2, window - 1 - window // 2),
                              mode='edge'), kernel, mode='valid')


def flight_slice(data, altitude=4.5, goal_x=45.0):
    starts = np.flatnonzero(data['z'] >= altitude)
    start = int(starts[0]) if starts.size else 0
    ends = np.flatnonzero(data['x'][start:] >= goal_x)
    reached = bool(ends.size)
    end = start + int(ends[0]) if reached else len(data['x']) - 1
    return {key: value[start:end + 1] for key, value in data.items()}, reached


def summarize(path, goal_x):
    data, reached = flight_slice(load_csv(path), goal_x=goal_x)
    t = data['time'] - data['time'][0]
    dt = max(float(np.nanmedian(np.diff(t))), 1e-3)
    window = max(3, int(round(0.5 / dt)))
    velocity = np.column_stack([moving_average(data[key], window)
                                for key in ('vx', 'vy', 'vz')])
    acceleration = np.linalg.norm(np.gradient(velocity, dt, axis=0), axis=1)
    jerk = np.abs(np.gradient(moving_average(acceleration, window), dt))
    tracking = np.sqrt(sum((data[key] - data['setpoint_' + key]) ** 2
                           for key in ('x', 'y', 'z')))
    segment = np.sqrt(np.diff(data['x']) ** 2 + np.diff(data['y']) ** 2 +
                      np.diff(data['z']) ** 2)
    return data, {
        'file': path.name,
        'success': reached,
        'duration_s': float(t[-1]),
        'path_length_m': float(np.sum(segment)),
        'min_clearance_m': float(np.nanmin(data['front_distance'])),
        'p05_clearance_m': float(np.nanpercentile(data['front_distance'], 5)),
        'p95_acceleration_mps2': float(np.nanpercentile(acceleration, 95)),
        'p95_jerk_mps3': float(np.nanpercentile(jerk, 95)),
        'tracking_rms_m': float(np.sqrt(np.nanmean(tracking ** 2))),
        'lateral_rms_m': float(np.sqrt(np.nanmean(data['y'] ** 2))),
        'max_altitude_m': float(np.nanmax(data['z'])),
        'safety_violation': bool(np.nanmin(data['front_distance']) < 3.0),
    }


def bootstrap_ci(values, statistic=np.mean, samples=4000, seed=2026):
    values = np.asarray(values, dtype=float)
    if len(values) == 1:
        return float(values[0]), float(values[0])
    rng = np.random.default_rng(seed)
    estimates = [statistic(rng.choice(values, len(values), replace=True))
                 for _ in range(samples)]
    return tuple(np.percentile(estimates, [2.5, 97.5]))


def wilson(successes, total, z=1.96):
    if total == 0:
        return 0.0, 0.0
    p = successes / total
    denominator = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denominator
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return center - half, center + half


def bootstrap_ecdf(trials, grid, samples=1500, seed=2026):
    rng = np.random.default_rng(seed)
    curves = []
    for _ in range(samples):
        chosen = rng.integers(0, len(trials), len(trials))
        pooled = np.concatenate([trials[index] for index in chosen])
        curves.append([np.mean(pooled <= point) for point in grid])
    curves = np.asarray(curves)
    return np.percentile(curves, 2.5, axis=0), np.percentile(curves, 97.5, axis=0)


def confidence_ellipse(ax, x, y, color):
    if len(x) < 2:
        return
    covariance = np.cov(x, y)
    values, vectors = np.linalg.eigh(covariance)
    order = values.argsort()[::-1]
    values, vectors = values[order], vectors[:, order]
    angle = np.degrees(np.arctan2(vectors[1, 0], vectors[0, 0]))
    width, height = 2 * 1.96 * np.sqrt(np.maximum(values, 0))
    ax.add_patch(Ellipse((np.mean(x), np.mean(y)), width, height, angle=angle,
                         facecolor=color, edgecolor=color, alpha=0.12, linewidth=1.2))


parser = argparse.ArgumentParser()
parser.add_argument('batch_dir', type=Path)
parser.add_argument('--output', type=Path, default=Path('narrow_batch_statistics.png'))
parser.add_argument('--summary-output', type=Path, default=None)
parser.add_argument('--goal-x', type=float, default=45.0)
parser.add_argument('--title-suffix', default='repeated trials')
args = parser.parse_args()

records, flights = {}, {}
for method in ('raw', 'shield'):
    paths = sorted(args.batch_dir.glob('{}_[0-9][0-9].csv'.format(method)))
    if not paths:
        raise ValueError('No {} trial CSV files found in {}'.format(method, args.batch_dir))
    pairs = [summarize(path, args.goal_x) for path in paths]
    flights[method] = [pair[0] for pair in pairs]
    records[method] = [pair[1] for pair in pairs]

plt.rcParams.update({'font.size': 9.2, 'axes.titlesize': 10.5,
                     'font.family': 'sans-serif',
                     'font.sans-serif': ['DejaVu Sans', 'Noto Sans CJK SC'],
                     'pdf.fonttype': 42, 'ps.fonttype': 42,
                     'axes.spines.top': False, 'axes.spines.right': False,
                     'axes.facecolor': '#fbfcfd', 'figure.facecolor': 'white'})
fig, axes = plt.subplots(2, 3, figsize=(16, 9.8), constrained_layout=True)

ax = axes[0, 0]
for x, y, w, h in [(-5, 4, 70, 2), (-5, -6, 70, 2),
                    (18.5, -4, 3, 3), (33.5, 1, 3, 3), (45.5, -4, 3, 3)]:
    ax.add_patch(Rectangle((x, y), w, h, facecolor='#66717b', edgecolor='#343a40',
                           alpha=0.2, linewidth=0.7))
x_grid = np.linspace(0, args.goal_x, 181)
for method in ('raw', 'shield'):
    interpolated = []
    for flight in flights[method]:
        unique_x, indices = np.unique(flight['x'], return_index=True)
        interpolated.append(np.interp(x_grid, unique_x, flight['y'][indices]))
        ax.plot(flight['x'], flight['y'], color=COLORS[method], alpha=0.16, linewidth=0.8)
    values = np.asarray(interpolated)
    mean = np.mean(values, axis=0)
    low, high = np.percentile(values, [2.5, 97.5], axis=0)
    ax.fill_between(x_grid, low, high, color=COLORS[method], alpha=0.13)
    ax.plot(x_grid, mean, color=COLORS[method], linewidth=2.2, label=LABELS[method])
ax.set(title='(a) Trajectory ensemble and 95% trial envelope', xlabel='Forward x / m',
       ylabel='Lateral y / m', xlim=(-1, 47), ylim=(-6.5, 6.5))
ax.grid(alpha=0.2); ax.legend(fontsize=8)

ax = axes[0, 1]
positions = [1, 2, 4, 5]
raw_time_mean = np.mean([r['duration_s'] for r in records['raw']])
raw_clearance_mean = np.mean([r['min_clearance_m'] for r in records['raw']])
datasets = [[r['duration_s'] / raw_time_mean for r in records['raw']],
            [r['duration_s'] / raw_time_mean for r in records['shield']],
            [r['min_clearance_m'] / raw_clearance_mean for r in records['raw']],
            [r['min_clearance_m'] / raw_clearance_mean for r in records['shield']]]
parts = ax.violinplot(datasets, positions=positions, widths=0.75, showmedians=True,
                      showextrema=False)
for body, color in zip(parts['bodies'], [COLORS['raw'], COLORS['shield']] * 2):
    body.set_facecolor(color); body.set_edgecolor(color); body.set_alpha(0.32)
parts['cmedians'].set_color('#2f3437')
rng = np.random.default_rng(2026)
for position, values, color in zip(positions, datasets, [COLORS['raw'], COLORS['shield']] * 2):
    ax.scatter(position + rng.uniform(-0.12, 0.12, len(values)), values,
               color=color, s=20, alpha=0.8, zorder=3)
ax.set_xticks(positions, ['YOPO\ntime', 'Shield\ntime', 'YOPO\nclearance', 'Shield\nclearance'])
ax.axhline(1.0, color='#59636b', linestyle=':', linewidth=1.0, label='YOPO mean')
ax.set(title='(b) Trial distributions (violin + observations)',
       ylabel='Normalized value / YOPO mean')
ax.grid(axis='y', alpha=0.2)

ax = axes[0, 2]
grid = np.linspace(0.5, 18.0, 180)
for method in ('raw', 'shield'):
    trial_values = [flight['front_distance'] for flight in flights[method]]
    pooled = np.concatenate(trial_values)
    ecdf = np.asarray([np.mean(pooled <= point) for point in grid])
    low, high = bootstrap_ecdf(trial_values, grid)
    ax.fill_between(grid, low, high, color=COLORS[method], alpha=0.13)
    ax.plot(grid, ecdf, color=COLORS[method], linewidth=2, label=LABELS[method])
ax.axvline(3.0, color='#a23b45', linestyle='--', linewidth=1.1, label='3 m threshold')
ax.set(title='(c) Clearance ECDF with trial-bootstrap 95% CI', xlabel='Front clearance / m',
       ylabel='Cumulative probability', xlim=(0.5, 18), ylim=(0, 1.02))
ax.grid(alpha=0.2); ax.legend(fontsize=8)

ax = axes[1, 0]
for index, (field, title) in enumerate([('success', 'Mission success'),
                                        ('safety_violation', 'Safety violation')]):
    for method_index, method in enumerate(('raw', 'shield')):
        values = [int(r[field]) for r in records[method]]
        rate = np.mean(values); low, high = wilson(sum(values), len(values))
        x = index + (-0.10 if method_index == 0 else 0.10)
        ax.errorbar(x, rate, yerr=[[rate - low], [high - rate]], fmt='o', capsize=4,
                    color=COLORS[method], markersize=6,
                    label=LABELS[method] if index == 0 else None)
ax.set_xticks([0, 1])
ax.set_xticklabels(['Mission success', 'Safety violation'])
ax.set(title='(d) Binary outcomes with Wilson 95% intervals', ylabel='Observed proportion',
       ylim=(-0.04, 1.12))
ax.grid(axis='y', alpha=0.2); ax.legend(fontsize=8, loc='lower left')

ax = axes[1, 1]
for method in ('raw', 'shield'):
    x = np.asarray([r['duration_s'] for r in records[method]])
    y = np.asarray([r['min_clearance_m'] for r in records[method]])
    confidence_ellipse(ax, x, y, COLORS[method])
    ax.scatter(x, y, color=COLORS[method], s=32, alpha=0.8, label=LABELS[method])
    ax.scatter(np.mean(x), np.mean(y), marker='X', s=95, color=COLORS[method],
               edgecolor='white', linewidth=0.8, zorder=4)
ax.axhline(3.0, color='#a23b45', linestyle='--', linewidth=1.0)
ax.set(title='(e) Safety-efficiency operating space', xlabel='Completion time / s',
       ylabel='Minimum clearance / m')
ax.grid(alpha=0.2); ax.legend(fontsize=8)

ax = axes[1, 2]
metric_spec = [('Time', 'duration_s', -1), ('Clearance', 'min_clearance_m', 1),
               ('Lateral RMS', 'lateral_rms_m', -1), ('Max altitude', 'max_altitude_m', -1),
               ('P95 accel.', 'p95_acceleration_mps2', -1), ('P95 jerk', 'p95_jerk_mps3', -1),
               ('Tracking RMS', 'tracking_rms_m', -1)]
y_positions = np.arange(len(metric_spec))
effects, lows, highs = [], [], []
rng = np.random.default_rng(2026)
for _, field, direction in metric_spec:
    raw = np.asarray([r[field] for r in records['raw']])
    shield = np.asarray([r[field] for r in records['shield']])
    denominator = max(abs(np.mean(raw)), 1e-6)
    effect = direction * 100 * (np.mean(shield) - np.mean(raw)) / denominator
    samples = []
    for _ in range(4000):
        a = rng.choice(raw, len(raw), replace=True); b = rng.choice(shield, len(shield), replace=True)
        samples.append(direction * 100 * (np.mean(b) - np.mean(a)) / max(abs(np.mean(a)), 1e-6))
    low, high = np.percentile(samples, [2.5, 97.5])
    effects.append(effect); lows.append(low); highs.append(high)
colors = ['#2a8f7b' if value >= 0 else '#bd4b42' for value in effects]
ax.errorbar(effects, y_positions, xerr=[np.asarray(effects) - lows, highs - np.asarray(effects)],
            fmt='none', ecolor='#59636b', capsize=3, linewidth=1.1)
ax.scatter(effects, y_positions, c=colors, s=42, zorder=3)
ax.axvline(0, color='#59636b', linewidth=0.9)
ax.set_yticks(y_positions)
ax.set_yticklabels([item[0] for item in metric_spec])
ax.set_xscale('symlog', linthresh=25, linscale=0.8)
ax.invert_yaxis()
ax.set(title='(f) Shield effect with bootstrap 95% CI', xlabel='Relative improvement / % (positive is better)')
ax.grid(axis='x', alpha=0.2)

counts = '{}/{} trials'.format(len(records['raw']), len(records['shield']))
fig.suptitle('Narrow-corridor ablation | {} | YOPO/shield: {}'.format(args.title_suffix, counts),
             fontsize=14.5, fontweight='semibold')
args.output.parent.mkdir(parents=True, exist_ok=True)
fig.savefig(args.output, dpi=240, bbox_inches='tight')
fig.savefig(args.output.with_suffix('.pdf'), bbox_inches='tight')
plt.close(fig)

summary = {'trial_count': {method: len(items) for method, items in records.items()}, 'methods': {}}
for method in ('raw', 'shield'):
    method_summary = {}
    for _, field, _ in metric_spec:
        values = [r[field] for r in records[method]]
        method_summary[field] = {'mean': float(np.mean(values)), 'std': float(np.std(values, ddof=1)) if len(values) > 1 else 0.0,
                                 'ci95': list(map(float, bootstrap_ci(values)))}
    for field in ('success', 'safety_violation'):
        values = [int(r[field]) for r in records[method]]
        method_summary[field] = {'count': int(sum(values)), 'rate': float(np.mean(values)),
                                 'wilson_ci95': list(map(float, wilson(sum(values), len(values))))}
    summary['methods'][method] = method_summary
summary['trials'] = records
summary_path = args.summary_output or args.output.with_name(args.output.stem + '_summary.json')
summary_path.parent.mkdir(parents=True, exist_ok=True)
with summary_path.open('w') as stream:
    json.dump(summary, stream, indent=2)
print('saved {}'.format(args.output))
print('saved {}'.format(args.output.with_suffix('.pdf')))
print('saved {}'.format(summary_path))
