@echo off
setlocal
cd /d "%~dp0"
title SmartScheduler Build

echo ============================================================
echo  SmartScheduler - build single-file Windows executable
echo  Output: dist\SmartScheduler.exe
echo ============================================================
echo.

REM Step 1: check Python
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found. Install Python 3.10+ and add it to PATH.
    goto fail
)
python --version

REM Step 2: install dependencies only when they are actually missing.
REM This avoids needless pip reinstall/uninstall of already working packages.
echo.
echo [1/4] Checking dependencies...
python -c "import PySide6, openpyxl, reportlab, PyInstaller" >nul 2>&1
if errorlevel 1 (
    python -m pip install -r requirements.txt --disable-pip-version-check
    if errorlevel 1 (
        echo [ERROR] Dependency installation failed.
        goto fail
    )
) else (
    echo Dependencies already available.
)

REM Step 3: PyInstaller refreshes its own intermediates (--clean --noconfirm).
REM Existing dist\SmartScheduler.exe is overwritten in place; no manual deletion needed.
echo.
echo [2/4] Preparing build directories...
if not exist dist mkdir dist
if not exist build mkdir build

REM Step 4: syntax check before packaging
echo.
echo [3/4] Compiling Python sources...
python -m compileall -q src
if errorlevel 1 (
    echo [ERROR] Source code has syntax errors.
    goto fail
)

REM Step 5: PyInstaller onefile + windowed (no console window)
REM   --onefile       : single exe, double-click to run
REM   --windowed      : no black console window
REM   --icon          : embedded application icon
REM   --add-data      : read-only resources bundled (located via resource_path / sys._MEIPASS)
REM   --distpath / --workpath / --specpath : keep intermediates under build\
REM   --hidden-import : dynamically used Qt submodules
echo.
echo [4/4] Packaging, please wait (first build may take 1-3 minutes)...
python -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name SmartScheduler ^
  --icon "%~dp0src\assets\app.ico" ^
  --add-data "%~dp0src\assets;assets" ^
  --add-data "%~dp0src\data\templates;templates" ^
  --hidden-import PySide6.QtSvg ^
  --hidden-import PySide6.QtCore ^
  --hidden-import PySide6.QtGui ^
  --hidden-import PySide6.QtWidgets ^
  --paths "%~dp0src" ^
  --distpath "%~dp0dist" --workpath "%~dp0build\pyi_work" --specpath "%~dp0build" ^
  "%~dp0src\main.py"
if errorlevel 1 (
    echo [ERROR] PyInstaller failed. See log above.
    goto fail
)

if not exist dist\SmartScheduler.exe (
    echo [ERROR] Build finished but dist\SmartScheduler.exe is missing.
    goto fail
)

echo.
echo ============================================================
echo  Done: %~dp0dist\SmartScheduler.exe
echo  Data (SQLite / exports / logs) is stored in the sibling data\ folder.
echo ============================================================
goto done

:fail
echo.
echo Build failed. Fix the error above and run this script again.
exit /b 1

:done
endlocal
exit /b 0
