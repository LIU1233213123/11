#!/usr/bin/env python3
"""Create a publication-style diagnostic dashboard for one static flight."""
import argparse
import csv
import json
import math
import os

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
from matplotlib.colors import Normalize
from matplotlib.patches import Rectangle
from mpl_toolkits.mplot3d import Axes3D  # noqa: F401, registers the 3D projection
import numpy as np


def load_csv(path):
    with open(path, newline='') as stream:
        raw = list(csv.DictReader(stream))
    if not raw:
        raise ValueError('CSV contains no samples: {}'.format(path))
    columns = {}
    for key in raw[0]:
        columns[key] = np.asarray([float(row[key]) if row[key] != 'inf' else 18.0 for row in raw])
    return columns


def moving_average(values, window):
    if window <= 1:
        return values.copy()
    kernel = np.ones(window, dtype=float) / window
    padded = np.pad(values, (window // 2, window - 1 - window // 2), mode='edge')
    return np.convolve(padded, kernel, mode='valid')


def flight_slice(data, altitude, goal_x):
    start_candidates = np.flatnonzero(data['z'] >= altitude)
    start = int(start_candidates[0]) if start_candidates.size else 0
    end_candidates = np.flatnonzero(data['x'][start:] >= goal_x)
    end = start + int(end_candidates[0]) if end_candidates.size else len(data['x']) - 1
    return slice(start, end + 1)


def path_length(x, y, z):
    return float(np.sum(np.sqrt(np.diff(x) ** 2 + np.diff(y) ** 2 + np.diff(z) ** 2)))


def colored_line(ax, x, y, values, cmap='viridis', linewidth=2.6):
    points = np.column_stack([x, y]).reshape(-1, 1, 2)
    segments = np.concatenate([points[:-1], points[1:]], axis=1)
    collection = LineCollection(segments, cmap=cmap, norm=Normalize(np.nanmin(values), np.nanmax(values)))
    collection.set_array(values[:-1])
    collection.set_linewidth(linewidth)
    ax.add_collection(collection)
    return collection


def add_narrow_geometry(ax):
    style = dict(facecolor='#606a73', edgecolor='#343a40', alpha=0.34, linewidth=0.8)
    for x, y, width, height in [(-5, 4, 70, 2), (-5, -6, 70, 2),
                                (18.5, -4, 3, 3), (33.5, 1, 3, 3), (45.5, -4, 3, 3)]:
        ax.add_patch(Rectangle((x, y), width, height, **style))
    ax.text(0.02, 0.95, '8 m nominal corridor', transform=ax.transAxes,
            fontsize=8.5, color='#495057', va='top')


parser = argparse.ArgumentParser()
parser.add_argument('csv_path')
parser.add_argument('--output', default='static_diagnostics.png')
parser.add_argument('--metrics-output', default=None)
parser.add_argument('--scenario', choices=['city', 'narrow'], default='narrow')
parser.add_argument('--method-label', default='YOPO')
parser.add_argument('--goal-x', type=float, default=45.0)
parser.add_argument('--flight-altitude', type=float, default=4.5)
parser.add_argument('--safe-distance', type=float, default=3.0)
args = parser.parse_args()

all_data = load_csv(args.csv_path)
required = {'time', 'x', 'y', 'z', 'vx', 'vy', 'vz', 'speed', 'front_distance',
            'setpoint_x', 'setpoint_y', 'setpoint_z'}
missing = required.difference(all_data)
if missing:
    raise ValueError('Enhanced recorder columns missing: {}'.format(', '.join(sorted(missing))))

cut = flight_slice(all_data, args.flight_altitude, args.goal_x)
data = {key: values[cut] for key, values in all_data.items()}
t = data['time'] - data['time'][0]
dt = max(float(np.nanmedian(np.diff(t))), 1e-3)
window = max(3, int(round(0.5 / dt)))
speed = moving_average(data['speed'], window)
velocity = np.column_stack([moving_average(data[key], window) for key in ('vx', 'vy', 'vz')])
acceleration = np.linalg.norm(np.gradient(velocity, dt, axis=0), axis=1)
jerk = np.abs(np.gradient(moving_average(acceleration, window), dt))
tracking_error = np.sqrt((data['x'] - data['setpoint_x']) ** 2 +
                         (data['y'] - data['setpoint_y']) ** 2 +
                         (data['z'] - data['setpoint_z']) ** 2)

metrics = {
    'method': args.method_label,
    'scenario': args.scenario,
    'duration_s': round(float(t[-1]), 3),
    'path_length_m': round(path_length(data['x'], data['y'], data['z']), 3),
    'minimum_front_distance_m': round(float(np.nanmin(data['front_distance'])), 3),
    'maximum_speed_mps': round(float(np.nanmax(speed)), 3),
    'p95_acceleration_mps2': round(float(np.nanpercentile(acceleration, 95)), 3),
    'p95_jerk_mps3': round(float(np.nanpercentile(jerk, 95)), 3),
    'rms_tracking_error_m': round(float(np.sqrt(np.nanmean(tracking_error ** 2))), 3),
    'rms_lateral_deviation_m': round(float(np.sqrt(np.nanmean(data['y'] ** 2))), 3),
    'altitude_range_m': [round(float(np.nanmin(data['z'])), 3), round(float(np.nanmax(data['z'])), 3)],
    'goal_reached': bool(data['x'][-1] >= args.goal_x),
}

plt.rcParams.update({
    'font.size': 9.5, 'axes.titlesize': 11, 'axes.labelsize': 9.5,
    'font.family': 'sans-serif', 'font.sans-serif': ['DejaVu Sans', 'Noto Sans CJK SC'],
    'pdf.fonttype': 42, 'ps.fonttype': 42,
    'axes.spines.top': False, 'axes.spines.right': False,
    'figure.facecolor': 'white', 'axes.facecolor': '#fbfcfd',
})
fig = plt.figure(figsize=(14, 12), constrained_layout=True)
grid = fig.add_gridspec(3, 2)

ax = fig.add_subplot(grid[0, 0])
if args.scenario == 'narrow':
    add_narrow_geometry(ax)
line = colored_line(ax, data['x'], data['y'], data['z'], cmap='plasma')
ax.plot([data['x'][0], args.goal_x], [0, 0], '--', color='#6c757d', linewidth=1.1, label='Reference')
ax.scatter(data['x'][0], data['y'][0], c='#2a9d8f', s=45, zorder=4, label='Start')
ax.scatter(data['x'][-1], data['y'][-1], c='#d1495b', s=45, zorder=4, label='Goal segment')
fig.colorbar(line, ax=ax, pad=0.01, label='Altitude / m')
ax.set(title='(a) Plan-view trajectory and obstacle layout', xlabel='Forward x / m', ylabel='Lateral y / m')
ax.set_xlim(min(-2, np.min(data['x']) - 2), max(args.goal_x + 3, np.max(data['x']) + 2))
ax.set_ylim(-7, 7 if args.scenario == 'narrow' else max(7, np.max(np.abs(data['y'])) + 2))
ax.grid(alpha=0.24)
ax.legend(loc='lower right', frameon=True)

ax3d = fig.add_subplot(grid[0, 1], projection='3d')
scatter = ax3d.scatter(data['x'][::3], data['y'][::3], data['z'][::3], c=t[::3],
                       cmap='viridis', s=7, depthshade=False)
ax3d.plot(data['x'], data['y'], data['z'], color='#264653', alpha=0.55, linewidth=1.0)
fig.colorbar(scatter, ax=ax3d, pad=0.08, shrink=0.72, label='Flight time / s')
ax3d.set(title='(b) Three-dimensional flight trajectory', xlabel='x / m', ylabel='y / m', zlabel='z / m')
ax3d.view_init(elev=24, azim=-63)

ax = fig.add_subplot(grid[1, 0])
ax.plot(t, data['z'], color='#1d6996', linewidth=1.8, label='Measured altitude')
ax.plot(t, data['setpoint_z'], '--', color='#e17c05', linewidth=1.2, label='Altitude setpoint')
ax.axhspan(3.0, 8.0, color='#2a9d8f', alpha=0.08, label='Safety envelope')
ax.set(title='(c) Altitude tracking and safety envelope', xlabel='Time / s', ylabel='Altitude / m')
ax.grid(alpha=0.24)
ax.legend(ncol=3, fontsize=8)

ax = fig.add_subplot(grid[1, 1])
ax.plot(t, speed, color='#1d6996', linewidth=1.8, label='Speed')
ax.plot(t, acceleration, color='#e17c05', alpha=0.85, linewidth=1.0, label='Acceleration')
ax.plot(t, jerk, color='#cc503e', alpha=0.48, linewidth=0.8, label='Jerk')
ax.set(title='(d) Kinematic smoothness', xlabel='Time / s', ylabel='Magnitude')
ax.set_ylim(0, np.nanpercentile(np.concatenate([speed, acceleration, jerk]), 99) * 1.15)
ax.grid(alpha=0.24)
ax.legend(ncol=3, fontsize=8)

ax = fig.add_subplot(grid[2, 0])
ax.plot(t, data['front_distance'], color='#2a6f97', linewidth=1.7, label='Front depth percentile')
ax.axhline(args.safe_distance, color='#c44536', linestyle='--', linewidth=1.3, label='Safety threshold')
ax.fill_between(t, 0, args.safe_distance, color='#c44536', alpha=0.08)
ax.set(title='(e) Perceived obstacle clearance', xlabel='Time / s', ylabel='Distance / m', ylim=(0, 18.8))
ax.grid(alpha=0.24)
ax.legend(fontsize=8)

ax = fig.add_subplot(grid[2, 1])
ax.plot(t, tracking_error, color='#7a5195', linewidth=1.4, label='3D setpoint error')
ax.plot(t, np.abs(data['y']), color='#2a9d8f', linewidth=1.4, label='Absolute corridor offset')
ax.axhline(metrics['rms_tracking_error_m'], color='#7a5195', linestyle=':', linewidth=1.2,
           label='Tracking RMS')
ax.set(title='(f) Control tracking and corridor centering', xlabel='Time / s', ylabel='Error / m')
ax.grid(alpha=0.24)
ax.legend(fontsize=8)

fig.suptitle('{} | {} static-flight diagnostics'.format(args.method_label, args.scenario.title()),
             fontsize=15, fontweight='semibold')
fig.savefig(args.output, dpi=220, bbox_inches='tight')
plt.close(fig)

metrics_path = args.metrics_output or os.path.splitext(args.output)[0] + '_metrics.json'
with open(metrics_path, 'w') as stream:
    json.dump(metrics, stream, indent=2)
print(json.dumps(metrics, indent=2))
print('saved {}'.format(args.output))
print('saved {}'.format(metrics_path))
