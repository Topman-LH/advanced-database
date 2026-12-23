# -*- coding: utf-8 -*-
"""
构建 RAG 知识库：从 gaokao_db 取 2025 年真实统计数据 + 填报规则文档，切块并计算 128 维特征哈希向量，
写入 kb_document / kb_chunk。向量算法与后端 EmbeddingService 完全一致：
  字符 unigram 权重 1.0 + bigram 权重 1.5，FNV-1a(32) 带符号哈希到 128 维，L2 归一。
用法：python tools/build_kb.py
"""
import math, json, io, sys
import pymysql

DB = dict(host="127.0.0.1", port=3306, user="root", password="123456", database="gaokao_db", charset="utf8mb4")
DIM = 128
FNV_OFFSET = 0x811c9dc5
FNV_PRIME = 0x01000193

def fnv1(cp):
    h = FNV_OFFSET
    h ^= (cp & 0xffff)
    h = (h * FNV_PRIME) & 0xFFFFFFFF
    return h

def fnv2(a, b):
    h = FNV_OFFSET
    h ^= (a & 0xffff)
    h = (h * FNV_PRIME) & 0xFFFFFFFF
    h ^= (b & 0xffff)
    h = (h * FNV_PRIME) & 0xFFFFFFFF
    return h

def embed(text):
    v = [0.0] * DIM
    cps = [ord(c) for c in (text or "").lower() if c.isalnum()]
    for i, cp in enumerate(cps):
        h = fnv1(cp)
        idx = h % DIM
        sign = 1.0 if ((h >> 7) & 1) == 1 else -1.0
        v[idx] += sign * 1.0
        if i + 1 < len(cps):
            h2 = fnv2(cp, cps[i + 1])
            idx2 = h2 % DIM
            sign2 = 1.0 if ((h2 >> 7) & 1) == 1 else -1.0
            v[idx2] += sign2 * 1.5
    norm = math.sqrt(sum(x * x for x in v))
    if norm > 0:
        v = [x / norm for x in v]
    return [round(x, 4) for x in v]

def split_chunks(text, maxlen=220):
    """按句号/分号切句后合并到不超过 maxlen 的块"""
    parts = []
    buf = ""
    for ch in text:
        buf += ch
        if ch in "。；！？\n":
            if buf.strip():
                parts.append(buf.strip())
            buf = ""
    if buf.strip():
        parts.append(buf.strip())
    chunks = []
    cur = ""
    for p in parts:
        if len(cur) + len(p) <= maxlen:
            cur += p
        else:
            if cur:
                chunks.append(cur)
            cur = p
    if cur:
        chunks.append(cur)
    return chunks or [text[:maxlen]]

POLICY_DOCS = [
    ("平行志愿投档规则", "平行志愿按“分数优先、遵循志愿、一轮投档”进行，同一批次内考生按总分从高到低排队，系统依次检索考生填报的院校专业志愿，一旦够线即投出，后续志愿不再检索。因此志愿顺序要把最想去的放在前面，而不是把最稳的放前面。"),
    ("冲稳保三档怎么分", "用位次法划三档：冲档取考生位次上浮约两成能摸到的院校，稳档取位次基本持平的院校，保档取位次下浮三到六成的院校。常见比例是冲 3、稳 4、保 3，保档至少留两条概率 80% 以上的志愿兜底，避免滑档。"),
    ("位次法比分数法稳", "每年试题难度不同，分数会整体漂移，但高校在某省的录取位次相对稳定。跨年对比尽量用最低位次而不是最低分；考生查到位次后，按位次区间筛院校，比直接用分数加减更不容易误判。"),
    ("一分一段表怎么用", "一分一段表给的是“某分数对应累计人数”，也就是该分数的位次（含同分人数）。考生用自己分数在表里查到累计位次即可；如果表里没有同分记录，取最近的低分档换算，结果偏保守，不会高估自己。"),
    ("专业组与专业调剂", "院校专业组投档模式下，每个专业组单独划线、单独投档，组内专业有选科要求。填报时要看组内是否有不能接受的专业，并想清楚是否服从调剂；不服从调剂一旦进档又不够所填专业分数，会被退档。"),
    ("批次与批次线", "高校录取按批次先后进行：提前批、本科批、专科批。批次线是进入该批次投档的最低控制线，过了线只代表可以填报该批次，不等于能被录取。本科批合并后，往年一本、二本数据只能作参考，不能直接照搬。"),
    ("冲档填多少个合适", "冲档的院校是位次略高于自己的目标，命中概率通常在三成上下。冲档放两到三个即可，而且必须是真正愿意读的学校和专业；把冲档填太多会挤占稳档位置，最后可能输在梯度不合理，而不是成绩不够。"),
    ("保底志愿为什么不能省", "保底志愿的作用是防止前面全部落空时还有学上。判断标准是往年录取位次比自己低三成以上、估算概率在八成以上，且本省招生计划稳定。保底少于两条时，一旦某年报考热度上涨，整份方案的风险会明显放大。"),
    ("选城市还是选学校", "同一层次院校里，省会城市实习与就业机会更多；但如果为了去热门城市把学校层次降太多，也要考虑专业实力和考研保研环境。方案里可以把偏好城市写进档案，在冲稳保之外再按城市筛选，折中处理。"),
    ("专业选择与冷热度变化", "热门专业（计算机、电子信息、临床医学、口腔医学等）分数通常高于院校最低投档分，进校门槛按专业最低分算，而不是按院校最低分算。冷门专业分数低不代表好考，就业面窄的专业要结合自身兴趣和读研规划判断。"),
    ("招生计划变化的影响", "某校某专业在某省的计划数减少时，录取位次往往会前移，热度上升；计划大幅增加时位次可能后移。只看去年位次不结合计划变化容易误判，建议对比近三年位次并关注今年计划数。"),
    ("位次缺失或数据不全怎么办", "部分省份部分年份的源数据缺少最低位次，这时推荐功能会退回按分数上下浮动筛选。考生若查到自己的位次，应优先按位次口径判断；只能看分数时，把波动区间放宽到正负十五分以上更稳妥。"),
    ("是否服从专业调剂", "服从调剂能显著降低退档风险，但可能被调到不喜欢的专业；不服从调剂则要求所填专业分数都要够。折中做法是只填组内能接受的专业，并在填报前查清专业组里所有专业，而不是简单勾不服从。"),
    ("复读与征集志愿", "征集志愿是批次录取结束后未完成计划的高校对未被录取考生再次开放填报，机会存在但名额少、专业偏。没录上先关注征集志愿；决定复读前要评估分数提升空间和当年政策变化，不宜仓促决定。"),
]

def build():
    conn = pymysql.connect(**DB)
    cur = conn.cursor()
    cur.execute("DELETE FROM kb_chunk")
    cur.execute("DELETE FROM kb_document")
    cur.execute("ALTER TABLE kb_document AUTO_INCREMENT = 1")
    cur.execute("ALTER TABLE kb_chunk AUTO_INCREMENT = 1")
    conn.commit()

    def add_doc(title, category, source, summary, content):
        cur.execute("INSERT INTO kb_document (title, category, source, summary) VALUES (%s,%s,%s,%s)",
                    (title, category, source, summary[:250]))
        doc_id = cur.lastrowid
        chunks = split_chunks(content)
        for i, ch in enumerate(chunks, 1):
            cur.execute("INSERT INTO kb_chunk (doc_id, chunk_no, content, embedding, token_len) VALUES (%s,%s,%s,%s,%s)",
                        (doc_id, i, ch, json.dumps(embed(ch), ensure_ascii=False), len(ch)))
        return doc_id, len(chunks)

    n_doc = n_chunk = 0
    # 1) 填报规则
    for title, text in POLICY_DOCS:
        _, c = add_doc(title, "policy", "课程知识库整理", text[:120], text)
        n_doc += 1; n_chunk += c

    # 2) 院校文档（985/211/双一流优先，2025 贵州物理类数据）
    cur.execute("""
        SELECT s.id, s.school_name, p.province_name, s.city, s.school_type, s.nature, s.level,
               s.is_985, s.is_211, s.is_double_first,
               MIN(a.min_score) mn, MIN(a.min_rank) rk, COUNT(a.id) cnt
        FROM dim_school s
        LEFT JOIN dim_province p ON p.id = s.province_id
        LEFT JOIN fact_major_admission a ON a.school_id = s.id
             AND a.province_id = 24 AND a.dt_year = 2025 AND a.subject_id = 1 AND a.min_score IS NOT NULL
        GROUP BY s.id, s.school_name, p.province_name, s.city, s.school_type, s.nature, s.level,
                 s.is_985, s.is_211, s.is_double_first
        ORDER BY s.is_985 DESC, s.is_211 DESC, s.is_double_first DESC, mn DESC
        LIMIT 140
    """)
    schools = cur.fetchall()
    for (sid, name, prov, city, stype, nature, level, is985, is211, dyl, mn, rk, cnt) in schools:
        tags = []
        if is985: tags.append("985工程")
        if is211: tags.append("211工程")
        if dyl: tags.append("双一流")
        tag_txt = "、".join(tags) if tags else "普通本科院校"
        loc = "".join(x for x in [prov or "", city or ""] if x) or "未标注"
        stat_txt = ""
        if mn is not None:
            stat_txt = "2025年在贵州物理类的最低位次是 %s，最低录取分 %s 分，当年有 %d 条专业录取记录。" % (
                "{:,}".format(int(rk)) if rk else "未公布", mn, int(cnt))
        cur.execute("""
            SELECT COALESCE(m.std_name, m.major_name) nm, a.min_score, a.min_rank
            FROM fact_major_admission a JOIN dim_major m ON m.id = a.major_id
            WHERE a.school_id = %s AND a.province_id = 24 AND a.dt_year = 2025 AND a.subject_id = 1
              AND a.min_score IS NOT NULL
            ORDER BY a.min_score DESC LIMIT 3
        """, (sid,))
        tops = cur.fetchall()
        major_txt = ""
        if tops:
            major_txt = "2025年该校在贵州物理类分数最高的专业包括：" + "；".join(
                "%s（最低 %s 分）" % (t[0], t[1]) for t in tops) + "。"
        content = ("%s位于%s，办学类型为%s，办学性质%s，层次为%s，属于%s。%s%s"
                   "如果打算报考该校，请以对应专业的最低分和最低位次为准，不要只看学校名头。"
                   ) % (name, loc, stype or "未标注", nature or "未标注", level or "本科", tag_txt, stat_txt, major_txt)
        add_doc(name, "school", "fact_major_admission 2025 贵州物理类", content[:120], content)
        n_doc += 1; n_chunk += len(split_chunks(content))

    # 3) 专业文档（2025 年全国开设院校数前 40）
    cur.execute("""
        SELECT COALESCE(m.std_name, m.major_name) nm, COALESCE(m.category,'未分类') cat, m.id,
               COUNT(DISTINCT a.school_id) schools, COUNT(DISTINCT a.province_id) provs,
               ROUND(AVG(a.min_score),1) avg_s, MIN(a.min_score) min_s, MAX(a.min_score) max_s
        FROM fact_major_admission a JOIN dim_major m ON m.id = a.major_id
        WHERE a.dt_year = 2025 AND a.min_score IS NOT NULL
        GROUP BY m.id, nm, cat
        ORDER BY schools DESC LIMIT 40
    """)
    majors = cur.fetchall()
    for (nm, cat, mid, schools_n, provs_n, avg_s, min_s, max_s) in majors:
        cur.execute("""
            SELECT s.school_name, a.min_score, a.min_rank
            FROM fact_major_admission a JOIN dim_school s ON s.id = a.school_id
            WHERE a.major_id = %s AND a.province_id = 24 AND a.dt_year = 2025 AND a.subject_id = 1
              AND a.min_score IS NOT NULL ORDER BY a.min_score DESC LIMIT 5
        """, (mid,))
        top_schools = cur.fetchall()
        sch_txt = ""
        if top_schools:
            sch_txt = "2025年该专业在贵州物理类录取门槛最高的院校是：" + "；".join(
                "%s（最低 %s 分，位次 %s）" % (r[0], r[1], "{:,}".format(int(r[2])) if r[2] else "—") for r in top_schools) + "。"
        content = ("【专业】%s属于%s门类。2025年该专业在全国 %d 所院校有录取记录，覆盖 %d 个省级行政区，"
                   "录取最低分平均 %s 分，最低分区间 %s 到 %s 分。%s"
                   "填报该专业时要注意不同院校同名专业分差很大，要按具体院校的专业最低分判断。") % (
            nm, cat, int(schools_n), int(provs_n), avg_s, min_s, max_s, sch_txt)
        add_doc("专业解读·" + nm, "major", "fact_major_admission 2025", content[:120], content)
        n_doc += 1; n_chunk += len(split_chunks(content))

    conn.commit()
    cur.execute("SELECT category, COUNT(*) FROM kb_document GROUP BY category")
    print("docs total=%d chunks total=%d" % (n_doc, n_chunk))
    for cat, c in cur.fetchall():
        print("  %s: %d docs" % (cat, c))
    cur.execute("SELECT title, category, LEFT(content, 80) FROM kb_chunk c JOIN kb_document d ON d.id=c.doc_id ORDER BY c.id LIMIT 3")
    for r in cur.fetchall():
        print("  sample:", r)
    conn.close()

if __name__ == "__main__":
    build()
