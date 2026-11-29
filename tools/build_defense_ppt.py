#!/usr/bin/env python3
"""Build a 16:9 editable defense PPTX from verified project assets."""
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Inches, Pt


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'docs' / '结项材料' / '面向低空经济的城市无人机视觉避障方法研究_答辩PPT.pptx'
prs = Presentation(); prs.slide_width = Inches(13.333); prs.slide_height = Inches(7.5)

NAVY = RGBColor(23, 50, 77); BLUE = RGBColor(53, 97, 143); TEAL = RGBColor(42, 143, 123)
ORANGE = RGBColor(208, 90, 56); RED = RGBColor(162, 59, 69); PALE = RGBColor(244, 248, 250)
TEXT = RGBColor(36, 44, 52); MUTED = RGBColor(92, 105, 116); WHITE = RGBColor(255, 255, 255)


def font(run, size, bold=False, color=TEXT):
    run.font.name = 'Noto Sans CJK SC'; run.font.size = Pt(size); run.font.bold = bold; run.font.color.rgb = color


def background(slide):
    fill = slide.background.fill; fill.solid(); fill.fore_color.rgb = RGBColor(255, 255, 255)
    band = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(0.14), prs.slide_height)
    band.fill.solid(); band.fill.fore_color.rgb = TEAL; band.line.fill.background()


def title(slide, text, number=None):
    background(slide)
    box = slide.shapes.add_textbox(Inches(0.55), Inches(0.25), Inches(12.2), Inches(0.62))
    p = box.text_frame.paragraphs[0]; p.text = text; font(p.runs[0], 25, True, NAVY)
    line = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.56), Inches(0.90), Inches(12.15), Inches(0.025))
    line.fill.solid(); line.fill.fore_color.rgb = RGBColor(202, 216, 224); line.line.fill.background()
    if number is not None:
        foot = slide.shapes.add_textbox(Inches(11.7), Inches(7.10), Inches(0.9), Inches(0.25))
        p = foot.text_frame.paragraphs[0]; p.text = str(number); p.alignment = PP_ALIGN.RIGHT; font(p.runs[0], 9, False, MUTED)


def textbox(slide, x, y, w, h, text, size=17, color=TEXT, bold=False, fill=None, margin=0.13):
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    if fill:
        shape.fill.solid(); shape.fill.fore_color.rgb = fill
    else:
        shape.fill.background()
    shape.line.color.rgb = RGBColor(210, 220, 226)
    tf = shape.text_frame; tf.clear(); tf.margin_left = tf.margin_right = Inches(margin)
    tf.margin_top = tf.margin_bottom = Inches(margin); tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]; p.text = text; font(p.runs[0], size, bold, color)
    return shape


def bullets(slide, x, y, w, h, items, size=17):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)); tf = box.text_frame; tf.clear()
    tf.word_wrap = True
    for i, item in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.text = item; p.level = 0; p.space_after = Pt(10); p.text = '• ' + p.text
        font(p.runs[0], size, False, TEXT)
    return box


def picture(slide, path, x, y, w, h):
    path = str(ROOT / path)
    with Image.open(path) as im:
        iw, ih = im.size
    scale = min(w / iw, h / ih); pw, ph = iw * scale, ih * scale
    return slide.shapes.add_picture(path, Inches(x + (w - pw) / 2), Inches(y + (h - ph) / 2),
                                    width=Inches(pw), height=Inches(ph))


def metric(slide, x, y, value, label, color=TEAL):
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(2.25), Inches(1.05))
    shape.fill.solid(); shape.fill.fore_color.rgb = PALE; shape.line.color.rgb = color
    tf = shape.text_frame; tf.clear(); tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]; p.text = value; p.alignment = PP_ALIGN.CENTER; font(p.runs[0], 25, True, color)
    p = tf.add_paragraph(); p.text = label; p.alignment = PP_ALIGN.CENTER; font(p.runs[0], 10.5, False, MUTED)


# 1 title
slide = prs.slides.add_slide(prs.slide_layouts[6]); background(slide)
textbox(slide, 0.75, 1.15, 11.8, 1.45, '面向低空经济的城市无人机\n视觉避障方法研究', 30, NAVY, True, fill=RGBColor(239, 246, 248))
textbox(slide, 2.25, 3.05, 8.8, 0.58, '大学生创新训练项目 · 结项答辩', 19, TEAL, True, fill=None)
textbox(slide, 2.05, 4.10, 9.2, 1.0, 'ROS Noetic · Gazebo · PX4 SITL · XTDrone\nYOPO静态规划 · TTC/CPA动态协调 · 深度视觉跟踪', 16, TEXT, False, fill=PALE)

# 2 background
slide = prs.slides.add_slide(prs.slide_layouts[6]); title(slide, '1 研究背景与核心问题', 2)
bullets(slide, 0.75, 1.25, 5.5, 4.9, [
    '城市低空同时存在建筑物静态风险与多机动态冲突',
    '仅依靠预设航线无法处理未知净空、航路交汇和延迟扰动',
    '需要打通视觉感知、局部规划、飞控执行、安全回退与量化评测',
    '项目目标不是单次成功演示，而是形成可复现的仿真证据链'], 18)
textbox(slide, 6.65, 1.35, 5.5, 1.0, '问题一\n城市建筑中能否自主绕障？', 17, NAVY, True, RGBColor(230, 240, 246))
textbox(slide, 6.65, 2.65, 5.5, 1.0, '问题二\n窄通道中如何兼顾净空与效率？', 17, TEAL, True, RGBColor(231, 245, 240))
textbox(slide, 6.65, 3.95, 5.5, 1.0, '问题三\n多机交汇时如何预测冲突并安全让行？', 17, ORANGE, True, RGBColor(253, 239, 224))

# 3 validation design
slide = prs.slides.add_slide(prs.slide_layouts[6]); title(slide, '2 三类典型场景与实验体系', 3)
picture(slide, 'docs/结项材料/架构图/03_实验验证体系.png', 0.65, 1.05, 12.0, 5.95)

# 4 architecture
slide = prs.slides.add_slide(prs.slide_layouts[6]); title(slide, '3 平台与算法总体架构', 4)
picture(slide, 'docs/结项材料/架构图/01_项目总体架构.png', 0.8, 1.00, 5.2, 6.0)
bullets(slide, 6.25, 1.35, 6.0, 4.7, [
    '平台层：Gazebo + PX4 SITL + XTDrone + MAVROS',
    '感知层：前向深度、静态净空、动态前景与Kalman跟踪',
    '决策层：反应式基线、YOPO、安全过滤、TTC/CPA状态机',
    '评测层：20 Hz统一记录、批量试验、置信区间与矢量图表'], 17)
textbox(slide, 6.45, 5.7, 5.5, 0.75, '原则：不修改PX4核心源码，算法以ROS节点形式解耦', 15, NAVY, True, RGBColor(239, 246, 248))

# 5 dataflow
slide = prs.slides.add_slide(prs.slide_layouts[6]); title(slide, '4 从深度图到飞控指令的数据闭环', 5)
picture(slide, 'docs/结项材料/架构图/02_项目数据流.png', 0.45, 1.30, 12.4, 4.2)
textbox(slide, 0.9, 5.75, 11.5, 0.8, '深度/里程计 → 感知与风险估计 → 场景算法 → MAVROS适配 → PX4 Offboard → 状态反馈与CSV记录', 16, TEXT, True, PALE)

# 6 city
slide = prs.slides.add_slide(prs.slide_layouts[6]); title(slide, '5 城市静态场景：可运行性与净空权衡', 6)
picture(slide, 'results/01_城市静态场景/图表/city_batch_statistics.png', 0.45, 1.05, 8.7, 5.75)
metric(slide, 9.45, 1.35, '3/3', '基线完成率', BLUE)
metric(slide, 9.45, 2.65, '2/3', 'YOPO完成率', ORANGE)
metric(slide, 9.45, 3.95, '2.04→5.34 m', '平均最小净空', TEAL)
textbox(slide, 9.25, 5.35, 3.0, 1.05, 'YOPO净空更好，\n但一次180 s超时', 15, RED, True, RGBColor(250, 239, 241))

# 7 corridor method
slide = prs.slides.add_slide(prs.slide_layouts[6]); title(slide, '6 窄通道：YOPO后的可解释安全过滤', 7)
textbox(slide, 0.8, 1.35, 3.6, 1.0, '前向净空限速', 20, BLUE, True, RGBColor(230, 240, 246))
textbox(slide, 4.85, 1.35, 3.6, 1.0, '左右深度平衡', 20, TEAL, True, RGBColor(231, 245, 240))
textbox(slide, 8.9, 1.35, 3.6, 1.0, '4–6.5 m软高度包络', 20, ORANGE, True, RGBColor(253, 239, 224))
bullets(slide, 1.0, 3.0, 11.3, 2.4, [
    '安全过滤器位于YOPO与MAVROS之间，不修改网络权重和PX4源码',
    '近障时降低前向速度，偏向通道一侧时向净空更大方向修正',
    '可通过launch参数开关，便于相同条件下进行消融试验'], 19)
textbox(slide, 2.3, 5.75, 8.8, 0.75, '核心思想：学习型规划负责“往哪里走”，安全层约束“哪些指令不能执行”', 16, NAVY, True, PALE)

# 8 corridor result
slide = prs.slides.add_slide(prs.slide_layouts[6]); title(slide, '7 窄通道结果：安全性与效率同时改善', 8)
picture(slide, 'results/02_窄通道场景/图表/narrow_batch_statistics.png', 0.4, 1.0, 8.8, 5.9)
metric(slide, 9.45, 1.25, '0.95→5.60 m', '平均最小净空', TEAL)
metric(slide, 9.45, 2.55, '0/5→5/5', '安全运行次数', TEAL)
metric(slide, 9.45, 3.85, '86.99→50.09 s', '平均完成时间', BLUE)
textbox(slide, 9.25, 5.25, 3.1, 1.05, '代价：短时控制修正\n和加速度更明显', 14, ORANGE, True, RGBColor(253, 239, 224))

# 9 intersection method
slide = prs.slides.add_slide(prs.slide_layouts[6]); title(slide, '8 双机交汇：TTC/CPA预测与安全回退', 9)
states = [('NORMAL', BLUE), ('WARNING', ORANGE), ('YIELD', RED), ('RECOVERY', TEAL), ('COMPLETE', NAVY)]
for i, (name, color) in enumerate(states):
    textbox(slide, 0.65 + i * 2.52, 2.0, 2.1, 0.9, name, 17, color, True, PALE)
    if i < 4:
        arr = slide.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(2.72 + i * 2.52), Inches(2.25), Inches(0.42), Inches(0.35))
        arr.fill.solid(); arr.fill.fore_color.rgb = MUTED; arr.line.fill.background()
bullets(slide, 0.9, 3.55, 11.4, 2.3, [
    '联合使用碰撞时间TTC和最近接近点CPA，提前识别正交航路冲突',
    '0号机优先通过，1号机减速/等待，冲突解除后平滑恢复',
    '记录让行时间、危险暴露、吞吐率和完成时间，量化安全—效率权衡'], 18)

# 10 intersection result
slide = prs.slides.add_slide(prs.slide_layouts[6]); title(slide, '9 双机交汇结果：以可控时间代价换取安全', 10)
picture(slide, 'results/03_双机交汇场景/图表/intersection_batch_statistics.png', 0.35, 1.0, 8.9, 5.95)
metric(slide, 9.5, 1.25, '0.52→7.83 m', '平均最小净空', TEAL)
metric(slide, 9.5, 2.55, '0/5→5/5', '安全运行次数', TEAL)
metric(slide, 9.5, 3.85, '+9.82 s', '平均通行时间代价', ORANGE)
textbox(slide, 9.3, 5.25, 3.15, 1.0, '协调后危险暴露时间\n5次均为0', 15, NAVY, True, PALE)

# 11 vision
slide = prs.slides.add_slide(prs.slide_layouts[6]); title(slide, '10 动态视觉：深度前景与Kalman跟踪', 11)
picture(slide, 'results/03_双机交汇场景/图表/dynamic_vision_batch_statistics.png', 0.35, 1.0, 8.8, 5.95)
metric(slide, 9.45, 1.2, '47.9%', '活跃窗口检测覆盖', ORANGE)
metric(slide, 9.45, 2.5, '98.7%', 'Kalman轨迹保持率', TEAL)
metric(slide, 9.45, 3.8, '0.737 m', '距离RMSE', BLUE)
textbox(slide, 9.25, 5.2, 3.1, 1.1, '当前作为辅助评价；\n尚未直接覆盖安全闭环', 14, RED, True, RGBColor(250, 239, 241))

# 12 robustness
slide = prs.slides.add_slide(prs.slide_layouts[6]); title(slide, '11 延迟与观测噪声鲁棒性', 12)
picture(slide, 'results/03_双机交汇场景/图表/intersection_robustness_statistics.png', 0.35, 1.0, 8.9, 5.95)
metric(slide, 9.5, 1.2, '5/5', '中等扰动安全完成', TEAL)
metric(slide, 9.5, 2.5, '5/5', '强扰动安全完成', TEAL)
metric(slide, 9.5, 3.8, '0.291→0.696 m', '决策距离RMSE', ORANGE)
textbox(slide, 9.25, 5.2, 3.15, 1.1, '强扰动净空增大来自\n更保守的提前让行', 14, NAVY, True, PALE)

# 13 overview
slide = prs.slides.add_slide(prs.slide_layouts[6]); title(slide, '12 项目级结果总览', 13)
picture(slide, 'results/项目总览图.png', 0.4, 1.0, 9.2, 5.95)
bullets(slide, 9.75, 1.35, 2.9, 4.7, [
    '完成率与安全率必须分开评价',
    '安全过滤器改善窄通道净空与时间',
    '协调器消除交汇危险暴露',
    '扰动下仍保留安全裕量'], 15)

# 14 contributions and limits
slide = prs.slides.add_slide(prs.slide_layouts[6]); title(slide, '13 项目成果与边界', 14)
textbox(slide, 0.75, 1.15, 5.75, 0.62, '已完成', 21, TEAL, True, RGBColor(231, 245, 240))
bullets(slide, 0.85, 1.95, 5.55, 4.5, [
    '三类场景与一键launch', '静态、动态两类算法链路', '批量试验、统计和矢量出图',
    '延迟/噪声鲁棒性验证', '中文文档与GitHub可复现工程'], 17)
textbox(slide, 6.85, 1.15, 5.75, 0.62, '尚未完成或需谨慎表述', 21, RED, True, RGBColor(250, 239, 241))
bullets(slide, 6.95, 1.95, 5.5, 4.5, [
    '未进行实机或半实物验证', '动态视觉尚未直接闭环', '城市YOPO存在一次超时',
    '每组3–5次属于工程验证', '未构建完整语义SLAM地图'], 17)

# 15 conclusion
slide = prs.slides.add_slide(prs.slide_layouts[6]); title(slide, '14 结论与后续工作', 15)
textbox(slide, 0.85, 1.2, 11.6, 1.15, '项目已打通“场景—视觉—规划—飞控—安全回退—数据评测”完整链路', 23, NAVY, True, RGBColor(239, 246, 248))
bullets(slide, 1.0, 2.75, 11.1, 2.8, [
    '优化YOPO推理与航点推进，解决城市长航程超时',
    '提升动态视觉检测覆盖率并校正测距偏差',
    '增加风扰动、通信丢包和深度缺失实验',
    '通过置信度门控逐步把视觉观测接入协调闭环'], 19)
textbox(slide, 3.0, 6.05, 7.3, 0.65, '感谢各位老师的指导，敬请批评指正', 20, TEAL, True, None)

OUT.parent.mkdir(parents=True, exist_ok=True); prs.save(OUT); print('saved {}'.format(OUT))
