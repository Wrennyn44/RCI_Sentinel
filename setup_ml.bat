@echo off
setlocal
cd /d "%~dp0"
if not defined DEBUG set "DEBUG=True"
set "PYTHON=python"
if exist ".venv\Scripts\python.exe" set "PYTHON=.venv\Scripts\python.exe"

"%PYTHON%" -c "import django, cryptography, joblib, pandas, sklearn" >nul 2>&1
if errorlevel 1 (
  echo Rebuilding broken or incomplete Python environment...
  where py >nul 2>nul
  if errorlevel 1 goto :error
  py -3.12 -m venv --clear .venv
  if errorlevel 1 goto :error
  set "PYTHON=.venv\Scripts\python.exe"
)
echo Installing ML dependencies...
"%PYTHON%" -m pip install -r requirements.txt
if errorlevel 1 goto :error
echo.
echo Training incident classifier...
"%PYTHON%" core\ml\train_model.py
if errorlevel 1 goto :error
echo.
echo Checking Django project...
"%PYTHON%" manage.py check
if errorlevel 1 goto :error
echo.
echo ML setup completed successfully.
echo Start the server with: "%PYTHON%" manage.py runserver
pause
exit /b 0
:error
echo.
echo ML setup failed. Read the error above.
pause
exit /b 1
