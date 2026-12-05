"""Moteur de compression vidéo de ByteFit (ffmpeg / ffprobe via subprocess)."""

from __future__ import annotations

import glob
import json
import os
import shutil
import subprocess
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
import sys

from utils.ffmpeg_helper import require_tools

NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
SUPPORTED_VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".avi", ".webm"}

SAFETY_MARGIN = 0.98  # 2 % pour l'en-tête MP4 ; la marge de sécurité utilisateur
# (SAFETY_MARGIN_PERCENT) est appliquée en amont dans main.py
MUXING_MARGIN_KBPS = 4  # marge de muxing audio/vidéo dans le conteneur


def _target_bytes(target_mb: float) -> int:
    """Convertit une taille en Mo en octets binaires exacts (Mio).

    Identique à l'affichage de l'Explorateur Windows et de Discord :
    ``20 MB`` → ``20 * 1024 * 1024`` octets.
    """
    return int(float(str(target_mb).replace(",", ".")) * 1024 * 1024)


@dataclass
class VideoResult:
    output_path: Path | None
    final_size_mb: float
    skipped: bool = False
    message: str = ""


def is_supported(path: str | Path) -> bool:
    return Path(path).suffix.lower() in SUPPORTED_VIDEO_EXTENSIONS


def _parse_rate(rate: str) -> float:
    """Convertit un débit d'images ffprobe ('30000/1001', '30') en fps."""
    try:
        if "/" in rate:
            num, den = rate.split("/", 1)
            den_f = float(den)
            return float(num) / den_f if den_f else 0.0
        return float(rate)
    except (ValueError, ZeroDivisionError):
        return 0.0


def get_duration_seconds(video_path: str | Path, ffprobe: str) -> float:
    """Retourne la durée exacte de la vidéo en secondes via ffprobe.

    Ordre de lecture : ``format.duration``, puis ``streams[0].duration``,
    puis ``nb_frames / avg_frame_rate`` — pour que les clips MP4 sans
    durée de conteneur (OBS, ShadowPlay…) ne reçoivent jamais une durée
    erronée.
    """
    video_path = str(video_path)
    base = [ffprobe, "-v", "error", "-show_entries"]

    # 1) format.duration + streams duration/frames/rate en une seule passe
    cmd = base + [
        "format=duration:stream=duration,nb_frames,avg_frame_rate",
        "-of", "json", video_path,
    ]
    out = subprocess.run(
        cmd, capture_output=True, text=True, check=True,
        creationflags=NO_WINDOW,
    ).stdout
    data = json.loads(out)

    def _valid(value) -> float:
        try:
            f = float(value)
        except (TypeError, ValueError):
            return 0.0
        return f if f > 0 else 0.0

    duration = _valid((data.get("format") or {}).get("duration"))

    stream = {}
    streams = data.get("streams") or []
    if streams:
        stream = streams[0]
    if duration <= 0:
        duration = _valid(stream.get("duration"))

    # 2) Dernier recours : nb_frames / avg_frame_rate
    if duration <= 0:
        nb_frames = _valid(stream.get("nb_frames"))
        fps = _parse_rate(str(stream.get("avg_frame_rate") or "0/0"))
        if nb_frames > 0 and fps > 0:
            duration = nb_frames / fps

    # 3) Encore rien : -count_packets pour une durée exacte
    if duration <= 0:
        cmd = [
            ffprobe, "-v", "error", "-count_packets",
            "-show_entries", "format=duration",
            "-of", "json", video_path,
        ]
        out = subprocess.run(
            cmd, capture_output=True, text=True, check=True,
            creationflags=NO_WINDOW,
        ).stdout
        duration = _valid(
            (json.loads(out).get("format") or {}).get("duration")
        )

    if duration <= 0:
        raise ValueError("Invalid video duration (<= 0 s).")
    return duration


def _run(cmd: list[str], cwd: Path | None = None) -> None:
    print("[ByteFit] ffmpeg:", " ".join(str(c) for c in cmd))
    result = subprocess.run(
        cmd, capture_output=True, text=True, cwd=cwd,
        creationflags=NO_WINDOW,
    )
    if result.returncode != 0:
        raise RuntimeError(
            "ffmpeg failed:\n" + (result.stderr or result.stdout)[-2000:]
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
        raise ValueError(f"Unsupported video format: {input_path.suffix}")
    if target_size_mb <= 0:
        raise ValueError("Target size must be greater than 0 MB.")

    ffmpeg, ffprobe = require_tools()
    target_bytes = _target_bytes(target_size_mb)

    def status(msg: str) -> None:
        if progress_callback:
            progress_callback(msg)

    input_size_mb = input_path.stat().st_size / (1024 * 1024)
    if input_path.stat().st_size <= target_bytes:
        return VideoResult(
            output_path=None,
            final_size_mb=input_size_mb,
            skipped=True,
            message=(
                f"The file ({input_size_mb:.2f} MB) is already smaller "
                f"than the requested target ({target_size_mb:.2f} MB). "
                "No recompression needed."
            ),
        )

    status("Analyzing the video...")
    duration = get_duration_seconds(input_path, ffprobe)

    # Budget réel en bits : 98 % de la cible pour absorber l'en-tête
    # du conteneur MP4 (la marge utilisateur est déjà retirée en amont).
    budget_kbps = (target_bytes * SAFETY_MARGIN * 8) / (duration * 1000)

    # Piste audio : 128 kbps par défaut, réduite si le budget est faible.
    if budget_kbps >= 600:
        audio_bitrate_kbps = 128
    elif budget_kbps >= 350:
        audio_bitrate_kbps = 96
    else:
        audio_bitrate_kbps = 64

    video_bitrate_kbps = max(
        100, int(budget_kbps - audio_bitrate_kbps - MUXING_MARGIN_KBPS)
    )
    # Débit vidéo en bits/seconde entiers pour un contrôle strict de -b:v
    video_bitrate_bps = video_bitrate_kbps * 1000
    original_bytes = input_path.stat().st_size

    # Aucun bridage résiduel : pas de -crf, pas de -r (FPS), pas de scale=
    # forcé — la résolution et les FPS d'origine sont conservés.
    print(
        f"[ByteFit] target_mb={target_size_mb} | duration={duration:.3f}s "
        f"| video_bitrate={video_bitrate_bps} bps | audio={audio_bitrate_kbps}k"
    )

    # Chemin d'entrée absolu résolu (pas d'ambiguïté pour ffmpeg)
    resolved_input = str(input_path.resolve())

    output_name = input_path.stem + "_compressed" + input_path.suffix
    destination = _unique_destination(input_path.parent, output_name)

    def build_args(v_bps: int) -> list[str]:
        return [
            ffmpeg, "-y", "-i", resolved_input,
            "-c:v", "libx264",
            "-b:v", str(int(v_bps)),
            "-qmin", "1",
            "-qcomp", "0.8",
            "-minrate", str(int(v_bps * 0.85)),
            "-maxrate", str(int(v_bps * 1.35)),
            "-bufsize", str(int(v_bps * 2)),
            "-preset", "medium",
            "-c:a", "aac",
            "-b:a", f"{audio_bitrate_kbps}k",
        ]

    # ffmpeg n'écrit jamais directement dans le dossier de l'utilisateur et
    # s'exécute dans un dossier temporaire : les deux passes, le fichier de
    # sortie temporaire et les logs de passe y sont confinés (noms simples,
    # sans chemin absolu ni espace). Le résultat est ensuite déplacé par
    # Python. ``-pass:v`` restreint le two-pass au flux vidéo pour qu'aucun
    # log ne soit recherché pour la piste audio AAC.
    tmp_output = "output_temp" + input_path.suffix.lower()
    # passlogfile unique par compression : jamais partagé entre deux vidéos
    # (évite les chutes aléatoires de poids dues à des stats périmées).
    passlog = os.path.join(
        tempfile.gettempdir(), f"bytefit_2pass_{uuid.uuid4().hex}"
    )
    used_fallback = False
    output_path: Path | None = None

    try:
        with tempfile.TemporaryDirectory(prefix="bytefit_") as tmp_dir_str:
            tmp_dir = Path(tmp_dir_str)

            try:
                # Passe 1 : analyse (sortie jetable)
                status("Pass 1/2: analyzing...")
                pass1 = build_args(video_bitrate_bps) + [
                    "-pass:v", "1", "-passlogfile", passlog,
                    "-an", "-f", "mp4", os.devnull,
                ]
                _run(pass1, cwd=tmp_dir)

                # Passe 2 : encodage final
                status("Pass 2/2: encoding...")
                pass2 = build_args(video_bitrate_bps) + [
                    "-pass:v", "2", "-passlogfile", passlog,
                    tmp_output,
                ]
                _run(pass2, cwd=tmp_dir)
                print(
                    f"[ByteFit] pass2 output: "
                    f"{(tmp_dir / tmp_output).stat().st_size} bytes"
                )
            except Exception:
                # Repli automatique 1 passe (anti-crash) : garantit une vidéo
                # valide avec les mêmes contraintes de débit.
                used_fallback = True
                status("Single-pass encoding (fallback)...")
                fallback = build_args(video_bitrate_bps) + [tmp_output]
                _run(fallback, cwd=tmp_dir)

            # Boucle de correction bidirectionnelle : dépassement -> passe 2
            # seule (le passlog reste valide) ; sous-dosage -> passe 1 ET
            # passe 2, car un passlog généré à bas débit bride libx264.
            tmp_file = tmp_dir / tmp_output
            attempts = 0
            while tmp_file.exists() and attempts < 2:
                actual_bytes = tmp_file.stat().st_size
                rerun_pass1 = False
                undersize = False
                if actual_bytes > target_bytes:
                    # Dépassement : on réduit le débit (~6 % de marge)
                    video_bitrate_bps = int(
                        video_bitrate_bps
                        * (target_bytes / actual_bytes)
                        * 0.94
                    )
                elif (
                    actual_bytes < int(target_bytes * 0.85)
                    and original_bytes > target_bytes
                ):
                    # Sous-dosage : on augmente le débit et on régénère
                    # les stats — le passlogfile de la passe 1 à bas débit
                    # plafonnerait sinon la qualité de la passe 2.
                    video_bitrate_bps = int(
                        video_bitrate_bps
                        * (target_bytes * 0.94 / actual_bytes)
                    )
                    rerun_pass1 = not used_fallback
                    undersize = True
                else:
                    break
                size_before = actual_bytes
                print(
                    f"[ByteFit] correction: actual={actual_bytes} "
                    f"target={target_bytes} "
                    f"new_bitrate={video_bitrate_bps} rerun_pass1={rerun_pass1}"
                )
                status("Adjusting bitrate to hit the target size...")
                try:
                    if used_fallback:
                        _run(
                            build_args(video_bitrate_bps) + [tmp_output],
                            cwd=tmp_dir,
                        )
                    else:
                        if rerun_pass1:
                            _run(
                                build_args(video_bitrate_bps)
                                + [
                                    "-pass:v", "1",
                                    "-passlogfile", passlog,
                                    "-an", "-f", "mp4", os.devnull,
                                ],
                                cwd=tmp_dir,
                            )
                        _run(
                            build_args(video_bitrate_bps)
                            + [
                                "-pass:v", "2",
                                "-passlogfile", passlog,
                                tmp_output,
                            ],
                            cwd=tmp_dir,
                        )
                        print(
                            f"[ByteFit] correction pass2 output: "
                            f"{tmp_file.stat().st_size} bytes"
                        )
                except Exception:
                    break
                attempts += 1

                # Arrêt intelligent : en sous-dosage, si le ré-encodage à
                # débit doublé n'a fait gonfler le fichier que de < 15 %,
                # libx264 a atteint son plafond qualité (qmin=1) — inutile
                # de tenter une itération de plus.
                if (
                    undersize
                    and tmp_file.exists()
                    and tmp_file.stat().st_size < size_before * 1.15
                ):
                    print(
                        "[ByteFit] Codec quality ceiling reached "
                        "(<15% size gain) — stopping corrections"
                    )
                    break

            # Diagnostic : si malgré les corrections le fichier reste bien
            # sous la cible, c'est que libx264 a atteint son plafond de
            # qualité visuelle (qmin=1) — il ne peut pas dépenser plus de
            # bits sans perte. Ce n'est pas un bug du calcul de débit.
            if (
                tmp_file.exists()
                and tmp_file.stat().st_size < int(target_bytes * 0.85)
                and original_bytes > target_bytes
            ):
                print(
                    "[ByteFit] Codec reached maximum visual quality "
                    "ceiling below target size"
                )

            # Déplacement vers le dossier de destination (ou Téléchargements
            # en cas de refus d'écriture par l'OS).
            status("Saving the file...")
            output_path, moved_fallback = _move_to_destination(
                tmp_file, destination
            )
            used_fallback = used_fallback or moved_fallback
    finally:
        # Nettoie tous les fichiers de log de passe (<passlog>*)
        for stale in glob.glob(passlog + "*"):
            try:
                os.remove(stale)
            except OSError:
                pass

    final_size_mb = output_path.stat().st_size / (1024 * 1024)
    status("Done.")
    message = (
        f"Compression complete: {final_size_mb:.2f} MB "
        f"(target: {target_size_mb:.2f} MB)."
    )
    if used_fallback:
        message += (
            f" The destination folder refused the write: the file was "
            f"saved to {output_path.parent}."
        )
    return VideoResult(
        output_path=output_path,
        final_size_mb=final_size_mb,
        message=message,
    )