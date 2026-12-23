package com.gaokao.db.controller;

import com.gaokao.db.common.Result;
import lombok.RequiredArgsConstructor;
import org.springframework.cache.annotation.Cacheable;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 系统自检接口。答辩时打开这一页，能直接看到库有多大、索引占多少、
 * 分区表和普通表的差别，不用再开命令行。
 */
@RestController
@RequestMapping("/api/sys")
@RequiredArgsConstructor
public class SystemController {

    private final JdbcTemplate jdbcTemplate;

    /** 每张表的行数与占用，数据来自 information_schema，不用扫表 */
    @GetMapping("/tables")
    @Cacheable(cacheNames = "sysTables", key = "'all'")
    public Result<Map<String, Object>> tables() {
        long t0 = System.currentTimeMillis();

        List<Map<String, Object>> tables = jdbcTemplate.queryForList(
                "SELECT table_name AS name, table_rows AS `rows`, "
                        + "ROUND(data_length / 1048576, 1) AS dataMb, "
                        + "ROUND(index_length / 1048576, 1) AS indexMb "
                        + "FROM information_schema.tables "
                        + "WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE' "
                        + "ORDER BY data_length DESC");

        Map<String, Object> size = jdbcTemplate.queryForMap(
                "SELECT COUNT(*) AS tableCount, "
                        + "ROUND(SUM(data_length + index_length) / 1073741824, 2) AS totalGb, "
                        + "ROUND(SUM(table_rows) / 10000, 0) AS totalWan "
                        + "FROM information_schema.tables WHERE table_schema = DATABASE()");

        List<Map<String, Object>> partitions = jdbcTemplate.queryForList(
                "SELECT partition_name AS name, table_rows AS `rows` "
                        + "FROM information_schema.partitions "
                        + "WHERE table_schema = DATABASE() AND table_name = 'fact_major_admission' "
                        + "AND partition_name IS NOT NULL ORDER BY partition_ordinal_position");

        Map<String, Object> out = new LinkedHashMap<>();
        out.put("tables", tables);
        out.put("size", size);
        out.put("partitions", partitions);
        return Result.ok(out).cost(System.currentTimeMillis() - t0);
    }
}
