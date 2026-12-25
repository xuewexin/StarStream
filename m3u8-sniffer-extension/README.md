# 星流媒体嗅探扩展 (StarStream Browser Extension · MV3)

<p align="center">
  <img src="../docs/images/starstream_logo.png" width="112" alt="StarStream Extension Logo">
</p>

配合 **StarStream Pro 桌面下载客户端** 使用的现代 Manifest V3 网页资源嗅探扩展：支持自动抓取 M3U8 (HLS)、DASH (MPD / M4S 音画分离流)、MP4 等多媒体流，并将元数据与鉴权凭据一键投送至桌面客户端极速下载。

## 核心功能

1. **全媒体格式嗅探与音画配对**：支持 HLS、DASH、MP4、FLV、WebM、MP3、AAC、FLAC 等主流音视频格式，自动识别分离音视频流并在客户端无损合流为标准 MP4。
2. **原生网站规则与多偏好优先级中心（v3.4.x）**：直接在扩展弹窗内为每个域名设置唯一默认网站规则（类型/格式/删广告/令牌开关/代理），并支持添加多条视频偏好或排除规则、一键「★ 设为偏好」实时学习网页 DOM 标题与视频流位置特征，同站后续访问全站生效置顶匹配，支持数字优先级排序并与 PC 客户端实时双向同步。
3. **弹幕爬取合并、全选/全不选与转码预览（v3.4.1 / v3.4.2）**：支持自动捕捉自适应音视频双流并实时配对音画、一键全选/全不选批量推送、爬取现有弹幕并支持视频混流合成；弹窗预览新增本地 FFmpeg 实时兼容转码回退，攻克高编码流预览黑屏。
4. **M3U8 广告分片预览识别 & 分集选段**：弹窗内直接探测 M3U8 异源广告分片并标红，支持单分片在线预览点检、手动剔除广告或按区间下载补齐缺失分片，并支持页面同系列剧集批量扫描推送。
5. **网页悬浮下载胶囊与优雅多主题 UI**：检测到网页播放器后智能注入悬浮快捷下载按钮，弹窗内自带离线 `hls.min.js` 播放器实时核对音画与 16x/800x 音画增强，支持浅色纸感杂志风与深色暗夜等多套主题无缝切换。
6. **代理通道与指纹环境同步**：自动获取当前浏览器环境配置并传递给桌面引擎，确保复杂防盗链场景稳定直出。

## 快速安装

1. 在浏览器地址栏打开扩展管理页，开启右上角 **「开发者模式」**；
2. 点击 **「加载已解压的扩展程序」**；
3. 选择本 `m3u8-sniffer-extension` 目录后固定至工具栏即可配合客户端使用。

## ☕ 赞赏支持作者

<p align="center">
  <img src="../docs/images/donate_alipay.jpg" width="210" alt="支付宝收款码">
  &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
  <img src="../docs/images/donate_wechat.jpg" width="210" alt="微信支付收款码">
</p>
<p align="center">
  <b>支付宝 (Alipay)</b> &nbsp;&nbsp;&nbsp;&nbsp;·&nbsp;&nbsp;&nbsp;&nbsp; <b>微信支付 (WeChat Pay)</b>
</p>
