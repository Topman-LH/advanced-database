# -*- coding: utf-8 -*-
"""AI 加分项前端端到端：三模式切换 / RAG / NL2SQL / 方案讲评（Playwright 真实点击）"""
import os, sys, time
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8080"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
os.makedirs(OUT, exist_ok=True)
lines = []
def log(s=""):
    print(s)
    lines.append(str(s))

def wait_text(page, sel, min_len=10, timeout=20000):
    page.wait_for_function(
        "(a) => { var el = document.querySelector(a.sel); return el && el.innerText.trim().length >= a.n; }",
        arg={"sel": sel, "n": min_len}, timeout=timeout)

def main():
    errors, console_errors = [], []
    fails = []
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True)
        ctx = b.new_context(viewport={"width": 1440, "height": 960})
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.goto(BASE, wait_until="networkidle")
        page.wait_for_timeout(600)
        page.evaluate("localStorage.clear()")
        page.reload(wait_until="networkidle")
        page.wait_for_timeout(600)

        # ---------- AI 页签 ----------
        page.click('.nav-item[data-tab="ai"]')
        page.wait_for_timeout(400)
        modes = page.locator("#aiModes .ai-mode").all_inner_texts()
        log("AI 模式按钮: %s" % " | ".join(x.strip() for x in modes))
        log("默认显示顾问咨询: %s" % page.is_visible("#aiPaneConsult"))

        # RAG
        page.click('#aiModes .ai-mode[data-ai-mode="rag"]')
        page.wait_for_timeout(250)
        log("切到 RAG，RAG 面板可见: %s，顾问面板隐藏: %s" % (page.is_visible("#aiPaneRag"), not page.is_visible("#aiPaneConsult")))
        page.click('#aiPaneRag [data-rag-sample="冲稳保三档各放几个合适"]')
        wait_text(page, "#ragAnswer", 30)
        page.wait_for_timeout(500)
        rag_meta = page.inner_text("#ragMeta")
        rag_ans = page.inner_text("#ragAnswer")
        src_n = page.locator("#ragSources .src-item").count()
        log("RAG 元信息: " + rag_meta)
        log("RAG 回答首行: " + rag_ans.split("\n")[0][:90])
        log("RAG 召回片段数: %d；首条: %s" % (src_n, page.locator("#ragSources .src-item").first.inner_text().replace("\n", " ")[:100]))
        if src_n != 4 or "知识库摘录" not in rag_meta:
            fails.append("rag-ui")
        page.screenshot(path=os.path.join(OUT, "ai_ui_1_rag.png"))

        # NL2SQL
        page.click('#aiModes .ai-mode[data-ai-mode="nl2sql"]')
        page.wait_for_timeout(250)
        log("切到 NL2SQL，面板可见: %s" % page.is_visible("#aiPaneNl2sql"))
        page.click('#aiPaneNl2sql [data-nl-sample="2025年录取人数最多的专业前5"]')
        wait_text(page, "#nl2sqlAnswer", 5)
        page.wait_for_function("() => document.querySelectorAll('#nl2sqlTableWrap tbody tr').length > 0", timeout=20000)
        page.wait_for_timeout(700)
        nl_meta = page.inner_text("#nl2sqlMeta")
        nl_sql = page.inner_text("#nl2sqlSql")
        rows = page.locator("#nl2sqlTableWrap tbody tr").count()
        has_chart = page.evaluate("() => { var el = document.getElementById('nl2sqlChart'); return el.style.display !== 'none' && el.querySelector('canvas') != null; }")
        log("NL2SQL 元信息: " + nl_meta)
        log("NL2SQL SQL: " + nl_sql.replace("\n", " ")[:180])
        log("NL2SQL 表格行数: %d，图表已渲染: %s，首行: %s" % (rows, has_chart, page.locator("#nl2sqlTableWrap tbody tr").first.inner_text()))
        if rows != 5 or not has_chart:
            fails.append("nl2sql-ui")
        page.screenshot(path=os.path.join(OUT, "ai_ui_2_nl2sql.png"), full_page=True)

        # 趋势查询（line）
        page.click('#aiPaneNl2sql [data-nl-sample="各年份录取记录数的趋势"]')
        page.wait_for_function("() => document.querySelectorAll('#nl2sqlTableWrap tbody tr').length === 9", timeout=20000)
        page.wait_for_timeout(700)
        log("趋势查询: %s，行数 %d" % (page.inner_text("#nl2sqlMeta"), page.locator("#nl2sqlTableWrap tbody tr").count()))
        page.screenshot(path=os.path.join(OUT, "ai_ui_2b_trend.png"), full_page=True)

        # ---------- 方案讲评 ----------
        page.click('.nav-item[data-tab="plans"]')
        page.wait_for_timeout(400)
        if page.is_visible("#planLoginPanel"):
            page.fill("#loginUser", "student")
            page.fill("#loginPass", "Student@123")
            page.click("#btnLogin")
            page.wait_for_selector("#planApp", state="visible", timeout=8000)
            page.wait_for_timeout(1200)
        log("方案页登录态: %s" % page.inner_text("#whoami"))
        page.locator('#planBody button[data-plan-open]').first.click()
        page.wait_for_selector("#planDetailPanel", state="visible", timeout=8000)
        page.wait_for_timeout(600)
        log("打开方案: " + page.inner_text("#detailTitle"))
        page.click("#btnAiReview")
        wait_text(page, "#planReviewBody", 20)
        page.wait_for_timeout(500)
        rv_meta = page.inner_text("#planReviewMeta")
        rv_body = page.inner_text("#planReviewBody")
        log("讲评元信息: " + rv_meta)
        log("讲评内容: " + rv_body.replace("\n", " ")[:260])
        if "结构统计" not in rv_body or "讲评" not in rv_body:
            fails.append("review-ui")
        page.screenshot(path=os.path.join(OUT, "ai_ui_3_review.png"), full_page=False)

        ctx.close(); b.close()

    log("")
    log("JS 异常: %d，控制台 error: %d%s" % (len(errors), len(console_errors), (" -> " + str(errors[:2] + console_errors[:2])) if (errors or console_errors) else ""))
    log("结果: %s" % ("全部通过" if not fails and not errors and not console_errors else "失败 " + ",".join(fails)))
    with open(os.path.join(OUT, "ai_ui.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return 0 if (not fails and not errors and not console_errors) else 1

if __name__ == "__main__":
    sys.exit(main())
