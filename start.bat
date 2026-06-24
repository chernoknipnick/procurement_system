@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
title Запуск системы закупок МТР/ПКИ

rem ============================================================================
rem  Запуск всего стека «в один клик» для демонстрации/защиты ВКР.
rem  Поднимает Docker (Django + PostgreSQL + Redis + Celery + Ollama + nginx),
rem  ждёт готовности веб-приложения и открывает браузер.
rem  Опционально запускает Apache (XAMPP) для HTTP-сервиса 1С.
rem ============================================================================

cd /d "%~dp0"

echo.
echo  ===  Запуск системы управления закупками МТР/ПКИ  ===
echo.

rem --- 1. Проверка, запущен ли Docker ----------------------------------------
echo  [1/4] Проверка Docker...
docker info >nul 2>&1
if errorlevel 1 (
    echo        Docker не запущен. Запускаю Docker Desktop...
    start "" "C:\Program Files\Docker\Docker\Docker Desktop.exe"
    echo        Ожидание запуска Docker (до 120 сек^)...
    set /a _tries=0
    :wait_docker
    timeout /t 5 /nobreak >nul
    docker info >nul 2>&1
    if not errorlevel 1 goto docker_ready
    set /a _tries+=1
    if !_tries! geq 24 (
        echo  [ОШИБКА] Docker не запустился за 120 сек. Запустите Docker Desktop вручную и повторите.
        pause
        exit /b 1
    )
    goto wait_docker
)
:docker_ready
echo        Docker готов.

rem --- 2. Поднятие контейнеров -----------------------------------------------
echo  [2/4] Поднятие контейнеров (docker compose up -d^)...
docker compose up -d
if errorlevel 1 (
    echo  [ОШИБКА] Не удалось поднять контейнеры. Смотрите вывод выше.
    pause
    exit /b 1
)

rem --- 3. Ожидание готовности веб-приложения ---------------------------------
echo  [3/4] Ожидание готовности веб-приложения...
set /a _tries=0
:wait_web
curl -s -o nul -w "%%{http_code}" http://localhost:8000/admin/login/ 2>nul | findstr "200" >nul
if not errorlevel 1 goto web_ready
timeout /t 3 /nobreak >nul
set /a _tries+=1
if !_tries! geq 40 (
    echo  [ПРЕДУПРЕЖДЕНИЕ] Веб-приложение не ответило за ~120 сек.
    echo        Возможно, ещё идёт миграция/сборка. Откройте http://localhost:8000 вручную чуть позже.
    goto open_apache
)
goto wait_web
:web_ready
echo        Веб-приложение отвечает.

rem --- 4. Опционально: Apache (XAMPP) для 1С ---------------------------------
:open_apache
echo  [4/4] Запуск Apache (XAMPP) для HTTP-сервиса 1С...
if exist "C:\xampp\apache\bin\httpd.exe" (
    tasklist /fi "imagename eq httpd.exe" 2>nul | findstr /i httpd.exe >nul
    if errorlevel 1 (
        start "" "C:\xampp\apache\bin\httpd.exe"
        echo        Apache запущен.
    ) else (
        echo        Apache уже работает.
    )
) else (
    echo        XAMPP не найден по C:\xampp — пропуск (обмен с 1С работает только при запущенном Apache^).
)

rem --- Открыть браузер --------------------------------------------------------
echo.
echo  Система запущена. Открываю браузер: http://localhost:8000
start "" "http://localhost:8000"

echo.
echo  Готово. Для остановки запустите stop.bat
echo.
timeout /t 6 /nobreak >nul
endlocal
