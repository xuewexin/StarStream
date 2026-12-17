<div align="center">

<p align="center">
  <b>Langues :</b><br>
  <a href="README.md">简体中文</a> •
  <a href="README_zh-TW.md">繁體中文</a> •
  <a href="README_en.md">English</a> •
  <a href="README_ja.md">日本語</a> •
  <a href="README_ko.md">한국어</a> •
  <a href="README_fr.md">Français</a> •
  <a href="README_de.md">Deutsch</a> •
  <a href="README_es.md">Español</a> •
  <a href="README_ru.md">Русский</a> •
  <a href="README_pt.md">Português</a>
</p>

<p align="center">
  <img src="docs/images/starstream_logo.png" width="144" alt="StarStream Pro Logo">
</p>

# StarStream Pro — Sniffeur et téléchargeur multimédia tout-en-un

**Extension multiplateforme de détection de médias et de fichiers · Client bureau multithread de niveau industriel · Application Android native avec muxage matériel**

[![GitHub Release](https://img.shields.io/github/v/release/xuewexin/StarStream?style=flat-square&color=2563eb&label=Release)](https://github.com/xuewexin/StarStream/releases)
[![Stars](https://img.shields.io/github/stars/xuewexin/StarStream?style=flat-square&color=f5c518&label=Stars)](https://github.com/xuewexin/StarStream/stargazers)
[![Downloads](https://img.shields.io/github/downloads/xuewexin/StarStream/total?style=flat-square&color=10b981&label=Downloads)](https://github.com/xuewexin/StarStream/releases)
[![Desktop](https://img.shields.io/badge/Desktop-64bit%20Client-0284c7.svg?style=flat-square)](#)
[![Android](https://img.shields.io/badge/Android-7.0%2B%20APK-10b981.svg?style=flat-square)](#)
[![Extension](https://img.shields.io/badge/Browser%20Extension-Manifest%20V3-7c3aed.svg?style=flat-square)](#)
[![License](https://img.shields.io/badge/License-MIT-0ea5e9.svg?style=flat-square)](LICENSE)

<br>

<p align="center">
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.1/StarStream_v3.4.1_Portable.zip">
    <img src="https://img.shields.io/badge/Suite%20Portable-StarStream_v3.4.1_Portable.zip-2563eb?style=for-the-badge" alt="Télécharger le package portable">
  </a>
  &nbsp;&nbsp;
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.1/StarStream.exe">
    <img src="https://img.shields.io/badge/Client%20Indépendant-StarStream.exe-059669?style=for-the-badge" alt="Télécharger l'exécutable indépendant">
  </a>
  &nbsp;&nbsp;
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.1/StarStream_Browser_Extension_v3.4.1.zip">
    <img src="https://img.shields.io/badge/Extension%20Sniffeur-Extension_v3.4.1.zip-7c3aed?style=for-the-badge" alt="Télécharger l'extension navigateur">
  </a>
  &nbsp;&nbsp;
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.1/StarStream-Android-v3.4.1.apk">
    <img src="https://img.shields.io/badge/APK%20Android-StarStream--Android--v3.4.1.apk-0284c7?style=for-the-badge" alt="Télécharger l'APK Android">
  </a>
</p>

> [!IMPORTANT]
> ### Expérience unifiée bureau, extension et Android (`v3.4.1`)
> - **Nouveautés v3.4.1** : Thèmes clair/sombre unifiés sur 3 plateformes, extraction et fusion de danmaku, aperçu avec transcodage FFmpeg temps réel en secours, sélection/désélection en lot, carte d’analyse mobile unifiée, téléchargement sans filigrane et capture adaptative double flux renforcée.
> - **Extension navigateur (Manifest V3)** : capture les flux réels HLS (M3U8), DASH (MPD) et MP4. Elle intègre un **centre de règles de site et de priorités multiples**, apprend les motifs de titres DOM et de position des flux, permet le épinglage/exclusion sur tout un domaine et se synchronise bidirectionnellement avec le bureau. Elle permet aussi de supprimer sélectivement les segments publicitaires M3U8 et affiche une capsule flottante de téléchargement.
> - **Client bureau (PyQt5 + N_m3u8DL-RE + FFmpeg)** : téléchargement par blocs multithread, muxage sans perte audio/vidéo en MP4, décryptage AES-128, édition complète des tâches (renommage, proxy, format, interrupteurs de jeton et réparation des segments manquants), aperçu d'un segment M3U8 pour retirer les publicités et guide pas à pas.
> - **Client Android (Kotlin natif + FFmpegKit)** : navigateur sniffeur minimaliste en mode incognito/multi-noyau, recherche en temps réel dans la liste des téléchargements, **boîte à outils multimédia complète** (conversion et renommage, analyse de 27 formats, tri et métadonnées, chemins personnalisés et analyse par dossier, décryptage local M3U8/segments avant fusion et export vers la galerie), lecture pendant le téléchargement et aperçu avec lecteur externe.

<p align="center">
  <a href="#showcase">Captures</a> •
  <a href="#download">Téléchargements</a> •
  <a href="#features">Fonctionnalités</a> •
  <a href="#android">Android</a> •
  <a href="#extension">Extension</a> •
  <a href="#faq">FAQ</a>
</p>

</div>

---

<a id="why"></a>
## 💡 Pourquoi choisir StarStream Pro ?

| Problème courant | Solution StarStream Pro |
|---|---|
| Résolutions et URL de segments masquées par le lecteur web | Analyse les manifestes Master M3U8 et DASH et affiche les qualités 4K, 1080P et 720P |
| Les flux audio/vidéo séparés donnent une vidéo sans son | Capture et associe la piste audio la plus compatible, puis muxe localement en MP4 standard |
| Cliquer épisode par épisode est fastidieux pour les cours et séries | Le scan d'épisodes et le téléchargement par lots nomment et archivent automatiquement les fichiers |
| L'anti-hotlink strict provoque des erreurs 403 | Extrait `Referer`, `Cookie` et `User-Agent` du navigateur et les aligne sur la sortie du proxy actif |
| Prévisualiser une grande vidéo pendant le téléchargement mobile est lent | Un proxy de tampon local `127.0.0.1` lit instantanément les segments déjà écrits et permet la lecture pendant le téléchargement |

---

<p align="center">
  <img src="docs/images/hero_banner.png" width="96%" alt="StarStream Pro Hero Banner">
</p>

---

<a id="showcase"></a>
## 📸 Aperçu de l'application

### 🖥️ Aperçu du bureau

> Interface sombre et cohérente : centre de téléchargement, capsule flottante web, panneau de l'extension, configuration de la concurrence, boîte à outils FFmpeg et amélioration de qualité globale.

<table>
<tr>
<td width="50%" align="center" valign="top">
<b>Centre principal des téléchargements</b><br>
<sub>Progression, vitesse et temps restant en un coup d'œil, avec état du moteur en temps réel</sub><br><br>
<img src="docs/images/showcase_tile_main.png" width="98%" alt="Centre de téléchargement StarStream">
</td>
<td width="50%" align="center" valign="top">
<b>Capsule flottante web · Push en un clic</b><br>
<sub>Détecte la qualité et la durée M3U8 ; prend en charge la vitesse, le suivi du proxy et le push en un clic</sub><br><br>
<img src="docs/images/showcase_tile_web_capsule.png" width="98%" alt="Capsule sniffeur web">
</td>
</tr>
<tr>
<td width="50%" align="center" valign="top">
<b>Panneau de l'extension navigateur</b><br>
<sub>Liste tous les flux de la page ; détecte les segments chiffrés et permet téléchargement et aperçu</sub><br><br>
<img src="docs/images/showcase_tile_extension_popup.png" width="98%" alt="Panneau de l'extension sniffeur">
</td>
<td width="50%" align="center" valign="top">
<b>Concurrence et ports</b><br>
<sub>Tâches/fils, port d'écoute, nettoyage automatique des segments et filtre publicitaire</sub><br><br>
<img src="docs/images/showcase_tile_scheduler.png" width="98%" alt="Paramètres de concurrence et de port">
</td>
</tr>
<tr>
<td width="50%" align="center" valign="top">
<b>Boîte à outils multimédia FFmpeg</b><br>
<sub>Conversion, muxage audio/vidéo, extraction audio et découpe sans perte</sub><br><br>
<img src="docs/images/showcase_tile_ffmpeg.png" width="98%" alt="Boîte à outils FFmpeg">
</td>
<td width="50%" align="center" valign="top">
<b>Paramètres globaux · Chemins et qualité</b><br>
<sub>Dossiers de téléchargement/segments, détection du moteur, remux automatique et super-résolution</sub><br><br>
<img src="docs/images/showcase_tile_settings.png" width="98%" alt="Paramètres globaux et amélioration de qualité">
</td>
</tr>
</table>

### 📱 Aperçu Android

> Client Kotlin natif avec navigateur sniffeur minimaliste, liste de téléchargements en temps réel et aperçu local.

<table>
<tr>
<td width="33%" align="center" valign="top">
<img src="docs/images/showcase_android_browser.jpg" width="88%" style="display:block;margin:0 auto 14px;" alt="Navigateur Android minimaliste">
<b>Navigateur minimaliste StarStream</b><br>
<sub>Changement de noyau, renouvellement d'identité et accès multimédia épuré</sub>
</td>
<td width="33%" align="center" valign="top">
<img src="docs/images/showcase_android_downloads.jpg" width="88%" style="display:block;margin:0 auto 14px;" alt="Liste des téléchargements Android">
<b>Liste des téléchargements · Lecture pendant le téléchargement</b><br>
<sub>Progression, vitesse et taille en un coup d'œil</sub>
</td>
<td width="33%" align="center" valign="top">
<img src="docs/images/showcase_android_player.jpg" width="88%" style="display:block;margin:0 auto 14px;" alt="Lecteur d'aperçu Android">
<b>Lecteur local · Aperçu en ligne</b><br>
<sub>Ouvre instantanément les segments écrits ; vitesse et plein écran</sub>
</td>
</tr>
</table>

---

<a id="android"></a>
## 📱 Fonctionnalités Android

Le code source natif Android se trouve dans [android_app/](android_app/) ; les builds sont disponibles dans Releases :

- **Navigateur incognito et multi-noyau** : page d'accueil sans publicité, bascule incognito, plusieurs préréglages de noyaux bureau/mobile et renouvellement d'identité en un clic. Signets pliables, historique persistant et restauration des onglets.
- **Boîte à outils multimédia avancée (`ToolboxActivity`)** :
  - **Conversion + renommage synchronisé** : `FFmpegKit` prend en charge MP4/MKV/MOV/TS/FLV/WEBM/AVI/MP3/AAC/FLAC, avec noms personnalisés et export vers la galerie.
  - **Analyse de formats, tri et métadonnées** : 27 formats vidéo, dossiers de téléchargement du navigateur et caches ; tri par temps/nom/taille, affichage du chemin, de la durée et de la résolution.
  - **Chemins personnalisés, analyse par dossier et déchiffrement/fusion** : composant de chemin partagé pour l'analyse et le nettoyage ; détection des `.m3u8` et segments, déchiffrement AES-128 avant fusion, renommage et conversion.
- **Gestion complète des tâches, recherche et règles** : recherche en temps réel, segments manquants et erreurs, modification du nom/proxy/format, jetons et suppression des publicités globaux ou par tâche, réparation des segments, règles de site et priorités vidéo multiples.
- **Lecture pendant le téléchargement et concurrence flexible** : proxy HTTP anti-hotlink local, lecteur externe, guide d'accueil et choix de stockage SAF.

---

<a id="download"></a>
## 📦 Téléchargements

| Version | Composants | Idéal pour | Lien |
|---|---|---|---|
| **Suite portable complète** | `StarStream.exe` + `N_m3u8DL-RE` + `FFmpeg` + documentation | **Recommandé aux utilisateurs sans environnement configuré** ; extraire et lancer | [StarStream_v3.4.1_Portable.zip](https://github.com/xuewexin/StarStream/releases/download/v3.4.1/StarStream_v3.4.1_Portable.zip) |
| **Exécutable autonome** | Programme unique avec détection automatique du moteur | Utilisateurs ayant déjà `FFmpeg` ; lancer dans un dossier vide | [StarStream.exe](https://github.com/xuewexin/StarStream/releases/download/v3.4.1/StarStream.exe) |
| **Package d'extension** | Répertoire d'extension Manifest V3 | Avec le client bureau pour le sniffing flottant et le push par lots | [StarStream_Browser_Extension_v3.4.1.zip](https://github.com/xuewexin/StarStream/releases/download/v3.4.1/StarStream_Browser_Extension_v3.4.1.zip) |
| **APK Android** | Package Kotlin natif avec navigateur, boîte à outils et muxage matériel | Sniffing mobile, conversion, lecture pendant le téléchargement et export galerie | [StarStream-Android-v3.4.1.apk](https://github.com/xuewexin/StarStream/releases/download/v3.4.1/StarStream-Android-v3.4.1.apk) |

---

<a id="features"></a>
## ⚡ Points forts de l'architecture

| Capacité | Implémentation |
|---|---|
| **Capture réseau multi-protocoles** | Intégration aux éléments média et requêtes asynchrones ; segments HLS chiffrés, audio/vidéo DASH séparés et téléchargements par blocs reprenables |
| **MP4 standard automatisé** | FFmpeg sur bureau, `FFmpegKit` avec repli natif sur Android ; muxage sans perte et synchronisation des horodatages |
| **Alignement anti-hotlink** | Héritage de Referer, Cookie, User-Agent et canal proxy du contexte navigateur pour réduire les 403 |
| **Amélioration optionnelle (désactivée par défaut)** | Netteté locale ou super-résolution open source ; traitement local sans limite cloud |
| **Open source transparent** | Code bureau, extension et Android public ; aucune fonction payante, publicité ou dépendance forcée |

---

<a id="extension"></a>
## 🧩 Installer l'extension

1. Téléchargez et extrayez [StarStream_Browser_Extension_v3.4.1.zip](https://github.com/xuewexin/StarStream/releases/download/v3.4.1/StarStream_Browser_Extension_v3.4.1.zip), ou utilisez directement [m3u8-sniffer-extension/](m3u8-sniffer-extension/).
2. Ouvrez la page des extensions et activez le **mode développeur**.
3. Cliquez sur **Charger l'extension non empaquetée**, choisissez `m3u8-sniffer-extension` et épinglez-la.

---

## 🚀 Compiler depuis les sources

### Client bureau (Python)

```bash
git clone https://github.com/xuewexin/StarStream.git
cd StarStream
pip install -r requirements.txt
python run_app.py
```

### Client Android (Gradle)

```bash
cd android_app
gradle assembleDebug --no-daemon
```

---

<a id="faq"></a>
## ❓ FAQ

<details>
<summary><b>1. Pourquoi le client bureau doit-il utiliser l'extension ?</b></summary>
<p>L'extension détecte en temps réel les flux, menus d'épisodes et identifiants anti-hotlink. Le bureau se concentre sur les téléchargements par blocs à haute concurrence et le muxage FFmpeg. Ils communiquent via le port local <code>18910</code> ; la commande copiée permet aussi d'utiliser le moteur depuis le terminal.</p>
</details>

<details>
<summary><b>2. Pourquoi certains vidéos nécessitent-elles le même proxy que le navigateur ?</b></summary>
<p>De nombreux services lient l'accès aux segments à l'IP de sortie de la requête web. L'alignement automatique du proxy navigateur résout les erreurs 403 et les dépassements de délai.</p>
</details>

<details>
<summary><b>3. Comment la qualité et le son sont-ils garantis sur Android ?</b></summary>
<p>L'application utilise des moteurs d'analyse et de muxage matériel, privilégie les pistes AAC compatibles et peut analyser les manifestes audio HLS indépendants. La lecture pendant le téléchargement permet de vérifier image et son dès que les segments sont disponibles.</p>
</details>

---

## ☕ Soutenir l'auteur

Si **StarStream Pro** vous fait gagner du temps, pensez à une étoile ou à un café via Alipay/WeChat Pay :

<p align="center">
  <img src="docs/images/donate_alipay.jpg" width="220" alt="QR code Alipay">
  &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
  <img src="docs/images/donate_wechat.jpg" width="220" alt="QR code WeChat Pay">
</p>
<p align="center">
  <b>Alipay</b> &nbsp;&nbsp;&nbsp;&nbsp;·&nbsp;&nbsp;&nbsp;&nbsp; <b>WeChat Pay</b>
</p>

---

## ⚖️ Avertissement

Ce projet est un exemple d'apprentissage et de recherche sur l'analyse de protocoles de streaming, la planification réseau multithread et l'ingénierie d'UI multiplateforme. Il ne fournit, n'héberge ni ne distribue de contenu audiovisuel protégé. Les utilisateurs doivent respecter les lois locales et les droits des auteurs ; les téléchargements sont réservés à une sauvegarde personnelle légale et aux tests techniques. L'usage commercial ou la redistribution non autorisée sont interdits ; la responsabilité juridique incombe à l'utilisateur.

---

## 📬 Contact et remerciements

- **Auteur** : `xuewexin`
- **Dépôt** : [github.com/xuewexin/StarStream](https://github.com/xuewexin/StarStream) · [Issues](https://github.com/xuewexin/StarStream/issues)
- **E-mail** : [2792893068@qq.com](mailto:2792893068@qq.com) / [lepa23216@gmail.com](mailto:lepa23216@gmail.com)
- **Remerciements** : [FFmpeg](https://ffmpeg.org/) et [N_m3u8DL-RE](https://github.com/nilaoda/N_m3u8DL-RE). Licence [MIT](LICENSE).
