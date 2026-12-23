# -*- coding: utf-8 -*-
"""生成系统架构图：docs/_arch.html -> docs/architecture.png（Playwright 截图）"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
DOCS = os.path.join(os.path.dirname(HERE), "docs")
W, H = 1440, 900
BG = "#0a1120"; CARD = "#111b2e"; CARD2 = "#0e1728"; LINE = "#2a3a57"
INK = "#e8efff"; INK2 = "#a9b7cf"; MUTED = "#7e8ca6"
BLUE = "#4d8dff"; TEAL = "#2dd4bf"; AMBER = "#f5a524"; VIOLET = "#a78bfa"; ROSE = "#ff6b6b"

s = []
def esc(t):
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

def box(x, y, w, h, title, lines, color=BLUE, fill=CARD, dashed=False, tsize=15, lsize=12):
    dash = ' stroke-dasharray="6 5"' if dashed else ''
    s.append('<rect x="%d" y="%d" width="%d" height="%d" rx="12" fill="%s" stroke="%s" stroke-opacity=".75" stroke-width="1.3"%s/>' % (x, y, w, h, fill, color, dash))
    s.append('<rect x="%d" y="%d" width="5" height="%d" rx="2.5" fill="%s"/>' % (x, y + 10, h - 20, color))
    s.append('<text x="%d" y="%d" fill="%s" font-size="%d" font-weight="700">%s</text>' % (x + 16, y + 24, INK, tsize, esc(title)))
    yy = y + 25 + lsize + 4
    for ln in lines:
        c = INK2
        if ln.startswith("!"):
            c = color; ln = ln[1:]
        s.append('<text x="%d" y="%d" fill="%s" font-size="%d">%s</text>' % (x + 16, yy, c, lsize, esc(ln)))
        yy += lsize + 6

def chip(x, y, w, h, text, color=TEAL):
    s.append('<rect x="%d" y="%d" width="%d" height="%d" rx="9" fill="%s" fill-opacity=".12" stroke="%s" stroke-opacity=".55"/>' % (x, y, w, h, color, color))
    s.append('<text x="%d" y="%d" fill="%s" font-size="12" text-anchor="middle">%s</text>' % (x + w // 2, y + h // 2 + 4, INK, esc(text)))

def arrow(x1, y1, x2, y2, color=BLUE, label="", dash=False, lx=None, ly=None, bidir=False):
    dash_s = ' stroke-dasharray="7 5"' if dash else ''
    s.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="%s" stroke-width="1.8" marker-end="url(#ah-%s)"%s%s/>' % (
        x1, y1, x2, y2, color, color.strip("#"), dash_s, ' marker-start="url(#as-%s)"' % color.strip("#") if bidir else ""))
    if label:
        tx = lx if lx is not None else (x1 + x2) // 2
        ty = ly if ly is not None else (y1 + y2) // 2 - 6
        lw = sum(11 if ord(ch) > 255 else 6.5 for ch in label) + 14
        s.append('<rect x="%d" y="%d" width="%d" height="19" rx="5" fill="%s" fill-opacity=".95"/>' % (tx - lw / 2, ty - 14, lw, BG))
        s.append('<text x="%d" y="%d" fill="%s" font-size="11.5" text-anchor="middle">%s</text>' % (tx, ty, color, esc(label)))

s.append('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" font-family="Microsoft YaHei, Segoe UI, sans-serif">' % (W, H, W, H))
s.append('<defs>')
for c in (BLUE, TEAL, AMBER, VIOLET, ROSE, MUTED):
    k = c.strip("#")
    s.append('<marker id="ah-%s" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="%s"/></marker>' % (k, c))
    s.append('<marker id="as-%s" viewBox="0 0 10 10" refX="1" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M10,0 L0,5 L10,10 z" fill="%s"/></marker>' % (k, c))
s.append('</defs>')
s.append('<rect width="%d" height="%d" fill="%s"/>' % (W, H, BG))
s.append('<text x="36" y="36" fill="%s" font-size="20" font-weight="700">高考志愿智能推荐系统 · 总体架构</text>' % INK)
s.append('<text x="36" y="58" fill="%s" font-size="12.5">Spring Boot 2.7.18 + MySQL 8.0.29（主从 + 分区）+ Redis + RAG / NL2SQL；三层角色：考生 / 教师 / 管理员</text>' % MUTED)

# 浏览器层
bw = 380
box(60, 82, bw, 64, "考生（学生）浏览器", ["!登录 / 档案 / 生成·编辑·提交志愿方案 / AI 顾问 / AI 讲评"], BLUE)
box(530, 82, bw, 64, "教师浏览器", ["!只读查看学生方案与明细，调 /api/teacher/*"], TEAL)
box(1000, 82, bw, 64, "管理员浏览器", ["!账号列表、全局 KPI、审计日志与推荐日志"], AMBER)
s.append('<text x="60" y="170" fill="%s" font-size="12">前端静态资源：index.html + js/app.js + ECharts（由 Spring Boot 内置 Tomcat 直接托管）；令牌存 localStorage，请求头 Authorization: Bearer …</text>' % MUTED)

# 应用层
ax, ay, aw, ah = 60, 190, 1320, 220
s.append('<rect x="%d" y="%d" width="%d" height="%d" rx="14" fill="%s" stroke="%s" stroke-opacity=".7" stroke-width="1.4"/>' % (ax, ay, aw, ah, CARD, BLUE))
s.append('<text x="%d" y="%d" fill="%s" font-size="15" font-weight="700">Spring Boot 2.7.18 应用（端口 8080）</text>' % (ax + 18, ay + 26, INK))
s.append('<text x="%d" y="%d" fill="%s" font-size="11.5">/api/reco · /api/schools · /api/insight · /api/ai/* · /api/auth/* · /api/profile · /api/plans · /api/teacher/* · /api/admin/*</text>' % (ax + 18, ay + 45, MUTED))
# 内部四列
box(ax + 18, ay + 60, 300, 142, "Controller 层（REST）", ["AuthController / ProfileController", "PlanController / AdminController", "RecommendController / AiController", "AiExtController（RAG·NL2SQL·讲评）"], BLUE, fill=CARD2, tsize=13, lsize=11.5)
box(ax + 336, ay + 60, 320, 142, "Service 层（业务规则）", ["RecommendService：位次/分数三档推荐", "PlanService：方案生成、编辑、提交、克隆", "AuthService / ProfileService / LogService", "RagService / Nl2sqlService / PlanReviewService"], TEAL, fill=CARD2, tsize=13, lsize=11.5)
box(ax + 674, ay + 60, 300, 142, "数据访问 + 事务", ["JdbcTemplate / Mapper", "@Transactional(REPEATABLE READ)", "乐观锁 version 冲突返回 409", "只读 SQL 防护（NL2SQL 5 秒超时）"], VIOLET, fill=CARD2, tsize=13, lsize=11.5)
box(ax + 992, ay + 60, 310, 142, "安全与 AI 能力", ["PBKDF2-HMAC-SHA256 120000 次存密码", "HMAC-SHA256 自包含令牌（7 天）", "Embedding：128 维字符 n-gram 哈希", "大模型可选：DeepSeek（无密钥走规则/摘录）"], AMBER, fill=CARD2, tsize=13, lsize=11.5)

# 数据层
# Redis
box(60, 448, 360, 150, "Redis 6379（中间件）", ["!gk:stats:*  统计聚合缓存（TTL 10 分钟）", "gk:reco:*  推荐结果缓存（TTL 3 分钟）", "JSON 序列化，键为精确参数组合", "命中率 / TTL 在“系统状态”页实时展示", "Redis 异常降级回 MySQL 查询"], TEAL)
# MySQL 主库
mx, my, mw, mh = 480, 448, 470, 250
s.append('<rect x="%d" y="%d" width="%d" height="%d" rx="12" fill="%s" stroke="%s" stroke-width="1.6"/>' % (mx, my, mw, mh, CARD, BLUE))
s.append('<text x="%d" y="%d" fill="%s" font-size="15" font-weight="700">MySQL 8.0.29 主库（3306 · gaokao_db）</text>' % (mx + 18, my + 26, INK))
mlines = [
    ("!维度表 6 张：dim_province / subject / school / major / batch / score_rank", INK2),
    ("dim_score_rank 147,340 行（一分一段）· dim_school 3,251 · dim_major 36,885", INK2),
    ("!事实表 3 张（RANGE 分区 p2017–p2025）+ 归档表 1 张", BLUE),
    ("fact_major_admission 3,731,854 · fact_enrollment_plan 4,888,317", INK2),
    ("fact_school_admission 706,722（合计 9,326,893 行事实数据）", INK2),
    ("!业务/支撑表 10 张：sys_user / user_profile / volunteer_plan / sys_dict", INK2),
    ("volunteer_item / ai_record / ai_message / log_audit / log_recommend / stat_school_major", INK2),
    ("!知识库 2 张：kb_document 194 · kb_chunk 269（全文 ngram 索引）", TEAL),
    ("22 张基表 · 5 个视图 · 6 个触发器 · 4 个例程 · 16 个 CHECK · 12 个外键", MUTED),
    ("InnoDB · buffer pool 2G · binlog（ROW + GTID）", MUTED),
]
yy = my + 48
for t, c in mlines:
    s.append('<text x="%d" y="%d" fill="%s" font-size="11.5">%s</text>' % (mx + 18, yy, c, esc(t)))
    yy += 19

# 从库
rx, ry, rw, rh = 1060, 448, 320, 150
s.append('<rect x="%d" y="%d" width="%d" height="%d" rx="12" fill="%s" stroke="%s" stroke-width="1.4"/>' % (rx, ry, rw, rh, CARD, TEAL))
s.append('<text x="%d" y="%d" fill="%s" font-size="14" font-weight="700">MySQL 从库（3307）</text>' % (rx + 16, ry + 24, INK))
for i, t in enumerate(["从独立源实例 3308 GTID 自动定位复制", "read_only=1, super_read_only=1", "IO / SQL 线程 Yes，延迟 0 s", "写操作被 1290 拦截，只承接读", "D://ClassE//gaokao-db-delivery//_runtime//replica_data"]):
    s.append('<text x="%d" y="%d" fill="%s" font-size="11.5">%s</text>' % (rx + 16, ry + 48 + i * 19, INK2, esc(t)))

# PITR 演练实例
px, py, pw, ph = 400, 748, 520, 108
s.append('<rect x="%d" y="%d" width="%d" height="%d" rx="12" fill="%s" stroke="%s" stroke-opacity=".8" stroke-dasharray="6 5" stroke-width="1.3"/>' % (px, py, pw, ph, CARD, AMBER))
s.append('<text x="%d" y="%d" fill="%s" font-size="14" font-weight="700">binlog 时间点恢复演练（源 3308 -> 恢复目标 3309 · pitr_demo）</text>' % (px + 16, py + 24, INK))
for i, t in enumerate(["3308 演练/复制源（binlog ROW + GTID，gaokao_db 副本）-> 3309 恢复目标（独立 datadir）", "业务表：志愿方案 volunteer_plan / 明细 volunteer_item（DDL 与维表取自 gaokao_db）", "全备 + mysqlbinlog --stop-datetime 重放；误删方案 A 30 条找回 30/30，方案 C 0 混入"]):
    s.append('<text x="%d" y="%d" fill="%s" font-size="11.5">%s</text>' % (px + 16, py + 48 + i * 19, INK2, esc(t)))

# 运维/压测 小卡
ox, oy, ow, oh = 960, 748, 420, 108
s.append('<rect x="%d" y="%d" width="%d" height="%d" rx="12" fill="%s" stroke="%s" stroke-opacity=".6" stroke-width="1.2"/>' % (ox, oy, ow, oh, CARD, AMBER))
s.append('<text x="%d" y="%d" fill="%s" font-size="14" font-weight="700">运维与可观测</text>' % (ox + 16, oy + 24, INK))
for i, t in enumerate(["慢查询日志（long_query_time=1 s）抓 3.7M 行 COUNT(列)", "SHOW REPLICA STATUS / SHOW ENGINE INNODB STATUS", "审计触发器 log_audit + 推荐日志 log_recommend"]):
    s.append('<text x="%d" y="%d" fill="%s" font-size="11.5">%s</text>' % (ox + 16, oy + 48 + i * 19, INK2, esc(t)))

# 箭头
arrow(250, 146, 250, 188, BLUE, "HTTPS/HTTP JSON", lx=250, ly=170)
arrow(720, 146, 720, 188, TEAL, "", )
arrow(1190, 146, 1190, 188, AMBER)
arrow(210, 410, 210, 446, TEAL, "读写缓存", lx=290, ly=430)
arrow(520, 410, 600, 446, BLUE, "JDBC 3306（写 + 读主）", lx=620, ly=430)
arrow(1100, 410, 1160, 446, TEAL, "只读从库（可选）", lx=1210, ly=430)
arrow(950, 520, 1058, 520, TEAL, "GTID 复制", lx=1004, ly=506)
arrow(700, 698, 650, 746, AMBER, "3308 副本 + binlog", lx=650, ly=720)
s.append('<text x="60" y="888" fill="%s" font-size="11.5">数据规模：录取明细 3,731,854 行，全库约 2.2 GB；MySQL 8.0.29 / InnoDB，事实表按年份 RANGE 分区并由 idx_reco / idx_cover / idx_stats_cover 等覆盖索引支撑查询。</text>' % MUTED)
s.append('</svg>')

html = '<!DOCTYPE html><html><head><meta charset="utf-8"><style>html,body{margin:0;padding:0;background:%s;overflow:hidden}svg{display:block}</style></head><body>%s</body></html>' % (BG, "\n".join(s))
with open(os.path.join(DOCS, "_arch.html"), "w", encoding="utf-8") as f:
    f.write(html)
with open(os.path.join(DOCS, "architecture.svg"), "w", encoding="utf-8") as f:
    f.write("\n".join(s))

png = os.path.join(DOCS, "architecture.png")
html_url = "file:///" + os.path.join(DOCS, "_arch.html").replace("\\", "/")
try:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True)
        pg = b.new_page(viewport={"width": W, "height": H})
        pg.goto(html_url)
        pg.wait_for_timeout(500)
        pg.screenshot(path=png)
        b.close()
except Exception:
    # 没装 playwright 时用本机 Edge / Chrome 无头截图
    import subprocess
    cands = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
             r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
             r"C:\Program Files\Google\Chrome\Application\chrome.exe"]
    exe = next((p for p in cands if os.path.isfile(p)), None)
    if not exe:
        raise SystemExit("没有 playwright 也找不到 Edge/Chrome，只能生成 svg/html")
    subprocess.run([exe, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                    "--window-size=%d,%d" % (W, H), "--screenshot=" + png, html_url],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
print("ok: docs/architecture.png")
