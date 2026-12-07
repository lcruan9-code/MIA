@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
title MIA - Parar

echo.
echo  Parando a MIA...
echo.

call :matar 8090 "Agente"
call :matar 3010 "Chat"
call :matar 8080 "Worker Java"

echo.
echo  Pronto.
echo.
pause
exit /b 0

:matar
set "PORTA=%~1"
set "NOME=%~2"
set "ACHOU="
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /R /C:":%PORTA% .*LISTENING"') do (
    if not "%%P"=="0" (
        taskkill /PID %%P /T /F >nul 2>&1
        set "ACHOU=1"
    )
)
if defined ACHOU (
    echo  [ok] %NOME% ^(porta %PORTA%^) encerrado.
) else (
    echo  [--] %NOME% ^(porta %PORTA%^) nao estava rodando.
)
exit /b 0