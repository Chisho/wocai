@echo off
rem start.cmd - start Wocai with a double-click in File Explorer.
rem
rem A double-click opens a new console for this file. Wocai runs in that
rem console, so a change of VS Code project window does not close it. Do not
rem run this file in the integrated terminal of VS Code: that terminal is not
rem a separate console.
rem
rem This file runs start.ps1 with the execution policy Bypass. That policy
rem applies to that PowerShell process only. Nothing persistent changes. The
rem environment values (WOCAI_PORT and the others) go to start.ps1.
rem
rem Push Ctrl+C to stop Wocai. If Windows asks to end the batch job, answer Y.
rem
rem This file must have CRLF line endings: cmd.exe can read a label or a line
rem incorrectly with LF. The *.cmd rule in .gitattributes keeps CRLF.

rem No delayed expansion: an exclamation mark in a folder name must stay.
setlocal DisableDelayedExpansion

rem The full path: cmd.exe looks in the current folder before it looks in PATH.
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1"
set "CODE=%ERRORLEVEL%"

rem The pause keeps the final output visible, so that a user can read an error.
rem In a console, it waits for a key. When stdin is not a console (a test gives
rem it NUL), it reads the end of the input and stops at once. So this file
rem needs no environment variable for a test.
echo.
echo Push any key to close this window.
pause >nul
exit /b %CODE%
