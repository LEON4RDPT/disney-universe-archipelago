@echo off
rem reset_save.bat - TESTING: apaga o autosave do jogo para o proximo arranque nascer perfil novo.
rem   - o save antigo fica GUARDADO em <mod>\saves\<timestamp>\ (nao e apagado);
rem   - varre TODAS as entradas AUTOSAVE_00000000* - inclui os backups experimentais
rem     (AUTOSAVE_00000000.*_backup) que faziam o enumerador do jogo falhar no load;
rem   - a pasta NAO e recriada: sem nada la = o jogo arranca como instalacao nova e cria/grava o
rem     save normalmente. (Pasta VAZIA no lugar da = "O arquivo nao pode ser carregado ...
rem     Continuar sem salvar?" e o jogo deixa de GRAVAR - observado 2026-11-11; nao usar.)
rem   - o jogo tem de estar FECHADO (recusa se o DisneyUPC.exe estiver a correr).
rem Parametro opcional de ambiente DU_SAVE_DIR = override da pasta de save (para testes do proprio .bat).
setlocal

tasklist /FI "IMAGENAME eq DisneyUPC.exe" 2>nul | find /I "DisneyUPC.exe" >nul
if not errorlevel 1 (
    echo [ERRO] O jogo ^(DisneyUPC.exe^) esta a correr - fecha-o primeiro.
    pause
    exit /b 1
)

if not defined DU_SAVE_DIR set "DU_SAVE_DIR=%USERPROFILE%\Documents\My Games\Disney Interactive Studios\Disney Universe"
set "SAVE_DIR=%DU_SAVE_DIR%"
set "AUTOSAVE=%SAVE_DIR%\AUTOSAVE_00000000"

if not exist "%AUTOSAVE%" (
    if not exist "%SAVE_DIR%\AUTOSAVE_00000000*" (
        echo [OK] Nao ha autosave nem backups em "%SAVE_DIR%" - ja estas com perfil novo.
        pause
        exit /b 0
    )
)

for /f "usebackq delims=" %%i in (`powershell -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss"`) do set "TS=%%i"
set "DEST=%~dp0saves\%TS%"

echo A guardar TUDO o que e AUTOSAVE_00000000* em "%DEST%" ...
rem varre o AUTOSAVE principal E os backups experimentais (AUTOSAVE_00000000.*_backup): entradas
rem sujas no diretorio fazem o enumerador do jogo tentar carrega-las e dar
rem "O arquivo nao pode ser carregado ... Continuar sem salvar?" - deixar o diretorio LIMPO.
powershell -NoProfile -Command "$ErrorActionPreference='Stop'; New-Item -ItemType Directory -Force -Path '%DEST%' | Out-Null; Get-ChildItem -LiteralPath '%SAVE_DIR%' -Force | Where-Object { $_.Name -like 'AUTOSAVE_00000000*' } | ForEach-Object { Move-Item -LiteralPath $_.FullName -Destination '%DEST%' }"
if errorlevel 1 (
    echo [ERRO] Falhou o movimento do save ^(em uso^).
    pause
    exit /b 1
)

echo.
echo [OK] Diretorio de save limpo ^(so resta o steam_autocloud.vdf, que e do Steam^).
echo      tudo guardado : "%DEST%"
echo      para repor     : move as pastas de volta para "%SAVE_DIR%"
echo      AVISO          : nao ha copia na Steam Cloud - "%DEST%" e o UNICO backup.
pause
exit /b 0
