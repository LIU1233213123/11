#!/usr/bin/env python3
"""绘制双机交汇重复试验的统计诊断图。"""
import argparse
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np


COLORS = {'uncoordinated': '#466b9f', 'coordinated': '#d35d36'}
LABELS = {'uncoordinated': 'Uncoordinated', 'coordinated': 'TTC/CPA coordinated'}


def load_trial(path, threshold):
    rows = list(csv.DictReader(path.open(newline='')))
    if not rows:
        raise ValueError('Empty CSV: {}'.format(path))
    end = next((i for i, row in enumerate(rows) if row['phase'] == 'COMPLETE'), len(rows) - 1)
    rows = rows[:end + 1]
    t = np.asarray([float(row['time']) for row in rows])
    t -= t[0]
    separation = np.asarray([float(row['horizontal_separation']) for row in rows])
    dt = np.diff(t, prepend=t[0])
    states = np.asarray([row['conflict_state'] for row in rows])
    return {
        'path': str(path), 'time': t, 'separation': separation,
        'completion_time': float(t[-1]), 'minimum_clearance': float(np.min(separation)),
        'unsafe_exposure': float(np.sum(dt[separation < threshold])),
        'yield_time': float(np.sum(dt[states == 'YIELD'])),
        'throughput': float(120.0 / max(t[-1], 1e-6)),
        'completed': rows[-1]['phase'] == 'COMPLETE',
        'safe': bool(np.min(separation) >= threshold),
    }


def bootstrap_difference(first, second, statistic, rng, samples=10000):
    values = np.empty(samples)
    for index in range(samples):
        a = rng.choice(first, len(first), replace=True)
        b = rng.choice(second, len(second), replace=True)
        values[index] = statistic(b) - statistic(a)
    return np.percentile(values, [2.5, 50, 97.5])


def wilson(successes, total, z=1.96):
    if total == 0:
        return 0.0, 0.0
    p = successes / total
    denominator = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denominator
    half = z * np.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return center - half, center + half


parser = argparse.ArgumentParser(description='双机交汇批量统计图')
parser.add_argument('batch_dir', type=Path)
parser.add_argument('--output', type=Path, default=Path('intersection_batch_statistics.png'))
parser.add_argument('--summary-output', type=Path, default=None)
parser.add_argument('--threshold', type=float, default=2.5)
args = parser.parse_args()

trials = {}
for method in ('uncoordinated', 'coordinated'):
    files = sorted(args.batch_dir.glob('{}_[0-9][0-9].csv'.format(method)))
    if not files:
        raise ValueError('No {} trials in {}'.format(method, args.batch_dir))
    trials[method] = [load_trial(path, args.threshold) for path in files]

rng = np.random.default_rng(20261127)
summary = {'threshold_m': args.threshold, 'engineering_validation': True, 'methods': {}}
for method, items in trials.items():
    entry = {'runs': len(items), 'completed_runs': sum(item['completed'] for item in items),
             'safe_runs': sum(item['safe'] for item in items), 'trials': []}
    for field in ('completion_time', 'minimum_clearance', 'unsafe_exposure',
                  'yield_time', 'throughput'):
        values = np.asarray([item[field] for item in items])
        entry[field] = {'mean': round(float(np.mean(values)), 4),
                        'std': round(float(np.std(values, ddof=1)), 4) if len(values) > 1 else 0.0,
                        'median': round(float(np.median(values)), 4),
                        'min': round(float(np.min(values)), 4),
                        'max': round(float(np.max(values)), 4)}
    for item in items:
        entry['trials'].append({key: item[key] for key in
                                ('path', 'completion_time', 'minimum_clearance',
                                 'unsafe_exposure', 'yield_time', 'throughput', 'completed', 'safe')})
    summary['methods'][method] = entry

effects = {}
raw = trials['uncoordinated']
coordinated = trials['coordinated']
for field in ('completion_time', 'minimum_clearance', 'unsafe_exposure', 'throughput'):
    first = np.asarray([item[field] for item in raw])
    second = np.asarray([item[field] for item in coordinated])
    interval = bootstrap_difference(first, second, np.mean, rng)
    effects[field + '_mean_difference_coordinated_minus_uncoordinated'] = {
        'estimate': round(float(np.mean(second) - np.mean(first)), 4),
        'bootstrap_95_ci': [round(float(interval[0]), 4), round(float(interval[2]), 4)]}
summary['effects'] = effects

plt.rcParams.update({'font.size': 9.2, 'axes.titlesize': 10.6,
                     'font.family': 'sans-serif',
                     'font.sans-serif': ['DejaVu Sans', 'Noto Sans CJK SC'],
                     'pdf.fonttype': 42, 'ps.fonttype': 42,
                     'axes.spines.top': False, 'axes.spines.right': False,
                     'axes.facecolor': '#fbfcfd', 'figure.facecolor': 'white'})
fig = plt.figure(figsize=(15.5, 11), constrained_layout=True)
grid = fig.add_gridspec(3, 2)

ax = fig.add_subplot(grid[0, 0])
progress = np.linspace(0, 100, 240)
for method, items in trials.items():
    curves = np.asarray([np.interp(progress, np.linspace(0, 100, len(item['separation'])),
                                   item['separation']) for item in items])
    mean = np.mean(curves, axis=0)
    low, high = np.percentile(curves, [2.5, 97.5], axis=0)
    ax.plot(progress, mean, color=COLORS[method], linewidth=2, label=LABELS[method])
    ax.fill_between(progress, low, high, color=COLORS[method], alpha=0.16,
                    label='95% empirical band' if method == 'coordinated' else None)
ax.axhline(args.threshold, color='#a23b45', linestyle='--', linewidth=1.2,
           label='Safety threshold')
ax.set(title='(a) Separation profile repeatability', xlabel='Normalized mission progress / %',
       ylabel='Horizontal separation / m')
ax.grid(alpha=0.2); ax.legend(fontsize=7.6)

ax = fig.add_subplot(grid[0, 1])
values = [np.asarray([item['minimum_clearance'] for item in trials[m]])
          for m in ('uncoordinated', 'coordinated')]
parts = ax.violinplot(values, positions=[0, 1], widths=0.72, showmeans=True, showextrema=True)
for body, method in zip(parts['bodies'], ('uncoordinated', 'coordinated')):
    body.set_facecolor(COLORS[method]); body.set_edgecolor(COLORS[method]); body.set_alpha(0.58)
for position, (method, points) in enumerate(zip(('uncoordinated', 'coordinated'), values)):
    jitter = rng.normal(position, 0.045, len(points))
    ax.scatter(jitter, points, color=COLORS[method], edgecolor='white', linewidth=0.5,
               s=38, zorder=3)
ax.axhline(args.threshold, color='#a23b45', linestyle='--', linewidth=1.2)
ax.set(title='(b) Minimum-clearance distribution', ylabel='Minimum horizontal clearance / m',
       xticks=[0, 1], xticklabels=['Uncoordinated', 'Coordinated'])
ax.grid(axis='y', alpha=0.2)

ax = fig.add_subplot(grid[1, 0])
for position, method in enumerate(('uncoordinated', 'coordinated')):
    points = np.asarray([item['completion_time'] for item in trials[method]])
    ax.boxplot(points, positions=[position], widths=0.34, patch_artist=True,
               boxprops=dict(facecolor=COLORS[method], alpha=0.34, edgecolor=COLORS[method]),
               medianprops=dict(color='#20272d', linewidth=1.5),
               whiskerprops=dict(color=COLORS[method]), capprops=dict(color=COLORS[method]))
    ax.scatter(rng.normal(position, 0.055, len(points)), points, s=38,
               color=COLORS[method], edgecolor='white', linewidth=0.5, zorder=3)
ax.set(title='(c) Coordination delay and completion-time dispersion',
       ylabel='Completion time / s', xticks=[0, 1],
       xticklabels=['Uncoordinated', 'Coordinated'])
ax.grid(axis='y', alpha=0.2)

ax = fig.add_subplot(grid[1, 1])
for method in ('uncoordinated', 'coordinated'):
    values = np.sort([item['unsafe_exposure'] for item in trials[method]])
    probability = np.arange(1, len(values) + 1) / len(values)
    ax.step(values, probability, where='post', color=COLORS[method], linewidth=2,
            label=LABELS[method])
    ax.scatter(values, probability, color=COLORS[method], s=28, edgecolor='white', linewidth=0.4)
ax.set(title='(d) ECDF of unsafe exposure duration', xlabel='Time below safety threshold / s',
       ylabel='Empirical cumulative probability', ylim=(0, 1.04))
ax.grid(alpha=0.2); ax.legend(fontsize=8)

ax = fig.add_subplot(grid[2, 0])
for method in ('uncoordinated', 'coordinated'):
    x = np.asarray([item['completion_time'] for item in trials[method]])
    y = np.asarray([item['minimum_clearance'] for item in trials[method]])
    ax.scatter(x, y, s=58, color=COLORS[method], alpha=0.78, edgecolor='white', linewidth=0.6,
               label=LABELS[method])
    ax.errorbar(np.mean(x), np.mean(y), xerr=np.std(x, ddof=1), yerr=np.std(y, ddof=1),
                fmt='D', color=COLORS[method], capsize=4, markersize=7, linewidth=1.2)
ax.axhline(args.threshold, color='#a23b45', linestyle='--', linewidth=1.2,
           label='Safety threshold')
ax.set(title='(e) Safety-efficiency operating points', xlabel='Completion time / s',
       ylabel='Minimum clearance / m')
ax.grid(alpha=0.2); ax.legend(fontsize=7.8)

ax = fig.add_subplot(grid[2, 1])
methods = ('uncoordinated', 'coordinated')
rates = np.asarray([summary['methods'][m]['safe_runs'] / summary['methods'][m]['runs']
                    for m in methods])
intervals = [wilson(summary['methods'][m]['safe_runs'], summary['methods'][m]['runs'])
             for m in methods]
errors = np.asarray([[rates[i] - intervals[i][0] for i in range(2)],
                     [intervals[i][1] - rates[i] for i in range(2)]])
bars = ax.bar([0, 1], rates, color=[COLORS[m] for m in methods], alpha=0.82, width=0.58)
ax.errorbar([0, 1], rates, yerr=errors, fmt='none', ecolor='#303940', capsize=5, linewidth=1.2)
for bar, value, method in zip(bars, rates, methods):
    ax.text(bar.get_x() + bar.get_width() / 2, min(1.05, value + 0.08),
            '{}/{}'.format(summary['methods'][method]['safe_runs'], summary['methods'][method]['runs']),
            ha='center', fontsize=9)
clearance_effect = effects['minimum_clearance_mean_difference_coordinated_minus_uncoordinated']
time_effect = effects['completion_time_mean_difference_coordinated_minus_uncoordinated']
text = ('Clearance effect: {:+.2f} m [{:+.2f}, {:+.2f}]\n'
        'Time effect: {:+.2f} s [{:+.2f}, {:+.2f}]').format(
            clearance_effect['estimate'], *clearance_effect['bootstrap_95_ci'],
            time_effect['estimate'], *time_effect['bootstrap_95_ci'])
ax.text(0.5, 0.08, text, transform=ax.transAxes, ha='center', va='bottom', fontsize=8.2,
        bbox=dict(boxstyle='square,pad=0.42', facecolor='white', edgecolor='#adb5bd'))
ax.set(title='(f) Safe-run rate with Wilson 95% interval', ylabel='Safe-run proportion',
       xticks=[0, 1], xticklabels=['Uncoordinated', 'Coordinated'], ylim=(0, 1.18))
ax.grid(axis='y', alpha=0.2)

fig.suptitle('Repeated two-UAV intersection validation | safety-efficiency statistics',
             fontsize=15, fontweight='semibold')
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
