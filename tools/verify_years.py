# -*- coding: utf-8 -*-
"""用 Playwright 验证：切省后年份下拉跟着变，2017 年数据能出推荐和图表。"""
from playwright.sync_api import sync_playwright

OUT = r"D:\workbuddy\database\docs"


def main():
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1440, "height": 900})
        pg.goto("http://localhost:8080/", wait_until="load")
        pg.wait_for_timeout(3500)

        def years():
            return pg.eval_on_selector_all("#year option", "e => e.map(x => x.textContent)")

        def prov():
            return pg.eval_on_selector("#statProvince", "e => e.selectedOptions[0].textContent")

        pg.click("button.tab[data-tab='insight']")
        pg.wait_for_timeout(1000)
        print("默认:", prov(), years())

        for name in ("河南", "山东", "贵州"):
            pg.select_option("#statProvince", label=name)
            pg.wait_for_timeout(1500)
            print(name, years(), "|", pg.inner_text("#footMeta"))

        # 山东 2017：切到推荐页签选年份
        pg.select_option("#statProvince", label="山东")
        pg.wait_for_timeout(1200)
        pg.click("button.tab[data-tab='reco']")
        pg.wait_for_timeout(600)
        pg.select_option("#year", "2017")
        pg.wait_for_timeout(1500)
        print("山东2017 科类:", pg.eval_on_selector_all("#subject option", "e => e.map(x => x.textContent)"))
        pg.fill("#rankNo", "20000")
        pg.click("#btnReco")
        pg.wait_for_timeout(2000)
        print("山东2017 位次模式:", pg.inner_text("#queryMeta").replace("\n", " "))
        pg.click("#modeSwitch button[data-mode='score']")
        pg.wait_for_timeout(400)
        pg.fill("#score", "520")
        pg.click("#btnReco")
        pg.wait_for_timeout(2500)
        print("山东2017 分数模式:", pg.inner_text("#queryMeta").replace("\n", " "))
        print("  冲/稳/保:", pg.inner_text("#cntChong"), pg.inner_text("#cntWen"), pg.inner_text("#cntBao"))
        print("  首卡:", pg.inner_text("#listChong .card").split("\n")[:4])
        pg.screenshot(path=OUT + r"\shot_reco_2017.png", full_page=True)

        pg.click("button.tab[data-tab='insight']")
        pg.wait_for_timeout(2500)
        print("山东2017 口径:", pg.inner_text("#footMeta"))
        print("  KPI:", " ".join(pg.inner_text("#kpis").split("\n")))
        pg.screenshot(path=OUT + r"\shot_insight_2017.png", full_page=True)

        b.close()


if __name__ == "__main__":
    main()
