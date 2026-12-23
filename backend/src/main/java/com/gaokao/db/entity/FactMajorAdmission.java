package com.gaokao.db.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.math.BigDecimal;

@Data
@TableName("fact_major_admission")
public class FactMajorAdmission {

    private Long id;
    private Integer dtYear;
    private Integer provinceId;
    private Integer subjectId;
    private Integer batchId;
    private Integer schoolId;
    private Integer majorId;
    private String majorGroup;
    private BigDecimal minScore;
    private BigDecimal avgScore;
    private Integer minRank;
    private Integer admitCount;
    private BigDecimal tuition;
}
