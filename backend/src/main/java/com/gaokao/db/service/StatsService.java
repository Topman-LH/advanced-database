package com.gaokao.db.service;

import com.gaokao.db.mapper.StatsMapper;
import lombok.RequiredArgsConstructor;
import org.springframework.cache.annotation.Cacheable;
import org.springframework.stereotype.Service;

import java.util.LinkedHashMap;
import java.util.Map;

@Service
@RequiredArgsConstructor
public class StatsService {

    private final StatsMapper statsMapper;

    /**
     * 一次取齐首页所有聚合块，避免页面开六个请求把连接池占满。
     */
    @Cacheable(cacheNames = "stats", key = "#provinceId + ':' + #year + ':' + #subjectId")
    public Map<String, Object> summary(Integer provinceId, Integer year, Integer subjectId) {
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("overview", statsMapper.overview(provinceId, year, subjectId));
        out.put("batch", statsMapper.batchDist(provinceId, year, subjectId));
        out.put("band", statsMapper.scoreBand(provinceId, year, subjectId));
        out.put("hotMajor", statsMapper.hotMajor(provinceId, year, subjectId));
        out.put("topSchool", statsMapper.topSchool(provinceId, year, subjectId));
        out.put("trend", statsMapper.yearTrend(provinceId, subjectId));
        return out;
    }
}
