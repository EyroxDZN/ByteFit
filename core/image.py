"""Moteur de compression d'images de ByteFit (Pillow)."""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageFile

SUPPORTED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}

MIN_QUALITY = 5
MAX_QUALITY = 100
FALLBACK_QUALITY = 60  # qualité utilisée quand on doit réduire les dimensions
MIN_DIMENSION = 64
SCALE_ITERATIONS = 8
# En dessous de ce ratio (taille obtenue / cible), on tente de se rapprocher
# de la cible (ex. JPEG 4:4:4) avant d'abandonner.
CLOSE_ENOUGH_RATIO = 0.90

_FORMATS = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}


@dataclass
class ImageResult:
    output_path: Path
    final_size_mb: float
    message: str = ""


def is_supported(path: str | Path) -> bool:
    return Path(path).suffix.lower() in SUPPORTED_IMAGE_EXTENSIONS


def _save_jpeg(image: Image.Image, buf: io.BytesIO, kwargs: dict) -> None:
    """Enregistre un JPEG en mémoire.

    Avec ``optimize=True``, libjpeg doit garder tout le flux dans son tampon
    (message « Suspension not allowed here ») : si le fichier est plus gros
    que le tampon par défaut de Pillow, l'encodage échoue avec « broken data
    stream ». On agrandit donc le tampon, et en dernier recours on réessaie
    sans ``optimize``.
    """
    previous = ImageFile.MAXBLOCK
    ImageFile.MAXBLOCK = max(previous, image.width * image.height * 4 + (1 << 20))
    try:
        image.save(buf, format="JPEG", **kwargs)
    except OSError:
        buf.seek(0)
        buf.truncate()
        fallback = {k: v for k, v in kwargs.items() if k != "optimize"}
        image.save(buf, format="JPEG", **fallback)
    finally:
        ImageFile.MAXBLOCK = previous


def _encode(
    image: Image.Image,
    quality: int,
    output_ext: str,
    *,
    full_chroma: bool = False,
) -> bytes:
    """Encode l'image en mémoire et retourne les octets."""
    buf = io.BytesIO()
    fmt = _FORMATS[output_ext.lower()]
    if fmt == "PNG":
        # PNG sans perte : la taille ne dépend que des dimensions et de la
        # compression zlib (niveau max, le résultat est déterministe).
        image.save(buf, format="PNG", compress_level=9)
    elif fmt == "JPEG":
        if image.mode != "RGB" and image.mode != "L":
            image = image.convert("RGB")
        kwargs: dict = {"quality": quality, "optimize": True}
        if full_chroma:
            kwargs["subsampling"] = 0  # 4:4:4 : plus lourd, meilleure qualité
        _save_jpeg(image, buf, kwargs)
    else:
        image.save(buf, format="WEBP", quality=quality)
    return buf.getvalue()


def _best_quality(
    image: Image.Image, target_bytes: int, output_ext: str
) -> tuple[int, bytes] | None:
    """Recherche dichotomique de la plus haute qualité dont la taille est
    <= cible (7 itérations pour 5..100). Retourne ``None`` si même la
    qualité minimale dépasse la cible."""
    lo, hi = MIN_QUALITY, MAX_QUALITY
    best: tuple[int, bytes] | None = None
    while lo <= hi:
        mid = (lo + hi) // 2
        data = _encode(image, mid, output_ext)
        if len(data) <= target_bytes:
            best = (mid, data)
            lo = mid + 1
        else:
            hi = mid - 1
    return best


def _scaled(image: Image.Image, scale: float) -> Image.Image:
    if scale >= 0.999:
        return image
    size = (
        max(MIN_DIMENSION, int(image.width * scale)),
        max(MIN_DIMENSION, int(image.height * scale)),
    )
    return image.resize(size, Image.Resampling.LANCZOS)


def _fit_by_scale(
    image: Image.Image, target_bytes: int, output_ext: str
) -> tuple[Image.Image, int, bytes] | None:
    """Recherche dichotomique du plus grand facteur d'échelle dont l'encodage
    tient dans la cible (utilisé pour le PNG, sans perte, et quand la qualité
    minimale ne suffit pas)."""
    is_png = _FORMATS[output_ext.lower()] == "PNG"
    quality = FALLBACK_QUALITY
    lo = MIN_DIMENSION / max(1, min(image.size))
    hi = 1.0
    best: tuple[Image.Image, int, bytes] | None = None
    for _ in range(SCALE_ITERATIONS):
        mid = (lo + hi) / 2
        candidate = _scaled(image, mid)
        data = _encode(candidate, quality, output_ext)
        if len(data) <= target_bytes:
            best = (candidate, quality, data)
            lo = mid
        else:
            hi = mid
        if is_png is False and best and len(data) >= target_bytes * 0.97:
            break
    return best


def compress_image(
    input_path: str | Path,
    target_size_mb: float,
) -> ImageResult:
    """Compresse une image pour rester sous ``target_size_mb`` Mo, en
    s'en approchant le plus possible."""
    input_path = Path(input_path)
    if not is_supported(input_path):
        raise ValueError(f"Unsupported image format: {input_path.suffix}")
    if target_size_mb <= 0:
        raise ValueError("Target size must be greater than 0 MB.")

    # Octets binaires exacts (Mio), identiques à l'Explorateur Windows
    target_bytes = int(float(str(target_size_mb).replace(",", ".")) * 1024 * 1024)
    output_ext = input_path.suffix.lower()
    output_path = input_path.with_name(input_path.stem + "_compressed" + input_path.suffix)
    is_png = _FORMATS[output_ext] == "PNG"

    with Image.open(input_path) as im:
        image = im.copy()

    quality: int | None = None
    data: bytes | None = None
    resized = False

    if not is_png:
        found = _best_quality(image, target_bytes, output_ext)
        if found:
            quality, data = found
            # Qualité max atteinte mais encore bien sous la cible : on tente
            # le JPEG 4:4:4 (sans sous-échantillonnage des couleurs).
            if (
                _FORMATS[output_ext] == "JPEG"
                and len(data) < target_bytes * CLOSE_ENOUGH_RATIO
                and quality >= MAX_QUALITY
            ):
                try:
                    richer = _encode(image, MAX_QUALITY, output_ext, full_chroma=True)
                except OSError:
                    richer = b""  # on garde le résultat 4:2:0 déjà valide
                if len(data) < len(richer) <= target_bytes:
                    data = richer

    if data is None:
        # PNG, ou cible trop petite même à la qualité minimale : on réduit
        # les dimensions.
        fitted = _fit_by_scale(image, target_bytes, output_ext)
        if fitted is None:
            raise RuntimeError(
                "Could not compress the image below the requested target size, "
                "even after reducing its dimensions."
            )
        image, quality, data = fitted
        resized = True
        if not is_png:
            # On remonte la qualité sur l'image réduite pour coller à la cible.
            found = _best_quality(image, target_bytes, output_ext)
            if found:
                quality, data = found

    if len(data) > target_bytes:
        raise RuntimeError(
            "Could not compress the image below the requested target size, "
            "even after reducing its dimensions."
        )

    output_path.write_bytes(data)
    final_size_mb = output_path.stat().st_size / (1024 * 1024)

    message = f"Compression complete: {final_size_mb:.2f} MB"
    if not is_png and quality is not None:
        message += f" (quality {quality})"
    if resized:
        message += f", resized to {image.width}x{image.height}"
    message += "."
    if len(data) < target_bytes * CLOSE_ENOUGH_RATIO and not resized:
        message += (
            " Maximum quality reached: this image cannot get any heavier "
            "without being enlarged."
        )
    return ImageResult(
        output_path=output_path,
        final_size_mb=final_size_mb,
        message=message,
    )