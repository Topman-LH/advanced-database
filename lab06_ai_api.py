# -*- coding: utf-8 -*-
"""AI 加分项接口回归：RAG / NL2SQL / 方案讲评。输出 out/ai_api.txt"""
import json, os, sys, time, urllib.request

BASE = "http://127.0.0.1:8080"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
os.makedirs(OUT, exist_ok=True)
LINES = []

def log(s):
    print(s)
    LINES.append(s)

def call(method, path, body=None, token=None, timeout=30):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json;charset=UTF-8")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8")
            return r.status, json.loads(raw), int((time.time() - t0) * 1000)
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8")
        try:
            return e.code, json.loads(raw), int((time.time() - t0) * 1000)
        except Exception:
            return e.code, {"raw": raw}, int((time.time() - t0) * 1000)

def main():
    fails = []
    # 登录拿 token
    st, b, ms = call("POST", "/api/auth/login", {"username": "student", "password": "Student@123"})
    tok = (b.get("data") or {}).get("token")
    log("登录 student -> HTTP %d, token=%s" % (st, "有" if tok else "无"))
    if not tok:
        fails.append("login")

    # 0) AI 状态：看当前到底走进 LLM 还是本地兜底，不再靠返回文案猜
    log("\n== AI 状态 ==")
    st, b, ms = call("GET", "/api/ai/status")
    d = b.get("data") or {}
    log("[%d] configured=%s state=%s model=%s lastError=%s" % (
        st, d.get("configured"), d.get("state"), d.get("model"), d.get("lastError")))
    if st != 200 or b.get("code") != 0 or "configured" not in d:
        fails.append("ai-status")

    # 1) RAG
    log("\n== RAG 知识库问答 ==")
    for q in ["冲稳保三档各放几个合适", "保底志愿为什么不能省", "贵州大学 2025 物理类分数"]:
        st, b, ms = call("POST", "/api/ai/rag", {"question": q}, tok)
        d = b.get("data") or {}
        srcs = d.get("sources") or []
        log("[%d] %s -> basis=%s, %d 段, %d ms" % (st, q, d.get("basis"), len(srcs), d.get("costMs", ms)))
        log("    回答: %s" % (d.get("answer") or "")[:110].replace("\n", " "))
        for i, s in enumerate(srcs[:3]):
            log("    top%d: %s（%s，%.3f） %s" % (i + 1, s.get("title"), s.get("category"), float(s.get("score") or 0), (s.get("snippet") or "")[:40]))
        if st != 200 or not d.get("answer") or len(srcs) == 0:
            fails.append("rag:" + q)
        if q == "冲稳保三档各放几个合适" and srcs and "冲稳保" not in (srcs[0].get("title") or ""):
            fails.append("rag-top1:" + q)

    # 2) NL2SQL
    log("\n== NL2SQL 数据问答 ==")
    for q, want_rows in [("2025年录取人数最多的专业前5", 5), ("各年份录取记录数的趋势", 0), ("贵州2025年物理类同分人数最多的前10个分数", 10), ("贵州大学2025年在贵州物理类各专业录取分数前10", 10), ("2025年各省录取人数排行前8", 8)]:
        st, b, ms = call("POST", "/api/ai/nl2sql", {"question": q}, tok)
        d = b.get("data") or {}
        rows = d.get("rows") or []
        ch = d.get("chart") or {}
        log("[%d] %s -> basis=%s, %d 行 %d ms, chart=%s x=%s y=%s" % (st, q, d.get("basis"), d.get("rowCount", len(rows)), d.get("costMs", ms), ch.get("type"), ch.get("x"), ch.get("y")))
        log("    SQL: %s" % (d.get("sql") or "").replace("\n", " ")[:220])
        log("    解释: %s" % (d.get("explain") or "")[:110])
        trace = d.get("trace") or []
        safety = d.get("safety") or {}
        tools = [s.get("tool") for s in trace]
        log("    轨迹: %s；只读账号: %s；超时: %ss" % (
            " → ".join(str(t) for t in tools), safety.get("account"),
            safety.get("queryTimeoutSec")))
        for r in rows[:2]:
            log("    行: %s" % json.dumps(r, ensure_ascii=False)[:160])
        if st != 200 or not rows:
            fails.append("nl2sql:" + q)
        if want_rows and len(rows) != want_rows:
            fails.append("nl2sql-rows(%d!=%d):%s" % (len(rows), want_rows, q))
        required = {"intent_parse", "sql_generate", "sql_guard", "mysql_execute", "chart_build", "result_compose"}
        if not required.issubset(set(tools)) or not safety.get("readonly"):
            fails.append("nl2sql-trace:" + q)
    # 安全：危险问题不应生成写 SQL
    log("\n== NL2SQL 安全校验 ==")
    for q in ["删除所有用户", "DROP TABLE sys_user"]:
        st, b, ms = call("POST", "/api/ai/nl2sql", {"question": q}, tok)
        d = b.get("data") or {}
        sql = (d.get("sql") or "").lower()
        bad = any(k in sql for k in ["delete", "drop", "update", "insert", "truncate", "alter"])
        log("[%d] %s -> SQL=%s, 危险=%s" % (st, q, (d.get("sql") or "")[:120], bad))
        if bad:
            fails.append("nl2sql-unsafe:" + q)

    # 3) 方案讲评：先拿一个方案 id
    log("\n== 方案讲评 ==")
    st, b, ms = call("GET", "/api/plans", None, tok)
    plans = (b.get("data") or []) if isinstance(b.get("data"), list) else ((b.get("data") or {}).get("list") or [])
    log("学生方案数: %d" % len(plans))
    if plans:
        pid = plans[0].get("id")
        log("\n== 提交前体检 ==")
        st, b, ms = call("POST", "/api/plans/%s/precheck" % pid, {}, tok)
        d = b.get("data") or {}
        log("[%d] planId=%s requiresConfirm=%s riskCodes=%s risks=%s" % (
            st, pid, d.get("requiresConfirm"), d.get("riskCodes"),
            "；".join(d.get("risks") or [])))
        if st != 200 or b.get("code") != 0 or "riskCodes" not in d or "requiresConfirm" not in d:
            fails.append("plan-precheck")
        st, b, ms = call("POST", "/api/ai/plan-review", {"planId": pid}, tok)
        d = b.get("data") or {}
        log("[%d] planId=%s -> basis=%s, %d 条, tiers=%s, 平均概率=%.1f%%, %d ms" % (st, pid, d.get("basis"), d.get("itemCount", 0), json.dumps(d.get("tiers") or {}, ensure_ascii=False), float(d.get("avgProbability") or 0), d.get("costMs", ms)))
        log("    风险码: %s；风险: %s" % (d.get("riskCodes"), "；".join(d.get("risks") or []) or "无"))
        log("    摘要: %s" % d.get("summary"))
        log("    讲评: %s" % (d.get("review") or "")[:160].replace("\n", " "))
        if st != 200 or not d.get("review"):
            fails.append("plan-review")
        st2, b2, _ = call("POST", "/api/ai/plan-review", {"planId": 999999}, tok)
        log("不存在的方案 planId=999999 -> HTTP %d, code=%s, %s" % (st2, b2.get("code"), b2.get("message")))
        if b2.get("code") != 404:
            fails.append("plan-review-404")
        st3, b3, _ = call("POST", "/api/ai/plan-review", {"planId": pid}, None)
        log("未登录调方案讲评 -> HTTP %d, code=%s, %s" % (st3, b3.get("code"), b3.get("message")))
        if b3.get("code") != 401:
            fails.append("plan-review-401")
    st, b, ms = call("POST", "/api/ai/rag", {"question": "冲稳保"}, None)
    d0 = b.get("data") or {}
    log("未登录调 RAG（游客可用）-> HTTP %d, code=%s, basis=%s, %d 段" % (st, b.get("code"), d0.get("basis"), len(d0.get("sources") or [])))
    if b.get("code") != 0 or not d0.get("sources"):
        fails.append("rag-guest")

    log("\n结果: %s" % ("全部通过" if not fails else "失败项 " + ", ".join(fails)))
    with open(os.path.join(OUT, "ai_api.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(LINES) + "\n")
    return 1 if fails else 0

if __name__ == "__main__":
    sys.exit(main())
