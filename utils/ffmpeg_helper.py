"""Détection automatique de ffmpeg et ffprobe.

La recherche s'effectue d'abord dans un dossier local ``./bin/``
(pratique pour une future compilation PyInstaller), puis dans le
``PATH`` système.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

BIN_DIR = Path(__file__).resolve().parent.parent / "bin"


def _candidates(name: str) -> list[str]:
    exe = name + ".exe" if os.name == "nt" else name
    candidates: list[str] = []
    local = BIN_DIR / exe
    if local.exists():
        candidates.append(str(local))
    found = shutil.which(name)
    if found:
        candidates.append(found)
    return candidates


def find_tool(name: str) -> str | None:
    """Retourne le chemin de l'exécutable ``name`` (ffmpeg/ffprobe) ou None."""
    for candidate in _candidates(name):
        return candidate
    return None


def find_ffmpeg() -> str | None:
    return find_tool("ffmpeg")


def find_ffprobe() -> str | None:
    return find_tool("ffprobe")


def ffmpeg_available() -> bool:
    return find_ffmpeg() is not None and find_ffprobe() is not None


def require_tools() -> tuple[str, str]:
    """Retourne (ffmpeg, ffprobe) ou lève une RuntimeError explicite."""
    ffmpeg = find_ffmpeg()
    ffprobe = find_ffprobe()
    if not ffmpeg or not ffprobe:
        raise RuntimeError(
            "ffmpeg/ffprobe introuvables.\n"
            "Installez FFmpeg et assurez-vous qu'il est dans le PATH,\n"
            "ou placez ffmpeg.exe et ffprobe.exe dans le dossier ./bin/."
        )
    return ffmpeg, ffprobe
