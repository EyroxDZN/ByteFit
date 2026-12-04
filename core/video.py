"""Moteur de compression vidéo de ByteFit (ffmpeg / ffprobe via subprocess)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
import sys

from utils.ffmpeg_helper import require_tools

NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
SUPPORTED_VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".avi", ".webm"}

MB_TO_KBITS = 8388.608  # 1 Mio = 8388.608 kilobits (milliers de bits décimaux)
SAFETY_MARGIN = 0.98  # 2 % de marge pour les métadonnées du conteneur


@dataclass
class VideoResult:
    output_path: Path | None
    final_size_mb: float
    skipped: bool = False
    message: str = ""


def is_supported(path: str | Path) -> bool:
    return Path(path).suffix.lower() in SUPPORTED_VIDEO_EXTENSIONS


def get_duration_seconds(video_path: str | Path, ffprobe: str) -> float:
    """Retourne la durée exacte de la vidéo en secondes via ffprobe."""
    cmd = [
        ffprobe,
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "json",
        str(video_path),
    ]
    out = subprocess.run(
        cmd, capture_output=True, text=True, check=True,
        creationflags=NO_WINDOW,
    ).stdout
    duration = float(json.loads(out)["format"]["duration"])
    if duration <= 0:
        raise ValueError("Durée de vidéo invalide (<= 0 s).")
    return duration


def _run(cmd: list[str], cwd: Path | None = None) -> None:
    result = subprocess.run(
        cmd, capture_output=True, text=True, cwd=cwd,
        creationflags=NO_WINDOW,
    )
    if result.returncode != 0:
        raise RuntimeError(
            "Échec de ffmpeg :\n" + (result.stderr or result.stdout)[-2000:]
        )


def _unique_destination(directory: Path, filename: str) -> Path:
    """Retourne un chemin disponible dans ``directory`` (évite d'écraser)."""
    candidate = directory / filename
    if not candidate.exists():
        return candidate
    stem, suffix = candidate.stem, candidate.suffix
    index = 1
    while True:
        candidate = directory / f"{stem} ({index}){suffix}"
        if not candidate.exists():
            return candidate
        index += 1


def _move_to_destination(tmp_output: Path, destination: Path) -> tuple[Path, bool]:
    """Déplace le fichier final vers sa destination.

    Si le dossier de destination refuse l'écriture (ex. « Accès contrôlé
    aux dossiers » de Windows), le fichier est enregistré dans le dossier
    Téléchargements de l'utilisateur.

    Retourne ``(chemin_réel, fallback_utilisé)``.
    """
    try:
        shutil.move(str(tmp_output), str(destination))
        return destination, False
    except (PermissionError, OSError):
        fallback = _unique_destination(
            Path.home() / "Downloads", destination.name
        )
        shutil.move(str(tmp_output), str(fallback))
        return fallback, True


def compress_video(
    input_path: str | Path,
    target_size_mb: float,
    progress_callback=None,
) -> VideoResult:
    """Compresse une vidéo pour atteindre ``target_size_mb`` Mo (encodage 2 passes).

    ``progress_callback`` reçoit des libellés de statut (str).
    """
    input_path = Path(input_path)
    if not is_supported(input_path):
        raise ValueError(f"Format vidéo non supporté : {input_path.suffix}")
    if target_size_mb <= 0:
        raise ValueError("La taille cible doit être supérieure à 0 Mo.")

    ffmpeg, ffprobe = require_tools()

    def status(msg: str) -> None:
        if progress_callback:
            progress_callback(msg)

    input_size_mb = input_path.stat().st_size / (1024 * 1024)
    if input_size_mb <= target_size_mb:
        return VideoResult(
            output_path=None,
            final_size_mb=input_size_mb,
            skipped=True,
            message=(
                f"Le fichier ({input_size_mb:.2f} Mo) est déjà plus léger "
                f"que la cible demandée ({target_size_mb:.2f} Mo). "
                "Aucune recompression nécessaire."
            ),
        )

    status("Analyse de la vidéo...")
    duration = get_duration_seconds(input_path, ffprobe)

    # Débit total nécessaire avec marge de sécurité de 6 %
    total_bitrate_kbps = (target_size_mb * MB_TO_KBITS * SAFETY_MARGIN) / duration
    audio_bitrate_kbps = 64 if total_bitrate_kbps < 400 else 128
    video_bitrate_kbps = max(100, int(total_bitrate_kbps - audio_bitrate_kbps))

    # Sécurité qualité : downscaling automatique si le débit est trop faible
    vf = None
    if video_bitrate_kbps < 180:
        vf = "scale=-2:480"
    elif video_bitrate_kbps < 350:
        vf = "scale=-2:720"

    # Chemin d'entrée absolu résolu (pas d'ambiguïté pour ffmpeg)
    resolved_input = str(input_path.resolve())

    output_name = input_path.stem + "_compressed" + input_path.suffix
    destination = _unique_destination(input_path.parent, output_name)

    base = [
        ffmpeg, "-y", "-i", resolved_input,
        "-c:v", "libx264",
        "-b:v", f"{video_bitrate_kbps}k",
        "-maxrate", f"{int(video_bitrate_kbps * 1.5)}k",
        "-bufsize", f"{video_bitrate_kbps * 2}k",
        "-qmin", "1",
        "-preset", "medium",
        "-c:a", "aac",
        "-b:a", f"{audio_bitrate_kbps}k",
    ]
    if vf:
        base += ["-vf", vf]

    # ffmpeg n'écrit jamais directement dans le dossier de l'utilisateur et
    # s'exécute dans un dossier temporaire : les deux passes, le fichier de
    # sortie temporaire et les logs de passe y sont confinés (noms simples,
    # sans chemin absolu ni espace). Le résultat est ensuite déplacé par
    # Python. ``-pass:v`` restreint le two-pass au flux vidéo pour qu'aucun
    # log ne soit recherché pour la piste audio AAC.
    with tempfile.TemporaryDirectory(prefix="bytefit_") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        tmp_output = "output_temp" + input_path.suffix.lower()
        passlog = "passlog"

        try:
            # Passe 1 : analyse (sortie jetable)
            status("Passe 1/2 : analyse...")
            pass1 = base + [
                "-pass:v", "1", "-passlogfile", passlog,
                "-an", "-f", "mp4", os.devnull,
            ]
            _run(pass1, cwd=tmp_dir)

            # Passe 2 : encodage final
            status("Passe 2/2 : encodage...")
            pass2 = base + [
                "-pass:v", "2", "-passlogfile", passlog,
                tmp_output,
            ]
            _run(pass2, cwd=tmp_dir)
        except Exception:
            # Repli automatique 1 passe (anti-crash) : garantit une vidéo
            # valide avec les mêmes contraintes de débit.
            status("Encodage 1 passe (repli)...")
            fallback = base + [tmp_output]
            _run(fallback, cwd=tmp_dir)

        # Déplacement vers le dossier de destination (ou Téléchargements
        # en cas de refus d'écriture par l'OS).
        status("Enregistrement du fichier...")
        output_path, used_fallback = _move_to_destination(
            tmp_dir / tmp_output, destination
        )

    final_size_mb = output_path.stat().st_size / (1024 * 1024)
    status("Terminé.")
    message = (
        f"Compression terminée : {final_size_mb:.2f} Mo "
        f"(cible : {target_size_mb:.2f} Mo)."
    )
    if used_fallback:
        message += (
            f" Le dossier d'origine a refusé l'écriture : le fichier a été "
            f"enregistré dans {output_path.parent}."
        )
    return VideoResult(
        output_path=output_path,
        final_size_mb=final_size_mb,
        message=message,
    )
