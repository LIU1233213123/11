#!/usr/bin/env python3
"""Plot the effective flight segment and export reproducible run metrics."""
import argparse
import csv
import json
import math
import os

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt


def load_rows(path):
    with open(path, newline='') as stream:
        rows = list(csv.DictReader(stream))
    if not rows:
        raise ValueError('CSV contains no samples: {}'.format(path))
    return [{key: float(value) if value != 'inf' else 18.0 for key, value in row.items()} for row in rows]


def effective_flight(rows, altitude, goal_x, goal_tolerance):
    start = next((i for i, row in enumerate(rows) if row['z'] >= altitude), 0)
    end = next((i for i in range(start, len(rows)) if rows[i]['x'] >= goal_x - goal_tolerance), len(rows) - 1)
    return rows[start:end + 1]


def encounter_intervals(rows, threshold, merge_gap=2.5):
    hits = [row['time'] for row in rows if row['front_distance'] < threshold]
    if not hits:
        return []
    intervals = [[hits[0], hits[0]]]
    for stamp in hits[1:]:
        if stamp - intervals[-1][1] > merge_gap:
            intervals.append([stamp, stamp])
        else:
            intervals[-1][1] = stamp
    return intervals


def path_length(rows):
    return sum(math.sqrt((b['x'] - a['x']) ** 2 + (b['y'] - a['y']) ** 2 +
                         (b['z'] - a['z']) ** 2) for a, b in zip(rows, rows[1:]))


parser = argparse.ArgumentParser()
parser.add_argument('csv_path')
parser.add_argument('--output', default='obstacle_avoidance_result.png')
parser.add_argument('--metrics-output', default=None)
parser.add_argument('--goal-x', type=float, default=45.0)
parser.add_argument('--goal-tolerance', type=float, default=0.5)
parser.add_argument('--flight-altitude', type=float, default=4.5)
parser.add_argument('--safe-distance', type=float, default=3.0)
parser.add_argument('--method-label', default='Depth avoidance')
args = parser.parse_args()

rows = effective_flight(load_rows(args.csv_path), args.flight_altitude, args.goal_x, args.goal_tolerance)
t0 = rows[0]['time']
t = [row['time'] - t0 for row in rows]
x = [row['x'] for row in rows]
y = [row['y'] for row in rows]
d = [row['front_distance'] for row in rows]
intervals = encounter_intervals(rows, args.safe_distance)

metrics = {
    'duration_s': round(rows[-1]['time'] - t0, 3),
    'path_length_m': round(path_length(rows), 3),
    'minimum_front_distance_m': round(min(d), 3),
    'maximum_lateral_deviation_m': round(max(abs(value) for value in y), 3),
    'minimum_altitude_m': round(min(row['z'] for row in rows), 3),
    'maximum_altitude_m': round(max(row['z'] for row in rows), 3),
    'obstacle_encounters': len(intervals),
    'goal_reached': rows[-1]['x'] >= args.goal_x - args.goal_tolerance,
    'final_position_m': {axis: round(rows[-1][axis], 3) for axis in ('x', 'y', 'z')},
}

fig, axes = plt.subplots(1, 2, figsize=(12, 4.5))
axes[0].plot([x[0], args.goal_x], [0.0, 0.0], '--', color='#68727d', label='Reference path')
axes[0].plot(x, y, linewidth=2, color='#146c94', label=args.method_label)
axes[0].scatter([x[0], x[-1]], [y[0], y[-1]], c=['#2e8b57', '#c23b22'], s=45, zorder=3)
axes[0].set(xlabel='Forward position x / m', ylabel='Lateral position y / m', title='Trajectory comparison')
axes[0].axis('equal')
axes[0].grid(True, alpha=0.35)
axes[0].legend()

axes[1].plot(t, d, linewidth=1.8, color='#146c94', label='Front distance')
axes[1].axhline(args.safe_distance, color='#c23b22', linestyle='--', label='Safety threshold')
for start, end in intervals:
    axes[1].axvspan(start - t0, end - t0, color='#e69f00', alpha=0.18)
axes[1].set(xlabel='Flight time / s', ylabel='Front distance / m', title='Obstacle distance')
axes[1].set_ylim(bottom=0)
axes[1].grid(True, alpha=0.35)
axes[1].legend()

fig.tight_layout()
fig.savefig(args.output, dpi=180)
plt.close(fig)

metrics_path = args.metrics_output or os.path.splitext(args.output)[0] + '_metrics.json'
with open(metrics_path, 'w') as stream:
    json.dump(metrics, stream, indent=2)
print(json.dumps(metrics, indent=2))
print('saved {}'.format(args.output))
print('saved {}'.format(metrics_path))
