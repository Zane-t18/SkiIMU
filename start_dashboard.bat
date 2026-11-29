@echo off
title SkiIMU dashboard - leave this window open (close it to stop the dashboard)
cd /d "%~dp0python"
echo Starting the SkiIMU dashboard. Your browser will open at http://localhost:8501
where py >nul 2>nul
if %errorlevel%==0 (py -3 -m streamlit run dashboard.py) else (python -m streamlit run dashboard.py)
pause
