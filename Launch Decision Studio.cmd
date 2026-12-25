@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "LIBRARIAN_LAUNCH_ROOT=%~dp0"
rem A waiting cmd.exe must not hold a cwd handle inside a reviewed rename.
cd /d "%TEMP%" || exit /b 1

set "LIBRARIAN_PYTHON="
set "LIBRARIAN_PYTHON_ARGS="
py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 8) else 1)" >nul 2>nul
if not errorlevel 1 set "LIBRARIAN_PYTHON=py"
if defined LIBRARIAN_PYTHON set "LIBRARIAN_PYTHON_ARGS=-3"
if defined LIBRARIAN_PYTHON goto runtime_ready
python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 8) else 1)" >nul 2>nul
if errorlevel 1 goto python_missing
set "LIBRARIAN_PYTHON=python"

:runtime_ready
"%LIBRARIAN_PYTHON%" %LIBRARIAN_PYTHON_ARGS% "%LIBRARIAN_LAUNCH_ROOT%.wanderloots-llm-wiki\bootstrap\layout.py" check --root "%LIBRARIAN_LAUNCH_ROOT%."
if errorlevel 1 goto layout_failed
echo Launching Decision Studio for: "%LIBRARIAN_LAUNCH_ROOT%"
echo Keep this window open. The printed local URL means the listener is ready. Press Control-C to stop.
"%LIBRARIAN_PYTHON%" %LIBRARIAN_PYTHON_ARGS% "%LIBRARIAN_LAUNCH_ROOT%scripts\librarian_rail.py" --root "%LIBRARIAN_LAUNCH_ROOT%." --trigger interactive %*
exit /b %ERRORLEVEL%

:python_missing
echo Decision Studio needs Python 3.8 or later. Software updates need CPython 3.9.2-3.14.
exit /b 1

:layout_failed
echo Decision Studio stopped before launch. Inspect the layout result and preview its explicit repair.
exit /b 4
