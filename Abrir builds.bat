@echo off
cd /d "%~dp0"
if not exist ".venv\listo" (
  echo Instalando por primera vez, espera un momento...
  if not exist ".venv\Scripts\python.exe" python -m venv .venv
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || (echo No se pudo instalar. Necesitas Python 3.10 o superior. ^& pause ^& exit /b 1)
  echo ok> ".venv\listo"
)
start "" ".venv\Scripts\pythonw.exe" app.py
