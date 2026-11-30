@echo off
setlocal
cd /d "%~dp0"
title BioAccess - Servidor

echo ==========================================
echo   BioAccess - Sistema Inteligente
echo ==========================================
echo.

echo [1/3] Encendiendo MongoDB (contenedor mongo-dsi)...
docker start mongo-dsi >nul 2>&1
if errorlevel 1 (
    echo     No se pudo iniciar "mongo-dsi". Abre Docker Desktop si
    echo     MongoDB no esta en ejecucion. Continuando de todas formas...
) else (
    echo     MongoDB listo.
)
echo.

if not exist ".venv\Scripts\activate.bat" (
    echo [ERROR] No se encontro el entorno virtual .venv
    echo         Crealo primero: python -m venv .venv
    pause
    exit /b 1
)

echo [2/3] Activando entorno virtual y abriendo el navegador...
call ".venv\Scripts\activate.bat"
start "" /min cmd /c "timeout /t 5 /nobreak >nul & explorer http://127.0.0.1:8000/dashboard/"

echo [3/3] Iniciando servidor en http://127.0.0.1:8000
echo       Cierra esta ventana o pulsa Ctrl+C para detenerlo.
echo.
python -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000

echo.
echo El servidor se detuvo.
pause
endlocal
