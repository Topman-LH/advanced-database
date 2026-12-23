#!/usr/bin/env bash
# 把 staging TSV 导入 gaokao_db
# 用法: bash tools/load_staging.sh
set -u
MYSQL="/c/Program Files/MySQL/MySQL Server 8.0/bin/mysql.exe"
DB=gaokao_db
DIR="D:/workbuddy/database/data/staging"
CONN=(-uroot -p123456 -h127.0.0.1 --default-character-set=utf8mb4 --local-infile=1)

echo "== 导入前参数 =="
"$MYSQL" "${CONN[@]}" -N -e "SET GLOBAL local_infile=1;
SET GLOBAL innodb_flush_log_at_trx_commit=2;
SELECT @@local_infile, @@innodb_flush_log_at_trx_commit;" 2>/dev/null

load() {
  local file="$1" table="$2" cols="$3"
  echo -n "  $table ... "
  local t0=$(date +%s)
  "$MYSQL" "${CONN[@]}" "$DB" 2>/dev/null <<SQL
SET unique_checks=0;
SET foreign_key_checks=0;
LOAD DATA LOCAL INFILE '$DIR/$file'
IGNORE INTO TABLE $table
CHARACTER SET utf8mb4
FIELDS TERMINATED BY '\t' ESCAPED BY '\\'
LINES TERMINATED BY '\r\n'
IGNORE 1 LINES
($cols);
SQL
  local t1=$(date +%s)
  local n=$("$MYSQL" "${CONN[@]}" -N "$DB" -e "SELECT COUNT(*) FROM $table" 2>/dev/null)
  echo "累计 $n 行，$((t1-t0)) 秒"
}

echo "== 维度表 =="
load dim_province.tsv      dim_province      "id,province_name,province_code,region"
load dim_subject.tsv       dim_subject       "id,subject_name,subject_code,category"
load dim_batch.tsv         dim_batch         "id,batch_name,batch_code,level"
load dim_school.tsv        dim_school        "id,school_name,province_id,city,nature,is_985,is_211"
load dim_major.tsv         dim_major         "id,major_name,category,discipline,duration"
load dim_score_rank.tsv    dim_score_rank    "id,province_id,dt_year,subject_id,score,rank_no,same_score_count"

echo "== 事实表 =="
load fact_major_admission.tsv  fact_major_admission \
  "id,dt_year,province_id,subject_id,batch_id,school_id,major_id,major_group,min_score,min_rank,avg_score,admit_count,tuition"
load fact_enrollment_plan.tsv  fact_enrollment_plan \
  "id,dt_year,province_id,subject_id,batch_id,school_id,major_id,major_group,plan_count,tuition"
load fact_school_admission.tsv fact_school_admission \
  "id,dt_year,province_id,subject_id,batch_id,school_id,min_score,min_rank,admit_count"

echo "== 汇总 =="
"$MYSQL" "${CONN[@]}" -N "$DB" -e "
SELECT 'fact_major_admission', COUNT(*) FROM fact_major_admission
UNION ALL SELECT 'fact_enrollment_plan', COUNT(*) FROM fact_enrollment_plan
UNION ALL SELECT 'fact_school_admission', COUNT(*) FROM fact_school_admission
UNION ALL SELECT 'dim_school', COUNT(*) FROM dim_school
UNION ALL SELECT 'dim_major', COUNT(*) FROM dim_major
UNION ALL SELECT 'dim_score_rank', COUNT(*) FROM dim_score_rank;" 2>/dev/null

echo "== 恢复参数 =="
"$MYSQL" "${CONN[@]}" -N -e "SET GLOBAL innodb_flush_log_at_trx_commit=1;
SELECT @@innodb_flush_log_at_trx_commit;" 2>/dev/null
