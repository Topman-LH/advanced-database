package com.gaokao.db.controller;

import com.gaokao.db.common.Result;
import org.springframework.data.redis.core.RedisTemplate;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Properties;
import java.util.Set;

/**
 * 缓存观测接口。答辩时用来现场展示命中率，不用切到 redis-cli。
 */
@RestController
@RequestMapping("/api/cache")
public class CacheController {

    private final StringRedisTemplate stringRedisTemplate;
    private final RedisTemplate<String, Object> redisTemplate;

    public CacheController(StringRedisTemplate stringRedisTemplate, RedisTemplate<String, Object> redisTemplate) {
        this.stringRedisTemplate = stringRedisTemplate;
        this.redisTemplate = redisTemplate;
    }

    @GetMapping
    public Result<Map<String, Object>> info() {
        Map<String, Object> out = new LinkedHashMap<>();
        try {
            Properties p = stringRedisTemplate.execute((org.springframework.data.redis.core.RedisCallback<Properties>)
                    conn -> conn.serverCommands().info("stats"));
            long hits = 0;
            long misses = 0;
            if (p != null) {
                hits = parseLong(p.getProperty("keyspace_hits"));
                misses = parseLong(p.getProperty("keyspace_misses"));
            }
            long total = hits + misses;

            Map<String, Object> cache = new HashMap<>();
            cache.put("connected", true);
            cache.put("hits", hits);
            cache.put("misses", misses);
            cache.put("hitRate", total == 0 ? "0%" : String.format("%.1f%%", hits * 100.0 / total));

            Set<String> keys = stringRedisTemplate.keys("gk:*");
            cache.put("keys", keys == null ? 0 : keys.size());
            cache.put("keyList", keys == null ? new String[0] : keys.toArray());

            out.put("cache", cache);

            // 缓存键的真实形状是 gk:stats::<省>:<年>:<科类>，用模式匹配取一个样本看 TTL
            String sampleKey = "gk:stats::24:2025:1";
            int i = 0;
            for (String k : keys == null ? new java.util.ArrayList<String>() : keys) {
                if (k.startsWith("gk:stats::")) { sampleKey = k; i++; if (i >= 1) break; }
            }
            out.put("sampleKey", sampleKey);
            out.put("sampleTtlSeconds", stringRedisTemplate.getExpire(sampleKey));
            out.put("sampleCached", redisTemplate.opsForValue().get(sampleKey) != null);
        } catch (Exception e) {
            // Redis 不可用时接口本身不报错，明确告诉前端当前是降级状态（业务查询会自动回落到 MySQL）
            Map<String, Object> cache = new HashMap<>();
            cache.put("connected", false);
            cache.put("hits", 0);
            cache.put("misses", 0);
            cache.put("hitRate", "0%");
            cache.put("keys", 0);
            cache.put("keyList", new String[0]);
            out.put("cache", cache);
            out.put("sampleKey", "gk:stats::24:2025:1");
            out.put("sampleTtlSeconds", -2);
            out.put("sampleCached", false);
            out.put("redisError", e.getClass().getSimpleName());
            out.put("degraded", true);
        }
        return Result.ok(out);
    }

    private long parseLong(String s) {
        try {
            return s == null ? 0 : Long.parseLong(s.trim());
        } catch (NumberFormatException e) {
            return 0;
        }
    }
}
