@echo off
rem Запуск бота под Windows (например, в Планировщике задач при входе в систему)
cd /d %~dp0
call .venv\Scripts\activate
python bot.py
