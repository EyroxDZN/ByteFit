<div align="center">
  <img src="assets/logo.png" alt="ByteFit Logo" width="110" />
  <h1>ByteFit</h1>
  <p><strong>Compressez vos vidéos et images au poids exact voulu (en Mo) — 100 % hors-ligne et gratuit.</strong></p>

  <p>
    <a href="https://github.com/EyroxDZN/ByteFit/releases/latest">
      <img src="https://img.shields.io/badge/Télécharger-ByteFit.exe-3B82F6?style=for-the-badge&logo=windows" alt="Télécharger ByteFit" />
    </a>
  </p>
</div>

<p align="center">
  <img src="assets/preview.png" alt="Aperçu de ByteFit" width="520" />
</p>

## Fonctionnalités

- **Poids cible exact :** Choisissez la taille finale en Mo (ou utilisez les raccourcis **Discord**, **Mail**, **Web**).
- **Vidéo (Two-Pass FFmpeg) :** Calcul automatique du bitrate optimal pour garder la meilleure qualité possible sous le poids demandé.
- **Image (Pillow) :** Ajustement automatique de la qualité et des dimensions.
- **Glisser-déposer :** Interface sombre simple, sans installation et sans fenêtre de commande.

## Développement

```bash
pip install -r requirements.txt   # pywebview + Pillow
python main.py                    # nécessite FFmpeg dans le PATH (ou ./bin/)
```

L'interface est en HTML/CSS/JS (`ui/index.html`) affichée dans une fenêtre sans bordure via **pywebview** ; la logique de compression reste dans `core/` et `utils/`.

## Téléchargement (Windows)

1. Allez dans l'onglet **[Releases](https://github.com/EyroxDZN/ByteFit/releases/latest)**.
2. Téléchargez **`ByteFit.exe`** et lancez-le d'un double-clic.