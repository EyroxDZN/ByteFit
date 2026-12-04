import shutil
import PyInstaller.__main__

ffmpeg = shutil.which("ffmpeg")
ffprobe = shutil.which("ffprobe")

if not ffmpeg or not ffprobe:
    raise RuntimeError("FFmpeg introuvable. Redémarre VS Code et réessaie.")

PyInstaller.__main__.run([
    "main.py",
    "--name=ByteFit",
    "--onefile",
    "--windowed",
    "--icon=assets/icon.ico",
    "--add-data=assets;assets",
    f"--add-binary={ffmpeg};bin",
    f"--add-binary={ffprobe};bin",
    "--collect-all=customtkinter",
    "--collect-all=tkinterdnd2",
])