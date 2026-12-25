<div align="center">

<p align="center">
  <b>Language / 多語言:</b><br>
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

# 星流媒體下載器 (StarStream Pro)

**全平台網頁音視頻與檔案智慧嗅探擴充功能 · 工業級多執行緒並發桌面端 · 原生硬解混流 Android 用戶端**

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
    <img src="https://img.shields.io/badge/桌面全套便攜包-StarStream_v3.4.2_Portable.zip-2563eb?style=for-the-badge" alt="下載便攜全套包">
  </a>
  &nbsp;&nbsp;
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream.exe">
    <img src="https://img.shields.io/badge/獨立主程式-StarStream.exe-059669?style=for-the-badge" alt="下載獨立單檔案版">
  </a>
  &nbsp;&nbsp;
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream_Browser_Extension_v3.4.2.zip">
    <img src="https://img.shields.io/badge/瀏覽器嗅探擴充功能-Extension_v3.4.2.zip-7c3aed?style=for-the-badge" alt="下載瀏覽器擴充功能">
  </a>
  &nbsp;&nbsp;
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream-Android-v3.4.2.apk">
    <img src="https://img.shields.io/badge/Android%20手機端-StarStream--Android--v3.4.2.apk-0284c7?style=for-the-badge" alt="下載 Android 用戶端">
  </a>
</p>

> [!IMPORTANT]
> ### 三端一體化協同體驗：桌面用戶端 + 瀏覽器擴充功能 + Android 行動端 (`v3.4.2` 重磅更新)
> - **v3.4.2 體驗全面進化**：三端上線全新淺色雜誌風與暗夜多主題 UI，新增彈幕爬取與影片合成、彈窗 FFmpeg 即時相容轉碼預覽回退、同系列全選/全不選、手機端統一解析卡片與無水印原畫圖集批次下載，並強化自適應雙流抓取精度。
> - **瀏覽器嗅探擴充功能 (Manifest V3)**：自動截取 HLS (M3U8)、DASH (MPD)、MP4 等真實串流資料流，內建 **網站規則與多偏好優先級中心**（學習網頁 DOM 標題／串流位置特徵、整站高優先置頂與排除規則，並與桌面端即時雙向同步）、M3U8 廣告分片選刪及懸浮下載膠囊。
> - **桌面下載用戶端 (PyQt5 + N_m3u8DL-RE + FFmpeg)**：工業級多執行緒分塊下載、音視頻雙軌無損混流 MP4、AES-128 解密、任務詳情全量改名／代理／格式／權杖開關／補齊分片、M3U8 單分片預覽剔除廣告與聚光燈分步教學引導。
> - **Android 行動端 (原生 Kotlin + FFmpegKit)**：內建無痕／多核心極簡嗅探瀏覽器、下載列表即時搜尋、**全能多媒體工具箱**（格式轉換重新命名、全機 27 種格式掃描與屬性排序、共享自訂路徑與指定資料夾範圍掃描、本機 M3U8／加密分片先解密後合併轉格式匯出相簿）、邊下邊看與外部播放器線上預覽。

<p align="center">
  <a href="#-實機運行展示">實機展示</a> •
  <a href="#-版本發布與獲取">版本下載</a> •
  <a href="#-核心架構亮點">核心特性</a> •
  <a href="#-android-行動端特性">Android 端</a> •
  <a href="#-瀏覽器擴充功能載入指南">擴充功能導入</a> •
  <a href="#-常見問題解答-faq">常見問題</a>
</p>

</div>

---

## 💡 為什麼選擇 StarStream Pro？

| 常見下載痛點 | StarStream Pro 的技術解決路徑 |
|---|---|
| 網頁播放器隱藏畫質與真實切片位址 | 自動解析 Master M3U8 與 DASH 雙流清單，展開多路畫質規格（4K / 1080P / 720P）直觀呈現 |
| 音視頻分離流下載後只有畫面沒有聲音 | 自動擷取並配對最高相容度音頻軌，下載後呼叫本機無損混流封裝為通用 MP4 |
| 多集課程、連續劇集逐集點擊太繁瑣 | 內建選集掃描與批量連爬引擎，自動正序命名歸檔到獨立劇集資料夾 |
| 防盜鏈鑑權嚴苛，第三方工具常報 403 | 自動提取瀏覽器 `Referer`、`Cookie`、`User-Agent` 並嚴格對齊目前代理出口 |
| 手機端想邊下載邊預覽大體積長影片 | 內建本機 `127.0.0.1` 串流緩衝代理，已落盤分片秒讀取，支援邊下邊看與外部播放器線上預覽 |

---

<p align="center">
  <img src="docs/images/hero_banner.png" width="96%" alt="StarStream Pro Hero Banner">
</p>

---

## 📸 實機運行展示

### 🖥️ 桌面端實機展示

> 深色暗夜風格統一視覺：下載控制中心、網頁懸浮膠囊、擴充功能嗅探面板、並發調度設定、FFmpeg 工具箱與全域畫質增強。

<table>
<tr>
<td width="50%" align="center" valign="top">
<b>主下載控制中心</b><br>
<sub>任務進度、網速與剩餘耗時一屏統籌，本機引擎狀態即時就緒</sub><br><br>
<img src="docs/images/showcase_tile_main.png" width="98%" alt="StarStream 桌面端主下載控制中心">
</td>
<td width="50%" align="center" valign="top">
<b>網頁懸浮膠囊 · 一鍵推送</b><br>
<sub>自動識別 M3U8 畫質與時長，支援倍速、代理跟隨與一鍵推送</sub><br><br>
<img src="docs/images/showcase_tile_web_capsule.png" width="98%" alt="網頁懸浮嗅探膠囊">
</td>
</tr>
<tr>
<td width="50%" align="center" valign="top">
<b>瀏覽器擴充功能嗅探面板</b><br>
<sub>列出目前網頁全部媒體流，支援加密分片識別、分片下載與預覽</sub><br><br>
<img src="docs/images/showcase_tile_extension_popup.png" width="98%" alt="瀏覽器擴充功能嗅探面板">
</td>
<td width="50%" align="center" valign="top">
<b>並發調度與連接埠自由設定</b><br>
<sub>並發任務／執行緒、監聽連接埠、自動清理分片與廣告過濾集中開關</sub><br><br>
<img src="docs/images/showcase_tile_scheduler.png" width="98%" alt="並發調度與連接埠設定">
</td>
</tr>
<tr>
<td width="50%" align="center" valign="top">
<b>FFmpeg 專業多媒體處理工具箱</b><br>
<sub>格式轉換、音視頻混流、提取音頻與無損剪輯於一體</sub><br><br>
<img src="docs/images/showcase_tile_ffmpeg.png" width="98%" alt="FFmpeg 多媒體工具箱">
</td>
<td width="50%" align="center" valign="top">
<b>全域設定 · 路徑與畫質增強</b><br>
<sub>下載／分片目錄、引擎探測、自動轉碼封裝與超解析度畫質增強</sub><br><br>
<img src="docs/images/showcase_tile_settings.png" width="98%" alt="全域設定與畫質增強">
</td>
</tr>
</table>

### 📱 Android 行動端實機展示

> 原生 Kotlin 用戶端：極簡無痕嗅探瀏覽器、即時下載列表與本機線上預覽，支援邊下邊看。

<table>
<tr>
<td width="33%" align="center" valign="top">
<img src="docs/images/showcase_android_browser.jpg" width="88%" style="display:block;margin:0 auto 14px;" alt="Android 極簡瀏覽器">
<b>星流極簡瀏覽器</b><br>
<sub>多核心切換、身份刷新與純淨影音入口</sub>
</td>
<td width="33%" align="center" valign="top">
<img src="docs/images/showcase_android_downloads.jpg" width="88%" style="display:block;margin:0 auto 14px;" alt="Android 下載列表">
<b>下載列表 · 邊下邊看</b><br>
<sub>進度、速度與體積一屏掌握，支援邊下邊看</sub>
</td>
<td width="33%" align="center" valign="top">
<img src="docs/images/showcase_android_player.jpg" width="88%" style="display:block;margin:0 auto 14px;" alt="Android 線上預覽播放">
<b>本機播放器 · 線上預覽</b><br>
<sub>已落盤分片秒開播放，支援倍速與全螢幕</sub>
</td>
</tr>
</table>

---

## 📱 Android 行動端特性

Android 原生用戶端原始碼位於 [android_app/](android_app/)，編譯產物可直接從 Releases 取得：

- **內建無痕 & 多核心極簡瀏覽器**：乾淨無廣告啟動頁，支援 **無痕隱私瀏覽開關**、多種桌面／行動端核心預設與一鍵 **「身份刷新」**；內建可摺疊書籤資料夾與歷史記錄持久化，恢復所有未關閉分頁。
- **Android 超級多媒體工具箱 (`ToolboxActivity`)**：
  - **格式轉換 + 同步重新命名**：內建 `FFmpegKit`，支援 MP4/MKV/MOV/TS/FLV/WEBM/AVI/MP3/AAC/FLAC 等全格式互轉，支援自訂輸出重新命名與一鍵匯出系統相簿；
  - **全機全格式掃描、排序與屬性檢視**：涵蓋全機 27 種影片格式、瀏覽器下載目錄及本機快取，支援時間／名稱／體積排序、檢視路徑／時長／解析度等詳細屬性、線上預覽並匯出相簿；
  - **自訂路徑 + 指定資料夾掃描 & 加密分片解密合併轉換**：全機掃片與快取清理共用自訂掃描路徑元件，自動探測全機 `.m3u8` 與分片目錄；若存在 AES-128 加密，則先解密再合併，並支援合併前重新命名與一鍵格式轉換。
- **全量任務管理、搜尋與規則偏好**：主列表支援即時關鍵字搜尋；任務詳情頁可檢視未下載分片與錯誤、修改片名／代理／格式、控制全域／單任務權杖刷新與廣告剔除、補齊缺失分片，支援全站網站規則與多條影片偏好優先級設定。
- **邊下邊看與高自由度並發設定**：內建本機防盜鏈 HTTP 串流代理，支援邊下邊看與外部線上預覽，支援聚光燈分步引導教學與 SAF 自訂儲存路徑選擇。

---

## 📦 版本發布與取得 (Releases)

| 發行版本 | 內建元件 | 適用場景 | 取得連結 |
|---|---|---|---|
| **桌面全套便攜包** | `StarStream.exe` + `N_m3u8DL-RE` + `FFmpeg` + 文件 | **推薦未設定環境的使用者**，解壓即用，全部底層核心預置完成 | [StarStream_v3.4.2_Portable.zip](https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream_v3.4.2_Portable.zip) |
| **獨立單檔案桌面版** | 單檔案獨立程式（自動全盤探測本機引擎） | 本機已存在 `FFmpeg` 的使用者；請置於單獨空資料夾內執行 | [StarStream.exe](https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream.exe) |
| **瀏覽器嗅探擴充功能包** | Manifest V3 純擴充功能原始碼目錄 | 搭配桌面用戶端使用，開啟網頁懸浮嗅探與批量推送 | [StarStream_Browser_Extension_v3.4.2.zip](https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream_Browser_Extension_v3.4.2.zip) |
| **Android 手機端** | 原生 Kotlin 安裝包（含內建瀏覽器、工具箱與硬體混流） | 手機端獨立網頁嗅探、格式轉換、邊下邊看與相簿匯出 | [StarStream-Android-v3.4.2.apk](https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream-Android-v3.4.2.apk) |

---

## ⚡ 核心架構亮點

| 能力維度 | StarStream Pro 核心實作 |
|---|---|
| **全協定網路抓取** | 深度介入媒體播放元素與網路非同步請求，支援 HLS 加密分片、DASH 分離音視頻及大體積檔案斷點分塊 |
| **自動化封裝標準 MP4** | 桌面端基於 FFmpeg、行動端內建 `FFmpegKit` 與原生兜底雙引擎無損封裝，並自動對齊音畫時間軸 |
| **防盜鏈環境對齊** | 全鏈路繼承網頁播放上下文（Referer / Cookie / UA 與代理通道），從根源避免跨節點導致的 403 拒絕 |
| **可選畫質增強（預設關閉）** | 支援手動啟用本機離線清晰銳化或開源超解析度演算法增強低清片源（全程本機免費執行，無雲端限制） |
| **全開源透明** | 桌面端、瀏覽器擴充功能、Android 用戶端全套原始碼公開，零收費功能、無商業廣告與強制綁定 |

---

## 🧩 瀏覽器擴充功能載入指南

1. 下載並解壓 [StarStream_Browser_Extension_v3.4.2.zip](https://github.com/xuewexin/StarStream/releases/download/v3.4.2/StarStream_Browser_Extension_v3.4.2.zip)（或直接使用倉庫內 [m3u8-sniffer-extension/](m3u8-sniffer-extension/) 目錄）。
2. 在常用現代瀏覽器的網址列開啟 **擴充功能管理頁**，開啟右上角 **「開發者模式」**。
3. 點擊 **「載入已解壓的擴充功能」**，選擇 `m3u8-sniffer-extension` 目錄後固定到工具列，即可聯動桌面用戶端使用。

---

## 🚀 開發者原始碼建置與啟動

### 桌面用戶端 (Python)

```bash
git clone https://github.com/xuewexin/StarStream.git
cd StarStream
pip install -r requirements.txt
python run_app.py
```

### Android 行動端 (Gradle)

```bash
cd android_app
gradle assembleDebug --no-daemon
```

---

## ❓ 常見問題解答 (FAQ)

<details>
<summary><b>1. 為什麼桌面用戶端必須配合瀏覽器擴充功能使用？</b></summary>
<p>瀏覽器擴充功能負責即時感知網頁中的真實媒體流、分集選單與登入防盜鏈憑證；桌面用戶端則專注於高並發分塊下載與 FFmpeg 無損混流。兩者透過本機連接埠 <code>18910</code> 通訊協作，也可點擊擴充功能中的「複製命令」在終端機單獨呼叫下載引擎。</p>
</details>

<details>
<summary><b>2. 為什麼部分影片需要開啟與瀏覽器一致的代理？</b></summary>
<p>許多串流服務端會將分片存取權限與網頁請求時的出口 IP 綁定。選擇擴充功能預設的「自動匹配瀏覽器代理」可將下載器鏈路與瀏覽器完全對齊，解決 403 或分片逾時問題。</p>
</details>

<details>
<summary><b>3. 手機端下載畫質與聲音如何保證？</b></summary>
<p>Android 端內建解析與原生硬體混流引擎，自動優先匹配與手機相容性最好的 AAC 音軌，並支援解析 HLS 獨立音頻清單；遇到正在下載的大型影片時，可透過「邊下邊看」即刻緩衝確認畫面與聲音。</p>
</details>

---

## ☕ 讚賞與支持作者 (Donate)

如果 **StarStream Pro** 為你節省了寶貴時間，歡迎點亮倉庫右上角 ⭐ **Star**，或透過支付寶／微信掃碼請作者喝杯咖啡，持續支持三端免費迭代維護！

<p align="center">
  <img src="docs/images/donate_alipay.jpg" width="220" alt="支付寶收款碼">
  &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
  <img src="docs/images/donate_wechat.jpg" width="220" alt="微信支付收款碼">
</p>
<p align="center">
  <b>支付寶 (Alipay)</b> &nbsp;&nbsp;&nbsp;&nbsp;·&nbsp;&nbsp;&nbsp;&nbsp; <b>微信支付 (WeChat Pay)</b>
</p>

---

## ⚖️ 免責聲明 (Disclaimer)

本專案僅作為串流傳輸協定解析、多執行緒網路排程與跨端 UI 工程化的開源技術學習與研究範例，**不提供、不託管也不分發任何受版權保護的音視頻內容**。請使用者嚴格遵守所在國家與地區的法律法規，尊重原作者與版權方合法權益，下載內容僅限個人合法備份與技術測試，切勿用於任何商業盈利或違規分發用途；因不當使用產生的全部法律責任由使用者本人自行承擔。

---

## 📬 聯繫作者與開源致謝

- **開發作者**：`xuewexin`
- **專案倉庫**：[github.com/xuewexin/StarStream](https://github.com/xuewexin/StarStream) · [提交建議 / Issues](https://github.com/xuewexin/StarStream/issues)
- **聯繫郵箱**：[2792893068@qq.com](mailto:2792893068@qq.com) / [lepa23216@gmail.com](mailto:lepa23216@gmail.com)
- **開源致謝**：感謝 [FFmpeg](https://ffmpeg.org/) 與 [N_m3u8DL-RE](https://github.com/nilaoda/N_m3u8DL-RE) 等卓越底層開源工具提供的技術基石。本專案採用 [MIT License](LICENSE) 開源。
