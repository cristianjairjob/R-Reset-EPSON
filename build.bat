@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "CHECK=import sys,struct;sys.exit(0 if sys.version_info >= (3,10) and struct.calcsize('P')==8 else 1)"
python -c "%CHECK%" >nul 2>&1
if not errorlevel 1 (
  set "BOOT=python"
  goto runtime_found
)
py -3 -c "%CHECK%" >nul 2>&1
if not errorlevel 1 (
  set "BOOT=py -3"
  goto runtime_found
)
echo No hay Python 3.10 o superior de 64 bits. Use GitHub Actions para compilar sin instalar Python.
exit /b 1

:runtime_found
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -c "%CHECK%" >nul 2>&1
  if errorlevel 1 rmdir /s /q ".venv"
)
if not exist ".venv\Scripts\python.exe" (
  %BOOT% -m venv .venv
  if errorlevel 1 exit /b 1
)
set "VPY=.venv\Scripts\python.exe"
"%VPY%" -m pip install --disable-pip-version-check -r requirements-build.txt
if errorlevel 1 exit /b 1
"%VPY%" -m unittest discover -s tests -v
if errorlevel 1 exit /b 1
"%VPY%" engine\fetch.py
if errorlevel 1 exit /b 1
if exist "dist" rmdir /s /q "dist"
"%VPY%" -m PyInstaller --noconfirm --clean --noupx --onefile --windowed --name R-Reset --icon "assets\app.ico" --add-data "assets;assets" --collect-all pymupdf --hidden-import fitz --hidden-import win32print --hidden-import win32gui --hidden-import pythoncom --hidden-import win32com.client --collect-data docx --hidden-import olefile app.py
if errorlevel 1 exit /b 1
mkdir "dist\engine"
if errorlevel 1 exit /b 1
for %%F in (ewr.exe database.json LICENSE.txt) do (
  copy /y "engine\%%F" "dist\engine\%%F" >nul
  if errorlevel 1 exit /b 1
)
for %%F in (NOTICE NOTICE.txt third-party-notices.txt) do (
  if exist "engine\%%F" copy /y "engine\%%F" "dist\engine\%%F" >nul
)
copy /y "README.md" "dist\README.md" >nul
if errorlevel 1 exit /b 1
copy /y "CREDITOS.md" "dist\CREDITOS.md" >nul
if errorlevel 1 exit /b 1
"%VPY%" package_notices.py
if errorlevel 1 exit /b 1
powershell -NoProfile -Command "Compress-Archive -Path dist/* -DestinationPath R-Reset-EPSON-Windows.zip -Force"
if errorlevel 1 exit /b 1
echo Generados: dist\R-Reset.exe y R-Reset-EPSON-Windows.zip.
exit /b 0
