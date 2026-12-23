package com.gaokao.db.config;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.ResultSetExtractor;

/**
 * 只读查询通道的封装。
 *
 * 故意不让它直接作为 JdbcTemplate Bean 暴露：Spring Boot 自带的 JdbcTemplate 自动配置
 * 在容器里出现 JdbcOperations 后会让位，如果直接暴露第二个 JdbcTemplate，业务侧的
 * @Autowired JdbcTemplate 会变得有歧义。用一个普通对象包住模板，既保住主数据源的
 * 自动配置，也让 NL2SQL 只能通过这个受限制的入口查库。
 */
public class ReadonlyJdbc {

    private final JdbcTemplate jdbc;

    public ReadonlyJdbc(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    public <T> T query(String sql, ResultSetExtractor<T> extractor) {
        return jdbc.query(sql, extractor);
    }
}
