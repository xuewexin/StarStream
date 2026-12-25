<div align="center">

<p align="center">
  <b>Sprachen:</b><br>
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

# StarStream Pro — All-in-One-Medien-Sniffer und Downloader

**Plattformübergreifende Web-Medien- und Datei-Sniffer-Erweiterung · Hochleistungs-Desktop-Client mit mehreren Threads · Native Android-App mit Hardware-Muxing**

[![GitHub Release](https://img.shields.io/github/v/release/xuewexin/StarStream?style=flat-square&color=2563eb&label=Release)](https://github.com/xuewexin/StarStream/releases)
[![Stars](https://img.shields.io/github/stars/xuewexin/StarStream?style=flat-square&color=f5c518&label=Stars)](https://github.com/xuewexin/StarStream/stargazers)
[![Downloads](https://img.shields.io/github/downloads/xuewexin/StarStream/total?style=flat-square&color=10b981&label=Downloads)](https://github.com/xuewexin/StarStream/releases)
[![Desktop](https://img.shields.io/badge/Desktop-64bit%20Client-0284c7.svg?style=flat-square)](#)
[![Android](https://img.shields.io/badge/Android-7.0%2B%20APK-10b981.svg?style=flat-square)](#)
[![Extension](https://img.shields.io/badge/Browser%20Extension-Manifest%20V3-7c3aed.svg?style=flat-square)](#)
[![License](https://img.shields.io/badge/License-MIT-0ea5e9.svg?style=flat-square)](LICENSE)

<br>

<p align="center">
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream_v3.4.2_Portable.zip">
    <img src="https://img.shields.io/badge/Portable%20Suite-StarStream_v3.4.2_Portable.zip-2563eb?style=for-the-badge" alt="Portables Paket herunterladen">
  </a>
  &nbsp;&nbsp;
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream.exe">
    <img src="https://img.shields.io/badge/Standalone-Client-StarStream.exe-059669?style=for-the-badge" alt="Standalone-Programm herunterladen">
  </a>
  &nbsp;&nbsp;
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream_Browser_Extension_v3.4.2.zip">
    <img src="https://img.shields.io/badge/Sniffer-Erweiterung-Extension_v3.4.2.zip-7c3aed?style=for-the-badge" alt="Browser-Erweiterung herunterladen">
  </a>
  &nbsp;&nbsp;
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream-Android-v3.4.2.apk">
    <img src="https://img.shields.io/badge/Android%20APK-StarStream--Android--v3.4.2.apk-0284c7?style=for-the-badge" alt="Android-APK herunterladen">
  </a>
</p>

> [!IMPORTANT]
> ### Einheitliches Erlebnis für Desktop, Browser-Erweiterung und Android (`v3.4.2`-Update)
> - **v3.4.2-Update**: Einheitliche helle/dunkle UI-Themes über alle 3 Plattformen, Danmaku-Abruf & Video-Zusammenführung, Live-FFmpeg-Transcoding-Vorschau, Stapel-Auswahl (Alle/Keine), kombinierte Mobil-Parserkarte, wasserzeichenfreier Galerie-Export und verbesserte Dual-Stream-Erfassung.
> - **Browser-Sniffer-Erweiterung (Manifest V3)**: Erfasst echte Medienströme wie HLS (M3U8), DASH (MPD) und MP4. Sie enthält ein **Website-Regel- und Mehrfach-Präferenz-Center**, lernt DOM-Titel und Stream-Positionen, unterstützt domainweites Priorisieren und Ausschließen und synchronisiert bidirektional mit dem Desktop-Client. Außerdem können Werbe-Segmente in M3U8-Listen selektiv entfernt werden.
> - **Desktop-Client (PyQt5 + N_m3u8DL-RE + FFmpeg)**: Mehrthreadiges Chunk-Downloading, verlustfreies Audio/Video-Muxing zu MP4, AES-128-Entschlüsselung, vollständige Task-Details wie Umbenennung, Proxy, Format, Token-Schalter und Segment-Ergänzung, Vorschau einzelner M3U8-Segmente, Werbeentfernung sowie eine geführte Spotlight-Einführung.
> - **Android-Client (Kotlin + FFmpegKit)**: Inkognito-/Mehrkern-Sniffer-Browser, Echtzeit-Suche in der Download-Liste, **all-in-one Medien-Werkzeugkasten** (Formatkonvertierung und Umbenennung, Scan von 27 Formaten, Sortierung und Metadaten, gemeinsame benutzerdefinierte Pfade und ordnerspezifische Scans, lokales M3U8-/AES-128-Entschlüsseln vor dem Zusammenfügen und Export in die Galerie), Download während der Wiedergabe und externe Player-Vorschau.

<p align="center">
  <a href="#showcase">Screenshots</a> •
  <a href="#download">Downloads</a> •
  <a href="#features">Funktionen</a> •
  <a href="#android">Android</a> •
  <a href="#extension">Erweiterung</a> •
  <a href="#faq">FAQ</a>
</p>

</div>

---

<a id="why"></a>
## 💡 Warum StarStream Pro?

| Häufiges Download-Problem | Lösung von StarStream Pro |
|---|---|
| Versteckte Auflösungen und echte Segment-URLs in Webplayern | Analysiert Master-M3U8- und DASH-Manifeste und zeigt Qualitäten wie 4K, 1080P und 720P an |
| Getrennte Audio-/Video-Streams ergeben nur Bild ohne Ton | Erfasst und paart den kompatibelsten Audiotrack und muxed ihn lokal zu einem Standard-MP4 |
| Mühsames Klicken bei Kursen und Serien | Episoden-Scan und Batch-Crawl benennen und archivieren Dateien automatisch in geordneten Serienordnern |
| Strenger Anti-Hotlink-Schutz führt zu 403-Fehlern | Übernimmt `Referer`, `Cookie` und `User-Agent` des Browsers und gleicht sie mit dem aktiven Proxy-Ausgang ab |
| Große Videos lassen sich mobil nur langsam vorab spielen | Ein lokaler `127.0.0.1`-Streaming-Puffer liest bereits geschriebene Segmente sofort und unterstützt Download während der Wiedergabe |

---

<p align="center">
  <img src="docs/images/hero_banner.png" width="96%" alt="StarStream Pro Hero Banner">
</p>

---

<a id="showcase"></a>
## 📸 Live-Ansichten

### 🖥️ Desktop-Ansichten

> Einheitliches dunkles Interface: Download-Center, schwebende Web-Kapsel, Erweiterungs-Panel, Parallelitäts-/Port-Einstellungen, FFmpeg-Werkzeugkasten und globale Qualitätsverbesserung.

<table>
<tr>
<td width="50%" align="center" valign="top">
<b>Haupt-Download-Center</b><br>
<sub>Fortschritt, Geschwindigkeit und verbleibende Zeit auf einen Blick; Engine-Status in Echtzeit</sub><br><br>
<img src="docs/images/showcase_tile_main.png" width="98%" alt="StarStream Desktop-Download-Center">
</td>
<td width="50%" align="center" valign="top">
<b>Schwebende Web-Kapsel · Ein-Klick-Push</b><br>
<sub>Erkennt M3U8-Qualität und Dauer; unterstützt Tempo, Proxy-Folge und Ein-Klick-Push</sub><br><br>
<img src="docs/images/showcase_tile_web_capsule.png" width="98%" alt="Schwebende Sniffer-Kapsel">
</td>
</tr>
<tr>
<td width="50%" align="center" valign="top">
<b>Browser-Erweiterungs-Panel</b><br>
<sub>Listet alle Medienströme der Seite; unterstützt verschlüsselte Segmente, Download und Vorschau</sub><br><br>
<img src="docs/images/showcase_tile_extension_popup.png" width="98%" alt="Sniffer-Panel der Browser-Erweiterung">
</td>
<td width="50%" align="center" valign="top">
<b>Parallelität und Ports konfigurieren</b><br>
<sub>Jobs/Threads, Listen-Port, automatisches Segment-Cleanup und Werbefilter an einem Ort</sub><br><br>
<img src="docs/images/showcase_tile_scheduler.png" width="98%" alt="Parallelitäts- und Port-Einstellungen">
</td>
</tr>
<tr>
<td width="50%" align="center" valign="top">
<b>FFmpeg-Medienwerkzeugkasten</b><br>
<sub>Formatkonvertierung, Audio/Video-Muxing, Audio-Extraktion und verlustfreies Schneiden</sub><br><br>
<img src="docs/images/showcase_tile_ffmpeg.png" width="98%" alt="FFmpeg-Medienwerkzeugkasten">
</td>
<td width="50%" align="center" valign="top">
<b>Globale Einstellungen · Pfade und Qualität</b><br>
<sub>Download-/Segmentordner, Engine-Erkennung, automatisches Remuxing und Super-Resolution</sub><br><br>
<img src="docs/images/showcase_tile_settings.png" width="98%" alt="Globale Einstellungen und Qualitätsverbesserung">
</td>
</tr>
</table>

### 📱 Android-Ansichten

> Native Kotlin-App mit minimalistischem Inkognito-Sniffer-Browser, Echtzeit-Downloadliste und lokaler Vorschau.

<table>
<tr>
<td width="33%" align="center" valign="top">
<img src="docs/images/showcase_android_browser.jpg" width="88%" style="display:block;margin:0 auto 14px;" alt="Minimalistischer Android-Browser">
<b>StarStream Minimal-Browser</b><br>
<sub>Mehrere Kernel, Identitätsaktualisierung und sauberer Medienzugang</sub>
</td>
<td width="33%" align="center" valign="top">
<img src="docs/images/showcase_android_downloads.jpg" width="88%" style="display:block;margin:0 auto 14px;" alt="Android-Downloadliste">
<b>Downloadliste · Während des Downloads ansehen</b><br>
<sub>Fortschritt, Geschwindigkeit und Größe auf einen Blick</sub>
</td>
<td width="33%" align="center" valign="top">
<img src="docs/images/showcase_android_player.jpg" width="88%" style="display:block;margin:0 auto 14px;" alt="Android-Onlinevorschau-Player">
<b>Lokaler Player · Online-Vorschau</b><br>
<sub>Bereits geschriebene Segmente sofort abspielen; Tempo und Vollbild</sub>
</td>
</tr>
</table>

---

<a id="android"></a>
## 📱 Android-Funktionen

Der native Android-Quellcode befindet sich in [android_app/](android_app/); fertige Pakete sind über Releases verfügbar:

- **Inkognito- und Mehrkern-Browser**: Werbefreie Startseite, Inkognito-Schalter, mehrere Desktop-/Mobil-Kernel-Presets und Ein-Klick-**Identitätsaktualisierung**. Dazu kommen faltbare Lesezeichenordner, persistenter Verlauf und wiederhergestellte Tabs.
- **Android-Medienwerkzeugkasten (`ToolboxActivity`)**:
  - **Konvertierung + synchrones Umbenennen**: `FFmpegKit` unterstützt MP4/MKV/MOV/TS/FLV/WEBM/AVI/MP3/AAC/FLAC und weitere Formate, benutzerdefinierte Ausgabennamen und Export in die Galerie.
  - **Geräteweites Scannen, Sortieren und Metadaten**: 27 Videoformate, Browser-Downloadordner und lokale Caches; Sortierung nach Zeit/Name/Größe, Pfad-/Dauer-/Auflösungsdetails, Vorschau und Galerie-Export.
  - **Benutzerdefinierte Pfade, ordnerspezifisches Scannen und Entschlüsseln**: Eine gemeinsame Scan-Pfad-Komponente wird für Gerätescan und Cache-Bereinigung verwendet. `.m3u8`- und Segmentverzeichnisse werden automatisch erkannt; AES-128-Segmente werden vor dem Zusammenfügen entschlüsselt.
- **Aufgabenverwaltung, Suche und Regeln**: Echtzeit-Suche, nicht heruntergeladene Segmente und Fehler anzeigen, Titel/Proxy/Format ändern, Token-Aktualisierung und Werbeentfernung global oder pro Aufgabe steuern, fehlende Segmente ergänzen sowie websiteweite Regeln und mehrere Video-Präferenzen konfigurieren.
- **Download während der Wiedergabe und flexible Parallelität**: Lokaler Anti-Hotlink-HTTP-Proxy, externe Player-Vorschau, geführte Einführung und SAF-Speicherordnerwahl.

---

<a id="download"></a>
## 📦 Releases und Downloads

| Release | Enthaltene Komponenten | Geeignet für | Download |
|---|---|---|---|
| **Vollständiges tragbares Desktop-Paket** | `StarStream.exe` + `N_m3u8DL-RE` + `FFmpeg` + Dokumentation | **Empfohlen für Nutzer ohne konfigurierte Umgebung**; einfach entpacken und starten | [StarStream_v3.4.2_Portable.zip](https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream_v3.4.2_Portable.zip) |
| **Standalone-Desktop-Programm** | Einzeldatei mit automatischer Engine-Erkennung | Nutzer mit vorhandenem `FFmpeg`; in einem leeren Ordner ausführen | [StarStream.exe](https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream.exe) |
| **Browser-Erweiterungspaket** | Reines Manifest-V3-Erweiterungsverzeichnis | Zusammen mit dem Desktop-Client für schwebendes Sniffing und Batch-Push | [StarStream_Browser_Extension_v3.4.2.zip](https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream_Browser_Extension_v3.4.2.zip) |
| **Android-APK** | Native Kotlin-App mit Browser, Werkzeugkasten und Hardware-Muxing | Mobiles Sniffing, Konvertierung, Download während der Wiedergabe und Galerie-Export | [StarStream-Android-v3.4.2.apk](https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream-Android-v3.4.2.apk) |

---

<a id="features"></a>
## ⚡ Kernarchitektur

| Fähigkeit | Umsetzung in StarStream Pro |
|---|---|
| **Protokollübergreifende Erfassung** | Tiefe Integration in Medienelemente und asynchrone Netzwerkanfragen; verschlüsselte HLS-Segmente, getrennte DASH-Audio-/Videoströme und wiederaufnehmbare Chunk-Downloads |
| **Automatisches MP4-Muxing** | FFmpeg auf dem Desktop, `FFmpegKit` plus native Fallback-Engine auf Android; verlustfreies Muxing mit synchronisierter Audio-/Video-Zeitachse |
| **Anti-Hotlink-Abgleich** | Übernahme von Referer, Cookie, User-Agent und Proxy-Kanal aus dem Browserkontext, um 403-Ablehnungen zu reduzieren |
| **Optionale Qualitätsverbesserung (standardmäßig aus)** | Lokale Schärfung oder Open-Source-Super-Resolution; vollständig lokal und ohne Cloud-Limit |
| **Vollständig open source** | Desktop-, Erweiterungs- und Android-Quellcode öffentlich; keine kostenpflichtigen Funktionen, Werbung oder Zwangsbindung |

---

<a id="extension"></a>
## 🧩 Browser-Erweiterung installieren

1. Laden Sie [StarStream_Browser_Extension_v3.4.2.zip](https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream_Browser_Extension_v3.4.2.zip) herunter und entpacken Sie es, oder verwenden Sie direkt das Verzeichnis [m3u8-sniffer-extension/](m3u8-sniffer-extension/).
2. Öffnen Sie die Erweiterungsseite Ihres Browsers und aktivieren Sie den **Entwicklermodus**.
3. Klicken Sie auf **Entpackte Erweiterung laden**, wählen Sie `m3u8-sniffer-extension` und heften Sie die Erweiterung an die Werkzeugleiste.

---

## 🚀 Aus dem Quellcode bauen

### Desktop-Client (Python)

```bash
git clone https://github.com/xuewexin/StarStream.git
cd StarStream
pip install -r requirements.txt
python run_app.py
```

### Android-Client (Gradle)

```bash
cd android_app
gradle assembleDebug --no-daemon
```

---

<a id="faq"></a>
## ❓ FAQ

<details>
<summary><b>1. Warum benötigt der Desktop-Client die Browser-Erweiterung?</b></summary>
<p>Die Erweiterung erkennt Echtzeit-Medienströme, Episodenmenüs und Login-/Anti-Hotlink-Anmeldedaten. Der Desktop-Client konzentriert sich auf hochparalleles Chunk-Downloading und verlustfreies FFmpeg-Muxing. Beide kommunizieren über den lokalen Port <code>18910</code>; über „Befehl kopieren“ kann die Download-Engine auch direkt im Terminal genutzt werden.</p>
</details>

<details>
<summary><b>2. Warum sollte bei einigen Videos derselbe Proxy wie im Browser verwendet werden?</b></summary>
<p>Viele Streaming-Dienste binden den Segmentzugriff an die Exit-IP der Web-Anfrage. Der automatische Browser-Proxy-Abgleich der Erweiterung bringt Downloader und Browser in Einklang und kann 403-Fehler oder Segment-Timeouts beheben.</p>
</details>

<details>
<summary><b>3. Wie werden mobile Bildqualität und Ton sichergestellt?</b></summary>
<p>Die Android-App verfügt über eigene Parsing- und Hardware-Muxing-Engines, bevorzugt gerätekompatible AAC-Tracks und kann eigenständige HLS-Audio-Manifeste verarbeiten. Bei großen Downloads lässt sich über „Download während der Wiedergabe“ sofort prüfen, ob Bild und Ton verfügbar sind.</p>
</details>

---

## ☕ Autor unterstützen

Wenn **StarStream Pro** Ihnen Zeit spart, freuen wir uns über einen ⭐ **Star** oder eine Kaffeespende per Alipay/WeChat Pay:

<p align="center">
  <img src="docs/images/donate_alipay.jpg" width="220" alt="Alipay-QR-Code">
  &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
  <img src="docs/images/donate_wechat.jpg" width="220" alt="WeChat-Pay-QR-Code">
</p>
<p align="center">
  <b>Alipay</b> &nbsp;&nbsp;&nbsp;&nbsp;·&nbsp;&nbsp;&nbsp;&nbsp; <b>WeChat Pay</b>
</p>

---

## ⚖️ Haftungsausschluss

Dieses Projekt dient ausschließlich als Open-Source-Lern- und Forschungsprojekt für Streaming-Protokollanalyse, Multithread-Netzwerkplanung und plattformübergreifende UI-Technik. Es stellt keine urheberrechtlich geschützten Audio-/Videoinhalte bereit, hostet oder verteilt diese. Nutzer müssen die geltenden Gesetze einhalten, Urheberrechte respektieren und Downloads nur für rechtmäßige persönliche Sicherung und technische Tests verwenden. Kommerzielle Nutzung oder unerlaubte Weiterverbreitung ist untersagt; die volle rechtliche Verantwortung liegt beim Nutzer.

---

## 📬 Kontakt und Danksagungen

- **Autor**: `xuewexin`
- **Repository**: [github.com/xuewexin/StarStream](https://github.com/xuewexin/StarStream) · [Issues](https://github.com/xuewexin/StarStream/issues)
- **E-Mail**: [2792893068@qq.com](mailto:2792893068@qq.com) / [lepa23216@gmail.com](mailto:lepa23216@gmail.com)
- **Danksagungen**: [FFmpeg](https://ffmpeg.org/) und [N_m3u8DL-RE](https://github.com/nilaoda/N_m3u8DL-RE). Das Projekt ist unter der [MIT-Lizenz](LICENSE) veröffentlicht.
