# -*- coding: utf-8 -*-
"""
把 raw 里已有、但 ODS 分区缺失的年份/省份补成 data.tsv。

背景：Hive ODS 分区是上一轮全量生成的，之后又补下了 2017-2021 的原始数据，
中间还有几个省份个别年份当初没跑到。这里只做格式转换，不做清洗，
字段与 ODS 现有分区完全一致（同一套表头、制表符分隔、无引号）。
"""
import csv
import os
import sys

RAW = r"D:\workbuddy\hadoop\data\raw"
HIVE = r"D:\workbuddy\hadoop\data\hive"

TABLES = {
    "major_admission": "major-admission.csv",
    "enrollment_plan": "enrollment-plan.csv",
    "school_admission": "school-admission.csv",
    "score_range": "score-range.csv",
}

HEADER = {
    "major_admission": ["province", "year", "category", "batch", "university_code",
                        "university_name", "major_group", "major_code", "major_name",
                        "major_note", "subject_req", "min_score", "min_rank", "max_score",
                        "avg_score", "admit_count", "school_province", "school_nature",
                        "is_985", "is_211"],
    "enrollment_plan": ["province", "year", "category", "batch", "university_code",
                        "university_name", "major_group", "major_code", "major_name",
                        "major_note", "subject_req", "plan_count", "tuition",
                        "school_province", "school_nature", "is_985", "is_211"],
    "school_admission": ["province", "year", "category", "batch", "university_code",
                         "university_name", "min_score", "min_rank", "max_score",
                         "avg_score", "admit_count", "school_province",
                         "school_nature", "is_985", "is_211"],
    "score_range": ["province", "year", "category", "score", "segment_count",
                    "cumulative_count"],
}


def clean(v):
    if v is None:
        return ""
    v = v.replace("\ufeff", "").strip()
    return v.replace("\t", " ").replace("\r", " ").replace("\n", " ")


def convert(table, year, prov, src, dst):
    out_rows = []
    header = HEADER[table]
    with open(src, encoding="utf-8-sig", newline="") as fh:
        rd = csv.DictReader(fh)
        cols = [clean(c) for c in (rd.fieldnames or [])]
        if not cols:
            return 0
        missing = [c for c in header if c not in cols]
        if missing:
            # 上游不同年份的 CSV 列不齐（有的没有 is_985、有的没有 max_score），
            # 缺的列留空即可，下游清洗只取自己用得到的字段。
            print("  %s/%s/%s 缺列按空值处理：%s" % (table, year, prov, ",".join(missing)), flush=True)
        for row in rd:
            vals = [clean(row.get(c)) for c in header]
            if not any(vals):
                continue
            out_rows.append(vals)

    if not out_rows:
        return 0

    # 有的年份/省份上游只给了个空壳：整表没有校名，或者一分一段的分数列全空。
    # 这类分区灌进去也只会被清洗逻辑整批丢掉，直接不写，免得反复重跑。
    key = "score" if table == "score_range" else "university_name"
    k = header.index(key)
    got = sum(1 for r in out_rows if r[k] and r[k] not in ("<NA>", "nan"))
    if got < len(out_rows) * 0.5:
        print("  跳过 %s/%s/%s：%s 有效值仅 %d/%d，属上游空壳文件"
              % (table, year, prov, key, got, len(out_rows)), flush=True)
        return 0
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp = dst + ".part"
    with open(tmp, "w", encoding="utf-8", newline="") as fh:
        wr = csv.writer(fh, delimiter="\t", quoting=csv.QUOTE_MINIMAL, lineterminator="\n")
        wr.writerow(header)
        wr.writerows(out_rows)
    os.replace(tmp, dst)
    return len(out_rows)


def main():
    total = 0
    filled = 0
    for table, csv_name in TABLES.items():
        for year in sorted(os.listdir(RAW)):
            yd = os.path.join(RAW, year)
            if not os.path.isdir(yd):
                continue
            for prov in sorted(os.listdir(yd)):
                src = os.path.join(yd, prov, csv_name)
                if not os.path.isfile(src) or os.path.getsize(src) < 200:
                    continue
                dst = os.path.join(HIVE, table, "dt_year=" + year,
                                   "dt_province=" + prov, "data.tsv")
                if os.path.isfile(dst) and os.path.getsize(dst) > 200:
                    continue
                n = convert(table, year, prov, src, dst)
                if n:
                    filled += 1
                    total += n
                    print("  补 %-16s %s %-12s %6d 行" % (table, year, prov, n), flush=True)
    print("补齐 %d 个分区，共 %d 行" % (filled, total), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
