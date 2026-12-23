@echo off
rem Start local Redis 6379 for gaokao-db (cache for /api/stats and /api/reco)
cd /d "%~dp0redis"
start "redis-6379" /min redis-server.exe redis-gaokao.conf
echo Redis starting on 127.0.0.1:6379 ...
