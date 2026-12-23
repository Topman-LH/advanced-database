# -*- coding: utf-8 -*-
"""
业务闭环接口巡检：注册/登录 → 档案 → 生成方案 → 编辑(乐观锁冲突) → 提交 → 克隆 → 权限 → 管理端
输出保存到 tools/lab/out/business_api.txt 作为真实证据。
"""
import json, sys, time, datetime, urllib.request, urllib.error, io, os

BASE = "http://127.0.0.1:8080"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out", "business_api.txt")
lines = []

def log(s=""):
    print(s)
    lines.append(str(s))

def call(method, path, body=None, token=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return {"code": -e.code, "message": e.read().decode("utf-8", "replace")}
    except Exception as e:
        return {"code": -1, "message": str(e)}

def step(title, resp, show_keys=None, expect_code=0):
    ok = resp.get("code") == expect_code
    log("[%s] %s" % ("OK" if ok else "FAIL", title))
    if show_keys:
        data = resp.get("data")
        if isinstance(data, dict):
            brief = {k: data.get(k) for k in show_keys if k in data}
            log("    " + json.dumps(brief, ensure_ascii=False, default=str)[:500])
        elif isinstance(data, list):
            log("    list len=%d, first=%s" % (len(data), json.dumps(data[0] if data else None, ensure_ascii=False, default=str)[:400]))
    if not ok:
        log("    resp=%s" % json.dumps(resp, ensure_ascii=False, default=str)[:400])
    return ok

def main():
    ok_all = True
    log("=" * 78)
    log("业务闭环接口巡检  " + datetime.datetime.now().strftime("%F %T"))
    log("=" * 78)

    # 1 未登录访问返回 401
    r = call("GET", "/api/plans")
    ok_all &= step("未登录访问 /api/plans -> 401", r, expect_code=401)
    log("    message=%s" % r.get("message"))

    # 2 注册新考生
    uname = "stu_%s" % datetime.datetime.now().strftime("%H%M%S")
    r = call("POST", "/api/auth/register", {"username": uname, "password": "Pass@1234", "realName": "测试考生", "phone": "139%08d" % (int(time.time()) % 100000000)})
    ok_all &= step("注册考生 %s" % uname, r, ["userId", "username", "role"])
    token = (r.get("data") or {}).get("token")

    # 3 重复注册 -> 409
    r = call("POST", "/api/auth/register", {"username": uname, "password": "Pass@1234"})
    ok_all &= step("重复注册同一账号 -> 409", r, expect_code=409)

    # 4 错误密码 -> 401
    r = call("POST", "/api/auth/login", {"username": uname, "password": "wrong-pass"})
    ok_all &= step("错误密码登录 -> 401", r, expect_code=401)

    # 5 登录种子考生
    r = call("POST", "/api/auth/login", {"username": "student", "password": "Student@123"})
    ok_all &= step("种子考生登录", r, ["userId", "username", "realName", "role"])
    stu = r["data"]["token"]; stu_id = r["data"]["userId"]

    # 6 保存档案（不填位次，由一分一段换算）
    r = call("PUT", "/api/profile", {"examYear": 2025, "provinceId": 24, "subjectId": 1,
                                     "score": 580, "cityPref": "贵阳,成都", "majorPref": "计算机,软件"}, token=stu)
    ok_all &= step("保存考生档案（分数 580 自动换算位次）", r, ["examYear", "provinceName", "subjectName", "score", "rankNo"])
    rank_auto = (r.get("data") or {}).get("rankNo")
    log("    一分一段换算结果 rank_no=%s" % rank_auto)

    # 7 档案校验：分数越界 -> 400
    r = call("PUT", "/api/profile", {"examYear": 2025, "provinceId": 24, "subjectId": 1, "score": 999}, token=stu)
    ok_all &= step("档案分数 999 -> 400", r, expect_code=400)

    # 8 生成方案
    r = call("POST", "/api/plans/generate", {"title": "2025贵州物理类志愿方案", "provinceId": 24, "year": 2025,
                                             "subjectId": 1, "score": 580, "perTier": 3}, token=stu)
    ok_all &= step("按分数生成冲稳保方案（每档 3 条）", r, ["id", "planNo", "title", "rankNo", "itemCount", "status", "version"])
    d = r.get("data") or {}
    plan_id, ver = d.get("id"), d.get("version")
    items = d.get("items") or []
    log("    明细 %d 条；前 3 条：" % len(items))
    for it in items[:3]:
        log("      #%s %s %s / %s 参考分=%s 参考位次=%s 概率=%s" % (it.get("seqNo"), it.get("tier"), it.get("schoolName"),
                                                          it.get("majorName"), it.get("refMinScore"), it.get("refMinRank"), it.get("probability")))

    # 9 列表
    r = call("GET", "/api/plans", token=stu)
    ok_all &= step("查询我的方案列表", r)
    log("    列表条数=%d" % len(r.get("data") or []))

    # 10 编辑：删掉最后一条、改第一条概率，带 version
    new_items = []
    for i, it in enumerate(items[:-1]):
        new_items.append({"tier": it["tier"], "schoolId": it["schoolId"], "majorId": it["majorId"],
                          "refMinScore": it["refMinScore"], "refMinRank": it["refMinRank"],
                          "probability": 88.88 if i == 0 else it["probability"]})
    r = call("PUT", "/api/plans/%s" % plan_id, {"version": ver, "items": new_items}, token=stu)
    ok_all &= step("编辑方案明细（减 1 条，改第 1 条概率），version=%s" % ver, r, ["id", "version", "itemCount", "status"])
    new_ver = (r.get("data") or {}).get("version")

    # 11 乐观锁冲突：拿旧 version 再改 -> 409
    r = call("PUT", "/api/plans/%s" % plan_id, {"version": ver, "items": new_items}, token=stu)
    ok_all &= step("用旧 version 再改 -> 409 冲突", r, expect_code=409)
    log("    message=%s" % r.get("message"))

    # 12 非法梯度 -> 400
    bad = [dict(new_items[0], tier="XX")]
    r = call("PUT", "/api/plans/%s" % plan_id, {"version": new_ver, "items": bad}, token=stu)
    ok_all &= step("明细梯度写成 XX -> 400", r, expect_code=400)

    # 13 提交
    r = call("POST", "/api/plans/%s/submit" % plan_id, {"version": new_ver}, token=stu)
    ok_all &= step("提交方案（status 1->2）", r, ["id", "status", "version"])
    sub_ver = (r.get("data") or {}).get("version")

    # 14 提交后不能再改
    r = call("PUT", "/api/plans/%s" % plan_id, {"version": sub_ver, "items": new_items}, token=stu)
    ok_all &= step("已提交方案再编辑 -> 409", r, expect_code=409)
    r = call("DELETE", "/api/plans/%s" % plan_id, token=stu)
    ok_all &= step("已提交方案不能删除 -> 409", r, expect_code=409)

    # 15 克隆 -> 新草稿
    r = call("POST", "/api/plans/%s/clone" % plan_id, token=stu)
    ok_all &= step("克隆方案生成新草稿", r, ["id", "planNo", "title", "status", "itemCount", "version"])
    clone_id = (r.get("data") or {}).get("id")
    ok_all &= bool(clone_id) and clone_id != plan_id and (r.get("data") or {}).get("itemCount") == len(new_items)

    # 16 删除草稿
    r = call("DELETE", "/api/plans/%s" % clone_id, token=stu)
    ok_all &= step("删除克隆出来的草稿", r)

    # 17 越权：新注册考生查看/提交种子考生的方案 -> 404
    r = call("GET", "/api/plans/%s" % plan_id, token=token)
    ok_all &= step("他人访问不属于自己的方案 -> 404", r, expect_code=404)

    # 18 角色权限：考生调教师接口 -> 403
    r = call("GET", "/api/teacher/plans", token=stu)
    ok_all &= step("考生访问 /api/teacher/plans -> 403", r, expect_code=403)

    # 19 教师查看学生方案
    r = call("POST", "/api/auth/login", {"username": "teacher", "password": "Teacher@123"})
    ok_all &= step("种子教师登录", r, ["username", "realName", "role"])
    tea = r["data"]["token"]
    r = call("GET", "/api/teacher/plans", token=tea)
    ok_all &= step("教师查看学生方案列表", r)
    log("    条数=%d；首条=%s" % (len(r.get("data") or []), json.dumps((r.get("data") or [None])[0], ensure_ascii=False, default=str)[:300]))
    r = call("GET", "/api/teacher/plans/%s" % plan_id, token=tea)
    ok_all &= step("教师查看指定方案明细(只读)", r, ["id", "planNo", "studentName", "itemCount", "status"])

    # 20 管理员视图
    r = call("POST", "/api/auth/login", {"username": "admin", "password": "Admin@123"})
    ok_all &= step("管理员登录", r, ["username", "role"])
    adm = r["data"]["token"]
    r = call("GET", "/api/admin/overview", token=adm)
    ok_all &= step("管理端运营统计", r)
    log("    " + json.dumps(r.get("data"), ensure_ascii=False, default=str)[:400])
    r = call("GET", "/api/admin/users", token=adm)
    ok_all &= step("管理端账号列表", r)
    log("    账号数=%d" % len(r.get("data") or []))
    r = call("GET", "/api/admin/logs?type=audit&limit=10", token=adm)
    ok_all &= step("审计日志（触发器写入）", r)
    audits = (r.get("data") or {}).get("audit") or []
    log("    审计条数(最近10)=%d，首条=%s" % (len(audits), json.dumps(audits[0] if audits else None, ensure_ascii=False, default=str)[:260]))
    r = call("GET", "/api/admin/logs?type=recommend&limit=5", token=adm)
    ok_all &= step("推荐日志", r)
    recs = (r.get("data") or {}).get("recommend") or []
    log("    推荐日志条数(最近5)=%d，首条=%s" % (len(recs), json.dumps(recs[0] if recs else None, ensure_ascii=False, default=str)[:260]))

    # 21 推荐接口带 token 也记日志
    r = call("GET", "/api/reco?provinceId=24&year=2025&subjectId=1&rankNo=20000&perTier=3", token=stu)
    ok_all &= step("带 token 调推荐接口", r)
    log("    返回条数=%d costMs=%s" % (len(r.get("data") or []), r.get("costMs")))

    log("")
    log("总体: %s" % ("全部通过" if ok_all else "存在失败项，请看上方 FAIL"))
    with io.open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return 0 if ok_all else 1

if __name__ == "__main__":
    sys.exit(main())
