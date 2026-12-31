@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PYEXE=python"
where py >nul 2>nul
if not errorlevel 1 set "PYEXE=py -3"
%PYEXE% start.py %*
if errorlevel 1 pause
