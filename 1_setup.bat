@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
echo === Установка проекта ===
set PY=
where python >nul 2>nul && set PY=python
if not defined PY where py >nul 2>nul && set PY=py
if not defined PY if exist "%USERPROFILE%\anaconda3\python.exe" set PY="%USERPROFILE%\anaconda3\python.exe"
if not defined PY if exist "%ProgramData%\anaconda3\python.exe" set PY="%ProgramData%\anaconda3\python.exe"
if not defined PY (
  echo Python не найден. Установите его с python.org, отметив "Add python.exe to PATH", и запустите снова.
  pause
  exit /b 1
)
%PY% -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install -q --upgrade pip
pip install -q -r requirements.txt
if not exist .env (
  >.env echo # Заполните три пустые строки и сохраните файл. Он никуда не отправляется.
  >>.env echo # 1. Токен бота от @BotFather
  >>.env echo TELEGRAM_BOT_TOKEN=
  >>.env echo # 2. Запустите 2_chat_id.bat и вставьте сюда число
  >>.env echo TELEGRAM_CHAT_ID=
  >>.env echo # 3. Ключ Gemini: aistudio.google.com, кнопка Get API key
  >>.env echo LLM_API_KEY=
  >>.env echo LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
  >>.env echo LLM_MODEL=auto
)
echo.
echo === Проверка: сводка без нейросети ===
python main.py --dry-run --no-llm
echo.
echo === Тесты ===
python -m pytest -q
echo.
echo Готово. Сейчас откроется файл .env: вставьте токен бота и ключ нейросети, сохраните.
notepad .env
pause
