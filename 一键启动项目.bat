@echo off
chcp 65001 >nul
title 高考志愿系统 - 一键启动
cd /d "D:\workbuddy\gaokao_final\gaokao-db-delivery"

echo ============================================
echo   高考志愿系统 一键启动（MySQL 8.3 + Redis + 后端）
echo ============================================
echo.

echo [1/3] 启动 MySQL 8.3，端口 3309 ...
start "MySQL83-3309" /MIN "D:\workbuddy\mysql-8.3.0-winx64\bin\mysqld.exe" --defaults-file="D:\workbuddy\gaokao_final\gaokao-db-delivery\tools\mysql\my83.ini" --console

echo [2/3] 启动 Redis，端口 6379 ...
start "Redis-6379" /MIN "D:\workbuddy\gaokao_final\gaokao-db-delivery\tools\redis\redis-server.exe" "D:\workbuddy\gaokao_final\gaokao-db-delivery\tools\redis\redis-gaokao.conf"

echo 等待数据库就绪 8 秒 ...
timeout /t 8 /nobreak >nul

echo [3/3] 启动后端程序，端口 8080（必须用 JDK 21）...
set SPRING_DATASOURCE_URL=jdbc:mysql://127.0.0.1:3309/gaokao_db?useUnicode=true&characterEncoding=utf8&useSSL=false&serverTimezone=Asia/Shanghai&allowPublicKeyRetrieval=true&rewriteBatchedStatements=true
set AI_READONLY_URL=jdbc:mysql://127.0.0.1:3309/gaokao_db?useUnicode=true&characterEncoding=utf8&useSSL=false&serverTimezone=Asia/Shanghai&allowPublicKeyRetrieval=true&sessionVariables=transaction_read_only=ON
start "GaokaoApp-8080" /MIN "D:\computerApp\Java\jdk-21\bin\java.exe" -jar "D:\workbuddy\gaokao_final\gaokao-db-delivery\gaokao-db-1.0.0.jar"

echo.
echo 已发出启动命令，等约 15 秒后打开浏览器：http://localhost:8080/
echo Navicat 连接：gaokao-8.3-3309（127.0.0.1:3309 / root / 123456）
echo 注意：所有 SQL 都连 3309，不要连 3306。
echo.
pause
