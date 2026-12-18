@echo off
rem T-062 (owner, D-075): double-click to back up the project to the USB flash drive labelled DorinAI.
chcp 65001 >nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\flash-backup.ps1" %*
