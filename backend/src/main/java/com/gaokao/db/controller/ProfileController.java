package com.gaokao.db.controller;

import com.gaokao.db.common.AuthContext;
import com.gaokao.db.common.Result;
import com.gaokao.db.common.SecurityUtil;
import com.gaokao.db.service.ProfileService;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import javax.servlet.http.HttpServletRequest;
import java.math.BigDecimal;
import java.util.LinkedHashMap;
import java.util.Map;

@RestController
@RequestMapping("/api/profile")
@RequiredArgsConstructor
public class ProfileController {

    private final ProfileService profileService;

    @GetMapping
    public Result<Map<String, Object>> get(HttpServletRequest request) {
        SecurityUtil.TokenInfo info = AuthContext.require(request);
        return Result.ok(profileService.get(info.userId));
    }

    @PutMapping
    public Result<Map<String, Object>> save(HttpServletRequest request, @RequestBody Map<String, Object> body) {
        SecurityUtil.TokenInfo info = AuthContext.require(request);
        return Result.ok(profileService.save(
                info.userId,
                integer(body.get("examYear")), integer(body.get("provinceId")), integer(body.get("subjectId")),
                decimal(body.get("score")), integer(body.get("rankNo")),
                str(body.get("cityPref")), str(body.get("majorPref"))));
    }

    /** 分数换算位次，前端填分数后可以实时看到位次 */
    @GetMapping("/rank")
    public Result<Map<String, Object>> rank(@RequestParam Integer provinceId,
                                            @RequestParam Integer year,
                                            @RequestParam Integer subjectId,
                                            @RequestParam Integer score) {
        Integer rank = profileService.convertRank(provinceId, year, subjectId, score);
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("rankNo", rank);
        return Result.ok(out);
    }

    private Integer integer(Object o) {
        if (o == null || String.valueOf(o).trim().isEmpty()) {
            return null;
        }
        try {
            return new BigDecimal(String.valueOf(o).trim()).intValue();
        } catch (NumberFormatException e) {
            return null;
        }
    }

    private BigDecimal decimal(Object o) {
        if (o == null || String.valueOf(o).trim().isEmpty()) {
            return null;
        }
        try {
            return new BigDecimal(String.valueOf(o).trim());
        } catch (NumberFormatException e) {
            return null;
        }
    }

    private String str(Object o) {
        return o == null ? null : String.valueOf(o);
    }
}
