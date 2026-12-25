@echo off
rem WP17 main runs: start them, or go on with them after a reboot (double-click this file).
rem The guard runs outside this window and keeps the host awake. A second start does nothing.
cd /d "%~dp0..\.."
python tools\detach.py --log testbed\out\hvpa\main_guard.log -- python tools\keepawake.py -- python -u testbed\hvpa\main_guard.py --plan testbed\hvpa\main_plan.json --out testbed\out\hvpa\main
echo Started in the background. Its log: testbed\out\hvpa\main_guard.log
%SystemRoot%\System32\timeout.exe /t 15
