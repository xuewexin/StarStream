<div align="center">

<p align="center">
  <b>言語:</b><br>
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

# StarStream Pro — オールインワン・メディアスニファ＆ダウンローダー

**Web 音声・動画・ファイルをスマートに検出する拡張機能 · 工業級マルチスレッドのデスクトップクライアント · ハードウェアミックス対応のネイティブ Android アプリ**

[![GitHub Release](https://img.shields.io/github/v/release/xuewexin/StarStream?style=flat-square&color=2563eb&label=Release)](https://github.com/xuewexin/StarStream/releases)
[![Stars](https://img.shields.io/github/stars/xuewexin/StarStream?style=flat-square&color=f5c518&label=Stars)](https://github.com/xuewexin/StarStream/stargazers)
[![Downloads](https://img.shields.io/github/downloads/xuewexin/StarStream/total?style=flat-square&color=10b981&label=Downloads)](https://github.com/xuewexin/StarStream/releases)
[![Desktop](https://img.shields.io/badge/Desktop-64bit%20Client-0284c7.svg?style=flat-square)](#)
[![Android](https://img.shields.io/badge/Android-7.0%2B%20APK-10b981.svg?style=flat-square)](#)
[![Extension](https://img.shields.io/badge/Browser%20Extension-Manifest%20V3-7c3aed.svg?style=flat-square)](#)
[![License](https://img.shields.io/badge/License-MIT-0ea5e9.svg?style=flat-square)](LICENSE)

<br>

<p align="center">
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.3/StarStream_v3.4.3_Portable.zip">
    <img src="https://img.shields.io/badge/ポータブル版-StarStream_v3.4.3_Portable.zip-2563eb?style=for-the-badge" alt="ポータブルパッケージをダウンロード">
  </a>
  &nbsp;&nbsp;
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.3/StarStream.exe">
    <img src="https://img.shields.io/badge/単体プログラム-StarStream.exe-059669?style=for-the-badge" alt="単体実行ファイルをダウンロード">
  </a>
  &nbsp;&nbsp;
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.3/StarStream_Browser_Extension_v3.4.3.zip">
    <img src="https://img.shields.io/badge/ブラウザ拡張機能-Extension_v3.4.3.zip-7c3aed?style=for-the-badge" alt="ブラウザ拡張機能をダウンロード">
  </a>
  &nbsp;&nbsp;
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.3/StarStream-Android-v3.4.3.apk">
    <img src="https://img.shields.io/badge/Android%20APK-StarStream--Android--v3.4.3.apk-0284c7?style=for-the-badge" alt="Android APK をダウンロード">
  </a>
</p>

> [!IMPORTANT]
> ### デスクトップ・ブラウザ拡張・Android を連携させる三端一体型体験 (`v3.4.3`)
> - **v3.4.3 アップデート**: 3端末向けライト/ダーク統一テーマUI、弾幕取得と動画合成、リアルタイムFFmpeg互換トランスコードプレビュー、一括全選択/全解除、モバイル統合解析カードと透かしなし高画質一括保存、アダプティブ二層ストリーム抽出強化に対応。
> - **ブラウザ拡張機能 (Manifest V3)**：HLS (M3U8)、DASH (MPD)、MP4 などの実際のメディアストリームを自動取得。**サイトルール＆複数優先度設定センター**では、DOM タイトルやストリーム位置の特徴を学習し、サイト全体の優先固定・除外ルールを設定でき、デスクトップと双方向で同期します。M3U8 広告セグメントの選択削除やフローティングダウンロードカプセルも搭載。
> - **デスクトップクライアント (PyQt5 + N_m3u8DL-RE + FFmpeg)**：工業級のマルチスレッド分割ダウンロード、音声・映像のロスレスミックス MP4、AES-128 復号、タスク詳細での名前変更・プロキシ・フォーマット・トークン切替・欠落セグメント補完、M3U8 単一セグメントプレビューによる広告除去、スポットライト式の操作ガイド。
> - **Android クライアント (Kotlin + FFmpegKit)**：シークレット/複数カーネル対応のミニマルなスニファブラウザ、ダウンロードリストのリアルタイム検索、**万能メディアツールボックス**（フォーマット変換とリネーム、端末全体の 27 種類のフォーマットスキャンと並べ替え・属性表示、共有カスタムパスと指定フォルダ範囲スキャン、ローカル M3U8/暗号化セグメントの復号後マージと形式変換・アルバム出力）、ダウンロードしながら再生、外部プレイヤーでのオンラインプレビュー。

<p align="center">
  <a href="#showcase">実機画面</a> •
  <a href="#download">ダウンロード</a> •
  <a href="#features">主な機能</a> •
  <a href="#android">Android</a> •
  <a href="#extension">拡張機能</a> •
  <a href="#faq">FAQ</a>
</p>

</div>

---

<a id="why"></a>
## 💡 StarStream Pro を選ぶ理由

| よくあるダウンロードの課題 | StarStream Pro の解決方法 |
|---|---|
| プレイヤーが画質や実際のセグメント URL を隠す | Master M3U8 と DASH マニフェストを自動解析し、4K / 1080P / 720P などの画質を一覧表示 |
| 音声と映像が分離され、映像しか保存されない | 互換性の高い音声トラックを自動で捕捉・ペアリングし、ローカルで標準 MP4 にロスレスミックス |
| 講座や連続ドラマを1話ずつクリックするのが面倒 | エピソードスキャンと一括クロールで、正しい順番のフォルダとファイル名を自動整理 |
| 厳しい防盗链認証で 403 が発生する | ブラウザの `Referer`、`Cookie`、`User-Agent` を抽出し、現在のプロキシ出口と一致させる |
| モバイルで大きな動画をダウンロードしながらプレビューしたい | ローカル `127.0.0.1` ストリーミングバッファプロキシが保存済みセグメントを即座に読み込み、ながら再生と外部プレイヤー再生を支援 |

---

<p align="center">
  <img src="docs/images/hero_banner.png" width="96%" alt="StarStream Pro Hero Banner">
</p>

---

<a id="showcase"></a>
## 📸 実機スクリーンショット

### 🖥️ デスクトップ版

> ダークテーマで統一されたダウンロードセンター、Web フローティングカプセル、拡張機能パネル、並行設定、FFmpeg ツールボックス、画質強化。

<table>
<tr>
<td width="50%" align="center" valign="top">
<b>メインダウンロードセンター</b><br>
<sub>進捗・速度・残り時間を一画面で管理。エンジン状態もリアルタイム表示</sub><br><br>
<img src="docs/images/showcase_tile_main.png" width="98%" alt="StarStream デスクトップのメイン画面">
</td>
<td width="50%" align="center" valign="top">
<b>Web フローティングカプセル・ワンクリック送信</b><br>
<sub>M3U8 の画質と長さを自動認識。倍速、プロキシ追従、ワンクリック送信に対応</sub><br><br>
<img src="docs/images/showcase_tile_web_capsule.png" width="98%" alt="Web フローティングスニファカプセル">
</td>
</tr>
<tr>
<td width="50%" align="center" valign="top">
<b>ブラウザ拡張機能パネル</b><br>
<sub>ページ内のすべてのメディアストリームを一覧。暗号化セグメントの認識・ダウンロード・プレビューに対応</sub><br><br>
<img src="docs/images/showcase_tile_extension_popup.png" width="98%" alt="ブラウザ拡張機能のスニファパネル">
</td>
<td width="50%" align="center" valign="top">
<b>並行処理とポート設定</b><br>
<sub>タスク/スレッド数、待ち受けポート、一時セグメント自動削除、広告フィルタを集中管理</sub><br><br>
<img src="docs/images/showcase_tile_scheduler.png" width="98%" alt="並行処理とポート設定">
</td>
</tr>
<tr>
<td width="50%" align="center" valign="top">
<b>FFmpeg マルチメディアツールボックス</b><br>
<sub>形式変換、音声・映像ミックス、音声抽出、ロスレストリミングを一つに統合</sub><br><br>
<img src="docs/images/showcase_tile_ffmpeg.png" width="98%" alt="FFmpeg マルチメディアツールボックス">
</td>
<td width="50%" align="center" valign="top">
<b>全体設定・パスと画質強化</b><br>
<sub>ダウンロード/セグメントフォルダ、エンジン検出、自動リマックス、超解像度強化</sub><br><br>
<img src="docs/images/showcase_tile_settings.png" width="98%" alt="全体設定と画質強化">
</td>
</tr>
</table>

### 📱 Android 実機画面

> ネイティブ Kotlin クライアント。ミニマルなシークレットスニファブラウザ、リアルタイムなダウンロード一覧、ローカルプレビュー。

<table>
<tr>
<td width="33%" align="center" valign="top">
<img src="docs/images/showcase_android_browser.jpg" width="88%" style="display:block;margin:0 auto 14px;" alt="Android ミニマルブラウザ">
<b>StarStream ミニマルブラウザ</b><br>
<sub>複数カーネル切替、ID リフレッシュ、クリーンなメディア入口</sub>
</td>
<td width="33%" align="center" valign="top">
<img src="docs/images/showcase_android_downloads.jpg" width="88%" style="display:block;margin:0 auto 14px;" alt="Android ダウンロード一覧">
<b>ダウンロード一覧・ながら再生</b><br>
<sub>進捗、速度、サイズを一画面で確認</sub>
</td>
<td width="33%" align="center" valign="top">
<img src="docs/images/showcase_android_player.jpg" width="88%" style="display:block;margin:0 auto 14px;" alt="Android オンラインプレビュー">
<b>ローカルプレイヤー・オンラインプレビュー</b><br>
<sub>保存済みセグメントを即座に再生。倍速と全画面に対応</sub>
</td>
</tr>
</table>

---

<a id="android"></a>
## 📱 Android 版の主な特徴

Android のネイティブソースは [android_app/](android_app/) にあり、ビルド成果物は Releases から取得できます。

- **シークレット＆複数カーネルのミニマルブラウザ**：広告のないクリーンなスタートページ、シークレット閲覧スイッチ、複数のデスクトップ/モバイルカーネルプリセット、ワンタップの **ID リフレッシュ**。折りたたみ可能なブックマークフォルダ、履歴の永続化、未閉じタブの復元も搭載。
- **Android 万能メディアツールボックス (`ToolboxActivity`)**：
  - **形式変換＋同期リネーム**：`FFmpegKit` で MP4/MKV/MOV/TS/FLV/WEBM/AVI/MP3/AAC/FLAC などを相互変換。出力名のカスタムやシステムアルバムへのワンクリック保存が可能。
  - **端末全体の形式スキャン・並べ替え・属性表示**：27 種類の動画形式、ブラウザのダウンロードディレクトリ、ローカルキャッシュをカバー。時間/名前/サイズで並べ替え、パス・長さ・解像度などを表示。
  - **カスタムパス・指定フォルダスキャン・暗号化セグメントの復号マージ**：スキャンとキャッシュ削除で共通のパス選択コンポーネントを使用。`.m3u8` とセグメントディレクトリを自動検出し、AES-128 の場合は復号してから結合。結合前のリネームや一括変換も可能。
- **全タスク管理・検索・ルール設定**：リアルタイムキーワード検索、未ダウンロードセグメントやエラーの確認、タイトル/プロキシ/形式の変更、グローバル/タスク別トークン更新と広告除去、欠落セグメント補完、サイト全体のルールと複数の動画優先度設定。
- **ながら再生と柔軟な並行設定**：ローカルの防盗链 HTTP ストリーミングプロキシ、外部プレイヤー再生、スポットライトガイド、SAF による保存フォルダ選択。

---

<a id="download"></a>
## 📦 リリースとダウンロード

| リリース | 同梱コンポーネント | 用途 | リンク |
|---|---|---|---|
| **デスクトップ完全ポータブル版** | `StarStream.exe` + `N_m3u8DL-RE` + `FFmpeg` + ドキュメント | **環境構築が不要なユーザーに推奨**。展開するだけで利用可能 | [StarStream_v3.4.3_Portable.zip](https://github.com/xuewexin/StarStream/releases/download/v3.4.3/StarStream_v3.4.3_Portable.zip) |
| **単体デスクトップ版** | ローカルエンジンを自動検出する単一実行ファイル | 既に `FFmpeg` があるユーザー向け。空のフォルダに配置して実行 | [StarStream.exe](https://github.com/xuewexin/StarStream/releases/download/v3.4.3/StarStream.exe) |
| **ブラウザ拡張機能パッケージ** | Manifest V3 の拡張機能ソースディレクトリ | デスクトップと連携し、Web の浮遊スニファと一括送信を利用 | [StarStream_Browser_Extension_v3.4.3.zip](https://github.com/xuewexin/StarStream/releases/download/v3.4.3/StarStream_Browser_Extension_v3.4.3.zip) |
| **Android APK** | ブラウザ・ツールボックス・ハードウェアミックスを含む Kotlin パッケージ | モバイル単体でのスニファ、変換、ながら再生、アルバム出力 | [StarStream-Android-v3.4.3.apk](https://github.com/xuewexin/StarStream/releases/download/v3.4.3/StarStream-Android-v3.4.3.apk) |

---

<a id="features"></a>
## ⚡ コアアーキテクチャ

| 能力 | StarStream Pro の実装 |
|---|---|
| **全プロトコルのネットワーク取得** | メディア要素と非同期ネットワーク要求に深く介入。暗号化 HLS セグメント、音声/映像分離 DASH、大容量ファイルの断点分割に対応 |
| **標準 MP4 の自動生成** | デスクトップは FFmpeg、Android は `FFmpegKit` とネイティブフォールバックの二層エンジン。音画タイムラインを自動で揃えてロスレスミックス |
| **防盗链環境の一致** | Referer、Cookie、User-Agent、プロキシ経路をブラウザの再生コンテキストから継承し、ノード差異による 403 を低減 |
| **任意の画質強化（既定オフ）** | ローカルの鮮明化やオープンソース超解像度を手動で有効化。すべてローカルで動作し、クラウド制限なし |
| **完全オープンソース** | デスクトップ・拡張機能・Android のソースを公開。有料機能、広告、強制バンドルなし |

---

<a id="extension"></a>
## 🧩 ブラウザ拡張機能の導入

1. [StarStream_Browser_Extension_v3.4.3.zip](https://github.com/xuewexin/StarStream/releases/download/v3.4.3/StarStream_Browser_Extension_v3.4.3.zip) をダウンロードして展開するか、リポジトリ内の [m3u8-sniffer-extension/](m3u8-sniffer-extension/) を直接使用します。
2. 対応ブラウザの拡張機能ページを開き、右上の **開発者モード** を有効化します。
3. **解凍した拡張機能を読み込む** をクリックし、`m3u8-sniffer-extension` フォルダを選択。ツールバーに固定するとデスクトップと連携できます。

---

## 🚀 ソースからビルド

### デスクトップクライアント (Python)

```bash
git clone https://github.com/xuewexin/StarStream.git
cd StarStream
pip install -r requirements.txt
python run_app.py
```

### Android クライアント (Gradle)

```bash
cd android_app
gradle assembleDebug --no-daemon
```

---

<a id="faq"></a>
## ❓ よくある質問

<details>
<summary><b>1. なぜデスクトップ版はブラウザ拡張機能と一緒に使う必要がありますか？</b></summary>
<p>拡張機能は、実際のメディアストリーム、エピソードメニュー、ログインや防盗链の認証情報をリアルタイムで検知します。デスクトップは高並行の分割ダウンロードと FFmpeg ロスレスミックスを担当します。両者はローカルポート <code>18910</code> で通信し、拡張機能の「コマンドをコピー」からターミナルでダウンロードエンジンを直接呼ぶこともできます。</p>
</details>

<details>
<summary><b>2. 一部の動画でブラウザと同じプロキシが必要なのはなぜですか？</b></summary>
<p>多くのストリーミングサービスは、セグメントへのアクセスを Web リクエスト時の出口 IP に紐付けています。拡張機能の既定の「ブラウザプロキシを自動一致」を使うと、ダウンローダーの経路をブラウザと完全に揃え、403 やセグメントタイムアウトを解消できます。</p>
</details>

<details>
<summary><b>3. モバイルでの画質と音声はどう保証されますか？</b></summary>
<p>Android 版は解析とネイティブハードウェアミックスエンジンを内蔵し、端末と互換性の高い AAC 音声トラックを優先的に選択します。HLS の独立音声マニフェストも解析できます。大容量動画のダウンロード中は「ながら再生」ですぐに映像と音声を確認できます。</p>
</details>

---

## ☕ 作者を支援する

**StarStream Pro** が役に立った場合は、リポジトリに ⭐ を付けるか、Alipay / WeChat Pay でコーヒーをご支援ください。

<p align="center">
  <img src="docs/images/donate_alipay.jpg" width="220" alt="Alipay QR コード">
  &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
  <img src="docs/images/donate_wechat.jpg" width="220" alt="WeChat Pay QR コード">
</p>
<p align="center">
  <b>Alipay</b> &nbsp;&nbsp;&nbsp;&nbsp;·&nbsp;&nbsp;&nbsp;&nbsp; <b>WeChat Pay</b>
</p>

---

## ⚖️ 免責事項

本プロジェクトは、ストリーミングプロトコル解析、マルチスレッドネットワークスケジューリング、クロスプラットフォーム UI エンジニアリングの学習・研究を目的としたオープンソースサンプルです。著作権で保護された音声・映像コンテンツを提供、ホスティング、配布するものではありません。利用者は各国・地域の法律を遵守し、著作権者の権利を尊重し、ダウンロード内容を合法的な個人バックアップと技術テストに限定してください。商業利用や不正な再配布は禁止され、不適切な使用による法的責任は利用者自身が負います。

---

## 📬 連絡先と謝辞

- **開発者**: `xuewexin`
- **リポジトリ**: [github.com/xuewexin/StarStream](https://github.com/xuewexin/StarStream) · [Issues](https://github.com/xuewexin/StarStream/issues)
- **メール**: [2792893068@qq.com](mailto:2792893068@qq.com) / [lepa23216@gmail.com](mailto:lepa23216@gmail.com)
- **謝辞**: [FFmpeg](https://ffmpeg.org/) と [N_m3u8DL-RE](https://github.com/nilaoda/N_m3u8DL-RE) の優れた基盤ツールに感謝します。本プロジェクトは [MIT License](LICENSE) で公開されています。
