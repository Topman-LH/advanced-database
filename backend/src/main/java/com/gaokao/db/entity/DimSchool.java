package com.gaokao.db.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.time.LocalDateTime;

@Data
@TableName("dim_school")
public class DimSchool {

    private Integer id;
    private String schoolName;
    private Integer provinceId;
    private String city;
    private String schoolType;
    private String nature;
    private String level;
    private Integer is985;
    private Integer is211;
    private Integer isDoubleFirst;
    private String intro;
    private LocalDateTime createTime;
    private LocalDateTime updateTime;
}
