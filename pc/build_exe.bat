@echo off
echo Building "Easy Power.exe" ...
py -3 -m pip install -r requirements.txt pyinstaller
py -3 -m PyInstaller --noconsole --onefile --name "Easy Power" --icon assets\icon.ico --version-file version_info.txt --collect-all customtkinter --hidden-import pystray._win32 --hidden-import qrcode.image.pil --hidden-import service easy_power.py
echo.
echo Klaar! Je bestand staat in: dist\Easy Power.exe
pause
