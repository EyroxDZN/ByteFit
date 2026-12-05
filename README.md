<div align="center">
  <img src="assets/logo.png" alt="ByteFit Logo" width="96" />
  <h1>ByteFit</h1>
  <p><strong>Compress videos and images to your exact target file size (in MB).<br />Fast, no file size limits, and 100% offline on Windows.</strong></p>

  <p>
    <a href="https://github.com/EyroxDZN/ByteFit/releases/latest/download/ByteFit_1.0.1_x64-setup.exe">
      <img src="https://img.shields.io/badge/Download-Windows%20x64%20Installer-06B6D4?style=for-the-badge&logo=windows&logoColor=white" alt="Download ByteFit Installer" />
    </a>
    <a href="https://github.com/EyroxDZN/ByteFit/releases">
      <img src="https://img.shields.io/github/v/release/EyroxDZN/ByteFit?style=for-the-badge&color=3B82F6&label=Version" alt="Version" />
    </a>
    <img src="https://img.shields.io/badge/Windows-10%20%2F%2011%20(64--bit)-1E293B?style=for-the-badge&logo=windows11&logoColor=white" alt="Windows 10/11 64-bit" />
    <img src="https://img.shields.io/badge/Privacy-100%25%20Local-10B981?style=for-the-badge" alt="100% Local" />
  </p>

  <p>
    <a href="#-preview">Preview</a> •
    <a href="#-features">Features</a> •
    <a href="#-installation">Installation</a> •
    <a href="#-build-from-source">Build from Source</a>
  </p>

  <br />

  <img src="assets/preview-main.png" alt="ByteFit Main Interface" width="820" />
</div>

<br />

## Why ByteFit?

Most online compressors enforce strict upload limits, add watermarks, or send your personal media to external servers. **ByteFit** runs entirely on your PC and automatically computes the optimal encoding parameters to hit your **exact** target size.

* **Down-to-the-MB Precision:** No more 20.4 MB exports when Discord requires under 20 MB.
* **Zero Servers, Zero Waiting:** Everything is processed locally on your machine using bundled FFmpeg.
* **Instant Quality Check:** Visually compare the original and compressed output before opening your folder.

---

## Preview

<table>
  <tr>
    <td width="50%" align="center">
      <strong>Interactive Before / After Comparator</strong><br />
      <sub>Drag the slider to inspect video and image sharpness</sub>
    </td>
    <td width="50%" align="center">
      <strong>Local History & Storage Saved</strong><br />
      <sub>Track space saved and highlight compressed files in Explorer</sub>
    </td>
  </tr>
  <tr>
    <td>
      <img src="assets/preview-compare.png" alt="ByteFit Before After Comparator" width="100%" />
    </td>
    <td>
      <img src="assets/preview-history.png" alt="ByteFit History Tab" width="100%" />
    </td>
  </tr>
</table>

---

## Features

* **Custom Target Size & One-Click Presets:** Enter any target size in MB or pick a preset (**Discord · 20 MB**, **Email · 25 MB**, **Web · 1 MB**).
* **Two-Pass Video Engine (FFmpeg):** Analyzes video streams in two passes to allocate the highest possible bitrate within your size budget.
* **Smart Image Optimization (Pillow):** Dynamically tunes quality and dimensions for `.jpg`, `.png`, and `.webp` files.
* **Batch Compression:** Drag and drop multiple files or an entire folder to process everything sequentially in a clean queue.
* **Built-in Before / After Slider:** Overlays the original and compressed versions (with instant frame extraction for videos) for side-by-side comparison.
* **Persistent Local History:** Logs every compression locally, tracks total storage saved, and reveals output files directly in Windows Explorer.

---

## Installation

1. Click **[Download Windows x64 Installer](https://github.com/EyroxDZN/ByteFit/releases/latest/download/ByteFit_1.0.1_x64-setup.exe)** (`ByteFit_1.0.1_x64-setup.exe` — FFmpeg is already bundled inside).
2. Run the installer to set up ByteFit in `Program Files` with Start Menu and optional Desktop shortcuts.

> **Note about Windows SmartScreen:** Because `ByteFit` is an independent app without a paid code-signing certificate, Windows may show a *"Windows protected your PC"* prompt on first launch. Click **More info** → **Run anyway**.

---

## Build from Source

### Prerequisites
* **Python 3.11+** on Windows (64-bit)
* **FFmpeg** and **FFprobe** available in your system `PATH`
* **Inno Setup 6** (`ISCC.exe`) to compile the Windows installer

### Run in Development
```bash
git clone [https://github.com/EyroxDZN/ByteFit.git](https://github.com/EyroxDZN/ByteFit.git)
cd ByteFit
pip install -r requirements.txt
python main.py
```

### Build Standalone Executable & Installer
```bash
python build.py
```
This generates both `dist/ByteFit.exe` and `dist/ByteFit_1.0.1_x64-setup.exe`.

---

<div align="center">
  <sub>Built by <a href="https://github.com/EyroxDZN">EyroxDZN</a> — Everything stays on your computer.</sub>
</div>