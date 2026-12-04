<div align="center">
  <img src="assets/logo.png" alt="ByteFit Logo" width="96" />
  <h1>ByteFit</h1>
  <p><strong>Compressez vos vidéos et images au poids exact voulu (en Mo).<br />Rapide, sans limite de taille, et 100 % hors-ligne sur Windows.</strong></p>

  <p>
    <a href="https://github.com/EyroxDZN/ByteFit/releases/download/v1.0.0/ByteFit.exe">
      <img src="https://img.shields.io/badge/Télécharger-ByteFit.exe-06B6D4?style=for-the-badge&logo=windows&logoColor=white" alt="Télécharger ByteFit.exe" />
    </a>
    <a href="https://github.com/EyroxDZN/ByteFit/releases">
      <img src="https://img.shields.io/github/v/release/EyroxDZN/ByteFit?style=for-the-badge&color=3B82F6&label=Version" alt="Version" />
    </a>
    <img src="https://img.shields.io/badge/Windows-10%20%2F%2011-1E293B?style=for-the-badge&logo=windows11&logoColor=white" alt="Windows 10/11" />
    <img src="https://img.shields.io/badge/Confidentialité-100%25%20Local-10B981?style=for-the-badge" alt="100% Local" />
  </p>

  <p>
    <a href="#-aperçu">Aperçu</a> •
    <a href="#-fonctionnalités">Fonctionnalités</a> •
    <a href="#-installation">Installation</a> •
    <a href="#-compilation">Compiler les sources</a>
  </p>

  <br />

  <img src="assets/preview-main.png" alt="Interface principale de ByteFit" width="820" />
</div>

<br />

## Pourquoi ByteFit ?

La plupart des compresseurs en ligne imposent une limite de poids, ajoutent un filigrane ou envoient vos fichiers personnels sur des serveurs externes. **ByteFit** tourne entièrement sur votre PC et calcule automatiquement les paramètres d'encodage optimaux pour atteindre **exactement** la taille cible demandée.

* **Précision au Mo près :** Fini les fichiers qui font 10,4 Mo au lieu des 10 Mo autorisés par Discord.
* **Zéro serveur, zéro attente :** Tout est traité localement par votre processeur avec FFmpeg embarqué.
* **Contrôle qualité immédiat :** Comparez visuellement l'original et le fichier compressé avant même d'ouvrir votre dossier.

---

## Aperçu

<table>
  <tr>
    <td width="50%" align="center">
      <strong>Comparateur visuel Avant / Après</strong><br />
      <sub>Curseur interactif pour vérifier la netteté des vidéos et images</sub>
    </td>
    <td width="50%" align="center">
      <strong>Historique & Économies locales</strong><br />
      <sub>Suivi du stockage gagné et accès direct au fichier</sub>
    </td>
  </tr>
  <tr>
    <td>
      <img src="assets/preview-compare.png" alt="Comparateur Avant Après ByteFit" width="100%" />
    </td>
    <td>
      <img src="assets/preview-history.png" alt="Onglet Historique ByteFit" width="100%" />
    </td>
  </tr>
</table>

---

## Fonctionnalités

* **Poids cible sur mesure & Raccourcis :** Choisissez librement votre taille en Mo ou utilisez les présets en un clic (**Discord 10 Mo**, **Mail 25 Mo**, **Web 1 Mo**).
* **Moteur vidéo Two-Pass (FFmpeg) :** Analyse la vidéo en deux passes pour calculer le bitrate audio/vidéo idéal et préserver un maximum de détails sous le poids fixé.
* **Optimisation d'images intelligente (Pillow) :** Ajuste dynamiquement la qualité et la résolution des fichiers `.jpg`, `.png` et `.webp`.
* **Compression par lots (Batch) :** Glissez-déposez plusieurs fichiers ou un dossier complet pour les compresser à la chaîne dans une file d'attente fluide.
* **Comparateur Avant / Après intégré :** Superpose l'original et le résultat (extraction d'image instantanée pour les vidéos) avec un curseur gauche/droite.
* **Historique persistant :** Enregistre localement vos compressions, affiche le pourcentage économisé et permet de sélectionner directement le fichier dans l'Explorateur Windows.

---

## Installation

1. Rendez-vous sur la page **[Releases](https://github.com/EyroxDZN/ByteFit/releases/latest)**.
2. Téléchargez le fichier **`ByteFit.exe`** (FFmpeg est déjà inclus à l'intérieur, aucune installation requise).
3. Double-cliquez sur **`ByteFit.exe`** pour lancer le logiciel.

> **Note concernant Windows SmartScreen :** Comme `ByteFit.exe` est un logiciel indépendant non signé par un certificat payant, Windows peut afficher un écran bleu *« Windows a protégé votre ordinateur »* au premier lancement. Cliquez simplement sur **Informations complémentaires** puis sur **Exécuter quand même**.

---

## Compilation

Si vous souhaitez modifier le code source ou recompiler votre propre exécutable :

### Prérequis
* **Python 3.11+** sur Windows
* **FFmpeg** et **FFprobe** accessibles dans le `PATH` système

### Lancer en développement
```bash
git clone [https://github.com/EyroxDZN/ByteFit.git](https://github.com/EyroxDZN/ByteFit.git)
cd ByteFit
pip install -r requirements.txt
python main.py
```

### Générer l'exécutable autonome (`.exe`)
```bash
python build.py
```
L'exécutable final sera généré dans `dist/ByteFit.exe`.

---

<div align="center">
  <sub>Développé par <a href="https://github.com/EyroxDZN">EyroxDZN</a> — Tout reste sur votre ordinateur.</sub>
</div>