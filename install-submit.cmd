@echo off
setlocal DisableDelayedExpansion
py -3 -c "import os, sys; sys.exit(os.name != 'nt' or sys.version_info < (3, 10))" >nul 2>&1
if not errorlevel 1 goto use_py
python -c "import os, sys; sys.exit(os.name != 'nt' or sys.version_info < (3, 10))" >nul 2>&1
if not errorlevel 1 goto use_python
python3 -c "import os, sys; sys.exit(os.name != 'nt' or sys.version_info < (3, 10))" >nul 2>&1
if not errorlevel 1 goto use_python3
echo Python 3.10 or newer is required. Install Python, then run this installer again. 1>&2
exit /b 1
:use_py
py -3 "%~dp0install-submit.py" %*
exit /b %errorlevel%
:use_python
python "%~dp0install-submit.py" %*
exit /b %errorlevel%
:use_python3
python3 "%~dp0install-submit.py" %*
exit /b %errorlevel%
