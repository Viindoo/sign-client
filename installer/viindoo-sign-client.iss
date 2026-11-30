; Inno Setup script of Viindoo-Sign-Client-Setup.exe
; Build: ISCC.exe /DAppVersion=<version> installer\viindoo-sign-client.iss  (output: dist\)

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6F1D5A3E-8B7C-4E2A-9C41-5D0E7A9B2F36}
AppName=Viindoo Sign Client
AppVersion={#AppVersion}
AppPublisher=Viindoo
AppPublisherURL=https://viindoo.com
DefaultDirName={localappdata}\Programs\Viindoo Sign Client
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=Viindoo-Sign-Client-Setup
SetupIconFile=..\app\assets\icon.ico
UninstallDisplayIcon={app}\app\assets\icon.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Files]
Source: "..\app\*"; DestDir: "{app}\app"; Excludes: "__pycache__"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "..\install_script\*"; DestDir: "{app}\install_script"; Flags: recursesubdirs ignoreversion
Source: "..\uninstall_script\*"; DestDir: "{app}\uninstall_script"; Flags: recursesubdirs ignoreversion
Source: "..\main.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\version.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\requirements.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\run_hidden.vbs"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\bin.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{userprograms}\Viindoo Sign Client"; Filename: "{sys}\wscript.exe"; Parameters: """{app}\run_hidden.vbs"""; WorkingDir: "{app}"; IconFilename: "{app}\app\assets\icon.ico"
Name: "{userdesktop}\Viindoo Sign Client"; Filename: "{sys}\wscript.exe"; Parameters: """{app}\run_hidden.vbs"""; WorkingDir: "{app}"; IconFilename: "{app}\app\assets\icon.ico"

[Run]
Filename: "{sys}\wscript.exe"; Parameters: """{app}\run_hidden.vbs"""; WorkingDir: "{app}"; Description: "Start Viindoo Sign Client"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
; the Python environment and the data are created after the files are copied
Type: filesandordirs; Name: "{app}"

[Code]
var
  SetupFailed: Boolean;

procedure StopClient;
var
  ResultCode: Integer;
  Script: String;
begin
  Script := ExpandConstant('{app}\install_script\stop_client.ps1');
  if FileExists(Script) then
    Exec('powershell.exe', '-NoProfile -ExecutionPolicy Bypass -File "' + Script + '" -AppPath "' + ExpandConstant('{app}') + '"',
      '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  ResultCode: Integer;
begin
  if CurStep = ssInstall then
    StopClient
  else if CurStep = ssPostInstall then
  begin
    WizardForm.StatusLabel.Caption := 'Setting up Python and the libraries, this can take a few minutes...';
    if not Exec('powershell.exe',
      '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\install_script\windows.ps1') + '" -NoShortcuts',
      '', SW_HIDE, ewWaitUntilTerminated, ResultCode) or (ResultCode <> 0) then
    begin
      SetupFailed := True;
      SuppressibleMsgBox('The installation could not finish. Check the internet connection and run Setup again.' + #13#10 +
        'Details: ' + ExpandConstant('{%TEMP}\viindoo-sign-client-install.log'), mbError, MB_OK, IDOK);
    end;
  end;
end;

function GetCustomSetupExitCode: Integer;
begin
  if SetupFailed then
    Result := 1
  else
    Result := 0;
end;

function InitializeUninstall: Boolean;
begin
  StopClient;
  Result := True;
end;
