# -*- coding: utf-8 -*-
"""
把 hadoop 项目清洗后的 Hive ODS 分区 TSV 转成可加载的 staging 数据。

输出到 database/data/staging/ 下，制表符分隔，字段内不含 tab 与换行。
维度 ID 在这里一次性分配，事实表直接写外键 ID，MySQL 侧只需 LOAD DATA。
全量流式写出，不把整表读进内存。
"""
import csv
import glob
import os
import re

SRC = r"D:\workbuddy\hadoop\data\hive"
OUT = r"D:\workbuddy\database\data\staging"

PROVINCE_PINYIN = [
    ("北京", "beijing"), ("天津", "tianjin"), ("河北", "hebei"), ("山西", "shanxi"),
    ("内蒙古", "neimenggu"), ("辽宁", "liaoning"), ("吉林", "jilin"),
    ("黑龙江", "heilongjiang"), ("上海", "shanghai"), ("江苏", "jiangsu"),
    ("浙江", "zhejiang"), ("安徽", "anhui"), ("福建", "fujian"), ("江西", "jiangxi"),
    ("山东", "shandong"), ("河南", "henan"), ("湖北", "hubei"), ("湖南", "hunan"),
    ("广东", "guangdong"), ("广西", "guangxi"), ("海南", "hainan"),
    ("重庆", "chongqing"), ("四川", "sichuan"), ("贵州", "guizhou"),
    ("云南", "yunnan"), ("西藏", "xizang"), ("陕西", "shaanxi"), ("甘肃", "gansu"),
    ("青海", "qinghai"), ("宁夏", "ningxia"), ("新疆", "xinjiang"),
    ("香港", "xianggang"), ("澳门", "aomen"), ("台湾", "taiwan"),
]
CN2ID = {cn: i + 1 for i, (cn, _) in enumerate(PROVINCE_PINYIN)}

SUBJECTS = [
    (1, "物理类", "physics", "science"),
    (2, "历史类", "history", "arts"),
    (3, "艺术类（文）", "art_arts", "arts"),
    (4, "艺术类（理）", "art_sci", "science"),
    (5, "体育类（文）", "sport_arts", "arts"),
    (6, "体育类（理）", "sport_sci", "science"),
    (7, "综合改革", "comprehensive", "mixed"),
]

RE_PEOPLE = re.compile(r"(\d{1,5})\s*人\s*[\(（]")
RE_TUITION = re.compile(r"(\d{3,6})\s*元\s*/\s*年")
RE_OPEN = re.compile(r"[\(（]")


def nullify(vals):
    """空字符串统一成 MySQL 的 \\N，避免数值列被当成 0。"""
    out = []
    for v in vals:
        if v is None or v == "":
            out.append("\\N")
        else:
            out.append(v)
    return out


FULL2HALF = str.maketrans({"（": "(", "）": ")", "，": ",", "；": ";", "：": ":", "　": " "})


def canon(s, limit):
    """统一全角标点（MySQL 排序规则会把全半角视为相同，不归一必然撞唯一键），并截断。"""
    s = norm_text(s).translate(FULL2HALF)
    return s[:limit].strip()


def norm_text(s):
    if not s:
        return ""
    s = s.replace("\t", " ").replace("\n", " ").replace("\r", " ")
    s = s.replace('"', "").replace("\u3000", " ")
    return s.strip()


def parse_major(raw, note):
    raw = norm_text(raw)
    note = norm_text(note)
    count, tuition = "", ""
    if not raw:
        return "", count, tuition
    m = RE_PEOPLE.search(raw)
    if m:
        count = m.group(1)
        t = RE_TUITION.search(raw[m.start():])
        if t:
            tuition = t.group(1)
        return raw[: m.start()].strip(), count, tuition
    m = RE_OPEN.search(raw)
    if m:
        t = RE_TUITION.search(raw[m.start():]) or RE_TUITION.search(note)
        if t:
            tuition = t.group(1)
        return raw[: m.start()].strip(), count, tuition
    t = RE_TUITION.search(note)
    if t:
        tuition = t.group(1)
    return raw, count, tuition


def norm_subject(cat):
    s = norm_text(cat)
    if s in ("", "<NA>", "None", "nan"):
        return 7
    if "艺术" in s:
        return 4 if ("理" in s or "物理" in s) else 3
    if "体育" in s:
        return 6 if ("理" in s or "物理" in s) else 5
    if "物理" in s or "理科" in s or s == "理":
        return 1
    if "历史" in s or "文科" in s or s == "文":
        return 2
    return 7


def province_id(name, cache):
    key = norm_text(name)
    if not key:
        return 0
    if key in cache:
        return cache[key]
    short = re.sub(r"(省|市|自治区|特别行政区)$", "", key)
    pid = CN2ID.get(key) or CN2ID.get(short) or 0
    if not pid:
        for cn, _ in PROVINCE_PINYIN:
            if short.startswith(cn):
                pid = CN2ID[cn]
                break
    cache[key] = pid
    return pid


def iter_table(table):
    pattern = os.path.join(SRC, table, "dt_year=*", "dt_province=*", "data.tsv")
    for path in sorted(glob.glob(pattern)):
        m = re.search(r"dt_year=(\d+)", path)
        year = int(m.group(1)) if m else 0
        with open(path, encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh, delimiter="\t"):
                row["_year"] = year
                yield row


def main():
    os.makedirs(OUT, exist_ok=True)
    pcache = {}

    print("[1/3] 第一遍扫维表（全量）...", flush=True)
    schools, majors, batches = {}, {}, {}
    total = 0
    for table in ("major_admission", "enrollment_plan", "school_admission"):
        for r in iter_table(table):
            total += 1
            name = canon(r.get("university_name"), 100)
            if name and name not in schools:
                schools[name] = (
                    province_id(r.get("school_province"), pcache),
                    norm_text(r.get("school_province")),
                    norm_text(r.get("school_nature")),
                    "1" if norm_text(r.get("is_985")) == "1" else "0",
                    "1" if norm_text(r.get("is_211")) == "1" else "0",
                )
            b = canon(r.get("batch"), 30)
            if b and b not in batches:
                batches[b] = len(batches) + 1
            mj, _, _ = parse_major(r.get("major_name"), r.get("major_note"))
            mj = canon(mj, 100) if mj else ""
            if mj and mj not in majors:
                majors[mj] = 1
    school_id = {n: i + 1 for i, n in enumerate(sorted(schools))}
    major_id = {n: i + 1 for i, n in enumerate(sorted(majors))}
    print("    共扫 %d 行；院校 %d，专业 %d，批次 %d"
          % (total, len(schools), len(majors), len(batches)), flush=True)

    print("[2/3] 写维度文件 ...", flush=True)

    def write_rows(name, header, rows):
        path = os.path.join(OUT, name)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            wr = csv.writer(fh, delimiter="\t", quoting=csv.QUOTE_MINIMAL)
            wr.writerow(header)
            wr.writerows(nullify(r) for r in rows)
        print("    %-30s %8d 行" % (name, len(rows) if isinstance(rows, list) else -1), flush=True)

    write_rows("dim_province.tsv", ["id", "province_name", "province_code", "region"],
               [(i + 1, cn, py, "") for i, (cn, py) in enumerate(PROVINCE_PINYIN)])
    write_rows("dim_subject.tsv", ["id", "subject_name", "subject_code", "category"], SUBJECTS)
    write_rows("dim_batch.tsv", ["id", "batch_name", "batch_code", "level"],
               [(i, n, "B%03d" % i, "") for n, i in sorted(batches.items(), key=lambda x: x[1])])
    write_rows("dim_school.tsv", ["id", "school_name", "province_id", "city", "nature", "is_985", "is_211"],
               [(school_id[n], n, v[0] or "", v[1], v[2], v[3], v[4]) for n, v in sorted(schools.items())])
    write_rows("dim_major.tsv", ["id", "major_name", "category", "discipline", "duration"],
               [(major_id[n], n, "", "", 4) for n in sorted(majors)])

    print("[3/3] 流式写事实文件 ...", flush=True)

    def dump(table, out_name, header, build):
        path = os.path.join(OUT, out_name)
        n = skipped = 0
        with open(path, "w", encoding="utf-8", newline="") as fh:
            wr = csv.writer(fh, delimiter="\t", quoting=csv.QUOTE_MINIMAL)
            wr.writerow(["id"] + header)
            for r in iter_table(table):
                rec = build(r)
                if rec is None:
                    skipped += 1
                    continue
                n += 1
                wr.writerow([n] + nullify(rec))
            fh.flush()
        print("    %-30s 写入 %8d 行，跳过 %d 行" % (out_name, n, skipped), flush=True)

    def b_major(r):
        ms, mr = norm_text(r.get("min_score")), norm_text(r.get("min_rank"))
        if ms in ("", "<NA>") and mr in ("", "<NA>"):
            return None
        mj, cnt_, tui = parse_major(r.get("major_name"), r.get("major_note"))
        mj = canon(mj, 100) if mj else ""
        sid = school_id.get(canon(r.get("university_name"), 100))
        if not mj or not sid or not province_id(r.get("province"), pcache):
            return None
        return [
            r["_year"], province_id(r.get("province"), pcache), norm_subject(r.get("category")),
            batches.get(canon(r.get("batch"), 30), 0), sid, major_id.get(mj, 0),
            norm_text(r.get("major_group")), norm_text(r.get("min_score")),
            norm_text(r.get("min_rank")), norm_text(r.get("avg_score")),
            norm_text(r.get("admit_count")), tui or norm_text(r.get("tuition")),
        ]

    def b_plan(r):
        mj, cnt_, tui = parse_major(r.get("major_name"), r.get("major_note"))
        mj = canon(mj, 100) if mj else ""
        sid = school_id.get(canon(r.get("university_name"), 100))
        if not mj or not sid or not province_id(r.get("province"), pcache):
            return None
        return [
            r["_year"], province_id(r.get("province"), pcache), norm_subject(r.get("category")),
            batches.get(canon(r.get("batch"), 30), 0), sid, major_id.get(mj, 0),
            norm_text(r.get("major_group")), cnt_ or norm_text(r.get("plan_count")) or 0,
            tui or norm_text(r.get("tuition")),
        ]

    def b_school(r):
        ms, mr = norm_text(r.get("min_score")), norm_text(r.get("min_rank"))
        if ms in ("", "<NA>") and mr in ("", "<NA>"):
            return None
        sid = school_id.get(canon(r.get("university_name"), 100))
        if not sid or not province_id(r.get("province"), pcache):
            return None
        return [
            r["_year"], province_id(r.get("province"), pcache), norm_subject(r.get("category")),
            batches.get(canon(r.get("batch"), 30), 0), sid,
            norm_text(r.get("min_score")), norm_text(r.get("min_rank")),
            norm_text(r.get("admit_count")),
        ]

    dump("major_admission", "fact_major_admission.tsv",
         ["dt_year", "province_id", "subject_id", "batch_id", "school_id", "major_id",
          "major_group", "min_score", "min_rank", "avg_score", "admit_count", "tuition"], b_major)
    dump("enrollment_plan", "fact_enrollment_plan.tsv",
         ["dt_year", "province_id", "subject_id", "batch_id", "school_id", "major_id",
          "major_group", "plan_count", "tuition"], b_plan)
    dump("school_admission", "fact_school_admission.tsv",
         ["dt_year", "province_id", "subject_id", "batch_id", "school_id",
          "min_score", "min_rank", "admit_count"], b_school)

    # 一分一段
    path = os.path.join(OUT, "dim_score_rank.tsv")
    n = 0
    with open(path, "w", encoding="utf-8", newline="") as fh:
        wr = csv.writer(fh, delimiter="\t", quoting=csv.QUOTE_MINIMAL)
        wr.writerow(["id", "province_id", "dt_year", "subject_id", "score", "rank_no", "same_score_count"])
        for r in iter_table("score_range"):
            sc, cum = norm_text(r.get("score")), norm_text(r.get("cumulative_count"))
            if not sc or not cum or "<NA>" in (sc, cum):
                continue
            try:
                n += 1
                wr.writerow(nullify([n, province_id(r.get("province"), pcache), r["_year"],
                                     norm_subject(r.get("category")), int(float(sc)), int(float(cum)),
                                     int(float(norm_text(r.get("segment_count")) or 0))]))
            except ValueError:
                n -= 1
    print("    %-30s 写入 %8d 行" % ("dim_score_rank.tsv", n), flush=True)
    print("完成。", flush=True)


if __name__ == "__main__":
    main()
