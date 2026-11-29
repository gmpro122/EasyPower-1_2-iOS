@echo off
setlocal
cd /d "%~dp0.."
echo === Stap 1/2: "Easy Power.exe" bouwen ===
cd pc
py -3 -m pip install -r requirements.txt pyinstaller || goto :err
py -3 -m PyInstaller --noconsole --onefile --name "Easy Power" --icon assets\icon.ico --version-file version_info.txt --collect-all customtkinter --hidden-import pystray._win32 --hidden-import qrcode.image.pil --hidden-import service easy_power.py || goto :err
cd ..
echo.
echo === Stap 2/2: installer bouwen (Inno Setup 6) ===
set ISCC=
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe
if exist "%LocalAppData%\Programs\Inno Setup 6\ISCC.exe" set ISCC=%LocalAppData%\Programs\Inno Setup 6\ISCC.exe
if "%ISCC%"=="" (
  echo Inno Setup 6 is niet geinstalleerd. Download het gratis op https://jrsoftware.org/isdl.php en draai dit bestand opnieuw.
  goto :err
)
"%ISCC%" installer\EasyPower.iss || goto :err
echo.
echo Klaar! Je installer staat in: installer\output
explorer installer\output
pause
exit /b 0
:err
echo.
echo Er ging iets mis - zie de meldingen hierboven.
pause
exit /b 1
