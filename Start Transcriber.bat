@echo off
title Lecture transcriber
cd /d "%~dp0"
venv\Scripts\python.exe -m app
if errorlevel 1 pause
