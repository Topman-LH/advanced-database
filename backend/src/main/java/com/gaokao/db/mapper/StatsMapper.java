package com.gaokao.db.mapper;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;
import org.apache.ibatis.annotations.Select;

import java.util.List;
import java.util.Map;

/**
 * 可视化用的聚合查询。
 * 全部走 fact_major_admission 的 (province_id, dt_year, subject_id) 前缀，
 * 命中索引后只扫当前省份当年当科类的那一小段，不做全表聚合。
 */
@Mapper
public interface StatsMapper {

    @Select("SELECT COUNT(*) AS total, COUNT(DISTINCT school_id) AS schools, "
            + "COUNT(DISTINCT major_id) AS majors, "
            + "ROUND(AVG(min_score), 1) AS avgScore, MAX(min_score) AS maxScore, MIN(min_score) AS minScore "
            + "FROM fact_major_admission "
            + "WHERE province_id = #{p} AND dt_year = #{y} AND subject_id = #{s}")
    Map<String, Object> overview(@Param("p") Integer provinceId,
                                 @Param("y") Integer year,
                                 @Param("s") Integer subjectId);

    // 先按数字外键聚合再关联维表取名：按字符串 GROUP BY 会落临时表，
    // 实测同一份数据从 168 ms 降到 33 ms。
    @Select("SELECT b.batch_name AS name, t.cnt FROM ("
            + "  SELECT batch_id, COUNT(*) AS cnt FROM fact_major_admission "
            + "  WHERE province_id = #{p} AND dt_year = #{y} AND subject_id = #{s} "
            + "  GROUP BY batch_id"
            + ") t JOIN dim_batch b ON b.id = t.batch_id ORDER BY t.cnt DESC")
    List<Map<String, Object>> batchDist(@Param("p") Integer provinceId,
                                        @Param("y") Integer year,
                                        @Param("s") Integer subjectId);

    @Select("SELECT FLOOR(min_score / 10) * 10 AS band, COUNT(*) AS cnt "
            + "FROM fact_major_admission "
            + "WHERE province_id = #{p} AND dt_year = #{y} AND subject_id = #{s} "
            + "  AND min_score IS NOT NULL AND min_score > 0 "
            + "GROUP BY band ORDER BY band")
    List<Map<String, Object>> scoreBand(@Param("p") Integer provinceId,
                                        @Param("y") Integer year,
                                        @Param("s") Integer subjectId);

    @Select("SELECT COALESCE(m.std_name, m.major_name) AS name, t.cnt FROM ("
            + "  SELECT major_id, COUNT(*) AS cnt FROM fact_major_admission "
            + "  WHERE province_id = #{p} AND dt_year = #{y} AND subject_id = #{s} "
            + "  GROUP BY major_id ORDER BY cnt DESC LIMIT 15"
            + ") t JOIN dim_major m ON m.id = t.major_id ORDER BY t.cnt DESC")
    List<Map<String, Object>> hotMajor(@Param("p") Integer provinceId,
                                       @Param("y") Integer year,
                                       @Param("s") Integer subjectId);

    @Select("SELECT dt_year AS yr, COUNT(*) AS cnt FROM fact_major_admission "
            + "WHERE province_id = #{p} AND subject_id = #{s} "
            + "GROUP BY dt_year ORDER BY dt_year")
    List<Map<String, Object>> yearTrend(@Param("p") Integer provinceId,
                                        @Param("s") Integer subjectId);

    @Select("SELECT s.school_name AS name, t.score, t.cnt FROM ("
            + "  SELECT school_id, MAX(min_score) AS score, COUNT(*) AS cnt FROM fact_major_admission "
            + "  WHERE province_id = #{p} AND dt_year = #{y} AND subject_id = #{s} AND min_score IS NOT NULL "
            + "  GROUP BY school_id ORDER BY score DESC LIMIT 10"
            + ") t JOIN dim_school s ON s.id = t.school_id ORDER BY t.score DESC")
    List<Map<String, Object>> topSchool(@Param("p") Integer provinceId,
                                        @Param("y") Integer year,
                                        @Param("s") Integer subjectId);

    @Select("SELECT id, subject_name FROM dim_subject ORDER BY id")
    List<Map<String, Object>> subjects();

    /** 某省某年实际有数据的科类，用来把下拉框里没数据的科类藏掉 */
    @Select("SELECT DISTINCT subject_id FROM fact_major_admission "
            + "WHERE province_id = #{p} AND dt_year = #{y} ORDER BY subject_id")
    List<Integer> subjectIds(@Param("p") Integer provinceId, @Param("y") Integer year);

    @Select("SELECT DISTINCT dt_year FROM fact_major_admission "
            + "WHERE province_id = #{p} ORDER BY dt_year")
    List<Integer> years(@Param("p") Integer provinceId);
}
