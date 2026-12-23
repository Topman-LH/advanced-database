# -*- coding: utf-8 -*-
"""自动巡检：接口边界 + 页面交互 + 窄屏溢出 + 控制台报错。

每一步单独 try，出错只记一条，不中断整轮。
"""
import json
import urllib.request

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8080"
BAD_WORDS = ["NaN", "undefined", "[object", "Infinity"]
T = 6000  # 单步超时
issues = []


def note(kind, msg):
    issues.append((kind, msg))
    print("  !! [%s] %s" % (kind, msg))


def http(path, timeout=30):
    try:
        with urllib.request.urlopen(BASE + path, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except Exception as e:
        return None, str(e)


def api_checks():
    cases = [
        ("/api/schools?page=1&size=5", "院校列表"),
        ("/api/schools?page=1&size=20&schoolType=%E5%8C%BB%E7%A7%91", "按类型"),
        ("/api/schools?page=1&size=20&nature=%E5%85%AC%E5%8A%9E", "按性质"),
        ("/api/schools?page=1&size=20&level=%E4%B8%93%E7%A7%91", "按层次"),
        ("/api/schools?page=1&size=20&is985=1", "只看985"),
        ("/api/schools?page=1&size=20&isDyl=1", "只看双一流"),
        ("/api/schools?page=999&size=20", "越界页"),
        ("/api/schools?page=1&size=20&sort=name", "按名称排序"),
        ("/api/schools/999999", "不存在院校"),
        ("/api/schools/map", "全国地图"),
        ("/api/schools/options", "筛选项"),
        ("/api/schools/badges", "徽章"),
        ("/api/reco?provinceId=24&year=2025&subjectId=1&rankNo=20000&perTier=12", "位次推荐"),
        ("/api/reco?provinceId=24&year=2025&subjectId=1&rankNo=1&perTier=12", "位次=1"),
        ("/api/reco?provinceId=24&year=2025&subjectId=1&rankNo=900000&perTier=12", "位次=90万"),
        ("/api/reco?provinceId=24&year=2025&subjectId=1&score=680&perTier=12", "分数推荐"),
        ("/api/reco?provinceId=1&year=2025&subjectId=1&rankNo=20000&perTier=12", "跨省推荐"),
        ("/api/stats?provinceId=24&year=2025&subjectId=1", "洞察"),
        ("/api/sys/tables", "表规模"),
    ]
    for path, name in cases:
        code, body = http(path)
        if code != 200 or not isinstance(body, dict):
            note("接口", "%s 异常：%s" % (name, str(body)[:100]))
            continue
        if body.get("code") not in (0, 200):
            note("接口", "%s 业务码 %s：%s" % (name, body.get("code"), body.get("message")))
        blob = json.dumps(body, ensure_ascii=False)
        for w in BAD_WORDS:
            if w in blob:
                note("接口", "%s 响应含 %s" % (name, w))
                break
        cost = body.get("costMs")
        if isinstance(cost, int) and cost > 1500:
            note("性能", "%s 耗时 %d ms" % (name, cost))
        print("  %-10s %s %sms" % (name, code, cost))

    code, body = http("/api/schools/131?provinceId=24&year=2025&subjectId=1")
    if code == 200:
        d = body.get("data") or {}
        if not d.get("school"):
            note("接口", "院校详情缺 school")
        tr = d.get("trend") or []
        years = [t.get("year") for t in tr]
        if len(years) != len(set(years)):
            note("接口", "趋势年份重复 %s" % years)
        if not d.get("majors"):
            note("接口", "上海交大没有分专业记录")


def run_step(pg, name, fn):
    try:
        fn()
        print("  OK %s" % name)
    except Exception as e:
        note("页面", "%s 失败：%s" % (name, str(e).split("\n")[0][:120]))


def page_checks():
    errs = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1500, "height": 1000})
        pg.set_default_timeout(T)
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))
        pg.goto(BASE + "/", wait_until="load")
        pg.wait_for_timeout(3500)

        def dash_cards():
            for tid in ("listChong", "listWen", "listBao"):
                n = pg.inner_text("#" + tid).count("—")
                if n:
                    note("页面", "%s 有 %d 处缺值破折号" % (tid, n))

        def score_mode():
            pg.select_option("#recoMode", "score")
            pg.fill("#recoValue", "600")
            pg.click("#btnReco")
            pg.wait_for_timeout(2500)
            hint = pg.inner_text("#recoHint")
            print("     分数模式:", hint[:60])
            if "失败" in hint:
                note("页面", "分数模式推荐失败")

        def empty_input():
            pg.fill("#recoValue", "")
            pg.click("#btnReco")
            pg.wait_for_timeout(800)
            if "先填" not in pg.inner_text("#recoHint"):
                note("页面", "空输入没有提示")

        run_step(pg, "三档卡片无缺值", dash_cards)
        run_step(pg, "分数模式", score_mode)
        run_step(pg, "空输入提示", empty_input)

        def back_to_rank():
            pg.select_option("#recoMode", "rank")
            pg.fill("#recoValue", "20000")
            pg.click("#btnReco")
            pg.wait_for_timeout(2000)

        run_step(pg, "回到位次模式", back_to_rank)

        def go_schools():
            pg.click("button.nav-item[data-tab=schools]")
            pg.wait_for_timeout(2200)
            print("     院校总数:", pg.inner_text("#scCount"))

        run_step(pg, "进入院校页", go_schools)

        def filters():
            for sel, label in (("#scType", "类型"), ("#scNature", "性质"),
                               ("#scLevel", "层次"), ("#scTag", "标签")):
                opts = pg.eval_on_selector_all(
                    sel + " option", "els => els.map(e => e.value).filter(Boolean)")
                for v in opts[:2]:
                    pg.select_option(sel, v)
                    pg.wait_for_timeout(1400)
                    txt = pg.inner_text("#scBody")
                    rows = pg.locator("#scBody tr").count()
                    d = txt.count("—")
                    print("     %s=%-6s 行数=%-3s 破折号=%s" % (label, v[:6], rows, d))
                    if d:
                        note("页面", "%s=%s 表格有 %d 处破折号" % (label, v, d))
                    if rows == 0:
                        note("页面", "%s=%s 筛出 0 行" % (label, v))
                    pg.select_option(sel, "")
                    pg.wait_for_timeout(700)

        run_step(pg, "逐个筛选", filters)

        def pager():
            btns = pg.locator("#scPager button[data-page]:not([disabled])")
            if btns.count() > 2:
                # 上一页也带 data-page（值为当前页-1），必须按页码取值点
                pg.click('#scPager button[data-page="2"]')
                pg.wait_for_timeout(1800)
                if "第 2 /" not in pg.inner_text("#scPager"):
                    note("页面", "翻页到第 2 页失败")
                print("     分页:", pg.inner_text("#scPager").replace("\n", " ")[:60])

        run_step(pg, "翻页", pager)

        def compare_limit():
            boxes = pg.locator("#scBody input[type=checkbox]")
            print("     复选框可用:", boxes.count())
            for i in range(min(6, boxes.count())):
                try:
                    boxes.nth(i).check(timeout=3000)
                except Exception:
                    pass
            pg.wait_for_timeout(400)
            label = pg.inner_text("#btnCompare")
            print("     勾 6 行后按钮:", label)
            if "6" in label:
                note("页面", "对比上限 4 未生效")
            if not pg.is_disabled("#btnCompare"):
                pg.click("#btnCompare")
                pg.wait_for_timeout(2200)
                if not pg.is_visible("#cmpModal.is-on"):
                    note("页面", "对比弹窗没打开")
                else:
                    print("     对比:", pg.inner_text("#cmpSub"))
                pg.click("#cmpModal .modal-close")
                pg.wait_for_timeout(500)

        run_step(pg, "对比上限", compare_limit)

        def map_toggle():
            pg.click("button.nav-item[data-tab=map]")
            pg.wait_for_timeout(3200)
            before = pg.inner_text("#mapHint")
            pg.check("#mapOnlyDyl")
            pg.wait_for_timeout(2600)
            after = pg.inner_text("#mapHint")
            print("     地图:", before[:26], "->", after[:26])
            if before == after:
                note("页面", "只看双一流没刷新地图")

        run_step(pg, "地图筛选", map_toggle)

        def insight():
            pg.click("button.nav-item[data-tab=insight]")
            pg.wait_for_timeout(3000)
            if "—" in pg.inner_text("#insKpis"):
                note("页面", "洞察 KPI 有破折号")

        run_step(pg, "洞察页", insight)

        def ai_empty():
            pg.click("button.nav-item[data-tab=ai]")
            pg.wait_for_timeout(1200)
            pg.fill("#aiQuestion", "")
            pg.click("#btnAsk")
            pg.wait_for_timeout(1500)
            ans = pg.inner_text("#aiAnswer").strip()
            if not ans or ans == "—":
                note("页面", "AI 空提问无提示")

        run_step(pg, "AI 空提问", ai_empty)

        def narrow():
            pg.set_viewport_size({"width": 1280, "height": 900})
            pg.click("button.nav-item[data-tab=schools]")
            pg.wait_for_timeout(2400)
            ow = pg.evaluate("() => document.documentElement.scrollWidth")
            vw = pg.evaluate("() => window.innerWidth")
            print("     1280 屏: scrollWidth=%s innerWidth=%s" % (ow, vw))
            if ow > vw + 2:
                note("视觉", "1280 宽横向溢出 %s>%s" % (ow, vw))
            pg.screenshot(path=r"D:\workbuddy\database\docs\_narrow.png")

        run_step(pg, "窄屏检查", narrow)

        for e in errs[:8]:
            note("控制台", e)
        b.close()


if __name__ == "__main__":
    print("== 接口 ==")
    api_checks()
    print("== 页面 ==")
    page_checks()
    print("\n== 汇总 ==")
    print("  无问题" if not issues else "  %d 条问题" % len(issues))
