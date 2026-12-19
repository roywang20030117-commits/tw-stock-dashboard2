@echo off
chcp 65001 >nul
cd /d "%~dp0"
title 台股族群看盤與多空技術分析戰情室
echo 正在啟動看盤軟體，請稍候...
start python stock_viewer.py
exit
