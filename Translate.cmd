@echo off
setlocal EnableExtensions
cd /d "%~dp0"

REM One Windows launcher. With args = CLI. No args = guided menu.
REM GUI without a console: Translate.vbs (or menu option 1).

if not "%~1"=="" (
  py -3.12 -m translator %*
  if errorlevel 1 pause
  exit /b %ERRORLEVEL%
)

:menu
cls
echo PYTHON-Translate
echo ----------------
echo   1  Open GUI (no console)
echo   2  Translate (guided)
echo   3  OCR (guided)
echo   4  Help
echo   5  Self-check
echo   Q  Quit
echo.
set /p "CHOICE=Choice [1]: "
if "%CHOICE%"=="" set "CHOICE=1"
if /i "%CHOICE%"=="q" exit /b 0
if "%CHOICE%"=="1" goto gui
if "%CHOICE%"=="2" goto translate
if "%CHOICE%"=="3" goto ocr
if "%CHOICE%"=="4" goto help
if "%CHOICE%"=="5" goto selfcheck
echo Unknown choice.
pause
goto menu

:gui
start "" wscript //nologo "%~dp0Translate.vbs"
exit /b 0

:translate
echo.
echo Translate - blank path = screen snip. Defaults: el -^> en.
set /p "SRC=Text or file/folder path (blank = snip): "
set /p "FROM=From language code [el]: "
if "%FROM%"=="" set "FROM=el"
set /p "TO=To language code [en]: "
if "%TO%"=="" set "TO=en"
echo.
if "%SRC%"=="" (
  echo Snipping - draw a rectangle on screen.
  py -3.12 -m translator translate --snip --from %FROM% --to %TO%
) else if exist "%SRC%\" (
  py -3.12 -m translator translate -i "%SRC%" --from %FROM% --to %TO%
) else if exist "%SRC%" (
  py -3.12 -m translator translate -i "%SRC%" --from %FROM% --to %TO%
) else (
  py -3.12 -m translator translate "%SRC%" --from %FROM% --to %TO%
)
echo.
pause
goto menu

:ocr
echo.
set /p "IMG=Image path (blank = screen snip): "
echo.
if "%IMG%"=="" (
  echo Snipping - draw a rectangle on screen.
  py -3.12 -m translator ocr --snip
) else (
  py -3.12 -m translator ocr "%IMG%"
)
echo.
pause
goto menu

:help
py -3.12 -m translator help
echo.
echo Tip: Translate.cmd translate -i in.txt --from el --to en
echo      Double-click Translate.vbs for GUI with no console.
echo.
pause
goto menu

:selfcheck
py -3.12 -m translator self-check
echo.
pause
goto menu
