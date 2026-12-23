# -*- coding: utf-8 -*-
"""只补拍详情弹窗和对比弹窗，用来核对折线一年一条、图例不挤。"""
import os

from playwright.sync_api import sync_playwright

OUT = r"D:\workbuddy\database\docs"
URL = "http://localhost:8080/"


def main():
    errs = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1500, "height": 1000})
        pg.on("console", lambda m: errs.append(m.type + ": " + m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))

        pg.goto(URL, wait_until="load")
        pg.wait_for_timeout(3500)
        pg.click("button.nav-item[data-tab=schools]")
        pg.wait_for_timeout(2500)

        pg.click("#scBody tr:first-child .link")
        pg.wait_for_timeout(2500)
        print("详情:", pg.inner_text("#mdName"), "|", pg.inner_text("#mdSub"))
        pg.screenshot(path=os.path.join(OUT, "p4_detail.png"))
        pg.click(".modal-close")
        pg.wait_for_timeout(700)

        boxes = pg.locator("#scBody input[type=checkbox]")
        print("可选行:", boxes.count())
        for i in range(3):
            boxes.nth(i).check()
        pg.wait_for_timeout(400)
        pg.click("#btnCompare")
        pg.wait_for_timeout(2600)
        print("对比口径:", pg.inner_text("#cmpSub"))
        print("对比列数:", pg.locator("#cmpTable thead th").count())
        pg.screenshot(path=os.path.join(OUT, "p8_compare.png"))
        pg.click("#cmpModal .modal-close")
        pg.wait_for_timeout(500)

        print("控制台错误:", errs[:6] if errs else "无")
        b.close()


if __name__ == "__main__":
    main()
