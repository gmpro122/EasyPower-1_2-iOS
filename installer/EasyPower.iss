; Easy Power - Windows-installer (Inno Setup 6)
; Bouwen:  installer\build_installer.bat   (of de GitHub-workflow)
#define MyAppName "Easy Power"
#define MyAppVersion "1.1.0"
#define MyAppPublisher "Easy Power"
#define MyAppExeName "Easy Power.exe"

[Setup]
AppId={{49916EED-C5DA-4A06-BBCE-FB9EEA51DD06}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
VersionInfoVersion={#MyAppVersion}.0
VersionInfoDescription={#MyAppName} Setup
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=output
OutputBaseFilename=Easy-Power-Setup-{#MyAppVersion}
SetupIconFile=..\pc\assets\icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
WizardStyle=modern
WizardImageFile=wizard_large.bmp
WizardSmallImageFile=wizard_small.bmp
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=dialog
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "dutch"; MessagesFile: "compiler:Languages\Dutch.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
english.FirewallTask=Allow Easy Power through Windows Firewall (private networks) - needed for your phone
dutch.FirewallTask=Easy Power toestaan via Windows Firewall (privénetwerken) - nodig voor je telefoon
english.RemoveSettings=Do you also want to delete your Easy Power settings (including the pairing PIN)?
dutch.RemoveSettings=Wil je ook je Easy Power-instellingen (inclusief de koppelpincode) verwijderen?

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "firewall"; Description: "{cm:FirewallTask}"; GroupDescription: "{cm:AdditionalIcons}"; Check: IsAdminInstallMode

[Files]
Source: "..\pc\dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""{#MyAppName}"""; Flags: runhidden; Tasks: firewall
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall add rule name=""{#MyAppName}"" dir=in action=allow program=""{app}\{#MyAppExeName}"" profile=private enable=yes"; Flags: runhidden; Tasks: firewall
; achtergronddienst (als die al aan stond) opnieuw starten met de nieuwe versie
Filename: "{sys}\schtasks.exe"; Parameters: "/run /tn ""EasyPower Service"""; Flags: runhidden
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\schtasks.exe"; Parameters: "/end /tn ""EasyPower Service"""; Flags: runhidden; RunOnceId: "StopService"
Filename: "{sys}\schtasks.exe"; Parameters: "/delete /tn ""EasyPower Service"" /f"; Flags: runhidden; RunOnceId: "DelService"
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM ""{#MyAppExeName}"""; Flags: runhidden; RunOnceId: "StopApp"
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""{#MyAppName}"""; Flags: runhidden; RunOnceId: "DelFirewall"

[Code]
// Bij bijwerken: achtergronddienst en app stoppen, anders is "Easy Power.exe" in gebruik.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
begin
  Exec(ExpandConstant('{sys}\schtasks.exe'), '/end /tn "EasyPower Service"', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM "Easy Power.exe"', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Result := '';
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
  begin
    // "Starten met Windows" verwijderen (door de app zelf aangemaakt)
    RegDeleteValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', 'EasyPower');
    if MsgBox(CustomMessage('RemoveSettings'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      DelTree(ExpandConstant('{userappdata}\EasyPower'), True, True, True);
  end;
end;
