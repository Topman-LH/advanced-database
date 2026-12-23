# -*- coding: utf-8 -*-
"""专业维度名称规范化。

源数据把招生备注拼进了专业名，例如
    「软件工程与澳大利亚南十字星大学合作,学习任务全部在中国完成...学费4万元」
    「空中乘务身高女生162cm及以上,男生172cm及以上...」
    「民航运输办学地点花都赤妮校区」
这些变体让 dim_major 的唯一键失去意义，专业粒度被拆成三万多份。

做法：从原名里截出规范专业名，写进 std_name，原名保留在 major_name 便于溯源。
默认 dry-run，只打印统计与样例；加 --apply 才写库。

用法：
    python etl/clean_major_names.py            # 只看效果
    python etl/clean_major_names.py --apply    # 写回 std_name
"""
import collections
import io
import re
import sys

import pymysql

DB = dict(host="127.0.0.1", port=3306, user="root", password="123456",
          database="gaokao_db", charset="utf8mb4", autocommit=False)

# 备注的典型开头。按出现位置截断，保留前面的专业名
CUT_PHRASES = [
    "办学地点", "办学点", "校区", "以上专业", "本专业", "该专业",
    "建议", "要求", "身高", "不低于", "只招", "限招", "须", "需",
    "学费", "收费", "住宿费", "语种", "外语", "选科", "再选科目",
    "备注", "说明", "详见", "其他", "其它", "注明",
    "就读地址", "就读", "校址", "地址", "位于",
    "职业学院", "学院", "大学", "培养", "模式",
    "中外合作", "合作办学", "与.*?合作", "含", "方向",
]
# 分隔符：中文逗号、句号、分号、冒号、括号、方括号、顿号、斜杠
CUT_CHARS = "，,。；;：:（(【[、/\\|"
# 这些不是备注，是专业名义的一部分，出现时不截断整名
KEEP_TAIL = ("试验班", "实验班", "基地班", "卓越班", "菁英班", "拔尖班", "创新班")

RE_PHRASE = re.compile("|".join(CUT_PHRASES))
RE_CHAR = re.compile("[" + re.escape(CUT_CHARS) + "]")
RE_TAIL = re.compile(r"[\s\-—_]+$")


def normalize(name):
    """返回 (std_name, 是否改动)。"""
    raw = (name or "").strip()
    if not raw:
        return "", False
    s = raw
    # 先按分隔符截断（左括号也算，括号里通常是备注）
    m = RE_CHAR.search(s)
    if m:
        s = s[:m.start()]
    # 再按备注短语截断，但保留「试验班」这类有效后缀
    for m in RE_PHRASE.finditer(s):
        head = s[:m.start()]
        if not head:
            break
        # 「计算机类含...」→ 计算机类；「工科试验班」不含备注词，不受影响
        if len(head) >= 2:
            s = head
        break
    s = RE_TAIL.sub("", s).strip()
    if not s:
        s = raw[:32]
    if len(s) > 40:
        s = s[:40]
    return s, s != raw


def main():
    apply = "--apply" in sys.argv
    conn = pymysql.connect(**DB)
    cur = conn.cursor()
    cur.execute("SELECT id, major_name, category, discipline FROM dim_major ORDER BY id")
    rows = cur.fetchall()

    changed = 0
    stds = collections.Counter()
    samples = []
    empty = 0
    for mid, name, cat, disc in rows:
        std, diff = normalize(name)
        if not std:
            empty += 1
        stds[std] += 1
        if diff:
            changed += 1
            if len(samples) < 12:
                samples.append((name, std))
    print("总数 %d，改动 %d（%.1f%%），唯一起见 %d 个规范名（原 %d 个原文名）"
          % (len(rows), changed, 100.0 * changed / max(len(rows), 1), len(stds), len(rows)))
    print("空结果 %d 条" % empty)
    print("高频规范名：", ", ".join("%s(%d)" % (k, v) for k, v in stds.most_common(12)))
    print("样例：")
    for a, b in samples:
        print("  %s\n   → %s" % (a[:60], b))

    if not apply:
        print("\n(dry-run，未写库；加 --apply 执行)")
        return

    cur.execute("SELECT COUNT(*) FROM information_schema.columns "
                "WHERE table_schema=DATABASE() AND table_name='dim_major' AND column_name='std_name'")
    if cur.fetchone()[0] == 0:
        cur.execute("ALTER TABLE dim_major ADD COLUMN std_name VARCHAR(64) DEFAULT NULL COMMENT '规范专业名' AFTER major_name")
    upd = []
    for mid, name, cat, disc in rows:
        std, _ = normalize(name)
        upd.append((std, mid))
    cur.executemany("UPDATE dim_major SET std_name=%s WHERE id=%s", upd)
    cur.execute("SELECT COUNT(*) FROM information_schema.statistics "
                "WHERE table_schema=DATABASE() AND table_name='dim_major' AND index_name='idx_major_std'")
    if cur.fetchone()[0] == 0:
        cur.execute("ALTER TABLE dim_major ADD KEY idx_major_std (std_name)")
    conn.commit()
    cur.execute("SELECT COUNT(DISTINCT std_name), COUNT(*) FROM dim_major")
    print("\n写库完成，未加索引前：规范名 %d 个 / 总 %d 行" % cur.fetchone())
    conn.close()


if __name__ == "__main__":
    main()
