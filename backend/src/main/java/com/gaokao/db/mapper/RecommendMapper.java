package com.gaokao.db.mapper;

import com.gaokao.db.dto.RecommendItem;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import java.util.List;

@Mapper
public interface RecommendMapper {

    /**
     * 按位次区间取冲稳保三档，每档取 perTier 条。
     * 一条 SQL 用窗口函数分档，避免三次往返。
     */
    List<RecommendItem> recommend(@Param("provinceId") Integer provinceId,
                                  @Param("dtYear") Integer dtYear,
                                  @Param("subjectId") Integer subjectId,
                                  @Param("rankNo") Integer rankNo,
                                  @Param("rankMin") Integer rankMin,
                                  @Param("rankMax") Integer rankMax,
                                  @Param("perTier") Integer perTier,
                                  @Param("cityPrefs") List<String> cityPrefs,
                                  @Param("majorPrefs") List<String> majorPrefs);

    /** 分数换算位次，查最近的一年一分一段 */
    Integer findRankByScore(@Param("provinceId") Integer provinceId,
                            @Param("dtYear") Integer dtYear,
                            @Param("subjectId") Integer subjectId,
                            @Param("score") Integer score);

    /**
     * 按分数区间取冲稳保。老数据（2017–2022 的部分省份）只有最低分、没有位次，
     * 一分一段表也是空的，位次路线走不通时用这条兜底。
     */
    List<RecommendItem> recommendByScore(@Param("provinceId") Integer provinceId,
                                        @Param("dtYear") Integer dtYear,
                                        @Param("subjectId") Integer subjectId,
                                        @Param("score") Integer score,
                                        @Param("scoreMin") Integer scoreMin,
                                        @Param("scoreMax") Integer scoreMax,
                                        @Param("perTier") Integer perTier,
                                        @Param("cityPrefs") List<String> cityPrefs,
                                        @Param("majorPrefs") List<String> majorPrefs);
}
