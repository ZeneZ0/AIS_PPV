@echo off
cd /d "%~dp0"
docker compose exec -T api python -m scripts.check
if errorlevel 1 goto failed
docker compose exec -T api python -m scripts.load
:failed
pause
