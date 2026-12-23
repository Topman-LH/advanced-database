-- =============================================================
-- 运行时参数调整
-- 背景：my.ini 里 innodb_buffer_pool_size=128M 是安装默认值，对 1.54 GB 的库、
--       373 万行的事实表明显偏小：冷启动跑 COUNT(*) 要 5.7 秒，缓存命中率上不去。
-- 说明：本机 my.ini 在 C:\ProgramData\MySQL 下，当前账户没有写权限，
--       因此这些参数只在运行时生效，MySQL 重启后需要重跑本脚本；
--       若能改配置，把下面的值写进 my.ini 的 [mysqld] 段即可持久化。
-- 用法：mysql -uroot -p < sql/10_tuning.sql
-- =============================================================

-- 缓冲池 128M → 2G（实测 COUNT(*) 5.74s → 2.59s，见 docs/02 第九节）
SET GLOBAL innodb_buffer_pool_size = 2147483648;

-- 慢查询阈值 10s → 1s，否则这个量级的库基本抓不到慢 SQL
SET GLOBAL slow_query_log = ON;
SET GLOBAL long_query_time = 1;

-- 排序/连接缓冲 256K 太小，GROUP BY 与 JOIN 会落盘
SET GLOBAL sort_buffer_size = 2097152;
SET GLOBAL join_buffer_size = 2097152;

-- 内存临时表上限 60M → 128M，窗口函数与 GROUP BY 少落盘
SET GLOBAL tmp_table_size = 134217728;
SET GLOBAL max_heap_table_size = 134217728;

SELECT @@innodb_buffer_pool_size / 1073741824 AS buffer_pool_gb,
       @@slow_query_log AS slow_log,
       @@sort_buffer_size AS sort_buf,
       @@tmp_table_size AS tmp_table;
