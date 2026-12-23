# -*- coding: utf-8 -*-
"""顾问咨询兜底回归：无密钥时按专业 + 候选 + 知识库给出可读回答（basis=RULE_KB）"""
import json, os, sys, urllib.request

BASE = "http://127.0.0.1:8080"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
os.makedirs(OUT, exist_ok=True)
lines = []

def log(s=""):
    print(s)
    lines.append(str(s))

def post(path, body):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))

def main():
    fails = []
    cases = [
        ("软件工程专业的话，去哪一所学校比较好", {"provinceId": 24, "year": 2025, "subjectId": 1, "rankNo": 1500, "score": 630}),
        ("我这个位次能上什么学校，保底怎么放", {"provinceId": 24, "year": 2025, "subjectId": 1, "rankNo": 1500, "score": 630}),
        ("我想学临床医学，省内有推荐吗", {"provinceId": 24, "year": 2025, "subjectId": 1, "rankNo": 20000, "score": 540}),
    ]
    for q, ctx in cases:
        body = {"question": q}
        body.update(ctx)
        d = post("/api/ai/consult", body)["data"]
        ans = d.get("answer") or ""
        log("问题: %s" % q)
        log("  basis=%s, 候选 %s 条, %s ms, recordId=%s" % (d.get("basis"), d.get("candidates"), d.get("costMs"), d.get("recordId")))
        log("  回答（%d 字）: %s" % (len(ans), ans[:180].replace("\n", " / ")))
        if d.get("basis") != "RULE_KB":
            fails.append("basis:" + q)
        if len(ans) < 80 or "暂时无法生成建议" in ans:
            fails.append("empty:" + q)
        if "知识库参考" not in ans or "炸" in ans:
            fails.append("kb:" + q)
    log("")
    log("结果: %s" % ("全部通过" if not fails else "失败 " + ", ".join(fails)))
    with open(os.path.join(OUT, "consult.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return 1 if fails else 0

if __name__ == "__main__":
    sys.exit(main())
