package com.gaokao.db.controller;

import com.gaokao.db.common.Result;
import com.gaokao.db.mapper.StatsMapper;
import com.gaokao.db.service.StatsService;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

@RestController
@RequestMapping("/api")
@RequiredArgsConstructor
public class StatsController {

    private final StatsService statsService;
    private final StatsMapper statsMapper;

    @GetMapping("/stats")
    public Result<Map<String, Object>> stats(
            @RequestParam(defaultValue = "24") Integer provinceId,
            @RequestParam(defaultValue = "2025") Integer year,
            @RequestParam(defaultValue = "1") Integer subjectId) {
        long t0 = System.currentTimeMillis();
        return Result.ok(statsService.summary(provinceId, year, subjectId))
                .cost(System.currentTimeMillis() - t0);
    }

    /** 页面下拉框的选项，年份从库里实际有的取，不写死；带年份时把没有数据的科类过滤掉 */
    @GetMapping("/options")
    public Result<Map<String, Object>> options(
            @RequestParam(defaultValue = "24") Integer provinceId,
            @RequestParam(required = false) Integer year) {
        Map<String, Object> out = new LinkedHashMap<>();
        List<Map<String, Object>> all = statsMapper.subjects();
        List<Integer> years = statsMapper.years(provinceId);
        Integer useYear = year != null ? year : (years.isEmpty() ? null : years.get(years.size() - 1));
        if (useYear != null) {
            List<Integer> ids = statsMapper.subjectIds(provinceId, useYear);
            if (!ids.isEmpty()) {
                List<Map<String, Object>> kept = new ArrayList<>();
                for (Map<String, Object> s : all) {
                    Object id = s.get("id");
                    if (id != null && ids.contains(((Number) id).intValue())) {
                        kept.add(s);
                    }
                }
                all = kept;
            }
        }
        out.put("subjects", all);
        out.put("years", years);
        return Result.ok(out);
    }
}
