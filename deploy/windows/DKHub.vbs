' Startet das DKHub-Symbol in der Taskleiste ohne Konsolenfenster.
Set fso = CreateObject("Scripting.FileSystemObject")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
command = "powershell.exe -NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File """ & dir & "\dkhub-control.ps1"""
CreateObject("WScript.Shell").Run command, 0, False
