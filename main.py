"""ByteFit — interface graphique pywebview de compression vidéo/image.

La logique de compression reste dans ``core/`` et ``utils/`` ; ce fichier
n'expose qu'une API JavaScript (``window.pywebview.api``) consommée par
``ui/index.html``.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import threading
import uuid
from datetime import datetime
from pathlib import Path

import webview
from webview.dom import DOMEventHandler

from core import image as image_engine
from core import video as video_engine

APP_NAME = "ByteFit"
APP_VERSION = "1.0"
WINDOW_WIDTH = 920
WINDOW_HEIGHT = 660

SUPPORTED_EXTENSIONS = (
    video_engine.SUPPORTED_VIDEO_EXTENSIONS | image_engine.SUPPORTED_IMAGE_EXTENSIONS
)

# Historique local des compressions — %LOCALAPPDATA%\ByteFit\history.json
# (créé automatiquement ; n'encombre ni le projet ni le dépôt Git)
_LOCAL_APPDATA = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
_HISTORY_DIR = _LOCAL_APPDATA / "ByteFit"
HISTORY_FILE = _HISTORY_DIR / "history.json"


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
        return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []


def _save_history(entries: list[dict]) -> None:
    try:
        _HISTORY_DIR.mkdir(parents=True, exist_ok=True)
        HISTORY_FILE.write_text(
            json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except OSError:
        pass


class JsApi:
    """Pont entre le JavaScript de ui/index.html et le moteur Python."""

    def __init__(self) -> None:
        self.window: webview.Window | None = None
        self._logo_data_url: str | None = None

    # ---------------------------------------------------------- utilitaires

    def _eval(self, expression: str) -> None:
        if self.window is not None:
            try:
                self.window.evaluate_js(expression)
            except Exception:  # noqa: BLE001 — fenêtre peut être fermée
                pass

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

    # ------------------------------------------------------------- actions

    def pick_file(self) -> str | None:
        """Ouvre la boîte de dialogue native de sélection de fichier."""
        if self.window is None:
            return None
        file_types = (
            "Fichiers supportés (*.mp4;*.mov;*.mkv;*.avi;*.webm;*.jpg;*.jpeg;*.png;*.webp)",
        )
        try:
            result = self.window.create_file_dialog(
                webview.OPEN_DIALOG,
                directory=str(Path.home()),
                allow_multiple=False,
                file_types=file_types,
            )
        except Exception:  # noqa: BLE001
            result = None
        if result:
            return result[0]
        return None

    def compress(self, file_path: str, target_mb: float) -> dict:
        """Lance la compression dans un thread et notifie le JS en direct."""
        path = Path(file_path)
        suffix = path.suffix.lower()

        if not path.is_file():
            return {"ok": False, "error": "Fichier introuvable."}
        if suffix not in SUPPORTED_EXTENSIONS:
            return {
                "ok": False,
                "error": f"Format non supporté : {suffix}",
            }
        try:
            target = float(target_mb)
        except (TypeError, ValueError):
            return {"ok": False, "error": "Taille cible invalide."}
        if target <= 0:
            return {"ok": False, "error": "La taille cible doit être > 0 Mo."}

        original_mb = path.stat().st_size / (1024 * 1024)
        is_video = suffix in video_engine.SUPPORTED_VIDEO_EXTENSIONS

        def status(message: str) -> None:
            self._eval(f"window.__bfStatus && window.__bfStatus({self._js_str(message)})")

        def worker() -> None:
            try:
                if is_video:
                    result = video_engine.compress_video(path, target, status)
                else:
                    result = image_engine.compress_image(path, target)
                    status("Terminé.")
            except Exception as exc:  # noqa: BLE001 — affiché dans l'UI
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

            self._eval(
                "window.__bfDone && window.__bfDone("
                + json.dumps(
                    {
                        "file": path.name,
                        "original_mb": round(original_mb, 2),
                        "final_mb": round(result.final_size_mb, 2),
                        "target_mb": target,
                        "output_path": str(result.output_path),
                        "message": result.message,
                    },
                    ensure_ascii=False,
                )
                + ")"
            )

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True}

    def handle_dropped_file(self, file_path: str) -> None:
        """Reçoit un fichier déposé sur la fenêtre (chemin natif Windows)."""
        path = Path(file_path)
        if not path.is_file():
            return
        if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            self._eval(
                "window.__bfStatus && window.__bfStatus("
                + self._js_str(f"Format non supporté : {path.suffix}")
                + ")"
            )
            return
        size_mb = path.stat().st_size / (1024 * 1024)
        payload = {
            "path": str(path),
            "name": path.name,
            "size_mb": round(size_mb, 2),
        }
        self._eval(
            "window.__bfDrop && window.__bfDrop("
            + json.dumps(payload, ensure_ascii=False)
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

    def get_history(self) -> list[dict]:
        """Historique des compressions, plus récentes en premier.

        Ajoute un flag ``exists`` pour que l'UI désactive les actions
        quand le fichier a été déplacé ou supprimé.
        """
        items = _load_history()
        for item in items:
            output = item.get("output_path") or item.get("path")
            original = item.get("original_path") or ""
            item["exists"] = bool(
                (output and Path(output).is_file())
                or (original and _find_compressed_sibling(original))
            )
        return items

    def clear_history(self) -> None:
        try:
            HISTORY_FILE.unlink(missing_ok=True)
        except OSError:
            pass

    # ------------------------------------------------- contrôles fenêtre

    def window_minimize(self) -> None:
        if self.window is not None:
            self.window.minimize()

    def window_toggle_maximize(self) -> None:
        if self.window is None:
            return
        if getattr(self, "_maximized", False):
            self.window.restore()
        else:
            self.window.maximize()

    def window_close(self) -> None:
        if self.window is not None:
            self.window.destroy()


def main() -> None:
    api = JsApi()
    index_path = resource_path("ui/index.html")

    window = webview.create_window(
        f"{APP_NAME} v{APP_VERSION}",
        url=str(index_path),
        js_api=api,
        width=WINDOW_WIDTH,
        height=WINDOW_HEIGHT,
        min_size=(760, 560),
        frameless=True,
        easy_drag=False,
        background_color="#0A0B0E",
    )
    api.window = window

    # Glisser-déposer natif : pywebview intercepte le drop au niveau Win32
    # et expose le vrai chemin via event['dataTransfer']['files'][*]
    # ['pywebviewFullPath']. Sans ce handler, WebView2 ouvrirait le fichier
    # dans la fenêtre au lieu de le déposer.
    def on_window_loaded() -> None:
        def on_drop(event) -> None:
            files = (event.get("dataTransfer") or {}).get("files") or []
            full_path = next(
                (
                    f.get("pywebviewFullPath")
                    for f in files
                    if f.get("pywebviewFullPath")
                ),
                None,
            )
            if full_path:
                api.handle_dropped_file(full_path)

        window.dom.document.events.drop += DOMEventHandler(
            on_drop, prevent_default=True, stop_propagation=True
        )

    # Suit l'état d'agrandissement pour que le bouton ▢ toggle
    # correctement (maximize/restore).
    window.events.maximized += lambda *a, **k: setattr(api, "_maximized", True)
    window.events.restored += lambda *a, **k: setattr(api, "_maximized", False)

    window.events.loaded += on_window_loaded
    webview.start(icon=str(resource_path("assets/icon.ico")))


if __name__ == "__main__":
    main()
