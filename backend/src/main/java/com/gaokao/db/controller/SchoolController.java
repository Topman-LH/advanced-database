package com.gaokao.db.controller;

import com.gaokao.db.common.Result;
import com.gaokao.db.mapper.SchoolMapper;
import lombok.RequiredArgsConstructor;
import org.springframework.cache.annotation.Cacheable;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

@RestController
@RequestMapping("/api/schools")
@RequiredArgsConstructor
public class SchoolController {

    private final SchoolMapper schoolMapper;

    @GetMapping
    @Cacheable(cacheNames = "schoolPage",
            key = "#keyword + ':' + #nature + ':' + #level + ':' + #schoolType + ':'"
                    + " + #schoolProvinceId + ':' + #is985 + ':' + #is211 + ':' + #isDyl + ':'"
                    + " + #provinceId + ':' + #year + ':' + #subjectId + ':' + #sort + ':'"
                    + " + #page + ':' + #size")
    public Result<Map<String, Object>> page(
            @RequestParam(required = false) String keyword,
            @RequestParam(required = false) String nature,
            @RequestParam(required = false) String level,
            @RequestParam(required = false) String schoolType,
            @RequestParam(required = false) Integer schoolProvinceId,
            @RequestParam(required = false) Integer is985,
            @RequestParam(required = false) Integer is211,
            @RequestParam(required = false) Integer isDyl,
            @RequestParam(defaultValue = "24") Integer provinceId,
            @RequestParam(defaultValue = "2025") Integer year,
            @RequestParam(defaultValue = "1") Integer subjectId,
            @RequestParam(defaultValue = "id") String sort,
            @RequestParam(defaultValue = "1") Integer page,
            @RequestParam(defaultValue = "20") Integer size) {

        long t0 = System.currentTimeMillis();
        int p = page == null || page < 1 ? 1 : page;
        int s = size == null || size < 1 ? 20 : Math.min(size, 100);
        int offset = (p - 1) * s;

        int total = schoolMapper.count(keyword, nature, level, schoolType,
                schoolProvinceId, is985, is211, isDyl);
        List<Map<String, Object>> list = total == 0
                ? Collections.emptyList()
                : schoolMapper.page(keyword, nature, level, schoolType, schoolProvinceId,
                is985, is211, isDyl, provinceId, year, subjectId, sort, offset, s);

        Map<String, Object> out = new LinkedHashMap<>();
        out.put("total", total);
        out.put("page", p);
        out.put("size", s);
        out.put("list", list);
        return Result.ok(out).cost(System.currentTimeMillis() - t0);
    }

    @GetMapping("/{id}")
    @Cacheable(cacheNames = "schoolDetail",
            key = "#id + ':' + #provinceId + ':' + #year + ':' + #subjectId")
    public Result<Map<String, Object>> detail(
            @PathVariable Integer id,
            @RequestParam(defaultValue = "24") Integer provinceId,
            @RequestParam(defaultValue = "2025") Integer year,
            @RequestParam(defaultValue = "1") Integer subjectId) {

        long t0 = System.currentTimeMillis();
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("school", schoolMapper.detail(id));
        out.put("trend", schoolMapper.trend(id, provinceId, subjectId));
        out.put("majors", schoolMapper.majors(id, provinceId, subjectId, year));
        return Result.ok(out).cost(System.currentTimeMillis() - t0);
    }

    @GetMapping("/options")
    public Result<Map<String, Object>> options() {
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("provinces", schoolMapper.provinceOptions());
        out.put("types", schoolMapper.typeOptions());
        return Result.ok(out);
    }

    /** 地图打点数据：只保留双一流院校，供院校地图页用 */
    @GetMapping("/map")
    @Cacheable(cacheNames = "schoolMap",
            key = "#provinceId + ':' + #year + ':' + #subjectId + ':dyl'")
    public Result<List<Map<String, Object>>> map(
            @RequestParam(defaultValue = "24") Integer provinceId,
            @RequestParam(defaultValue = "2025") Integer year,
            @RequestParam(defaultValue = "1") Integer subjectId) {
        long t0 = System.currentTimeMillis();
        return Result.ok(schoolMapper.mapPoints(provinceId, year, subjectId))
                .cost(System.currentTimeMillis() - t0);
    }

    /** 顶部统计徽章：在招院校、招生专业、录取记录、双一流 */
    @GetMapping("/badges")
    @Cacheable(cacheNames = "schoolBadges",
            key = "#provinceId + ':' + #year + ':' + #subjectId")
    public Result<Map<String, Object>> badges(
            @RequestParam(defaultValue = "24") Integer provinceId,
            @RequestParam(defaultValue = "2025") Integer year,
            @RequestParam(defaultValue = "1") Integer subjectId) {
        long t0 = System.currentTimeMillis();
        return Result.ok(schoolMapper.badges(provinceId, year, subjectId))
                .cost(System.currentTimeMillis() - t0);
    }
}
