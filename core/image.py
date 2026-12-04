"""Moteur de compression d'images de ByteFit (Pillow)."""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

SUPPORTED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}

MIN_QUALITY = 5
MAX_QUALITY = 95
MAX_ITERATIONS = 7
MIN_QUALITY_FLOOR = 10  # en dessous, on préfère réduire les dimensions
DIMENSION_FACTOR = 0.85
MIN_DIMENSION = 64


@dataclass
class ImageResult:
    output_path: Path
    final_size_mb: float
    message: str = ""


def is_supported(path: str | Path) -> bool:
    return Path(path).suffix.lower() in SUPPORTED_IMAGE_EXTENSIONS


def _encode(image: Image.Image, quality: int, output_ext: str) -> bytes:
    """Encode l'image en mémoire et retourne les octets."""
    buf = io.BytesIO()
    fmt = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}[
        output_ext.lower()
    ]
    kwargs: dict = {"quality": quality}
    if fmt == "PNG":
        # PNG : « quality » agit sur la compression zlib via `compress_level`
        kwargs = {"compress_level": max(1, min(9, round(quality / 95 * 9)))}
    elif fmt == "JPEG" and image.mode in ("RGBA", "LA", "P"):
        image = image.convert("RGB")
    image.save(buf, format=fmt, **kwargs)
    return buf.getvalue()


def _best_quality(image: Image.Image, target_bytes: int, output_ext: str) -> tuple[int, bytes]:
    """Recherche dichotomique de la plus haute qualité <= cible (max 7 itérations)."""
    lo, hi = MIN_QUALITY, MAX_QUALITY
    best_quality, best_data = MIN_QUALITY, _encode(image, MIN_QUALITY, output_ext)

    for _ in range(MAX_ITERATIONS):
        if hi - lo <= 1:
            break
        mid = (lo + hi) // 2
        data = _encode(image, mid, output_ext)
        if len(data) <= target_bytes:
            best_quality, best_data = mid, data
            lo = mid
        else:
            hi = mid
    return best_quality, best_data


def compress_image(
    input_path: str | Path,
    target_size_mb: float,
) -> ImageResult:
    """Compresse une image pour rester strictement sous ``target_size_mb`` Mo."""
    input_path = Path(input_path)
    if not is_supported(input_path):
        raise ValueError(f"Format d'image non supporté : {input_path.suffix}")
    if target_size_mb <= 0:
        raise ValueError("La taille cible doit être supérieure à 0 Mo.")

    target_bytes = int(target_size_mb * 1024 * 1024)
    output_ext = input_path.suffix.lower()
    output_path = input_path.with_name(input_path.stem + "_compressed" + input_path.suffix)

    with Image.open(input_path) as im:
        image = im.copy()

    quality, data = _best_quality(image, target_bytes, output_ext)

    # Sécurité dimensions : même à quality=10 l'image dépasse -> on réduit
    while len(data) > target_bytes and min(image.size) > MIN_DIMENSION:
        new_size = (
            max(MIN_DIMENSION, int(image.width * DIMENSION_FACTOR)),
            max(MIN_DIMENSION, int(image.height * DIMENSION_FACTOR)),
        )
        image = image.resize(new_size, Image.Resampling.LANCZOS)
        quality, data = _best_quality(image, target_bytes, output_ext)

    if len(data) > target_bytes:
        raise RuntimeError(
            "Impossible de compresser l'image sous la taille cible demandée, "
            "même après réduction des dimensions."
        )

    output_path.write_bytes(data)
    final_size_mb = len(data) / (1024 * 1024)
    return ImageResult(
        output_path=output_path,
        final_size_mb=final_size_mb,
        message=f"Compression terminée : {final_size_mb:.2f} Mo (qualité {quality}).",
    )
