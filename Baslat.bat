@echo off
setlocal
cd /d "%~dp0"
if not exist "MainWindow.ui" (
 echo MainWindow.ui dosyasini Main.py ile ayni klasore koyun.
 goto failed
)
set "PYTHONUTF8=1"
if exist ".venv\Scripts\python.exe" goto local
py -3 -c "from PyQt5 import QtWidgets, uic" >nul 2>&1
if not errorlevel 1 (
 py -3 Main.py
 goto done
)
python -c "from PyQt5 import QtWidgets, uic" >nul 2>&1
if not errorlevel 1 (
 python Main.py
 goto done
)
echo Ilk acilista PyQt5 bu klasordeki .venv ortamina kurulacak.
echo Internet baglantisi gerekiyor.
py -3 -m venv .venv
if errorlevel 1 python -m venv .venv
if not exist ".venv\Scripts\python.exe" goto failed
:local
".venv\Scripts\python.exe" -c "from PyQt5 import QtWidgets, uic" >nul 2>&1
if errorlevel 1 (
 ".venv\Scripts\python.exe" -m pip install -r requirements.txt
 if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" Main.py
:done
if errorlevel 1 goto failed
exit /b 0
:failed
echo Baslatilamadi. Python 3 kurulumunu kontrol edin ve yukaridaki hatayi okuyun.
pause
exit /b 1
