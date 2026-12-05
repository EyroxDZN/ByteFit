import shutil
import PyInstaller.__main__

APP_VERSION = "1.0.1"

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