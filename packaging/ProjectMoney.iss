#define AppName "Project Money"
#define AppExe "ProjectMoney.exe"
#ifndef ApplicationId
  #define ApplicationId "{{D9C740FA-6676-4CFF-8E94-2CB97F8999DE}"
#endif

[Setup]
AppId={#ApplicationId}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Project Money
AppPublisherURL=https://github.com/MichelSavadim/project-money-pc
AppUpdatesURL=https://github.com/MichelSavadim/project-money-pc/releases/latest
DefaultDirName={localappdata}\Programs\Project Money
DefaultGroupName=Project Money
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputBaseFilename=ProjectMoney-Setup-x64
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\{#AppExe}
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Files]
Source: "{#BundleDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
#ifndef SmokeTest
Name: "{autoprograms}\Project Money"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"
#endif

[Run]
Filename: "{app}\{#AppExe}"; Description: "Abrir o Project Money"; Flags: nowait postinstall skipifsilent
Filename: "{app}\{#AppExe}"; Flags: nowait skipifnotsilent; Check: RestartAfterUpdate

[Code]
function OpenProcess(Access: LongWord; InheritHandle: Boolean; ProcessId: LongWord): THandle;
  external 'OpenProcess@kernel32.dll stdcall';
function WaitForSingleObject(Handle: THandle; Milliseconds: LongWord): LongWord;
  external 'WaitForSingleObject@kernel32.dll stdcall';
function CloseHandle(Handle: THandle): Boolean;
  external 'CloseHandle@kernel32.dll stdcall';

function RestartAfterUpdate: Boolean;
begin
  Result := ExpandConstant('{param:RESTARTAPP|0}') = '1';
end;

function InitializeSetup: Boolean;
var
  PreviousPid: Integer;
  PreviousProcess: THandle;
begin
  Result := True;
  PreviousPid := StrToIntDef(ExpandConstant('{param:WAITPID|0}'), 0);
  if PreviousPid > 0 then
  begin
    PreviousProcess := OpenProcess($00100000, False, PreviousPid);
    if PreviousProcess <> 0 then
    begin
      try
        Result := WaitForSingleObject(PreviousProcess, 30000) = 0;
      finally
        CloseHandle(PreviousProcess);
      end;
      if not Result then
        MsgBox('O Project Money ainda está aberto. Feche-o e tente atualizar novamente.', mbError, MB_OK);
    end;
  end;
end;
