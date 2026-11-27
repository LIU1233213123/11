#!/usr/bin/env python3
"""Generate a publication-style diagnostic figure for dynamic depth tracking."""
import argparse
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np


STATE_COLORS = {'NORMAL': '#4c78a8', 'WARNING': '#e6a23c', 'YIELD': '#d65f3c',
                'EMERGENCY': '#9c2f45', 'RECOVERY': '#2a9d8f', 'COMPLETE': '#66717b'}


def load(path):
    with path.open(newline='') as stream:
        rows = list(csv.DictReader(stream))
    if not rows:
        raise ValueError('Empty intersection CSV: {}'.format(path))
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


def shade_states(axis, spans):
    for state, start, end in spans:
        axis.axvspan(start, end, color=STATE_COLORS.get(state, '#888888'), alpha=0.08,
                     linewidth=0)


parser = argparse.ArgumentParser()
parser.add_argument('csv_path', type=Path)
parser.add_argument('--output', type=Path, default=Path('dynamic_vision_diagnostics.png'))
parser.add_argument('--metrics-output', type=Path, default=None)
parser.add_argument('--camera-half-fov', type=float, default=30.0)
args = parser.parse_args()

rows, data = load(args.csv_path)
t = data['time'] - data['time'][0]
states = np.asarray([row['conflict_state'] for row in rows])
measured = data['vision_detected'] > 0.5
tracked = data['vision_range'] > 0.0
spans = state_spans(rows, t)

if not np.any(measured):
    raise ValueError('No visual detections in {}'.format(args.csv_path))

error = data['vision_range'][measured] - data['separation'][measured]
active_indices = np.flatnonzero(tracked)
active_window = ((np.arange(len(t)) >= active_indices[0]) &
                 (np.arange(len(t)) <= active_indices[-1]))
metrics = {
    'measurement_samples': int(np.sum(measured)),
    'track_samples': int(np.sum(tracked)),
    'first_detection_s': round(float(t[np.flatnonzero(measured)[0]]), 3),
    'last_detection_s': round(float(t[np.flatnonzero(measured)[-1]]), 3),
    'active_visual_window_s': round(float(t[active_indices[-1]] - t[active_indices[0]]), 3),
    'measurement_coverage_in_active_window': round(float(np.mean(measured[active_window])), 4),
    'track_coverage_in_active_window': round(float(np.mean(tracked[active_window])), 4),
    'range_mae_m': round(float(np.mean(np.abs(error))), 3),
    'range_rmse_m': round(float(np.sqrt(np.mean(error ** 2))), 3),
    'range_bias_m': round(float(np.mean(error)), 3),
    'mean_confidence': round(float(np.mean(data['vision_confidence'][measured])), 3),
    'minimum_measured_range_m': round(float(np.min(data['vision_range'][measured])), 3),
    'maximum_measured_range_m': round(float(np.max(data['vision_range'][measured])), 3),
    'maximum_absolute_bearing_deg': round(float(np.max(np.abs(np.degrees(
        data['vision_bearing'][measured])))), 3),
    'detections_during_yield': int(np.sum(measured & (states == 'YIELD'))),
}

plt.rcParams.update({'font.size': 9.2, 'axes.titlesize': 10.6,
                     'font.family': 'sans-serif',
                     'font.sans-serif': ['DejaVu Sans', 'Noto Sans CJK SC'],
                     'pdf.fonttype': 42, 'ps.fonttype': 42,
                     'axes.spines.top': False, 'axes.spines.right': False,
                     'axes.facecolor': '#fbfcfd', 'figure.facecolor': 'white'})
fig = plt.figure(figsize=(15.5, 11), constrained_layout=True)
grid = fig.add_gridspec(3, 2)

ax = fig.add_subplot(grid[0, 0])
shade_states(ax, spans)
ax.plot(t, data['separation'], color='#59636b', linewidth=1.4, label='Inter-UAV ground truth')
ax.plot(t[tracked], data['vision_range'][tracked], color='#2a9d8f', linewidth=1.5,
        alpha=0.82, label='Kalman track (measured + predicted)')
ax.scatter(t[measured], data['vision_range'][measured], c=data['vision_confidence'][measured],
           cmap='viridis', vmin=0, vmax=1, s=26, edgecolor='white', linewidth=0.35,
           label='Depth measurements', zorder=3)
ax.set(title='(a) Visual range tracking against simulator ground truth', xlabel='Mission time / s',
       ylabel='Range / m')
ax.grid(alpha=0.2); ax.legend(fontsize=7.7)

ax = fig.add_subplot(grid[0, 1])
parts = ax.violinplot(error, positions=[0], widths=0.72, showmeans=True, showextrema=True)
for body in parts['bodies']:
    body.set_facecolor('#4c78a8'); body.set_edgecolor('#31526e'); body.set_alpha(0.72)
rng = np.random.default_rng(7)
ax.scatter(rng.normal(0, 0.045, len(error)), error, s=18, color='#d65f3c', alpha=0.62,
           edgecolor='white', linewidth=0.3)
ax.axhline(0, color='#4f5962', linestyle='--', linewidth=1)
ax.text(0.96, 0.94, 'MAE = {:.2f} m\nRMSE = {:.2f} m\nBias = {:.2f} m'.format(
    metrics['range_mae_m'], metrics['range_rmse_m'], metrics['range_bias_m']),
        transform=ax.transAxes, ha='right', va='top',
        bbox=dict(boxstyle='square,pad=0.4', facecolor='white', edgecolor='#adb5bd'))
ax.set(title='(b) Measurement error distribution', ylabel='Visual range - ground truth / m',
       xticks=[0], xticklabels=['Depth tracker'])
ax.grid(axis='y', alpha=0.2)

ax = fig.add_subplot(grid[1, 0])
shade_states(ax, spans)
ax.fill_between(t, 0, tracked.astype(float), step='mid', color='#2a9d8f', alpha=0.30,
                label='Track valid')
ax.vlines(t[measured], 0, 1, color='#d65f3c', linewidth=1.1, alpha=0.9,
          label='Measurement update')
for state in ('WARNING', 'YIELD', 'RECOVERY'):
    ax.plot([], [], color=STATE_COLORS[state], linewidth=5, alpha=0.45, label=state.title())
ax.set(title='(c) Detection timeline aligned with conflict state machine',
       xlabel='Mission time / s', ylabel='Visual status', yticks=[0, 1],
       yticklabels=['Absent', 'Valid'], ylim=(-0.05, 1.08))
ax.grid(axis='x', alpha=0.2); ax.legend(fontsize=7.4, ncol=3)

ax = fig.add_subplot(grid[1, 1])
bearing_deg = np.degrees(data['vision_bearing'])
rate_deg = np.degrees(data['vision_bearing_rate'])
ax.plot(t[tracked], bearing_deg[tracked], color='#76528f', linewidth=1.8,
        label='Estimated bearing')
ax.scatter(t[measured], bearing_deg[measured], color='#d65f3c', s=18, zorder=3,
           label='Measurement update')
ax.axhspan(-args.camera_half_fov, args.camera_half_fov, color='#4c78a8', alpha=0.08,
           label='Nominal camera FOV')
ax2 = ax.twinx()
ax2.plot(t[tracked], rate_deg[tracked], color='#2a9d8f', linewidth=1.0, alpha=0.75,
         label='Bearing rate')
ax.set(title='(d) Target bearing and angular motion', xlabel='Mission time / s',
       ylabel='Bearing / deg', ylim=(-args.camera_half_fov * 1.25, args.camera_half_fov * 1.25))
ax2.set_ylabel('Bearing rate / (deg s$^{-1}$)')
lines, labels = ax.get_legend_handles_labels(); lines2, labels2 = ax2.get_legend_handles_labels()
ax.legend(lines + lines2, labels + labels2, fontsize=7.6, loc='upper left')
ax.grid(alpha=0.2)

ax = fig.add_subplot(grid[2, 0])
sizes = 22 + 58 * np.sqrt(np.maximum(data['vision_area'][measured], 1) /
                          np.max(data['vision_area'][measured]))
scatter = ax.scatter(t[measured], data['vision_confidence'][measured],
                     c=data['vision_range'][measured], s=sizes, cmap='plasma_r',
                     edgecolor='white', linewidth=0.5, alpha=0.88)
ax.axhline(metrics['mean_confidence'], color='#59636b', linestyle='--', linewidth=1,
           label='Mean confidence')
colorbar = fig.colorbar(scatter, ax=ax, pad=0.02)
colorbar.set_label('Measured range / m')
ax.set(title='(e) Detection confidence, range and image footprint', xlabel='Mission time / s',
       ylabel='Confidence', ylim=(0, 1.02))
ax.grid(alpha=0.2); ax.legend(fontsize=7.8)

ax = fig.add_subplot(grid[2, 1], projection='polar')
angles = data['vision_bearing'][measured]
ranges = data['vision_range'][measured]
points = ax.scatter(angles, ranges, c=t[measured], cmap='cividis', s=32 + sizes * 0.5,
                    alpha=0.86, edgecolor='white', linewidth=0.4)
fov = np.radians(args.camera_half_fov)
ax.set_thetamin(-args.camera_half_fov); ax.set_thetamax(args.camera_half_fov)
ax.fill_between(np.linspace(-fov, fov, 100), 0, max(11.0, np.max(ranges) + 1),
                color='#4c78a8', alpha=0.05)
ax.set_rmax(max(11.0, np.max(ranges) + 1))
ax.set(title='(f) Ego-centric polar distribution of visual risk observations')
colorbar = fig.colorbar(points, ax=ax, pad=0.12, shrink=0.75)
colorbar.set_label('Mission time / s')

fig.suptitle('Dynamic visual perception at a two-UAV urban intersection',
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
