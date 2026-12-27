@echo off
rem WP11c cells: start them, or go on with them after the laptop was off (double-click this file).
rem They run outside this window and keep the laptop awake. A second start does nothing.
cd /d "%~dp0..\.."
python tools\detach.py --log testbed\out\validation_v3\cells.log -- python tools\keepawake.py -- python -u testbed\validation\resume_cells.py
echo Started in the background. Its log: testbed\out\validation_v3\cells.log
%SystemRoot%\System32\timeout.exe /t 15
