# -*- coding: utf-8 -*-
"""生成 ER 图（SVG），再用 Playwright 转 PNG。

表结构从 information_schema 读，连线按外键 + 事实表→维度的逻辑关系画。
输出：docs/er_diagram.svg、docs/er_diagram.png
"""
import io
import os

import pymysql

DB = dict(host="127.0.0.1", port=3306, user="root", password="123456",
          database="gaokao_db", charset="utf8mb4")

W, H = 1860, 1340
PAD = 24
ROW_H = 17
HEAD_H = 26

# 布局：左边维度层，中间事实层，右边业务层
LAYOUT = {
    # 维度（x, y）
    "dim_province": (30, 40),
    "dim_subject": (30, 210),
    "dim_batch": (30, 350),
    "dim_score_rank": (30, 500),
    "dim_school": (300, 40),
    "dim_major": (300, 400),
    # 事实
    "fact_major_admission": (640, 40),
    "fact_enrollment_plan": (640, 330),
    "fact_school_admission": (640, 610),
    "fact_major_admission_archive": (640, 860),
    # 业务
    "sys_user": (1060, 40),
    "user_profile": (1060, 230),
    "volunteer_plan": (1060, 420),
    "volunteer_item": (1060, 640),
    "ai_record": (1060, 890),
    "ai_message": (1060, 1080),
    # 支撑
    "log_audit": (1420, 40),
    "log_recommend": (1420, 230),
    "stat_school_major": (1420, 420),
    "sys_dict": (1420, 690),
    # 知识库
    "kb_document": (1420, 900),
    "kb_chunk": (1420, 1070),
}

BOX_W = {
    "dim_province": 200, "dim_subject": 200, "dim_batch": 200, "dim_score_rank": 240,
    "dim_school": 290, "dim_major": 290,
    "fact_major_admission": 330, "fact_enrollment_plan": 300,
    "fact_school_admission": 300, "fact_major_admission_archive": 300,
    "sys_user": 260, "user_profile": 260, "volunteer_plan": 260,
    "volunteer_item": 260, "ai_record": 260, "ai_message": 260,
    "log_audit": 230, "log_recommend": 230, "stat_school_major": 250, "sys_dict": 200,
    "kb_document": 260, "kb_chunk": 280,
}

# 外键连线：子表 → 父表（画在父表右边缘到子表左边缘）
LINKS = [
    ("dim_school", "dim_province"),
    ("dim_score_rank", "dim_province"),
    ("dim_score_rank", "dim_subject"),
    ("fact_major_admission", "dim_school"),
    ("fact_major_admission", "dim_major"),
    ("fact_major_admission", "dim_batch"),
    ("fact_major_admission", "dim_province"),
    ("fact_major_admission", "dim_subject"),
    ("fact_enrollment_plan", "dim_school"),
    ("fact_enrollment_plan", "dim_major"),
    ("fact_enrollment_plan", "dim_batch"),
    ("fact_school_admission", "dim_school"),
    ("fact_school_admission", "dim_batch"),
    ("user_profile", "sys_user"),
    ("user_profile", "dim_province"),
    ("user_profile", "dim_subject"),
    ("volunteer_plan", "sys_user"),
    ("volunteer_item", "volunteer_plan"),
    ("volunteer_item", "dim_school"),
    ("volunteer_item", "dim_major"),
    ("ai_record", "sys_user"),
    ("ai_message", "ai_record"),
    ("stat_school_major", "dim_school"),
    ("stat_school_major", "dim_major"),
    ("kb_chunk", "kb_document"),
]

COLORS = dict(bg="#0b1020", card="#131c31", head="#1b2745", line="#33456b",
              text="#c9d6ec", dim="#8fa2c4", pk="#f0b24a", fk="#38bdf8", accent="#4d8dff")


def fetch_meta(cur):
    cur.execute("""SELECT table_name, column_name, column_key, data_type
                   FROM information_schema.columns
                   WHERE table_schema='gaokao_db' AND table_name IN (%s)
                   ORDER BY table_name, ordinal_position"""
                % ",".join("'%s'" % t for t in LAYOUT))
    meta = {t: [] for t in LAYOUT}
    for t, c, k, dt in cur.fetchall():
        meta[t].append((c, k, dt))
    fks = {}
    cur.execute("""SELECT table_name, column_name, referenced_table_name
                   FROM information_schema.key_column_usage
                   WHERE table_schema='gaokao_db' AND referenced_table_name IS NOT NULL""")
    for t, c, ref in cur.fetchall():
        fks[(t, c)] = ref
    return meta, fks


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def build_svg(meta, fks):
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">' % (W, H, W, H)]
    out.append('<rect width="%d" height="%d" fill="%s"/>' % (W, H, COLORS["bg"]))
    # 标题
    out.append('<text x="30" y="26" fill="%s" font-size="15" font-family="Microsoft YaHei" font-weight="bold">'
               'gaokao_db 实体关系图 · 22 张表 / 12 个物理外键 · 2026-12-15</text>' % COLORS["text"])

    geom = {}
    # 先画连线（在卡片下层）
    for child, parent in LINKS:
        if child not in LAYOUT or parent not in LAYOUT:
            continue
        cx, cy = LAYOUT[child]
        cw = BOX_W[child]
        ch = HEAD_H + ROW_H * len(meta[child]) + 8
        px, py = LAYOUT[parent]
        pw = BOX_W[parent]
        ph = HEAD_H + ROW_H * len(meta[parent]) + 8
        # 起点：父表右边缘中点，终点：子表左边缘对应行
        x1, y1 = px + pw, py + ph / 2
        x2, y2 = cx, cy + min(ch / 2, 60)
        if x2 < x1:  # 父在右边，反过来
            x1, y1 = px, py + ph / 2
            x2, y2 = cx + cw, cy + min(ch / 2, 60)
        mx = (x1 + x2) / 2
        out.append('<path d="M%.1f,%.1f C%.1f,%.1f %.1f,%.1f %.1f,%.1f" fill="none" stroke="%s" '
                   'stroke-width="1" opacity="0.32"/>'
                   % (x1, y1, mx, y1, mx, y2, x2, y2, COLORS["fk"]))
        out.append('<circle cx="%.1f" cy="%.1f" r="2.4" fill="%s" opacity="0.8"/>' % (x1, y1, COLORS["fk"]))
        out.append('<circle cx="%.1f" cy="%.1f" r="2.4" fill="%s" opacity="0.8"/>' % (x2, y2, COLORS["fk"]))

    # 卡片
    for t, (x, y) in LAYOUT.items():
        w = BOX_W[t]
        rows = meta[t]
        h = HEAD_H + ROW_H * len(rows) + 8
        geom[t] = (x, y, w, h)
        out.append('<rect x="%d" y="%d" width="%d" height="%d" rx="6" fill="%s" stroke="%s"/>'
                   % (x, y, w, h, COLORS["card"], COLORS["line"]))
        out.append('<rect x="%d" y="%d" width="%d" height="%d" rx="6" fill="%s"/>'
                   % (x, y, w, HEAD_H, COLORS["head"]))
        out.append('<text x="%d" y="%d" fill="%s" font-size="12.5" font-family="Consolas,Microsoft YaHei" '
                   'font-weight="bold">%s</text>' % (x + 9, y + 17, COLORS["accent"], esc(t)))
        for i, (c, k, dt) in enumerate(rows):
            ry = y + HEAD_H + ROW_H * i + 12
            if k == "PRI":
                out.append('<rect x="%d" y="%d" width="%d" height="%d" fill="%s" opacity="0.10"/>'
                           % (x + 1, ry - 11, w - 2, ROW_H, COLORS["pk"]))
                col, mark = COLORS["pk"], "PK"
            elif (t, c) in fks or k == "MUL" and c.endswith("_id"):
                col, mark = COLORS["fk"], "FK"
            else:
                col, mark = COLORS["text"], ""
            out.append('<text x="%d" y="%d" fill="%s" font-size="10.5" font-family="Consolas">%s</text>'
                       % (x + 9, ry, col, esc(c)))
            if mark:
                out.append('<text x="%d" y="%d" fill="%s" font-size="9" font-family="Consolas" '
                           'text-anchor="end">%s</text>' % (x + w - 8, ry, col, mark))
    out.append("</svg>")
    return "\n".join(out), geom


def main():
    conn = pymysql.connect(**DB)
    cur = conn.cursor()
    meta, fks = fetch_meta(cur)
    svg, geom = build_svg(meta, fks)
    os.makedirs("docs", exist_ok=True)
    io.open("docs/er_diagram.svg", "w", encoding="utf-8").write(svg)
    print("svg written, tables:", len(geom))

    html = ('<!doctype html><meta charset="utf-8">'
            '<style>body{margin:0;background:%s}svg{display:block}</style>%s' % (COLORS["bg"], svg))
    io.open("docs/_er.html", "w", encoding="utf-8").write(html)

    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": W, "height": H}, device_scale_factor=1.5)
        pg.goto("file:///" + os.path.abspath("docs/_er.html").replace("\\", "/"))
        pg.wait_for_timeout(600)
        pg.screenshot(path="docs/er_diagram.png", full_page=True)
        b.close()
    print("png written")
    conn.close()


if __name__ == "__main__":
    main()
