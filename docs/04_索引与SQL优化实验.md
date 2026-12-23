# 索引设计与 SQL 优化（EXPLAIN 实测）

实验脚本：`tools/lab/lab01_index_sql.py`　输出：`tools/lab/out/lab01.json`　慢日志：`tools/lab/out/slowlog.txt`
运行环境：MySQL 8.0.29，`gaokao_db`，InnoDB，buffer pool 2 GB，主库 3306
数据规模：`fact_major_admission` 3,731,854 行、`fact_enrollment_plan` 4,888,317 行、`fact_school_admission` 706,722 行、`dim_school` 3,251 行、`dim_major` 36,885 行

每条用例测三遍取中位数，EXPLAIN 只看 `type / key / key_len / rows / Extra` 五列。下面 8 个失效场景和 8 组优化对比的数字都来自 `lab01.json` 的实测，没有手改。有一说一：计划改善不等于耗时一定下降，行数少的表上改写后反而可能更慢，文中逐条注明。

## 一、索引清单

| 表 | 索引 | 说明 |
|---|---|---|
| `fact_major_admission` | PRIMARY(id, dt_year)、idx_reco(province_id, dt_year, subject_id, min_rank)、idx_cover(province_id, dt_year, subject_id, school_id, major_id, min_score, min_rank)、idx_stats_cover(province_id, dt_year, subject_id, min_score, batch_id, major_id, school_id)、idx_school_year(school_id, dt_year, major_id)、idx_trend(province_id, subject_id, dt_year)、idx_school(school_id) | 主键带分区键 dt_year，本地分区索引 |
| `fact_enrollment_plan` | PRIMARY(id, dt_year)、idx_plan_query(province_id, dt_year, subject_id, school_id)、idx_plan_major(major_id, dt_year) | 计划查询与按专业反查 |
| `fact_school_admission` | PRIMARY(id, dt_year)、idx_school_adm(province_id, dt_year, subject_id, school_id) | 院校投档线 |
| `dim_school` | PRIMARY、uk_school_name、idx_school_province、idx_tag(is_985, is_211, is_double_first)、idx_type、idx_nature_level、idx_geo(lng, lat)、idx_city、idx_school_ft(school_name, FULLTEXT, ngram) | 标签组合、城市、全文检索 |
| `dim_major` | PRIMARY、uk_major_name、idx_major_category、idx_major_std(std_name) | 标准名等值查找 |
| `dim_score_rank` | PRIMARY、uk_rank(province_id, dt_year, subject_id, score)、idx_rank_lookup(province_id, dt_year, subject_id, rank_no) | 位次换算双向查找 |
| `dim_batch` | PRIMARY、uk_batch_code(batch_code) | 批次码 |
| 业务表 | sys_user(uk_username, uk_phone)、user_profile(uk_profile_user, idx_profile_rank, fk)、volunteer_plan(uk_plan_no, idx_plan_user)、volunteer_item(uk_plan_seq, idx_item_school, fk_item_major)、ai_record(idx_ai_user)、ai_message(idx_msg_record)、log_audit(idx_audit_table)、log_recommend(idx_log_time, idx_log_rank)、kb_chunk(idx_chunk_doc, ft_chunk 全文) | 外键自动带索引 |
| `stat_school_major` | PRIMARY、uk_stat(school_id, major_id, province_id, dt_year)、idx_stat_hot(province_id, dt_year, hot_score)、fk_stat_major | 预聚合汇总表 |

行数注释：`dim_major` 的 `idx_major_std` 以 `std_name` 为键，同一标准名对应多条规范名变体（36,885 行对 14,360 个标准名），所以等值 `ref` 下估算 241 行是正常值。

## 二、8 个索引失效场景

### 1. 左模糊 LIKE '%大学'

```sql
-- 失效写法
SELECT id, school_name FROM dim_school WHERE school_name LIKE '%大学';
-- 改写
SELECT id, school_name FROM dim_school WHERE MATCH(school_name) AGAINST('大学' IN NATURAL LANGUAGE MODE);
```

失效计划：`type=index`，`key=uk_school_name`，`key_len=514`，`rows=3108`，`Extra=Using where; Using index`
改写计划：`type=fulltext`，`key=idx_school_ft`，`rows=1`，`Extra=Using where; Ft_hints: sorted`

B+ 树按前缀有序，`%` 在前就不知道从哪开始找，只能把整棵索引扫一遍。`idx_school_ft` 是用 `WITH PARSER ngram` 建的全文索引，按二元分词倒排。耗时上原始 LIKE 3.1 ms、全文 7.7 ms，学校表只有 3 千行，全文索引的开销没摊薄；这个用例看的是执行计划从全索引扫描换成全文检索，放到百万行的事实表上才有收益。

### 2. 索引列被函数包住

```sql
-- 失效写法
SELECT COUNT(*) FROM dim_major WHERE LOWER(std_name) = '计算机科学与技术';
-- 改写
SELECT COUNT(*) FROM dim_major WHERE std_name = '计算机科学与技术';
```

失效计划：`type=index`，`key=idx_major_std`，`key_len=259`，`rows=35652`，`Extra=Using where; Using index`
改写计划：`type=ref`，`key=idx_major_std`，`key_len=259`，`ref=const`，`rows=241`，`Extra=Using index`
耗时 5.8 ms → 0.3 ms。

`LOWER(std_name)` 的结果没有索引，优化器只能逐条读索引项再算函数。表是 `utf8mb4_0900_ai_ci`，本来就大小写不敏感，直接等值即可。

### 3. 索引列参与表达式计算

```sql
-- 失效写法
SELECT COUNT(*) FROM fact_major_admission
WHERE province_id = 24 AND dt_year = 2025 AND subject_id = 1 AND min_rank + 0 < 20000;
-- 改写
SELECT COUNT(*) FROM fact_major_admission
WHERE province_id = 24 AND dt_year = 2025 AND subject_id = 1 AND min_rank < 20000;
```

失效计划：`type=ref`，`key=idx_reco`，`key_len=10`，`ref=const,const,const`，`rows=43360`，`Extra=Using where; Using index`
改写计划：`type=range`，`key=idx_reco`，`key_len=15`，`rows=3447`，`Extra=Using where; Using index`
耗时 4.1 ms → 0.9 ms。

`idx_reco` 第四列是 `min_rank`。加了 `+ 0` 之后这一列不能当范围边界，只能走到第三列等值（key_len=10），然后 4.3 万行全部过一遍过滤。去掉运算后 key_len=15，第四列用上范围，扫描估算降到 3,447 行。

### 4. 隐式类型转换

```sql
-- 失效写法
SELECT COUNT(*) FROM dim_batch WHERE batch_code = 3;
-- 改写
SELECT COUNT(*) FROM dim_batch WHERE batch_code = 'B003';
```

失效计划：`type=index`，`key=uk_batch_code`，`key_len=130`，`rows=357`，`filtered=10`，`Extra=Using where; Using index`
改写计划：`type=const`，`key=uk_batch_code`，`key_len=130`，`ref=const`，`rows=1`，`Extra=Using index`

`batch_code` 是 varchar，拿字符串列和数字比较时 MySQL 把列值转成 double 再比，`B001` 这类值转出来是 0，唯一索引的定位能力也丢了。而且这条 SQL 的结果本身是错的，不只慢。

### 5. 联合索引最左前缀断裂

```sql
-- 失效写法
SELECT COUNT(*) FROM fact_major_admission WHERE dt_year = 2025 AND subject_id = 1;
-- 改写
SELECT COUNT(*) FROM fact_major_admission WHERE province_id = 24 AND dt_year = 2025 AND subject_id = 1;
```

失效计划：`type=range`，`key=idx_trend`，`key_len=8`，`rows=186978`，`Extra=Using where; Using index for skip scan`
改写计划：`type=ref`，`key=idx_reco`，`key_len=10`，`ref=const,const,const`，`rows=42938`，`Extra=Using index`
耗时 70.4 ms → 3.2 ms。

`idx_reco` 的顺序是 (province_id, dt_year, subject_id, min_rank)，跳过第一列时优化器改走 `idx_trend`，用 skip scan 沿 dt_year 逐个探针，估算 18.7 万行。业务上查某个省某年的数据本来就带 province_id，补上之后前三列等值，探针直接落到省内该年该科类。

### 6. OR 的一侧没有索引

```sql
-- 同一句 SQL，两次执行之间只差一个索引
SELECT COUNT(*) FROM dim_school WHERE province_id = 9 OR city = '贵阳';
```

失效计划（删掉 idx_city 后）：`type=ALL`，`key=NULL`，`rows=3108`，`filtered=12.73`，`Extra=Using where`
改写计划（建回 idx_city 后）：`type=index_merge`，`key=idx_school_province,idx_city`，`key_len=5,131`，`rows=132`，`Extra=Using union(idx_school_province,idx_city); Using where`
耗时 1.1 ms → 0.4 ms。

OR 两边只要有一列没索引，两路就合不起来，只能全表扫。实验脚本里先 `DROP INDEX idx_city` 测失效、再 `CREATE INDEX idx_city ON dim_school(city)` 测改写，跑完把索引留在库里。

### 7. 否定条件 <> 跨度过大

```sql
-- 失效写法
SELECT COUNT(*) FROM fact_major_admission WHERE province_id <> 24;
-- 改写
SELECT COUNT(*) FROM fact_major_admission
WHERE province_id <> 24 AND dt_year = 2025 AND subject_id = 1;
```

失效计划：`partitions=p2017,…,p2025,pmax`（9 个分区），`type=range`，`key=idx_cover`，`key_len=4`，`rows=2966184`
改写计划：`partitions=p2025`，`type=range`，`key=idx_cover`，`key_len=4`，`rows=256212`，`filtered=1`
耗时 426.3 ms → 50.6 ms。

`<>` 不是语法错，它也能出 range，但除一个省外覆盖 30 个省 9 个年份，估算 296.6 万行，和全表扫差不多。叠上年份和科类之后触发分区裁剪，只落 p2025。

### 8. IS NULL 条件单独出现

```sql
-- 失效写法
SELECT COUNT(*) FROM fact_major_admission WHERE min_rank IS NULL;
-- 改写
SELECT COUNT(*) FROM fact_major_admission
WHERE province_id = 24 AND dt_year = 2025 AND subject_id = 1 AND min_rank IS NULL;
```

失效计划：`type=range`，`key=idx_reco`，`key_len=15`，`rows=369841`，`Extra=Using where; Using index for skip scan`
改写计划：`partitions=p2025`，`type=ref`，`key=idx_reco`，`key_len=15`，`ref=const,const,const,const`，`rows=1`
耗时 628.2 ms → 0.3 ms。

`min_rank` 是 `idx_reco` 的第四列，单独 `IS NULL` 只能 skip scan，且全表 54.9% 的行 `min_rank` 为空，过滤性很差。补上前三列等值后直接定位。真要看空值分布，应查汇总表或按省、年聚合，不要在事实表上全扫。

## 三、8 组优化对比

| # | 场景 | 改写前耗时 | 改写后耗时 | EXPLAIN 关键变化 |
|---|---|---|---|---|
| 1 | 深分页 LIMIT 40000, 20 | 44.2 ms | 8.0 ms | `SELECT *` 排序 42,938 行、回表后丢弃；延迟关联先在覆盖索引取 id 再回表 20 次 |
| 2 | COUNT(*) / COUNT(1) / COUNT(列) | 472.9 ms | 354.5 ms | COUNT(列) 要判空，只能走 `type=index` 并逐行取值；COUNT(*) 走最窄索引 `idx_school` 计数；口径见下文说明 |
| 3 | 小表驱动大表（STRAIGHT_JOIN） | 0.9 ms | 0.9 ms | 两种写法优化器选出的顺序相同，耗时没有差别；强制顺序只在小表统计信息失真时才有用 |
| 4 | IN 子查询改 EXISTS | 31.3 ms | 31.5 ms | 优化器自动把 IN 改写成半连接，两份 EXPLAIN 完全一致（`FirstMatch`）；耗时持平 |
| 5 | 相关子查询改派生表 JOIN | 159.0 ms | 34.4 ms | 逐校执行子查询（76 所 × 全分区扫描）改为派生表一次性聚合再 `ref` 关联 |
| 6 | 按 min_score 排序改按 min_rank 排序 | 0.3 ms | 0.4 ms | 改写后仍出现 `Using index condition`，耗时没有下降；样本只有 20 行，filesort 代价被分页摊平了 |
| 7 | 分组聚合改查预聚合表 stat_school_major | 406.0 ms | 142.5 ms | `Using temporary` 消失，`idx_stat_hot` 覆盖；注意统计口径不完全等价，见下 |
| 8 | 慢查询日志定位 | — | — | 见下文实测 |

几条要展开说的：

**#1 深分页。** 原句 `SELECT * … ORDER BY min_rank LIMIT 40000, 20` 需要把前 40,020 行整行读出来再丢掉前 4 万行。改写用延迟关联，子查询只拿覆盖索引 `idx_reco` 上的 id，外层按主键回表 20 次。离散度看，中间层 `Using temporary; Using filesort` 只作用在 4 万行 id 上，实际执行 44.2 ms 对 8.0 ms。

**#2 COUNT 变体。** `COUNT(admit_count)` 要判断 `admit_count` 是否为空，只能走 `type=index` 扫索引里的该列；`COUNT(*)` 选最窄的 `idx_school` 只数条目。另外单独测了三种写法 `COUNT(*)` 347.7 ms、`COUNT(1)` 352.8 ms、`COUNT(admit_count)` 453.5 ms，`COUNT(1)` 和 `COUNT(*)` 同价，和 EXPLAIN 的结论一致。**口径说明**：`admit_count` 列可空（默认 0，当前表内 3,731,854 行无 NULL、2,968,992 行为 0），所以此刻两种写法行数相同；但语义上 `COUNT(列)` 不数 NULL、`COUNT(*)` 数全部行，这组对比只在“统计行数”时成立，换成统计有录取人数的记录就只能在业务上保证非空，不能当作等价改写推广。

**#3 #4 #6 是反例。** 优化器在这些场景里已经把计划选对了，手工改写没有收益，甚至略慢。这三组保留在报告里，是为了说明"改写前先看 EXPLAIN"，不要凭经验套模板。

**#7 预聚合表。** 原句对 3,731,854 行按 (school_id, major_id) 分组，`idx_reco` 里没有这个顺序，只能落临时表。`stat_school_major` 按 (school_id, major_id, province_id, dt_year) 预先聚合，查 `province_id=24 AND dt_year=2025` 走 `idx_stat_hot`，406.0 ms 降到 142.5 ms。受限条件：汇总表 2022–2025 四个年份，口径是专业录取的合计人数与最低位次，不是逐条明细；要明细还得回事实表。这一步演示的是"把聚合前移到写入时"的取舍，不是所有查询都能换。

**#8 慢查询日志。** 在重建后的主库上把 `long_query_time` 设为 0.5 s 跑三条 SQL，`Slow_queries` 计数到 32，日志文件 `LH-slow.log` 里能查到：

```
# Time: 2026-12-15T05:16:36.891110Z
# Query_time: 0.448440  Lock_time: 0.000002  Rows_sent: 1  Rows_examined: 3731854
SELECT COUNT(admit_count) FROM fact_major_admission;
```

`Rows_examined` 3,731,854 等于全表行数，这条查询的问题不必看代码，看慢日志就能判断。实测完已把阈值恢复为 10 s、慢日志关闭，避免默认实例持续写盘。

## 四、小结

1. 索引失效集中在四类：列被包装、类型不匹配、顺序不满足最左前缀、过滤条件整体过滤性差。对应的改法分别是保持列裸露、参数类型对齐、补齐前导列、叠加上分区键或等值列。
2. 改写是否有用要拿 EXPLAIN 和耗时两边验证。8 组优化里真正提速的是 #1、#2、#5、#7，另外 3 组是优化器本来就选对了的对照。
3. SQL 脚本、`lab01.json` 原始输出、慢日志样例都在 `tools/lab/` 下，可以按本文的 SQL 直接复跑。
