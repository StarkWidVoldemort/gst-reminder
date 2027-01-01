@echo off
rem Updates this folder from GitHub. .env and your client data are not touched.
rem It runs from a temporary copy, because the update may replace this file.
if not "%~1"=="" goto main
copy /y "%~f0" "%TEMP%\gst-update.bat" >nul
"%TEMP%\gst-update.bat" "%~dp0."

:main
cd /d "%~1"
if not exist ".env" echo Put update.bat inside your gst-reminder folder. & goto end

set "PATH=%PATH%;%ProgramFiles%\Git\cmd"
where git >nul 2>&1 || winget install --id Git.Git -e
where git >nul 2>&1 || goto failed

copy /y .env .env.backup >nul
if exist data\gst.db copy /y data\gst.db data\gst.db.backup >nul

if not exist .git git init -q
git remote get-url origin >nul 2>&1 && goto fetch
set /p REPO=Paste your GitHub repository address and press Enter: 
git remote add origin "%REPO%" || goto failed

:fetch
git fetch origin HEAD || goto badfetch
git reset --hard FETCH_HEAD || goto failed
uv sync || goto failed
echo Updated.
goto end

:badfetch
git remote remove origin
:failed
echo Update failed. Send a screenshot of the message above.
:end
pause
exit /b
