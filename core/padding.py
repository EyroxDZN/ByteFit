"""Remplissage d'un fichier compressé jusqu'à une taille exacte (en octets).

Le contenu (image / vidéo) n'est pas modifié : on ajoute simplement des octets
inutiles que les lecteurs ignorent.

* MP4 / MOV : atome ``free`` (prévu par la norme ISO pour du remplissage) ;
* autres formats (JPEG, PNG, WebP, MKV, WebM, AVI) : octets nuls en fin de
  fichier, ignorés par les lecteurs.
"""

from __future__ import annotations

import struct
from pathlib import Path

_CHUNK = 1024 * 1024
_MAX_ATOM = 2**32 - 1


def _write_zeros(handle, count: int) -> None:
    block = bytes(min(count, _CHUNK))
    while count > 0:
        step = min(count, _CHUNK)
        handle.write(block[:step])
        count -= step


def pad_to_size(path: str | Path, target_bytes: int) -> int:
    """Complète ``path`` jusqu'à ``target_bytes`` octets exactement.

    Retourne le nombre d'octets ajoutés (0 si le fichier est déjà à la taille
    voulue ou plus gros).
    """
    path = Path(path)
    missing = target_bytes - path.stat().st_size
    if missing <= 0:
        return 0
    with open(path, "ab") as handle:
        if path.suffix.lower() in (".mp4", ".mov") and 8 <= missing <= _MAX_ATOM:
            handle.write(struct.pack(">I", missing) + b"free")
            _write_zeros(handle, missing - 8)
        else:
            _write_zeros(handle, missing)
    return missing