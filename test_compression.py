"""Test automatisé de ByteFit : génère une vidéo et une image, puis vérifie
que les moteurs de compression respectent les tailles cibles."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image
import random

sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import image as image_engine
from core import video as video_engine
from utils.ffmpeg_helper import require_tools


def make_test_video(path: Path) -> None:
    ffmpeg, _ = require_tools()
    cmd = [
        ffmpeg, "-y",
        "-f", "lavfi", "-i",
        "testsrc=duration=15:size=1280x720:rate=30,noise=alls=25:allf=t+u",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=15",
        "-c:v", "libx264", "-preset", "fast", "-b:v", "8M",
        "-c:a", "aac", "-b:a", "128k", "-shortest",
        str(path),
    ]
    subprocess.run(
        cmd, check=True, capture_output=True,
        creationflags=video_engine.NO_WINDOW,
    )


def make_test_image(path: Path) -> None:
    """Grande image bruitée (peu compressible) en PNG."""
    random.seed(42)
    img = Image.effect_noise((3000, 2000), 100).convert("RGB")
    img.save(path, "PNG")


def size_mb(path: Path) -> float:
    return path.stat().st_size / (1024 * 1024)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="bytefit_test_"))
    print(f"Dossier de test : {tmp}")

    failures = 0

    # --- Vidéo : cible 2 Mo (H.264 + AAC, nom avec espaces) ---
    video_in = tmp / "2026-11-12 16-04-24.mp4"
    make_test_video(video_in)
    print(f"Vidéo source : {video_in.name} ({size_mb(video_in):.2f} Mo)")

    video_out = video_engine.compress_video(video_in, 2.0, print)
    if video_out.skipped:
        print("  -> vidéo déjà sous la cible, skip (OK)")
    else:
        ok = video_out.final_size_mb <= 2.0 + 0.05
        print(
            f"  -> résultat : {video_out.final_size_mb:.2f} Mo "
            f"(cible 2.00 Mo) {'OK' if ok else 'ÉCHEC'}"
        )
        failures += 0 if ok else 1
        # vérifie le nettoyage des logs ffmpeg2pass
        leftovers = list(tmp.glob("*ffmpeg2pass*")) + list(tmp.glob("ffmpeg2pass-*"))
        if leftovers:
            print(f"  -> fichiers temporaires restants : {leftovers} ÉCHEC")
            failures += 1

    # --- Image : cible 0.3 Mo ---
    img_in = tmp / "sample_image.png"
    make_test_image(img_in)
    print(f"Image source : {img_in.name} ({size_mb(img_in):.2f} Mo)")

    img_out = image_engine.compress_image(img_in, 0.3)
    ok = img_out.final_size_mb < 0.3
    print(
        f"  -> résultat : {img_out.final_size_mb:.3f} Mo "
        f"(cible 0.30 Mo) {'OK' if ok else 'ÉCHEC'}"
    )
    failures += 0 if ok else 1

    print()
    if failures:
        print(f"{failures} test(s) en échec.")
        return 1
    print("Tous les tests sont passés.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
