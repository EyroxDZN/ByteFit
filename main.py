"""ByteFit — interface graphique pywebview de compression vidéo/image.

La logique de compression reste dans ``core/`` et ``utils/`` ; ce fichier
n'expose qu'une API JavaScript (``window.pywebview.api``) consommée par
``ui/index.html``.
"""

from __future__ import annotations

import base64
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import traceback
import uuid
from datetime import datetime
from pathlib import Path

from PIL import Image

import webview
from webview import FileDialog
from webview.dom import DOMEventHandler

from core import image as image_engine
from core import video as video_engine
from core.padding import pad_to_size
from utils.ffmpeg_helper import find_ffmpeg, find_ffprobe

VIDEO_EXTS = video_engine.SUPPORTED_VIDEO_EXTENSIONS
IMAGE_EXTS = image_engine.SUPPORTED_IMAGE_EXTENSIONS

NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

APP_NAME = "ByteFit"
APP_VERSION = "1.0.2"
WINDOW_WIDTH = 920
WINDOW_HEIGHT = 660

# Marge de sécurité : on vise un peu en dessous de la taille demandée pour
# que le fichier final ne dépasse jamais la cible (ex. 20 Mo demandés avec
# 5 % de marge → le moteur vise 19 Mo). Modifie cette valeur pour l'ajuster.
SAFETY_MARGIN_PERCENT = 5.0

# Taille exacte : une fois le fichier compressé, on le complète avec des
# octets inutiles pour qu'il pèse EXACTEMENT la taille visée, marge de
# sécurité comprise (20 Mo demandés -> 19,00 Mo avec 5 %). Le contenu n'est
# pas modifié et le fichier s'ouvre normalement. Mettre False pour garder
# le fichier le plus léger possible.
PAD_TO_EXACT_SIZE = True

SUPPORTED_EXTENSIONS = (
    video_engine.SUPPORTED_VIDEO_EXTENSIONS | image_engine.SUPPORTED_IMAGE_EXTENSIONS
)

# Données utilisateur — %LOCALAPPDATA%\ByteFit (jamais dans le dossier
# d'installation, qui peut être en lecture seule sous Program Files)
APP_DATA_DIR = os.path.join(
    os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "ByteFit"
)
os.makedirs(APP_DATA_DIR, exist_ok=True)
HISTORY_FILE = os.path.join(APP_DATA_DIR, "history.json")


def resource_path(relative: str) -> Path:
    """Chemin vers une ressource, compatible PyInstaller (sys._MEIPASS)."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / relative


def _find_compressed_sibling(original_path: str) -> str | None:
    """Cherche dans le dossier d'origine un fichier ``<stem>*compress*.ext``
    (ex. ``video_compressed.mp4``) quand ``output_path`` a été déplacé."""
    try:
        folder = os.path.dirname(os.path.abspath(original_path))
        stem = os.path.splitext(os.path.basename(original_path))[0].lower()
        for name in sorted(os.listdir(folder)):
            low = name.lower()
            candidate = os.path.join(folder, name)
            if (
                low.startswith(stem)
                and "compress" in low
                and os.path.isfile(candidate)
            ):
                return candidate
    except OSError:
        return None
    return None


def _load_history() -> list[dict]:
    try:
        return json.loads(Path(HISTORY_FILE).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []


def _save_history(entries: list[dict]) -> None:
    try:
        os.makedirs(APP_DATA_DIR, exist_ok=True)
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(entries, f, ensure_ascii=False, indent=2)
    except OSError:
        pass


class JsApi:
    """Pont entre le JavaScript de ui/index.html et le moteur Python."""

    def __init__(self) -> None:
        self._window: webview.Window | None = None
        self._logo_data_url: str | None = None

    # ---------------------------------------------------------- utilitaires

    def _eval(self, expression: str) -> None:
        if self._window is not None:
            try:
                self._window.evaluate_js(expression)
            except Exception as exc:  # noqa: BLE001 — fenêtre peut être fermée
                print(f"[ByteFit] evaluate_js failed: {exc!r}")

    @staticmethod
    def _js_str(value: str) -> str:
        return json.dumps(value, ensure_ascii=False)

    # ------------------------------------------------------------- assets

    def asset_url(self, relative: str) -> str:
        """URL fichier absolue d'une ressource (compatible sys._MEIPASS)."""
        return resource_path(relative).resolve().as_uri()

    def logo_data_url(self) -> str | None:
        """Logo encodé en Base64 (data URL) — fonctionne dans l'exe PyInstaller."""
        if self._logo_data_url is None:
            try:
                logo = resource_path("assets/logo.png")
                encoded = base64.b64encode(logo.read_bytes()).decode("ascii")
                self._logo_data_url = f"data:image/png;base64,{encoded}"
            except OSError:
                return None
        return self._logo_data_url

    def get_logo(self) -> str | None:
        """Expose le logo au JS — appelé après `pywebviewready`."""
        return self.logo_data_url()

    # ------------------------------------------------ compression (moteur)

    @staticmethod
    def _apply_safety_margin(target_mb: float) -> float:
        """Taille réellement visée par le moteur = cible demandée moins la
        marge de sécurité (ex. 20 Mo -> 19 Mo avec 5 %)."""
        return target_mb * (1 - SAFETY_MARGIN_PERCENT / 100)

    @staticmethod
    def _compress_one(path: Path, target: float, status, pad_to_mb: float | None = None):
        """Compresse un seul fichier via le moteur vidéo ou image.

        ``target`` est la cible envoyée au moteur (marge de sécurité déduite) ;
        ``pad_to_mb`` est la taille à laquelle le fichier est complété quand
        ``PAD_TO_EXACT_SIZE`` est activé (la même, marge déduite).
        """
        is_video = path.suffix.lower() in VIDEO_EXTS
        if is_video:
            result = video_engine.compress_video(path, target, status)
        else:
            result = image_engine.compress_image(path, target)

        if (
            PAD_TO_EXACT_SIZE
            and pad_to_mb
            and not getattr(result, "skipped", False)
            and result.output_path is not None
        ):
            wanted = int(float(pad_to_mb) * 1024 * 1024)
            added = pad_to_size(result.output_path, wanted)
            if added:
                result.final_size_mb = result.output_path.stat().st_size / (1024 * 1024)
                result.message += (
                    f" Padded with {added / (1024 * 1024):.2f} MB "
                    "to reach the exact target size."
                )
        if not is_video:
            status("Done.")
        return result

    @staticmethod
    def _record_history(path: Path, result, original_mb: float) -> None:
        """Ajoute une entrée d'historique pour une compression réussie."""
        final_mb = round(result.final_size_mb, 2)
        saved_percent = (
            round((1 - result.final_size_mb / original_mb) * 100, 1)
            if original_mb > 0
            else 0.0
        )
        entry = {
            "id": uuid.uuid4().hex,
            "filename": result.output_path.name,
            "original_path": os.path.abspath(str(path)),
            "output_path": os.path.abspath(str(result.output_path)),
            "original_size_mb": round(original_mb, 2),
            "compressed_size_mb": final_mb,
            "saved_percent": saved_percent,
            "date": datetime.now().strftime("%d/%m/%Y %H:%M"),
        }
        history = _load_history()
        history.insert(0, entry)  # plus récent en tête de liste
        _save_history(history)

    def _item_status(self, message: str) -> None:
        self._eval(f"window.__bfStatus && window.__bfStatus({self._js_str(message)})")

    def _batch_item(self, path: str, status: str, output_path: str | None = None) -> None:
        self._eval(
            "window.__bfBatchItem && window.__bfBatchItem("
            f"{self._js_str(path)}, {self._js_str(status)}, "
            f"{self._js_str(output_path) if output_path else 'null'})"
        )

    # ------------------------------------------------------- sélection

    def pick_files(self) -> list[str]:
        """Boîte de dialogue native : sélection multiple de fichiers."""
        if self._window is None:
            return []
        file_types = (
            "Supported files (*.mp4;*.mov;*.mkv;*.avi;*.webm;*.jpg;*.jpeg;*.png;*.webp)",
        )
        try:
            result = self._window.create_file_dialog(
                FileDialog.OPEN,
                directory=str(Path.home()),
                allow_multiple=True,
                file_types=file_types,
            )
        except Exception:  # noqa: BLE001
            result = None
        return list(result) if result else []

    def pick_folder(self) -> str | None:
        """Boîte de dialogue native : sélection d'un dossier."""
        if self._window is None:
            return None
        try:
            result = self._window.create_file_dialog(
                FileDialog.FOLDER,
                directory=str(Path.home()),
            )
        except Exception:  # noqa: BLE001
            result = None
        if result:
            return result[0]
        return None

    @staticmethod
    def _queue_entry(path: Path) -> dict:
        return {
            "path": str(path),
            "name": path.name,
            "size_mb": round(path.stat().st_size / (1024 * 1024), 2),
        }

    def expand_paths(self, paths: list[str]) -> list[dict]:
        """Valide et développe une liste de chemins : les dossiers sont
        parcourus récursivement pour trouver les fichiers supportés."""
        entries: list[dict] = []
        for raw in paths or []:
            p = Path(raw)
            if p.is_dir():
                try:
                    children = sorted(p.rglob("*"))
                except OSError:
                    continue
                for f in children:
                    if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS:
                        try:
                            entries.append(self._queue_entry(f))
                        except OSError:
                            continue
            elif p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS:
                try:
                    entries.append(self._queue_entry(p))
                except OSError:
                    continue
        return entries

    # ------------------------------------------------------------- actions

    def compress(self, file_path: str, target_mb: float) -> dict:
        """Lance la compression d'un seul fichier (API conservée)."""
        path = Path(file_path)
        if not path.is_file():
            return {"ok": False, "error": "File not found."}
        if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            return {"ok": False, "error": f"Unsupported format: {path.suffix}"}
        try:
            target = float(target_mb)
        except (TypeError, ValueError):
            return {"ok": False, "error": "Invalid target size."}
        if target <= 0:
            return {"ok": False, "error": "Target size must be > 0 MB."}
        effective_target = self._apply_safety_margin(target)
        print(
            f"[ByteFit] Target received: {target} MB "
            f"-> engine target: {effective_target:.2f} MB "
            f"(margin {SAFETY_MARGIN_PERCENT}%)"
        )

        def worker() -> None:
            try:
                result = self._compress_one(
                    path, effective_target, self._item_status, pad_to_mb=effective_target
                )
                print(
                    f"[ByteFit] Result for {path.name}: "
                    f"{result.final_size_mb:.2f} MB | {result.message}"
                )
            except Exception as exc:  # noqa: BLE001
                print(f"[ByteFit] Error on {path.name}: {exc!r}")
                traceback.print_exc()
                self._eval(
                    "window.__bfError && window.__bfError("
                    f"{self._js_str(str(exc))})"
                )
                return
            if getattr(result, "skipped", False):
                self._eval(
                    "window.__bfSkipped && window.__bfSkipped("
                    f"{self._js_str(result.message)})"
                )
                return
            self._record_history(path, result, path.stat().st_size / (1024 * 1024))
            self._eval(
                "window.__bfDone && window.__bfDone("
                + json.dumps(
                    {
                        "file": path.name,
                        "final_mb": round(result.final_size_mb, 2),
                        "output_path": str(result.output_path),
                        "message": result.message,
                    },
                    ensure_ascii=False,
                )
                + ")"
            )

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True}

    def compress_batch(self, paths: list[str], target_mb: float) -> dict:
        """Compression séquentielle de plusieurs fichiers (file d'attente)."""
        valid = [str(p) for p in (paths or []) if p]
        if not valid:
            return {"ok": False, "error": "The queue is empty."}
        try:
            target = float(target_mb)
        except (TypeError, ValueError):
            return {"ok": False, "error": "Invalid target size."}
        if target <= 0:
            return {"ok": False, "error": "Target size must be > 0 MB."}
        effective_target = self._apply_safety_margin(target)
        print(
            f"[ByteFit] Target received: {target} MB "
            f"-> engine target: {effective_target:.2f} MB "
            f"(margin {SAFETY_MARGIN_PERCENT}%, {len(valid)} file(s))"
        )

        def worker() -> None:
            total = len(valid)
            done = 0
            errors = 0
            for index, raw in enumerate(valid):
                path = Path(raw)
                name = path.name
                self._eval(
                    "window.__bfBatchProgress && window.__bfBatchProgress("
                    f"{index + 1}, {total}, {self._js_str(name)})"
                )
                self._batch_item(str(path), "Compressing...")
                try:
                    original_mb = path.stat().st_size / (1024 * 1024)
                    result = self._compress_one(
                        path, effective_target, self._item_status, pad_to_mb=effective_target
                    )
                    print(
                        f"[ByteFit] Result for {name}: "
                        f"{result.final_size_mb:.2f} MB | {result.message}"
                    )
                    if getattr(result, "skipped", False):
                        self._batch_item(str(path), "Done (already under target)")
                        done += 1
                    else:
                        self._record_history(path, result, original_mb)
                        self._batch_item(
                            str(path),
                            f"Done: {result.final_size_mb:.2f} MB",
                            str(result.output_path),
                        )
                        done += 1
                except Exception as exc:  # noqa: BLE001 — un fichier en échec ne bloque pas le lot
                    print(f"[ByteFit] Error on {name}: {exc!r}")
                    traceback.print_exc()
                    errors += 1
                    self._batch_item(str(path), "Error")
                    self._eval(
                        "window.__bfBatchItemError && window.__bfBatchItemError("
                        f"{self._js_str(str(path))}, {self._js_str(str(exc)[:300])})"
                    )
            self._eval(
                "window.__bfBatchDone && window.__bfBatchDone("
                + json.dumps({"done": done, "errors": errors, "total": total})
                + ")"
            )

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True}

    def handle_dropped_file(self, file_path: str) -> None:
        """Reçoit un fichier déposé sur la fenêtre (chemin natif Windows)."""
        self.handle_dropped_paths([file_path])

    def handle_dropped_paths(self, paths: list[str]) -> None:
        """Reçoit plusieurs fichiers/dossiers déposés sur la fenêtre."""
        entries = self.expand_paths(paths)
        if not entries:
            self._item_status("No supported files in the drop.")
            return
        self._eval(
            "window.__bfAddItems && window.__bfAddItems("
            + json.dumps(entries, ensure_ascii=False)
            + ")"
        )

    def open_folder(self, path: str) -> None:
        """Ouvre l'emplacement du fichier : s'il s'agit d'un fichier,
        l'explorateur l'ouvre avec le fichier sélectionné."""
        try:
            target = Path(path)
            if target.is_file():
                self.reveal_file(str(target))
                return
            folder = target if target.is_dir() else target.parent
            if os.name == "nt":
                os.startfile(str(folder))  # noqa: S606
            else:
                import subprocess
                import sys as _sys

                opener = "open" if _sys.platform == "darwin" else "xdg-open"
                subprocess.Popen(  # noqa: S603
                    [opener, str(folder)],
                    creationflags=(
                        subprocess.CREATE_NO_WINDOW
                        if _sys.platform == "win32"
                        else 0
                    ),
                )
        except OSError:
            pass

    def open_file(self, path: str) -> None:
        """Ouvre le fichier compressé avec l'application associée."""
        try:
            target = Path(path)
            if target.is_file() and os.name == "nt":
                os.startfile(str(target))  # noqa: S606
        except OSError:
            pass

    def reveal_file(self, path: str) -> None:
        """Sélectionne le fichier dans l'explorateur (explorer /select)."""
        try:
            target = str(Path(path))
            if os.name == "nt":
                subprocess.Popen(  # noqa: S603
                    ["explorer", f"/select,{target}"],
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
            else:
                # Sélection impossible hors Windows : on ouvre le dossier parent
                folder = Path(path).parent
                opener = "open" if sys.platform == "darwin" else "xdg-open"
                subprocess.Popen(  # noqa: S603
                    [opener, str(folder)],
                    creationflags=0,
                )
        except OSError:
            pass

    def reveal_output(self, original_path: str, output_path: str) -> None:
        """Bouton « Dossier » de l'historique : ouvre l'explorateur sur le
        dossier du fichier compressé avec le fichier sélectionné.

        Si ``output_path`` n'existe plus, on cherche un fichier
        ``<stem>*compress*`` dans le dossier du fichier d'origine.
        """
        target = None
        if output_path and os.path.isfile(output_path):
            target = output_path
        elif original_path:
            target = _find_compressed_sibling(original_path)

        if not target:
            # Dernier recours : ouvrir le dossier d'origine
            if original_path:
                self.open_folder(os.path.dirname(os.path.abspath(original_path)))
            return

        target = os.path.abspath(os.path.normpath(target))
        if os.name == "nt":
            # Chaîne unique sans espace après la virgule : /select,"<chemin>"
            subprocess.Popen(f'explorer /select,"{target}"')  # noqa: S603,S607
        else:
            self.open_folder(target)

    # ---------------------------------------------------- comparateur

    @staticmethod
    def _preview_dataurl(image_path: Path, max_width: int = 900) -> str:
        """Image → JPEG Base64, largeur max ``max_width`` px."""
        with Image.open(image_path) as im:
            img = im.copy()
        if img.mode != "RGB":
            img = img.convert("RGB")
        if img.width > max_width:
            ratio = max_width / img.width
            img = img.resize(
                (max_width, max(1, int(img.height * ratio))),
                Image.Resampling.LANCZOS,
            )
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=85)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

    @staticmethod
    def _extract_video_frame(video_path: Path, ffmpeg: str, tmp_dir: Path, tag: str) -> Path:
        """Extrait 1 frame (1 s, ou 20 % si vidéo très courte) en JPEG."""
        ffprobe = find_ffprobe()
        seek = 1.0
        if ffprobe:
            try:
                duration = video_engine.get_duration_seconds(video_path, ffprobe)
                if duration < 5:
                    seek = max(0.1, duration * 0.2)
            except Exception:  # noqa: BLE001 — on garde 1 s par défaut
                pass
        out = tmp_dir / f"{tag}_{video_path.stem}.jpg"
        cmd = [
            ffmpeg, "-y",
            "-ss", f"{seek:.2f}",
            "-i", str(video_path),
            "-frames:v", "1", "-q:v", "3",
            str(out),
        ]
        subprocess.run(cmd, capture_output=True, creationflags=NO_WINDOW)
        if not out.exists() or out.stat().st_size == 0:
            raise RuntimeError("Could not extract a frame from the video.")
        return out

    def get_comparison_preview(self, original_path: str, compressed_path: str) -> dict:
        """Retourne les aperçus JPEG Base64 original/compressé pour le
        comparateur Avant/Après. Appelé uniquement au clic sur « Comparer »."""
        try:
            orig = Path(original_path)
            comp = Path(compressed_path)
            if not orig.is_file() or not comp.is_file():
                return {"error": "File not found."}

            suffix = orig.suffix.lower()
            if suffix in IMAGE_EXTS:
                return {
                    "original": self._preview_dataurl(orig),
                    "compressed": self._preview_dataurl(comp),
                }
            if suffix in VIDEO_EXTS:
                ffmpeg = find_ffmpeg()
                if not ffmpeg:
                    return {"error": "ffmpeg not found."}
                with tempfile.TemporaryDirectory(prefix="bytefit_prev_") as td:
                    tmp = Path(td)
                    frame_orig = self._extract_video_frame(orig, ffmpeg, tmp, "orig")
                    frame_comp = self._extract_video_frame(comp, ffmpeg, tmp, "comp")
                    return {
                        "original": self._preview_dataurl(frame_orig),
                        "compressed": self._preview_dataurl(frame_comp),
                    }
            return {"error": f"Unsupported format: {suffix}"}
        except Exception as exc:  # noqa: BLE001 — message affiché dans la modale
            return {"error": str(exc)}

    def get_history(self) -> list[dict]:
        """Historique des compressions, plus récentes en premier.

        Ajoute un flag ``exists`` pour que l'UI désactive les actions
        quand le fichier a été déplacé ou supprimé.
        """
        items = _load_history()
        for item in items:
            original = item.get("original_path") or ""
            output = item.get("output_path") or item.get("path") or ""
            resolved = None
            if output and Path(output).is_file():
                resolved = output
            elif original:
                resolved = _find_compressed_sibling(original)
            item["resolved_output"] = resolved
            item["exists"] = bool(resolved)
        return items

    def clear_history(self) -> None:
        try:
            Path(HISTORY_FILE).unlink(missing_ok=True)
        except OSError:
            pass

    # ------------------------------------------------- contrôles fenêtre

    def window_minimize(self) -> None:
        if self._window is not None:
            self._window.minimize()

    def window_toggle_maximize(self) -> None:
        if self._window is None:
            return
        if getattr(self, "_maximized", False):
            self._window.restore()
        else:
            self._window.maximize()

    def window_close(self) -> None:
        if self._window is not None:
            self._window.destroy()


def main() -> None:
    api = JsApi()
    index_path = resource_path("ui/index.html")

    window = webview.create_window(
        APP_NAME,
        url=str(index_path),
        js_api=api,
        width=WINDOW_WIDTH,
        height=WINDOW_HEIGHT,
        min_size=(760, 560),
        frameless=True,
        easy_drag=False,
        background_color="#0A0B0E",
    )
    api._window = window  # « _ » : pywebview n'expose pas les attributs privés au JS

    # Glisser-déposer natif : pywebview intercepte le drop au niveau Win32
    # et expose le vrai chemin via event['dataTransfer']['files'][*]
    # ['pywebviewFullPath']. Sans ce handler, WebView2 ouvrirait le fichier
    # dans la fenêtre au lieu de le déposer.
    def on_window_loaded() -> None:
        def on_drop(event) -> None:
            files = (event.get("dataTransfer") or {}).get("files") or []
            paths = [
                f["pywebviewFullPath"]
                for f in files
                if f.get("pywebviewFullPath")
            ]
            if paths:
                api.handle_dropped_paths(paths)

        window.dom.document.events.drop += DOMEventHandler(
            on_drop, prevent_default=True, stop_propagation=True
        )

    # Suit l'état d'agrandissement pour que le bouton ▢ toggle
    # correctement (maximize/restore).
    window.events.maximized += lambda *a, **k: setattr(api, "_maximized", True)
    window.events.restored += lambda *a, **k: setattr(api, "_maximized", False)

    window.events.loaded += on_window_loaded
    webview.start(
        gui="edgechromium",
        private_mode=False,
        storage_path=os.path.join(APP_DATA_DIR, "WebView2"),
        icon=str(resource_path("assets/icon.ico")),
    )
    # Ferme proprement le processus — évite les ByteFit.exe fantômes.
    os._exit(0)


if __name__ == "__main__":
    main()