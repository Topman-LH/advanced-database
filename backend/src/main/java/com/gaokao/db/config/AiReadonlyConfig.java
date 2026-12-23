package com.gaokao.db.config;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DriverManagerDataSource;

/**
 * NL2SQL Agent 的只读查询通道。
 *
 * 这里是独立的数据源，不复用应用的读写 JdbcTemplate：
 *   - 使用 MySQL 账号 ai_reader，只授予 gaokao_db 的 SELECT 权限；
 *   - JDBC URL 打开 transaction_read_only=ON，即使 SQL 校验被绕过，会话也不能写；
 *   - 查询超时 10 秒、最多返回 60 行，避免模型生成的大查询拖垮库。
 */
@Configuration
public class AiReadonlyConfig {

    @Bean(name = "aiReadonlyJdbc")
    public ReadonlyJdbc aiReadonlyJdbc(
            @Value("${gaokao.ai-readonly.url}") String url,
            @Value("${gaokao.ai-readonly.username}") String username,
            @Value("${gaokao.ai-readonly.password}") String password) {
        DriverManagerDataSource ds = new DriverManagerDataSource();
        ds.setDriverClassName("com.mysql.cj.jdbc.Driver");
        ds.setUrl(url);
        ds.setUsername(username);
        ds.setPassword(password);

        JdbcTemplate jdbc = new JdbcTemplate(ds);
        jdbc.setQueryTimeout(10);
        jdbc.setMaxRows(60);
        return new ReadonlyJdbc(jdbc);
    }
}
