@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist "dist\冰汽时代修改器.exe" (
    start "" "dist\冰汽时代修改器.exe"
) else (
    D:\python\python.exe trainer.py
)
