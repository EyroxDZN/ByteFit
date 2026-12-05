import os
import shutil
import subprocess
from pathlib import Path

import PyInstaller.__main__

APP_VERSION = "1.0.2"
APP_NAME = "ByteFit"

ROOT = Path(__file__).resolve().parent
DIST_DIR = ROOT / "dist"
BUILD_DIR = ROOT / "build"
SPEC_FILE = ROOT / f"{APP_NAME}.spec"
ISS_FILE = ROOT / "installer.iss"
SETUP_EXE = DIST_DIR / f"{APP_NAME}_{APP_VERSION}_x64-setup.exe"

INNO_ISS_TEMPLATE = """\
[Setup]
AppId={{8F4E2C1A-9B3D-4E7A-A1C5-6D2F8E9B0412}}
AppName=@APP_NAME@
AppVersion=@APP_VERSION@
AppPublisher=EyroxDZN
AppPublisherURL=https://github.com/EyroxDZN/ByteFit
DefaultDirName={autopf}\\ByteFit
DefaultGroupName=ByteFit
AllowNoIcons=yes
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
SetupIconFile=assets\\icon.ico
UninstallDisplayIcon={app}\\ByteFit.exe
OutputDir=dist
OutputBaseFilename=@APP_NAME@_@APP_VERSION@_x64-setup
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "dist\\ByteFit.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\\ByteFit"; Filename: "{app}\\ByteFit.exe"
Name: "{autodesktop}\\ByteFit"; Filename: "{app}\\ByteFit.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\\ByteFit.exe"; Description: "{cm:LaunchProgram,ByteFit}"; Flags: nowait postinstall skipifsilent
"""


def find_iscc() -> str | None:
    candidates = [
        shutil.which("ISCC"),
        r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        r"C:\Program Files\Inno Setup 6\ISCC.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"),
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    return None


def main() -> None:
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")

    PyInstaller.__main__.run([
        "main.py",
        "--name=ByteFit",
        "--onefile",
        "--windowed",
        "--icon=assets/icon.ico",
        "--add-data=assets;assets",
        "--add-data=ui;ui",
        f"--add-binary={ffmpeg};bin",
        f"--add-binary={ffprobe};bin",
    ])

    # Nettoyage des artefacts temporaires PyInstaller
    shutil.rmtree(BUILD_DIR, ignore_errors=True)
    SPEC_FILE.unlink(missing_ok=True)

    # Génération du script Inno Setup
    ISS_FILE.write_text(
        INNO_ISS_TEMPLATE.replace("@APP_NAME@", APP_NAME)
        .replace("@APP_VERSION@", APP_VERSION),
        encoding="utf-8",
    )

    iscc = find_iscc()
    if iscc is None:
        raise FileNotFoundError(
            "Inno Setup 6 (ISCC.exe) not found. Install it from "
            "https://jrsoftware.org/isinfo.php and re-run build.py "
            f"to generate {SETUP_EXE.name}."
        )

    subprocess.run([iscc, str(ISS_FILE)], check=True, cwd=ROOT)
    print(f"\n[build] Installer ready: {SETUP_EXE}")


if __name__ == "__main__":
    main()
