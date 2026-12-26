@echo off
REM Victus.exe build karo (Windows) — PyInstaller onefile.
REM Output: dist\Victus.exe — isi folder me data\ banegi runtime par.
cd /d %~dp0
python -m pip install -e ".[dev]" pyinstaller keyring
python -m PyInstaller --clean --noconfirm victus.spec
echo.
echo Built: dist\Victus.exe
echo Victus.exe ko apne folder (jaise C:\Victus) me rakho aur double-click karo.
pause
