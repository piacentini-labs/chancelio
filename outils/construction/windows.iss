; Installateur Windows, par utilisateur (aucun droit administrateur). Lancé par outils/construire.py
[Setup]
AppId={{B0D5F6B4-3C5E-4C0B-9C57-2F0E8C1D7A46}
AppName=Chancelio
AppVersion={#Version}
AppPublisher=Jessy Piacentini
AppCopyright=Copyright (C) 2026 Jessy Piacentini
VersionInfoVersion={#Version}
VersionInfoCompany=Jessy Piacentini
VersionInfoProductName=Chancelio
VersionInfoDescription=Installation de Chancelio
DefaultDirName={localappdata}\Programs\Chancelio
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir={#Sortie}
OutputBaseFilename=Chancelio-{#Version}-Windows-installateur
SetupIconFile=..\..\concours\bureau\images\chancelio.ico
UninstallDisplayIcon={app}\programme\concours\bureau\images\chancelio.ico
Compression=lzma2/normal
SolidCompression=yes
LZMANumBlockThreads=2
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
CloseApplications=yes

[Languages]
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "bureau"; Description: "Créer un raccourci sur le Bureau"

[InstallDelete]
; mise à jour : aucun fichier de l'ancienne version ne reste
Type: filesandordirs; Name: "{app}\programme"

[UninstallDelete]
; fichiers que Python aurait ajoutés dans le programme ; jamais les données
Type: filesandordirs; Name: "{app}\programme"

[Files]
Source: "{#Source}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Chancelio"; Filename: "{app}\Chancelio.exe"; IconFilename: "{app}\programme\concours\bureau\images\chancelio.ico"; AppUserModelID: "PiacentiniLabs.Chancelio"
Name: "{autodesktop}\Chancelio"; Filename: "{app}\Chancelio.exe"; IconFilename: "{app}\programme\concours\bureau\images\chancelio.ico"; AppUserModelID: "PiacentiniLabs.Chancelio"; Tasks: bureau

[Run]
Filename: "{app}\Chancelio.exe"; Description: "Ouvrir Chancelio"; Flags: postinstall nowait skipifsilent

; Désinstallation : les données restent dans {localappdata}\Chancelio.
