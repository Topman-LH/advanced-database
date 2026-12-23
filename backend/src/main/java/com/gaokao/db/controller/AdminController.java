package com.gaokao.db.controller;

import com.gaokao.db.common.AuthContext;
import com.gaokao.db.common.Result;
import com.gaokao.db.common.SecurityUtil;
import com.gaokao.db.service.AuthService;
import com.gaokao.db.service.LogService;
import com.gaokao.db.service.PlanService;
import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import javax.servlet.http.HttpServletRequest;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** 教师与管理员视图：只读查看学生方案、账号、审计/推荐日志与运营统计 */
@RestController
@RequestMapping("/api")
@RequiredArgsConstructor
public class AdminController {

    private final PlanService planService;
    private final AuthService authService;
    private final LogService logService;
    private final JdbcTemplate jdbcTemplate;

    @GetMapping("/teacher/plans")
    public Result<List<Map<String, Object>>> teacherPlans(HttpServletRequest request) {
        AuthContext.requireRole(request, "TEACHER", "ADMIN");
        return Result.ok(planService.teacherPlans());
    }

    @GetMapping("/teacher/plans/{id}")
    public Result<Map<String, Object>> teacherDetail(HttpServletRequest request, @PathVariable long id) {
        AuthContext.requireRole(request, "TEACHER", "ADMIN");
        return Result.ok(planService.teacherDetail(id));
    }

    @GetMapping("/admin/overview")
    public Result<Map<String, Object>> overview(HttpServletRequest request) {
        AuthContext.requireRole(request, "ADMIN");
        Map<String, Object> out = new LinkedHashMap<>(planService.overview());
        return Result.ok(out);
    }

    @GetMapping("/admin/users")
    public Result<List<Map<String, Object>>> users(HttpServletRequest request) {
        AuthContext.requireRole(request, "ADMIN");
        return Result.ok(authService.listUsers());
    }

    @GetMapping("/admin/logs")
    public Result<Map<String, Object>> logs(HttpServletRequest request,
                                            @RequestParam(defaultValue = "audit") String type,
                                            @RequestParam(defaultValue = "30") int limit) {
        SecurityUtil.TokenInfo info = AuthContext.requireRole(request, "ADMIN");
        Map<String, Object> out = new LinkedHashMap<>();
        if ("recommend".equalsIgnoreCase(type)) {
            out.put("recommend", logService.recentRecommendLogs(limit));
        } else {
            out.put("audit", logService.recentAuditLogs(limit));
        }
        out.put("operator", info.username);
        return Result.ok(out);
    }
}
