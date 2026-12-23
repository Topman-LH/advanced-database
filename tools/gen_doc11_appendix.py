# -*- coding: utf-8 -*-
"""把 schema_meta.json 渲染成 docx 风格的 Markdown 表字段明细，写入 docs/11 的附录 A"""
import json, os, re

BASE = os.path.dirname(os.path.abspath(__file__))
META = os.path.join(BASE, "lab", "out", "schema_meta.json")
DOC = os.path.join(os.path.dirname(BASE), "docs", "11_项目详细介绍与数据库设计说明.md")
MARK = "<!--APPENDIX_A-->"

ORDER = [
    "dim_province", "dim_subject", "dim_batch", "dim_school", "dim_major", "dim_score_rank",
    "fact_major_admission", "fact_enrollment_plan", "fact_school_admission", "fact_major_admission_archive",
    "sys_user", "user_profile", "volunteer_plan", "volunteer_item",
    "ai_record", "ai_message", "log_recommend", "log_audit", "kb_document", "kb_chunk",
    "stat_school_major", "sys_dict",
]

LAYER = {
    "dim_province": "维度层", "dim_subject": "维度层", "dim_batch": "维度层", "dim_school": "维度层",
    "dim_major": "维度层", "dim_score_rank": "维度层",
    "fact_major_admission": "事实层", "fact_enrollment_plan": "事实层", "fact_school_admission": "事实层",
    "fact_major_admission_archive": "事实层",
    "sys_user": "业务层", "user_profile": "业务层", "volunteer_plan": "业务层", "volunteer_item": "业务层",
    "ai_record": "业务层", "ai_message": "业务层", "log_recommend": "业务层", "log_audit": "业务层",
    "kb_document": "业务层（知识库）", "kb_chunk": "业务层（知识库）",
    "stat_school_major": "汇总支撑", "sys_dict": "汇总支撑",
}

GENERIC = {
    "id": "主键，自增",
    "province_id": "省份 ID，关联 `dim_province.id`",
    "subject_id": "科类 ID，关联 `dim_subject.id`",
    "batch_id": "批次 ID，关联 `dim_batch.id`",
    "school_id": "院校 ID，关联 `dim_school.id`",
    "major_id": "专业 ID，关联 `dim_major.id`",
    "user_id": "用户 ID，关联 `sys_user.id`",
    "plan_id": "方案 ID，关联 `volunteer_plan.id`",
    "record_id": "会话 ID，关联 `ai_record.id`",
    "doc_id": "文档 ID，关联 `kb_document.id`",
    "dt_year": "年份（分区键，2017–2025）",
    "create_time": "创建时间",
    "update_time": "更新时间",
}

COMMENTS = {
    "ai_message": {"content": "消息正文", "token_count": "本消息 token 数", "seq_no": "会话内顺序号（一问一答为 1/2）"},
    "ai_record": {"question": "问题文本", "answer": "回答文本（完整）", "token_in": "输入 token 数", "token_out": "输出 token 数", "cost_ms": "耗时（毫秒）"},
    "dim_batch": {"batch_code": "批次编码"},
    "dim_subject": {"subject_code": "科类编码"},
    "dim_school": {"is_985": "是否 985（1 是 / 0 否）", "is_211": "是否 211（1 是 / 0 否）", "is_double_first": "是否双一流（1 是 / 0 否）", "intro": "院校简介（地图/详情展示）"},
    "fact_enrollment_plan": {"major_group": "专业组代码/名称", "plan_count": "计划数", "tuition": "学费（元/年）", "remark": "招生备注", "dt_year": "年份（分区键）"},
    "fact_major_admission": {"major_group": "专业组代码/名称", "avg_score": "平均分", "tuition": "学费（元/年）", "dt_year": "年份（分区键）"},
    "fact_major_admission_archive": {"major_group": "专业组代码/名称", "min_score": "最低分", "avg_score": "平均分", "min_rank": "最低位次", "admit_count": "录取人数", "tuition": "学费（元/年）", "archived_at": "归档时间", "dt_year": "年份"},
    "fact_school_admission": {"min_score": "投档最低分", "min_rank": "投档最低位次", "admit_count": "投档/录取人数", "dt_year": "年份（分区键）"},
    "kb_chunk": {"chunk_no": "切片序号（同一文档内）", "content": "片段正文", "token_len": "token 长度估算"},
    "kb_document": {"title": "文档标题", "category": "类别：school/major/policy", "source": "数据来源", "summary": "摘要"},
    "log_audit": {"table_name": "被审计的表名（volunteer_plan / volunteer_item）", "action_type": "操作类型：INSERT/UPDATE/DELETE", "record_id": "被审计记录的 id", "old_value": "变更前摘要", "new_value": "变更后摘要", "operator": "操作者"},
    "log_recommend": {"result_count": "返回条数", "cost_ms": "耗时（毫秒）", "cache_hit": "是否命中缓存（1/0）", "score": "考生分数（按位次查询时为空）", "rank_no": "考生位次"},
    "stat_school_major": {"admit_count": "录取人数", "avg_score": "平均分", "min_rank": "最低位次", "hot_score": "热度分（录取人数与位次加权）"},
    "sys_dict": {"dict_type": "字典类型：batch/subject/tag 等", "dict_code": "码值", "dict_label": "显示文本", "sort_no": "排序号", "status": "状态：1 启用 / 0 停用"},
    "sys_user": {"real_name": "真实姓名", "phone": "手机号（唯一）", "last_login_at": "最近登录时间", "role": "角色：STUDENT/TEACHER/ADMIN", "status": "状态：1 正常 / 0 禁用", "password_hash": "PBKDF2-HMAC-SHA256 哈希（pbkdf2$迭代次数$盐$哈希）"},
    "user_profile": {"exam_year": "高考年份", "score": "分数（0–750）", "city_pref": "偏好城市，逗号分隔", "major_pref": "偏好专业关键词"},
    "volunteer_item": {"seq_no": "志愿顺序（1–96）", "tier": "梯度：CHONG/WEN/BAO", "ref_min_score": "参考最低分", "ref_min_rank": "参考最低位次", "probability": "录取概率百分比（0–100）"},
    "volunteer_plan": {"title": "方案标题", "exam_year": "高考年份", "score": "分数（0–750）", "rank_no": "位次", "item_count": "志愿条数（0–96）", "status": "状态：1 草稿 / 2 已提交 / 3 已归档", "version": "乐观锁版本号", "plan_no": "方案编号 PLyyyyMMddHHmmss…"},
    "dim_major": {"major_name": "专业名原文（含招生备注）", "std_name": "规范专业名（去备注后）", "category": "门类（如工学）", "discipline": "专业类", "duration": "学制年数"},
    "dim_score_rank": {"score": "分数", "rank_no": "累计位次", "same_score_count": "同分人数"},
}

NOTES = {
    "dim_province": "省份主数据。34 行 = 31 个省级行政区 + 港澳台占位；`province_code` 与源数据目录一致。",
    "dim_subject": "科类主数据，7 行覆盖物理类/历史类/理科/文科/综合等。",
    "dim_batch": "批次主数据，358 行按各省实际叫法全量保留（本科批、本科一批、提前批、专科批等）。",
    "dim_school": "院校主数据；别名合并后 3,251 行，含 985/211/双一流标签与地图经纬度。",
    "dim_major": "专业主数据；`major_name` 是源数据原始写法，`std_name` 是清洗后的规范名，统计按规范名归并。",
    "dim_score_rank": "一分一段表；`uk_rank` 保证同一省×年×科类×分数唯一，支持分数↔位次双向换算。",
    "fact_major_admission": "核心事实表，粒度=学校×专业（组）×省×年×科类×批次。分区键 dt_year；6 个二级索引服务推荐、统计、趋势、院校详情；不建物理外键。",
    "fact_enrollment_plan": "招生计划事实表，粒度同录取表；按 dt_year 分区；`plan_count` 为计划数。",
    "fact_school_admission": "院校投档线事实表，粒度=院校×省×年×科类×批次；按 dt_year 分区。",
    "fact_major_admission_archive": "归档实验表，结构与主表一致、不分区、当前 0 行；预留给 EXCHANGE PARTITION 归档演练。",
    "sys_user": "账号表；密码 PBKDF2-HMAC-SHA256；4 条种子账号（student/student2/teacher/admin）。",
    "user_profile": "考生档案，一人一档（`uk_profile_user`）；分数/位次/省份/科类/年份/偏好。",
    "volunteer_plan": "志愿方案主表；`status` + `version` 支撑草稿/提交/归档与乐观锁并发控制。",
    "volunteer_item": "志愿明细；`uk_plan_seq` 保证同方案内序号唯一；对院校/专业为 RESTRICT 外键。",
    "ai_record": "AI 会话主表；`mode` 区分 CONSULT/RAG/NL2SQL/PLAN_REVIEW；`user_id` 可空（游客 RAG）。",
    "ai_message": "AI 消息明细，一次提问两条消息（user/assistant）。",
    "log_recommend": "推荐调用日志；记录入参、结果数、耗时与是否命中 Redis 缓存。",
    "log_audit": "审计日志，由 volunteer_plan/volunteer_item 上 6 个 AFTER 触发器自动写入。",
    "kb_document": "RAG 知识库文档：填报规则 14 + 院校档案 140 + 专业档案 40 = 194 篇。",
    "kb_chunk": "知识库切片：194 篇文档切成 269 段；`embedding` 为 128 维字符 uni/bi-gram FNV-1a 哈希向量（L2 归一 JSON）；`ft_chunk` 为 ngram 全文索引。",
    "stat_school_major": "院校专业热度汇总（派生数据），唯一键 `uk_stat(school_id,major_id,province_id,dt_year)`；服务排行与缓存。",
    "sys_dict": "字典表，8 类码值共 391 行；`uk_dict(dict_type,dict_code)` 保证不重复。",
}


def col_comment(t, c):
    name = c["name"]
    if c["comment"]:
        return c["comment"]
    cm = COMMENTS.get(t, {})
    if name in cm:
        return cm[name]
    return GENERIC.get(name, "")


def main():
    d = json.load(open(META, encoding="utf-8"))
    tm = {t["name"]: t for t in d["tables"]}

    out = []
    out.append("")
    for idx, name in enumerate(ORDER, 1):
        t = tm[name]
        out.append("### A.%d　`%s`　%s" % (idx, name, t["comment"] or ""))
        out.append("")
        out.append("- **分层**：%s　**行数**：%s　**字段数**：%d　**主键**：`%s`" % (
            LAYER.get(name, ""), format(t["rows"], ","), len(t["columns"]),
            next((",".join(i["cols"]) for i in t["indexes"] if i["name"] == "PRIMARY"), "id")))
        out.append("- **说明**：%s" % NOTES.get(name, ""))
        if t["partitions"]:
            ps = ", ".join("%s(<%s)" % (p["name"], p["desc"]) for p in t["partitions"])
            out.append("- **分区**：RANGE(dt_year) 共 %d 个：%s" % (len(t["partitions"]), ps))
        out.append("")
        out.append("| # | 字段 | 类型 | 可空 | 默认值 | 键/约束 | 说明 |")
        out.append("|---:|---|---|---|---|---|---|")
        for c in t["columns"]:
            key = ""
            if c["key"] == "PRI":
                key = "PK"
            elif c["key"] == "UNI":
                key = "UK"
            elif c["key"] == "MUL":
                key = "IDX"
            default = "" if c["default"] is None else str(c["default"])
            if default.startswith("CURRENT_TIMESTAMP"):
                default = "CURRENT_TIMESTAMP" + (" ON UPDATE" if "update" in default.lower() else "")
            if c["extra"] and "auto_increment" in c["extra"]:
                key = (key + " AI").strip()
            out.append("| %d | `%s` | `%s` | %s | %s | %s | %s |" % (
                c["pos"], c["name"], c["type"], "是" if c["nullable"] else "否",
                default.replace("|", "\\|") if default else "—", key or "—",
                col_comment(name, c).replace("|", "\\|") or "—"))
        out.append("")
        idxs = [i for i in t["indexes"] if i["name"] != "PRIMARY"]
        if idxs:
            parts = []
            for i in idxs:
                tag = ""
                if i["name"].startswith("ft_"):
                    tag = " FULLTEXT"
                elif i["unique"]:
                    tag = " UNIQUE"
                parts.append("`%s`(%s)%s" % (i["name"], ", ".join(i["cols"]), tag))
            out.append("- **索引**：" + "；".join(parts))
        if t["fks"]:
            parts = []
            for f in t["fks"]:
                parts.append("`%s`: %s → `%s.%s` ON DELETE %s" % (
                    f["constraint"], f["col"], f["refTable"], f["refCol"], f.get("delete", "")))
            out.append("- **外键**：" + "；".join(parts))
        if t["checks"]:
            cl = []
            for c in t["checks"]:
                s = c["clause"].replace("_utf8mb4", "").replace("\\'", "'")
                cl.append("`%s`" % s)
            out.append("- **CHECK**：" + "；".join(cl))
        out.append("")

    md = "\n".join(out)
    doc = open(DOC, encoding="utf-8").read()
    if MARK not in doc:
        raise SystemExit("marker not found in " + DOC)
    doc = doc.replace(MARK, md)
    open(DOC, "w", encoding="utf-8").write(doc)
    print("appendix inserted: %d table sections, doc lines=%d" % (len(ORDER), doc.count("\n") + 1))


if __name__ == "__main__":
    main()
