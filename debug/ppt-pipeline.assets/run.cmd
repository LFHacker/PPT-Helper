@echo off
rem run.cmd -- run pack scripts with any available interpreter (no hardcoded python path)
rem usage: run.cmd <script-relative-path> [args...]
setlocal enabledelayedexpansion
set "HERE=%~dp0"
set "SCRIPT=%~1"
if "%SCRIPT%"=="" (
  echo usage: run.cmd ^<script^> [args...]
  exit /b 2
)
shift
set "ARGS="
:collect
if "%~1"=="" goto run
set "ARGS=!ARGS! %~1"
shift
goto collect
:run
where py >nul 2>nul && (
  py -3 "%HERE%%SCRIPT%" !ARGS!
  exit /b !errorlevel!
)
where python >nul 2>nul && (
  python "%HERE%%SCRIPT%" !ARGS!
  exit /b !errorlevel!
)
if exist "%DSH_HOME%\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe" (
  "%DSH_HOME%\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe" "%HERE%%SCRIPT%" !ARGS!
  exit /b !errorlevel!
)
echo [run.cmd] Python 3.10+ not found. Install Python or set DSH_HOME.
exit /b 1
