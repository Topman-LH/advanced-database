package com.gaokao.db.service;

import com.gaokao.db.dto.RecommendItem;
import com.gaokao.db.mapper.RecommendMapper;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.cache.annotation.Cacheable;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

@Slf4j
@Service
@RequiredArgsConstructor
public class RecommendService {

    private final RecommendMapper recommendMapper;

    /** 冲档下界：考生位次乘以 0.82，够得着一点点的学校 */
    private static final double CHONG_FLOOR = 0.82;
    /** 保档上界：位次放宽到 1.65 倍 */
    private static final double BAO_CEIL = 1.65;
    /** 分数兜底时往上找 25 分，往下找 40 分 */
    private static final int SCORE_UP = 25;
    private static final int SCORE_DOWN = 40;
    /** 窗口兜底宽度：位次填 1 的时候上下界只差一两个名次，库里根本没这条记录，
     *  往下扩 1200 名，让状元也能看到清北这一档 */
    private static final int MIN_SPAN = 1200;

    @Cacheable(cacheNames = "reco",
            key = "#provinceId + ':' + #dtYear + ':' + #subjectId + ':' + #score + ':' + #rankNo + ':' + #perTier")
    public List<RecommendItem> recommend(Integer provinceId, Integer dtYear, Integer subjectId,
                                         Integer score, Integer rankNo, Integer perTier) {
        return doRecommend(provinceId, dtYear, subjectId, score, rankNo, perTier, null, null);
    }

    /**
     * 带档案偏好的推荐：偏好城市、偏好专业作为过滤条件下推到 SQL 里参与分档取样，
     * 缓存键把两个偏好拼进去，避免不同偏好共用同一份缓存结果。
     */
    @Cacheable(cacheNames = "reco",
            key = "#provinceId + ':' + #dtYear + ':' + #subjectId + ':' + #score + ':' + #rankNo + ':' + #perTier"
                    + " + ':pref:' + #cityPref + ':' + #majorPref")
    public List<RecommendItem> recommendWithPref(Integer provinceId, Integer dtYear, Integer subjectId,
                                                 Integer score, Integer rankNo, Integer perTier,
                                                 String cityPref, String majorPref) {
        return doRecommend(provinceId, dtYear, subjectId, score, rankNo, perTier, cityPref, majorPref);
    }

    private List<RecommendItem> doRecommend(Integer provinceId, Integer dtYear, Integer subjectId,
                                            Integer score, Integer rankNo, Integer perTier,
                                            String cityPref, String majorPref) {
        int limit = perTier == null || perTier <= 0 ? 12 : Math.min(perTier, 30);
        List<String> cities = splitPref(cityPref, true);
        List<String> majors = splitPref(majorPref, false);

        // 偏好从紧到松依次尝试：城市+专业 → 只保留城市 → 只保留专业 → 完全不限。
        // 考生的位次区间里不一定有满足偏好的院校，硬卡会把方案筛空，所以逐级放宽并记录实际生效的口径。
        List<int[]> attempts = new ArrayList<>();
        List<String> notes = new ArrayList<>();
        boolean hasCity = !cities.isEmpty();
        boolean hasMajor = !majors.isEmpty();
        if (hasCity && hasMajor) {
            attempts.add(new int[]{1, 1});
            notes.add("已按偏好城市与偏好专业筛选");
        }
        if (hasCity) {
            attempts.add(new int[]{1, 0});
            notes.add(hasMajor ? "偏好专业在该区间没有匹配，已放宽专业、保留偏好城市" : "已按偏好城市筛选");
        }
        if (hasMajor) {
            attempts.add(new int[]{0, 1});
            notes.add(hasCity ? "偏好城市在该区间没有匹配，已放宽城市、保留偏好专业" : "已按偏好专业筛选");
        }
        attempts.add(new int[]{0, 0});
        notes.add(hasCity || hasMajor ? "按偏好没有筛到院校，已放宽偏好条件" : null);

        int rank = rankNo != null && rankNo > 0
                ? rankNo
                : resolveRank(provinceId, dtYear, subjectId, score);

        if (rank > 0) {
            int rankMin = (int) Math.floor(rank * CHONG_FLOOR);
            int rankMax = (int) Math.ceil(rank * BAO_CEIL);
            if (rankMax - rankMin < MIN_SPAN) {
                rankMax = rankMin + MIN_SPAN;
            }
            for (int i = 0; i < attempts.size(); i++) {
                int[] a = attempts.get(i);
                List<RecommendItem> list = recommendMapper.recommend(
                        provinceId, dtYear, subjectId, rank, rankMin, rankMax, limit,
                        a[0] == 1 ? cities : null, a[1] == 1 ? majors : null);
                if (!list.isEmpty()) {
                    for (RecommendItem item : list) {
                        item.setBasis("RANK");
                        item.setQueryRank(rank);
                        item.setProbability(estimate(rank, item.getMinRank()));
                        item.setPrefNote(notes.get(i));
                    }
                    return list;
                }
            }
        }

        // 位次路线走不通：2017–2022 有相当一部分省份既没有最低位次，
        // 也没有一分一段表，只能退到按分数区间筛。
        if (score != null && score > 0) {
            for (int i = 0; i < attempts.size(); i++) {
                int[] a = attempts.get(i);
                List<RecommendItem> list = recommendMapper.recommendByScore(
                        provinceId, dtYear, subjectId, score,
                        score - SCORE_DOWN, score + SCORE_UP, limit,
                        a[0] == 1 ? cities : null, a[1] == 1 ? majors : null);
                if (!list.isEmpty()) {
                    for (RecommendItem item : list) {
                        item.setBasis("SCORE");
                        item.setProbability(estimateByScore(score, item.getMinScore()));
                        item.setPrefNote(notes.get(i));
                    }
                    return list;
                }
            }
        }
        return Collections.emptyList();
    }

    /** "贵阳,成都" / "计算机 软件" 这类输入拆成多个关键词：最多 8 个、单个最长 20 字，城市去掉末尾的"市" */
    private List<String> splitPref(String raw, boolean stripCitySuffix) {
        if (raw == null || raw.trim().isEmpty()) {
            return Collections.emptyList();
        }
        List<String> out = new ArrayList<>();
        for (String s : raw.split("[,，、;；/\\s]+")) {
            String t = s.trim();
            if (stripCitySuffix && t.length() > 2 && t.endsWith("市")) {
                t = t.substring(0, t.length() - 1);
            }
            if (t.isEmpty()) {
                continue;
            }
            if (t.length() > 20) {
                t = t.substring(0, 20);
            }
            if (!out.contains(t)) {
                out.add(t);
            }
            if (out.size() >= 8) {
                break;
            }
        }
        return out;
    }

    private int resolveRank(Integer provinceId, Integer dtYear, Integer subjectId, Integer score) {
        if (score == null) {
            return 0;
        }
        Integer rank = recommendMapper.findRankByScore(provinceId, dtYear, subjectId, score);
        return rank == null ? 0 : rank;
    }

    /**
     * 按位次差估录取概率：位次与院校最低位次持平时约 50%，
     * 每相差 10% 位次调整 10 个百分点，夹在 5 到 95 之间。
     */
    private BigDecimal estimate(int rank, Integer minRank) {
        if (minRank == null || minRank <= 0) {
            return BigDecimal.valueOf(50);
        }
        double diff = (minRank - rank) / (double) rank;
        double p = 50 + diff * 100;
        p = Math.max(5, Math.min(95, p));
        return BigDecimal.valueOf(p).setScale(1, RoundingMode.HALF_UP);
    }

    /**
     * 分数兜底的概率：最低分与考生分数持平约 50%，
     * 院校最低分每高出 1 分掉 4 个百分点，夹在 8 到 92 之间。
     * 分数比位次粗，上下限留得更保守。
     */
    private BigDecimal estimateByScore(int score, BigDecimal minScore) {
        if (minScore == null) {
            return BigDecimal.valueOf(50);
        }
        double p = 50 - (minScore.doubleValue() - score) * 4.0;
        p = Math.max(8, Math.min(92, p));
        return BigDecimal.valueOf(p).setScale(1, RoundingMode.HALF_UP);
    }
}
