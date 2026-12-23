@echo off
chcp 65001 >nul
cd /d "%~dp0"
where node >nul 2>nul
if errorlevel 1 (
  python serve.py
) else (
  node serve.mjs %*
)
pause
