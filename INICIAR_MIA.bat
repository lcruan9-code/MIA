@echo off
chcp 65001 >nul
setlocal
title MIA - Inicializador

set "RAIZ=%~dp0"
cd /d "%RAIZ%"

echo.
echo  ============================================
echo    MIA - Migracao Inteligente Adaptativa
echo  ============================================
echo.

REM ---------- 1. Chave do modelo ----------
if not exist "agent\.env" (
    copy "agent\.env.example" "agent\.env" >nul
    echo  [!] Criei o arquivo agent\.env a partir do exemplo.
    echo      Cole sua chave do OpenRouter em MIA_LLM_API_KEY e salve.
    echo.
    start /wait notepad "agent\.env"
)

findstr /C:"cole-sua-chave" "agent\.env" >nul 2>&1
if not errorlevel 1 (
    echo  [!] A chave do modelo ainda nao foi preenchida em agent\.env
    echo      A MIA sobe assim mesmo, mas nao responde ate a chave existir.
    echo.
)

REM ---------- 2. Ambiente Python ----------
if not exist "agent\.venv\Scripts\python.exe" (
    echo  [1/5] Criando ambiente Python isolado...
    py -m venv "agent\.venv"
    if errorlevel 1 (
        echo  [X] Falhou ao criar o ambiente Python. Python 3.11+ esta instalado?
        pause
        exit /b 1
    )
    "agent\.venv\Scripts\python.exe" -m pip install --quiet --upgrade pip
    "agent\.venv\Scripts\python.exe" -m pip install --quiet -r "agent\requirements.txt"
    echo        ambiente criado
) else (
    echo  [1/5] Ambiente Python OK
)

REM ---------- 3. Dependencias do chat ----------
if not exist "chat\node_modules\next" (
    echo  [2/5] Instalando dependencias do chat ^(pode demorar^)...
    pushd "chat"
    call npm install --silent
    popd
    echo        dependencias instaladas
) else (
    echo  [2/5] Dependencias do chat OK
)

REM ---------- 4. Build do worker-java ----------
echo  [3/5] Compilando worker-java ^(migrador-web-local^)...
pushd "..\Ruan\NETBENAS - COWORK\migrador-web-local\worker-java"
call build.bat
if errorlevel 1 (
    echo  [X] Build do worker-java falhou!
    popd
    pause
    exit /b 1
)
popd
echo        worker-java compilado

REM ---------- 5. Motor de migracao ----------
echo  [4/5] Conferindo o motor de migracao ^(worker-java :8080^)...
curl -s -m 3 -o nul http://127.0.0.1:8080/api/fila
if errorlevel 1 (
    echo        [!] O worker-java nao esta rodando. Iniciando...
    start "MIA - Worker Java" /D "..\Ruan\NETBENAS - COWORK\migrador-web-local\worker-java" cmd /k "run_worker.bat"
    echo        Aguardando o worker subir...
    timeout /t 5 /nobreak >nul
) else (
    echo        motor ja rodando
)

REM ---------- 6. Subir os servicos MIA ----------
echo  [5/5] Subindo a MIA...
start "MIA - Agente" /D "%RAIZ%agent" cmd /k ".venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8090"
start "MIA - Chat"   /D "%RAIZ%chat"  cmd /k "npm run dev"

echo.
echo  Aguardando o chat subir...
timeout /t 10 /nobreak >nul
start "" http://localhost:3010

echo.
echo  ============================================
echo    Chat.......: http://localhost:3010
echo    Agente.....: http://127.0.0.1:8090/health
echo    Worker.....: http://127.0.0.1:8080/api/fila
echo    Parar tudo.: PARAR_MIA.bat
echo  ============================================
echo.
echo  As janelas abertas sao os servicos. Fechar elas derruba a MIA.
echo.
pause