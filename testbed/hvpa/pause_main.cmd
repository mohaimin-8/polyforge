@echo off
rem WP17 main runs: hold them after the present run, or let them go on (double-click this file).
cd /d "%~dp0..\.."
if exist testbed\out\hvpa\PAUSE (
  del testbed\out\hvpa\PAUSE
  echo Going on: the next run starts in about five minutes.
) else (
  type nul > testbed\out\hvpa\PAUSE
  echo Paused: no new run starts. The present one still ends, within an hour. Double-click again to go on.
)
%SystemRoot%\System32\timeout.exe /t 15
