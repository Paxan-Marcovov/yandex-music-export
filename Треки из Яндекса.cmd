@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist lib\yandex_music (
  echo Первый запуск: ставлю библиотеки, это около минуты...
  python -m pip install -q --target lib -r requirements.txt || (pause & exit /b 1)
)
python -W ignore main.py
if errorlevel 1 pause
