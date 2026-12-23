package com.gaokao.db.controller;

import com.gaokao.db.common.AuthContext;
import com.gaokao.db.common.Result;
import com.gaokao.db.common.SecurityUtil;
import com.gaokao.db.dto.RecommendItem;
import com.gaokao.db.service.LogService;
import com.gaokao.db.service.RecommendService;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import javax.servlet.http.HttpServletRequest;
import java.util.List;

@RestController
@RequestMapping("/api")
@RequiredArgsConstructor
public class RecommendController {

    private final RecommendService recommendService;
    private final LogService logService;

    @GetMapping("/health")
    public Result<String> health() {
        return Result.ok("系统运行正常");
    }

    /**
     * 冲稳保推荐。
     * 传 score 或 rankNo 二选一，传 rankNo 更准（避免一分一段换算误差）。
     */
    @GetMapping("/reco")
    public Result<List<RecommendItem>> recommend(
            @RequestParam(defaultValue = "24") Integer provinceId,
            @RequestParam(defaultValue = "2025") Integer year,
            @RequestParam(defaultValue = "1") Integer subjectId,
            @RequestParam(required = false) Integer score,
            @RequestParam(required = false) Integer rankNo,
            @RequestParam(defaultValue = "12") Integer perTier,
            HttpServletRequest request) {

        long t0 = System.currentTimeMillis();
        if (score == null && (rankNo == null || rankNo <= 0)) {
            return Result.<List<RecommendItem>>fail(400, "score 与 rankNo 至少填一个");
        }
        List<RecommendItem> list = recommendService.recommend(
                provinceId, year, subjectId, score, rankNo, perTier);
        long cost = System.currentTimeMillis() - t0;

        SecurityUtil.TokenInfo user = AuthContext.optional(request);
        Integer usedRank = rankNo;
        if ((usedRank == null || usedRank <= 0) && !list.isEmpty()) {
            usedRank = list.get(0).getQueryRank();
        }
        logService.recordRecommend(user == null ? null : user.userId, provinceId, subjectId,
                score, usedRank, list.size(), cost);

        return Result.ok(list).cost(cost);
    }
}
