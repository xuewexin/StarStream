# StarStream Pro 官方网站（GitHub + Cloudflare 双驱动）

本目录是 **StarStream Pro** 的官方宣传网站，采用「温暖纸感白 + 森林绿」杂志风视觉（含一键深色模式），内置压缩优化后的 1080P 宣传短片（`7.25 MB` H.264 `+faststart`）与 GitHub 仓库官方实机截图。

## 自动更新能力

- **全版本累计下载总数**：自动遍历所有 GitHub Releases 并汇总所有资产的 `download_count`。
- **实时 Star / 版本号 / 更新日志**：自动读取 `xuewexin/StarStream` 最新 Release 的标题、日期、更新说明、文件大小与下载链接（安全纯 DOM 渲染 Markdown，避免 XSS）。
- **双源无缝兜底**：
  1. 部署在 Cloudflare Worker 时优先请求 `/api/stats`（Edge Cache 缓存 5 分钟，支持配置 `GITHUB_TOKEN` Secret 提升限额至 5,000 次/小时）。
  2. 静态托管在 GitHub Pages 或离线打开时自动回退至浏览器直连 GitHub API + 5 分钟 `localStorage` 缓存。

## 安全防护措施

- 严格 `Content-Security-Policy`（无内联脚本、无第三方追踪 CDN）
- `Strict-Transport-Security` (HSTS Preload)
- `X-Frame-Options: DENY`（防点击劫持）
- `X-Content-Type-Options: nosniff`、`Referrer-Policy`、`Permissions-Policy`、`Cross-Origin-Opener-Policy`
- Worker 接口仅允许 `GET`/`HEAD`、严格校验 GitHub 官方 `https://github.com/xuewexin/StarStream/...` 下载白名单，防止开放重定向。
- 推荐在 Cloudflare 控制台额外开启：**Bot Fight Mode** 与针对 `/api/*` 的 **Rate Limiting Rule**（如每 IP 每分钟 60 次请求）。

## 部署方式

### 方式一：Cloudflare Pages（推荐，免费全球 CDN + 推送自动部署）
1. 登录 Cloudflare Dashboard → **Workers & Pages** → **Create** → **Pages** → **Connect to Git**。
2. 选择 `xuewexin/StarStream` 仓库。
3. 构建配置：
   - **Framework preset**：`None`
   - **Build command**：留空
   - **Build output directory**：`website/public`
4. 如需使用 Worker 边缘缓存 API（`/api/stats`、`/api/download/*`），可部署 `website/src/worker.js` 并绑定静态资源目录 `website/public/`，可选添加 `GITHUB_TOKEN` Secret。

### 方式二：GitHub Pages（已配置自动工作流）
1. 打开 GitHub 仓库 → **Settings → Pages** → **Source** 选择 **GitHub Actions**。
2. 每次推送到 `main` 分支（涉及 `website/public/**`）将自动通过 `.github/workflows/deploy-pages.yml` 发布至 `https://xuewexin.github.io/StarStream/`。
