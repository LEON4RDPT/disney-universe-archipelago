@echo off
rem ============================================================================
rem  Disney Universe - Archipelago mod: fullscreen, Archipelago logs
rem    window : borderless fullscreen (screen-sized window, overlay works; DU_WINDOWED=0 = exclusive)
rem    console: only Archipelago messages (X sent Y to Z) + warnings/errors
rem             (full logs still in logs\<date_time>\: events.txt, bridge.txt)
rem  Starts the Archipelago bridge (background, same console) and the game.
rem  Server / slot / password / game folder: runs\server.txt
rem  Closing the game also stops the bridge.
rem ============================================================================
setlocal EnableDelayedExpansion
cd /d "%~dp0.."
rem Python: the bundled one from a release (python\python.exe) if present, else the one on PATH
set "PY=python"
if exist "python\python.exe" set "PY=%CD%\python\python.exe"

set "CFG=%~dp0server.txt"
if not exist "!CFG!" (
    copy /y "%~dp0server.example.txt" "!CFG!" >nul
    echo [SETUP] Created runs\server.txt - put your server ip, port and slot in it, then run again.
    start "" notepad "!CFG!"
    goto :fail
)

set "IP=" & set "PORT=" & set "SLOT=" & set "PASSWORD=" & set "GAME_DIR="
for /f "usebackq eol=# tokens=1,* delims==" %%A in ("!CFG!") do (
    set "K=%%A" & set "K=!K: =!"
    set "V=%%B"
    for /f "tokens=* delims= " %%v in ("!V!") do set "V=%%v"
    if /i "!K!"=="ip"       set "IP=!V!"
    if /i "!K!"=="port"     set "PORT=!V!"
    if /i "!K!"=="slot"     set "SLOT=!V!"
    if /i "!K!"=="password" set "PASSWORD=!V!"
    if /i "!K!"=="game_dir" set "GAME_DIR=!V!"
)
if not defined IP   ( echo [ERROR] runs\server.txt: "ip" is empty   & goto :fail )
if not defined PORT ( echo [ERROR] runs\server.txt: "port" is empty & goto :fail )
if not defined SLOT ( echo [ERROR] runs\server.txt: "slot" is empty & goto :fail )
if not defined GAME_DIR set "GAME_DIR=C:\Program Files (x86)\Steam\steamapps\common\Disney Universe"
set "URI=ws://!IP!:!PORT!"

chcp 65001 >nul
title Disney Universe - fullscreen, Archipelago logs (!URI!)
echo Server: !URI!   Slot: !SLOT!
echo Game:   !GAME_DIR!
echo.

rem stop a bridge left running by a previous session
call :stop_bridge

rem --- console mode (read by the bridge too, so set before it starts) ---
set "DU_CONSOLE=checks"

rem --- logs: new folder per run, logs\<date_time>\ (shared by the mod and the bridge) ---
for /f "delims=" %%T in ('powershell -NoProfile -Command "Get-Date -Format yyyy-MM-dd_HH-mm-ss"') do set "DU_LOG_STAMP=%%T"
echo Logs:   logs\!DU_LOG_STAMP!\

rem --- Archipelago bridge: background, same console ---
if defined PASSWORD (
    start "" /b "!PY!" ap\bridge.py "!URI!" "!SLOT!" "!PASSWORD!"
) else (
    start "" /b "!PY!" ap\bridge.py "!URI!" "!SLOT!"
)

rem --- mod + game: foreground ---
set "DU_GAME_DIR=!GAME_DIR!"
set "DU_WINDOWED=borderless"
set "DU_CONSOLE=checks"
"!PY!" -I client\events.py

call :stop_bridge
echo.
echo Game closed (bridge stopped). Press any key to exit.
pause >nul
exit /b 0

:stop_bridge
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name like 'python%%'\" | Where-Object { $_.CommandLine -like '*ap\bridge.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >nul 2>&1
exit /b 0

:fail
pause
exit /b 1
