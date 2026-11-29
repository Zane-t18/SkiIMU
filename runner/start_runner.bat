@echo off
title SkiIMU runner - leave this window open
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (py -3 ski_runner.py) else (python ski_runner.py)
pause
