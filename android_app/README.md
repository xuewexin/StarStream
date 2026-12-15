# StarStream Android 客户端 (v3.4.0)

<p align="center">
  <img src="../docs/images/starstream_logo.png" width="112" alt="StarStream Android Logo">
</p>

**StarStream Android** 是星流媒体下载器的原生 Kotlin 移动端，集成 **FFmpegKit 无损混流引擎** 与多内核无痕嗅探浏览器，可在手机端独立完成网页嗅探、链接解析、全站音画分离一键合并、M3U8 广告片段单条预览剔除、移动端媒体工具箱全格式扫描与加密分片解密合并、动态令牌刷新提速与边下边看。

## 主要特性

- **PC 同款 FFmpeg 全站音画合一与 M3U8 广告删选**：内置 `FFmpegKit`（支持 `-map 0:v:0 -map 1:a:0 -c copy` 与 AAC 自动兼容混流及 `aac_adtstoasc`），覆盖主流音视频分离站点与 HLS 加密流；下载前及完成后均可在线预览单个分片，自由剔除插播广告片段或保持全量。
- **Android 超级媒体工具箱 (`ToolboxActivity`)**：
  - **格式转换 + 重命名**：支持 MP4/MKV/MOV/TS/FLV/WEBM/AVI/MP3/AAC/FLAC 转换与自定义输出文件名，并可同步导出系统相册；
  - **全机全格式扫描、排序与属性查看**：扫全盘 27 种常见视频格式及应用/浏览器缓存，支持时间/名称/体积排序、查看路径（可复制）/时长/分辨率与在线预览；
  - **自定义路径 & 加密分片解密合并转换**：全机扫描与缓存分片管理共用自定义扫描路径和指定文件夹筛选组件，可全盘探测本地 `.m3u8` 与缓存分片（AES-128 加密先解密后合并），合并前支持重命名与一键转格式输出。
- **网站规则（唯一）与视频偏好（可多条）+ 下载搜索**：支持同域名下规则与多条偏好/排除规则分离管理、优先级排序与置顶；下载列表支持实时关键字搜索，任务详情页可改名、改代理、转格式、切换令牌开关及一键补齐缺失分片。
- **无痕隐私模式 & 极简多内核内置浏览器**：干净无冗余启动页，支持无痕模式、一键 **「身份刷新」**、访问历史持久化、标签页跨退出恢复、可折叠书签与自定义收藏文件夹、聚光灯新手引导与 SAF 自定义存储路径。
- **边下边看 & 外部在线预览**：内置本地防盗链 HTTP 代理，支持下载中 **边下边看** 及直接调用外部播放器在线预览网页视频。

## 本地编译

```bash
gradle assembleDebug --no-daemon
```
生成的 APK 位于 `app/build/outputs/apk/debug/app-debug.apk`。

## ☕ 赞赏支持作者

<table align="center">
  <tr>
    <td align="center" valign="top"><img src="../docs/images/donate_alipay.jpg" width="210" alt="支付宝收款码"></td>
    <td width="40"></td>
    <td align="center" valign="top"><img src="../docs/images/donate_wechat.jpg" width="210" alt="微信支付收款码"></td>
  </tr>
  <tr>
    <td align="center"><b>支付宝 (Alipay)</b></td>
    <td></td>
    <td align="center"><b>微信支付 (WeChat Pay)</b></td>
  </tr>
</table>
