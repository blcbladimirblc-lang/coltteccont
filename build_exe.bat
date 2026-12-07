@echo off
REM ==========================================================
REM  Genera dist\COLTTECCONT.exe (Windows 10/11, Python 3.11+ de python.org
REM  con la opción "tcl/tk and IDLE" marcada).
REM ==========================================================
cd /d %~dp0
if not exist .venv (
    py -3 -m venv .venv || goto :error
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements-dev.txt || goto :error
python -m pytest -q tests || goto :error
pyinstaller --noconfirm --clean --onefile --windowed --name COLTTECCONT ^
    --add-data "coltteccont\data;coltteccont\data" main.py || goto :error
echo.
echo Listo: dist\COLTTECCONT.exe
pause
exit /b 0
:error
echo Hubo un error. Revise los mensajes de arriba.
pause
exit /b 1
