package com.gaokao.db.mapper;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import java.util.List;
import java.util.Map;

@Mapper
public interface SchoolMapper {

    List<Map<String, Object>> page(@Param("keyword") String keyword,
                                   @Param("nature") String nature,
                                   @Param("level") String level,
                                   @Param("schoolType") String schoolType,
                                   @Param("schoolProvinceId") Integer schoolProvinceId,
                                   @Param("is985") Integer is985,
                                   @Param("is211") Integer is211,
                                   @Param("isDyl") Integer isDyl,
                                   @Param("provinceId") Integer provinceId,
                                   @Param("year") Integer year,
                                   @Param("subjectId") Integer subjectId,
                                   @Param("sort") String sort,
                                   @Param("offset") int offset,
                                   @Param("size") int size);

    int count(@Param("keyword") String keyword,
              @Param("nature") String nature,
              @Param("level") String level,
              @Param("schoolType") String schoolType,
              @Param("schoolProvinceId") Integer schoolProvinceId,
              @Param("is985") Integer is985,
              @Param("is211") Integer is211,
              @Param("isDyl") Integer isDyl);

    Map<String, Object> detail(@Param("id") Integer id);

    List<Map<String, Object>> trend(@Param("id") Integer id,
                                    @Param("provinceId") Integer provinceId,
                                    @Param("subjectId") Integer subjectId);

    List<Map<String, Object>> majors(@Param("id") Integer id,
                                     @Param("provinceId") Integer provinceId,
                                     @Param("subjectId") Integer subjectId,
                                     @Param("year") Integer year);

    List<Map<String, Object>> provinceOptions();

    List<Map<String, Object>> typeOptions();

    /** 有经纬度的双一流院校，给地图打点用 */
    List<Map<String, Object>> mapPoints(@Param("provinceId") Integer provinceId,
                                        @Param("year") Integer year,
                                        @Param("subjectId") Integer subjectId);

    /** 顶部四个统计徽章 */
    Map<String, Object> badges(@Param("provinceId") Integer provinceId,
                               @Param("year") Integer year,
                               @Param("subjectId") Integer subjectId);
}
