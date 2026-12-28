<div align="center">

<p align="center">
  <b>Language / Languages:</b><br>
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

# StarStream Pro — All-in-One Media Sniffer & Downloader

**Cross-platform web media and file sniffer extension · Industrial multi-threaded desktop client · Native hardware-muxed Android app**

[![GitHub Release](https://img.shields.io/github/v/release/xuewexin/StarStream?style=flat-square&color=2563eb&label=Release)](https://github.com/xuewexin/StarStream/releases)
[![Stars](https://img.shields.io/github/stars/xuewexin/StarStream?style=flat-square&color=f5c518&label=Stars)](https://github.com/xuewexin/StarStream/stargazers)
[![Downloads](https://img.shields.io/github/downloads/xuewexin/StarStream/total?style=flat-square&color=10b981&label=Downloads)](https://github.com/xuewexin/StarStream/releases)
[![Desktop](https://img.shields.io/badge/Desktop-64bit%20Client-0284c7.svg?style=flat-square)](#)
[![Android](https://img.shields.io/badge/Android-7.0%2B%20APK-10b981.svg?style=flat-square)](#)
[![Extension](https://img.shields.io/badge/Browser%20Extension-Manifest%20V3-7c3aed.svg?style=flat-square)](#)
[![License](https://img.shields.io/badge/License-MIT-0ea5e9.svg?style=flat-square)](LICENSE)

<br>

<p align="center">
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.4/StarStream_v3.4.4_Portable.zip">
    <img src="https://img.shields.io/badge/Portable%20Suite-StarStream_v3.4.4_Portable.zip-2563eb?style=for-the-badge" alt="Download Portable Package">
  </a>
  &nbsp;&nbsp;
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.4/StarStream.exe">
    <img src="https://img.shields.io/badge/Standalone%20Client-StarStream.exe-059669?style=for-the-badge" alt="Download Standalone Executable">
  </a>
  &nbsp;&nbsp;
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.4/StarStream_Browser_Extension_v3.4.4.zip">
    <img src="https://img.shields.io/badge/Sniffer%20Extension-Extension_v3.4.4.zip-7c3aed?style=for-the-badge" alt="Download Browser Extension">
  </a>
  &nbsp;&nbsp;
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.4/StarStream-Android-v3.4.4.apk">
    <img src="https://img.shields.io/badge/Android%20APK-StarStream--Android--v3.4.4.apk-0284c7?style=for-the-badge" alt="Download Android APK">
  </a>
</p>

> [!IMPORTANT]
> ### Unified Desktop, Browser Extension and Android Experience (`v3.4.4` Major Update)
> - **v3.4.4 Upgrade**: Fixed PC download speed-drop failures (`429` detection indentation bug, filtered M3U8 `BYTERANGE` & auth-param preservation, HTTP `200` on `Range` guard, serialized credential refresh, tuned `N_m3u8DL-RE` retries); fixed manual `1-500`/`501-1000` segment range duration mismatch (slice by original indices first, persistent `disc_groups`); upgraded the browser extension to multi-site concurrent segment downloads (up to 4 independent jobs with scoped DNR rules); capped `curl.exe` fallback concurrency, improved Native Host timeout & clean exit; fixed PC startup narrow-to-wide window flash; synced PC/Android video parser enhancements.
> - **Browser Sniffer Extension (Manifest V3)**: Automatically captures real media streams such as HLS (M3U8), DASH (MPD) and MP4. It includes a **Site Rules & Multi-Preference Priority Center** that learns DOM titles and stream-position patterns, supports whole-site pinning/exclusion rules, and syncs bidirectionally with the desktop client. It also supports selective M3U8 ad-segment removal and a floating download capsule.
> - **Desktop Client (PyQt5 + N_m3u8DL-RE + FFmpeg)**: Industrial multi-threaded chunk downloading, lossless audio/video muxing into MP4, AES-128 decryption, full task-detail editing for rename/proxy/format/token switches/missing-segment repair, single-segment M3U8 preview and ad removal, plus spotlight step-by-step onboarding.
> - **Android Client (Native Kotlin + FFmpegKit)**: Incognito and multi-kernel sniffer browser, real-time download-list search, an **all-in-one media toolbox** (format conversion and renaming, scanning 27 formats across the device with sorting and metadata, shared custom paths and folder-scoped scanning, local M3U8/encrypted-segment decryption before merge and export to gallery), watch-while-downloading and external-player preview.

<p align="center">
  <a href="#showcase">Showcase</a> •
  <a href="#download">Downloads</a> •
  <a href="#features">Features</a> •
  <a href="#android">Android</a> •
  <a href="#extension">Extension</a> •
  <a href="#faq">FAQ</a>
</p>

</div>

---

<a id="why"></a>
## 💡 Why StarStream Pro?

| Common download pain point | StarStream Pro solution |
|---|---|
| Hidden resolutions and real segment URLs in web players | Automatically parses Master M3U8 and DASH manifests and presents multiple quality levels such as 4K, 1080P and 720P |
| Separate audio/video streams produce video without sound | Captures and pairs the most compatible audio track, then muxes it locally into a standard MP4 |
| Clicking through every episode of a course or series is tedious | Built-in episode scanning and batch crawling automatically names and archives files in ordered series folders |
| Strict anti-hotlink authentication often causes HTTP 403 errors | Extracts browser `Referer`, `Cookie` and `User-Agent`, and aligns them with the active proxy exit |
| Large videos are slow to preview while downloading on mobile | A local `127.0.0.1` streaming buffer proxy reads already-written segments instantly and supports watch-while-downloading and external-player preview |

---

<p align="center">
  <img src="docs/images/hero_banner.png" width="96%" alt="StarStream Pro Hero Banner">
</p>

---

<a id="showcase"></a>
## 📸 Live Application Showcase

### 🖥️ Desktop App Showcase

> A consistent dark interface covers the download center, web floating capsule, extension panel, concurrency settings, FFmpeg toolbox and global quality enhancement.

<table>
<tr>
<td width="50%" align="center" valign="top">
<b>Main Download Control Center</b><br>
<sub>Progress, speed and ETA in one view, with live local engine status</sub><br><br>
<img src="docs/images/showcase_tile_main.png" width="98%" alt="StarStream desktop download control center">
</td>
<td width="50%" align="center" valign="top">
<b>Web Floating Capsule · One-Click Push</b><br>
<sub>Detects M3U8 quality and duration; supports speed control, proxy following and one-click push</sub><br><br>
<img src="docs/images/showcase_tile_web_capsule.png" width="98%" alt="Web floating sniffer capsule">
</td>
</tr>
<tr>
<td width="50%" align="center" valign="top">
<b>Browser Extension Sniffing Panel</b><br>
<sub>Lists every media stream on the page, with encrypted-segment detection, download and preview</sub><br><br>
<img src="docs/images/showcase_tile_extension_popup.png" width="98%" alt="Browser extension sniffing panel">
</td>
<td width="50%" align="center" valign="top">
<b>Concurrency & Port Configuration</b><br>
<sub>Jobs/threads, listening port, automatic segment cleanup and ad filtering in one place</sub><br><br>
<img src="docs/images/showcase_tile_scheduler.png" width="98%" alt="Concurrency and port settings">
</td>
</tr>
<tr>
<td width="50%" align="center" valign="top">
<b>FFmpeg Multimedia Toolbox</b><br>
<sub>Format conversion, audio/video muxing, audio extraction and lossless trimming</sub><br><br>
<img src="docs/images/showcase_tile_ffmpeg.png" width="98%" alt="FFmpeg multimedia toolbox">
</td>
<td width="50%" align="center" valign="top">
<b>Global Settings · Paths & Quality Enhancement</b><br>
<sub>Download/segment folders, engine detection, automatic remuxing and super-resolution enhancement</sub><br><br>
<img src="docs/images/showcase_tile_settings.png" width="98%" alt="Global settings and quality enhancement">
</td>
</tr>
</table>

### 📱 Android App Showcase

> Native Kotlin client with a minimal incognito sniffer browser, real-time download list and local online preview.

<table>
<tr>
<td width="33%" align="center" valign="top">
<img src="docs/images/showcase_android_browser.jpg" width="88%" style="display:block;margin:0 auto 14px;" alt="Minimal Android browser">
<b>StarStream Minimal Browser</b><br>
<sub>Multi-engine switching, identity refresh and a clean media entry point</sub>
</td>
<td width="33%" align="center" valign="top">
<img src="docs/images/showcase_android_downloads.jpg" width="88%" style="display:block;margin:0 auto 14px;" alt="Android download list">
<b>Download List · Watch While Downloading</b><br>
<sub>Progress, speed and size at a glance, with watch-while-downloading support</sub>
</td>
<td width="33%" align="center" valign="top">
<img src="docs/images/showcase_android_player.jpg" width="88%" style="display:block;margin:0 auto 14px;" alt="Android online preview player">
<b>Local Player · Online Preview</b><br>
<sub>Opens written segments instantly; supports speed control and fullscreen</sub>
</td>
</tr>
</table>

---

<a id="android"></a>
## 📱 Android Client Highlights

The native Android source is available in [android_app/](android_app/), and built packages can be downloaded from Releases:

- **Built-in Incognito & Multi-Kernel Browser**: A clean, ad-free start page, an incognito privacy toggle, multiple desktop/mobile kernel presets and one-tap **Identity Refresh**. It also includes collapsible bookmark folders, persistent history and restoration of all open tabs.
- **Android Super Media Toolbox (`ToolboxActivity`)**:
  - **Conversion + synchronized renaming**: `FFmpegKit` supports MP4/MKV/MOV/TS/FLV/WEBM/AVI/MP3/AAC/FLAC and more, with custom output names and one-click export to the system gallery.
  - **Whole-device format scanning, sorting and metadata**: Covers 27 video formats, browser download directories and local caches; supports sorting by time/name/size, viewing path/duration/resolution, online preview and gallery export.
  - **Custom paths, folder-scoped scanning and encrypted-segment merge/conversion**: The same custom scan-path component is used for device scanning and cache cleanup. It detects `.m3u8` and segment directories automatically, decrypts AES-128 segments before merging when needed, and supports pre-merge renaming and one-click format conversion.
- **Full Task Management, Search and Rules**: The main list supports real-time keyword search. Task details show undownloaded segments and errors, allow title/proxy/format changes, global/per-task token refresh and ad removal, and repair missing segments. Site-wide rules and multiple video-preference priority configurations are also supported.
- **Watch While Downloading and Flexible Concurrency**: A built-in local anti-hotlink HTTP streaming proxy enables watch-while-downloading and external-player preview. Spotlight guidance and SAF custom storage-folder selection are included.

---

<a id="download"></a>
## 📦 Releases & Downloads

| Release | Included components | Best for | Download |
|---|---|---|---|
| **Full Portable Desktop Suite** | `StarStream.exe` + `N_m3u8DL-RE` + `FFmpeg` + documentation | **Recommended for users without a configured environment**; extract and run with all core components included | [StarStream_v3.4.4_Portable.zip](https://github.com/xuewexin/StarStream/releases/download/v3.4.4/StarStream_v3.4.4_Portable.zip) |
| **Standalone Desktop Executable** | Single executable with automatic local-engine detection | Users who already have `FFmpeg`; run it in a separate empty folder | [StarStream.exe](https://github.com/xuewexin/StarStream/releases/download/v3.4.4/StarStream.exe) |
| **Browser Extension Package** | Manifest V3 extension source directory | Use with the desktop client for floating sniffing and batch push | [StarStream_Browser_Extension_v3.4.4.zip](https://github.com/xuewexin/StarStream/releases/download/v3.4.4/StarStream_Browser_Extension_v3.4.4.zip) |
| **Android APK** | Native Kotlin package with browser, toolbox and hardware muxing | Standalone mobile sniffing, conversion, watch-while-downloading and gallery export | [StarStream-Android-v3.4.4.apk](https://github.com/xuewexin/StarStream/releases/download/v3.4.4/StarStream-Android-v3.4.4.apk) |

---

<a id="features"></a>
## ⚡ Core Architecture Highlights

| Capability | StarStream Pro implementation |
|---|---|
| **Full-protocol network capture** | Deep integration with media elements and asynchronous network requests; supports encrypted HLS segments, separated DASH audio/video and resumable chunked downloads for large files |
| **Automatic standard MP4 output** | Desktop uses FFmpeg; Android uses `FFmpegKit` with a native fallback. Both losslessly mux and align audio/video timelines |
| **Anti-hotlink environment alignment** | Inherits the full browser playback context, including Referer, Cookie, User-Agent and proxy channels, reducing cross-node 403 rejections |
| **Optional quality enhancement (off by default)** | Local offline sharpening or open-source super-resolution can be enabled manually; all processing runs locally without cloud limits |
| **Fully open source** | Desktop, browser extension and Android source code are public, with no paid features, ads or forced bundling |

---

<a id="extension"></a>
## 🧩 Browser Extension Installation

1. Download and extract [StarStream_Browser_Extension_v3.4.4.zip](https://github.com/xuewexin/StarStream/releases/download/v3.4.4/StarStream_Browser_Extension_v3.4.4.zip), or use the [m3u8-sniffer-extension/](m3u8-sniffer-extension/) directory directly from the repository.
2. Open the extensions page in a modern browser and enable **Developer mode**.
3. Click **Load unpacked**, select the `m3u8-sniffer-extension` folder, and pin it to the toolbar to connect with the desktop client.

---

## 🚀 Build from Source

### Desktop Client (Python)

```bash
git clone https://github.com/xuewexin/StarStream.git
cd StarStream
pip install -r requirements.txt
python run_app.py
```

### Android Client (Gradle)

```bash
cd android_app
gradle assembleDebug --no-daemon
```

---

<a id="faq"></a>
## ❓ FAQ

<details>
<summary><b>1. Why does the desktop client need the browser extension?</b></summary>
<p>The extension detects real media streams, episode menus and login/anti-hotlink credentials in real time. The desktop client focuses on high-concurrency chunked downloading and lossless FFmpeg muxing. They communicate through local port <code>18910</code>; the extension can also copy a command for standalone use with the download engine.</p>
</details>

<details>
<summary><b>2. Why should some videos use the same proxy as the browser?</b></summary>
<p>Many streaming services bind segment access to the exit IP used by the web request. The extension's default “automatically match browser proxy” mode aligns the downloader with the browser and helps resolve 403 errors or segment timeouts.</p>
</details>

<details>
<summary><b>3. How are mobile download quality and audio preserved?</b></summary>
<p>The Android app includes parsing and native hardware-muxing engines. It prioritizes AAC tracks with the best device compatibility and can parse standalone HLS audio manifests. For large downloads, watch-while-downloading lets you verify picture and sound as soon as segments are available.</p>
</details>

---

## ☕ Support the Author

If **StarStream Pro** saves you time, please star the repository or buy the author a coffee via Alipay or WeChat Pay:

<p align="center">
  <img src="docs/images/donate_alipay.jpg" width="220" alt="Alipay QR code">
  &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
  <img src="docs/images/donate_wechat.jpg" width="220" alt="WeChat Pay QR code">
</p>
<p align="center">
  <b>Alipay</b> &nbsp;&nbsp;&nbsp;&nbsp;·&nbsp;&nbsp;&nbsp;&nbsp; <b>WeChat Pay</b>
</p>

---

## ⚖️ Disclaimer

This project is intended only as an open-source learning and research example for streaming-protocol parsing, multi-threaded network scheduling and cross-platform UI engineering. It does not provide, host or distribute copyrighted audio/video content. Users must comply with local laws and regulations, respect authors and copyright holders, and use downloads only for lawful personal backup and technical testing. Commercial profit or unauthorized redistribution is prohibited; users assume all legal responsibility for improper use.

---

## 📬 Contact & Acknowledgements

- **Author**: `xuewexin`
- **Repository**: [github.com/xuewexin/StarStream](https://github.com/xuewexin/StarStream) · [Issues](https://github.com/xuewexin/StarStream/issues)
- **Email**: [2792893068@qq.com](mailto:2792893068@qq.com) / [lepa23216@gmail.com](mailto:lepa23216@gmail.com)
- **Acknowledgements**: Special thanks to [FFmpeg](https://ffmpeg.org/) and [N_m3u8DL-RE](https://github.com/nilaoda/N_m3u8DL-RE). The project is licensed under the [MIT License](LICENSE).
