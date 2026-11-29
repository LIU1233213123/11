# 结项材料索引

## 1. 建议优先打开

- `面向低空经济的城市无人机视觉避障方法研究_结项汇报书.docx`：按结项模板内容栏目撰写的项目内容版结项书。
- `项目完整理解说明书.docx`：从平台到算法、实验和局限的完整说明，并嵌入、解释全部15张正式实验图。
- `面向低空经济的城市无人机视觉避障方法研究_答辩PPT.pptx`：16:9、15页可编辑答辩PPT。
- `答辩发言稿.docx`：与PPT逐页对应的7—9分钟发言稿。

同名Markdown文件是纯文本源稿，便于快速修改内容后重新生成DOCX。

## 2. 架构图

`架构图/`中每张图均有三种格式：

- PNG：直接插入Word或PPT。
- SVG：可编辑矢量格式。
- PDF：矢量打印格式，已嵌入Noto CJK中文字体。

三张图分别为：

1. `01_项目总体架构`：平台、感知、规划安全和评测四层架构。
2. `02_项目数据流`：从深度图、里程计到PX4 Offboard及记录器的闭环数据流。
3. `03_实验验证体系`：三类场景、四类指标和统计证据链。

`图表源文件/`保存Graphviz DOT源文件，可继续修改后重新生成。

## 3. 重新生成命令

```bash
cd ~/catkin_ws/src/obstacle_avoidance
python3 tools/build_project_documents.py
python3 tools/build_defense_ppt.py
```

重新生成架构图：

```bash
for f in docs/结项材料/图表源文件/*.dot; do
  b=$(basename "$f" .dot)
  dot -Tpng -Gdpi=180 "$f" -o "docs/结项材料/架构图/${b}.png"
  dot -Tsvg "$f" -o "docs/结项材料/架构图/${b}.svg"
  dot -Tpdf "$f" -o "docs/结项材料/架构图/${b}.pdf"
done
```

## 4. 使用说明

当前系统未安装LibreOffice，因此没有自动导出DOCX/PPTX的PDF版本。建议最终填写行政信息、调整学校模板页眉后，在Microsoft Office或WPS中导出PDF并检查分页。实验图PDF和架构图PDF已经单独完成字体检查。
