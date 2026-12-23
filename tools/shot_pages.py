# -*- coding: utf-8 -*-
"""页面巡检：逐页截图，顺带把控制台错误和关键文本打出来。"""
import os
import sys

from playwright.sync_api import sync_playwright

OUT = r"D:\workbuddy\database\docs"
URL = "http://localhost:8080/"

if not os.path.isdir(OUT):
    os.makedirs(OUT)


def main():
    errs = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1500, "height": 1000})
        pg.on("console", lambda m: errs.append(m.type + ": " + m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))

        pg.goto(URL, wait_until="load")
        pg.wait_for_timeout(4000)

        print("徽章:", " | ".join(pg.inner_text("#badges").split()))
        print("推荐:", pg.inner_text("#recoMeta").replace("\n", " "))
        print("冲稳保:", pg.inner_text("#cntChong"), pg.inner_text("#cntWen"), pg.inner_text("#cntBao"))
        print("卡片数:", pg.locator("#listChong .card").count(),
              pg.locator("#listWen .card").count(),
              pg.locator("#listBao .card").count())
        pg.screenshot(path=os.path.join(OUT, "p1_reco.png"), full_page=True)

        pg.click("button.nav-item[data-tab=map]")
        pg.wait_for_timeout(3200)
        print("地图:", pg.inner_text("#mapHint").replace("\n", " "))
        print("榜单行数:", pg.locator("#mapRankList .rank-row").count())
        pg.screenshot(path=os.path.join(OUT, "p2_map.png"), full_page=True)

        pg.click("button.nav-item[data-tab=schools]")
        pg.wait_for_timeout(2600)
        print("院校:", pg.inner_text("#scCount"))
        print("首行:", " / ".join(pg.inner_text("#scBody tr:first-child").split("\t"))[:120])
        pg.screenshot(path=os.path.join(OUT, "p3_schools.png"), full_page=True)

        # 点开第一所院校的详情
        pg.click("#scBody tr:first-child .link")
        pg.wait_for_timeout(2600)
        print("弹窗:", pg.inner_text("#mdName"), "|", pg.inner_text("#mdSub"))
        print("弹窗专业数:", pg.locator("#mdMajors tr").count())
        pg.screenshot(path=os.path.join(OUT, "p4_detail.png"))
        pg.click(".modal-close")
        pg.wait_for_timeout(600)

        pg.click("button.nav-item[data-tab=insight]")
        pg.wait_for_timeout(3200)
        print("洞察:", pg.inner_text("#insMeta").replace("\n", " "))
        print("KPI:", " ".join(pg.inner_text("#insKpis").split()))
        pg.screenshot(path=os.path.join(OUT, "p5_insight.png"), full_page=True)

        pg.click("button.nav-item[data-tab=sys]")
        pg.wait_for_timeout(2600)
        print("状态KPI:", " ".join(pg.inner_text("#sysKpis").split())[:160])
        print("表行数:", pg.locator("#sysTableBody tr").count())
        pg.screenshot(path=os.path.join(OUT, "p6_sys.png"), full_page=True)

        pg.click("button.nav-item[data-tab=ai]")
        pg.wait_for_timeout(1200)
        pg.fill("#aiRank", "20000")
        pg.fill("#aiQuestion", "想学计算机，省内为主，冲稳保怎么排")
        pg.click("#btnAsk")
        pg.wait_for_timeout(5000)
        print("AI:", pg.inner_text("#aiAnswer")[:120].replace("\n", " "))
        pg.screenshot(path=os.path.join(OUT, "p7_ai.png"), full_page=True)

        print("控制台错误:", errs[:6] if errs else "无")
        b.close()


if __name__ == "__main__":
    main()
