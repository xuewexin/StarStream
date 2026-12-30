// background.js - CatCatch Pro Sniffer Engine & IPC Bridge
// 专注抓取完整媒体流 (M3U8 / MPD / MP4 / 音频)，严格过滤海量无用切片，页面消失自动实时清理关联爬取视频
const MAX_ITEMS = 150;
const LOCAL_SERVER_URL = "http://127.0.0.1:18910";
let cachedClientPort = 18910;

async function getClientPort() {
  try {
    const data = await chrome.storage.local.get({ settings: null, clientPort: 18910 });
    const p = Number((data.settings && data.settings.serverPort) || data.clientPort);
    if (Number.isFinite(p) && p >= 1 && p <= 65535) {
      cachedClientPort = p;
    }
  } catch (e) {}
  return cachedClientPort;
}

if (typeof chrome !== "undefined" && chrome.storage && chrome.storage.onChanged) {
  chrome.storage.onChanged.addListener((changes, area) => {
    if (area !== "local") return;
    if (changes.settings && changes.settings.newValue && changes.settings.newValue.serverPort) {
      const p = Number(changes.settings.newValue.serverPort);
      if (Number.isFinite(p) && p >= 1 && p <= 65535) cachedClientPort = p;
    } else if (changes.clientPort && changes.clientPort.newValue) {
      const p = Number(changes.clientPort.newValue);
      if (Number.isFinite(p) && p >= 1 && p <= 65535) cachedClientPort = p;
    }
  });
}

/**
 * 访问本地客户端：使用配置端口 (settings.serverPort)，在 127.0.0.1 / localhost 之间快速尝试，带超时保护
 */
async function localFetch(path, options = {}, timeoutMs = 3500) {
  const port = await getClientPort();
  const targets = [`http://127.0.0.1:${port}`, `http://localhost:${port}`];
  let lastErr = null;
  for (const base of targets) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const res = await fetch(`${base}${path}`, { cache: "no-store", ...options, signal: controller.signal });
      clearTimeout(timer);
      return res;
    } catch (e) {
      clearTimeout(timer);
      lastErr = e;
    }
  }
  throw lastErr || new Error("local server unreachable");
}

// 明确的非正文媒体/预览图/打点上报/装饰动效特征正则
const NOISE_URL_REGEX = /(\/(bvc_preview|cm_preview|preview[-_]?(?:video|clip|img)?|feed[-_]?preview|hover[-_]?(?:video|preview)?|thumb(?:nail)?s?|storyboard|sprite|poster|avatar|emoji|sticker|loading|teaser|watermark|promo|banner[-_]?video|lottie|pendant|telemetry|analytics|beacon|metrics|tracking|heartbeat|logview|report)\b|data\.bilibili\.com\/log|byteeffecttos\.com|ies\.fe\.effect|effectcdn\.|fe[-_.]resource|web[-_]cross[-_]storage|[-_.](?:thumb|preview|poster|sprite)\.(?:mp4|webm|m4s)(\?|#|$)|\.gif\.mp4(\?|#|$))/i;

// 支持的完整视音频与流媒体扩展名正则
const MEDIA_EXT_REGEX = /\.(m3u8|mpd|mp4|webm|flv|f4v|mkv|avi|mov|wmv|mp3|m4a|aac|wav|ogg|flac|opus)(\?|#|$)/i;
// 流媒体清单（master / media playlist、DASH MPD）——永远放行
const PLAYLIST_EXT_REGEX = /\.(m3u8|mpd)(\?|#|$)/i;
// 明确的分片扩展名
const SEGMENT_EXT_REGEX = /\.(ts|m4s|m4v|mp2t|cmfv|cmfa|vtt|srt|ass|key)(\?|#|$)/i;
// 明确的静态/非媒体网页噪声后缀（严禁被关键词规则误捕获）
const NON_MEDIA_EXT_REGEX = /\.(html?|php|asp|aspx|jsp|json|xml|css|js|jsx|mjs|tsx?|jpg|jpeg|png|webp|avif|gif|svg|ico|bmp|woff2?|ttf|eot|otf|wasm)(\?|#|$)/i;

// 规范化媒体去重指纹：去掉 CDN 动态签名、时间戳与分片范围参数，避免同一视频因换节点/续期令牌重复入库
function getCanonicalMediaKey(rawUrl) {
  if (!rawUrl || typeof rawUrl !== "string") return "";
  try {
    const u = new URL(rawUrl);
    const volatileParams = new Set([
      "t", "ts", "_t", "time", "timestamp", "expires", "expire", "e", "deadline",
      "token", "auth_key", "key", "sign", "sig", "upsig", "uparams", "signature", "st",
      "tk", "trid", "uipk", "mcdnid", "bw", "lrs", "oi", "os", "og", "wssecret", "wstime",
      "range", "bytestart", "byteend", "bytes", "rnd", "rand", "nonce", "buvid", "build",
      "rn", "rbuf", "cpn", "alr", "ump", "sabr", "rqh",
      "v", "ver", "version", "nbs", "agrr", "orderid", "codecexp1", "qn_dyeid"
    ]);
    const kept = [];
    u.searchParams.forEach((val, k) => {
      if (!volatileParams.has(String(k || "").toLowerCase())) {
        kept.push(`${k}=${val}`);
      }
    });
    kept.sort();
    return `${u.host.toLowerCase()}${u.pathname}${kept.length ? "?" + kept.join("&") : ""}`;
  } catch (e) {
    return String(rawUrl).split("#")[0].split("?")[0];
  }
}

// 针对抖音/快手/B站/小红书等短视频完整媒体 CDN 的精确识别（排除图片/脚本/接口域名全匹配）
const SHORT_VIDEO_CDN_REGEX = /(douyinvod\.com|bytevcloudvod\.com|bytevod\.com|bytecdn\.cn|zjcdn\.com|amemv\.com|dy\.ixigua\.com|(?:douyin|iesdouyin|snssdk)\.com\/aweme\/v\d+\/play|kwaicdn\.com|kwimgs\.com|yximgs\.com|(?:bilivideo\.(?:com|cn)|mountaintoys\.cn|szbdyd\.com|\/upgcxcode\/).*?\.(m4s|mp4|flv)|googlevideo\.com\/videoplayback)/i;
const STREAM_KEYWORD_REGEX = /((\.m3u8|\.mpd|\.flv|\.mp4|\.m4s|\/playlist\.m3u8|\/master\.m3u8)([\?&#\/]|$))/i;

function isDouyinSiteUrl(url) {
  if (!url) return false;
  return /(?:^|\/\/|\.)(douyin|iesdouyin)\.com/i.test(String(url));
}

function isDouyinVodUrl(url) {
  if (!url) return false;
  return /(douyinvod\.com|bytevcloudvod\.com|bytevod\.com|bytecdn\.cn|zjcdn\.com|amemv\.com|dy\.ixigua\.com|(?:douyin|iesdouyin|snssdk)\.com\/aweme\/v\d+\/play)/i.test(String(url));
}

function isYouTubeSiteUrl(url) {
  if (!url) return false;
  return /(?:^|\/\/|\.)(youtube\.com|youtu\.be|youtube-nocookie\.com)/i.test(String(url));
}

function isYouTubeVodUrl(url) {
  if (!url) return false;
  return /googlevideo\.com\/videoplayback/i.test(String(url));
}

function isYouTubeAudioUrl(url, contentType = "") {
  const ct = String(contentType || "").toLowerCase();
  if (ct.startsWith("audio/")) return true;
  if (!isYouTubeVodUrl(url)) return false;
  try {
    const p = new URL(String(url));
    const mime = (p.searchParams.get("mime") || "").toLowerCase();
    if (mime.startsWith("audio/")) return true;
    const itag = parseInt(p.searchParams.get("itag") || "0", 10);
    return [139, 140, 141, 171, 249, 250, 251, 327, 328].includes(itag);
  } catch (e) {
    return /[?&]mime=audio/i.test(String(url));
  }
}

function sanitizeYouTubePlaybackUrl(rawUrl) {
  if (!rawUrl || typeof rawUrl !== "string") return rawUrl;
  if (!isYouTubeVodUrl(rawUrl)) return rawUrl;
  try {
    const p = new URL(rawUrl);
    p.searchParams.delete("range");
    p.searchParams.delete("rn");
    p.searchParams.delete("rbuf");
    return p.toString();
  } catch (e) {
    return rawUrl;
  }
}

function extractYouTubePageKey(pageUrl) {
  if (!pageUrl) return "";
  try {
    const u = new URL(pageUrl);
    if (!/(?:^|\.)youtube\.com$|^youtu\.be$/i.test(u.hostname)) return "";
    if (u.hostname.toLowerCase() === "youtu.be") {
      const id = (u.pathname || "").replace(/^\/+/, "").split("/")[0];
      return id ? `yt:${id}` : "";
    }
    const v = u.searchParams.get("v");
    if (v) return `yt:${v}`;
    const sm = (u.pathname || "").match(/\/shorts\/([a-zA-Z0-9_-]{6,})/);
    if (sm) return `yt:${sm[1]}`;
  } catch (e) {}
  return "";
}

function getYouTubeQualityLabel(url) {
  try {
    const itag = parseInt(new URL(url).searchParams.get("itag") || "0", 10);
    const map = {
      313: "2160P", 315: "2160P60", 266: "2160P", 401: "2160P",
      271: "1440P", 308: "1440P60", 264: "1440P", 400: "1440P",
      137: "1080P", 248: "1080P", 299: "1080P60", 303: "1080P60", 399: "1080P",
      136: "720P", 247: "720P", 298: "720P60", 302: "720P60", 398: "720P", 22: "720P",
      135: "480P", 244: "480P", 397: "480P",
      134: "360P", 243: "360P", 18: "360P"
    };
    return map[itag] || "";
  } catch (e) {
    return "";
  }
}

// 抖音会话签名链（*-prime.douyinvod.com 或带 signature= / tk=webid / is_ssr=1）：仅对该浏览器会话有效，下载器请求会被 CDN 以 403 拒绝
function isSignedDouyinLink(url) {
  if (!url || typeof url !== "string") return false;
  try {
    const p = new URL(url);
    if (/(?:^|-)prime\./i.test(p.hostname)) return true;
    return /(?:^|&)(?:signature|tk|is_ssr)=/i.test(p.search);
  } catch (e) {
    return false;
  }
}

function douyinUrlTier(url) {
  if (!url || typeof url !== "string") return 9;
  try {
    const p = new URL(url);
    if (isSignedDouyinLink(url)) return 2;
    if (/\/aweme\/v\d+\/play\/?$/i.test(p.pathname)) return 1;
    if (/(?:^|\.)(?:douyinvod\.com|bytevcloudvod\.com|bytevod\.com|amemv\.com|snssdk\.com)$/i.test(p.hostname)) return 0;
    return 1;
  } catch (e) {
    return 9;
  }
}

function sanitizeNoWatermarkUrl(rawUrl) {
  if (!rawUrl || typeof rawUrl !== "string") return rawUrl;
  let u = rawUrl.replace(/playwm/g, "play");
  try {
    const p = new URL(u);
    const qLow = (p.search || "").toLowerCase();
    const isPlayEp = /\/aweme\/v\d+\/play\/?$/i.test(p.pathname || "");
    const hasSig = /(?:signature|x-expires|x-signature|tk|is_ssr)=/i.test(qLow);
    if (isPlayEp || (!hasSig && /(watermark=|is_watermark=|logo_name=)/i.test(qLow))) {
      p.searchParams.delete("logo_name");
      if (p.searchParams.has("watermark")) p.searchParams.set("watermark", "0");
      if (p.searchParams.has("is_watermark")) p.searchParams.set("is_watermark", "0");
      u = p.toString();
    }
  } catch (e) {}
  return u;
}

// 去重并按可下载性分级稳定排序（普通直链 > 播放接口 > 会话签名链），同级保持原有画质顺序
function rankDouyinUrls(list) {
  const cleaned = (Array.isArray(list) ? list : [])
    .filter((u) => typeof u === "string" && u.trim())
    .map((u) => sanitizeNoWatermarkUrl(u.trim()));
  return cleaned.filter((u, i) => cleaned.indexOf(u) === i).sort((a, b) => douyinUrlTier(a) - douyinUrlTier(b));
}

function isDouyinAudioUrl(url, contentType = "") {
  const ct = String(contentType || "").toLowerCase();
  if (ct.startsWith("audio/")) return true;
  return /(mime(?:_type)?=audio|media[_-]type=audio|\/audio\/tos\/|\/media-audio-|vtype=audio|\/ies-music\/)/i.test(String(url || ""));
}

function extractDouyinUrlKeys(url) {
  const keys = [];
  if (!url || typeof url !== "string") return keys;
  try {
    const parsed = new URL(url);
    const cleanPath = parsed.pathname.replace(/\/+$/, "");
    if (cleanPath && cleanPath.length > 6 && !/^\/aweme\/v\d+\/play$/i.test(cleanPath)) {
      keys.push("p:" + cleanPath);
    }
    const vid = parsed.searchParams.get("video_id") || parsed.searchParams.get("vid") || parsed.searchParams.get("file_id");
    if (vid && vid.length >= 6) keys.push("v:" + vid);
    const itemId = parsed.searchParams.get("item_id") || parsed.searchParams.get("aweme_id");
    if (itemId && itemId.length >= 10) keys.push("a:" + itemId);
  } catch (e) {}
  return keys;
}

function extractPrimaryDouyinKey(url) {
  const keys = extractDouyinUrlKeys(url);
  const vidKey = keys.find((k) => k.startsWith("v:"));
  if (vidKey) return vidKey;
  const aidKey = keys.find((k) => k.startsWith("a:"));
  if (aidKey) return aidKey;
  return keys[0] || "";
}

// 抖音按标签页隔离的目录索引与活跃视频状态（防止预加载前后视频污染或错配音轨）
const douyinTabState = new Map();
function getDouyinTabState(tabId) {
  let st = douyinTabState.get(tabId);
  if (!st) {
    st = {
      activeAwemeId: "",
      byAwemeId: new Map(),
      pathToInfo: new Map(),
      httpMetaByKey: new Map()
    };
    douyinTabState.set(tabId, st);
  }
  return st;
}

// 在 onBeforeSendHeaders 阶段暂存真实请求头，待 onHeadersReceived 确认 MIME/状态码/体积后一并消费
const reqHeadersCache = new Map();
function stashRequestHeaders(requestId, requestHeaders) {
  if (!requestId || !requestHeaders || !requestHeaders.length) return;
  if (reqHeadersCache.size > 600) {
    const firstKey = reqHeadersCache.keys().next().value;
    if (firstKey !== undefined) reqHeadersCache.delete(firstKey);
  }
  reqHeadersCache.set(requestId, requestHeaders);
}
function popRequestHeaders(requestId) {
  if (!requestId) return null;
  const h = reqHeadersCache.get(requestId) || null;
  reqHeadersCache.delete(requestId);
  return h;
}

/**
 * 判断是否为 B站 等 DASH 音画分离完整轨道流（绝非 CSS/JS/图片等静态资源）
 */
function isBiliDashUrl(url) {
  if (!url || typeof url !== "string") return false;
  const clean = url.split("#")[0];
  const pathPart = clean.split("?")[0];
  if (NON_MEDIA_EXT_REGEX.test(pathPart)) return false;
  return /(?:(?:bilivideo\.(?:com|cn)|mountaintoys\.cn|szbdyd\.com|hdslb\.com|akamaized\.net).*?(?:\.(?:m4s|mp4|flv)(?:\?|#|$)|\/upgcxcode\/|\bgen=playurlv3\b)|\/upgcxcode\/\d+\/\d+\/\d+.*?\.(?:m4s|mp4|flv)|\b\d{6,14}(?:_[a-z0-9]+)?(?:-\d+)?-\d{2,6}\.m4s(?:\?|#|$))/i.test(clean);
}

function isBiliPreviewUrl(url) {
  if (!url) return false;
  const clean = String(url).split("#")[0].split("?")[0];
  return /_qe\d+(?:-\d+)?-\d+\.m4s$/i.test(clean) || /\/(?:bvc_preview|cm_preview)\b/i.test(clean);
}

function extractBiliPageKey(pageUrl) {
  if (!pageUrl) return "";
  try {
    const u = new URL(pageUrl);
    if (!/bilibili\.com$/i.test(u.hostname) && !/\.bilibili\.com$/i.test(u.hostname)) return "";
    const bv = (u.pathname || "").match(/\/video\/(BV[a-zA-Z0-9]+)/i);
    if (bv) {
      const p = u.searchParams.get("p") || "1";
      return `bv:${bv[1]}:${p}`;
    }
    const ep = (u.pathname || "").match(/\/bangumi\/play\/((?:ep|ss)\d+)/i);
    if (ep) return `pgc:${ep[1]}`;
  } catch (e) {}
  return "";
}

/**
 * 精确判断是否为碎片切片
 */
function isFragmentUrl(url) {
  if (!url) return true;
  const clean = String(url).split('#')[0];
  if (PLAYLIST_EXT_REGEX.test(clean)) return false; // 清单优先放行
  if (isBiliDashUrl(clean)) return false; // B站音视频独立轨为完整媒体文件，放行！
  if (/(^|\/)(init\.mp4|init\.m4s)$/i.test(clean.split('?')[0])) return true;
  if (/(^|\/)(segment|chunk|frag|seg|part)[-_.]?\d+\.(ts|m4s|mp4|m4v)/i.test(clean)) return true;
  if (/\/stream\/segment\//i.test(clean)) return true;
  if (isDouyinVodUrl(clean)) return false; // 抖音音视频分离/直链完整媒体轨放行！
  if (SEGMENT_EXT_REGEX.test(clean)) return true;
  return false;
}

// B站 DASH 音视频双流配对缓存池 & 当前标签页主视频 cid 隔离池
const biliStreamsMap = new Map();
const biliTabState = new Map(); // tabId -> { activeCid, activeBvid, pageKey, authoritative, updatedAt }
const biliResolveInflight = new Map(); // tabId:pageKey -> timestamp

function getBiliTabState(tabId) {
  return tabId >= 0 ? (biliTabState.get(tabId) || null) : null;
}

function setBiliTabActiveCid(tabId, cid, pageUrl = "", bvid = "", authoritative = false) {
  if (!(tabId >= 0) || !cid) return;
  const pageKey = extractBiliPageKey(pageUrl);
  const prev = biliTabState.get(tabId);
  if (prev && prev.authoritative && !authoritative && prev.pageKey === pageKey) {
    return;
  }
  biliTabState.set(tabId, {
    activeCid: String(cid),
    activeBvid: String(bvid || ""),
    pageKey,
    authoritative: Boolean(authoritative),
    updatedAt: Date.now()
  });
  if (authoritative) {
    for (const [k, v] of biliStreamsMap.entries()) {
      if (v && v.tabId === tabId && String(v.cid) !== String(cid)) {
        biliStreamsMap.delete(k);
      }
    }
  }
}

function rankBiliCdnUrlsBg(urls) {
  const uniq = Array.from(new Set((urls || []).filter((u) => typeof u === "string" && u.trim()).map((u) => u.trim())));
  const tier = (u) => {
    const low = u.toLowerCase();
    const isPcdn = /mcdn|mountaintoys\.cn|szbdyd\.com|:\d{4,5}\//.test(low);
    const isUpos = (/upos-|bilivideo\.com/.test(low)) && !isPcdn;
    return isUpos ? 0 : (isPcdn ? 2 : 1);
  };
  return uniq.sort((a, b) => tier(a) - tier(b));
}

async function resolveActiveBiliTabMedia(tabId, pageUrl, force = false) {
  if (!(tabId >= 0) || !pageUrl || !/bilibili\.com/i.test(pageUrl)) return;
  const pageKey = extractBiliPageKey(pageUrl);
  if (!pageKey) return;
  const curSt = getBiliTabState(tabId);
  const inflightKey = `${tabId}:${pageKey}`;
  const lastTry = biliResolveInflight.get(inflightKey) || 0;
  if (!force && curSt && curSt.authoritative && curSt.pageKey === pageKey && Date.now() - curSt.updatedAt < 15000) return;
  if (Date.now() - lastTry < (force ? 600 : 3500)) return;
  biliResolveInflight.set(inflightKey, Date.now());

  try {
    let cid = "";
    let bvid = "";
    let title = "";
    let duration = 0;
    let isPgc = false;
    let epId = 0;
    let resolvedDash = null;

    // 1. 优先在 B站当前标签页 MAIN world 内查询（自动携带页面 Referer、Origin 与完整 Cookie，避免 Service Worker 触发 -352/412）
    if (chrome.scripting && typeof chrome.scripting.executeScript === "function") {
      try {
        const execRes = await chrome.scripting.executeScript({
          target: { tabId },
          world: "MAIN",
          args: [pageUrl, pageKey],
          func: async (targetUrl, pk) => {
            try {
              let rCid = "";
              let rBvid = "";
              let rTitle = "";
              let rDur = 0;
              let rPgc = false;
              let rEpId = 0;
              let rDash = null;

              if (pk.startsWith("bv:")) {
                const parts = pk.split(":");
                rBvid = parts[1] || "";
                const pNum = Math.max(1, parseInt(parts[2] || "1", 10) || 1);
                const st = window.__INITIAL_STATE__;
                if (st && typeof st === "object") {
                  const stBv = String(st.bvid || (st.videoData && st.videoData.bvid) || "").trim();
                  if (stBv && stBv.toLowerCase() === rBvid.toLowerCase()) {
                    rTitle = (st.videoData && st.videoData.title) || "";
                    const pages = st.videoData && Array.isArray(st.videoData.pages) ? st.videoData.pages : [];
                    if (pages.length >= pNum && pages[pNum - 1] && pages[pNum - 1].cid) {
                      rCid = String(pages[pNum - 1].cid);
                      rDur = Number(pages[pNum - 1].duration) || Number(st.videoData.duration) || 0;
                      if (pages.length > 1 && pages[pNum - 1].part) rTitle = `${rTitle} - P${pNum} ${pages[pNum - 1].part}`;
                    } else if (st.videoData && st.videoData.cid) {
                      rCid = String(st.videoData.cid);
                      rDur = Number(st.videoData.duration) || 0;
                    }
                  }
                }
                if (!rCid) {
                  const vr = await fetch(`https://api.bilibili.com/x/web-interface/view?bvid=${encodeURIComponent(rBvid)}`, { credentials: "include" });
                  if (vr.ok) {
                    const vj = await vr.json();
                    if (vj && vj.code === 0 && vj.data) {
                      rTitle = vj.data.title || rTitle;
                      rCid = String(vj.data.cid || "");
                      rDur = Number(vj.data.duration) || 0;
                      const pages = Array.isArray(vj.data.pages) ? vj.data.pages : [];
                      if (pages.length >= pNum && pages[pNum - 1] && pages[pNum - 1].cid) {
                        rCid = String(pages[pNum - 1].cid);
                        rDur = Number(pages[pNum - 1].duration) || rDur;
                        if (pages.length > 1 && pages[pNum - 1].part) rTitle = `${rTitle} - P${pNum} ${pages[pNum - 1].part}`;
                      }
                    }
                  }
                }
                const pi = window.__playinfo__;
                const piData = pi && (pi.data || pi.result || pi);
                if (piData && piData.dash && Array.isArray(piData.dash.video) && piData.dash.video.length > 0) {
                  const firstVUrl = String(piData.dash.video[0].baseUrl || piData.dash.video[0].base_url || "");
                  if (!rCid || firstVUrl.includes(`/${rCid}/`) || firstVUrl.includes(`${rCid}-`)) {
                    rDash = piData.dash;
                  }
                }
                if (!rDash && rCid) {
                  const pr = await fetch(`https://api.bilibili.com/x/player/playurl?bvid=${encodeURIComponent(rBvid)}&cid=${rCid}&qn=80&fnval=4048&fnver=0&fourk=1&try_look=1`, { credentials: "include" });
                  if (pr.ok) {
                    const pj = await pr.json();
                    if (pj && pj.code === 0 && pj.data && pj.data.dash) rDash = pj.data.dash;
                  }
                }
              } else if (pk.startsWith("pgc:")) {
                rPgc = true;
                const epTag = pk.slice(4);
                const qParam = epTag.startsWith("ep") ? `ep_id=${epTag.slice(2)}` : `season_id=${epTag.slice(2)}`;
                const sr = await fetch(`https://api.bilibili.com/pgc/view/web/season?${qParam}`, { credentials: "include" });
                if (sr.ok) {
                  const sj = await sr.json();
                  const eps = (sj && sj.code === 0 && sj.result && Array.isArray(sj.result.episodes)) ? sj.result.episodes : [];
                  if (eps.length) {
                    const targetEp = epTag.startsWith("ep") ? (eps.find((e) => String(e.id) === epTag.slice(2)) || eps[0]) : eps[0];
                    rCid = String(targetEp.cid || "");
                    rBvid = String(targetEp.bvid || "");
                    rEpId = Number(targetEp.id || 0);
                    rTitle = targetEp.share_copy || targetEp.long_title || sj.result.season_title || "";
                    const rawDur = Number(targetEp.duration || 0);
                    rDur = rawDur > 10000 ? Math.round(rawDur / 1000) : Math.round(rawDur);
                    if (rEpId && rCid) {
                      const pr = await fetch(`https://api.bilibili.com/pgc/player/web/playurl?ep_id=${rEpId}&cid=${rCid}&qn=80&fnval=4048&fourk=1&try_look=1`, { credentials: "include" });
                      if (pr.ok) {
                        const pj = await pr.json();
                        if (pj && pj.code === 0 && pj.result && pj.result.dash) rDash = pj.result.dash;
                      }
                    }
                  }
                }
              }
              return { cid: rCid, bvid: rBvid, title: rTitle || document.title || "", duration: rDur, isPgc: rPgc, epId: rEpId, dash: rDash };
            } catch (e) {
              return null;
            }
          }
        });
        const pageRes = execRes && execRes[0] ? execRes[0].result : null;
        if (pageRes && pageRes.cid) {
          cid = pageRes.cid;
          bvid = pageRes.bvid || "";
          title = pageRes.title || "";
          duration = pageRes.duration || 0;
          isPgc = Boolean(pageRes.isPgc);
          epId = pageRes.epId || 0;
          resolvedDash = pageRes.dash || null;
        }
      } catch (e) {}
    }

    // 2. 兜底回退到 Service Worker 直接拉取
    if (!cid || !resolvedDash) {
      if (pageKey.startsWith("bv:") && !cid) {
        const parts = pageKey.split(":");
        bvid = parts[1] || "";
        const pNum = Math.max(1, parseInt(parts[2] || "1", 10) || 1);
        const vRes = await fetch(`https://api.bilibili.com/x/web-interface/view?bvid=${encodeURIComponent(bvid)}`, {
          credentials: "include"
        });
        if (!vRes.ok) return;
        const vJson = await vRes.json();
        if (!vJson || vJson.code !== 0 || !vJson.data) return;
        const vData = vJson.data;
        title = vData.title || "";
        cid = String(vData.cid || "");
        duration = Number(vData.duration) || 0;
        const pages = Array.isArray(vData.pages) ? vData.pages : [];
        if (pages.length >= pNum && pages[pNum - 1]) {
          const pInfo = pages[pNum - 1];
          if (pInfo.cid) cid = String(pInfo.cid);
          if (pInfo.duration) duration = Number(pInfo.duration) || duration;
          if (pages.length > 1 && pInfo.part) title = `${title} - P${pNum} ${pInfo.part}`;
        }
      } else if (pageKey.startsWith("pgc:") && !cid) {
        isPgc = true;
        const epTag = pageKey.slice(4);
        const qParam = epTag.startsWith("ep") ? `ep_id=${epTag.slice(2)}` : `season_id=${epTag.slice(2)}`;
        const sRes = await fetch(`https://api.bilibili.com/pgc/view/web/season?${qParam}`, { credentials: "include" });
        if (!sRes.ok) return;
        const sJson = await sRes.json();
        const eps = (sJson && sJson.code === 0 && sJson.result && Array.isArray(sJson.result.episodes)) ? sJson.result.episodes : [];
        if (!eps.length) return;
        const targetEp = epTag.startsWith("ep")
          ? (eps.find((e) => String(e.id) === epTag.slice(2)) || eps[0])
          : eps[0];
        cid = String(targetEp.cid || "");
        bvid = String(targetEp.bvid || "");
        epId = Number(targetEp.id || 0);
        title = targetEp.share_copy || targetEp.long_title || sJson.result.season_title || "";
        const rawDur = Number(targetEp.duration || 0);
        duration = rawDur > 10000 ? Math.round(rawDur / 1000) : Math.round(rawDur);
      }

      if (!cid) return;
      if (!resolvedDash) {
        const playUrlEp = isPgc && epId
          ? `https://api.bilibili.com/pgc/player/web/playurl?ep_id=${epId}&cid=${cid}&qn=80&fnval=4048&fourk=1&try_look=1`
          : `https://api.bilibili.com/x/player/playurl?bvid=${encodeURIComponent(bvid)}&cid=${cid}&qn=80&fnval=4048&fnver=0&fourk=1&try_look=1`;
        const pRes = await fetch(playUrlEp, { credentials: "include" });
        if (!pRes.ok) return;
        const pJson = await pRes.json();
        if (!pJson || pJson.code !== 0) return;
        const rawData = isPgc ? pJson.result : pJson.data;
        resolvedDash = rawData && rawData.dash;
      }
    }

    if (!cid) return;
    setBiliTabActiveCid(tabId, cid, pageUrl, bvid, true);
    const dash = resolvedDash;
    if (dash && Array.isArray(dash.video) && dash.video.length > 0) {
      const pickBestV = (arr) => arr.reduce((prev, curr) => {
        const pid = prev.id || 0;
        const qid = curr.id || 0;
        if (qid !== pid) return qid > pid ? curr : prev;
        const pCodec = prev.codecid === 7 ? 2 : (prev.codecid === 12 ? 1 : 0);
        const cCodec = curr.codecid === 7 ? 2 : (curr.codecid === 12 ? 1 : 0);
        if (cCodec !== pCodec) return cCodec > pCodec ? curr : prev;
        return (curr.bandwidth || 0) > (prev.bandwidth || 0) ? curr : prev;
      }, arr[0]);
      const bestV = pickBestV(dash.video);
      const avcVideos = dash.video.filter((v) => v && (v.codecid === 7 || /avc1/i.test(String(v.codecs || ""))));
      const bestAvcV = avcVideos.length > 0 ? pickBestV(avcVideos) : null;
      const audios = Array.isArray(dash.audio) ? dash.audio : [];
      const bestA = audios.length > 0 ? audios.reduce((prev, curr) => ((curr.id || 0) > (prev.id || 0) ? curr : prev), audios[0]) : null;
      const getUrls = (obj) => obj ? rankBiliCdnUrlsBg([
        obj.baseUrl, obj.base_url,
        ...(Array.isArray(obj.backupUrl) ? obj.backupUrl : []),
        ...(Array.isArray(obj.backup_url) ? obj.backup_url : [])
      ]) : [];
      const vList = getUrls(bestV);
      const previewVList = bestAvcV ? getUrls(bestAvcV) : vList;
      const aList = getUrls(bestA);
      if (vList.length) {
        await captureMediaRequest({
          url: vList[0],
          audioUrl: aList[0] || "",
          videoUrlList: vList.slice(0, 12),
          previewUrlList: previewVList.slice(0, 8),
          audioUrlList: aList.slice(0, 10),
          pageTitle: title || "",
          titleMatched: Boolean(title),
          pageUrl,
          mediaType: "bili_dash",
          cid,
          bvid,
          authoritative: true,
          isActivePlay: true,
          duration: duration || Math.round(Number(dash.duration) || 0),
          resolution: (bestV.width && bestV.height) ? `${bestV.width}x${bestV.height}` : getBiliQualityLabel(bestV.id || 80),
          tabId,
          frameId: 0,
          requestHeaders: [],
          deepHeaders: { referer: pageUrl, userAgent: navigator.userAgent, cookie: "" }
        }, null);
      }
    }
  } catch (e) {}
}

function parseBiliM4s(url) {
  if (!url) return null;
  const clean = String(url).split('?')[0];
  if (NON_MEDIA_EXT_REGEX.test(clean)) return null;
  if (!isBiliDashUrl(url)) return null;
  if (!/\.m4s$/i.test(clean) && !/\/upgcxcode\//i.test(clean) && !/\bgen=playurlv3\b/i.test(url)) {
    return null;
  }

  let cid = '';
  let part = '1';
  let streamId = 0;

  // 1. 匹配 123456789_nb3-1-30080.m4s 或 123456789-1-30080.m4s 或 123456789-30080.m4s
  const m1 = clean.match(/(\d{6,14})(?:_[a-z0-9]+)?(?:-(\d+))?-(\d{2,6})\.m4s$/i);
  if (m1) {
    cid = m1[1];
    part = m1[2] || '1';
    streamId = parseInt(m1[3], 10);
  } else {
    // 2. 匹配路径中包含 cid: /upgcxcode/xx/xx/123456789/...
    const m2 = clean.match(/\/upgcxcode\/\d+\/\d+\/(\d{6,14})\/.*?(?:-(\d{2,6}))?\.m4s$/i);
    if (m2) {
      cid = m2[1];
      streamId = parseInt(m2[2] || '0', 10);
    } else if (/\.m4s$/i.test(clean)) {
      const mCid = clean.match(/\/(\d{6,14})[^\/]*\.m4s$/i);
      const mStream = clean.match(/[-_](\d{2,6})\.m4s$/i);
      if (mCid) cid = mCid[1];
      if (mStream) streamId = parseInt(mStream[1], 10);
    }
  }

  // 3. 兜底提取（仅限明确的 .m4s / upgcxcode 资源）
  if (!cid && /\.m4s$/i.test(clean)) {
    const mBili = clean.match(/\/([a-zA-Z0-9_\-]+)\.m4s$/i);
    if (mBili) {
      cid = mBili[1].split('-')[0] || 'bili_stream';
      const mStream = mBili[1].match(/(\d{2,6})$/);
      if (mStream) streamId = parseInt(mStream[1], 10);
    }
  }

  if (!cid) return null;

  const isAudio = (streamId >= 30200 && streamId <= 30299) || /audio/i.test(clean) || /audio/i.test(url);
  return { cid, part, streamId, isAudio };
}

function getBiliQualityLabel(streamId) {
  const qMap = {
    127: "8K 超清",
    126: "杜比视界",
    125: "HDR 真彩",
    120: "4K 超清",
    116: "1080P60",
    112: "1080P+",
    100066: "4K 超清",
    100065: "1080P+",
    100064: "1080P 高清",
    100063: "720P",
    100062: "480P",
    100052: "4K 超清",
    100051: "1080P+",
    100050: "1080P 高清",
    100049: "1080P 高清",
    100048: "720P",
    100047: "480P",
    100046: "360P",
    100029: "4K 超清",
    100028: "4K 超清",
    100027: "1080P60",
    100026: "1080P 高码率",
    100025: "720P60",
    100024: "720P60",
    100023: "720P",
    100022: "480P",
    30127: "8K 超清",
    30126: "杜比视界",
    30125: "HDR 真彩",
    30120: "4K 超清",
    30116: "1080P60",
    30112: "1080P+",
    30080: "1080P 高清",
    30077: "1080P",
    30064: "720P",
    30032: "480P",
    30016: "360P",
    80: "1080P 高清",
    74: "720P60",
    64: "720P",
    32: "480P",
    16: "360P"
  };
  return qMap[streamId] || (streamId >= 100026 || (streamId >= 80 && streamId < 1000) || streamId >= 30077 ? "1080P" : "720P");
}

function shouldBypassProxy(url) {
  if (!url) return false;
  const u = String(url).toLowerCase();
  return /(bilivideo\.(com|cn)|bilibili\.com|hdslb\.com|b23\.tv|mountaintoys\.cn|szbdyd\.com|\/upgcxcode\/|douyinvod\.com|douyin\.com|snssdk\.com|iesdouyin\.com|kwaicdn\.com|kwai\.net|kuaishou\.com|xhscdn\.com|xiaohongshu\.com|weibo\.com|qq\.com|iqiyi\.com|youku\.com)/i.test(u);
}

// 常见广告切片流与推广联盟正则识别
const AD_URL_REGEX = /((\/|\b)(ad|ads|adv|advert|union|guanggao|tyad|googleads|doubleclick|popads|vpaid|preroll|midroll|postroll|alicdn.*\/ad\/|gdt.*\/ad\/|jads\.co|juicyads|91selfie|xo4ivo|1rrl4h|l5ass3|exosrv|exoclick)(\/|\.|\?|$))|(\b(adjump|ad_video|video_ad|unionad)\b)/i;

// 黑名单过滤（过滤广告、统计追踪；避免把 stat 子串误杀抖音/B站 CDN 参数）
const BLACKLIST_REGEX = /(google-analytics|cnzz\.com|\/stat\/|\bstat\.|beacon|doubleclick|clarity\.ms|hm\.baidu\.com|sentry\.io|segment\.ts\?)/i;

async function ensureMainWorldInjectScript() {
  if (!chrome.scripting || typeof chrome.scripting.registerContentScripts !== "function") return;
  try {
    const existing = await chrome.scripting.getRegisteredContentScripts({ ids: ["starstream_main_inject"] });
    if (existing && existing.length > 0) return;
    await chrome.scripting.registerContentScripts([
      {
        id: "starstream_main_inject",
        matches: ["*://*/*"],
        js: ["inject.js"],
        runAt: "document_start",
        world: "MAIN",
        allFrames: true
      }
    ]);
  } catch (e) {}
}

let bgSitePrefs = [];
let bgSiteRules = {};
try {
  chrome.storage.local.get(["sitePreferences", "siteRules"], (res) => {
    if (res && Array.isArray(res.sitePreferences)) bgSitePrefs = res.sitePreferences;
    if (res && res.siteRules && typeof res.siteRules === "object") bgSiteRules = res.siteRules;
  });
} catch (e) {}

function bgExtractDomain(u) {
  try {
    const h = new URL(String(u).includes("://") ? u : `https://${u}`).hostname.toLowerCase();
    return h.startsWith("www.") && h.length > 4 ? h.slice(4) : h;
  } catch (e) {
    return "";
  }
}

function bgDomainMatches(pageDom, prefDom) {
  if (!pageDom || !prefDom) return false;
  const p = String(prefDom).toLowerCase().replace(/^www\./, "");
  if (pageDom === p || pageDom.endsWith("." + p)) return true;
  const pa = pageDom.split(".");
  const pb = p.split(".");
  return pa.length >= 2 && pb.length >= 2 && pa.slice(-2).join(".") === pb.slice(-2).join(".");
}

function isExcludedByBgPrefs(pageUrl, streamUrl, title) {
  const dom = bgExtractDomain(pageUrl || streamUrl);
  if (!dom || !Array.isArray(bgSitePrefs) || bgSitePrefs.length === 0) return false;
  const lowS = String(streamUrl || "").toLowerCase();
  const cleanS = lowS.split("?")[0];
  const lowT = String(title || "").toLowerCase().trim();
  for (const p of bgSitePrefs) {
    if ((p.pref_mode || "prefer") !== "exclude") continue;
    if (!bgDomainMatches(dom, p.domain || "")) continue;
    const pv = String(p.video_url || "").trim().toLowerCase();
    if (pv) {
      const pvBase = pv.split("?")[0];
      if (cleanS === pvBase || (pvBase.length >= 12 && lowS.includes(pvBase))) return true;
    }
    const vloc = String(p.video_locator || "").trim().toLowerCase();
    if (vloc.startsWith("path:") && lowS.includes(vloc.slice(5))) return true;
    const vpre = String(p.video_path_prefix || "").trim().toLowerCase();
    if (vpre.length >= 4 && lowS.includes(vpre)) return true;
    const pt = String(p.title || "").trim().toLowerCase();
    if (pt.length >= 2 && lowT && lowT.includes(pt)) return true;
  }
  return false;
}

function hasActiveDomainPrefs(pageUrl) {
  const dom = bgExtractDomain(pageUrl);
  if (!dom || !Array.isArray(bgSitePrefs)) return false;
  return bgSitePrefs.some((p) => (p.pref_mode || "prefer") !== "exclude" && bgDomainMatches(dom, p.domain || ""));
}

ensureMainWorldInjectScript();

// 初始化存储
chrome.runtime.onInstalled.addListener(() => {
  let bgSitePrefs = [];
let bgSiteRules = {};
try {
  chrome.storage.local.get(["sitePreferences", "siteRules"], (res) => {
    if (res && Array.isArray(res.sitePreferences)) bgSitePrefs = res.sitePreferences;
    if (res && res.siteRules && typeof res.siteRules === "object") bgSiteRules = res.siteRules;
  });
} catch (e) {}

function bgExtractDomain(u) {
  try {
    const h = new URL(String(u).includes("://") ? u : `https://${u}`).hostname.toLowerCase();
    return h.startsWith("www.") && h.length > 4 ? h.slice(4) : h;
  } catch (e) {
    return "";
  }
}

function bgDomainMatches(pageDom, prefDom) {
  if (!pageDom || !prefDom) return false;
  const p = String(prefDom).toLowerCase().replace(/^www\./, "");
  if (pageDom === p || pageDom.endsWith("." + p)) return true;
  const pa = pageDom.split(".");
  const pb = p.split(".");
  return pa.length >= 2 && pb.length >= 2 && pa.slice(-2).join(".") === pb.slice(-2).join(".");
}

function isExcludedByBgPrefs(pageUrl, streamUrl, title) {
  const dom = bgExtractDomain(pageUrl || streamUrl);
  if (!dom || !Array.isArray(bgSitePrefs) || bgSitePrefs.length === 0) return false;
  const lowS = String(streamUrl || "").toLowerCase();
  const cleanS = lowS.split("?")[0];
  const lowT = String(title || "").toLowerCase().trim();
  for (const p of bgSitePrefs) {
    if ((p.pref_mode || "prefer") !== "exclude") continue;
    if (!bgDomainMatches(dom, p.domain || "")) continue;
    const pv = String(p.video_url || "").trim().toLowerCase();
    if (pv) {
      const pvBase = pv.split("?")[0];
      if (cleanS === pvBase || (pvBase.length >= 12 && lowS.includes(pvBase))) return true;
    }
    const vloc = String(p.video_locator || "").trim().toLowerCase();
    if (vloc.startsWith("path:") && lowS.includes(vloc.slice(5))) return true;
    const vpre = String(p.video_path_prefix || "").trim().toLowerCase();
    if (vpre.length >= 4 && lowS.includes(vpre)) return true;
    const pt = String(p.title || "").trim().toLowerCase();
    if (pt.length >= 2 && lowT && lowT.includes(pt)) return true;
  }
  return false;
}

function hasActiveDomainPrefs(pageUrl) {
  const dom = bgExtractDomain(pageUrl);
  if (!dom || !Array.isArray(bgSitePrefs)) return false;
  return bgSitePrefs.some((p) => (p.pref_mode || "prefer") !== "exclude" && bgDomainMatches(dom, p.domain || ""));
}

ensureMainWorldInjectScript();
  chrome.storage.local.get(["mediaList", "settings"], (res) => {
    if (!res.mediaList) {
      chrome.storage.local.set({ mediaList: [] });
    }
    if (!res.settings) {
      chrome.storage.local.set({
        settings: {
          serverPort: 18910,
          autoPush: false,
          minSizeKB: 0,
          customRegex: "",
          filterFragments: true,
          onlyLiveTabs: true
        }
      });
    }
  });
  purgeClosedTabsMedia();
});

// 浏览器启动时立即清理已关闭网页的残留爬取记录
chrome.runtime.onStartup.addListener(() => {
  let bgSitePrefs = [];
let bgSiteRules = {};
try {
  chrome.storage.local.get(["sitePreferences", "siteRules"], (res) => {
    if (res && Array.isArray(res.sitePreferences)) bgSitePrefs = res.sitePreferences;
    if (res && res.siteRules && typeof res.siteRules === "object") bgSiteRules = res.siteRules;
  });
} catch (e) {}

function bgExtractDomain(u) {
  try {
    const h = new URL(String(u).includes("://") ? u : `https://${u}`).hostname.toLowerCase();
    return h.startsWith("www.") && h.length > 4 ? h.slice(4) : h;
  } catch (e) {
    return "";
  }
}

function bgDomainMatches(pageDom, prefDom) {
  if (!pageDom || !prefDom) return false;
  const p = String(prefDom).toLowerCase().replace(/^www\./, "");
  if (pageDom === p || pageDom.endsWith("." + p)) return true;
  const pa = pageDom.split(".");
  const pb = p.split(".");
  return pa.length >= 2 && pb.length >= 2 && pa.slice(-2).join(".") === pb.slice(-2).join(".");
}

function isExcludedByBgPrefs(pageUrl, streamUrl, title) {
  const dom = bgExtractDomain(pageUrl || streamUrl);
  if (!dom || !Array.isArray(bgSitePrefs) || bgSitePrefs.length === 0) return false;
  const lowS = String(streamUrl || "").toLowerCase();
  const cleanS = lowS.split("?")[0];
  const lowT = String(title || "").toLowerCase().trim();
  for (const p of bgSitePrefs) {
    if ((p.pref_mode || "prefer") !== "exclude") continue;
    if (!bgDomainMatches(dom, p.domain || "")) continue;
    const pv = String(p.video_url || "").trim().toLowerCase();
    if (pv) {
      const pvBase = pv.split("?")[0];
      if (cleanS === pvBase || (pvBase.length >= 12 && lowS.includes(pvBase))) return true;
    }
    const vloc = String(p.video_locator || "").trim().toLowerCase();
    if (vloc.startsWith("path:") && lowS.includes(vloc.slice(5))) return true;
    const vpre = String(p.video_path_prefix || "").trim().toLowerCase();
    if (vpre.length >= 4 && lowS.includes(vpre)) return true;
    const pt = String(p.title || "").trim().toLowerCase();
    if (pt.length >= 2 && lowT && lowT.includes(pt)) return true;
  }
  return false;
}

function hasActiveDomainPrefs(pageUrl) {
  const dom = bgExtractDomain(pageUrl);
  if (!dom || !Array.isArray(bgSitePrefs)) return false;
  return bgSitePrefs.some((p) => (p.pref_mode || "prefer") !== "exclude" && bgDomainMatches(dom, p.domain || ""));
}

ensureMainWorldInjectScript();
  purgeClosedTabsMedia();
});

// 串行队列保证存储读写原子性
let storageQueue = Promise.resolve();

// 1. 监听请求发起 (仅缓存 Referer/UA/Cookie 请求头；绝不在响应到达前盲目入库，对齐猫抓高精准度)
chrome.webRequest.onBeforeSendHeaders.addListener(
  (details) => {
    const url = details.url;
    if (details.tabId === undefined || details.tabId === null || details.tabId < 0) return;
    if (details.type === "stylesheet" || details.type === "font" || details.type === "image" || details.type === "csp_report" || details.type === "ping") return;
    if (BLACKLIST_REGEX.test(url)) return;
    if (isFragmentUrl(url)) return;
    stashRequestHeaders(details.requestId, details.requestHeaders || []);
  },
  { urls: ["*://*/*"] },
  ["requestHeaders", "extraHeaders"]
);

// 2. 监听响应头部 (仅在确认状态码 2xx + 真实 MIME Type / 体积 / 媒体特征后入库，彻底杜绝 HTML/JSON/图标误抓)
chrome.webRequest.onHeadersReceived.addListener(
  (details) => {
    const url = details.url;
    const cachedReqHeaders = popRequestHeaders(details.requestId);
    const hasValidTab = details.tabId !== undefined && details.tabId !== null && details.tabId >= 0;
    const isWorkerDouyin = !hasValidTab && isDouyinVodUrl(url) && /douyin|iesdouyin/i.test(String(details.initiator || ""));
    if (!hasValidTab && !isWorkerDouyin) return;

    // 监测目标站点访问异常与风控人机验证状态 (仅监测主/子页面导航的 HTTP 412 或明确的 sec.bilibili.com 验证页，避免后台 XHR/媒体请求误报)
    const isChallengePage = Boolean(details.url && details.url.includes("sec.bilibili.com"));
    const isPageNav = details.type === "main_frame" || details.type === "sub_frame";
    if ((details.statusCode === 412 && isPageNav) || isChallengePage) {
      let host = "";
      try { host = new URL(details.url).hostname.toLowerCase(); } catch (e) {}
      const rootDom = getRootDomainSW(host || "bilibili.com");
      const nowMs = Date.now();
      const cooldownUntil = dismissedAbnormalDomains.get(rootDom) || dismissedAbnormalDomains.get(host) || 0;
      if (nowMs >= cooldownUntil) {
        const reportForUrl = (pageUrl) => {
          localFetch(
            "/api/browser/abnormal-access/report",
            {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                domain: rootDom || host || "bilibili.com",
                reason: "浏览器检测到访问异常 (HTTP 412 / 目标站点风控安全验证拦截)",
                verification_url: pageUrl || details.url
              })
            },
            2000
          ).catch(() => {});
        };
        if (hasValidTab && !isPageNav && chrome.tabs && chrome.tabs.get) {
          chrome.tabs.get(details.tabId, (tab) => {
            const tabUrl = (!chrome.runtime.lastError && tab && tab.url && /^https?:\/\//i.test(tab.url)) ? tab.url : "";
            reportForUrl(tabUrl || details.url);
          });
        } else {
          reportForUrl(details.url);
        }
      }
    }

    if (details.method === "HEAD" || details.method === "OPTIONS") return;
    if (typeof details.statusCode === "number" && (details.statusCode < 200 || details.statusCode >= 300)) return;
    if (details.type === "stylesheet" || details.type === "font" || details.type === "image" || details.type === "csp_report" || details.type === "ping" || details.type === "script") return;
    if (BLACKLIST_REGEX.test(url) || NOISE_URL_REGEX.test(url)) return;
    if (isFragmentUrl(url)) return; // 严格过滤分片

    let contentType = "";
    let contentLength = 0;
    let contentDisposition = "";

    if (details.responseHeaders) {
      let rangeTotal = 0;
      for (const h of details.responseHeaders) {
        const key = h.name.toLowerCase();
        if (key === "content-type") contentType = h.value.toLowerCase();
        if (key === "content-length") contentLength = parseInt(h.value, 10) || 0;
        if (key === "content-range") {
          const rm = String(h.value).match(/\/(\d+)\s*$/);
          if (rm) rangeTotal = parseInt(rm[1], 10) || 0;
        }
        if (key === "content-disposition") contentDisposition = h.value;
      }
      if (rangeTotal > contentLength) contentLength = rangeTotal;
    }

    // 过滤纯粹微小切片类型 (video/mp2t 为 TS 切片, video/iso.segment 为 DASH 分片；B站/抖音完整分离流若命中需放行)
    if (contentType.includes("mp2t") || (contentType.includes("segment") && !isDouyinVodUrl(url) && !isBiliDashUrl(url))) {
      return;
    }

    const isMasterStream =
      contentType.includes("vnd.apple.mpegurl") ||
      contentType.includes("x-mpegurl") ||
      contentType.includes("mpegurl") ||
      contentType.includes("dash+xml");

    const hasExplicitPlaylistExt = PLAYLIST_EXT_REGEX.test(url);

    // 显式拒绝网页、接口 JSON、JS 脚本、样式、图片、字体（即使 URL 含 manifest/playurl 关键字）
    const isNonMediaMime =
      contentType.includes("text/html") ||
      contentType.includes("application/json") ||
      contentType.includes("javascript") ||
      contentType.includes("text/css") ||
      contentType.startsWith("image/") ||
      contentType.startsWith("font/") ||
      contentType.includes("application/wasm") ||
      (contentType.includes("xml") && !contentType.includes("dash+xml"));

    if (isNonMediaMime && !isMasterStream) {
      return;
    }

    const hasMediaDisposition =
      contentDisposition &&
      /\.(m3u8|mpd|mp4|webm|flv|f4v|mkv|avi|mov|wmv|mp3|m4a|aac|wav|ogg|flac|opus)/i.test(contentDisposition);

    if (NON_MEDIA_EXT_REGEX.test(url) && !isMasterStream && !hasMediaDisposition && !contentType.startsWith("video/") && !contentType.startsWith("audio/")) {
      return;
    }

    const isCompleteMedia =
      (contentType.startsWith("video/") || contentType.startsWith("audio/")) &&
      !isFragmentUrl(url);

    // 过滤非清单的预览图/UI动效/特效素材/超小视频碎片 (< 450KB 特效/预览MP4，B站/抖音/YouTube 有效分离流与 Range 分片放行)
    const isTinyNonPlaylist =
      contentLength > 0 &&
      !isMasterStream &&
      !hasExplicitPlaylistExt &&
      !isBiliDashUrl(url) &&
      !isDouyinVodUrl(url) &&
      !isYouTubeVodUrl(url) &&
      ((contentType.startsWith("audio/") && contentLength < 36 * 1024) ||
       (!contentType.startsWith("audio/") && contentLength < 450 * 1024));
    if (
      isTinyNonPlaylist ||
      isBiliPreviewUrl(url) ||
      (isDouyinVodUrl(url) && contentLength > 0 && contentLength < (isDouyinAudioUrl(url, contentType) ? 16 * 1024 : 24 * 1024)) ||
      (isYouTubeVodUrl(url) && contentLength > 0 && contentLength < 4 * 1024)
    ) {
      return;
    }

    const isOctetStreamMedia =
      (contentType.includes("octet-stream") || contentType.includes("binary") || !contentType) &&
      (hasExplicitPlaylistExt || MEDIA_EXT_REGEX.test(url) || hasMediaDisposition || isBiliDashUrl(url) || isDouyinVodUrl(url) || SHORT_VIDEO_CDN_REGEX.test(url) || (details.type === "media" && contentLength >= 120 * 1024));

    const isTypeMedia = details.type === "media" && !isFragmentUrl(url) && (contentLength === 0 || contentLength >= 120 * 1024 || isBiliDashUrl(url) || isDouyinVodUrl(url));

    if (
      isMasterStream ||
      isCompleteMedia ||
      isOctetStreamMedia ||
      hasMediaDisposition ||
      isTypeMedia ||
      MEDIA_EXT_REGEX.test(url) ||
      SHORT_VIDEO_CDN_REGEX.test(url)
    ) {
      const enrichedDetails = cachedReqHeaders
        ? { ...details, requestHeaders: cachedReqHeaders }
        : details;
      captureMediaRequest(enrichedDetails, {
        contentType,
        contentLength,
        contentDisposition
      });
    }
  },
  { urls: ["*://*/*"] },
  ["responseHeaders", "extraHeaders"]
);

// 3. 核心嗅探记录处理
function cleanSniffedTitle(title) {
  let s = String(title || "").replace(/[\r\n\t]+/g, " ").replace(/\s+/g, " ").trim();
  s = s.replace(/\s*[-_—|]\s*(?:DPlayer|ckplayer|Artplayer|xgplayer|Aliplayer|网页播放器|H5播放器)\s*$/i, "");
  s = s.replace(/\s*[-_—|]\s*(?:Chinese\s+homemade\s+video|91\s*Porn|91视频|国产自拍).*$/i, "");
  s = s.replace(/\s*[-_—|]\s*(?:在线播放|在线观看|高清在线|免费在线|完整版在线|高清播放).*$/i, "");
  return s.trim();
}

function isGenericSiteTitle(title) {
  const s = (title || "").trim();
  if (!s || /^(video|untitled|index|dplayer|ckplayer|artplayer|xgplayer|aliplayer|player|91porn|chinese homemade video)$/i.test(s) || s.includes("未命名")) return true;
  return /^[^\-—|]{1,12}\s*[-—|]\s*(记录美好生活|首页|推荐|发现|精选|热门)$/.test(s);
}

async function captureMediaRequest(details, respInfo) {
  let url = sanitizeYouTubePlaybackUrl(sanitizeNoWatermarkUrl(details.url));
  if (!url || url.startsWith("blob:") || url.startsWith("data:") || url.startsWith("chrome:")) {
    return;
  }
  if (isFragmentUrl(url) || NOISE_URL_REGEX.test(url) || BLACKLIST_REGEX.test(url)) {
    return;
  }
  // 抖音：随任务附带的候选直链（普通直链排前），供客户端在嗅探链接被 CDN 拒绝时自动切换
  let dyVideoUrlList = Array.isArray(details.videoUrlList) ? details.videoUrlList.filter(Boolean) : [];
  let dyAudioUrlList = Array.isArray(details.audioUrlList) ? details.audioUrlList.filter(Boolean) : [];

  let tabId = details.tabId;
  let pageTitle = cleanSniffedTitle(details.pageTitle || "");
  let titleMatched = Boolean(details.titleMatched);
  let pageUrl = details.pageUrl || "";

  if (tabId === undefined || tabId === null || tabId < 0) {
    try {
      const activeTabs = await chrome.tabs.query({ active: true, currentWindow: true });
      if (activeTabs && activeTabs[0]) {
        tabId = activeTabs[0].id;
        pageTitle = pageTitle || cleanSniffedTitle(activeTabs[0].title || "");
        pageUrl = pageUrl || activeTabs[0].url || "";
      }
    } catch (e) {}
  } else {
    try {
      const tab = await chrome.tabs.get(tabId);
      if (tab) {
        pageTitle = pageTitle || cleanSniffedTitle(tab.title || "");
        pageUrl = pageUrl || tab.url || "";
      }
    } catch (e) {}
  }

  if (isExcludedByBgPrefs(pageUrl, url, pageTitle)) {
    return;
  }

  let titleCandidates = Array.isArray(details.titleCandidates) ? details.titleCandidates.filter(Boolean) : [];
  let prefMatched = Boolean(details.prefMatched);
  if (tabId > 0 && (hasActiveDomainPrefs(pageUrl) || !titleMatched || !pageTitle || isGenericSiteTitle(pageTitle) || titleCandidates.length === 0)) {
    try {
      const titleRes = await new Promise((resolve) => {
        chrome.tabs.sendMessage(tabId, { action: "GET_ACTIVE_VIDEO_TITLE", streamUrl: url }, (res) => {
          if (chrome.runtime.lastError || !res) resolve(null);
          else resolve(res);
        });
      });
      if (titleRes) {
        if (titleRes.prefMatched && titleRes.title) {
          pageTitle = cleanSniffedTitle(titleRes.title) || titleRes.title;
          titleMatched = true;
          prefMatched = true;
          if (Array.isArray(titleRes.candidates) && titleRes.candidates.length > 0) {
            const mergedCands = [...titleRes.candidates];
            titleCandidates.forEach((c) => { if (c && !mergedCands.includes(c)) mergedCands.push(c); });
            titleCandidates = mergedCands.slice(0, 12);
          }
        } else if (titleRes.matchedSpecific && titleRes.title && !isGenericSiteTitle(titleRes.title)) {
          pageTitle = cleanSniffedTitle(titleRes.title) || titleRes.title;
          titleMatched = true;
          if (Array.isArray(titleRes.candidates) && titleRes.candidates.length > 0) {
            const mergedCands = [...titleRes.candidates];
            titleCandidates.forEach((c) => { if (c && !mergedCands.includes(c)) mergedCands.push(c); });
            titleCandidates = mergedCands.slice(0, 12);
          }
        } else {
          if (Array.isArray(titleRes.candidates) && titleRes.candidates.length > 0 && titleCandidates.length === 0) {
            titleCandidates = titleRes.candidates;
          }
          if (titleRes.title && !isGenericSiteTitle(titleRes.title) && (!pageTitle || isGenericSiteTitle(pageTitle))) {
            pageTitle = cleanSniffedTitle(titleRes.title) || titleRes.title;
          }
        }
      }
    } catch (e) {}
  }
  if (pageTitle && !isGenericSiteTitle(pageTitle) && !titleCandidates.includes(pageTitle)) {
    titleCandidates = [pageTitle, ...titleCandidates].slice(0, 12);
  }

  // 提取请求头
  let referer = "";
  let userAgent = "";
  let cookie = "";
  let authorization = "";
  if (details.requestHeaders) {
    for (const h of details.requestHeaders) {
      const key = h.name.toLowerCase();
      if (key === "referer") referer = h.value || "";
      if (key === "user-agent") userAgent = h.value || "";
      if (key === "cookie") cookie = h.value || "";
      if (key === "authorization") authorization = h.value || "";
    }
  }
  if (details.deepHeaders) {
    if (!referer) referer = details.deepHeaders.referer || "";
    if (!userAgent) userAgent = details.deepHeaders.userAgent || "";
    if (!cookie) cookie = details.deepHeaders.cookie || "";
  }

  // 防盗链兜底：若子请求未显式包含 Referer，自动使用当前标签页 URL 作为 Referer！
  if (!referer && pageUrl) {
    referer = pageUrl;
  }

  // 凭证同步机制：若网络监听未捕获到完整 Cookie (如受限于 Chrome 扩展请求头过滤)，主动调用 chrome.cookies 提取完整会话凭证
  if (!cookie && chrome.cookies) {
    try {
      const targetDomain = pageUrl ? new URL(pageUrl).hostname : (url ? new URL(url).hostname : "");
      if (targetDomain) {
        const cks = await chrome.cookies.getAll({ domain: targetDomain });
        if (cks && cks.length > 0) {
          cookie = cks.map(c => `${c.name}=${c.value}`).join("; ");
        }
      }
    } catch (e) {}
  }

  // 抖音目录映射与预加载隔离：非当前播放视频的预加载网络流仅缓存 HTTP 元数据，不直接污染列表
  let dyCatalogItem = null;
  let dyRole = "";
  let resolvedAwemeId = details.awemeId || "";
  let resolvedVid = details.vid || "";
  let resolvedDuration = Number(details.duration) || 0;
  let resolvedResolution = details.resolution || "";
  let resolvedAudioUrl = details.audioUrl || "";
  let resolvedIsActive = Boolean(details.isActivePlay);

  if (tabId >= 0 && (isDouyinVodUrl(url) || isDouyinSiteUrl(pageUrl) || resolvedAwemeId)) {
    const dyState = getDouyinTabState(tabId);
    let dyHit = null;
    for (const k of extractDouyinUrlKeys(url)) {
      const h = dyState.pathToInfo.get(k);
      if (h) { dyHit = h; break; }
    }
    if (dyHit) {
      resolvedAwemeId = resolvedAwemeId || dyHit.awemeId;
      dyRole = dyHit.role || "";
      dyCatalogItem = dyState.byAwemeId.get(resolvedAwemeId) || null;
    } else if (resolvedAwemeId && dyState.byAwemeId.has(resolvedAwemeId)) {
      dyCatalogItem = dyState.byAwemeId.get(resolvedAwemeId);
    }

    if (dyState && resolvedAwemeId) {
      const metaRole = dyRole || (isDouyinAudioUrl(url, respInfo ? respInfo.contentType : "") ? "audio" : "video");
      const metaKey = `${resolvedAwemeId}:${metaRole}`;
      if (respInfo && (respInfo.contentLength || respInfo.contentType || cookie || referer)) {
        dyState.httpMetaByKey.set(metaKey, {
          contentLength: respInfo.contentLength || 0,
          contentType: respInfo.contentType || "",
          referer,
          userAgent,
          cookie
        });
        if (dyState.httpMetaByKey.size > 240) {
          const fk = dyState.httpMetaByKey.keys().next().value;
          dyState.httpMetaByKey.delete(fk);
        }
      } else if (!respInfo) {
        const cachedMeta = dyState.httpMetaByKey.get(metaKey) || dyState.httpMetaByKey.get(`${resolvedAwemeId}:video`);
        const cachedAudMeta = dyState.httpMetaByKey.get(`${resolvedAwemeId}:audio`);
        if (cachedMeta) {
          if (!referer && cachedMeta.referer) referer = cachedMeta.referer;
          if (!userAgent && cachedMeta.userAgent) userAgent = cachedMeta.userAgent;
          if (!cookie && cachedMeta.cookie) cookie = cachedMeta.cookie;
          respInfo = {
            contentType: cachedMeta.contentType || "video/mp4",
            contentLength: (cachedMeta.contentLength || 0) + (cachedAudMeta ? (cachedAudMeta.contentLength || 0) : 0)
          };
        }
      }

      if (resolvedIsActive) {
        dyState.activeAwemeId = resolvedAwemeId;
      } else if (dyState.activeAwemeId && resolvedAwemeId !== dyState.activeAwemeId) {
        // 已确定正在播放另一个视频：预加载的上一条/下一条视频仅保留元数据缓存，不塞入列表
        return;
      } else if (dyState.activeAwemeId && resolvedAwemeId === dyState.activeAwemeId) {
        resolvedIsActive = true;
      }
    } else if (dyState && dyState.activeAwemeId && !resolvedIsActive && !resolvedAwemeId && Boolean(dyState.byAwemeId.get(dyState.activeAwemeId)?.videoUrl)) {
      // 当前标签页已有正在播放的抖音视频且目录已拿到真实直链，未匹配作品的预加载镜像直接忽略
      return;
    } else if (dyState && isDouyinSiteUrl(pageUrl) && !resolvedIsActive && !resolvedAwemeId && respInfo && respInfo.contentLength > 0 && respInfo.contentLength < 64 * 1024) {
      return;
    }

    if (dyCatalogItem) {
      if (dyCatalogItem.title && !isGenericSiteTitle(dyCatalogItem.title)) {
        pageTitle = cleanSniffedTitle(dyCatalogItem.title) || dyCatalogItem.title;
        titleMatched = true;
      }
      if (!resolvedVid && dyCatalogItem.vid) resolvedVid = dyCatalogItem.vid;
      if (!resolvedDuration && dyCatalogItem.duration) resolvedDuration = dyCatalogItem.duration;
      if (!resolvedResolution && dyCatalogItem.resolution) resolvedResolution = dyCatalogItem.resolution;
      if (!resolvedAudioUrl && dyCatalogItem.audioUrl && dyRole !== "audio") {
        resolvedAudioUrl = dyCatalogItem.audioUrl;
      }

      // 页面目录里的普通直链（不绑定浏览器会话）与内容脚本随请求传来的候选合并，按可下载性分级排序
      const catVideos = rankDouyinUrls([
        ...(Array.isArray(dyCatalogItem.allVideoUrls) ? dyCatalogItem.allVideoUrls : []),
        dyCatalogItem.videoUrl || ""
      ]);
      const catAudios = rankDouyinUrls([
        ...(Array.isArray(dyCatalogItem.allAudioUrls) ? dyCatalogItem.allAudioUrls : []),
        dyCatalogItem.audioUrl || ""
      ]);
      dyVideoUrlList = rankDouyinUrls([...dyVideoUrlList, ...catVideos]).slice(0, 12);
      dyAudioUrlList = rankDouyinUrls([...dyAudioUrlList, ...catAudios]).slice(0, 12);

      // 嗅探到的视频地址若是会话签名链（下载器必被 403 拒绝），直接改用目录中的普通直链作为下载地址
      if (dyRole !== "audio" && isSignedDouyinLink(url) && catVideos.length && !isSignedDouyinLink(catVideos[0])) {
        url = catVideos[0];
      }
      // 独立音轨同理
      if (resolvedAudioUrl && isSignedDouyinLink(resolvedAudioUrl) && catAudios.length && !isSignedDouyinLink(catAudios[0])) {
        resolvedAudioUrl = catAudios[0];
      }
    }
  }

  // 针对明确传入的 audioUrl (B站 __playinfo__ / 抖音分离音画双流) 优先处理
  if (resolvedAudioUrl || details.mediaType === 'bili_dash' || details.mediaType === 'dual_dash') {
    const isBili = isBiliDashUrl(url) || /bilibili\.com/i.test(pageUrl || "") || details.mediaType === 'bili_dash';
    const isDy = !isBili && (isDouyinVodUrl(url) || isDouyinSiteUrl(pageUrl) || Boolean(resolvedAwemeId));
    const tagPrefix = isBili ? "【B站音画合一】" : (isDy ? "【抖音音画合一】" : "【音画合一】");
    const defaultName = isBili ? "B站高清视频" : (isDy ? "抖音高清视频" : "高清音画视频");
    const cleanTitle = (details.pageTitle || pageTitle || defaultName).replace(/^【.*?】\s*/, '').trim();
    const biliParsedDirect = isBili ? parseBiliM4s(url) : null;
    const directBiliCid = isBili ? String(details.cid || (biliParsedDirect && biliParsedDirect.cid) || "") : "";
    if (isBili && directBiliCid) {
      const bSt = getBiliTabState(tabId);
      const curPageKey = extractBiliPageKey(details.pageUrl || pageUrl);
      if (details.isActivePlay && details.authoritative) {
        setBiliTabActiveCid(tabId, directBiliCid, details.pageUrl || pageUrl, details.bvid || "", true);
        resolvedIsActive = true;
      } else if (bSt && bSt.authoritative && bSt.activeCid && (!bSt.pageKey || !curPageKey || bSt.pageKey === curPageKey) && bSt.activeCid !== directBiliCid) {
        return;
      } else if (bSt && bSt.activeCid === directBiliCid) {
        resolvedIsActive = true;
      }
    }
    const stableId = isDy && resolvedAwemeId
      ? `dy_${tabId}_${resolvedAwemeId}`
      : (isBili ? (directBiliCid ? `bili_${tabId}_${directBiliCid}` : `bili_dash_${tabId}`) : `dual_${tabId}_${Date.now()}`);
    const compositeItem = {
      id: stableId,
      url: url,
      audioUrl: resolvedAudioUrl || '',
      tabId: tabId,
      pageTitle: `${tagPrefix}${cleanTitle}`,
      titleMatched: titleMatched,
      titleCandidates: titleCandidates,
      pageUrl: details.pageUrl || pageUrl,
      mediaType: isBili ? 'bili_dash' : 'dual_dash',
      referer: referer || (isDy ? 'https://www.douyin.com/' : 'https://www.bilibili.com/'),
      userAgent: userAgent,
      cookie: cookie,
      baseUrl: url.substring(0, url.lastIndexOf('/') + 1),
      contentType: 'video/mp4',
      contentLength: (respInfo && respInfo.contentLength) || 0,
      frameId: details.frameId || 0,
      timestamp: Date.now(),
      activeTimestamp: resolvedIsActive ? Date.now() : 0,
      isActive: resolvedIsActive,
      biliCid: directBiliCid,
      awemeId: resolvedAwemeId,
      vid: resolvedVid,
      douyinKey: extractPrimaryDouyinKey(details.url),
      videoUrlList: isDy ? dyVideoUrlList : (Array.isArray(details.videoUrlList) ? details.videoUrlList.slice(0, 12) : []),
      previewUrlList: Array.isArray(details.previewUrlList) ? details.previewUrlList.slice(0, 8) : [],
      audioUrlList: isDy ? dyAudioUrlList : (Array.isArray(details.audioUrlList) ? details.audioUrlList.slice(0, 12) : []),
      duration: resolvedDuration,
      resolution: resolvedResolution || extractQualityFromUrl(details.url) || (isBili ? '1080P' : ''),
      hasKey: false,
      isAd: false,
      isFeature: true,
      isMaster: true,
      isBiliDash: isBili,
      isDualDash: !isBili
    };
    storageQueue = storageQueue.then(() => insertIntoStorage(compositeItem)).catch(() => {});
    await storageQueue;
    return;
  }

  // 针对 B站 DASH 音画分离完整流进行智能配对（按当前标签页活跃 cid 隔离悬停/推荐预加载，放行 mountaintoys.cn 等 PCDN Range 分段）
  const biliInfo = parseBiliM4s(url);
  if (biliInfo) {
    if (isBiliPreviewUrl(url)) return;
    const { cid, part, streamId, isAudio } = biliInfo;
    const bSt = getBiliTabState(tabId);
    const curPageKey = extractBiliPageKey(pageUrl);
    if (curPageKey && (!bSt || !bSt.authoritative || bSt.pageKey !== curPageKey)) {
      resolveActiveBiliTabMedia(tabId, pageUrl).catch(() => {});
    }
    const activeMapKey = (bSt && bSt.activeCid) ? `${tabId}:${bSt.activeCid}` : '';
    const hasConfirmedActiveStream = Boolean(activeMapKey && biliStreamsMap.get(activeMapKey) && biliStreamsMap.get(activeMapKey).videoUrl);
    if (hasConfirmedActiveStream && bSt && bSt.authoritative && bSt.activeCid && (!bSt.pageKey || !curPageKey || bSt.pageKey === curPageKey) && String(bSt.activeCid) !== String(cid)) {
      return;
    }
    const isMatchedActiveBili = Boolean(bSt && bSt.activeCid && String(bSt.activeCid) === String(cid));
    const streamMapKey = `${tabId}:${cid}`;
    let bEntry = biliStreamsMap.get(streamMapKey);
    if (!bEntry) {
      bEntry = {
        cid,
        part,
        tabId,
        pageTitle: pageTitle || 'B站高清视频',
        pageUrl,
        referer: referer || 'https://www.bilibili.com/',
        userAgent,
        cookie,
        videoUrl: '',
        videoQuality: '1080P',
        videoStreamId: 0,
        videoLength: 0,
        audioUrl: details.audioUrl || '',
        audioStreamId: 0,
        audioLength: 0
      };
      biliStreamsMap.set(streamMapKey, bEntry);
    }
    if (pageTitle && (!bEntry.pageTitle || bEntry.pageTitle === 'B站高清视频')) {
      bEntry.pageTitle = pageTitle;
    }
    if (cookie && !bEntry.cookie) bEntry.cookie = cookie;
    if (details.audioUrl && !bEntry.audioUrl) bEntry.audioUrl = details.audioUrl;

    if (!bEntry.videoUrlList) bEntry.videoUrlList = [];
    if (!bEntry.audioUrlList) bEntry.audioUrlList = [];
    const isPcdnUrl = (s) => /mcdn|mountaintoys\.cn|szbdyd\.com|:\d{4,5}\//i.test(s || '');

    if (isAudio) {
      if (url && !bEntry.audioUrlList.includes(url)) bEntry.audioUrlList.push(url);
      if (!bEntry.audioUrl || streamId > bEntry.audioStreamId || (streamId === bEntry.audioStreamId && isPcdnUrl(bEntry.audioUrl) && !isPcdnUrl(url))) {
        bEntry.audioUrl = url;
        bEntry.audioStreamId = streamId;
        if (respInfo && respInfo.contentLength) bEntry.audioLength = respInfo.contentLength;
      }
    } else {
      if (url && !bEntry.videoUrlList.includes(url)) bEntry.videoUrlList.push(url);
      if (!bEntry.videoUrl || streamId > bEntry.videoStreamId || (streamId === bEntry.videoStreamId && isPcdnUrl(bEntry.videoUrl) && !isPcdnUrl(url))) {
        bEntry.videoUrl = url;
        bEntry.videoStreamId = streamId;
        bEntry.videoQuality = getBiliQualityLabel(streamId);
        if (respInfo && respInfo.contentLength) bEntry.videoLength = respInfo.contentLength;
      }
    }

    // 生成或实时更新 【B站音画合一】 复合媒体条目；仅在尚未捕获到视频轨时才保留独立音频轨，避免列表出现重复卡片
    const cleanTitle = (bEntry.pageTitle || 'B站视频').replace(/^【B站音画合一】\s*/, '').replace(/^【B站音频轨】\s*/, '').trim();

    if (bEntry.videoUrl) {
      const compositeItem = {
        id: `bili_${tabId}_${cid}`,
        url: bEntry.videoUrl,
        audioUrl: bEntry.audioUrl || '',
        videoUrlList: bEntry.videoUrlList.slice(0, 10),
        audioUrlList: bEntry.audioUrlList.slice(0, 10),
        tabId: tabId,
        pageTitle: `【B站音画合一】${cleanTitle}`,
        pageUrl: bEntry.pageUrl || pageUrl,
        mediaType: 'bili_dash',
        referer: bEntry.referer || 'https://www.bilibili.com/',
        userAgent: bEntry.userAgent || userAgent,
        cookie: bEntry.cookie || cookie,
        baseUrl: bEntry.videoUrl.substring(0, bEntry.videoUrl.lastIndexOf('/') + 1),
        contentType: 'video/mp4',
        contentLength: bEntry.videoLength + bEntry.audioLength,
        frameId: 0,
        timestamp: Date.now(),
        activeTimestamp: isMatchedActiveBili ? Date.now() : 0,
        isActive: isMatchedActiveBili,
        biliCid: String(cid),
        duration: 0,
        resolution: bEntry.videoQuality || '1080P',
        hasKey: false,
        isAd: false,
        isFeature: true,
        isMaster: true,
        isBiliDash: true
      };
      storageQueue = storageQueue.then(() => insertIntoStorage(compositeItem)).catch(() => {});
    } else if (bEntry.audioUrl) {
      const audioItem = {
        id: `bili_audio_${tabId}_${cid}`,
        url: bEntry.audioUrl,
        tabId: tabId,
        pageTitle: `【B站音频轨】${cleanTitle}`,
        pageUrl: bEntry.pageUrl || pageUrl,
        mediaType: 'audio',
        referer: bEntry.referer || 'https://www.bilibili.com/',
        userAgent: bEntry.userAgent || userAgent,
        cookie: bEntry.cookie || cookie,
        baseUrl: bEntry.audioUrl.substring(0, bEntry.audioUrl.lastIndexOf('/') + 1),
        contentType: 'audio/mp4',
        contentLength: bEntry.audioLength,
        frameId: 0,
        timestamp: Date.now(),
        activeTimestamp: isMatchedActiveBili ? Date.now() : 0,
        isActive: isMatchedActiveBili,
        biliCid: String(cid),
        duration: 0,
        resolution: '192K 高清音质',
        hasKey: false,
        isAd: false,
        isFeature: false,
        isMaster: false
      };
      storageQueue = storageQueue.then(() => insertIntoStorage(audioItem)).catch(() => {});
    }

    await storageQueue;
    return;
  }

  const detectedType = detectMediaType(url, respInfo ? respInfo.contentType : "");
  const isYtAudio = isYouTubeAudioUrl(url, respInfo ? respInfo.contentType : "");
  const isDyAudio =
    dyRole === "audio" ||
    (isDouyinVodUrl(url) && isDouyinAudioUrl(url, respInfo ? respInfo.contentType : ""));
  const mediaType = (isDyAudio || isYtAudio) ? "audio" : (details.mediaType || (resolvedAudioUrl ? "dual_dash" : detectedType));

  // 严格拒绝非明确视音频/流媒体类型 ("other") 及硬广联盟域名，杜绝无关接口/资源误抓
  if (
    mediaType === "other" &&
    !resolvedAudioUrl &&
    !isBiliDashUrl(url) &&
    !isDouyinVodUrl(url) &&
    !SHORT_VIDEO_CDN_REGEX.test(url)
  ) {
    return;
  }
  if (/(?:^|\/\/|\.)(googleads|doubleclick|popads|jads\.co|juicyads\.com|exosrv\.com|exoclick\.com|91selfie\.com|xo4ivo\.com|1rrl4h\.com|l5ass3\.com)(?:\/|:|$)/i.test(url)) {
    return;
  }

  // 抖音独立音频流如果同一 awemeId 已有音频或已在 catalog 中配对音频，则避免重复生成独立卡片
  if (isDyAudio && resolvedAwemeId && tabId >= 0) {
    const dyStateCheck = douyinTabState.get(tabId);
    const catHit = dyStateCheck && dyStateCheck.byAwemeId.get(resolvedAwemeId);
    if (catHit && catHit.videoUrl && catHit.audioUrl) {
      return;
    }
  }

  let baseUrl = "";
  try {
    const u = new URL(url);
    const pathParts = u.pathname.split("/");
    pathParts.pop();
    baseUrl = u.origin + pathParts.join("/") + "/";
  } catch (e) {
    baseUrl = url.substring(0, url.lastIndexOf("/") + 1);
  }

  const isYtStream = isYouTubeVodUrl(url);
  const ytKey = isYtStream ? (extractYouTubePageKey(pageUrl) || `tab_${tabId}`) : "";
  const isAdByUrl = AD_URL_REGEX.test(url);
  const stableDyId = (isDouyinVodUrl(url) || isDouyinSiteUrl(pageUrl)) && resolvedAwemeId && mediaType !== "audio"
    ? `dy_${tabId}_${resolvedAwemeId}`
    : (isYtStream ? (mediaType === "audio" ? `yt_aud_${tabId}_${ytKey}` : `yt_${tabId}_${ytKey}`) : (Date.now().toString(36) + Math.random().toString(36).slice(2, 7)));
  const finalTitle = (isYtStream && mediaType === "video")
    ? `【YouTube视频】${(pageTitle || "YouTube视频").replace(/^【.*?】\s*/, "")}`
    : pageTitle;
  const entry = {
    id: stableDyId,
    url: url,
    audioUrl: resolvedAudioUrl || "",
    tabId: tabId,
    pageTitle: finalTitle,
    titleMatched: titleMatched,
    prefMatched: prefMatched,
    titleCandidates: titleCandidates,
    pageUrl: pageUrl,
    mediaType: mediaType,
    referer: referer,
    userAgent: userAgent,
    cookie: cookie,
    authorization: authorization,
    baseUrl: baseUrl,
    contentType: respInfo ? respInfo.contentType : "",
    contentLength: respInfo ? respInfo.contentLength : 0,
    frameId: typeof details.frameId === "number" ? details.frameId : 0,
    requestType: details.type || "",
    initiator: details.initiator || "",
    timestamp: Date.now(),
    activeTimestamp: resolvedIsActive ? Date.now() : 0,
    isActive: resolvedIsActive,
    awemeId: resolvedAwemeId,
    vid: resolvedVid,
    douyinKey: details.douyinKey || extractPrimaryDouyinKey(url),
    videoUrlList: resolvedAwemeId ? dyVideoUrlList : (Array.isArray(details.videoUrlList) ? details.videoUrlList : []),
    previewUrlList: Array.isArray(details.previewUrlList) ? details.previewUrlList : [],
    audioUrlList: resolvedAwemeId ? dyAudioUrlList : (Array.isArray(details.audioUrlList) ? details.audioUrlList : []),
    duration: resolvedDuration,
    resolution: resolvedResolution || getYouTubeQualityLabel(url) || extractQualityFromUrl(url),
    hasKey: false,
    keyUrl: "",
    isAd: isAdByUrl,
    adReason: isAdByUrl ? "URL匹配广告特征" : "",
    isFeature: resolvedIsActive,
    isMaster: false
  };

  storageQueue = storageQueue.then(() => insertIntoStorage(entry)).catch(() => {});
  await storageQueue;

  if (mediaType === "m3u8") {
    parseM3u8Metadata(entry).catch(() => {});
  }
}

function detectMediaType(url, contentType) {
  const u = url.toLowerCase().split("?")[0];
  if (u.endsWith(".m3u8") || contentType.includes("mpegurl")) return "m3u8";
  if (u.endsWith(".mpd") || contentType.includes("dash+xml")) return "mpd";
  if (
    anyEndsWith(u, [".mp4", ".flv", ".f4v", ".webm", ".mkv", ".avi", ".mov", ".wmv"]) ||
    contentType.startsWith("video/") ||
    SHORT_VIDEO_CDN_REGEX.test(url)
  ) {
    return "video";
  }
  if (
    anyEndsWith(u, [".mp3", ".m4a", ".aac", ".wav", ".ogg", ".flac", ".opus"]) ||
    contentType.startsWith("audio/")
  ) {
    return "audio";
  }
  return "other";
}

function anyEndsWith(str, exts) {
  return exts.some((ext) => str.endsWith(ext));
}

/**
 * 从地址里提取真实画质（/720p/video.m3u8、xxx_1080p.m3u8、4k 等）。
 * 地址里的画质标签比播放器渲染尺寸可靠得多——播放器窗口小的时候
 * videoHeight 只有 360，会把 720P/1080P 的流错误标成 360P。
 */
function extractQualityFromUrl(url) {
  const u = String(url || "");
  const m = u.match(/(?:^|[\/_.-])(\d{3,4})p(?:[\/_.-]|$)/i);
  if (m) {
    const h = parseInt(m[1], 10);
    if (h >= 144 && h <= 4320) return `${h}P`;
  }
  if (/(?:^|[\/_.-])(4k|2160p?)(?:[\/_.-]|$)/i.test(u)) return "2160P";
  if (/(?:^|[\/_.-])2k(?:[\/_.-]|$)/i.test(u)) return "1440P";
  return "";
}

function canPairDualTracks(videoItem, audioItem) {
  if (!videoItem || !audioItem) return false;
  const sameTab = videoItem.tabId === audioItem.tabId || (audioItem.pageUrl && videoItem.pageUrl === audioItem.pageUrl);
  if (!sameTab) return false;
  const isDy = isDouyinVodUrl(videoItem.url) || isDouyinVodUrl(audioItem.url) ||
    isDouyinSiteUrl(videoItem.pageUrl) || Boolean(videoItem.awemeId) || Boolean(audioItem.awemeId);
  if (!isDy) return true;

  if (videoItem.awemeId && audioItem.awemeId) {
    return videoItem.awemeId === audioItem.awemeId;
  }
  if (videoItem.vid && audioItem.vid) {
    return videoItem.vid === audioItem.vid;
  }
  if (videoItem.douyinKey && audioItem.douyinKey) {
    return videoItem.douyinKey === audioItem.douyinKey;
  }
  if (videoItem.awemeId || audioItem.awemeId) {
    return Boolean(videoItem.isActive && audioItem.isActive);
  }
  if (videoItem.isActive && audioItem.isActive) return true;
  return Math.abs((videoItem.timestamp || 0) - (audioItem.timestamp || 0)) <= 2000;
}

function applyDualDashBadgeAndTitle(videoItem, audioUrl) {
  if (!videoItem || !audioUrl) return;
  videoItem.audioUrl = audioUrl;
  const isBili = isBiliDashUrl(videoItem.url) || /bilibili\.com/i.test(videoItem.pageUrl || "");
  const isDy = !isBili && (isDouyinVodUrl(videoItem.url) || isDouyinSiteUrl(videoItem.pageUrl || "") || Boolean(videoItem.awemeId));
  const isYt = !isBili && !isDy && (isYouTubeVodUrl(videoItem.url) || isYouTubeSiteUrl(videoItem.pageUrl || ""));
  videoItem.mediaType = isBili ? "bili_dash" : "dual_dash";
  videoItem.isBiliDash = isBili;
  videoItem.isDualDash = !isBili;
  videoItem.isFeature = true;
  videoItem.isMaster = true;
  const tagPrefix = isBili ? "【B站音画合一】" : (isDy ? "【抖音音画合一】" : (isYt ? "【YouTube音画合一】" : "【音画合一】"));
  if (!String(videoItem.pageTitle || "").includes("音画合一")) {
    videoItem.pageTitle = `${tagPrefix}${String(videoItem.pageTitle || (isDy ? "抖音视频" : (isYt ? "YouTube视频" : "视频"))).replace(/^【.*?】\s*/, "")}`;
  }
}

function countVisibleTabItems(mediaList, tabId) {
  return (mediaList || []).filter((it) => it.tabId === tabId && !it.isChildVariant && !(it.isAd && !it.isMaster) && it.mediaType !== "other").length;
}

// 插入存储并去重，同时执行音画双轨自动配对、主清单子流折叠与抖音活跃视频置顶
async function insertIntoStorage(entry) {
  let { mediaList = [] } = await chrome.storage.local.get("mediaList");
  mediaList = mediaList.filter((item) => !item.url.startsWith("blob:") && !isFragmentUrl(item.url) && item.mediaType !== "other");

  // 若已有配对完成的主 B站任务，移除同一 cid 遗留的独立音频卡片；若已锁定权威 activeCid，清理同标签页错抓的悬停/推荐 cid
  if (entry && entry.id && String(entry.id).startsWith("bili_") && !String(entry.id).startsWith("bili_audio_") && entry.audioUrl && entry.biliCid) {
    const redundantAudioId1 = `bili_audio_${entry.tabId}_${entry.biliCid}`;
    const redundantAudioId2 = `bili_audio_${entry.biliCid}`;
    mediaList = mediaList.filter((it) => !(it.tabId === entry.tabId && (it.id === redundantAudioId1 || it.id === redundantAudioId2)));
  }
  if (entry && entry.tabId >= 0 && entry.isBiliDash && entry.isActive && entry.biliCid) {
    const bStNow = getBiliTabState(entry.tabId);
    if (bStNow && bStNow.authoritative && String(bStNow.activeCid) === String(entry.biliCid)) {
      mediaList = mediaList.filter((it) => {
        if (it.tabId !== entry.tabId) return true;
        if (it.isBiliDash || (it.id && String(it.id).startsWith("bili_")) || isBiliDashUrl(it.url)) {
          const itCid = String(it.biliCid || (parseBiliM4s(it.url) && parseBiliM4s(it.url).cid) || "");
          if (itCid && itCid !== String(entry.biliCid)) return false;
          if (!itCid && it.id && it.id !== `bili_${entry.tabId}_${entry.biliCid}` && it.id !== `bili_${entry.biliCid}`) return false;
        }
        return true;
      });
    }
  }

  // 若同标签页已有主 M3U8 清单声明了该子分支流，标记为子分支以免列表重复刷屏
  const entryCanonKey = getCanonicalMediaKey(entry.url);
  if (!entry.isMaster && entry.tabId >= 0) {
    const owningMaster = mediaList.find((it) =>
      it.tabId === entry.tabId &&
      it.isMaster &&
      Array.isArray(it.childVariantKeys) &&
      (it.childVariantKeys.includes(entry.url) || (entryCanonKey && it.childVariantKeys.includes(entryCanonKey)))
    );
    if (owningMaster) {
      entry.isChildVariant = true;
      entry.masterUrl = owningMaster.url;
    }
  }

  if (entry.isActive && entry.tabId >= 0) {
    mediaList.forEach((it) => {
      if (it.tabId === entry.tabId) {
        it.isActive = false;
      }
    });
  }

  const existIdx = mediaList.findIndex((item) => {
    const sameTabScope = !(entry.tabId >= 0 && item.tabId >= 0 && item.tabId !== entry.tabId);
    if (!sameTabScope) return false;
    return (
      (entry.id && item.id === entry.id) ||
      item.url === entry.url ||
      (entryCanonKey && item.tabId === entry.tabId && getCanonicalMediaKey(item.url) === entryCanonKey && item.mediaType === entry.mediaType) ||
      (entry.awemeId && item.awemeId === entry.awemeId && item.tabId === entry.tabId && item.mediaType !== "audio") ||
      (entry.douyinKey && item.douyinKey && item.douyinKey === entry.douyinKey && item.tabId === entry.tabId && item.mediaType !== "audio")
    );
  });
  if (existIdx >= 0) {
    const old = mediaList[existIdx];
    if (entry.tabId >= 0) old.tabId = entry.tabId;
    if (entry.pageUrl) old.pageUrl = entry.pageUrl;
    if (entry.isActive && entry.url && old.awemeId && entry.awemeId === old.awemeId && entry.mediaType !== "audio") {
      // 旧地址是会话签名链而新地址是普通直链时才升级，避免被后续的签名链覆盖回去
      if (!isSignedDouyinLink(entry.url) || isSignedDouyinLink(old.url)) old.url = entry.url;
    }
    old.referer = entry.referer || old.referer;
    old.userAgent = entry.userAgent || old.userAgent;
    old.cookie = entry.cookie || old.cookie;
    if (entry.awemeId && !old.awemeId) old.awemeId = entry.awemeId;
    if (entry.vid && !old.vid) old.vid = entry.vid;
    if (entry.douyinKey && !old.douyinKey) old.douyinKey = entry.douyinKey;
    // 抖音 & B站候选直链列表合并（去重，最多 12 条）
    if (Array.isArray(entry.videoUrlList) && entry.videoUrlList.length) {
      if (old.isBiliDash || entry.isBiliDash) {
        const mergedBiliV = [...(old.videoUrlList || []), ...entry.videoUrlList].filter(Boolean);
        old.videoUrlList = mergedBiliV.filter((u, i) => mergedBiliV.indexOf(u) === i).slice(0, 12);
      } else {
        old.videoUrlList = rankDouyinUrls([...(old.videoUrlList || []), ...entry.videoUrlList]).slice(0, 12);
      }
    }
    if (Array.isArray(entry.audioUrlList) && entry.audioUrlList.length) {
      if (old.isBiliDash || entry.isBiliDash) {
        const mergedBiliA = [...(old.audioUrlList || []), ...entry.audioUrlList].filter(Boolean);
        old.audioUrlList = mergedBiliA.filter((u, i) => mergedBiliA.indexOf(u) === i).slice(0, 12);
      } else {
        old.audioUrlList = rankDouyinUrls([...(old.audioUrlList || []), ...entry.audioUrlList]).slice(0, 12);
      }
    }
    if (Array.isArray(entry.previewUrlList) && entry.previewUrlList.length) {
      const mergedPrev = [...(old.previewUrlList || []), ...entry.previewUrlList].filter(Boolean);
      old.previewUrlList = mergedPrev.filter((u, i) => mergedPrev.indexOf(u) === i).slice(0, 8);
    }
    if (entry.biliCid && !old.biliCid) old.biliCid = entry.biliCid;
    if ((old.isBiliDash || entry.isBiliDash) && entry.url && !old.url) {
      old.url = entry.url;
    }
    // 列表里出现普通直链而当前地址是签名链：直接升级为普通直链（下载器请求签名链会被 CDN 拒绝）
    if (old.awemeId && isSignedDouyinLink(old.url) && Array.isArray(old.videoUrlList)) {
      const better = old.videoUrlList.find((u) => !isSignedDouyinLink(u));
      if (better) old.url = better;
    }
    if (old.awemeId && old.audioUrl && isSignedDouyinLink(old.audioUrl) && Array.isArray(old.audioUrlList)) {
      const betterA = old.audioUrlList.find((u) => !isSignedDouyinLink(u));
      if (betterA) old.audioUrl = betterA;
    }
    if (entry.audioUrl) {
      applyDualDashBadgeAndTitle(old, entry.audioUrl);
    }
    if (entry.contentLength) old.contentLength = entry.contentLength;
    if (entry.duration && (!old.duration || entry.isActive)) old.duration = entry.duration;
    if (entry.contentType) {
      old.contentType = entry.contentType;
      if (old.mediaType === "other" || !old.mediaType) {
        old.mediaType = detectMediaType(old.url, entry.contentType);
      }
    }
    if (entry.mediaType && entry.mediaType !== "other" && !old.audioUrl) {
      old.mediaType = entry.mediaType;
    }
    if (entry.pageTitle && !isGenericSiteTitle(entry.pageTitle)) {
      const hasMuxTag = String(old.pageTitle || "").includes("音画合一");
      if (entry.prefMatched || (!old.prefMatched && entry.titleMatched)) {
        old.pageTitle = hasMuxTag && !entry.pageTitle.includes("音画合一")
          ? `${String(old.pageTitle).match(/^【.*?】/)?.[0] || "【音画合一】"}${entry.pageTitle.replace(/^【.*?】\s*/, "")}`
          : entry.pageTitle;
        old.titleMatched = true;
        if (entry.prefMatched) old.prefMatched = true;
      } else if (!old.titleMatched && !old.prefMatched && (!old.pageTitle || old.pageTitle.includes("未命名") || old.pageTitle === "B站视频" || isGenericSiteTitle(old.pageTitle) || entry.sourceType === "event_play")) {
        old.pageTitle = entry.pageTitle;
      }
    }
    if (Array.isArray(entry.titleCandidates) && entry.titleCandidates.length > 0) {
      const existing = Array.isArray(old.titleCandidates) ? old.titleCandidates : [];
      const merged = entry.titleMatched && !old.titleMatched
        ? [...entry.titleCandidates, ...existing]
        : [...existing, ...entry.titleCandidates];
      const dedup = [];
      merged.forEach((c) => {
        if (c && !dedup.includes(c)) dedup.push(c);
      });
      old.titleCandidates = dedup.slice(0, 12);
    }
    if (entry.resolution && (!old.resolution || old.resolution === "720P")) {
      old.resolution = entry.resolution;
    }
    if (entry.isActive) {
      old.isActive = true;
      old.activeTimestamp = entry.activeTimestamp || Date.now();
      old.timestamp = Date.now();
      old.isFeature = true;
      mediaList.splice(existIdx, 1);
      mediaList.unshift(old);
    }
    await chrome.storage.local.set({ mediaList });
    if (old.tabId >= 0) {
      updateBadgeForTab(old.tabId, countVisibleTabItems(mediaList, old.tabId));
    }
    return;
  }

  // 跨轨智能自动配对：应用到 B站、抖音、YouTube 及所有音视频分离网站（有单独音频与视频即自动配对为一键合并）
  const entryIsAudio = entry.mediaType === "audio" || (entry.url && (/302\d{2}\.m4s/i.test(entry.url) || isDouyinAudioUrl(entry.url, entry.contentType) || isYouTubeAudioUrl(entry.url, entry.contentType)));
  if (entryIsAudio) {
    const matchingVideo = mediaList.find(
      (it) =>
        (it.mediaType === "video" || it.mediaType === "bili_dash" || it.mediaType === "dual_dash") &&
        !it.audioUrl &&
        canPairDualTracks(it, entry)
    );
    if (matchingVideo) {
      applyDualDashBadgeAndTitle(matchingVideo, entry.url);
      if (isDouyinVodUrl(entry.url) || isDouyinSiteUrl(entry.pageUrl) || isYouTubeVodUrl(entry.url)) {
        await chrome.storage.local.set({ mediaList });
        return;
      }
    } else if (isDouyinVodUrl(entry.url) || isDouyinSiteUrl(entry.pageUrl) || isYouTubeVodUrl(entry.url)) {
      const existingPaired = mediaList.find(
        (it) =>
          (it.mediaType === "video" || it.mediaType === "dual_dash") &&
          it.audioUrl &&
          canPairDualTracks(it, entry)
      );
      if (existingPaired) {
        return;
      }
    }
  } else if (entry.mediaType === "video" || entry.mediaType === "bili_dash" || entry.mediaType === "dual_dash") {
    // 若新录入视频轨且无音频，自动从同视频匹配的独立音频轨中配对
    if (!entry.audioUrl) {
      const matchingAudioIdx = mediaList.findIndex(
        (it) =>
          (it.mediaType === "audio" || (it.url && (/302\d{2}\.m4s/i.test(it.url) || isDouyinAudioUrl(it.url, it.contentType) || isYouTubeAudioUrl(it.url, it.contentType)))) &&
          canPairDualTracks(entry, it)
      );
      if (matchingAudioIdx >= 0) {
        const matchingAudio = mediaList[matchingAudioIdx];
        applyDualDashBadgeAndTitle(entry, matchingAudio.url);
        if (isDouyinVodUrl(entry.url) || isDouyinSiteUrl(entry.pageUrl) || isYouTubeVodUrl(entry.url)) {
          mediaList.splice(matchingAudioIdx, 1);
        }
      }
    }
  }

  mediaList.unshift(entry);

  // 抖音信息流滚动会产生较多历史记录：保留同标签页最近 12 条（优先保留当前播放），避免挤占全局列表
  if ((isDouyinSiteUrl(entry.pageUrl) || isDouyinVodUrl(entry.url)) && entry.tabId >= 0) {
    let dyCount = 0;
    mediaList = mediaList.filter((it) => {
      if (it.tabId !== entry.tabId) return true;
      if (it.isActive) { dyCount++; return true; }
      dyCount++;
      return dyCount <= 12;
    });
  }

  if (mediaList.length > MAX_ITEMS) {
    mediaList.length = MAX_ITEMS;
  }

  await chrome.storage.local.set({ mediaList });
  if (entry.tabId >= 0) {
    updateBadgeForTab(entry.tabId, countVisibleTabItems(mediaList, entry.tabId));
  }
}

function updateBadgeForTab(tabId, count) {
  const text = count > 0 ? (count > 99 ? "99+" : String(count)) : "";
  if (tabId !== undefined && tabId !== null && tabId >= 0) {
    chrome.action.setBadgeText({ tabId, text });
    chrome.action.setBadgeBackgroundColor({ tabId, color: "#2563eb" });
  } else {
    chrome.action.setBadgeText({ text });
    chrome.action.setBadgeBackgroundColor({ color: "#2563eb" });
  }
}

// 标签页真正导航离开当前网站（或切换 B站 BV/分P）时清理旧记录
chrome.tabs.onUpdated.addListener(async (tabId, changeInfo, tab) => {
  if (changeInfo.url) {
    const navTs = Date.now();
    try {
      const newUrl = new URL(changeInfo.url);
      const newBiliKey = extractBiliPageKey(changeInfo.url);
      const prevBiliState = biliTabState.get(tabId);
      const { mediaList = [] } = await chrome.storage.local.get("mediaList");
      const tabItems = mediaList.filter((it) => it.tabId === tabId);
      const prevBiliKey = (prevBiliState && prevBiliState.pageKey) || (tabItems[0] && tabItems[0].pageUrl ? extractBiliPageKey(tabItems[0].pageUrl) : "");
      const biliSwitched = Boolean(prevBiliKey && newBiliKey && prevBiliKey !== newBiliKey);
      if (biliSwitched) {
        biliTabState.delete(tabId);
        for (const [k, v] of biliStreamsMap.entries()) {
          if (v && v.tabId === tabId) biliStreamsMap.delete(k);
        }
      }
      const newYtKey = extractYouTubePageKey(changeInfo.url);
      const prevYtKey = tabItems[0] && tabItems[0].pageUrl ? extractYouTubePageKey(tabItems[0].pageUrl) : "";
      const ytSwitched = Boolean(prevYtKey && newYtKey && prevYtKey !== newYtKey);
      let hostChanged = false;
      if (tabItems.length > 0 && tabItems[0].pageUrl) {
        try {
          const oldUrl = new URL(tabItems[0].pageUrl);
          hostChanged = oldUrl.host !== newUrl.host;
        } catch (e) {}
      }
      if (hostChanged || biliSwitched || ytSwitched) {
        douyinTabState.delete(tabId);
        storageQueue = storageQueue.then(async () => {
          const { mediaList: curList = [] } = await chrome.storage.local.get("mediaList");
          const filtered = curList.filter((it) => it.tabId !== tabId || (it.timestamp || 0) >= navTs);
          if (filtered.length !== curList.length) {
            await chrome.storage.local.set({ mediaList: filtered });
            updateBadgeForTab(tabId, countVisibleTabItems(filtered, tabId));
          }
        }).catch(() => {});
      }
      const newDyMatch = changeInfo.url.match(/\/(?:video|note)\/(\d{10,24})/) || changeInfo.url.match(/[?&](?:modal_id|item_id)=(\d{10,24})/);
      const prevDyState = douyinTabState.get(tabId);
      if (prevDyState && newDyMatch && newDyMatch[1] && prevDyState.activeAwemeId !== newDyMatch[1]) {
        prevDyState.activeAwemeId = newDyMatch[1];
      }
      if (newBiliKey) {
        resolveActiveBiliTabMedia(tabId, changeInfo.url, true).catch(() => {});
      }
    } catch (e) {}
  } else if (changeInfo.status === "complete" && tab && tab.url) {
    const bKey = extractBiliPageKey(tab.url);
    if (bKey) {
      const bSt = getBiliTabState(tabId);
      if (!bSt || !bSt.authoritative || bSt.pageKey !== bKey) {
        resolveActiveBiliTabMedia(tabId, tab.url, true).catch(() => {});
      }
    }
  }
});

// 标签页关闭时清除记录并停止音频捕获
chrome.tabs.onRemoved.addListener(async (tabId) => {
  douyinTabState.delete(tabId);
  biliTabState.delete(tabId);
  for (const [k, v] of biliStreamsMap.entries()) {
    if (v && v.tabId === tabId) biliStreamsMap.delete(k);
  }
  try {
    chrome.runtime.sendMessage({ action: "OFFSCREEN_TAB_GAIN_STOP", tabId }).catch(() => {});
  } catch (e) {}
  try {
    chrome.action.setBadgeText({ tabId, text: "" });
  } catch (e) {}
  const { mediaList = [] } = await chrome.storage.local.get("mediaList");
  const filtered = mediaList.filter((it) => it.tabId !== tabId);
  if (filtered.length !== mediaList.length) {
    await chrome.storage.local.set({ mediaList: filtered });
  }
});

async function purgeClosedTabsMedia() {
  return new Promise((resolve) => {
    chrome.tabs.query({}, async (tabs) => {
      const openTabIds = new Set((tabs || []).map((t) => t.id));
      const { mediaList = [] } = await chrome.storage.local.get("mediaList");
      const filtered = mediaList.filter((it) => it.tabId && openTabIds.has(it.tabId));
      if (filtered.length !== mediaList.length) {
        await chrome.storage.local.set({ mediaList: filtered });
      }
      resolve(filtered);
    });
  });
}

chrome.storage.onChanged.addListener((changes, area) => {
  if (area === "local") {
    if (changes.mediaList) {
      const list = changes.mediaList.newValue || [];
      if (list.length === 0) {
        chrome.action.setBadgeText({ text: "" });
      }
    }
    if (changes.sitePreferences) {
      bgSitePrefs = Array.isArray(changes.sitePreferences.newValue) ? changes.sitePreferences.newValue : [];
    }
    if (changes.siteRules) {
      bgSiteRules = changes.siteRules.newValue && typeof changes.siteRules.newValue === "object" ? changes.siteRules.newValue : {};
    }
  }
});

// 深入解析 M3U8 清单内容 (精确提取分辨率、AES-128 密钥、总时长及主清单特征)
async function parseM3u8Metadata(entry) {
  let text = "";
  try {
    const headers = {};
    if (entry.referer) headers["Referer"] = entry.referer;
    if (entry.userAgent) headers["User-Agent"] = entry.userAgent;
    if (entry.cookie) headers["Cookie"] = entry.cookie;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 5000);
    const res = await fetch(entry.url, { headers, credentials: "omit", signal: controller.signal });
    clearTimeout(timer);
    if (!res.ok) return;
    text = await res.text();
  } catch (e) {
    return;
  }
  if (!text || !text.trim().startsWith("#EXTM3U")) return;

  const isMasterPlaylist = /#EXT-X-STREAM-INF/i.test(text);
  let resolution = "";
  let bandwidth = 0;
  let fps = 0;
  let codecs = "";
  let duration = 0;
  let segmentCount = 0;
  let hasKey = false;
  let keyUrl = "";
  let direct1080Url = "";

  function parseCodecTag(rawCodecs) {
    const c = String(rawCodecs || "").toLowerCase();
    if (c.includes("av01")) return "AV1";
    if (c.includes("hvc1") || c.includes("hev1")) return "H.265";
    if (c.includes("avc1")) return "H.264";
    if (c.includes("vp09") || c.includes("vp9")) return "VP9";
    return "";
  }

  const childVariantKeys = [];
  if (isMasterPlaylist) {
    // 主清单 (Master Playlist)：解析内部各画质变体与独立音轨，提取最高画质并收集子分支以便折叠去重
    const lines = text.split(/\r?\n/);
    let pendingInf = "";
    let bestScore = -1;
    let bestRes = "";
    for (const line of lines) {
      const trimmed = line.trim();
      if (trimmed.startsWith("#EXT-X-MEDIA")) {
        const um = trimmed.match(/URI=["']([^"']+)["']/i);
        if (um && um[1]) {
          try {
            const absMedia = new URL(um[1], entry.url).href;
            childVariantKeys.push(absMedia);
            const ck = getCanonicalMediaKey(absMedia);
            if (ck) childVariantKeys.push(ck);
          } catch (e) {}
        }
      } else if (trimmed.startsWith("#EXT-X-STREAM-INF")) {
        pendingInf = trimmed;
      } else if (pendingInf && trimmed && !trimmed.startsWith("#")) {
        try {
          const absChild = new URL(trimmed, entry.url).href;
          childVariantKeys.push(absChild);
          const ck = getCanonicalMediaKey(absChild);
          if (ck) childVariantKeys.push(ck);
        } catch (e) {}
        const rm = pendingInf.match(/RESOLUTION=(\d+x\d+)/i);
        const bm = pendingInf.match(/(?:AVERAGE-)?BANDWIDTH=(\d+)/i);
        const fm = pendingInf.match(/FRAME-RATE=([\d.]+)/i);
        const cm = pendingInf.match(/CODECS="([^"]+)"/i);
        const h = rm ? (parseInt(rm[1].split("x")[1], 10) || 0) : 0;
        const bw = bm ? (parseInt(bm[1], 10) || 0) : 0;
        const score = h * 10000000 + bw;
        if (score > bestScore) {
          bestScore = score;
          if (rm) bestRes = rm[1];
          if (bw > 0) bandwidth = bw;
          if (fm) fps = Math.round(parseFloat(fm[1]) || 0);
          if (cm) codecs = parseCodecTag(cm[1]);
        }
        if (/1920x1080|1080/i.test(pendingInf) || /1080p/i.test(trimmed)) {
          try {
            direct1080Url = new URL(trimmed, entry.url).href;
          } catch (e) {}
        }
        pendingInf = "";
      }
    }
    resolution = bestRes || "最高画质";
  } else {
    // 媒体子清单：提取分辨率与编码信息
    const resMatch = text.match(/RESOLUTION=(\d+x\d+)/i);
    if (resMatch) {
      resolution = resMatch[1];
    }
  }

  // 匹配加密密钥 #EXT-X-KEY:METHOD=AES-128,URI="https://..."
  const keyMatch = text.match(/#EXT-X-KEY:[^\r\n]*URI=["']?([^"'\r\n]+)["']?/i);
  if (keyMatch) {
    hasKey = true;
    try {
      keyUrl = new URL(keyMatch[1], entry.baseUrl || entry.url).href;
    } catch (e) {
      keyUrl = keyMatch[1];
    }
  }

  // 计算切片总时长与分片数量
  const durMatches = text.matchAll(/#EXTINF:([\d.]+)/g);
  for (const m of durMatches) {
    duration += parseFloat(m[1]) || 0;
    segmentCount += 1;
  }

  const { mediaList = [] } = await chrome.storage.local.get("mediaList");
  const item = mediaList.find((it) => it.id === entry.id || it.url === entry.url);
  const hasEndlist = text.includes("#EXT-X-ENDLIST");
  if (item) {
    if (resolution) item.resolution = resolution;
    if (bandwidth > 0) item.bandwidth = bandwidth;
    if (fps > 0) item.fps = fps;
    if (codecs) item.codecs = codecs;
    if (segmentCount > 0) item.segmentCount = segmentCount;
    if (isMasterPlaylist) {
      item.isMaster = true;
      item.isFeature = true;
      item.isAd = false;
      item.isChildVariant = false;
      if (direct1080Url) item.direct1080Url = direct1080Url;
      if (childVariantKeys.length > 0) {
        item.childVariantKeys = Array.from(new Set(childVariantKeys)).slice(0, 64);
        mediaList.forEach((sib) => {
          if (sib === item || sib.tabId !== item.tabId || sib.isMaster) return;
          const sk = getCanonicalMediaKey(sib.url);
          if (item.childVariantKeys.includes(sib.url) || (sk && item.childVariantKeys.includes(sk))) {
            sib.isChildVariant = true;
            sib.masterUrl = item.url;
          }
        });
      }
    } else if (duration > 0) {
      const playlistDur = Math.round(duration);
      if (!hasEndlist) {
        if (!item.duration) item.duration = playlistDur;
        item.isLive = true;
      } else if (playlistDur > (item.duration || 0)) {
        item.duration = playlistDur;
      }
      if (item.masterUrl) {
        const ownMaster = mediaList.find((it) => it.tabId === item.tabId && it.url === item.masterUrl);
        if (ownMaster) {
          if (playlistDur > (ownMaster.duration || 0)) ownMaster.duration = playlistDur;
          if (segmentCount > 0 && !ownMaster.segmentCount) ownMaster.segmentCount = segmentCount;
          if (ownMaster.bandwidth > 0 && ownMaster.duration > 0 && !ownMaster.contentLength) {
            ownMaster.estimatedSize = Math.round((ownMaster.bandwidth / 8) * ownMaster.duration);
          }
        }
      }
    }
    if (item.bandwidth > 0 && item.duration > 0 && !item.contentLength) {
      item.estimatedSize = Math.round((item.bandwidth / 8) * item.duration);
    }

    if (hasKey) {
      item.hasKey = true;
      item.keyUrl = keyUrl;
    }

    if (hasEndlist && item.duration > 0 && item.duration <= 45 && (AD_URL_REGEX.test(item.url) || item.duration <= 25)) {
      item.isAd = true;
      item.adReason = `疑似片头广告切片 (${item.duration}秒)`;
    } else if (item.duration > 45 || item.isMaster) {
      item.isAd = false;
      item.adReason = "";
      item.isFeature = true;
    }

    // 同标签页动态对比判定
    const tabStreams = mediaList.filter((it) => it.tabId === item.tabId && it.duration > 0);
    const maxDur = Math.max(...tabStreams.map((it) => it.duration), 0);
    if (maxDur >= 300) {
      tabStreams.forEach((it) => {
        if (!it.isMaster && it.duration <= 60 && it.duration < maxDur / 4) {
          it.isAd = true;
          it.adReason = `同页面对比判定为广告切片 (${it.duration}秒 vs 正片 ${Math.round(maxDur / 60)}分钟)`;
          it.isFeature = false;
        } else if (it.duration === maxDur || it.isMaster) {
          it.isFeature = true;
          it.isAd = false;
        }
      });
    }

    await chrome.storage.local.set({ mediaList });
    if (item.tabId >= 0) {
      updateBadgeForTab(item.tabId, countVisibleTabItems(mediaList, item.tabId));
    }
  }
}

// 4. 与本地桌面客户端通信
chrome.runtime.onMessage.addListener((req, sender, sendResponse) => {
  if (req && req.action === "GET_TAB_AUDIO_GAIN") {
    (async () => {
      try {
        await ensureOffscreenDocument();
        const res = await chrome.runtime.sendMessage({
          action: "OFFSCREEN_TAB_GAIN_STATUS",
          tabId: req.tabId
        });
        sendResponse(res || { active: false, volume: 1.0, muted: false });
      } catch (e) {
        sendResponse({ active: false, volume: 1.0, muted: false });
      }
    })();
    return true;
  }

  if (req && req.action === "SET_TAB_AUDIO_GAIN") {
    (async () => {
      await ensureOffscreenDocument();
      const res = await chrome.runtime.sendMessage({
        action: "OFFSCREEN_TAB_GAIN",
        tabId: req.tabId,
        streamId: req.streamId || "",
        volume: req.volume,
        muted: Boolean(req.muted)
      });
      sendResponse(res || { ok: false });
    })().catch((e) => {
      sendResponse({ ok: false, error: String(e && e.message ? e.message : e) });
    });
    return true;
  }

  if (req.action === "PAGE_RELOADED") {
    const tabId = sender.tab ? sender.tab.id : -1;
    const reloadTs = Date.now();
    const reloadBiliKey = extractBiliPageKey(req.pageUrl || "");
    if (tabId >= 0) {
      chrome.storage.local.get(["settings"]).then(async ({ settings = {} }) => {
        if (settings.onlyLiveTabs !== false) {
          douyinTabState.delete(tabId);
          const curB = biliTabState.get(tabId);
          if (!reloadBiliKey || (curB && curB.pageKey && curB.pageKey !== reloadBiliKey)) {
            biliTabState.delete(tabId);
            for (const [k, v] of biliStreamsMap.entries()) {
              if (v && v.tabId === tabId) biliStreamsMap.delete(k);
            }
          }
          storageQueue = storageQueue.then(async () => {
            const { mediaList = [] } = await chrome.storage.local.get("mediaList");
            // 仅清理重载开始前（< reloadTs）的旧条目，防止异步擦除刚到达的本页流
            const filtered = mediaList.filter((it) => it.tabId !== tabId || (it.timestamp || 0) >= reloadTs);
            if (filtered.length !== mediaList.length) {
              await chrome.storage.local.set({ mediaList: filtered });
              updateBadgeForTab(tabId, countVisibleTabItems(filtered, tabId));
            }
          }).catch(() => {});
          await storageQueue;
        }
        if (reloadBiliKey && req.pageUrl) {
          resolveActiveBiliTabMedia(tabId, req.pageUrl, true).catch(() => {});
        }
        sendResponse({ success: true });
      }).catch(() => sendResponse({ success: false }));
      return true;
    }
    sendResponse({ success: true });
    return true;
  }

  if (req.action === "PURGE_CLOSED_TABS") {
    purgeClosedTabsMedia().then((cleanedList) => sendResponse({ success: true, count: cleanedList.length }));
    return true;
  }

  if (req.action === "GET_MEDIA_FOR_TAB") {
    purgeClosedTabsMedia().then(async (mediaList) => {
      const tabId = sender.tab ? sender.tab.id : -1;
      let topTab = null;
      if (tabId >= 0) {
        try {
          topTab = await chrome.tabs.get(tabId);
        } catch (e) {}
      }
      const targetUrl = req.pageUrl || (topTab ? topTab.url : (sender.tab ? sender.tab.url : ""));
      const matched = mediaList.filter(
        (it) => !it.url.startsWith("blob:") && (it.tabId === tabId || (targetUrl && it.pageUrl === targetUrl))
      );
      sendResponse({
        media: matched,
        tabTitle: topTab ? topTab.title : (sender.tab ? sender.tab.title : ""),
        tabUrl: topTab ? topTab.url : (sender.tab ? sender.tab.url : "")
      });
    });
    return true;
  }

  if (req.action === "CLEAR_TAB_BADGE") {
    const tabId = req.tabId || (sender.tab ? sender.tab.id : -1);
    if (tabId >= 0) {
      chrome.action.setBadgeText({ tabId, text: "" });
    }
    chrome.action.setBadgeText({ text: "" });
    sendResponse({ success: true });
    return true;
  }

  if (req.action === "UPDATE_MEDIA_METADATA" && req.data) {
    // 直播播放器的 duration 可能是 Infinity，直接入库会变成 null 或污染排序
    const rawDur = Number(req.data.duration);
    const dur = Number.isFinite(rawDur) && rawDur > 0 ? Math.floor(rawDur) : 0;
    const res = req.data.resolution || "";
    const streamUrl = req.data.streamUrl || "";
    const tabId = sender.tab ? sender.tab.id : -1;
    if (tabId >= 0 && (dur > 0 || res)) {
      chrome.storage.local.get("mediaList").then(async ({ mediaList = [] }) => {
        let changed = false;
        mediaList.forEach((it) => {
          if (it.tabId !== tabId) return;

          // 有精确的流地址时只更新这一条（以及它的 master 展开项），
          // 绝不能把播放器时长/尺寸写给它旁边的 6 秒广告切片；MSE 活跃视频允许回填给 isActive 项
          let targeted = false;
          if (streamUrl) {
            targeted = it.url === streamUrl || it.masterUrl === streamUrl || it.url === req.data.videoSrc;
            if (!targeted) return;
          } else if (it.isActive && (!req.data.videoSrc || String(req.data.videoSrc).startsWith("blob:"))) {
            targeted = true;
          } else if (it.mediaType !== "m3u8" && it.url !== req.data.videoSrc) {
            return;
          }

          const known = Number(it.duration) || 0;
          if (dur > 0) {
            if (targeted) {
              // 已精确绑定到该视频，播放器时长是权威值，允许双向校正
              if (Math.abs(known - dur) > 2) {
                it.duration = dur;
                changed = true;
              }
            } else if (known === 0 || dur <= known * 1.2 + 5) {
              // 未精确绑定时只允许补空或小幅刷新，避免把短切片拉长成整片时长
              if (dur > known) {
                it.duration = dur;
                changed = true;
              }
            }
            if (Number(it.duration) > 45) {
              it.isAd = false;
              it.adReason = "";
              it.isFeature = true;
            }
          }

          // 画质：地址里带 /720p/ 这类标签时以地址为准，
          // 播放器渲染尺寸只用于完全无法判断画质的流
          if (res && !extractQualityFromUrl(it.url) &&
              (!it.resolution || it.resolution === "高清流" || it.resolution === "高清")) {
            it.resolution = res;
            changed = true;
          }
        });
        if (changed) {
          await chrome.storage.local.set({ mediaList });
        }
      });
    }
    sendResponse({ success: true });
    return true;
  }

  if (req.action === "DOUYIN_CATALOG" && req.data) {
    const tabId = sender.tab ? sender.tab.id : -1;
    if (tabId >= 0 && Array.isArray(req.data.items)) {
      const dyState = getDouyinTabState(tabId);
      req.data.items.forEach((it) => {
        if (!it || !it.awemeId) return;
        dyState.byAwemeId.set(it.awemeId, it);
        if (Array.isArray(it.allVideoUrls)) {
          it.allVideoUrls.forEach((u) => {
            extractDouyinUrlKeys(u).forEach((k) => dyState.pathToInfo.set(k, { awemeId: it.awemeId, role: "video", url: u }));
          });
        }
        if (Array.isArray(it.allAudioUrls)) {
          it.allAudioUrls.forEach((u) => {
            extractDouyinUrlKeys(u).forEach((k) => dyState.pathToInfo.set(k, { awemeId: it.awemeId, role: "audio", url: u }));
          });
        }
        if (it.vid) {
          dyState.pathToInfo.set("v:" + it.vid, { awemeId: it.awemeId, role: "video", url: it.videoUrl || "" });
        }
      });
      while (dyState.byAwemeId.size > 160) {
        const fk = dyState.byAwemeId.keys().next().value;
        dyState.byAwemeId.delete(fk);
      }
      while (dyState.pathToInfo.size > 1800) {
        const fk = dyState.pathToInfo.keys().next().value;
        dyState.pathToInfo.delete(fk);
      }
      if (dyState.activeAwemeId && dyState.byAwemeId.has(dyState.activeAwemeId)) {
        const activeCat = dyState.byAwemeId.get(dyState.activeAwemeId);
        if (activeCat && activeCat.videoUrl) {
          captureMediaRequest(
            {
              url: activeCat.videoUrl,
              audioUrl: activeCat.audioUrl || "",
              pageTitle: activeCat.title || "",
              titleMatched: Boolean(activeCat.title),
              pageUrl: (sender.tab && sender.tab.url) || "https://www.douyin.com/",
              mediaType: activeCat.audioUrl ? "dual_dash" : "video",
              awemeId: dyState.activeAwemeId,
              vid: activeCat.vid || "",
              duration: activeCat.duration || 0,
              resolution: activeCat.resolution || "",
              isActivePlay: true,
              tabId,
              frameId: typeof sender.frameId === "number" ? sender.frameId : 0,
              requestHeaders: [],
              deepHeaders: {
                referer: (sender.tab && sender.tab.url) || "https://www.douyin.com/",
                userAgent: navigator.userAgent,
                cookie: ""
              }
            },
            null
          );
        }
      }
    }
    sendResponse({ success: true });
    return true;
  }

  if (req.action === "DOUYIN_ACTIVE_VIDEO" && req.data) {
    const tabId = sender.tab ? sender.tab.id : -1;
    const awemeId = String(req.data.awemeId || "");
    if (tabId >= 0 && awemeId) {
      const dyState = getDouyinTabState(tabId);
      dyState.activeAwemeId = awemeId;
      const catItem = dyState.byAwemeId.get(awemeId);
      if (catItem && catItem.videoUrl) {
        captureMediaRequest(
          {
            url: catItem.videoUrl,
            audioUrl: catItem.audioUrl || "",
            pageTitle: catItem.title || req.data.title || "",
            titleMatched: Boolean(catItem.title || req.data.title),
            pageUrl: req.data.pageUrl || (sender.tab ? sender.tab.url : ""),
            mediaType: catItem.audioUrl ? "dual_dash" : "video",
            awemeId: awemeId,
            vid: catItem.vid || req.data.vid || "",
            videoUrlList: Array.isArray(catItem.allVideoUrls) ? catItem.allVideoUrls : [],
            previewUrlList: Array.isArray(catItem.previewUrlList) ? catItem.previewUrlList : [],
            audioUrlList: Array.isArray(catItem.allAudioUrls) ? catItem.allAudioUrls : [],
            duration: catItem.duration || req.data.duration || 0,
            resolution: catItem.resolution || req.data.resolution || "",
            isActivePlay: true,
            tabId,
            frameId: typeof sender.frameId === "number" ? sender.frameId : 0,
            requestHeaders: [],
            deepHeaders: {
              referer: req.data.pageUrl || "https://www.douyin.com/",
              userAgent: navigator.userAgent,
              cookie: ""
            }
          },
          null
        );
      } else {
        storageQueue = storageQueue.then(async () => {
          const { mediaList = [] } = await chrome.storage.local.get("mediaList");
          let changed = false;
          let matchedIdx = -1;
          mediaList.forEach((it, idx) => {
            if (it.tabId !== tabId) return;
            if (it.awemeId === awemeId && it.mediaType !== "audio") {
              it.isActive = true;
              it.activeTimestamp = Date.now();
              it.timestamp = Date.now();
              matchedIdx = idx;
              changed = true;
            } else if (it.isActive) {
              it.isActive = false;
              changed = true;
            }
          });
          if (matchedIdx > 0) {
            const [item] = mediaList.splice(matchedIdx, 1);
            mediaList.unshift(item);
          }
          if (changed) await chrome.storage.local.set({ mediaList });
        }).catch(() => {});
      }
    }
    sendResponse({ success: true });
    return true;
  }

  if (req.action === "BILI_ACTIVE_VIDEO" && req.data) {
    const tabId = sender.tab ? sender.tab.id : -1;
    const cid = String(req.data.cid || "");
    const pageUrl = req.data.pageUrl || (sender.tab ? sender.tab.url : "");
    const bvid = String(req.data.bvid || "");
    const isAuth = Boolean(req.data.authoritative);
    if (tabId >= 0 && cid) {
      setBiliTabActiveCid(tabId, cid, pageUrl, bvid, isAuth);
      storageQueue = storageQueue.then(async () => {
        const { mediaList = [] } = await chrome.storage.local.get("mediaList");
        const targetId1 = `bili_${tabId}_${cid}`;
        const targetId2 = `bili_${cid}`;
        const hasTargetInTab = mediaList.some((it) =>
          it.tabId === tabId &&
          (it.id === targetId1 || it.id === targetId2 || String(it.biliCid || "") === cid)
        );
        const filtered = (isAuth && hasTargetInTab)
          ? mediaList.filter((it) => {
              if (it.tabId !== tabId) return true;
              if (it.isBiliDash || (it.id && String(it.id).startsWith("bili_")) || isBiliDashUrl(it.url)) {
                const itCid = String(it.biliCid || (parseBiliM4s(it.url) && parseBiliM4s(it.url).cid) || "");
                if (itCid && itCid !== cid) return false;
                if (!itCid && it.id && it.id !== targetId1 && it.id !== targetId2) return false;
              }
              return true;
            })
          : mediaList;
        let changed = filtered.length !== mediaList.length;
        filtered.forEach((it) => {
          if (it.tabId === tabId && (it.id === targetId1 || it.id === targetId2 || String(it.biliCid || "") === cid)) {
            if (!it.isActive) {
              it.isActive = true;
              it.activeTimestamp = Date.now();
              changed = true;
            }
          }
        });
        if (changed) {
          await chrome.storage.local.set({ mediaList: filtered });
          updateBadgeForTab(tabId, countVisibleTabItems(filtered, tabId));
        }
      }).catch(() => {});
    }
    sendResponse({ success: true });
    return true;
  }

  if (req.action === "BILI_RESOLVE_TAB" && req.data) {
    const tId = req.data.tabId ?? (sender.tab ? sender.tab.id : -1);
    const pUrl = req.data.pageUrl || (sender.tab ? sender.tab.url : "");
    resolveActiveBiliTabMedia(tId, pUrl, Boolean(req.data.force))
      .then(() => sendResponse({ success: true }))
      .catch(() => sendResponse({ success: false }));
    return true;
  }

  if (req.action === "SNIFFED_MEDIA" && req.data) {
    const rawU = String(req.data.url || "");
    const cleanU = rawU.split("#")[0];
    const pathU = cleanU.split("?")[0];
    const allowInjected =
      rawU &&
      !NON_MEDIA_EXT_REGEX.test(pathU) &&
      !isFragmentUrl(rawU) &&
      !isBiliPreviewUrl(rawU) &&
      (!NON_MEDIA_EXT_REGEX.test(cleanU) || PLAYLIST_EXT_REGEX.test(cleanU) || isBiliDashUrl(cleanU) || isDouyinVodUrl(cleanU));
    if (allowInjected) {
      captureMediaRequest(
        {
          url: req.data.url,
          audioUrl: req.data.audioUrl || "",
          pageTitle: req.data.title || "",
          titleMatched: Boolean(req.data.titleMatched),
          titleCandidates: Array.isArray(req.data.titleCandidates) ? req.data.titleCandidates : [],
          pageUrl: req.data.pageUrl || "",
          mediaType: req.data.mediaType || "",
          cid: req.data.cid || "",
          bvid: req.data.bvid || "",
          awemeId: req.data.awemeId || "",
          vid: req.data.vid || "",
          douyinKey: req.data.douyinKey || "",
          videoUrlList: Array.isArray(req.data.videoUrlList) ? req.data.videoUrlList.filter(Boolean) : [],
          previewUrlList: Array.isArray(req.data.previewUrlList) ? req.data.previewUrlList.filter(Boolean) : [],
          audioUrlList: Array.isArray(req.data.audioUrlList) ? req.data.audioUrlList.filter(Boolean) : [],
          authoritative: Boolean(req.data.authoritative),
          duration: Number(req.data.duration) || 0,
          resolution: req.data.resolution || "",
          isActivePlay: Boolean(req.data.isActivePlay) || req.data.sourceType === "event_play" || req.data.sourceType === "media_play" || req.data.sourceType === "bili_playinfo",
          tabId: sender.tab ? sender.tab.id : -1,
          frameId: typeof sender.frameId === "number" ? sender.frameId : 0,
          requestHeaders: [],
          deepHeaders: {
            referer: req.data.referer || req.data.pageUrl || "",
            userAgent: req.data.userAgent || "",
            cookie: req.data.cookie || ""
          }
        },
        null
      );
    }
    sendResponse({ success: true });
    return true;
  }

  if (req.action === "INJECT_HLS_PLAYER" && req.data) {
    injectInlineHlsPlayer(req.data.tabId ?? (sender.tab ? sender.tab.id : -1), req.data)
      .then((res) => sendResponse(res))
      .catch((e) => sendResponse({ success: false, error: String(e) }));
    return true;
  }

  if (req.action === "GET_TAB_INFO") {
    const tabId = sender.tab ? sender.tab.id : -1;
    if (tabId >= 0) {
      chrome.tabs.get(tabId).then((tab) => {
        sendResponse({ title: tab?.title || "", url: tab?.url || "" });
      }).catch(() => {
        sendResponse({ title: sender.tab?.title || "", url: sender.tab?.url || "" });
      });
    } else {
      sendResponse({ title: sender.tab?.title || "", url: sender.tab?.url || "" });
    }
    return true;
  }

  if (req.action === "ENSURE_MAIN_INJECT") {
    const tabId = sender.tab ? sender.tab.id : -1;
    const frameId = typeof sender.frameId === "number" ? sender.frameId : 0;
    if (tabId >= 0 && chrome.scripting) {
      chrome.scripting.executeScript({
        target: { tabId, frameIds: [frameId] },
        world: "MAIN",
        files: ["inject.js"]
      }).then(() => sendResponse({ success: true }))
        .catch((e) => sendResponse({ success: false, error: String(e) }));
      return true;
    }
    sendResponse({ success: false, error: "tab unavailable" });
    return true;
  }

  if (req.action === "SET_PREVIEW_HEADERS" && req.data) {
    let referer = String(req.data.referer || req.data.pageUrl || "").trim();
    const previewUrlLow = String(req.data.url || "").toLowerCase();
    if (!referer) {
      if (/(bilivideo|mountaintoys|szbdyd|hdslb|\/upgcxcode\/)/i.test(previewUrlLow)) referer = "https://www.bilibili.com/";
      else if (/(douyinvod|bytevcloudvod|iesdouyin)/i.test(previewUrlLow)) referer = "https://www.douyin.com/";
    }
    let origin = "";
    if (referer) {
      try { origin = new URL(referer).origin; } catch (e) {}
    }
    const headers = [
      { header: "User-Agent", operation: "set", value: req.data.userAgent || navigator.userAgent }
    ];
    if (referer) {
      headers.push({ header: "Referer", operation: "set", value: referer });
    }
    if (origin && origin !== "null") {
      headers.push({ header: "Origin", operation: "set", value: origin });
    }
    if (req.data.cookie && String(req.data.cookie).trim()) {
      headers.push({ header: "Cookie", operation: "set", value: String(req.data.cookie).trim() });
    }
    if (chrome.declarativeNetRequest && chrome.declarativeNetRequest.updateSessionRules) {
      const hostSet = new Set();
      [
        req.data.url,
        req.data.audioUrl,
        ...(Array.isArray(req.data.previewUrlList) ? req.data.previewUrlList : []),
        ...(Array.isArray(req.data.videoUrlList) ? req.data.videoUrlList : []),
        ...(Array.isArray(req.data.audioUrlList) ? req.data.audioUrlList : [])
      ].forEach((cand) => {
        if (!cand) return;
        try {
          const h = new URL(cand).hostname.toLowerCase();
          if (h && h !== "127.0.0.1" && h !== "localhost") hostSet.add(h);
        } catch (e) {}
      });
      const rule20001Cond = {
        resourceTypes: ["xmlhttprequest", "media", "image", "other"],
        initiatorDomains: [chrome.runtime.id]
      };
      if (hostSet.size > 0) {
        rule20001Cond.requestDomains = Array.from(hostSet).slice(0, 30);
      } else {
        rule20001Cond.excludedRequestDomains = ["127.0.0.1", "localhost"];
      }
      const rules = [{
        id: 20001,
        priority: 100,
        action: {
          type: "modifyHeaders",
          requestHeaders: headers
        },
        condition: rule20001Cond
      }];
      chrome.declarativeNetRequest.updateSessionRules({
        removeRuleIds: [20001, 20002],
        addRules: rules
      }).then(() => sendResponse({ success: true }))
        .catch((e) => sendResponse({ success: false, error: String(e) }));
      return true;
    }
    sendResponse({ success: false, error: "declarativeNetRequest unavailable" });
    return true;
  }

  if (req.action === "CLEAR_PREVIEW_HEADERS") {
    if (chrome.declarativeNetRequest && chrome.declarativeNetRequest.updateSessionRules) {
      chrome.declarativeNetRequest.updateSessionRules({
        removeRuleIds: [20001, 20002]
      }).then(() => sendResponse({ success: true }))
        .catch((e) => sendResponse({ success: false, error: String(e) }));
      return true;
    }
    sendResponse({ success: true });
    return true;
  }

  if (req.action === "START_SEGMENT_JOB" && req.data) {
    startBackgroundSegmentJob(req.data)
      .then((state) => sendResponse({ success: true, state }))
      .catch((e) => sendResponse({ success: false, error: String(e && e.message ? e.message : e) }));
    return true;
  }

  if (req.action === "CANCEL_SEGMENT_JOB") {
    cancelBackgroundSegmentJob(req.jobKey || req.playlistUrl || req.itemUrl || "");
    sendResponse({ success: true });
    return true;
  }

  if (req.action === "GET_SEGMENT_JOB_STATE") {
    getSegJobStateSnapshot(req.jobKey || req.playlistUrl || req.itemUrl || "")
      .then((state) => sendResponse({ success: true, state, activeCount: activeSegJobs.size }));
    return true;
  }

  if (req.action === "DISMISS_ABNORMAL_DOMAIN") {
    const rawDom = String(req.domain || "").trim().toLowerCase();
    const rootDom = getRootDomainSW(rawDom);
    const until = Date.now() + 3 * 60 * 1000;
    if (rawDom) dismissedAbnormalDomains.set(rawDom, until);
    if (rootDom) dismissedAbnormalDomains.set(rootDom, until);
    chrome.storage.local.remove(["activeAbnormalReports"]).catch(() => {});
    try {
      chrome.action.getBadgeText({}, (badge) => {
        if (badge === "!") {
          chrome.action.setBadgeText({ text: "" });
          chrome.action.setTitle({ title: "星流媒体嗅探器" });
        }
      });
    } catch (e) {}
    sendResponse({ success: true });
    return true;
  }

  if (req.action === "CHECK_CLIENT_STATUS") {
    localFetch("/api/status", { method: "GET" }, 2500)
      .then((r) => r.json())
      .then((data) => {
        if (data && data.language) {
          chrome.storage.local.set({ extension_language: data.language });
        }
        sendResponse({ online: true, data });
      })
      .catch(() => sendResponse({ online: false }));
    return true;
  }

  if (req.action === "DETECT_BROWSER_PROXY") {
    detectBrowserProxy()
      .then((info) => sendResponse(info))
      .catch(() => sendResponse({ mode: "system", proxyUrl: "", label: "跟随系统代理" }));
    return true;
  }

  if (req.action === "PUSH_TO_CLIENT" && req.data) {
    pushTaskToLocalClient(req.data)
      .then((res) => sendResponse(res))
      .catch((err) => sendResponse({ success: false, error: String(err) }));
    return true;
  }
});

function detectBrowserProxy() {
  return new Promise((resolve) => {
    try {
      if (chrome.proxy && chrome.proxy.settings) {
        chrome.proxy.settings.get({ incognito: false }, (config) => {
          if (chrome.runtime.lastError || !config || !config.value) {
            resolve({ mode: "system", proxyUrl: "", label: "跟随系统代理" });
            return;
          }
          const val = config.value;
          let mode = val.mode || "system";
          let proxyUrl = "";
          let label = "跟随系统代理";

          if (val.rules) {
            const p = val.rules.singleProxy || val.rules.proxyForHttps || val.rules.proxyForHttp;
            if (p && p.host) {
              const scheme = (p.scheme || "http").toLowerCase();
              proxyUrl = `${scheme}://${p.host}:${p.port}`;
              mode = "fixed_servers";
              label = `浏览器代理 (${proxyUrl})`;
            }
          } else if (val.pacScript && val.pacScript.url) {
            mode = "pac_script";
            label = `PAC 自动配置脚本 (${val.pacScript.url})`;
          } else if (mode === "direct") {
            label = "直连 (不使用代理)";
          } else if (mode === "system") {
            label = "跟随系统代理配置";
          }
          resolve({ mode, proxyUrl, label, raw: val });
        });
      } else {
        resolve({ mode: "system", proxyUrl: "", label: "跟随系统代理" });
      }
    } catch (e) {
      resolve({ mode: "system", proxyUrl: "", label: "跟随系统代理" });
    }
  });
}

async function pushTaskToLocalClient(taskData) {
  try {
    const browserProxy = await detectBrowserProxy();
    const fillProxy = (item) => {
      const ua = navigator.userAgent;
      const isEdge = /Edg\//i.test(ua);
      item.browserName = isEdge ? "Edge" : (/Firefox\//i.test(ua) ? "Firefox" : "Chrome");
      item.userAgent = item.userAgent || ua;
      if (!item.headers) item.headers = {};
      if (!item.headers["User-Agent"]) {
        item.headers["User-Agent"] = ua;
      }
      if (shouldBypassProxy(item.url)) {
        item.proxy = 'direct';
      } else if (!item.proxy || item.proxy === 'auto' || item.proxy === 'browser') {
        if (browserProxy && browserProxy.proxyUrl) {
          item.proxy = browserProxy.proxyUrl;
        } else if (browserProxy && browserProxy.mode === 'direct') {
          item.proxy = 'direct';
        } else {
          item.proxy = 'auto';
        }
      }
      if (!item.headers.Referer && (item.referer || item.pageUrl)) {
        item.headers.Referer = item.referer || item.pageUrl;
      }
      if (item.headers.Referer && !item.headers.Origin) {
        try {
          const u = new URL(item.headers.Referer);
          item.headers.Origin = u.origin;
        } catch (e) {}
      }
      Object.keys(item.headers).forEach((k) => {
        if (!item.headers[k] || !String(item.headers[k]).trim()) {
          delete item.headers[k];
        }
      });
    };
    if (Array.isArray(taskData)) {
      taskData.forEach(fillProxy);
    } else if (taskData && typeof taskData === 'object') {
      fillProxy(taskData);
    }
  } catch (e) {}

  const clientPort = await getClientPort();

  for (const host of ['127.0.0.1', 'localhost']) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 8000);
    let resp;
    try {
      resp = await fetch(`http://${host}:${clientPort}/api/tasks`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(taskData),
        signal: controller.signal
      });
      clearTimeout(timer);
    } catch (e) {
      clearTimeout(timer);
      // 若请求已发出但等待响应超时，避免重复 POST 到 localhost 或唤起原生 Host 产生重复下载进程
      if (e && e.name === 'AbortError') {
        return { success: false, error: 'PC 客户端响应超时（任务可能已入队，请检查客户端列表，避免重复启动）' };
      }
      continue;
    }
    if (resp.ok) {
      try {
        return await resp.json();
      } catch (e) {
        return { success: true };
      }
    }
    try {
      const errJson = await resp.json();
      return { success: false, error: errJson.error || `HTTP ${resp.status}` };
    } catch (e) {
      return { success: false, error: `HTTP ${resp.status}` };
    }
  }

  return new Promise((resolve) => {
    try {
      // 透传配置端口给 Native Messaging Host，避免自定义端口回退到 18910 误拉起独立 CLI
      const attachPort = (obj) => {
        if (obj && typeof obj === "object" && !obj.serverPort && !obj.clientPort) {
          return { ...obj, serverPort: clientPort };
        }
        return obj;
      };
      const nativePayload = Array.isArray(taskData) ? taskData.map(attachPort) : attachPort(taskData);
      chrome.runtime.sendNativeMessage(
        "com.m3u8.sniffer",
        nativePayload,
        (response) => {
          if (chrome.runtime.lastError) {
            resolve({
              success: false,
              error: chrome.runtime.lastError.message
            });
          } else {
            resolve(response || { success: true });
          }
        }
      );
    } catch (e) {
      resolve({ success: false, error: String(e) });
    }
  });
}

function syncClientLanguage() {
  localFetch("/api/status", { method: "GET" }, 2500)
    .then((r) => r.json())
    .then((data) => {
      if (data && data.language) {
        chrome.storage.local.get(["extension_language"], (res) => {
          if (!res || res.extension_language !== data.language) {
            chrome.storage.local.set({ extension_language: data.language });
          }
        });
      }
    })
    .catch(() => {});
}
setInterval(syncClientLanguage, 15000);
syncClientLanguage();

// 与本地客户端自动同步当前爬取浏览器的完整凭证与最新 Token
// 用户点击“已完成，同步凭证”后的 3 分钟域名冷却表，防止后台子请求立即把验证横幅再次弹出来
const dismissedAbnormalDomains = new Map();

function getRootDomainSW(host) {
  const h = String(host || "").trim().toLowerCase().replace(/^\.+/, "");
  const parts = h.split(".").filter(Boolean);
  if (parts.length <= 2) return h;
  const sld = parts[parts.length - 2];
  const tld = parts[parts.length - 1];
  if (["com", "net", "org", "gov", "edu", "co"].includes(sld) && tld.length === 2 && parts.length >= 3) {
    return parts.slice(-3).join(".");
  }
  return parts.slice(-2).join(".");
}

async function syncBrowserCookiesWithClient() {
  try {
    const res = await localFetch("/api/browser/token-requests", { method: "GET" }, 2000);
    const data = await res.json();
    if (data && data.domains && Array.isArray(data.domains) && data.domains.length > 0 && chrome.cookies) {
      for (const dom of data.domains) {
        try {
          const cks = await chrome.cookies.getAll({ domain: dom });
          if (cks && cks.length > 0) {
            const cookieStr = cks.map((c) => `${c.name}=${c.value}`).join("; ");
            await localFetch(
              "/api/browser/cookies",
              {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                  domain: dom,
                  cookie: cookieStr,
                  browserName: /Edg\//i.test(navigator.userAgent) ? "Edge" : "Chrome",
                  userAgent: navigator.userAgent
                })
              },
              2500
            );
          }
        } catch (e) {}
      }
    }

    // 检查是否有活跃的访问异常/人机验证报告
    try {
      const repRes = await localFetch("/api/browser/abnormal-access", { method: "GET" }, 2000);
      const repData = await repRes.json();
      const nowMs = Date.now();
      const filteredReports = (repData && Array.isArray(repData.reports) ? repData.reports : []).filter((r) => {
        const d = String((r && r.domain) || "").toLowerCase();
        const rd = String((r && r.root_domain) || getRootDomainSW(d)).toLowerCase();
        return nowMs >= (dismissedAbnormalDomains.get(rd) || dismissedAbnormalDomains.get(d) || 0);
      });
      if (filteredReports.length > 0) {
        await chrome.storage.local.set({ activeAbnormalReports: filteredReports });
        chrome.action.setBadgeText({ text: "!" });
        chrome.action.setBadgeBackgroundColor({ color: "#ef4444" });
        chrome.action.setTitle({ title: "星流媒体嗅探器 - ⚠️ 检测到访问异常 / 需人机验证" });
      } else {
        await chrome.storage.local.remove(["activeAbnormalReports"]);
        const badge = await chrome.action.getBadgeText({});
        if (badge === "!") {
          chrome.action.setBadgeText({ text: "" });
          chrome.action.setTitle({ title: "星流媒体嗅探器" });
        }
      }
    } catch (e) {}
  } catch (e) {}
}
setInterval(syncBrowserCookiesWithClient, 4000);

async function injectInlineHlsPlayer(tabId, item) {
  if (!(tabId >= 0)) return { success: false, error: "目标页面已关闭" };
  let targetUrl = item.url;
  let targetAudioUrl = item.audioUrl || "";
  let targetVideoList = Array.isArray(item.videoUrlList) ? item.videoUrlList.slice(0, 8) : [];
  let targetPreviewList = Array.isArray(item.previewUrlList) ? item.previewUrlList.slice(0, 8) : [];
  let targetAudioList = Array.isArray(item.audioUrlList) ? item.audioUrlList.slice(0, 6) : [];
  let proxiedUrl = "";

  const isDouyinInline = isDouyinVodUrl(item.url) || isDouyinSiteUrl(item.pageUrl || "") || Boolean(item.awemeId);

  // 抖音使用原生网页直链直接播放（共享网页会话与 TLS）；其余站点优先注册本地防盗链代理
  if (!isDouyinInline) {
    try {
      const regResp = await localFetch("/api/preview/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          url: item.url,
          audioUrl: item.audioUrl || "",
          previewUrlList: targetPreviewList,
          videoUrlList: targetVideoList,
          audioUrlList: targetAudioList,
          mediaType: item.mediaType || "",
          referer: item.referer || item.pageUrl || "",
          pageUrl: item.pageUrl || "",
          userAgent: item.userAgent || navigator.userAgent,
          cookie: item.cookie || ""
        })
      }, 1800);
      if (regResp && regResp.ok) {
        const regData = await regResp.json();
        if (regData && regData.success && regData.playUrl) {
          proxiedUrl = regData.playUrl;
          targetUrl = regData.playUrl;
          targetPreviewList = [regData.playUrl, ...targetPreviewList];
          if (regData.audioPlayUrl) {
            targetAudioUrl = regData.audioPlayUrl;
            targetAudioList = [regData.audioPlayUrl, ...targetAudioList];
          }
        }
      }
    } catch (e) {}
  } else {
    targetVideoList = rankDouyinUrls([targetUrl, ...targetVideoList]);
    targetAudioList = rankDouyinUrls([targetAudioUrl, ...targetAudioList]);
    if (targetVideoList.length) targetUrl = targetVideoList[0];
    if (targetAudioList.length) targetAudioUrl = targetAudioList[0];
  }

  const isM3u8 = item.mediaType === "m3u8" || /\.m3u8(\?|$)/i.test(targetUrl);

  try {
    if (isM3u8) {
      await chrome.scripting.executeScript({
        target: { tabId },
        world: "MAIN",
        files: ["popup/hls.min.js"]
      });
    }

    await chrome.scripting.executeScript({
      target: { tabId },
      world: "MAIN",
      func: (cfg) => {
        const OLD_ID = "__starstream_inline_preview__";
        const old = document.getElementById(OLD_ID);
        if (old) {
          const oldClose = old.querySelector("[data-ss-close]");
          if (oldClose) {
            try { oldClose.click(); } catch (e) { old.remove(); }
          } else {
            old.remove();
          }
        }

        const box = document.createElement("div");
        box.id = OLD_ID;
        box.style.cssText = "position:fixed;inset:0;z-index:2147483647;background:rgba(0,0,0,.93);display:flex;flex-direction:column;align-items:center;justify-content:center;padding:20px;box-sizing:border-box;";

        const bar = document.createElement("div");
        bar.style.cssText = "width:min(960px,96vw);display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:10px;color:#e4e4e7;font:14px/1.4 system-ui,sans-serif;margin-bottom:10px;";

        const title = document.createElement("span");
        title.style.cssText = "flex:1;min-width:180px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;";
        title.textContent = "星流在线预览 · " + (cfg.title || "视频流");

        const ctrlWrap = document.createElement("div");
        ctrlWrap.style.cssText = "display:flex;align-items:center;gap:8px;flex-wrap:wrap;";

        const speedLabel = document.createElement("span");
        speedLabel.textContent = "倍速";
        speedLabel.style.cssText = "font-size:12px;color:#a1a1aa;";

        const speedSelect = document.createElement("select");
        speedSelect.style.cssText = "background:#27272a;color:#f4f4f5;border:1px solid #3f3f46;border-radius:6px;padding:4px 8px;font-size:12px;cursor:pointer;";
        [0.5, 0.75, 1, 1.25, 1.5, 2, 3, 4, 8, 12, 16].forEach((rate) => {
          const opt = document.createElement("option");
          opt.value = String(rate);
          opt.textContent = rate + "x";
          if (rate === 1) opt.selected = true;
          speedSelect.appendChild(opt);
        });

        const muteBtn = document.createElement("button");
        muteBtn.textContent = "🔊";
        muteBtn.title = "静音切换";
        muteBtn.style.cssText = "background:#27272a;color:#f4f4f5;border:1px solid #3f3f46;border-radius:6px;padding:4px 8px;cursor:pointer;font-size:12px;";

        const volRange = document.createElement("input");
        volRange.type = "range";
        volRange.min = "0";
        volRange.max = "800";
        volRange.value = "100";
        volRange.style.cssText = "width:90px;accent-color:#3b82f6;cursor:pointer;";

        const volText = document.createElement("span");
        volText.textContent = "100%";
        volText.style.cssText = "font-size:12px;color:#a1a1aa;min-width:44px;";

        const boostInp = document.createElement("input");
        boostInp.type = "number";
        boostInp.min = "0";
        boostInp.max = "800";
        boostInp.step = "1";
        boostInp.value = "1";
        boostInp.title = "音频扩大倍数 (最高 800 倍)";
        boostInp.style.cssText = "width:52px;background:#27272a;color:#f4f4f5;border:1px solid #3f3f46;border-radius:6px;padding:3px 5px;font-size:12px;";

        const boostUnit = document.createElement("span");
        boostUnit.textContent = "倍";
        boostUnit.style.cssText = "font-size:12px;color:#a1a1aa;";

        const close = document.createElement("button");
        close.setAttribute("data-ss-close", "1");
        close.textContent = "✕ 关闭";
        close.style.cssText = "flex:none;background:#27272a;color:#f4f4f5;border:1px solid #3f3f46;border-radius:6px;padding:6px 12px;cursor:pointer;font-size:13px;";

        ctrlWrap.appendChild(speedLabel);
        ctrlWrap.appendChild(speedSelect);
        ctrlWrap.appendChild(muteBtn);
        ctrlWrap.appendChild(volRange);
        ctrlWrap.appendChild(volText);
        ctrlWrap.appendChild(boostInp);
        ctrlWrap.appendChild(boostUnit);
        ctrlWrap.appendChild(close);

        bar.appendChild(title);
        bar.appendChild(ctrlWrap);

        const video = document.createElement("video");
        video.controls = true;
        video.autoplay = true;
        video.style.cssText = "width:min(960px,96vw);max-height:76vh;background:#000;border-radius:8px;";

        let inlineGain = null;
        let inlineAudioCtx = null;
        let inlineAudio = null;
        const applyInlineVolume = async (mult) => {
          const m = Math.max(0, Math.min(800, Number(mult)));
          const safeM = Number.isFinite(m) ? m : 1;
          video.muted = safeM === 0;
          if (inlineAudio) inlineAudio.muted = safeM === 0;
          if (safeM <= 1) {
            video.volume = safeM;
            if (inlineAudio) inlineAudio.volume = safeM;
            if (inlineGain) inlineGain.gain.value = 1;
          } else {
            video.volume = 1;
            if (inlineAudio) inlineAudio.volume = 1;
            try {
              const Ctx = window.AudioContext || window.webkitAudioContext;
              if (Ctx && !inlineAudioCtx) {
                inlineAudioCtx = new Ctx();
              }
              if (inlineAudioCtx && inlineAudioCtx.state === "suspended") {
                await inlineAudioCtx.resume().catch(() => {});
              }
              if (inlineAudioCtx && inlineAudioCtx.state === "running" && !inlineGain) {
                const src = inlineAudioCtx.createMediaElementSource(video);
                inlineGain = inlineAudioCtx.createGain();
                src.connect(inlineGain);
                inlineGain.connect(inlineAudioCtx.destination);
              }
              if (inlineGain) inlineGain.gain.value = safeM;
            } catch (e) {}
          }
          const pct = Math.round(safeM * 100);
          volRange.value = String(Math.min(800, pct));
          volText.textContent = safeM > 8 ? `${safeM.toFixed(safeM >= 10 ? 0 : 1)}倍` : `${pct}%`;
          boostInp.value = String(Number(safeM.toFixed(2)));
          muteBtn.textContent = video.muted || safeM === 0 ? "🔇" : "🔊";
        };

        speedSelect.onchange = () => {
          const r = Math.max(0.25, Math.min(16, parseFloat(speedSelect.value) || 1));
          video.playbackRate = r;
          if (inlineAudio) inlineAudio.playbackRate = r;
        };
        volRange.oninput = () => {
          const val = parseInt(volRange.value, 10) || 0;
          applyInlineVolume(val / 100);
        };
        boostInp.onchange = () => {
          applyInlineVolume(parseFloat(boostInp.value) || 0);
        };
        muteBtn.onclick = () => {
          const nextMuted = !video.muted;
          video.muted = nextMuted;
          if (inlineAudio) inlineAudio.muted = nextMuted;
          muteBtn.textContent = nextMuted || video.volume === 0 ? "🔇" : "🔊";
        };

        const status = document.createElement("div");
        status.style.cssText = "width:min(960px,96vw);color:#a1a1aa;font:12px/1.5 system-ui,sans-serif;margin-top:8px;word-break:break-all;";
        status.textContent = cfg.isM3u8
          ? "正在通过网页上下文加载 HLS 流（自动携带本站 Referer / Cookie）…"
          : (cfg.audioUrl ? "正在同步加载双轨音视频流…" : "正在加载媒体直链…");

        box.appendChild(bar);
        box.appendChild(video);
        box.appendChild(status);
        (document.body || document.documentElement).appendChild(box);

        let hls = null;
        if (cfg.isM3u8 && window.Hls && window.Hls.isSupported()) {
          hls = new window.Hls({ enableWorker: true, lowLatencyMode: false });
          hls.loadSource(cfg.url);
          hls.attachMedia(video);
          hls.on(window.Hls.Events.MANIFEST_PARSED, () => {
            status.textContent = "清单解析成功，正在起播…";
            video.play().catch(() => {});
          });
          hls.on(window.Hls.Events.ERROR, (evt, data) => {
            if (data && data.fatal) {
              status.textContent = "播放失败：" + (data.type || "") + " / " + (data.details || "");
            }
          });
        } else if (cfg.isM3u8 && video.canPlayType("application/vnd.apple.mpegurl")) {
          video.src = cfg.url;
          video.play().catch(() => {});
        } else {
          const vCands = Array.from(new Set([...(Array.isArray(cfg.previewUrlList) ? cfg.previewUrlList : []), cfg.url, ...(Array.isArray(cfg.videoUrlList) ? cfg.videoUrlList : [])].filter(Boolean)));
          const aCands = Array.from(new Set([cfg.audioUrl, ...(Array.isArray(cfg.audioUrlList) ? cfg.audioUrlList : [])].filter(Boolean)));
          let vIdx = 0;
          let aIdx = 0;

          if (aCands.length > 0) {
            inlineAudio = document.createElement("audio");
            inlineAudio.preload = "auto";
            inlineAudio.src = aCands[0];
            inlineAudio.onerror = () => {
              if (aIdx + 1 < aCands.length) {
                aIdx++;
                inlineAudio.src = aCands[aIdx];
              }
            };
            video.onplay = () => {
              try {
                if (Math.abs(inlineAudio.currentTime - video.currentTime) > 0.35) {
                  inlineAudio.currentTime = video.currentTime;
                }
                inlineAudio.playbackRate = video.playbackRate || 1;
                inlineAudio.play().catch(() => {});
              } catch (e) {}
            };
            video.onpause = () => { try { inlineAudio.pause(); } catch (e) {} };
            video.onwaiting = () => { try { inlineAudio.pause(); } catch (e) {} };
            video.onseeking = () => { try { inlineAudio.currentTime = video.currentTime; } catch (e) {} };
            video.onratechange = () => { try { inlineAudio.playbackRate = video.playbackRate || 1; } catch (e) {} };
          }

          const loadCand = (idx) => {
            vIdx = idx;
            status.textContent = idx > 0 ? `主源加载受限，自动切换备用线路 (${idx + 1}/${vCands.length})...` : (aCands.length ? "正在同步加载双轨音视频流…" : "正在加载媒体直链…");
            video.src = vCands[idx];
            video.play().catch(() => {});
          };
          video.onplaying = () => {
            status.textContent = aCands.length ? "▶ 网页内双轨同步播放中" : "▶ 网页内播放中";
            if (inlineAudio) {
              try {
                if (Math.abs(inlineAudio.currentTime - video.currentTime) > 0.35) {
                  inlineAudio.currentTime = video.currentTime;
                }
                inlineAudio.playbackRate = video.playbackRate || 1;
                inlineAudio.play().catch(() => {});
              } catch (e) {}
            }
          };
          video.onerror = () => {
            if (vIdx + 1 < vCands.length) {
              loadCand(vIdx + 1);
            } else {
              status.textContent = "❌ 网页内播放失败（可能为浏览器不支持该编码或临时分片流，建议直接点击下载）";
              if (inlineAudio) { try { inlineAudio.pause(); } catch (e) {} }
            }
          };
          loadCand(0);
        }

        close.onclick = () => {
          try { if (hls) hls.destroy(); } catch (e) {}
          try { video.pause(); } catch (e) {}
          try { if (inlineAudio) { inlineAudio.pause(); inlineAudio.removeAttribute("src"); } } catch (e) {}
          try { if (inlineAudioCtx) inlineAudioCtx.close().catch(() => {}); } catch (e) {}
          inlineAudioCtx = null;
          inlineGain = null;
          box.remove();
        };
      },
      args: [{
        url: targetUrl,
        audioUrl: targetAudioUrl,
        previewUrlList: targetPreviewList,
        videoUrlList: targetVideoList,
        audioUrlList: targetAudioList,
        title: item.pageTitle || item.title || "",
        isM3u8
      }]
    });

    return { success: true, proxiedUrl };
  } catch (e) {
    return { success: false, error: String(e) };
  }
}


// ==================== 后台持久分片下载 / 解密 / 合成引擎 (支持多网站独立并发，互不占用) ====================
const activeSegJobs = new Map(); // jobKey -> job
const MAX_CONCURRENT_SEG_JOBS = 4;
const usedSegDnrRuleIds = new Set();
const SEG_JOB_DB_NAME = "StarStreamOfflineSegDB";
const SEG_JOB_STORE_NAME = "chunks";
let segKeepaliveTimer = null;

function normalizeSegJobKey(rawUrl) {
  const s = String(rawUrl || "").trim();
  if (!s) return "";
  try {
    const u = new URL(s);
    u.hash = "";
    return u.toString();
  } catch (e) {
    return s.split("#")[0];
  }
}

function allocSegDnrRuleId() {
  for (let id = 20100; id < 20200; id++) {
    if (!usedSegDnrRuleIds.has(id)) {
      usedSegDnrRuleIds.add(id);
      return id;
    }
  }
  return 20199;
}

function ensureSegKeepalive() {
  if (segKeepaliveTimer) return;
  segKeepaliveTimer = setInterval(() => {
    if (activeSegJobs.size === 0) {
      clearInterval(segKeepaliveTimer);
      segKeepaliveTimer = null;
      return;
    }
    try { chrome.runtime.getPlatformInfo(() => {}); } catch (e) {}
  }, 20000);
}

function collectJobDomains(cfg) {
  const set = new Set();
  const addUrl = (u) => {
    if (!u || typeof u !== "string") return;
    try {
      const h = new URL(u).hostname;
      if (h && h !== "127.0.0.1" && h !== "localhost") set.add(h.toLowerCase());
    } catch (e) {}
  };
  addUrl(cfg.playlistUrl);
  addUrl(cfg.mapUrl);
  if (cfg.item) addUrl(cfg.item.url);
  const slice = Array.isArray(cfg.slice) ? cfg.slice : [];
  for (const s of slice) {
    if (s && s.url) addUrl(s.url);
    if (s && s.key && s.key.keyUrl) addUrl(s.key.keyUrl);
    if (set.size >= 40) break;
  }
  return Array.from(set);
}

function openSegJobDbSW() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(SEG_JOB_DB_NAME, 1);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(SEG_JOB_STORE_NAME)) {
        db.createObjectStore(SEG_JOB_STORE_NAME);
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error || new Error("IndexedDB open failed"));
  });
}

function idbPutChunkSW(db, key, uint8Arr) {
  return new Promise((resolve, reject) => {
    const tx = db.transaction(SEG_JOB_STORE_NAME, "readwrite");
    const copyBuf = uint8Arr.buffer.slice(uint8Arr.byteOffset, uint8Arr.byteOffset + uint8Arr.byteLength);
    tx.objectStore(SEG_JOB_STORE_NAME).put(copyBuf, key);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error || new Error("IndexedDB put failed"));
  });
}

let creatingOffscreenPromise = null;

async function ensureOffscreenDocument() {
  if (!chrome.offscreen) throw new Error("当前浏览器不支持 chrome.offscreen");
  if (typeof chrome.offscreen.hasDocument === "function") {
    const exists = await chrome.offscreen.hasDocument();
    if (exists) return;
  }
  if (!creatingOffscreenPromise) {
    creatingOffscreenPromise = chrome.offscreen.createDocument({
      url: "offscreen.html",
      reasons: ["BLOBS", "USER_MEDIA", "AUDIO_PLAYBACK"],
      justification: "Merge offline video/audio segments and boost tab media audio gain"
    }).finally(() => {
      creatingOffscreenPromise = null;
    });
  }
  await creatingOffscreenPromise;
}

async function applySessionRequestHeaders(itemData, ruleId = 20001, requestDomains = null) {
  const referer = String((itemData && (itemData.referer || itemData.pageUrl)) || "").trim();
  let origin = "";
  if (referer) {
    try { origin = new URL(referer).origin; } catch (e) {}
  }
  const headers = [
    { header: "User-Agent", operation: "set", value: (itemData && itemData.userAgent) || navigator.userAgent }
  ];
  if (referer) headers.push({ header: "Referer", operation: "set", value: referer });
  if (origin && origin !== "null") headers.push({ header: "Origin", operation: "set", value: origin });
  if (itemData && itemData.cookie) headers.push({ header: "Cookie", operation: "set", value: itemData.cookie });
  if (chrome.declarativeNetRequest && chrome.declarativeNetRequest.updateSessionRules) {
    const condition = {
      resourceTypes: ["xmlhttprequest", "media", "image", "other"],
      initiatorDomains: [chrome.runtime.id]
    };
    if (Array.isArray(requestDomains) && requestDomains.length > 0) {
      condition.requestDomains = requestDomains;
    } else {
      condition.excludedRequestDomains = ["127.0.0.1", "localhost"];
    }
    await chrome.declarativeNetRequest.updateSessionRules({
      removeRuleIds: [ruleId],
      addRules: [{
        id: ruleId,
        priority: ruleId === 20001 ? 100 : 120,
        action: { type: "modifyHeaders", requestHeaders: headers },
        condition
      }]
    }).catch(() => {});
  }
}

async function clearSessionRequestHeaders(ruleId = 20001) {
  if (chrome.declarativeNetRequest && chrome.declarativeNetRequest.updateSessionRules) {
    await chrome.declarativeNetRequest.updateSessionRules({ removeRuleIds: [ruleId] }).catch(() => {});
  }
  if (ruleId !== 20001) usedSegDnrRuleIds.delete(ruleId);
}

function unwrapMediaBytesSW(uint8) {
  if (!uint8 || uint8.length < 16) return uint8;
  if (uint8[0] === 0x89 && uint8[1] === 0x50 && uint8[2] === 0x4E && uint8[3] === 0x47) {
    for (let i = 8; i < uint8.length - 8; i++) {
      if (uint8[i] === 0x49 && uint8[i + 1] === 0x45 && uint8[i + 2] === 0x4E && uint8[i + 3] === 0x44) {
        return uint8.subarray(i + 8);
      }
    }
  }
  if ((uint8[0] === 0xFF && uint8[1] === 0xD8 && uint8[2] === 0xFF) ||
      (uint8[0] === 0x47 && uint8[1] === 0x49 && uint8[2] === 0x46)) {
    const lim = Math.min(uint8.length - 377, 4096);
    for (let p = 2; p < lim; p++) {
      if (uint8[p] === 0x47 && uint8[p + 188] === 0x47 && uint8[p + 376] === 0x47) {
        return uint8.subarray(p);
      }
    }
  }
  return uint8;
}

async function decryptAes128SW(uint8, keyBuf, ivHex, seqNum) {
  if (!keyBuf || !uint8 || uint8.length < 16) return uint8;
  const iv = new Uint8Array(16);
  if (ivHex) {
    const clean = ivHex.toLowerCase().replace(/^0x/, "").padStart(32, "0").slice(0, 32);
    for (let i = 0; i < 16; i++) iv[i] = parseInt(clean.substr(i * 2, 2), 16);
  } else {
    let n = seqNum;
    for (let i = 15; i >= 0; i--) {
      iv[i] = n & 0xff;
      n = Math.floor(n / 256);
    }
  }
  const cryptoKey = await crypto.subtle.importKey("raw", keyBuf, { name: "AES-CBC" }, false, ["decrypt"]);
  const alignedLen = uint8.length - (uint8.length % 16);
  const plainBuf = await crypto.subtle.decrypt({ name: "AES-CBC", iv }, cryptoKey, uint8.subarray(0, alignedLen));
  return new Uint8Array(plainBuf);
}

function serializeSegJob(job) {
  if (!job) return { running: false, status: "idle", percent: 0, statusText: "" };
  return {
    running: job.running,
    aborted: job.aborted,
    jobKey: job.jobKey,
    sessionId: job.sessionId,
    playlistUrl: job.playlistUrl,
    itemUrl: job.itemUrl || job.playlistUrl,
    outName: job.outName,
    percent: job.percent,
    done: job.done,
    total: job.total,
    status: job.status,
    statusText: job.statusText
  };
}

let segStateWriteQueue = Promise.resolve();

function broadcastSegJobState(stateObj) {
  if (stateObj && stateObj.jobKey) {
    segStateWriteQueue = segStateWriteQueue.then(async () => {
      try {
        const res = await chrome.storage.local.get("segJobStates");
        const map = (res && res.segJobStates && typeof res.segJobStates === "object") ? res.segJobStates : {};
        map[stateObj.jobKey] = stateObj;
        const keys = Object.keys(map);
        if (keys.length > 12) {
          for (const k of keys.slice(0, keys.length - 12)) {
            if (!activeSegJobs.has(k)) delete map[k];
          }
        }
        await chrome.storage.local.set({ segJobStates: map, segJobState: stateObj });
      } catch (e) {}
    });
  } else {
    segStateWriteQueue = segStateWriteQueue.then(() => chrome.storage.local.set({ segJobState: stateObj }).catch(() => {}));
  }
  try {
    chrome.runtime.sendMessage({ action: "SEGMENT_JOB_UPDATE", state: stateObj }, () => {
      void chrome.runtime.lastError;
    });
  } catch (e) {}
}

function findMatchingActiveJob(keyOrUrl) {
  const norm = normalizeSegJobKey(keyOrUrl);
  if (!norm) return null;
  if (activeSegJobs.has(norm)) return activeSegJobs.get(norm);
  for (const job of activeSegJobs.values()) {
    if (job.playlistUrl === norm || job.itemUrl === norm) return job;
  }
  return null;
}

async function getSegJobStateSnapshot(keyOrUrl = "") {
  const norm = normalizeSegJobKey(keyOrUrl);
  if (norm) {
    const active = findMatchingActiveJob(norm);
    if (active) return serializeSegJob(active);
    const res = await chrome.storage.local.get("segJobStates").catch(() => ({}));
    const map = (res && res.segJobStates && typeof res.segJobStates === "object") ? res.segJobStates : {};
    let st = map[norm] || null;
    if (!st) {
      for (const cand of Object.values(map)) {
        if (cand && cand.playlistUrl === norm) {
          st = cand;
          break;
        }
      }
    }
    if (st) {
      // 若 Service Worker 重启导致内存 activeSegJobs 已清空，自动修正卡死的 running: true 状态，避免按钮永久禁用
      if (st.running) {
        const fixed = { ...st, running: false, status: "interrupted", statusText: "后台任务因扩展休眠/重启已中断，可重新开始" };
        broadcastSegJobState(fixed);
        return fixed;
      }
      return st;
    }
    return { running: false, status: "idle", percent: 0, statusText: "", jobKey: norm };
  }
  // 无参数调用时优先返回空 idle，避免把 A 网站的任务误显示在 B 网站弹窗中
  return { running: false, status: "idle", percent: 0, statusText: "" };
}

function cancelBackgroundSegmentJob(keyOrUrl = "") {
  const target = keyOrUrl ? findMatchingActiveJob(keyOrUrl) : null;
  if (target && target.running) {
    target.aborted = true;
    target.running = false;
    target.status = "cancelled";
    target.statusText = "正在取消后台分片下载...";
    broadcastSegJobState({
      ...serializeSegJob(target),
      running: false,
      aborted: true,
      status: "cancelled",
      statusText: "已取消分片下载"
    });
  } else if (keyOrUrl) {
    const norm = normalizeSegJobKey(keyOrUrl);
    broadcastSegJobState({
      running: false,
      aborted: true,
      jobKey: norm,
      playlistUrl: norm,
      percent: 0,
      status: "cancelled",
      statusText: "已取消分片下载"
    });
  }
}

async function startBackgroundSegmentJob(cfg) {
  const itemData = cfg.item || {};
  const videoUrl = String(cfg.playlistUrl || itemData.url || "");
  const itemUrl = String(itemData.url || videoUrl);
  const jobKey = normalizeSegJobKey(cfg.jobKey || videoUrl || itemUrl);
  const existing = findMatchingActiveJob(jobKey);
  if (existing && existing.running) {
    throw new Error("当前视频已有分片下载任务正在后台运行，请等待完成或先点击取消");
  }
  if (activeSegJobs.size >= MAX_CONCURRENT_SEG_JOBS) {
    throw new Error(`同时进行的分片下载已达上限 (${MAX_CONCURRENT_SEG_JOBS} 个)，请等待其中一项完成后再试`);
  }
  const slice = Array.isArray(cfg.slice) ? cfg.slice : [];
  if (!slice.length) throw new Error("没有可下载的分片");

  const sessionId = cfg.sessionId || ("ext_" + Date.now() + "_" + Math.floor(Math.random() * 1000));
  const targetFolder = String(cfg.targetFolder || "").trim();
  const totalPlaylistCount = Number(cfg.totalPlaylistCount) || slice.length;
  const clientPort = Number(cfg.clientPort) || 18910;
  const baseTitle = String(cfg.baseTitle || cfg.outName || "video").replace(/[\\/*?:"<>|]/g, "_").trim() || "video";
  const outName = String(cfg.outName || baseTitle).replace(/[\\/*?:"<>|]/g, "_").trim() || baseTitle;
  const segmentsOnly = Boolean(cfg.segmentsOnly);
  const transcode = Boolean(cfg.transcode);
  const mergeScope = String(cfg.mergeScope || "with_existing");
  const keepSegments = segmentsOnly || Boolean(cfg.keepSegments);
  const mapUrl = cfg.mapUrl || "";
  const total = slice.length;
  const folderQuery = `&video_url=${encodeURIComponent(videoUrl)}&title=${encodeURIComponent(baseTitle)}&total_segments=${totalPlaylistCount}`
    + (targetFolder ? `&target_folder=${encodeURIComponent(targetFolder)}` : "");

  const dnrRuleId = allocSegDnrRuleId();
  const jobDomains = collectJobDomains(cfg);

  const job = {
    running: true,
    aborted: false,
    jobKey,
    dnrRuleId,
    sessionId,
    playlistUrl: videoUrl,
    itemUrl,
    outName,
    percent: 0,
    done: 0,
    total,
    status: "running",
    statusText: "正在后台初始化分片下载..."
  };
  activeSegJobs.set(jobKey, job);
  ensureSegKeepalive();

  const publish = (patch = {}) => {
    Object.assign(job, patch);
    broadcastSegJobState(serializeSegJob(job));
  };
  publish();

  let db = null;
  try {
    let serverOnline = false;
    try {
      const stRes = await localFetch("/api/status", { method: "GET" }, 2200);
      serverOnline = stRes.ok;
    } catch (e) {}

    await applySessionRequestHeaders(itemData, dnrRuleId, jobDomains);
    if (!serverOnline) {
      db = await openSegJobDbSW();
    }

    let hasInit = false;
    if (mapUrl) {
      publish({ statusText: "后台正在拉取 fMP4 初始化头部..." });
      const mr = await fetch(mapUrl, { credentials: "omit" });
      if (mr.ok) {
        const initBuf = unwrapMediaBytesSW(new Uint8Array(await mr.arrayBuffer()));
        hasInit = true;
        if (serverOnline) {
          await fetch(`http://127.0.0.1:${clientPort}/api/segments/session/upload?session_id=${encodeURIComponent(sessionId)}&index=0&is_init=1${folderQuery}`, {
            method: "POST",
            body: initBuf
          });
        } else if (db) {
          await idbPutChunkSW(db, `${sessionId}_init`, initBuf);
        }
      }
    }

    const keyCache = new Map();
    for (const seg of slice) {
      if (job.aborted) break;
      if (seg.key && seg.key.method === "AES-128" && seg.key.keyUrl && !keyCache.has(seg.key.keyUrl)) {
        publish({ statusText: "后台正在拉取 AES-128 解密密钥..." });
        const kr = await fetch(seg.key.keyUrl, { credentials: "omit" });
        if (!kr.ok) throw new Error("无法拉取 AES-128 密钥");
        keyCache.set(seg.key.keyUrl, await kr.arrayBuffer());
      }
    }

    let done = 0;
    let nextCursor = 0;
    const discGroups = {};

    async function worker() {
      while (!job.aborted) {
        const i = nextCursor++;
        if (i >= total) return;
        const seg = slice[i];
        discGroups[String(seg.index)] = seg.discGroup || 0;

        let bytes = null;
        for (let retry = 0; retry < 3; retry++) {
          if (job.aborted) return;
          try {
            const fOpts = { credentials: "omit" };
            if (seg.byteRange) {
              fOpts.headers = { Range: `bytes=${seg.byteRange[0]}-${seg.byteRange[1]}` };
            }
            const r = await fetch(seg.url, fOpts);
            if (r.ok) {
              let raw = new Uint8Array(await r.arrayBuffer());
              if (seg.byteRange && r.status === 200 && raw.length > seg.byteRange[1]) {
                raw = raw.subarray(seg.byteRange[0], seg.byteRange[1] + 1);
              }
              raw = unwrapMediaBytesSW(raw);
              if (seg.key && seg.key.method === "AES-128" && seg.key.keyUrl) {
                raw = await decryptAes128SW(raw, keyCache.get(seg.key.keyUrl), seg.key.iv, seg.seq);
              }
              bytes = raw;
              break;
            }
          } catch (err) {}
          await new Promise((r) => setTimeout(r, 600));
        }
        if (job.aborted) return;
        if (!bytes) {
          job.aborted = true;
          job.running = false;
          throw new Error(`分片 #${seg.index} 下载失败`);
        }

        if (serverOnline) {
          const up = await fetch(
            `http://127.0.0.1:${clientPort}/api/segments/session/upload?session_id=${encodeURIComponent(sessionId)}&index=${seg.index}&is_init=0${folderQuery}`,
            { method: "POST", body: bytes }
          );
          if (!up.ok) {
            job.aborted = true;
            job.running = false;
            throw new Error(`本地写入分片 #${seg.index} 失败`);
          }
        } else if (db) {
          await idbPutChunkSW(db, `${sessionId}_${i}`, bytes);
        }

        if (job.aborted) return;
        done++;
        const pct = Math.round((done / total) * (serverOnline ? 88 : 96));
        publish({
          done,
          percent: pct,
          statusText: `后台下载分片中 (关闭弹窗不中断): ${done}/${total} (${pct}%)`
        });
      }
    }

    const workers = [];
    const concurrency = Math.min(4, total);
    for (let w = 0; w < concurrency; w++) workers.push(worker());
    const results = await Promise.allSettled(workers);
    const rejected = results.find((r) => r.status === "rejected");
    if (rejected) {
      job.aborted = true;
      job.running = false;
      throw rejected.reason;
    }

    if (job.aborted) {
      publish({ running: false, status: "cancelled", statusText: "已取消分片下载" });
      return job;
    }

    if (serverOnline) {
      publish({
        percent: 92,
        statusText: segmentsOnly
          ? "分片拉取完毕，正在保存至本视频分片目录（不合并）..."
          : `分片拉取完毕，正在本地调用 FFmpeg ${transcode ? "转码" : "封装"}合成为完整 MP4...`
      });
      const expectedDur = slice.reduce((acc, s) => acc + (s.duration || 0), 0);
      const uploadedIndices = slice.map((s) => s.index).filter((x) => Number(x) > 0);
      const mRes = await fetch(`http://127.0.0.1:${clientPort}/api/segments/session/merge`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: sessionId,
          target_folder: targetFolder,
          video_url: videoUrl,
          base_title: baseTitle,
          output_name: outName,
          transcode,
          segments_only: segmentsOnly,
          merge_scope: mergeScope,
          keep_segments: keepSegments,
          total_playlist_count: totalPlaylistCount,
          uploaded_indices: uploadedIndices,
          disc_groups: discGroups,
          expected_duration: expectedDur
        })
      });
      const mData = await mRes.json();
      if (!mRes.ok || !mData.success) {
        throw new Error(mData.error || "本地分片处理失败");
      }
      if (mData.segments_only) {
        const missNote = mData.missing_ranges ? ` · 仍缺: ${mData.missing_ranges}` : " · 全部齐备";
        publish({
          running: false,
          percent: 100,
          status: "done",
          statusText: `✅ 已保存分片至 ${mData.folder_name} (${mData.file_count || done}片${missNote}，未合并)`
        });
      } else {
        const scopeLabel = mData.merge_scope === "current_only" ? "本次分片" : "含历史分片共";
        publish({
          running: false,
          percent: 100,
          status: "done",
          statusText: `✅ 合成完成 (${scopeLabel}${mData.merged_count || done}片): ${mData.filename} (${mData.duration_str || ""} · ${mData.size_formatted || ""})`
        });
      }
    } else if (segmentsOnly) {
      publish({ percent: 97, statusText: "客户端离线，仅分片模式正在逐个导出原始分片文件（不合并）..." });
      await ensureOffscreenDocument();
      const ext = hasInit ? "m4s" : "ts";
      const mimeType = hasInit ? "video/iso.segment" : "video/mp2t";
      const indices = slice.map((s) => s.index);
      const chunkRes = await chrome.runtime.sendMessage({
        action: "OFFSCREEN_BUILD_SINGLE_CHUNKS",
        sessionId,
        total,
        hasInit,
        indices,
        mimeType
      });
      if (!chunkRes || !chunkRes.ok || !Array.isArray(chunkRes.items)) {
        throw new Error((chunkRes && chunkRes.error) || "离线仅分片导出失败");
      }
      for (const it of chunkRes.items) {
        const fname = it.isInit
          ? `${outName}_segments/init_map.mp4`
          : `${outName}_segments/segment_${String(Math.max(0, Number(it.index) - 1)).padStart(5, "0")}.${ext}`;
        await chrome.downloads.download({
          url: it.url,
          filename: fname,
          saveAs: false,
          conflictAction: "overwrite"
        });
      }
      publish({
        running: false,
        percent: 100,
        status: "done",
        statusText: `✅ 已将 ${done} 个分片分别导出到 下载/${outName}_segments/（未合并）`
      });
    } else {
      publish({ percent: 97, statusText: "客户端离线，正在后台 Offscreen 引擎拼装并导出文件..." });
      await ensureOffscreenDocument();
      const ext = hasInit ? "mp4" : "ts";
      const mimeType = hasInit ? "video/mp4" : "video/mp2t";
      const buildRes = await chrome.runtime.sendMessage({
        action: "OFFSCREEN_BUILD_BLOB",
        sessionId,
        total,
        hasInit,
        mimeType
      });
      if (!buildRes || !buildRes.ok || !buildRes.blobUrl) {
        throw new Error((buildRes && buildRes.error) || "离线 Offscreen 合成 Blob 失败");
      }
      await chrome.downloads.download({
        url: buildRes.blobUrl,
        filename: `${outName}.${ext}`,
        saveAs: false
      });
      publish({
        running: false,
        percent: 100,
        status: "done",
        statusText: `✅ 已后台导出 ${outName}.${ext} 到默认下载目录`
      });
    }
  } catch (e) {
    job.aborted = true;
    job.running = false;
    publish({
      running: false,
      status: "error",
      statusText: `❌ 错误: ${e && e.message ? e.message : e}`
    });
  } finally {
    if (db) {
      // 取消或失败时清理本会话尚未被 Offscreen 消费的离线分块，防止 IndexedDB 泄漏
      if (job.aborted || job.status === "error") {
        try {
          const tx = db.transaction(SEG_JOB_STORE_NAME, "readwrite");
          const store = tx.objectStore(SEG_JOB_STORE_NAME);
          if (hasInit) store.delete(`${sessionId}_init`);
          for (let k = 0; k < total; k++) store.delete(`${sessionId}_${k}`);
          await new Promise((res) => {
            tx.oncomplete = () => res();
            tx.onerror = () => res();
            tx.onabort = () => res();
          });
        } catch (e) {}
      }
      try { db.close(); } catch (e) {}
    }
    await clearSessionRequestHeaders(dnrRuleId);
    if (activeSegJobs.get(jobKey) === job) {
      activeSegJobs.delete(jobKey);
    }
    if (activeSegJobs.size === 0 && segKeepaliveTimer) {
      clearInterval(segKeepaliveTimer);
      segKeepaliveTimer = null;
    }
  }
  return job;
}
