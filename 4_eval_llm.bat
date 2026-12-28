@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
call .venv\Scripts\activate.bat
python scripts\eval_llm.py --runs 5 > eval_result.txt 2>&1
type eval_result.txt
echo.
echo Результат сохранен в eval_result.txt
pause
