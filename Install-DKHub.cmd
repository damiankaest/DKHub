@echo off
rem DKHub installieren: Assistent mit Fenster. Doppelklick genuegt.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0deploy\windows\Install-DKHub.ps1" %*
