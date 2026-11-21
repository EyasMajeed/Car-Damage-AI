@echo off
rem AI Plus Group 17 - Data Engineering: fast sedan review (one key per photo).
cd /d "%~dp0"
echo.
echo  Sedan review - every decision is saved immediately to
echo  07_Dataset_Handover\Sedan_Review_Decisions\Sedan_Review_Decisions.csv
echo.
set "NAME="
set /p NAME= Your name:
if "%NAME%"=="" (echo A name is required. & pause & exit /b 1)
set "OF="
set /p OF= How many reviewers share the queue? [1]:
if "%OF%"=="" set OF=1
set "PART=1"
if not "%OF%"=="1" set /p PART= Your part number (1 to %OF%):
".venv\Scripts\python.exe" "03_Notebooks_and_Scripts\Data_Engineering_Package\sedan_review_app.py" --reviewer "%NAME%" --part %PART% --of %OF%
pause
