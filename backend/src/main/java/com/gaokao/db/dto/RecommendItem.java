package com.gaokao.db.dto;

import lombok.Data;

import java.math.BigDecimal;

/**
 * 推荐结果项，对应页面上一张志愿卡片。
 */
@Data
public class RecommendItem {

    private Integer schoolId;
    private String schoolName;
    private String city;
    private Integer is985;
    private Integer is211;
    private Integer majorId;
    private String majorName;
    private Integer dtYear;
    private BigDecimal minScore;
    private Integer minRank;
    private Integer admitCount;
    /** CHONG / WEN / BAO */
    private String tier;
    /** 录取概率百分比，按位次差或分数差估算 */
    private BigDecimal probability;
    /** 这次是按位次筛的（RANK）还是分数兜底（SCORE） */
    private String basis;
    /** 本次检索实际用的位次：传分数时由一分一段换算得到，页面上直接给考生看 */
    private Integer queryRank;
    /** 档案偏好（城市 / 专业）在本次推荐里的生效情况，未传偏好时为空 */
    private String prefNote;
}
