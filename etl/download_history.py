# -*- coding: utf-8 -*-
"""
补下载 2017-2021 年的原始数据。

数据集 choucsan/Gaokao-Compass-11M 在 2017-2021 年只覆盖部分省份，
所以逐年逐省探测，404 直接跳过，不当作错误。
落盘结构与 2022-2025 一致：hadoop/data/raw/<年>/<省拼音>/<文件>.csv
"""
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

BASE = "https://hf-mirror.com/datasets/choucsan/Gaokao-Compass-11M/resolve/main/data"
RAW = r"D:\workbuddy\hadoop\data\raw"
YEARS = [2017, 2018, 2019, 2020, 2021]
PROVINCES = [
    "beijing", "tianjin", "hebei", "shanxi", "neimenggu", "liaoning", "jilin",
    "heilongjiang", "shanghai", "jiangsu", "zhejiang", "anhui", "fujian", "jiangxi",
    "shandong", "henan", "hubei", "hunan", "guangdong", "guangxi", "hainan",
    "chongqing", "sichuan", "guizhou", "yunnan", "xizang", "shaanxi", "gansu",
    "qinghai", "ningxia", "xinjiang",
]
FILES = ["enrollment-plan.csv", "major-admission.csv", "school-admission.csv",
         "score-range.csv", "meta.json"]

SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "Mozilla/5.0 gaokao-etl"})


def fetch(year, prov, name):
    url = f"{BASE}/{year}/{prov}/{name}"
    dst = os.path.join(RAW, str(year), prov, name)
    if os.path.exists(dst) and os.path.getsize(dst) > 0:
        return ("skip", year, prov, name, os.path.getsize(dst))
    for attempt in range(3):
        try:
            r = SESSION.get(url, timeout=90, stream=True, allow_redirects=True)
            if r.status_code == 404:
                return ("miss", year, prov, name, 0)
            r.raise_for_status()
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            tmp = dst + ".part"
            size = 0
            with open(tmp, "wb") as f:
                for chunk in r.iter_content(1 << 16):
                    if chunk:
                        f.write(chunk)
                        size += len(chunk)
            os.replace(tmp, dst)
            return ("ok", year, prov, name, size)
        except Exception as e:
            if attempt == 2:
                return ("fail", year, prov, name, str(e)[:60])
            time.sleep(1 + attempt)


def main():
    tasks = [(y, p, f) for y in YEARS for p in PROVINCES for f in FILES]
    print(f"待探测 {len(tasks)} 个文件", flush=True)
    stat = {"ok": 0, "miss": 0, "skip": 0, "fail": 0}
    total_bytes = 0
    done = 0
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(fetch, *t) for t in tasks]
        for fu in as_completed(futures):
            kind, y, p, name, info = fu.result()
            stat[kind] += 1
            done += 1
            if kind == "ok":
                total_bytes += info
            if kind == "fail":
                print("失败", y, p, name, info, flush=True)
            if done % 100 == 0:
                print(f"进度 {done}/{len(tasks)}  ok={stat['ok']} miss={stat['miss']} "
                      f"skip={stat['skip']} fail={stat['fail']} "
                      f"累计 {total_bytes/1048576:.0f} MB", flush=True)

    print("完成", json.dumps(stat, ensure_ascii=False),
          f"{total_bytes/1048576:.1f} MB", flush=True)


if __name__ == "__main__":
    main()
