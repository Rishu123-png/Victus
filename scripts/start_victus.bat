@echo off
setlocal
set ROOT=%~dp0..
cd /d %ROOT%
set PYTHONPATH=src
if "%VICTUS_DB_PATH%"=="" set VICTUS_DB_PATH=./data/victus.db
if "%VICTUS_WORKSPACE_ROOT%"=="" set VICTUS_WORKSPACE_ROOT=%CD%
echo Starting Victus on http://127.0.0.1:8787 ...
python -m victus.cli serve --host 127.0.0.1 --port 8787
