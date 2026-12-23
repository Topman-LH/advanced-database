# -*- coding: utf-8 -*-
"""我的方案页签端到端检查（Playwright，真实点击）"""
import os, sys, time, json
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8080"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
os.makedirs(OUT, exist_ok=True)

lines = []
def log(s=""):
    print(s)
    lines.append(str(s))

def main():
    errors = []
    console_errors = []
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True)
        ctx = b.new_context(viewport={"width": 1400, "height": 900})
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)

        page.goto(BASE, wait_until="networkidle")
        page.wait_for_timeout(800)
        page.evaluate("localStorage.clear()")
        page.reload(wait_until="networkidle")
        page.wait_for_timeout(600)

        # 进入我的方案
        page.click('.nav-item[data-tab="plans"]')
        page.wait_for_timeout(400)
        log("登录面板可见: %s" % page.is_visible("#planLoginPanel"))

        # 考生登录
        page.fill("#loginUser", "student")
        page.fill("#loginPass", "Student@123")
        page.click("#btnLogin")
        page.wait_for_selector("#planApp", state="visible", timeout=8000)
        page.wait_for_timeout(1200)
        log("登录成功: " + page.inner_text("#whoami") + " | 角色: " + page.inner_text("#roleTag"))
        log("档案提示: " + page.inner_text("#profileHint"))
        page.screenshot(path=os.path.join(OUT, "ui_plan_1_logged_in.png"), full_page=False)

        # 生成方案
        page.click("#btnGenPlan")
        page.wait_for_selector("#planDetailPanel", state="visible", timeout=15000)
        page.wait_for_timeout(800)
        title = page.inner_text("#detailTitle")
        rows = page.locator("#detailBody tr").count()
        hint = page.inner_text("#profileHint")
        log("生成后提示: " + hint)
        log("明细标题: " + title + " | 明细行数: %d" % rows)
        page.screenshot(path=os.path.join(OUT, "ui_plan_2_generated.png"), full_page=True)

        # 调整：删除最后一条再保存
        before_rows = rows
        page.locator("#detailBody button[data-item-del]").last.click()
        page.wait_for_timeout(200)
        page.click("#btnSaveItems")
        page.wait_for_timeout(1200)
        save_hint = page.inner_text("#detailHint")
        after_rows = page.locator("#detailBody tr").count()
        log("保存修改: %s | 行数 %d -> %d" % (save_hint, before_rows, after_rows))
        page.screenshot(path=os.path.join(OUT, "ui_plan_3_edited.png"), full_page=False)

        # 提交（确认弹窗）
        page.once("dialog", lambda d: d.accept())
        page.click("#btnSubmitPlan")
        page.wait_for_timeout(1200)
        log("提交后标题: " + page.inner_text("#detailTitle"))
        log("提交后提示: " + page.inner_text("#detailHint"))
        page.screenshot(path=os.path.join(OUT, "ui_plan_4_submitted.png"), full_page=False)
        assert "已提交" in page.inner_text("#detailTitle"), "提交状态未更新"

        # 克隆
        page.click("#btnClonePlan")
        page.wait_for_timeout(1500)
        log("克隆后标题: " + page.inner_text("#detailTitle"))
        list_count = page.locator("#planBody tr").count()
        log("方案列表行数: %d" % list_count)
        page.screenshot(path=os.path.join(OUT, "ui_plan_5_cloned.png"), full_page=False)

        # 退出后管理员登录
        page.click("#btnLogout")
        page.wait_for_timeout(400)
        page.fill("#loginUser", "admin")
        page.fill("#loginPass", "Admin@123")
        page.click("#btnLogin")
        page.wait_for_timeout(2000)
        log("管理员登录: " + page.inner_text("#whoami") + " | 角色: " + page.inner_text("#roleTag"))
        log("管理端面板可见: %s, 教师面板可见: %s" % (page.is_visible("#adminPanel"), page.is_visible("#staffPanel")))
        log("审计日志行数: %d, 推荐日志行数: %d" % (
            page.locator("#auditBody tr").count(), page.locator("#recoLogBody tr").count()))
        log("KPI卡片数: %d" % page.locator("#adminKpis .kpi").count())
        page.screenshot(path=os.path.join(OUT, "ui_plan_6_admin.png"), full_page=True)

        # 教师登录查看学生方案
        page.click("#btnLogout")
        page.wait_for_timeout(400)
        page.fill("#loginUser", "teacher")
        page.fill("#loginPass", "Teacher@123")
        page.click("#btnLogin")
        page.wait_for_timeout(1500)
        log("教师登录: " + page.inner_text("#whoami") + " | 教师面板可见: %s, 管理端可见: %s" % (
            page.is_visible("#staffPanel"), page.is_visible("#adminPanel")))
        staff_rows = page.locator("#staffBody tr").count()
        log("学生方案行数: %d" % staff_rows)
        if staff_rows > 0:
            page.locator("#staffBody button[data-staff-view]").first.click()
            page.wait_for_timeout(1000)
            log("学生方案明细可见: %s | 明细行数: %d" % (
                page.is_visible("#staffDetail"), page.locator("#staffDetail tbody tr").count()))
        page.screenshot(path=os.path.join(OUT, "ui_plan_7_teacher.png"), full_page=True)

        b.close()

    log("\nJS 页面异常: %d %s" % (len(errors), errors[:3]))
    log("控制台 error: %d %s" % (len(console_errors), console_errors[:3]))
    with open(os.path.join(OUT, "ui_plans.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return 0 if not errors and not console_errors else 1

if __name__ == "__main__":
    sys.exit(main())
