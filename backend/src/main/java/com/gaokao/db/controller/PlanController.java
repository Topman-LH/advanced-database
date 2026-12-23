package com.gaokao.db.controller;

import com.gaokao.db.common.AuthContext;
import com.gaokao.db.common.Result;
import com.gaokao.db.common.SecurityUtil;
import com.gaokao.db.service.PlanReviewService;
import com.gaokao.db.service.PlanService;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import javax.servlet.http.HttpServletRequest;
import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

@RestController
@RequestMapping("/api/plans")
@RequiredArgsConstructor
public class PlanController {

    private final PlanService planService;
    private final PlanReviewService planReviewService;

    @GetMapping
    public Result<List<Map<String, Object>>> list(HttpServletRequest request) {
        SecurityUtil.TokenInfo info = AuthContext.require(request);
        return Result.ok(planService.list(info.userId));
    }

    /** 按分数/位次调用推荐引擎，一次事务里生成方案主表与明细 */
    @PostMapping("/generate")
    public Result<Map<String, Object>> generate(HttpServletRequest request, @RequestBody Map<String, Object> body) {
        SecurityUtil.TokenInfo info = AuthContext.require(request);
        long t0 = System.currentTimeMillis();
        Map<String, Object> data = planService.generate(info.userId,
                str(body.get("title")), integer(body.get("provinceId")), integer(body.get("year")),
                integer(body.get("subjectId")), decimal(body.get("score")), integer(body.get("rankNo")),
                integer(body.get("perTier")), str(body.get("cityPref")), str(body.get("majorPref")));
        return Result.ok(data).cost(System.currentTimeMillis() - t0);
    }

    @GetMapping("/{id}")
    public Result<Map<String, Object>> detail(HttpServletRequest request, @PathVariable long id) {
        SecurityUtil.TokenInfo info = AuthContext.require(request);
        return Result.ok(planService.detail(info.userId, id));
    }

    @PutMapping("/{id}")
    @SuppressWarnings("unchecked")
    public Result<Map<String, Object>> update(HttpServletRequest request, @PathVariable long id,
                                              @RequestBody Map<String, Object> body) {
        SecurityUtil.TokenInfo info = AuthContext.require(request);
        List<Map<String, Object>> items = new ArrayList<>();
        Object raw = body.get("items");
        if (raw instanceof List) {
            for (Object o : (List<Object>) raw) {
                if (o instanceof Map) {
                    items.add((Map<String, Object>) o);
                }
            }
        }
        return Result.ok(planService.updateItems(info.userId, id, integer(body.get("version")), items));
    }

    /** 提交前规则体检：不调用大模型，返回冲稳保结构、风险代码和是否需要二次确认 */
    @PostMapping("/{id}/precheck")
    public Result<Map<String, Object>> precheck(HttpServletRequest request, @PathVariable long id) {
        SecurityUtil.TokenInfo info = AuthContext.require(request);
        return Result.ok(planReviewService.precheck(info.userId, id));
    }

    @PostMapping("/{id}/submit")
    public Result<Map<String, Object>> submit(HttpServletRequest request, @PathVariable long id,
                                              @RequestBody(required = false) Map<String, Object> body) {
        SecurityUtil.TokenInfo info = AuthContext.require(request);
        Integer version = body == null ? null : integer(body.get("version"));
        return Result.ok(planService.submit(info.userId, id, version));
    }

    @PostMapping("/{id}/clone")
    public Result<Map<String, Object>> clonePlan(HttpServletRequest request, @PathVariable long id) {
        SecurityUtil.TokenInfo info = AuthContext.require(request);
        return Result.ok(planService.clonePlan(info.userId, id));
    }

    @DeleteMapping("/{id}")
    public Result<Map<String, Object>> delete(HttpServletRequest request, @PathVariable long id) {
        SecurityUtil.TokenInfo info = AuthContext.require(request);
        planService.delete(info.userId, id);
        return Result.ok(null);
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
