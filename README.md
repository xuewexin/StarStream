<div align="center">

<p align="center">
  <b>Language / 多语言:</b><br>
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

# 星流媒体下载器 (StarStream Pro)

**全平台网页音视频与文件智能嗅探扩展 · 工业级多线程并发桌面端 · 原生硬解混流 Android 客户端**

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
    <img src="https://img.shields.io/badge/桌面全套便携包-StarStream_v3.4.4_Portable.zip-2563eb?style=for-the-badge" alt="下载便携全套包">
  </a>
  &nbsp;&nbsp;
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.4/StarStream.exe">
    <img src="https://img.shields.io/badge/独立主程序-StarStream.exe-059669?style=for-the-badge" alt="下载独立单文件版">
  </a>
  &nbsp;&nbsp;
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.4/StarStream_Browser_Extension_v3.4.4.zip">
    <img src="https://img.shields.io/badge/浏览器嗅探扩展-Extension_v3.4.4.zip-7c3aed?style=for-the-badge" alt="下载浏览器扩展">
  </a>
  &nbsp;&nbsp;
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.4/StarStream-Android-v3.4.4.apk">
    <img src="https://img.shields.io/badge/Android%20手机端-StarStream--Android--v3.4.4.apk-0284c7?style=for-the-badge" alt="下载安卓客户端">
  </a>
</p>

> [!IMPORTANT]
> ### 三端一体化协同体验：桌面客户端 + 浏览器扩展 + Android 移动端 (`v3.4.4` 最新更新)
> - **v3.4.4 最新升级**：修复 PC 端下载降速至 2MB/s 后失败（`429` 限流检测修复、去广告清单保留 `BYTERANGE` 与鉴权参数、`Range` 续传遇 HTTP `200` 保护、串行凭证刷新与 `N_m3u8DL-RE` 重试调优）；修复手动 `1-500`/`501-1000` 区间分片下载时长偏差（先按原始编号截取再过滤、`disc_groups` 持久化对齐）；重构浏览器扩展为多网站独立并发分片引擎（最多 4 站并发 + 独立 DNR 规则域隔离）；治理后台 `curl.exe`/Native Host 多进程并新增退出清理；修复 PC 端启动“先窄后弹开”现象；同步升级 PC/Android 视频解析引擎。
> - **浏览器嗅探扩展 (Manifest V3)**：自动截取 HLS (M3U8)、DASH (MPD)、MP4 等真实流媒体数据流，内置 **网站规则与多偏好优先级中心**（学习网页 DOM 标题/流位置特征、整站高优置顶与排除规则，并与桌面端实时双向同步）、M3U8 广告分片选删及悬浮下载胶囊。
> - **桌面下载客户端 (PyQt5 + N_m3u8DL-RE + FFmpeg)**：工业级多线程分块下载、音视频双轨无损混流 MP4、AES-128 解密、任务详情全量改名/代理/格式/令牌开关/补齐分片、M3U8 单分片预览剔除广告与聚光灯分步教学引导。
> - **Android 移动端 (原生 Kotlin + FFmpegKit)**：内置无痕/多内核极简嗅探浏览器、下载列表实时搜索、**全能多媒体工具箱**（格式转换重命名、全盘 27 种格式扫描与属性排序、共享自定义路径与指定文件夹范围扫描、本地 M3U8/加密分片先解密后合并转格式导出相册）、边下边看与外部播放器在线预览。

<p align="center">
  <a href="#-实机运行展示">实机展示</a> •
  <a href="#-版本发布与获取">版本下载</a> •
  <a href="#-核心架构亮点">核心特性</a> •
  <a href="#-android-移动端特性">Android 端</a> •
  <a href="#-浏览器扩展加载指南">扩展导入</a> •
  <a href="#-常见问题解答-faq">常见问题</a>
</p>

</div>

---

## 💡 为什么选择 StarStream Pro？

| 常见下载痛点 | StarStream Pro 的技术解决路径 |
|---|---|
| 网页播放器隐藏清晰度与真实切片地址 | 自动解析 Master M3U8 与 DASH 双流清单，展开多路画质规格（4K / 1080P / 720P）直观呈现 |
| 音视频分离流下载后只有画面没有声音 | 自动捕获并配对最高兼容度音频轨，下载后调用本地无损混流封装为通用 MP4 |
| 多集课程、连续剧集逐集点击太繁琐 | 内置选集扫描与批量连爬引擎，自动正序命名归档到独立剧集文件夹 |
| 防盗链鉴权严苛，第三方工具常报 403 | 自动提取浏览器 `Referer`、`Cookie`、`User-Agent` 并严格对齐当前代理出口 |
| 手机端想边下载边预览大体积长视频 | 内置本地 `127.0.0.1` 流媒体缓冲代理，已落盘分片秒读取，支持边下边看与外部播放器在线预览 |

---

<p align="center">
  <img src="docs/images/hero_banner.png" width="96%" alt="StarStream Pro Hero Banner">
</p>

---

## 📸 实机运行展示

### 🖥️ 桌面端实机展示

> 深色暗夜风格统一视觉：下载控制中心、网页悬浮胶囊、扩展嗅探面板、并发调度配置、FFmpeg 工具箱与全局画质增强。

<table>
<tr>
<td width="50%" align="center" valign="top">
<b>主下载控制中心</b><br>
<sub>任务进度、网速与剩余耗时一屏统筹，本地引擎状态实时就绪</sub><br><br>
<img src="docs/images/showcase_tile_main.png" width="98%" alt="StarStream 桌面端主下载控制中心">
</td>
<td width="50%" align="center" valign="top">
<b>网页悬浮胶囊 · 一键推送</b><br>
<sub>自动识别 M3U8 画质与时长，支持倍速、代理跟随与一键推送</sub><br><br>
<img src="docs/images/showcase_tile_web_capsule.png" width="98%" alt="网页悬浮嗅探胶囊">
</td>
</tr>
<tr>
<td width="50%" align="center" valign="top">
<b>浏览器扩展嗅探面板</b><br>
<sub>列出当前网页全部媒体流，支持加密分片识别、分片下载与预览</sub><br><br>
<img src="docs/images/showcase_tile_extension_popup.png" width="98%" alt="浏览器扩展嗅探面板">
</td>
<td width="50%" align="center" valign="top">
<b>并发调度与端口自由配置</b><br>
<sub>并发任务/线程、监听端口、自动清理分片与广告过滤集中开关</sub><br><br>
<img src="docs/images/showcase_tile_scheduler.png" width="98%" alt="并发调度与端口设置">
</td>
</tr>
<tr>
<td width="50%" align="center" valign="top">
<b>FFmpeg 专业多媒体处理工具箱</b><br>
<sub>格式转换、音视频混流、提取音频与无损剪辑于一体</sub><br><br>
<img src="docs/images/showcase_tile_ffmpeg.png" width="98%" alt="FFmpeg 多媒体工具箱">
</td>
<td width="50%" align="center" valign="top">
<b>全局设置 · 路径与画质增强</b><br>
<sub>下载/分片目录、引擎探测、自动转码封装与超分辨率画质增强</sub><br><br>
<img src="docs/images/showcase_tile_settings.png" width="98%" alt="全局设置与画质增强">
</td>
</tr>
</table>

### 📱 Android 移动端实机展示

> 原生 Kotlin 客户端：极简无痕嗅探浏览器、实时下载列表与本地在线预览，支持边下边看。

<table>
<tr>
<td width="33%" align="center" valign="top">
<img src="docs/images/showcase_android_browser.jpg" width="88%" style="display:block;margin:0 auto 14px;" alt="Android 极简浏览器">
<b>星流极简浏览器</b><br>
<sub>多内核切换、身份刷新与纯净影音入口</sub>
</td>
<td width="33%" align="center" valign="top">
<img src="docs/images/showcase_android_downloads.jpg" width="88%" style="display:block;margin:0 auto 14px;" alt="Android 下载列表">
<b>下载列表 · 边下边看</b><br>
<sub>进度、速度与体积一屏掌握，支持边下边看</sub>
</td>
<td width="33%" align="center" valign="top">
<img src="docs/images/showcase_android_player.jpg" width="88%" style="display:block;margin:0 auto 14px;" alt="Android 在线预览播放">
<b>本地播放器 · 在线预览</b><br>
<sub>已落盘分片秒开播放，支持倍速与全屏</sub>
</td>
</tr>
</table>

---

## 📱 Android 移动端特性

Android 原生客户端源码位于 [android_app/](android_app/)，编译产物可直接从 Releases 获取：

- **内置无痕 & 多内核极简浏览器**：干净无广告启动页，支持 **无痕隐私浏览开关**、多种桌面/移动端内核预设与一键 **「身份刷新」**；内置可折叠书签文件夹与历史记录持久化，恢复所有未关闭标签页。
- **Android 超级媒体工具箱 (`ToolboxActivity`)**：
  - **格式转换 + 同步重命名**：内置 `FFmpegKit` 支持 MP4/MKV/MOV/TS/FLV/WEBM/AVI/MP3/AAC/FLAC 等全格式互转，支持自定义输出重命名与一键导出系统相册；
  - **全机全格式扫描、排序与属性查看**：涵盖全盘 27 种视频格式、浏览器下载目录及本地缓存，支持时间/名称/体积排序、查看路径/时长/分辨率等详细属性、在线预览并导出相册；
  - **自定义路径 + 指定文件夹扫描 & 加密分片解密合并转换**：全机扫片与缓存清理共用自定义扫描路径组件，自动探测全机 `.m3u8` 与分片目录，若存在 AES-128 加密则先解密再合并，并支持合并前重命名与一键格式转换。
- **全量任务管理、搜索与规则偏好**：主列表支持实时关键字搜索；任务详情页支持查看未下载分片与报错、修改片名/代理/格式、控制全局/单任务令牌刷新与广告剔除、补齐缺失分片，支持全站网站规则与多条视频偏好优先级配置。
- **边下边看与高自由度并发设置**：内置本地防盗链 HTTP 流媒体代理，支持边下边看与外部在线预览，支持聚光灯分步引导教学与 SAF 自定义存储路径选择。

---

## 📦 版本发布与获取 (Releases)

| 发行版本 | 内置组件 | 适用场景 | 获取链接 |
|---|---|---|---|
| **桌面全套便携包** | `StarStream.exe` + `N_m3u8DL-RE` + `FFmpeg` + 文档 | **推荐未配置环境用户**，解压即用，全部底层核心预置完成 | [StarStream_v3.4.4_Portable.zip](https://github.com/xuewexin/StarStream/releases/download/v3.4.4/StarStream_v3.4.4_Portable.zip) |
| **独立单文件桌面版** | 单文件独立程序（自动全盘探测本地引擎） | 本地已存在 `FFmpeg` 的用户；请置于单独空文件夹内运行 | [StarStream.exe](https://github.com/xuewexin/StarStream/releases/download/v3.4.4/StarStream.exe) |
| **浏览器嗅探扩展包** | Manifest V3 纯扩展源码目录 | 搭配桌面客户端使用，开启网页悬浮嗅探与批量推送 | [StarStream_Browser_Extension_v3.4.4.zip](https://github.com/xuewexin/StarStream/releases/download/v3.4.4/StarStream_Browser_Extension_v3.4.4.zip) |
| **Android 手机端** | 原生 Kotlin 安装包（含内置浏览器、工具箱与硬件混流） | 手机端独立网页嗅探、格式转换、边下边看与相册导出 | [StarStream-Android-v3.4.4.apk](https://github.com/xuewexin/StarStream/releases/download/v3.4.4/StarStream-Android-v3.4.4.apk) |

---

## ⚡ 核心架构亮点

| 能力维度 | StarStream Pro 核心实现 |
|---|---|
| **全协议网络抓取** | 深度介入媒体播放元素与网络异步请求，支持 HLS 加密分片、DASH 分离音视频及大体积文件断点分块 |
| **自动化封装标准 MP4** | 桌面端基于 FFmpeg、移动端内置 `FFmpegKit` 与原生兜底双引擎无损封装并自动对齐音画时间轴 |
| **防盗链环境对齐** | 全链路继承网页播放上下文（Referer / Cookie / UA 与代理通道），从根源避免跨节点导致的 403 拒绝 |
| **可选画质增强（默认关闭）** | 支持手动启用本地离线清晰锐化或开源超分辨率算法增强低清片源（全程本地免费运行，无云端限制） |
| **全开源透明** | 桌面端、浏览器扩展、Android 客户端全套源码公开，零收费功能、无商业广告与强制绑定 |

---

## 🧩 浏览器扩展加载指南

1. 下载并解压 [StarStream_Browser_Extension_v3.4.4.zip](https://github.com/xuewexin/StarStream/releases/download/v3.4.4/StarStream_Browser_Extension_v3.4.4.zip)（或直接使用仓库内 [m3u8-sniffer-extension/](m3u8-sniffer-extension/) 目录）。
2. 在常用现代浏览器的地址栏打开 **扩展程序管理页**，开启右上角 **「开发者模式」**。
3. 点击 **「加载已解压的扩展程序」**，选择 `m3u8-sniffer-extension` 目录后固定到工具栏即可联动桌面客户端使用。

---

## 🚀 开发者源码构建与启动

### 桌面客户端 (Python)

```bash
git clone https://github.com/xuewexin/StarStream.git
cd StarStream
pip install -r requirements.txt
python run_app.py
```

### Android 移动端 (Gradle)

```bash
cd android_app
gradle assembleDebug --no-daemon
```

---

## ❓ 常见问题解答 (FAQ)

<details>
<summary><b>1. 为什么桌面客户端必须配合浏览器扩展使用？</b></summary>
<p>浏览器扩展负责实时感知网页中的真实媒体流、分集菜单与登录防盗链凭证；桌面客户端则专注于高并发分块下载与 FFmpeg 无损混流。二者通过本地端口 <code>18910</code> 通信协作，也可点击扩展中的「复制命令」在终端单独调用下载引擎。</p>
</details>

<details>
<summary><b>2. 为什么部分视频需要开启与浏览器一致的代理？</b></summary>
<p>许多流媒体服务端会将切片访问权限与网页请求时的出口 IP 绑定。选择扩展默认的「自动匹配浏览器代理」可将下载器链路与浏览器完全对齐，解决 403 或分片超时问题。</p>
</details>

<details>
<summary><b>3. 手机端下载画质与声音如何保证？</b></summary>
<p>Android 端内置解析与原生硬件混流引擎，自动优先匹配与手机兼容性最好的 AAC 音轨，并支持解析 HLS 独立音频清单；遇到正在下载的大型视频时，可通过「边下边看」即刻缓冲确认画面与声音。</p>
</details>

---

## ☕ 赞赏与支持作者 (Donate)

如果 **StarStream Pro** 为你节省了宝贵时间，欢迎点亮仓库右上角 ⭐ **Star**，或通过支付宝 / 微信扫码请作者喝杯咖啡，持续支持三端免费迭代维护！

<p align="center">
  <img src="docs/images/donate_alipay.jpg" width="220" alt="支付宝收款码">
  &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
  <img src="docs/images/donate_wechat.jpg" width="220" alt="微信支付收款码">
</p>
<p align="center">
  <b>支付宝 (Alipay)</b> &nbsp;&nbsp;&nbsp;&nbsp;·&nbsp;&nbsp;&nbsp;&nbsp; <b>微信支付 (WeChat Pay)</b>
</p>

---

## ⚖️ 免责声明 (Disclaimer)

本项目仅作为流媒体传输协议解析、多线程网络调度与跨端 UI 工程化的开源技术学习与研究示例，**不提供、不托管也不分发任何受版权保护的音视频内容**。请使用者严格遵守所在国家与地区的法律法规，尊重原作者与版权方合法权益，下载内容仅限个人合法备份与技术测试，切勿用于任何商业盈利或违规分发用途；因不当使用产生的全部法律责任由使用者本人自行承担。

---

## 📬 联系作者与开源致谢

- **开发作者**：`xuewexin`
- **项目仓库**：[github.com/xuewexin/StarStream](https://github.com/xuewexin/StarStream) · [提交建议 / Issues](https://github.com/xuewexin/StarStream/issues)
- **联系邮箱**：[2792893068@qq.com](mailto:2792893068@qq.com) / [lepa23216@gmail.com](mailto:lepa23216@gmail.com)
- **开源致谢**：感谢 [FFmpeg](https://ffmpeg.org/) 与 [N_m3u8DL-RE](https://github.com/nilaoda/N_m3u8DL-RE) 等卓越底层开源工具提供的技术基石。本项目采用 [MIT License](LICENSE) 开源。
