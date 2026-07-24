@echo off
REM ============================================================
REM  mAARifa BQE - PRE-DEPLOYMENT BACKUP
REM  Run this on the SERVER before replacing any files.
REM  Read-only: it copies, it never modifies the live folder.
REM ============================================================
setlocal

set APPDIR=C:\Business_Quotation_Engine
set STAMP=%DATE:~-4%%DATE:~3,2%%DATE:~0,2%_%TIME:~0,2%%TIME:~3,2%
set STAMP=%STAMP: =0%
set DEST=C:\BQE_Backups\backup_%STAMP%

echo.
echo   mAARifa BQE - pre-deployment backup
echo   ---------------------------------------------
echo   Source : %APPDIR%
echo   Backup : %DEST%
echo.

if not exist "%APPDIR%" (
  echo   [X] %APPDIR% not found.
  echo       Edit APPDIR at the top of this file to the correct path.
  echo.
  pause
  exit /b 1
)

echo   Copying application folder...
robocopy "%APPDIR%" "%DEST%" /E /R:1 /W:1 /NFL /NDL /NJH /NJS >nul
if errorlevel 8 (
  echo   [X] Backup FAILED. Do not deploy.
  echo.
  pause
  exit /b 1
)

echo.
echo   [OK] Backup complete.
echo.
echo   Database files saved:
if exist "%DEST%\db" (
  dir /b "%DEST%\db\*.sqlite" 2>nul
  dir /b "%DEST%\db\*.db" 2>nul
) else (
  echo        (no db folder found - check this is the right path)
)
echo.
echo   To roll back later, stop the service and copy
echo   %DEST% back over %APPDIR%.
echo.
echo   You may now deploy. Replace individual files only.
echo   Do NOT copy the db folder from the test package.
echo.
pause
