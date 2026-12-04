"""ByteFit — interface graphique de compression vidéo/image vers un poids cible."""

from __future__ import annotations

import os
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path

import customtkinter as ctk
from tkinter import filedialog, messagebox
from tkinterdnd2 import DND_FILES, TkinterDnD

from core import image as image_engine
from core import video as video_engine
from utils.ffmpeg_helper import ffmpeg_available

APP_NAME = "ByteFit"
APP_VERSION = "1.0"

SUPPORTED_EXTENSIONS = (
    video_engine.SUPPORTED_VIDEO_EXTENSIONS | image_engine.SUPPORTED_IMAGE_EXTENSIONS
)

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


def resource_path(relative: str) -> Path:
    """Chemin vers une ressource, compatible PyInstaller (sys._MEIPASS)."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / relative


class ByteFitApp:
    def __init__(self, root: TkinterDnD.Tk) -> None:
        self.root = root
        self.root.title(f"{APP_NAME} v{APP_VERSION}")
        self.root.geometry("560x640")
        self.root.minsize(520, 600)
        self.root.configure(bg="#1e1e1e")

        self.selected_file: Path | None = None
        self.events: queue.Queue = queue.Queue()
        self.busy = False

        self._build_ui()
        self._poll_events()
        # Délai nécessaire pour remplacer l'icône par défaut de Windows
        self.root.after(250, self._set_window_icon)

    def _set_window_icon(self) -> None:
        try:
            icon_path = resource_path("assets/icon.ico")
            if icon_path.exists():
                self.root.iconbitmap(str(icon_path))
            logo_path = resource_path("assets/logo.png")
            if logo_path.exists():
                self.root.iconphoto(True, tk.PhotoImage(file=str(logo_path)))
        except tk.TclError:
            pass

    # ------------------------------------------------------------------ UI

    def _build_ui(self) -> None:
        self.root.grid_columnconfigure(0, weight=1)
        self.root.grid_rowconfigure(2, weight=1)

        header = ctk.CTkLabel(
            self.root,
            text=APP_NAME,
            font=ctk.CTkFont(size=28, weight="bold"),
        )
        header.grid(row=0, column=0, pady=(24, 4))
        subtitle = ctk.CTkLabel(
            self.root,
            text="Compressez vos vidéos et images à un poids cible exact (Mo)",
            text_color="gray",
            font=ctk.CTkFont(size=13),
        )
        subtitle.grid(row=1, column=0, pady=(0, 16))

        # Zone de drag & drop
        self.drop_frame = ctk.CTkFrame(self.root, corner_radius=12)
        self.drop_frame.grid(row=2, column=0, sticky="nsew", padx=32, pady=(0, 12))
        self.drop_frame.grid_columnconfigure(0, weight=1)
        self.drop_frame.grid_rowconfigure(1, weight=1)

        self.drop_label = ctk.CTkLabel(
            self.drop_frame,
            text="Glissez-déposez un fichier ici\nou cliquez pour parcourir",
            font=ctk.CTkFont(size=15),
            text_color="gray",
        )
        self.drop_label.grid(row=0, column=0, pady=(30, 0))

        self.file_label = ctk.CTkLabel(
            self.drop_frame, text="", font=ctk.CTkFont(size=12), text_color="gray"
        )
        self.file_label.grid(row=0, column=0, pady=(70, 0))

        self.browse_button = ctk.CTkButton(
            self.drop_frame,
            text="Parcourir",
            width=140,
            command=self._browse_file,
        )
        self.browse_button.grid(row=1, column=0, pady=20)

        self.drop_frame.drop_target_register(DND_FILES)
        self.drop_frame.dnd_bind("<<Drop>>", self._on_drop)
        self.drop_frame.dnd_bind("<<DragEnter>>", lambda e: self._highlight(True))
        self.drop_frame.dnd_bind("<<DragLeave>>", lambda e: self._highlight(False))

        # Taille cible
        size_frame = ctk.CTkFrame(self.root, fg_color="transparent")
        size_frame.grid(row=3, column=0, sticky="ew", padx=32, pady=(0, 12))

        ctk.CTkLabel(
            size_frame, text="Taille cible (Mo)", font=ctk.CTkFont(weight="bold")
        ).grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 8))

        presets = [("Discord (10 Mo)", "10"), ("Mail (25 Mo)", "25"), ("Web (1 Mo)", "1")]
        for col, (label, value) in enumerate(presets):
            ctk.CTkButton(
                size_frame,
                text=label,
                width=130,
                fg_color="#2b2b2b",
                hover_color="#3a3a3a",
                command=lambda v=value: self.size_entry.delete(0, "end") or self.size_entry.insert(0, v),
            ).grid(row=1, column=col, padx=(0, 8))

        self.size_entry = ctk.CTkEntry(
            size_frame, width=110, placeholder_text="ex: 8.5"
        )
        self.size_entry.grid(row=1, column=3, sticky="e")
        self.size_entry.insert(0, "10")

        # Barre de progression + statut
        self.progress = ctk.CTkProgressBar(self.root, mode="indeterminate")
        self.progress.grid(row=4, column=0, sticky="ew", padx=32, pady=(0, 8))
        self.progress.set(0)

        self.status_label = ctk.CTkLabel(
            self.root, text="Prêt.", text_color="gray", font=ctk.CTkFont(size=12)
        )
        self.status_label.grid(row=5, column=0, pady=(0, 4))

        # Bouton compresser + résultat
        self.compress_button = ctk.CTkButton(
            self.root,
            text="Compresser",
            height=42,
            font=ctk.CTkFont(size=15, weight="bold"),
            command=self._start_compression,
            state="disabled",
        )
        self.compress_button.grid(row=6, column=0, sticky="ew", padx=32, pady=(8, 4))

        self.result_label = ctk.CTkLabel(
            self.root, text="", font=ctk.CTkFont(size=12), text_color="#4CAF50"
        )
        self.result_label.grid(row=7, column=0, pady=(4, 4))

        self.open_folder_button = ctk.CTkButton(
            self.root,
            text="Ouvrir le dossier",
            fg_color="#2b2b2b",
            hover_color="#3a3a3a",
            command=self._open_folder,
            state="disabled",
        )
        self.open_folder_button.grid(row=8, column=0, pady=(0, 20))

        if not ffmpeg_available():
            self.status_label.configure(
                text="Attention : ffmpeg introuvable (requis pour les vidéos).",
                text_color="#FF9800",
            )

        self.last_output: Path | None = None

    # ------------------------------------------------------------- events

    def _poll_events(self) -> None:
        try:
            while True:
                kind, payload = self.events.get_nowait()
                self._handle_event(kind, payload)
        except queue.Empty:
            pass
        self.root.after(80, self._poll_events)

    def _handle_event(self, kind: str, payload) -> None:
        if kind == "status":
            self.status_label.configure(text=payload, text_color="gray")
        elif kind == "done":
            self.busy = False
            self.progress.stop()
            self.progress.set(0)
            result = payload
            if getattr(result, "skipped", False):
                self.status_label.configure(
                    text=result.message, text_color="#FF9800"
                )
            else:
                self.status_label.configure(text=result.message, text_color="#4CAF50")
                self.result_label.configure(
                    text=f"Poids final : {result.final_size_mb:.2f} Mo"
                )
                self.last_output = result.output_path
                self.open_folder_button.configure(state="normal")
            self.compress_button.configure(state="normal" if self.selected_file else "disabled")
        elif kind == "error":
            self.busy = False
            self.progress.stop()
            self.progress.set(0)
            messagebox.showerror(APP_NAME, str(payload))
            self.status_label.configure(text="Erreur.", text_color="#F44336")
            self.compress_button.configure(state="normal" if self.selected_file else "disabled")

    def _emit(self, kind: str, payload=None) -> None:
        self.events.put((kind, payload))

    # ------------------------------------------------------------ actions

    def _highlight(self, active: bool) -> None:
        self.drop_frame.configure(
            border_width=2,
            border_color="#1f6aa5" if active else "#2b2b2b",
        )

    def _on_drop(self, event) -> None:
        # tkinterdnd2 peut renvoyer plusieurs fichiers séparés par des espaces
        raw = event.data.strip("{}")
        path = raw.split("} {")[0].strip("{")
        self._set_file(Path(path))

    def _browse_file(self) -> None:
        extensions = " ".join(f"*{e}" for e in sorted(SUPPORTED_EXTENSIONS))
        path = filedialog.askopenfilename(
            title="Choisir un fichier",
            filetypes=[("Fichiers supportés", extensions), ("Tous les fichiers", "*.*")],
        )
        if path:
            self._set_file(Path(path))

    def _set_file(self, path: Path) -> None:
        if not path.is_file():
            messagebox.showerror(APP_NAME, "Fichier introuvable.")
            return
        if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            messagebox.showerror(
                APP_NAME,
                f"Format non supporté : {path.suffix}\n"
                "Formats : " + ", ".join(sorted(SUPPORTED_EXTENSIONS)),
            )
            return
        self.selected_file = path
        size_mb = path.stat().st_size / (1024 * 1024)
        self.drop_label.configure(text="Fichier sélectionné :")
        self.file_label.configure(
            text=f"{path.name}\n{size_mb:.2f} Mo", text_color="white"
        )
        self.compress_button.configure(state="normal")
        self.result_label.configure(text="")
        self.open_folder_button.configure(state="disabled")
        self.last_output = None

    def _parse_target(self) -> float | None:
        try:
            value = float(self.size_entry.get().replace(",", "."))
        except ValueError:
            messagebox.showerror(APP_NAME, "La taille cible doit être un nombre (ex : 8 ou 15.5).")
            return None
        if value <= 0:
            messagebox.showerror(APP_NAME, "La taille cible doit être supérieure à 0 Mo.")
            return None
        return value

    def _start_compression(self) -> None:
        if self.busy or self.selected_file is None:
            return
        target = self._parse_target()
        if target is None:
            return

        self.busy = True
        self.compress_button.configure(state="disabled")
        self.open_folder_button.configure(state="disabled")
        self.result_label.configure(text="")
        self.progress.start()
        self.status_label.configure(text="Démarrage...", text_color="gray")

        threading.Thread(
            target=self._worker,
            args=(self.selected_file, target),
            daemon=True,
        ).start()

    def _worker(self, file_path: Path, target_mb: float) -> None:
        try:
            ext = file_path.suffix.lower()
            if ext in video_engine.SUPPORTED_VIDEO_EXTENSIONS:
                result = video_engine.compress_video(
                    file_path, target_mb, self._emit_status
                )
            else:
                result = image_engine.compress_image(file_path, target_mb)
                self._emit_status("Terminé.")
            self._emit("done", result)
        except Exception as exc:  # noqa: BLE001 — affiché à l'utilisateur
            self._emit("error", exc)

    def _emit_status(self, message: str) -> None:
        self.events.put(("status", message))

    def _open_folder(self) -> None:
        if self.last_output and self.last_output.exists():
            os.startfile(str(self.last_output.parent))  # noqa: S606


def main() -> None:
    root = TkinterDnD.Tk()
    ByteFitApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
