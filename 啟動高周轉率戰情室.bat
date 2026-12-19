@echo off
chcp 65001 >nul
title 台股高周轉率 & 量能暴增戰情室
echo 正在啟動 台股高周轉率 & 量暴增戰情室...
python "%~dp0turnover_widget.py"
pause
