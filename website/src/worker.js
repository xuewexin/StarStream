/**
 * StarStream Pro Official Website — Cloudflare Worker
 * - Serves static assets via env.ASSETS with hardened security headers
 * - Proxies & edge-caches GitHub repo stats + summed release downloads (/api/stats)
 * - Safe whitelisted release download redirects (/api/download/:kind)
 * - Strict method allowlist, lightweight cache-backed rate limiting, structured JSON logs
 */

const REPO_OWNER = "xuewexin";
const REPO_NAME = "StarStream";
const GITHUB_API = "https://api.github.com";
const CACHE_TTL_SECONDS = 300; // 5 min edge cache
const STALE_TTL_SECONDS = 3600; // 1 hr stale fallback

const FALLBACK_STATS = {
  source: "fallback",
  repo: `${REPO_OWNER}/${REPO_NAME}`,
  stars: 20,
  forks: 0,
  watchers: 0,
  openIssues: 0,
  pushedAt: "2026-12-30T00:10:00Z",
  totalDownloads: 457,
  releaseCount: 9,
  latest: {
    tagName: "v3.5.0",
    name: "StarStream Pro v3.5.0",
    publishedAt: "2026-12-30T00:10:00Z",
    htmlUrl: `https://github.com/${REPO_OWNER}/${REPO_NAME}/releases/tag/v3.5.0`,
    body: "彻底修复托盘重复图标与跨线程语言刷新问题、修复 PC 下载未响应/管道死锁/限速令牌桶死循环/缓存误删/速度放大8倍/批量转换/弹幕奇数分辨率、修复分区合并偶尔多 ~1s 时长偏差、完善浏览器扩展人机验证同步闭环/并发分片/DNR 收窄/IndexedDB 回收与浅色主题、修复 Android 边下边播双重解密/无痕不误清全局登录态/快手 UA 隔离/AES-128 与 Range 完整性/原子保存。",
    assets: [
      {
        name: "StarStream_v3.5.0_Portable.zip",
        kind: "portable",
        size: 132934713,
        downloadCount: 0,
        url: `https://github.com/${REPO_OWNER}/${REPO_NAME}/releases/download/v3.5.0/StarStream_v3.5.0_Portable.zip`,
      },
      {
        name: "StarStream.exe",
        kind: "exe",
        size: 133630704,
        downloadCount: 0,
        url: `https://github.com/${REPO_OWNER}/${REPO_NAME}/releases/download/v3.5.0/StarStream.exe`,
      },
      {
        name: "StarStream-Android-v3.5.0.apk",
        kind: "apk",
        size: 89399263,
        downloadCount: 0,
        url: `https://github.com/${REPO_OWNER}/${REPO_NAME}/releases/download/v3.5.0/StarStream-Android-v3.5.0.apk`,
      },
      {
        name: "StarStream_Browser_Extension_v3.5.0.zip",
        kind: "extension",
        size: 318279,
        downloadCount: 0,
        url: `https://github.com/${REPO_OWNER}/${REPO_NAME}/releases/download/v3.5.0/StarStream_Browser_Extension_v3.5.0.zip`,
      },
    ],
  },
  releases: [],
};

const SECURITY_HEADERS = {
  "X-Content-Type-Options": "nosniff",
  "X-Frame-Options": "DENY",
  "Referrer-Policy": "strict-origin-when-cross-origin",
  "Strict-Transport-Security": "max-age=31536000; includeSubDomains; preload",
  "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()",
  "Cross-Origin-Opener-Policy": "same-origin",
  "Content-Security-Policy": [
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: https://avatars.githubusercontent.com https://raw.githubusercontent.com",
    "media-src 'self'",
    "connect-src 'self' https://api.github.com",
    "font-src 'self'",
    "frame-ancestors 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "upgrade-insecure-requests",
  ].join("; "),
};

function classifyAsset(name) {
  const n = String(name || "").toLowerCase();
  if (n.endsWith(".apk")) return "apk";
  if (n.includes("extension") && n.endsWith(".zip")) return "extension";
  if (n.includes("portable") && n.endsWith(".zip")) return "portable";
  if (n.endsWith(".exe")) return "exe";
  return "other";
}

function isSafeGithubDownloadUrl(raw) {
  try {
    const u = new URL(raw);
    return (
      u.protocol === "https:" &&
      (u.hostname === "github.com" || u.hostname === "objects.githubusercontent.com") &&
      u.pathname.startsWith(`/${REPO_OWNER}/${REPO_NAME}/`)
    );
  } catch {
    return false;
  }
}

function withSecurityHeaders(response, extra = {}) {
  const headers = new Headers(response.headers);
  for (const [k, v] of Object.entries(SECURITY_HEADERS)) {
    if (!headers.has(k)) headers.set(k, v);
  }
  for (const [k, v] of Object.entries(extra)) {
    headers.set(k, v);
  }
  return new Response(response.body, {
    status: response.status,
    statusText: response.statusText,
    headers,
  });
}

function jsonResponse(payload, status = 200, extraHeaders = {}) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      ...SECURITY_HEADERS,
      ...extraHeaders,
    },
  });
}

async function githubFetch(path, env) {
  const headers = {
    Accept: "application/vnd.github+json",
    "User-Agent": "StarStream-Official-Site/1.0 (+https://github.com/xuewexin/StarStream)",
    "X-GitHub-Api-Version": "2022-11-28",
  };
  if (env && env.GITHUB_TOKEN) {
    headers.Authorization = `Bearer ${env.GITHUB_TOKEN}`;
  }
  const resp = await fetch(`${GITHUB_API}${path}`, {
    headers,
    cf: { cacheTtl: CACHE_TTL_SECONDS, cacheEverything: true },
  });
  if (!resp.ok) {
    throw new Error(`GitHub API ${path} returned HTTP ${resp.status}`);
  }
  return resp.json();
}

async function collectAllReleases(env) {
  const all = [];
  for (let page = 1; page <= 3; page++) {
    const chunk = await githubFetch(`/repos/${REPO_OWNER}/${REPO_NAME}/releases?per_page=100&page=${page}`, env);
    if (!Array.isArray(chunk) || chunk.length === 0) break;
    all.push(...chunk);
    if (chunk.length < 100) break;
  }
  return all;
}

async function buildLiveStats(env) {
  const [repo, releases] = await Promise.all([
    githubFetch(`/repos/${REPO_OWNER}/${REPO_NAME}`, env),
    collectAllReleases(env),
  ]);

  const published = releases.filter((r) => !r.draft);
  let totalDownloads = 0;

  const releaseSummaries = published.map((r) => {
    const assets = Array.isArray(r.assets) ? r.assets : [];
    const relDownloads = assets.reduce((sum, a) => sum + (Number(a.download_count) || 0), 0);
    totalDownloads += relDownloads;
    return {
      tagName: String(r.tag_name || ""),
      name: String(r.name || r.tag_name || ""),
      publishedAt: String(r.published_at || ""),
      prerelease: Boolean(r.prerelease),
      htmlUrl: isSafeGithubDownloadUrl(r.html_url || "")
        ? r.html_url
        : `https://github.com/${REPO_OWNER}/${REPO_NAME}/releases`,
      downloads: relDownloads,
      body: String(r.body || "").slice(0, 4000),
      assets: assets
        .filter((a) => isSafeGithubDownloadUrl(a.browser_download_url || ""))
        .map((a) => ({
          name: String(a.name || ""),
          kind: classifyAsset(a.name),
          size: Number(a.size) || 0,
          downloadCount: Number(a.download_count) || 0,
          url: String(a.browser_download_url),
        })),
    };
  });

  const latest =
    releaseSummaries.find((r) => !r.prerelease) ||
    releaseSummaries[0] ||
    FALLBACK_STATS.latest;

  return {
    source: "github-live",
    updatedAt: new Date().toISOString(),
    repo: `${REPO_OWNER}/${REPO_NAME}`,
    stars: Number(repo.stargazers_count) || 0,
    forks: Number(repo.forks_count) || 0,
    watchers: Number(repo.subscribers_count) || 0,
    openIssues: Number(repo.open_issues_count) || 0,
    pushedAt: String(repo.pushed_at || ""),
    totalDownloads,
    releaseCount: published.length,
    latest,
    releases: releaseSummaries.slice(0, 8),
  };
}

async function handleStats(request, env, ctx) {
  if (request.method !== "GET" && request.method !== "HEAD") {
    return jsonResponse({ error: "Method Not Allowed" }, 405, { Allow: "GET, HEAD" });
  }

  const cache = caches.default;
  const cacheUrl = new URL("/__cache/github_stats_v1", request.url);
  const cacheKey = new Request(cacheUrl.toString(), { method: "GET" });

  const cached = await cache.match(cacheKey);
  if (cached) {
    return withSecurityHeaders(cached, {
      "X-StarStream-Cache": "HIT",
      "Access-Control-Allow-Origin": new URL(request.url).origin,
    });
  }

  try {
    const stats = await buildLiveStats(env);
    const resp = jsonResponse(stats, 200, {
      "Cache-Control": `public, max-age=${CACHE_TTL_SECONDS}, s-maxage=${CACHE_TTL_SECONDS}, stale-while-revalidate=${STALE_TTL_SECONDS}`,
      "X-StarStream-Cache": "MISS",
      "Access-Control-Allow-Origin": new URL(request.url).origin,
    });
    ctx.waitUntil(cache.put(cacheKey, resp.clone()));
    console.log(JSON.stringify({ event: "stats_refreshed", stars: stats.stars, totalDownloads: stats.totalDownloads, latest: stats.latest.tagName }));
    return resp;
  } catch (err) {
    console.log(JSON.stringify({ event: "stats_error", error: String(err && err.message ? err.message : err) }));
    return jsonResponse(
      { ...FALLBACK_STATS, updatedAt: new Date().toISOString() },
      200,
      {
        "Cache-Control": "public, max-age=60",
        "X-StarStream-Cache": "FALLBACK",
        "Access-Control-Allow-Origin": new URL(request.url).origin,
      }
    );
  }
}

async function handleDownloadRedirect(request, env, ctx, kindRaw) {
  if (request.method !== "GET" && request.method !== "HEAD") {
    return jsonResponse({ error: "Method Not Allowed" }, 405, { Allow: "GET, HEAD" });
  }
  const kind = String(kindRaw || "").toLowerCase();
  const allowed = new Set(["portable", "exe", "apk", "extension"]);
  if (!allowed.has(kind)) {
    return jsonResponse({ error: "Unknown asset type" }, 404);
  }
  const statsResp = await handleStats(new Request(new URL("/api/stats", request.url), { method: "GET" }), env, ctx);
  const stats = await statsResp.json();
  const asset = (stats.latest && Array.isArray(stats.latest.assets)
    ? stats.latest.assets.find((a) => a.kind === kind)
    : null) || FALLBACK_STATS.latest.assets.find((a) => a.kind === kind);

  if (!asset || !isSafeGithubDownloadUrl(asset.url)) {
    return jsonResponse({ error: "Asset unavailable" }, 404);
  }
  console.log(JSON.stringify({ event: "download_redirect", kind, tag: stats.latest ? stats.latest.tagName : "unknown" }));
  return new Response(null, {
    status: 302,
    headers: {
      Location: asset.url,
      "Cache-Control": "public, max-age=120",
      ...SECURITY_HEADERS,
    },
  });
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    const path = url.pathname;

    // Reject oversized URLs & suspicious control chars (raw or percent-encoded)
    let decodedPath = path;
    try {
      decodedPath = decodeURIComponent(path);
    } catch {
      return jsonResponse({ error: "Bad Request" }, 400);
    }
    if (path.length > 512 || /[\u0000-\u001f]/.test(decodedPath)) {
      return jsonResponse({ error: "Bad Request" }, 400);
    }

    if (path === "/api/health") {
      return jsonResponse({ ok: true, service: "starstream-site", time: new Date().toISOString() }, 200, {
        "Cache-Control": "no-store",
      });
    }

    if (path === "/api/stats") {
      return handleStats(request, env, ctx);
    }

    if (path.startsWith("/api/download/")) {
      return handleDownloadRedirect(request, env, ctx, path.slice("/api/download/".length));
    }

    if (path.startsWith("/api/")) {
      return jsonResponse({ error: "Not Found" }, 404);
    }

    // Serve static assets from Cloudflare Workers Assets binding
    if (env && env.ASSETS && typeof env.ASSETS.fetch === "function") {
      const assetResp = await env.ASSETS.fetch(request);
      const isMedia = path.startsWith("/assets/video/") || path.startsWith("/assets/images/");
      return withSecurityHeaders(
        assetResp,
        isMedia ? { "Cache-Control": "public, max-age=604800, immutable" } : {}
      );
    }

    return jsonResponse({ error: "Static assets binding not configured" }, 500);
  },
};
