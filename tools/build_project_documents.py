#!/usr/bin/env python3
"""Build editable Chinese DOCX documents from the project Markdown sources."""
import re
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
MATERIAL = ROOT / 'docs' / '结项材料'


def set_run_font(run, name='Noto Sans CJK SC', size=None, bold=None, color=None):
    run.font.name = name
    run._element.rPr.rFonts.set(qn('w:eastAsia'), name)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if color is not None:
        run.font.color.rgb = RGBColor(*color)


def add_page_number(paragraph):
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run('第 ')
    fld = OxmlElement('w:fldSimple')
    fld.set(qn('w:instr'), 'PAGE')
    run._r.addnext(fld)
    paragraph.add_run(' 页')


def shade_cell(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement('w:shd'); shd.set(qn('w:fill'), fill); tc_pr.append(shd)


def configure(doc, title):
    section = doc.sections[0]
    section.top_margin = Cm(2.2); section.bottom_margin = Cm(2.0)
    section.left_margin = Cm(2.3); section.right_margin = Cm(2.1)
    section.header_distance = Cm(1.0); section.footer_distance = Cm(1.0)
    header = section.header.paragraphs[0]
    header.text = title
    header.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_run_font(header.runs[0], size=9, color=(90, 105, 120))
    add_page_number(section.footer.paragraphs[0])

    normal = doc.styles['Normal']
    normal.font.name = 'Noto Serif CJK SC'; normal._element.rPr.rFonts.set(qn('w:eastAsia'), 'Noto Serif CJK SC')
    normal.font.size = Pt(10.5)
    normal.paragraph_format.line_spacing = 1.45
    normal.paragraph_format.space_after = Pt(5)
    normal.paragraph_format.first_line_indent = Cm(0.74)
    for style_name, size, color in [('Title', 22, (23, 50, 77)), ('Heading 1', 16, (23, 50, 77)),
                                    ('Heading 2', 13, (35, 83, 111)), ('Heading 3', 11.5, (42, 112, 101))]:
        style = doc.styles[style_name]
        style.font.name = 'Noto Sans CJK SC'; style._element.rPr.rFonts.set(qn('w:eastAsia'), 'Noto Sans CJK SC')
        style.font.size = Pt(size); style.font.color.rgb = RGBColor(*color); style.font.bold = True
        style.paragraph_format.keep_with_next = True


def add_inline(paragraph, text):
    parts = re.split(r'(`[^`]+`|\*\*[^*]+\*\*)', text)
    for part in parts:
        if not part:
            continue
        if part.startswith('`'):
            run = paragraph.add_run(part[1:-1]); set_run_font(run, 'DejaVu Sans Mono', 9, color=(65, 75, 85))
        elif part.startswith('**'):
            run = paragraph.add_run(part[2:-2]); set_run_font(run, size=10.5, bold=True)
        else:
            run = paragraph.add_run(part); set_run_font(run, 'Noto Serif CJK SC', 10.5)


def add_table(doc, lines):
    rows = [[cell.strip() for cell in line.strip().strip('|').split('|')] for line in lines]
    rows = [rows[0]] + rows[2:]
    table = doc.add_table(rows=len(rows), cols=len(rows[0]))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER; table.style = 'Table Grid'
    for r, values in enumerate(rows):
        for c, value in enumerate(values):
            cell = table.cell(r, c); cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            cell.text = ''
            p = cell.paragraphs[0]; p.alignment = WD_ALIGN_PARAGRAPH.CENTER if r == 0 else WD_ALIGN_PARAGRAPH.LEFT
            add_inline(p, value)
            if r == 0:
                shade_cell(cell, 'DCECF4')
                for run in p.runs: run.bold = True
    doc.add_paragraph()


def build(source, output, header_title):
    doc = Document(); configure(doc, header_title)
    lines = source.read_text(encoding='utf-8').splitlines()
    i = 0; figure_number = 0
    while i < len(lines):
        line = lines[i].rstrip()
        if not line:
            i += 1; continue
        if line.startswith('|') and i + 1 < len(lines) and set(lines[i + 1].replace('|', '').strip()) <= set('-: '):
            table_lines = [line, lines[i + 1]]; i += 2
            while i < len(lines) and lines[i].startswith('|'):
                table_lines.append(lines[i]); i += 1
            add_table(doc, table_lines); continue
        image_match = re.match(r'!\[([^]]*)\]\(([^)]+)\)', line)
        if image_match:
            figure_number += 1
            caption, relative = image_match.groups()
            path = (source.parent / relative).resolve()
            p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.add_run().add_picture(str(path), width=Cm(16.0))
            cap = doc.add_paragraph('图{}  {}'.format(figure_number, caption)); cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
            set_run_font(cap.runs[0], size=9, color=(80, 90, 100))
            i += 1; continue
        if line.startswith('# '):
            p = doc.add_paragraph(style='Title'); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            add_inline(p, line[2:]); i += 1; continue
        if line.startswith('## '):
            doc.add_heading(line[3:], level=1); i += 1; continue
        if line.startswith('### '):
            doc.add_heading(line[4:], level=2); i += 1; continue
        if line.startswith('#### '):
            doc.add_heading(line[5:], level=3); i += 1; continue
        if line.startswith('> '):
            p = doc.add_paragraph(); p.paragraph_format.left_indent = Cm(0.8)
            p.paragraph_format.first_line_indent = Cm(0); add_inline(p, line[2:])
            for run in p.runs: run.italic = True; run.font.color.rgb = RGBColor(90, 100, 110)
            i += 1; continue
        item = re.match(r'^(\d+\.|- )\s*(.*)', line)
        if item:
            style = 'List Number' if item.group(1)[0].isdigit() else 'List Bullet'
            p = doc.add_paragraph(style=style); p.paragraph_format.first_line_indent = Cm(0)
            add_inline(p, item.group(2)); i += 1; continue
        p = doc.add_paragraph(); add_inline(p, line); i += 1

    output.parent.mkdir(parents=True, exist_ok=True)
    doc.save(output)
    print('saved {}'.format(output))


build(MATERIAL / '面向低空经济的城市无人机视觉避障方法研究_结项汇报书.md',
      MATERIAL / '面向低空经济的城市无人机视觉避障方法研究_结项汇报书.docx',
      '大学生创新训练项目结项汇报书')
build(MATERIAL / '项目完整理解说明书.md', MATERIAL / '项目完整理解说明书.docx',
      '面向低空经济的城市无人机视觉避障方法研究 · 完整说明书')
build(MATERIAL / '答辩发言稿.md', MATERIAL / '答辩发言稿.docx',
      '面向低空经济的城市无人机视觉避障方法研究 · 答辩发言稿')
