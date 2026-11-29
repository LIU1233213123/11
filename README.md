# 城市无人机视觉避障仿真项目

本功能包用于《面向低空经济的城市无人机视觉避障方法研究》。当前包含城市静态场景、窄通道场景和双机交汇场景，运行环境为Ubuntu 20.04、ROS Noetic、Gazebo 11、PX4 1.13.2和XTDrone。

## 一、目录说明

- `launch/`：Gazebo世界文件和一键启动文件。
- `config/`：算法阈值、话题名和飞行参数。
- `scripts/`：避障、YOPO适配、安全过滤、多机协调和数据记录节点。
- `tools/`：批量试验及学术图表生成工具。
- `results/`：按场景整理的原始数据、图表和指标。
- `docs/`：成果分类说明和手动截图指南。

详细成果位置见[成果分类说明](docs/成果分类说明.md)，最终手动截图流程见[手动仿真与截图指南](docs/手动仿真与截图指南.md)。城市场景批量结果见[城市静态重复试验结果](docs/城市静态重复试验结果.md)。

三个场景的统一指标和报告表述见[项目总览结果](docs/项目总览结果.md)，总览图位于`results/项目总览图.png`和`results/项目总览图.pdf`。

结项汇报书、完整项目说明书、三张架构图、答辩PPT和逐页发言稿见[结项材料索引](docs/结项材料/README.md)。

## 二、编译与环境检查

新开终端后执行：

```bash
cd ~/catkin_ws
catkin build obstacle_avoidance
source devel/setup.bash
```

若launch提示找不到PX4，再执行：

```bash
source ~/PX4_Firmware/Tools/setup_gazebo.bash \
  ~/PX4_Firmware ~/PX4_Firmware/build/px4_sitl_default
export ROS_PACKAGE_PATH=$ROS_PACKAGE_PATH:~/PX4_Firmware:~/PX4_Firmware/Tools/sitl_gazebo
```

每次启动前确认没有遗留仿真进程：

```bash
pgrep -a px4
pgrep -a gzserver
```

如果没有任何PX4进程，但存在旧锁文件，可执行：

```bash
unlink /tmp/px4_lock-0 2>/dev/null || true
unlink /tmp/px4_lock-1 2>/dev/null || true
unlink /tmp/px4-sock-0 2>/dev/null || true
unlink /tmp/px4-sock-1 2>/dev/null || true
```

## 三、城市静态场景

只查看场景和深度相机，不自动解锁：

```bash
roslaunch obstacle_avoidance city_baseline.launch
```

运行极简深度反应式基线：

```bash
roslaunch obstacle_avoidance city_baseline.launch auto_start:=true
```

运行YOPO并保留Gazebo前台窗口：

```bash
roslaunch obstacle_avoidance city_yopo.launch auto_start:=true
```

无界面运行时增加`gui:=false`。YOPO适配器限制飞行高度为3至8米；命令超过0.5秒未更新时，飞行器保持最后一个有效目标，不继续盲飞。已有结果位于`results/01_城市静态场景/`。

运行城市静态场景的基线/YOPO重复试验并生成统计图：

```bash
cd ~/catkin_ws/src/obstacle_avoidance
python3 tools/run_city_batch.py --runs 3 --methods baseline yopo \
  --output-dir 'results/01_城市静态场景/原始数据/批量试验' --timeout 180
python3 tools/plot_city_batch.py \
  'results/01_城市静态场景/原始数据/批量试验' \
  --output 'results/01_城市静态场景/图表/city_batch_statistics.png' \
  --summary-output 'results/01_城市静态场景/指标/city_batch_statistics_summary.json'
```

当前城市批量结果为：基线3/3完成，YOPO 2/3完成、1次超时。超时记录保留在原始数据中，并在统计图和中文结果说明中明确标注。

重新生成项目总览图：

```bash
python3 tools/plot_project_overview.py \
  --output 'results/项目总览图.png' \
  --summary-output 'results/项目总览指标.json'
```

## 四、窄通道场景

默认运行“YOPO+安全过滤器”：

```bash
roslaunch obstacle_avoidance narrow_yopo.launch auto_start:=true
```

安全过滤器包括左右深度平衡、前向距离限速和4至6.5米软高度包络。运行相同条件下的纯YOPO对照：

```bash
roslaunch obstacle_avoidance narrow_yopo.launch gui:=false auto_start:=true \
  safety_filter:=false adapter_command_topic:=/yopo/position_command \
  record_path:=/tmp/narrow_yopo_raw.csv
```

运行每种方法5次的批量工程试验：

```bash
cd ~/catkin_ws/src/obstacle_avoidance
python3 tools/run_narrow_batch.py --runs 5 \
  --output-dir 'results/02_窄通道场景/原始数据/批量试验'
```

根据批量数据重新生成统计图：

```bash
python3 tools/plot_batch_statistics.py \
  'results/02_窄通道场景/原始数据/批量试验' \
  --output 'results/02_窄通道场景/图表/narrow_batch_statistics.png' \
  --summary-output 'results/02_窄通道场景/指标/narrow_batch_statistics_summary.json' \
  --title-suffix 'five-run engineering validation'
```

统计工具同时生成PNG、矢量PDF和JSON，包含轨迹置信带、小提琴分布、ECDF置信区间、Wilson区间和Bootstrap效应区间。当前5次结果属于工程验证，最终报告建议每种配置至少运行10次。

## 五、双机交汇场景

只检查场景和两架无人机，不自动解锁：

```bash
roslaunch obstacle_avoidance intersection_two_uav.launch
```

运行TTC/CPA协调避障：

```bash
roslaunch obstacle_avoidance intersection_two_uav.launch gui:=false \
  auto_start:=true coordination_enabled:=true \
  record_path:=/tmp/intersection_coordinated.csv
```

协调状态依次为正常、预警、让行、恢复和完成。0号无人机拥有优先通行权，1号无人机在预测冲突后减速并等待。动态感知默认开启：0号机前向深度相机朝向冲突区，深度前景聚类与Kalman滤波器输出目标方位、距离、变化率、TTC和置信度。视觉结果目前只用于记录和评价，不直接覆盖TTC/CPA安全控制器。

运行无协调对照时使用下列命令。该配置会产生危险近距，仅限仿真实验：

```bash
roslaunch obstacle_avoidance intersection_two_uav.launch gui:=false \
  auto_start:=true coordination_enabled:=false \
  record_path:=/tmp/intersection_uncoordinated.csv
```

生成单次协调诊断图：

```bash
python3 tools/plot_intersection_diagnostics.py \
  /tmp/intersection_coordinated.csv \
  --output 'results/03_双机交汇场景/图表/intersection_diagnostics.png' \
  --metrics-output 'results/03_双机交汇场景/指标/intersection_diagnostics_metrics.json'
```

生成同条件初步消融图：

```bash
python3 tools/plot_intersection_comparison.py \
  /tmp/intersection_uncoordinated.csv /tmp/intersection_coordinated.csv \
  --output 'results/03_双机交汇场景/图表/intersection_preliminary_comparison.png' \
  --summary-output 'results/03_双机交汇场景/指标/intersection_preliminary_comparison_summary.json'
```

生成动态视觉感知诊断图：

```bash
python3 tools/plot_dynamic_vision.py \
  'results/03_双机交汇场景/原始数据/intersection_dynamic_vision_trial.csv' \
  --output 'results/03_双机交汇场景/图表/intersection_dynamic_vision_diagnostics.png' \
  --metrics-output 'results/03_双机交汇场景/指标/intersection_dynamic_vision_metrics.json'
```

运行交汇场景批量工程试验并生成统计图：

```bash
python3 tools/run_intersection_batch.py --runs 5 \
  --output-dir 'results/03_双机交汇场景/原始数据/批量试验'

python3 tools/plot_intersection_batch.py \
  'results/03_双机交汇场景/原始数据/批量试验' \
  --output 'results/03_双机交汇场景/图表/intersection_batch_statistics.png' \
  --summary-output 'results/03_双机交汇场景/指标/intersection_batch_statistics_summary.json'
```

当前有无协调对照已完成每种配置5次工程验证；动态视觉评价仍为单次终验。最终报告建议将关键配置扩展到每组10次。

运行延迟与观测噪声鲁棒性试验：

```bash
python3 tools/run_intersection_robustness.py --runs 5 \
  --output-dir 'results/03_双机交汇场景/原始数据/鲁棒性试验'

python3 tools/plot_intersection_robustness.py \
  'results/03_双机交汇场景/原始数据/鲁棒性试验' \
  --output 'results/03_双机交汇场景/图表/intersection_robustness_statistics.png' \
  --summary-output 'results/03_双机交汇场景/指标/intersection_robustness_statistics_summary.json'
```

鲁棒性试验结果见[交汇扰动鲁棒性结果](docs/交汇扰动鲁棒性结果.md)。

动态视觉重复试验结果见[动态视觉重复试验结果](docs/动态视觉重复试验结果.md)，对应5次CSV、统计图和JSON均位于双机交汇结果目录。

## 六、停止仿真

正常停止时在启动launch的终端按`Ctrl+C`，等待PX4和Gazebo全部退出。确认命令：

```bash
pgrep -a px4
pgrep -a gzserver
pgrep -a rosmaster
```

没有输出表示相关进程已经关闭。不要在仍有PX4进程时删除锁文件。

## 七、报告使用限制

- `results/99_调试资料/`中的文件不用于项目报告。
- 城市场景的基线和YOPO旧数据不是完全同条件，不作为正式公平消融。
- 窄通道5次重复结果可用于阶段汇报，但最终报告建议扩展到10次。
- 双机交汇已有每种配置5次工程验证和Bootstrap区间，最终报告建议扩展到每组10次。
- 双机安全决策使用MAVROS里程计计算TTC/CPA；视觉深度聚类和Kalman跟踪作为独立辅助感知链路，尚未直接闭环控制。
