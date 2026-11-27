#!/usr/bin/env python3
"""Plot a publication-style diagnostic dashboard for a two-UAV intersection run."""
import argparse
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
from matplotlib.patches import Circle, Rectangle
import numpy as np


STATE_COLORS = {'NORMAL': '#4c78a8', 'WARNING': '#e6a23c', 'YIELD': '#d65f3c',
                'EMERGENCY': '#9c2f45', 'RECOVERY': '#2a9d8f', 'COMPLETE': '#66717b'}


def load(path):
    with path.open(newline='') as stream:
        rows = list(csv.DictReader(stream))
    if not rows:
        raise ValueError('Empty intersection CSV: {}'.format(path))
    complete = next((index for index, row in enumerate(rows)
                     if row['conflict_state'] == 'COMPLETE'), len(rows) - 1)
    rows = rows[:complete + 1]
    numeric = {}
    for key in rows[0]:
        if key not in ('phase', 'conflict_state'):
            numeric[key] = np.asarray([float(row[key]) for row in rows])
    return rows, numeric


def state_spans(rows, time):
    spans = []
    start = 0
    for index in range(1, len(rows)):
        if rows[index]['conflict_state'] != rows[start]['conflict_state']:
            spans.append((rows[start]['conflict_state'], time[start], time[index]))
            start = index
    spans.append((rows[start]['conflict_state'], time[start], time[-1]))
    return spans


def shade_states(ax, spans, alpha=0.09):
    for state, start, end in spans:
        ax.axvspan(start, end, color=STATE_COLORS.get(state, '#888888'), alpha=alpha,
                   linewidth=0)


def colored_trajectory(ax, x, y, rows, width=2.6):
    points = np.column_stack([x, y]).reshape(-1, 1, 2)
    segments = np.concatenate([points[:-1], points[1:]], axis=1)
    colors = [STATE_COLORS.get(row['conflict_state'], '#888888') for row in rows[:-1]]
    collection = LineCollection(segments, colors=colors, linewidths=width)
    ax.add_collection(collection)


parser = argparse.ArgumentParser()
parser.add_argument('csv_path', type=Path)
parser.add_argument('--output', type=Path, default=Path('intersection_diagnostics.png'))
parser.add_argument('--metrics-output', type=Path, default=None)
parser.add_argument('--emergency-distance', type=float, default=2.5)
parser.add_argument('--warning-ttc', type=float, default=8.0)
parser.add_argument('--warning-cpa', type=float, default=4.0)
parser.add_argument('--nominal-time', type=float, default=20.0)
args = parser.parse_args()

rows, data = load(args.csv_path)
t = data['time'] - data['time'][0]
spans = state_spans(rows, t)
states = np.asarray([row['conflict_state'] for row in rows])
completion_time = float(t[-1])
minimum_index = int(np.argmin(data['horizontal_separation']))
yield_mask = states == 'YIELD'
dt = np.diff(t, prepend=t[0])
state_duration = {state: float(np.sum(dt[states == state])) for state in STATE_COLORS}
metrics = {
    'completion_time_s': round(completion_time, 3),
    'nominal_time_s': args.nominal_time,
    'coordination_delay_s': round(max(0.0, completion_time - args.nominal_time), 3),
    'minimum_3d_separation_m': round(float(np.min(data['separation'])), 3),
    'minimum_horizontal_separation_m': round(float(np.min(data['horizontal_separation'])), 3),
    'minimum_predicted_cpa_m': round(float(np.min(data['cpa'])), 3),
    'yield_time_s': round(float(np.sum(dt[yield_mask])), 3),
    'throughput_vehicles_per_min': round(120.0 / max(completion_time, 1e-6), 3),
    'emergency_triggered': bool(np.any(states == 'EMERGENCY')),
    'safety_violation': bool(np.min(data['horizontal_separation']) < args.emergency_distance),
    'completed': bool(states[-1] == 'COMPLETE'),
    'state_duration_s': {key: round(value, 3) for key, value in state_duration.items()},
}

plt.rcParams.update({'font.size': 9.3, 'axes.titlesize': 10.7,
                     'font.family': 'sans-serif',
                     'font.sans-serif': ['DejaVu Sans', 'Noto Sans CJK SC'],
                     'pdf.fonttype': 42, 'ps.fonttype': 42,
                     'axes.spines.top': False, 'axes.spines.right': False,
                     'axes.facecolor': '#fbfcfd', 'figure.facecolor': 'white'})
fig = plt.figure(figsize=(15.5, 11), constrained_layout=True)
grid = fig.add_gridspec(3, 2)

ax = fig.add_subplot(grid[0, 0])
for x, y, color in [(-12, 12, '#596c7a'), (12, 12, '#8a6558'),
                    (-12, -12, '#77765e'), (12, -12, '#47746d')]:
    ax.add_patch(Rectangle((x - 7, y - 7), 14, 14, facecolor=color,
                           edgecolor='#343a40', alpha=0.28, linewidth=0.8))
colored_trajectory(ax, data['uav0_x'], data['uav0_y'], rows)
colored_trajectory(ax, data['uav1_x'], data['uav1_y'], rows)
ax.scatter(data['uav0_x'][0], data['uav0_y'][0], marker='o', color='#2f6b9a', s=42, label='UAV 0 start')
ax.scatter(data['uav1_x'][0], data['uav1_y'][0], marker='s', color='#9a4f42', s=42, label='UAV 1 start')
ax.scatter(data['uav0_x'][-1], data['uav0_y'][-1], marker='*', color='#2f6b9a', s=75)
ax.scatter(data['uav1_x'][-1], data['uav1_y'][-1], marker='*', color='#9a4f42', s=75)
for state in ('NORMAL', 'WARNING', 'YIELD', 'RECOVERY'):
    ax.plot([], [], color=STATE_COLORS[state], linewidth=3, label=state.title())
ax.set(title='(a) State-coloured trajectories through urban intersection', xlabel='World x / m',
       ylabel='World y / m', xlim=(-21, 21), ylim=(-21, 21), aspect='equal')
ax.grid(alpha=0.18); ax.legend(ncol=3, fontsize=7.4, loc='lower right')

ax = fig.add_subplot(grid[0, 1])
shade_states(ax, spans)
ax.plot(t, data['horizontal_separation'], color='#35618f', linewidth=2, label='Horizontal separation')
ax.plot(t, data['separation'], color='#6f8fa8', linewidth=1.1, alpha=0.75, label='3D separation')
ax.axhline(args.emergency_distance, color='#a23b45', linestyle='--', linewidth=1.2,
           label='Emergency threshold')
ax.scatter(t[minimum_index], data['horizontal_separation'][minimum_index], s=40,
           color='#a23b45', zorder=3, label='Closest approach')
ax.set(title='(b) Inter-vehicle clearance and controller phases', xlabel='Mission time / s',
       ylabel='Separation / m')
ax.grid(alpha=0.2); ax.legend(fontsize=7.8, ncol=2)

ax = fig.add_subplot(grid[1, 0])
shade_states(ax, spans)
finite_ttc = np.minimum(data['ttc'], args.warning_ttc * 1.6)
ax.plot(t, finite_ttc, color='#76528f', linewidth=1.8, label='TTC (clipped)')
ax.plot(t, data['cpa'], color='#d47b35', linewidth=1.7, label='Predicted CPA')
ax.axhline(args.warning_ttc, color='#76528f', linestyle='--', linewidth=1.0, label='TTC threshold')
ax.axhline(args.warning_cpa, color='#d47b35', linestyle=':', linewidth=1.2, label='CPA threshold')
ax.set(title='(c) Predictive conflict indicators', xlabel='Mission time / s',
       ylabel='TTC / s or CPA / m', ylim=(0, args.warning_ttc * 1.65))
ax.grid(alpha=0.2); ax.legend(fontsize=7.8, ncol=2)

ax = fig.add_subplot(grid[1, 1])
shade_states(ax, spans)
ax.plot(t, data['uav0_command_speed'], color='#35618f', linewidth=1.9, label='Priority UAV command')
ax.plot(t, data['uav1_command_speed'], color='#d35d36', linewidth=1.9, label='Yield UAV command')
ax.fill_between(t, 0, 1.25, where=yield_mask, color=STATE_COLORS['YIELD'], alpha=0.12,
                label='Yield interval')
ax.set(title='(d) Cooperative speed allocation and right-of-way', xlabel='Mission time / s',
       ylabel='Commanded horizontal speed / (m s$^{-1}$)', ylim=(-0.05, 1.35))
ax.grid(alpha=0.2); ax.legend(fontsize=8)

ax = fig.add_subplot(grid[2, 0], projection='polar')
relative_x = data['uav1_x'][minimum_index] - data['uav0_x'][minimum_index]
relative_y = data['uav1_y'][minimum_index] - data['uav0_y'][minimum_index]
radius = np.hypot(relative_x, relative_y)
angle = np.arctan2(relative_y, relative_x)
ax.scatter([angle], [radius], s=75, color='#d35d36', label='Yield UAV at closest approach')
angles = np.linspace(0, 2 * np.pi, 240)
ax.plot(angles, np.full_like(angles, args.emergency_distance), '--', color='#a23b45',
        linewidth=1.2, label='Emergency radius')
for sample in np.linspace(max(0, minimum_index - 100), min(len(t) - 1, minimum_index + 100), 16).astype(int):
    dx = data['uav1_x'][sample] - data['uav0_x'][sample]
    dy = data['uav1_y'][sample] - data['uav0_y'][sample]
    ax.scatter([np.arctan2(dy, dx)], [np.hypot(dx, dy)], c=[t[sample]], cmap='viridis',
               vmin=t[max(0, minimum_index - 100)], vmax=t[min(len(t) - 1, minimum_index + 100)],
               s=14, alpha=0.7)
ax.set(title='(e) Ego-centric polar conflict map near closest approach', rmax=max(8, radius + 2))
ax.legend(loc='lower center', bbox_to_anchor=(0.5, -0.24), fontsize=7.5)

ax = fig.add_subplot(grid[2, 1])
display_states = ['NORMAL', 'WARNING', 'YIELD', 'RECOVERY']
durations = [state_duration[state] for state in display_states]
bars = ax.barh(display_states, durations, color=[STATE_COLORS[state] for state in display_states], alpha=0.9)
for bar, value in zip(bars, durations):
    ax.text(value + 0.18, bar.get_y() + bar.get_height() / 2, '{:.1f} s'.format(value), va='center', fontsize=8)
ax.axvline(args.nominal_time, color='#59636b', linestyle=':', linewidth=1.1, label='Nominal no-yield travel time')
text = ('Minimum separation: {:.2f} m\nYield time: {:.2f} s\nCoordination delay: {:.2f} s\n'
        'Throughput: {:.2f} UAV min$^{{-1}}$').format(
            metrics['minimum_horizontal_separation_m'], metrics['yield_time_s'],
            metrics['coordination_delay_s'], metrics['throughput_vehicles_per_min'])
ax.text(0.98, 0.08, text, transform=ax.transAxes, ha='right', va='bottom', fontsize=8.5,
        bbox=dict(boxstyle='square,pad=0.45', facecolor='white', edgecolor='#adb5bd', alpha=0.9))
ax.set(title='(f) State occupancy and mission-level indicators', xlabel='Accumulated duration / s')
ax.grid(axis='x', alpha=0.2); ax.legend(fontsize=7.5, loc='lower right')

fig.suptitle('Two-UAV intersection conflict resolution | TTC/CPA coordination',
             fontsize=15, fontweight='semibold')
args.output.parent.mkdir(parents=True, exist_ok=True)
fig.savefig(args.output, dpi=240, bbox_inches='tight')
fig.savefig(args.output.with_suffix('.pdf'), bbox_inches='tight')
plt.close(fig)
metrics_path = args.metrics_output or args.output.with_name(args.output.stem + '_metrics.json')
metrics_path.parent.mkdir(parents=True, exist_ok=True)
with metrics_path.open('w') as stream:
    json.dump(metrics, stream, indent=2)
print(json.dumps(metrics, indent=2))
print('saved {}'.format(args.output))
print('saved {}'.format(args.output.with_suffix('.pdf')))
print('saved {}'.format(metrics_path))

