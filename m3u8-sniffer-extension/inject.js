// inject.js - CatCatch In-Page Deep Media Sniffer & DOM Engine (猫抓同款深度媒体嗅探与多源挂载核心)
(function () {
  'use strict';
  if (window.__CATCATCH_INJECTED__) return;
  window.__CATCATCH_INJECTED__ = true;

  // 1. 媒体核心正则定义（严格对齐真实流媒体特征，避免误抓 HTML/JSON/图片/清单图标）
  const PLAYLIST_REGEX = /\.(m3u8|mpd)(\?|#|$)/i;
  const AUDIO_REGEX = /\.(mp3|m4a|aac|wav|ogg|flac|opus)(\?|#|$)|302\d{2}\.m4s|mime(?:_type)?=audio|media[_-]type=audio|\/audio\/tos\/|\/media-audio-|vtype=audio|\/ies-music\/|douyinstatic\.com.*\.(mp3|m4a)/i;
  const MEDIA_REGEX = /\.(m3u8|mpd|mp4|webm|flv|f4v|mkv|avi|mov|wmv|mp3|m4a|aac|wav|ogg|flac|opus)(\?|#|$)/i;
  const SHORT_VIDEO_CDN_REGEX = /(douyinvod\.com|bytevcloudvod\.com|(?:douyin|iesdouyin|snssdk)\.com\/aweme\/v\d+\/play|kwaicdn\.com|kwimgs\.com|yximgs\.com|(?:bilivideo\.(?:com|cn)|mountaintoys\.cn|szbdyd\.com|\/upgcxcode\/).*?\.(m4s|mp4|flv)|googlevideo\.com\/videoplayback)/i;
  const STREAM_KEYWORD_REGEX = /((\.m3u8|\.mpd|\.flv|\.mp4|\.m4s|\/playlist\.m3u8|\/master\.m3u8)([\?&#\/]|$))/i;
  const NOISE_MEDIA_URL_REGEX = /(\.(jpg|jpeg|png|webp|avif|gif|svg|ico|css|js|jsx|ts|tsx|json|xml|html|htm|php|asp|woff2?|ttf|eot|otf|wasm|vtt|srt|ass)(\?|#|$))|(\/(manifest\.json|bvc_preview|preview[-_]?(?:video|clip|img)?|thumb(?:nail)?s?|storyboard|sprite|poster|avatar|emoji|sticker|loading|hover[-_]?(?:video|preview)?|teaser|watermark|promo|banner[-_]?video|telemetry|analytics|beacon|metrics|tracking|heartbeat|logview|report)\b)|([-_.](?:thumb|preview|poster|sprite)\.(?:mp4|webm|m4s)(\?|#|$)|\.gif\.mp4(\?|#|$))/i;
  const AD_HOST_OR_PATH_REGEX = /(?:^|\/\/|\.)(googleads|doubleclick|popads|jads\.co|juicyads\.com|exosrv\.com|exoclick\.com|91selfie\.com|xo4ivo\.com|1rrl4h\.com|l5ass3\.com)(?:\/|:|$)|(?:\/|\b)(preroll|midroll|postroll|vpaid|adjump|ad_video|video_ad)(?:\/|\.|\?|$)/i;

  function isDecorativeOrPreviewMediaEl(el) {
    try {
      if (!el || el.nodeType !== 1) return false;
      const tag = (el.tagName || '').toLowerCase();
      if (tag !== 'video' && tag !== 'audio') return false;
      if (tag === 'video') {
        const rect = typeof el.getBoundingClientRect === 'function' ? el.getBoundingClientRect() : null;
        if (rect && rect.width > 0 && rect.height > 0 && (rect.width < 120 || rect.height < 80)) {
          return true;
        }
        if (el.loop && el.muted && (!Number.isFinite(el.duration) || el.duration < 8)) {
          return true;
        }
        const cls = `${el.className || ''} ${el.id || ''} ${el.parentElement ? (el.parentElement.className || '') : ''}`;
        if (el.muted && el.paused && /(?:^|[\s_-])(ad|ads|banner|promo|thumb|preview|poster|hover|avatar|cover)(?:$|[\s_-])/i.test(cls)) {
          return true;
        }
      }
    } catch (e) {}
    return false;
  }

  function isDouyinSite() {
    try {
      return /(?:^|\.)(douyin|iesdouyin)\.com$/i.test(window.location.hostname || '');
    } catch (e) {
      return false;
    }
  }

  function isDouyinVodUrl(url) {
    if (!url) return false;
    return /(douyinvod\.com|bytevcloudvod\.com|bytevod\.com|bytecdn\.cn|zjcdn\.com|amemv\.com|dy\.ixigua\.com|(?:douyin|iesdouyin|snssdk)\.com\/aweme\/v\d+\/play)/i.test(url);
  }

  function isDouyinAudioUrl(url) {
    if (!url) return false;
    return /(mime(?:_type)?=audio|media[_-]type=audio|\/audio\/tos\/|\/media-audio-|vtype=audio|\/ies-music\/)/i.test(url);
  }

  function isBiliSite() {
    try {
      return /(?:^|\.)bilibili\.com$/i.test(window.location.hostname || '');
    } catch (e) {
      return false;
    }
  }

  function isYouTubeSite() {
    try {
      return /(?:^|\.)(youtube\.com|youtube-nocookie\.com)$|^youtu\.be$/i.test(window.location.hostname || '');
    } catch (e) {
      return false;
    }
  }

  function isYouTubeVodUrl(url) {
    if (!url || typeof url !== 'string') return false;
    return /googlevideo\.com\/videoplayback/i.test(url);
  }

  function sanitizeYouTubeStreamUrl(rawUrl) {
    if (!rawUrl || typeof rawUrl !== 'string') return rawUrl;
    if (!isYouTubeVodUrl(rawUrl)) return rawUrl;
    try {
      const p = new URL(rawUrl, window.location.href);
      p.searchParams.delete('range');
      p.searchParams.delete('rn');
      p.searchParams.delete('rbuf');
      return p.toString();
    } catch (e) {
      return rawUrl;
    }
  }

  function isBiliPreviewUrl(u) {
    if (!u) return false;
    const clean = String(u).split('#')[0].split('?')[0];
    return /_qe\d+(?:-\d+)?-\d+\.m4s$/i.test(clean) || /\/(?:bvc_preview|cm_preview)\b/i.test(clean);
  }

  function isLikelyNoiseUrl(u) {
    if (!u) return true;
    const clean = String(u).split('#')[0];
    const pathPart = clean.split('?')[0];
    if (/\.(html?|php|asp|aspx|jsp|json|xml|css|js|jsx|mjs|tsx?|jpg|jpeg|png|webp|avif|gif|svg|ico|bmp|woff2?|ttf|eot|otf|wasm)(\?|#|$)/i.test(pathPart)) return true;
    if (isBiliPreviewUrl(clean)) return true;
    if (PLAYLIST_REGEX.test(clean) || isBiliDashUrl(clean) || isDouyinVodUrl(clean)) return false;
    return NOISE_MEDIA_URL_REGEX.test(clean);
  }

  function guessMediaType(url) {
    if (PLAYLIST_REGEX.test(url)) return 'm3u8';
    if (AUDIO_REGEX.test(url) || isDouyinAudioUrl(url)) return 'audio';
    return 'video';
  }

  function isBiliDashUrl(url) {
    if (!url || typeof url !== 'string') return false;
    const clean = url.split('#')[0];
    const pathPart = clean.split('?')[0];
    if (/\.(html?|php|asp|aspx|jsp|json|xml|css|js|jsx|mjs|tsx?|jpg|jpeg|png|webp|avif|gif|svg|ico|bmp|woff2?|ttf|eot|otf|wasm)(\?|#|$)/i.test(pathPart)) return false;
    return /(?:(?:bilivideo\.(?:com|cn)|mountaintoys\.cn|szbdyd\.com|hdslb\.com|akamaized\.net).*?(?:\.(?:m4s|mp4|flv)(?:\?|#|$)|\/upgcxcode\/|\bgen=playurlv3\b)|\/upgcxcode\/\d+\/\d+\/\d+.*?\.(?:m4s|mp4|flv)|\b\d{6,14}(?:_[a-z0-9]+)?(?:-\d+)?-\d{2,6}\.m4s(?:\?|#|$))/i.test(clean);
  }

  function extractBiliCidFromUrl(u) {
    if (!u || typeof u !== 'string') return '';
    const clean = u.split('#')[0].split('?')[0];
    const m1 = clean.match(/(\d{6,14})(?:_[a-z0-9]+)?(?:-\d+)?-\d{2,6}\.m4s$/i);
    if (m1) return m1[1];
    const m2 = clean.match(/\/upgcxcode\/\d+\/\d+\/(\d{6,14})\//i);
    if (m2) return m2[1];
    return '';
  }

  let biliCurrentPageState = { bvid: '', p: '1', activeCid: '', authoritative: false };
  const biliPlayUrlCache = new Map(); // bvid_low -> { dash, durl, apiUrl, ts }
  function syncBiliPageContextFromDom() {
    if (!isBiliSite()) return biliCurrentPageState;
    let curBvid = '';
    let curP = '1';
    try {
      const mBv = (window.location.pathname || '').match(/\/video\/(BV[a-zA-Z0-9]+)/i);
      if (mBv) curBvid = mBv[1];
      const sp = new URLSearchParams(window.location.search || '');
      curP = sp.get('p') || '1';
    } catch (e) {}
    const routeChanged = biliCurrentPageState.bvid !== curBvid || biliCurrentPageState.p !== curP;
    if (routeChanged) {
      biliCurrentPageState = { bvid: curBvid, p: curP, activeCid: '', authoritative: false };
      if (curBvid) {
        try {
          window.postMessage({ source: 'CATCATCH_BILI_ROUTE', payload: { bvid: curBvid, p: curP, pageUrl: window.location.href } }, '*');
        } catch (e) {}
      }
    }
    try {
      const st = window.__INITIAL_STATE__;
      if (st && typeof st === 'object') {
        const stBv = (st.bvid || (st.videoData && st.videoData.bvid) || '').trim();
        const bvidMatched = curBvid ? Boolean(stBv && stBv.toLowerCase() === curBvid.toLowerCase()) : false;
        if (bvidMatched) {
          let resolvedCid = '';
          const pIdx = Math.max(0, (parseInt(curP, 10) || 1) - 1);
          const pages = st.videoData && Array.isArray(st.videoData.pages) ? st.videoData.pages : null;
          if (pages && pages[pIdx] && pages[pIdx].cid) {
            resolvedCid = String(pages[pIdx].cid);
          } else if (st.videoData && st.videoData.cid) {
            resolvedCid = String(st.videoData.cid);
          } else if (!curBvid && st.epInfo && st.epInfo.cid) {
            resolvedCid = String(st.epInfo.cid);
          }
          if (resolvedCid && (resolvedCid !== biliCurrentPageState.activeCid || !biliCurrentPageState.authoritative)) {
            biliCurrentPageState.activeCid = resolvedCid;
            biliCurrentPageState.authoritative = true;
            window.postMessage({
              source: 'CATCATCH_BILI_ACTIVE',
              payload: { cid: resolvedCid, bvid: curBvid || stBv, pageUrl: window.location.href, authoritative: true }
            }, '*');
          }
        }
      }
    } catch (e) {}
    return biliCurrentPageState;
  }

  function isFragment(url) {
    if (!url) return true;
    const clean = String(url).split('#')[0];
    if (PLAYLIST_REGEX.test(clean)) return false; // 清单永远放行
    if (isBiliDashUrl(clean)) return false; // B站DASH轨道为完整媒体，放行
    if (/(^|\/)(init\.mp4|init\.m4s)$/i.test(clean.split('?')[0])) return true;
    if (/(^|\/)(segment|chunk|frag|seg|part)[-_.]?\d+\.(ts|m4s|mp4|m4v)/i.test(clean)) return true;
    if (/\/stream\/segment\//i.test(clean)) return true;
    if (isDouyinVodUrl(clean)) return false; // 抖音音视频独立轨/直链放行
    return false;
  }

  const notifiedTitles = new Map();

  function isGenericFeedTitle(title) {
    const s = (title || '').trim();
    if (!s || /^(video|untitled|index|dplayer|ckplayer|artplayer|xgplayer|aliplayer|player|91porn|chinese homemade video)$/i.test(s) || s.includes('未命名')) return true;
    return /^[^\-—|]{1,12}\s*[-—|]\s*(记录美好生活|首页|推荐|发现|精选|热门)$/.test(s);
  }

  function cleanFeedTitle(raw) {
    if (!raw) return '';
    let s = String(raw).replace(/[\r\n\t]+/g, ' ').replace(/\s+/g, ' ').trim();
    s = s.replace(/^(?:正在播放|当前播放|在线播放|高清观看)\s*[:：]?\s*/i, '').trim();
    s = s.replace(/\s+#[^\s#]+/g, '').trim();
    s = s.replace(/\s*[-_—|]?\s*(?:第\s*\d+\s*[集话期]|高清观看|完整版在线|免费在线).*$/i, '').trim();
    s = s.replace(/\s*[-_—|]\s*(?:Chinese\s+homemade\s+video|91\s*Porn|91视频|DPlayer|ckplayer|Artplayer|xgplayer|Aliplayer|网页播放器|H5播放器).*$/i, '').trim();
    if (s.length > 96) s = s.slice(0, 94).trim();
    return s;
  }

  function walkDomDeep(root, visitor) {
    try {
      const els = root.querySelectorAll('video, audio, source, iframe, [data-src], [data-video], [data-hls], [data-mp4]');
      els.forEach((el) => visitor(el));
      root.querySelectorAll('*').forEach((el) => {
        if (el.shadowRoot) walkDomDeep(el.shadowRoot, visitor);
      });
    } catch (e) {}
  }

  function extractUrlMatchTokens(u) {
    if (!u || typeof u !== 'string') return [];
    const tokens = [];
    try {
      const parsed = new URL(u, window.location.href);
      tokens.push(u.split('#')[0]);
      if (parsed.pathname && parsed.pathname.length > 6) tokens.push(parsed.pathname);
      const fname = parsed.pathname.split('/').pop() || '';
      const stem = fname.replace(/\.[a-z0-9]{1,6}$/i, '');
      if (stem.length >= 6 && !/^(index|playlist|master|video|stream|chunklist)$/i.test(stem)) tokens.push(stem);
      const vk = parsed.searchParams.get('viewkey') || parsed.searchParams.get('vid') || parsed.searchParams.get('id');
      if (vk && vk.length >= 4) tokens.push(vk);
    } catch (e) {}
    return tokens;
  }

  function findMediaElementForUrl(streamUrl) {
    if (!streamUrl) return null;
    const tokens = extractUrlMatchTokens(streamUrl);
    let found = null;
    walkDomDeep(document, (el) => {
      if (found) return;
      const attrs = [
        el.currentSrc, el.src,
        el.getAttribute && el.getAttribute('src'),
        el.getAttribute && el.getAttribute('data-src'),
        el.getAttribute && el.getAttribute('data-video'),
        el.getAttribute && el.getAttribute('data-hls'),
        el.getAttribute && el.getAttribute('data-mp4')
      ].filter(Boolean);
      if (!attrs.length && el.querySelectorAll) {
        el.querySelectorAll('source').forEach((s) => {
          if (s.src) attrs.push(s.src);
          const ds = s.getAttribute('data-src');
          if (ds) attrs.push(ds);
        });
      }
      for (const a of attrs) {
        if (a === streamUrl || tokens.some((tk) => tk && a.includes(tk))) {
          found = el.tagName === 'SOURCE' ? (el.closest('video, audio') || el) : el;
          return;
        }
      }
    });
    return found;
  }

  function extractTitleFromContainer(sc) {
    if (!sc || !sc.querySelector) return '';
    // 1. 短视频 Feed（抖音/快手等）
    const descEl = sc.querySelector('[data-e2e="video-desc"], [data-e2e*="video-info"] h1, [data-e2e*="detail"] h1, [class*="video-info-detail"] [class*="title"], [class*="desc"], [class*="caption"]');
    const authEl = sc.querySelector('[data-e2e="feed-video-nickname"], [data-e2e*="user-info"] [class*="name"], [data-e2e*="author"] span, [class*="account-name"], [class*="author-name"]');
    const desc = cleanFeedTitle(descEl ? descEl.textContent : '');
    const auth = cleanFeedTitle((authEl ? authEl.textContent : '').replace(/^@+/, ''));
    if (desc && desc.length >= 2 && !isGenericFeedTitle(desc)) {
      return auth && !desc.includes(auth) && !isGenericFeedTitle(auth) ? `${desc} - ${auth}` : desc;
    }
    // 2. 视频详情页 / 卡片容器精确标题（含 91porn #videodetails h4、MacCMS .title li 正在播放、列表卡片 a[title]）
    const selectors = [
      '.title li', '#videodetails h4', 'h4.login_register_header', '.login_register_header',
      'h1', 'h2', 'h3', 'h4', 'h5',
      '.video-title', '.vod-title', '.vod_name', '.detail-title', '.post-title', '.entry-title',
      'figcaption', '[class*="video-title"]', '[class*="title"]:not(style):not(script)',
      'a[title]', 'img[alt]'
    ];
    for (const sel of selectors) {
      try {
        const els = sc.querySelectorAll(sel);
        for (const node of els) {
          const raw = node.getAttribute && (node.getAttribute('title') || node.getAttribute('alt')) || node.textContent || '';
          const t = cleanFeedTitle(raw);
          if (t && t.length >= 2 && !isGenericFeedTitle(t)) return t;
        }
      } catch (e) {}
    }
    if (auth && auth.length >= 2 && !isGenericFeedTitle(auth)) return auth;
    return '';
  }

  function extractNearbyJsonTitleForUrl(streamUrl) {
    if (!streamUrl) return '';
    const tokens = extractUrlMatchTokens(streamUrl);
    if (!tokens.length) return '';
    try {
      const scripts = document.querySelectorAll('script:not([src])');
      for (const sc of scripts) {
        const txt = sc.textContent || '';
        if (!txt || txt.length > 350000) continue;
        for (const tk of tokens) {
          const idx = txt.indexOf(tk);
          if (idx === -1) continue;
          const winStart = Math.max(0, idx - 500);
          const winEnd = Math.min(txt.length, idx + 500);
          let slice = txt.slice(winStart, winEnd);
          let localPos = idx - winStart;
          const lb = slice.lastIndexOf('{', localPos);
          const rb = slice.indexOf('}', localPos);
          if (lb !== -1 && rb !== -1 && rb - lb < 800) {
            slice = slice.slice(lb, rb + 1);
            localPos -= lb;
          }
          const re = /["'](?:title|video_title|vod_name|name|desc|caption)["']\s*:\s*["']([^"'\\]{2,120})["']/gi;
          let m;
          let bestDist = 1e9;
          let bestTitle = '';
          while ((m = re.exec(slice)) !== null) {
            const t = cleanFeedTitle(m[1]);
            const d = Math.abs(m.index - localPos);
            if (t && !isGenericFeedTitle(t) && d < bestDist) {
              bestDist = d;
              bestTitle = t;
            }
          }
          if (bestTitle) return bestTitle;
        }
      }
    } catch (e) {}
    return '';
  }

  function extractActiveVideoTitle(mediaEl, streamUrl) {
    try {
      const vw = window.innerWidth || 1280;
      const vh = window.innerHeight || 720;
      let target = (mediaEl && mediaEl.nodeType === 1) ? mediaEl : findMediaElementForUrl(streamUrl);
      if (!target && streamUrl) {
        const jsonT = extractNearbyJsonTitleForUrl(streamUrl);
        if (jsonT) return { title: jsonT, matched: true };
      }
      if (target) {
        const directAttrs = ['title', 'aria-label', 'data-title', 'data-name', 'alt'];
        for (const attr of directAttrs) {
          const v = cleanFeedTitle(target.getAttribute && target.getAttribute(attr));
          if (v && v.length >= 2 && !isGenericFeedTitle(v)) return { title: v, matched: true };
        }
        // 只在 exclusive 容器内向上查找：一旦祖先包含超过1个 video，说明跨出了单条视频卡片，立刻停止防串名！
        let cur = target.parentElement;
        for (let i = 0; i < 8 && cur && cur !== document.body && cur !== document.documentElement; i++) {
          const vidCount = cur.querySelectorAll ? cur.querySelectorAll('video').length : 0;
          if (vidCount > 1) break;
          const t = extractTitleFromContainer(cur);
          if (t) return { title: t, matched: true };
          cur = cur.parentElement;
        }
      }
      // 无精确媒体节点时，退回详情页主视频容器或视口最核心播放器
      const detailHdr = document.querySelector('#videodetails h4, h4.login_register_header, #videodetails .login_register_header');
      if (detailHdr) {
        const dt = cleanFeedTitle(detailHdr.textContent);
        if (dt && dt.length >= 2 && !isGenericFeedTitle(dt)) return { title: dt, matched: true };
      }
      if (!target) {
        const videos = Array.from(document.querySelectorAll('video'));
        if (videos.length === 1) {
          const only = extractTitleFromContainer(videos[0].parentElement) || cleanFeedTitle(videos[0].getAttribute('title'));
          if (only) return { title: only, matched: true };
        } else if (videos.length > 1) {
          let bestScore = -1;
          for (const v of videos) {
            const rect = v.getBoundingClientRect();
            if (rect.width < 120 || rect.height < 120) continue;
            const visW = Math.max(0, Math.min(rect.right, vw) - Math.max(rect.left, 0));
            const visH = Math.max(0, Math.min(rect.bottom, vh) - Math.max(rect.top, 0));
            let score = visW * visH;
            if (!v.paused) score *= 3;
            if (score > bestScore) { bestScore = score; target = v; }
          }
          if (target) {
            let cur = target.parentElement;
            for (let i = 0; i < 6 && cur && cur !== document.body; i++) {
              if (cur.querySelectorAll && cur.querySelectorAll('video').length > 1) break;
              const t = extractTitleFromContainer(cur);
              if (t) return { title: t, matched: true };
              cur = cur.parentElement;
            }
          }
        }
      }
    } catch (e) {}
    return { title: '', matched: false };
  }

  function notifyMedia(data) {
    if (!data || !data.url) return;
    let url = String(data.url).trim().replace(/\\\//g, '/').replace(/\\u002[fF]/g, '/').replace(/\\u0026/g, '&');
    if (url.startsWith('//')) url = window.location.protocol + url;
    if (url.startsWith('blob:') || url.startsWith('data:') || url.startsWith('chrome:') || url.startsWith('javascript:')) {
      return;
    }
    url = stripWatermarkFromMediaUrl(url);
    const cleanAudioUrl = data.audioUrl ? stripWatermarkFromMediaUrl(String(data.audioUrl).trim()) : '';
    if (isFragment(url) || isLikelyNoiseUrl(url)) {
      return;
    }
    if (AD_HOST_OR_PATH_REGEX.test(url)) {
      return;
    }
    if (isBiliSite() && isBiliDashUrl(url)) {
      const bCtx = syncBiliPageContextFromDom();
      const urlCid = data.cid || extractBiliCidFromUrl(url);
      if (isBiliPreviewUrl(url)) return;
      if (bCtx.activeCid && urlCid && String(urlCid) !== String(bCtx.activeCid)) {
        return;
      }
    }
    if (!data.isActivePlay && isDecorativeOrPreviewMediaEl(data._mediaEl)) {
      return;
    }

    const docTitle = cleanFeedTitle(document.title || '') || (document.title || '');
    let resolvedTitle = data.title || '';
    let titleMatched = Boolean(data.titleMatched);
    if (!resolvedTitle || isGenericFeedTitle(resolvedTitle)) {
      const ctx = extractActiveVideoTitle(data._mediaEl || null, url);
      if (ctx && ctx.title) {
        resolvedTitle = ctx.title;
        titleMatched = Boolean(ctx.matched);
      } else {
        resolvedTitle = docTitle;
      }
    }

    const cacheKey = `${url}|${data.audioUrl || ''}|${data.awemeId || ''}`;
    const prevTitle = notifiedTitles.get(cacheKey);
    if (!data.isActivePlay && prevTitle !== undefined && (prevTitle === resolvedTitle || isGenericFeedTitle(resolvedTitle))) {
      return;
    }
    notifiedTitles.set(cacheKey, resolvedTitle);
    if (notifiedTitles.size > 300) {
      const first = notifiedTitles.keys().next().value;
      notifiedTitles.delete(first);
    }

    try {
      window.postMessage({
        source: 'CATCATCH_INJECTOR',
        payload: {
          url: url,
          audioUrl: cleanAudioUrl,
          title: resolvedTitle,
          titleMatched: titleMatched,
          pageUrl: window.location.href,
          referer: window.location.href,
          userAgent: navigator.userAgent,
          cookie: document.cookie || '',
          mediaType: data.mediaType || (PLAYLIST_REGEX.test(url) ? 'm3u8' : (data.audioUrl ? (isDouyinVodUrl(url) || isDouyinSite() ? 'dual_dash' : 'bili_dash') : (isDouyinAudioUrl(url) ? 'audio' : 'video'))),
          mimeType: data.mimeType || '',
          sourceType: data.sourceType || 'hook',
          cid: data.cid || '',
          bvid: data.bvid || '',
          awemeId: data.awemeId || '',
          vid: data.vid || '',
          douyinKey: data.douyinKey || '',
          // 抖音：随任务附带页面目录里的候选直链（普通直链排前），供客户端在嗅探链接被 CDN 拒绝时自动切换
          videoUrlList: Array.isArray(data.videoUrlList) ? rankDouyinUrls(data.videoUrlList).slice(0, 12) : [],
          audioUrlList: Array.isArray(data.audioUrlList) ? rankDouyinUrls(data.audioUrlList).slice(0, 12) : [],
          previewUrlList: Array.isArray(data.previewUrlList) ? rankDouyinUrls(data.previewUrlList).slice(0, 8) : [],
          authoritative: Boolean(data.authoritative),
          duration: data.duration || 0,
          resolution: data.resolution || '',
          isActivePlay: Boolean(data.isActivePlay),
          timestamp: Date.now()
        }
      }, '*');
    } catch (e) {}
  }

  // ==================== 抖音网页深度解析与活跃视频精准锁定引擎 ====================
  const douyinAwemeStore = new Map(); // awemeId -> { awemeId, vid, title, duration, resolution, videoUrl, audioUrl, allVideoUrls, allAudioUrls }
  const douyinPathMap = new Map();    // normalizedUrlKey -> { awemeId, role: 'video'|'audio', url }
  let douyinCurrentActiveState = { awemeId: '', vid: '', videoUrl: '', audioUrl: '', title: '', duration: 0, resolution: '' };
  let douyinLastEmitSig = '';

  function stripWatermarkFromMediaUrl(u) {
    if (!u || typeof u !== 'string') return '';
    let out = u.replace(/playwm/g, 'play');
    try {
      const p = new URL(out, window.location.href);
      const qLow = (p.search || '').toLowerCase();
      const isPlayEp = /\/aweme\/v\d+\/play\/?$/i.test(p.pathname || '');
      const hasSig = /(?:signature|x-expires|x-signature|tk|is_ssr)=/i.test(qLow);
      if (isPlayEp || (!hasSig && /(watermark=|is_watermark=|logo_name=)/i.test(qLow))) {
        p.searchParams.delete('logo_name');
        if (p.searchParams.has('watermark')) p.searchParams.set('watermark', '0');
        if (p.searchParams.has('is_watermark')) p.searchParams.set('is_watermark', '0');
        out = p.toString();
      }
    } catch (e) {}
    return out;
  }

  function decodeDouyinMediaUrl(u) {
    if (!u || typeof u !== 'string') return '';
    let s = u.trim().replace(/\\\//g, '/').replace(/\\u002[fF]/g, '/').replace(/\\u0026/g, '&');
    if (!/^https?:\/\//i.test(s) && !s.startsWith('//')) {
      try {
        const dec = atob(s);
        if (/^https?:\/\//i.test(dec) || dec.startsWith('//')) s = dec;
      } catch (e) {}
    }
    if (s.startsWith('//')) s = window.location.protocol + s;
    if (!/^https?:\/\//i.test(s)) return '';
    return stripWatermarkFromMediaUrl(s);
  }

  function extractDouyinUrlKeys(u) {
    const keys = [];
    if (!u || typeof u !== 'string') return keys;
    try {
      const parsed = new URL(u, window.location.href);
      const cleanPath = parsed.pathname.replace(/\/+$/, '');
      if (cleanPath && cleanPath.length > 6 && !/^\/aweme\/v\d+\/play$/i.test(cleanPath)) {
        keys.push('p:' + cleanPath);
      }
      const vid = parsed.searchParams.get('video_id') || parsed.searchParams.get('vid') || parsed.searchParams.get('file_id');
      if (vid && vid.length >= 6) keys.push('v:' + vid);
      const itemId = parsed.searchParams.get('item_id') || parsed.searchParams.get('aweme_id');
      if (itemId && itemId.length >= 10) keys.push('a:' + itemId);
    } catch (e) {}
    return keys;
  }

  // 抖音直链可下载性分级：0 = 普通直链（下载器可直接下载）| 1 = aweme/v1/play 播放接口 | 2 = 会话签名链（仅浏览器会话有效，下载器会被 CDN 拒绝）
  function isSignedDouyinLink(u) {
    if (!u || typeof u !== 'string') return false;
    try {
      const p = new URL(u, window.location.href);
      if (/(?:^|-)prime\./i.test(p.hostname)) return true;
      return /(?:^|&)(?:signature|tk|is_ssr)=/i.test(p.search);
    } catch (e) {
      return false;
    }
  }

  function douyinUrlTier(u) {
    if (!u || typeof u !== 'string') return 9;
    try {
      const p = new URL(u, window.location.href);
      if (isSignedDouyinLink(u)) return 2;
      if (/\/aweme\/v\d+\/play\/?$/i.test(p.pathname)) return 1;
      if (/(?:^|\.)(?:douyinvod\.com|bytevcloudvod\.com|bytevod\.com|amemv\.com|snssdk\.com)$/i.test(p.hostname)) return 0;
      return 1;
    } catch (e) {
      return 9;
    }
  }

  function rankDouyinUrls(list) {
    const cleaned = (Array.isArray(list) ? list : []).map(decodeDouyinMediaUrl).filter(Boolean);
    return cleaned.filter((u, i) => cleaned.indexOf(u) === i).sort((a, b) => douyinUrlTier(a) - douyinUrlTier(b));
  }

  function pickPreferredDouyinUrl(urlList) {
    // 优先普通直链；同一画质下的会话签名链排到最后（下载器请求签名链会被 CDN 以 403 拒绝）
    return rankDouyinUrls(urlList)[0] || '';
  }

  function extractUrlsFromDouyinObj(obj) {
    const out = [];
    if (!obj) return out;
    if (typeof obj === 'string') {
      const d = decodeDouyinMediaUrl(obj);
      if (d) out.push(d);
      return out;
    }
    if (Array.isArray(obj)) {
      obj.forEach((x) => {
        const d = decodeDouyinMediaUrl(typeof x === 'string' ? x : (x && (x.url || x.main_url || x.mainUrl || x.src)));
        if (d) out.push(d);
      });
      return out;
    }
    if (typeof obj === 'object') {
      const ul = obj.url_list || obj.urlList;
      if (Array.isArray(ul)) out.push(...extractUrlsFromDouyinObj(ul));
      else if (ul && typeof ul === 'object') {
        out.push(...extractUrlsFromDouyinObj(ul));
      }
      ['main_url', 'mainUrl', 'backup_url', 'backupUrl', 'backup_url_1', 'backup_url_2', 'url', 'src'].forEach((k) => {
        if (obj[k]) {
          const d = decodeDouyinMediaUrl(obj[k]);
          if (d) out.push(d);
        }
      });
      const bul = obj.backup_url_list || obj.backupUrlList;
      if (Array.isArray(bul)) out.push(...extractUrlsFromDouyinObj(bul));
    }
    return Array.from(new Set(out));
  }

  function parseDouyinAwemeObject(aweme) {
    if (!aweme || typeof aweme !== 'object') return null;
    const video = aweme.video;
    if (!video || typeof video !== 'object') return null;

    const awemeId = String(aweme.aweme_id || aweme.awemeId || aweme.id || '');
    const paAny = video.play_addr || video.playAddr;
    const vid = String(video.vid || (paAny && paAny.uri) || '');
    if (!awemeId && !vid) return null;

    const rawDesc = cleanFeedTitle(aweme.desc || aweme.title || '');
    const rawAuthor = cleanFeedTitle((aweme.author && (aweme.author.nickname || aweme.author.unique_id)) || '');
    let title = '';
    if (rawDesc && !isGenericFeedTitle(rawDesc)) {
      title = (rawAuthor && !rawDesc.includes(rawAuthor) && !isGenericFeedTitle(rawAuthor))
        ? `${rawDesc} - ${rawAuthor}`
        : rawDesc;
    } else if (rawAuthor && !isGenericFeedTitle(rawAuthor)) {
      title = rawAuthor;
    }

    const rawDur = Number(video.duration || aweme.duration || 0);
    const duration = rawDur > 1000 ? Math.round(rawDur / 1000) : Math.round(rawDur);

    const videoCands = [];
    const audioCands = [];

    // 1. 解析 video_model（含 DASH dynamic_video_list / dynamic_audio_list / video_list / audio_list）
    const rawVm = video.video_model || video.videoModel;
    if (rawVm) {
      try {
        const vm = typeof rawVm === 'string' ? JSON.parse(rawVm) : rawVm;
        if (vm && typeof vm === 'object') {
          const dyn = vm.dynamic_video;
          if (dyn && typeof dyn === 'object') {
            const dynVids = Array.isArray(dyn.dynamic_video_list) ? dyn.dynamic_video_list : Object.values(dyn.dynamic_video_list || {});
            dynVids.forEach((v) => {
              if (!v || typeof v !== 'object') return;
              const urls = extractUrlsFromDouyinObj(v);
              if (urls.length) {
                const w = Number(v.vwidth || v.width || 0);
                const h = Number(v.vheight || v.height || 0);
                videoCands.push({
                  urls,
                  url: pickPreferredDouyinUrl(urls),
                  w,
                  h,
                  fps: Number(v.fps || 0),
                  bitrate: Number(v.bitrate || v.real_bitrate || 0),
                  isH265: /h265|hevc|bytevc1/i.test(String(v.codec_type || v.codec || '')),
                  isDash: true
                });
              }
            });
            const dynAuds = Array.isArray(dyn.dynamic_audio_list) ? dyn.dynamic_audio_list : Object.values(dyn.dynamic_audio_list || {});
            dynAuds.forEach((a) => {
              if (!a || typeof a !== 'object') return;
              const urls = extractUrlsFromDouyinObj(a);
              if (urls.length) {
                audioCands.push({
                  urls,
                  url: pickPreferredDouyinUrl(urls),
                  bitrate: Number(a.bitrate || a.real_bitrate || 0)
                });
              }
            });
          }
          const vList = Array.isArray(vm.video_list) ? vm.video_list : Object.values(vm.video_list || {});
          vList.forEach((v) => {
            if (!v || typeof v !== 'object') return;
            const urls = extractUrlsFromDouyinObj(v);
            if (urls.length) {
              const w = Number(v.vwidth || v.width || 0);
              const h = Number(v.vheight || v.height || 0);
              videoCands.push({
                urls,
                url: pickPreferredDouyinUrl(urls),
                w,
                h,
                fps: Number(v.fps || 0),
                bitrate: Number(v.bitrate || v.real_bitrate || 0),
                isH265: /h265|hevc|bytevc1/i.test(String(v.codec_type || v.codec || '')),
                isDash: /dash/i.test(String(vm.vtype || v.vtype || ''))
              });
            }
          });
          const aList = Array.isArray(vm.audio_list || vm.dynamic_audio_list)
            ? (vm.audio_list || vm.dynamic_audio_list)
            : Object.values(vm.audio_list || vm.dynamic_audio_list || {});
          aList.forEach((a) => {
            if (!a || typeof a !== 'object') return;
            const urls = extractUrlsFromDouyinObj(a);
            if (urls.length) {
              audioCands.push({
                urls,
                url: pickPreferredDouyinUrl(urls),
                bitrate: Number(a.bitrate || a.real_bitrate || 0)
              });
            }
          });
        }
      } catch (e) {}
    }

    // 2. 解析 video.bit_rate_audio / bitRateAudio（抖音新版音视频分离独立音轨数组）
    const brAudioArr = Array.isArray(video.bit_rate_audio) ? video.bit_rate_audio : (Array.isArray(video.bitRateAudio) ? video.bitRateAudio : []);
    if (brAudioArr.length) {
      brAudioArr.forEach((a) => {
        if (!a || typeof a !== 'object') return;
        const urls = [];
        const am = a.audio_meta || a.audioMeta;
        if (am) urls.push(...extractUrlsFromDouyinObj(am.url_list || am.urlList || am));
        const pa = a.play_addr || a.playAddr;
        if (pa) urls.push(...extractUrlsFromDouyinObj(pa));
        urls.push(...extractUrlsFromDouyinObj(a));
        const aex = a.audio_extra || a.audioExtra;
        if (aex && typeof aex === 'string') {
          try {
            const ex = JSON.parse(aex);
            if (ex && typeof ex === 'object') {
              const exAm = ex.audio_meta || ex.audioMeta;
              if (exAm) urls.push(...extractUrlsFromDouyinObj(exAm.url_list || exAm.urlList || exAm));
              if (ex.url_info || ex.urlInfo) urls.push(...extractUrlsFromDouyinObj(ex.url_info || ex.urlInfo));
              urls.push(...extractUrlsFromDouyinObj(ex));
            }
          } catch (e) {}
        }
        const uniq = Array.from(new Set(urls));
        if (uniq.length) {
          audioCands.push({
            urls: uniq,
            url: pickPreferredDouyinUrl(uniq),
            bitrate: Number(a.bit_rate || a.bitRate || a.bitrate || (am && am.bitrate) || 0)
          });
        }
      });
    }

    // 3. 解析 video.dash / play_addr_dash
    const dashObj = video.dash || video.play_addr_dash;
    if (dashObj && typeof dashObj === 'object') {
      if (Array.isArray(dashObj.video)) {
        dashObj.video.forEach((v) => {
          const urls = extractUrlsFromDouyinObj(v.play_addr || v);
          if (urls.length) {
            videoCands.push({
              urls,
              url: pickPreferredDouyinUrl(urls),
              w: Number(v.width || 0),
              h: Number(v.height || 0),
              fps: Number(v.fps || v.FPS || 0),
              bitrate: Number(v.bit_rate || v.bitrate || 0),
              isH265: Boolean(v.is_h265 || v.is_bytevc1),
              isDash: true
            });
          }
        });
      }
      if (Array.isArray(dashObj.audio)) {
        dashObj.audio.forEach((a) => {
          const urls = extractUrlsFromDouyinObj(a.play_addr || a);
          if (urls.length) {
            audioCands.push({
              urls,
              url: pickPreferredDouyinUrl(urls),
              bitrate: Number(a.bit_rate || a.bitrate || 0)
            });
          }
        });
      }
    }

    // 4. 解析 video.bit_rate / bitRate（多清晰度轨道）
    const brVideoArr = Array.isArray(video.bit_rate) ? video.bit_rate : (Array.isArray(video.bitRate) ? video.bitRate : []);
    if (brVideoArr.length) {
      brVideoArr.forEach((br) => {
        if (!br || typeof br !== 'object') return;
        const pa = br.play_addr || br.playAddr || {};
        const urls = extractUrlsFromDouyinObj(pa);
        if (!urls.length) return;
        const isAudOnly = urls.every((u) => isDouyinAudioUrl(u));
        if (isAudOnly) {
          audioCands.push({
            urls,
            url: pickPreferredDouyinUrl(urls),
            bitrate: Number(br.bit_rate || 0)
          });
        } else {
          let isDashBr = false;
          if (br.video_extra && typeof br.video_extra === 'string') {
            isDashBr = /"format"\s*:\s*"dash"|dash/i.test(br.video_extra);
          }
          videoCands.push({
            urls,
            url: pickPreferredDouyinUrl(urls),
            w: Number(pa.width || video.width || 0),
            h: Number(pa.height || video.height || 0),
            fps: Number(br.FPS || br.fps || 0),
            bitrate: Number(br.bit_rate || 0),
            isH265: Boolean(br.is_h265 || br.is_bytevc1),
            isDash: isDashBr
          });
        }
      });
    }

    // 5. 兜底 play_addr / playAddr / play_addr_h264 / play_addr_265
    [video.play_addr, video.playAddr, video.play_addr_h264, video.play_addr_265].forEach((pa, idx) => {
      if (!pa || typeof pa !== 'object') return;
      const urls = extractUrlsFromDouyinObj(pa);
      if (urls.length) {
        videoCands.push({
          urls,
          url: pickPreferredDouyinUrl(urls),
          w: Number(pa.width || video.width || 0),
          h: Number(pa.height || video.height || 0),
          fps: 30,
          bitrate: 0,
          isH265: idx === 3
        });
      }
    });

    if (!videoCands.length) return null;

    // 排序：如果存在独立音轨，优先同属 DASH 轨道的高画质流；画质优先 (短边分辨率 -> H.264 兼容性优先 -> 帧率 -> 码率)
    const hasAudio = audioCands.length > 0;
    videoCands.sort((a, b) => {
      if (hasAudio && Boolean(a.isDash) !== Boolean(b.isDash)) return a.isDash ? -1 : 1;
      const resA = (a.w && a.h) ? Math.min(a.w, a.h) : (a.h || a.w || 0);
      const resB = (b.w && b.h) ? Math.min(b.w, b.h) : (b.h || b.w || 0);
      if (resA !== resB) return resB - resA;
      if (a.isH265 !== b.isH265) return a.isH265 ? 1 : -1;
      if (a.fps !== b.fps) return b.fps - a.fps;
      return b.bitrate - a.bitrate;
    });

    audioCands.sort((a, b) => (b.bitrate || 0) - (a.bitrate || 0));

    const bestV = videoCands[0];
    const bestA = audioCands[0] || null;
    const minDim = (bestV.w && bestV.h) ? Math.min(bestV.w, bestV.h) : 0;
    const resolution = minDim > 0 ? `${minDim}P` : ((bestV.w && bestV.h) ? `${bestV.w}x${bestV.h}` : '');

    const allVideoUrls = [];
    videoCands.forEach((c) => c.urls.forEach((u) => { if (!allVideoUrls.includes(u)) allVideoUrls.push(u); }));
    const previewVideoUrls = [];
    videoCands.filter((c) => !c.isH265 && !c.isDash).forEach((c) => c.urls.forEach((u) => { if (!previewVideoUrls.includes(u)) previewVideoUrls.push(u); }));
    if (previewVideoUrls.length === 0) {
      videoCands.filter((c) => !c.isH265).forEach((c) => c.urls.forEach((u) => { if (!previewVideoUrls.includes(u)) previewVideoUrls.push(u); }));
    }
    const allAudioUrls = [];
    audioCands.forEach((c) => c.urls.forEach((u) => { if (!allAudioUrls.includes(u)) allAudioUrls.push(u); }));

    const keyId = awemeId || vid;
    const item = {
      awemeId: keyId,
      vid: vid || '',
      title: title,
      duration: duration,
      resolution: resolution,
      videoUrl: bestV.url,
      audioUrl: bestA ? bestA.url : '',
      allVideoUrls,
      previewUrlList: previewVideoUrls.slice(0, 8),
      allAudioUrls,
      isDualDash: Boolean(bestA && bestA.url)
    };

    douyinAwemeStore.set(keyId, item);
    if (douyinAwemeStore.size > 160) {
      const oldestKey = douyinAwemeStore.keys().next().value;
      douyinAwemeStore.delete(oldestKey);
    }

    allVideoUrls.forEach((u) => {
      extractDouyinUrlKeys(u).forEach((k) => douyinPathMap.set(k, { awemeId: keyId, role: 'video', url: u }));
    });
    allAudioUrls.forEach((u) => {
      extractDouyinUrlKeys(u).forEach((k) => douyinPathMap.set(k, { awemeId: keyId, role: 'audio', url: u }));
    });
    if (vid) douyinPathMap.set('v:' + vid, { awemeId: keyId, role: 'video', url: bestV.url });
    if (douyinPathMap.size > 1800) {
      for (let i = 0; i < 400; i++) {
        const fk = douyinPathMap.keys().next().value;
        if (!fk) break;
        douyinPathMap.delete(fk);
      }
    }

    return item;
  }

  function walkDouyinJsonForAweme(root) {
    const found = [];
    if (!root || typeof root !== 'object') return found;
    const visited = new Set();
    const stack = [{ node: root, depth: 0 }];
    while (stack.length) {
      const { node, depth } = stack.pop();
      if (!node || typeof node !== 'object' || visited.has(node) || depth > 14) continue;
      visited.add(node);
      if (!Array.isArray(node) && node.video && typeof node.video === 'object' && (node.aweme_id || node.awemeId || node.video.play_addr || node.video.playAddr || node.video.bit_rate || node.video.bitRate || node.video.video_model || node.video.videoModel)) {
        const parsed = parseDouyinAwemeObject(node);
        if (parsed) found.push(parsed);
        continue;
      }
      if (Array.isArray(node)) {
        for (let i = 0; i < node.length && i < 120; i++) {
          if (node[i] && typeof node[i] === 'object') stack.push({ node: node[i], depth: depth + 1 });
        }
      } else {
        const keys = Object.keys(node);
        for (let i = 0; i < keys.length && i < 120; i++) {
          const v = node[keys[i]];
          if (v && typeof v === 'object') stack.push({ node: v, depth: depth + 1 });
        }
      }
    }
    return found;
  }

  function publishDouyinCatalog(items) {
    if (!Array.isArray(items) || !items.length) return;
    try {
      window.postMessage({
        source: 'CATCATCH_DOUYIN_CATALOG',
        payload: {
          pageUrl: window.location.href,
          items: items.map((it) => ({
            awemeId: it.awemeId,
            vid: it.vid,
            title: it.title,
            duration: it.duration,
            resolution: it.resolution,
            videoUrl: it.videoUrl,
            audioUrl: it.audioUrl,
            allVideoUrls: it.allVideoUrls.slice(0, 24),
            allAudioUrls: it.allAudioUrls.slice(0, 12)
          }))
        }
      }, '*');
    } catch (e) {}
  }

  function extractDouyinAwemeFromText(rawText) {
    const collected = [];
    if (!rawText || typeof rawText !== 'string' || rawText.length > 4500000) return collected;
    if (!/(aweme_id|awemeId|play_addr|playAddr|video_model|videoModel|bit_rate_audio|bitRateAudio)/i.test(rawText)) return collected;

    const tryParseAndWalk = (txt) => {
      if (!txt || typeof txt !== 'string') return false;
      const trimmed = txt.trim();
      if (!trimmed) return false;
      try {
        const obj = JSON.parse(trimmed);
        const items = walkDouyinJsonForAweme(obj);
        if (items.length) collected.push(...items);
        return true;
      } catch (e) {
        return false;
      }
    };

    if (tryParseAndWalk(rawText)) return collected;

    // 1. 剥离 React Flight / Next RSC 行前缀（如 "1a:[...]" / "1c:T1a2b,{...}"）逐行直解析
    const lines = rawText.split(/\r?\n/);
    if (lines.length >= 1) {
      for (const ln of lines) {
        const cleanedLine = ln.replace(/^[0-9a-fA-F]+:(?:T[0-9a-fA-F]+,)?/, '');
        if (cleanedLine.length > 60 && /(aweme_id|awemeId|play_addr|playAddr|video_model|videoModel)/i.test(cleanedLine)) {
          tryParseAndWalk(cleanedLine);
        }
      }
      if (collected.length) return collected;
    }

    // 2. 处理 URL 编码的 RENDER_DATA 或转义字符串化 JSON
    let candidate = rawText;
    if (candidate.startsWith('%7B') || candidate.startsWith('%5B')) {
      try { candidate = decodeURIComponent(candidate); } catch (e) {}
      if (tryParseAndWalk(candidate)) return collected;
    }

    const candidatesToScan = [candidate];
    if (candidate.includes('\\"aweme_id\\"') || candidate.includes('\\"awemeId\\"') || candidate.includes('\\"play_addr\\"') || candidate.includes('\\"video_model\\"')) {
      candidatesToScan.push(candidate.replace(/\\"/g, '"').replace(/\\\\/g, '\\'));
    }

    for (const src of candidatesToScan) {
      let searchFrom = 0;
      let loops = 0;
      while (loops < 60) {
        loops++;
        const mIdx = src.slice(searchFrom).search(/"(?:aweme_id|awemeId)"\s*:\s*"?\d{10,24}"?/);
        if (mIdx === -1) break;
        const absHit = searchFrom + mIdx;

        // 从命中字段向上逐层寻找紧邻的 "{...}"（必须同时包含 aweme_id/awemeId 且含 video 对象，绝不外跳到大容器）
        let matchedObjEnd = -1;
        let curPos = absHit;
        for (let level = 0; level < 4; level++) {
          let startBrace = -1;
          let backDepth = 0;
          for (let i = curPos; i >= Math.max(0, absHit - 24000); i--) {
            const ch = src[i];
            if (ch === '}') backDepth++;
            else if (ch === '{') {
              if (backDepth === 0) { startBrace = i; break; }
              backDepth--;
            }
          }
          if (startBrace === -1) break;

          let depth = 0;
          let inStr = false;
          let esc = false;
          let endBrace = -1;
          const scanLim = Math.min(src.length, startBrace + 180000);
          for (let k = startBrace; k < scanLim; k++) {
            const c = src[k];
            if (esc) { esc = false; continue; }
            if (c === '\\' && inStr) { esc = true; continue; }
            if (c === '"') { inStr = !inStr; continue; }
            if (!inStr) {
              if (c === '{') depth++;
              else if (c === '}') {
                depth--;
                if (depth === 0) { endBrace = k; break; }
              }
            }
          }
          if (endBrace !== -1) {
            const block = src.slice(startBrace, endBrace + 1);
            if (/"(?:video)"\s*:/.test(block) && /"(?:aweme_id|awemeId)"\s*:/.test(block)) {
              tryParseAndWalk(block);
              matchedObjEnd = endBrace;
              break;
            }
          }
          curPos = startBrace - 1;
        }
        searchFrom = matchedObjEnd > absHit ? matchedObjEnd + 1 : absHit + 24;
      }
    }
    return collected;
  }

  function processDouyinPaceEntry(entry) {
    if (!entry) return [];
    if (typeof entry === 'string') return extractDouyinAwemeFromText(entry);
    if (Array.isArray(entry)) {
      const out = [];
      entry.forEach((el) => {
        if (typeof el === 'string') out.push(...extractDouyinAwemeFromText(el));
        else if (Array.isArray(el)) out.push(...processDouyinPaceEntry(el));
        else if (el && typeof el === 'object') out.push(...walkDouyinJsonForAweme(el));
      });
      return out;
    }
    if (typeof entry === 'object') return walkDouyinJsonForAweme(entry);
    return [];
  }

  function hookDouyinPaceF() {
    if (!isDouyinSite()) return;
    try {
      const wrapPaceArray = (arr) => {
        if (!Array.isArray(arr) || arr.__cc_pace_hooked) return;
        arr.__cc_pace_hooked = true;
        const initial = processDouyinPaceEntry(arr);
        if (initial.length) publishDouyinCatalog(initial);
        const origPush = arr.push;
        arr.push = function () {
          const ret = origPush.apply(this, arguments);
          try {
            const found = [];
            for (let i = 0; i < arguments.length; i++) {
              found.push(...processDouyinPaceEntry(arguments[i]));
            }
            if (found.length) {
              publishDouyinCatalog(found);
              setTimeout(() => syncActiveDouyinVideo(false), 40);
            }
          } catch (e) {}
          return ret;
        };
      };
      if (Array.isArray(window.__pace_f)) {
        wrapPaceArray(window.__pace_f);
      } else {
        let paceVal = window.__pace_f;
        Object.defineProperty(window, '__pace_f', {
          configurable: true,
          enumerable: true,
          get: function () { return paceVal; },
          set: function (v) {
            paceVal = v;
            if (Array.isArray(v)) wrapPaceArray(v);
          }
        });
      }
    } catch (e) {}
  }

  function scanDouyinSsrScripts() {
    if (!isDouyinSite()) return;
    hookDouyinPaceF();
    const batch = [];
    try {
      const renderScript = document.getElementById('RENDER_DATA');
      if (renderScript && renderScript.textContent) {
        batch.push(...extractDouyinAwemeFromText(renderScript.textContent));
      }
    } catch (e) {}
    try {
      if (Array.isArray(window.__pace_f)) {
        batch.push(...processDouyinPaceEntry(window.__pace_f));
      }
    } catch (e) {}
    try {
      ['__INITIAL_STATE__', '__ROUTER_DATA__', '_ROUTER_DATA', '__NEXT_DATA__', '__INIT_PROPS__'].forEach((gk) => {
        if (window[gk] && typeof window[gk] === 'object') {
          batch.push(...walkDouyinJsonForAweme(window[gk]));
        }
      });
    } catch (e) {}
    try {
      const scripts = document.querySelectorAll('script:not([src])');
      for (const sc of scripts) {
        if (sc.id === 'RENDER_DATA') continue;
        const txt = sc.textContent || '';
        if (txt.length > 60 && txt.length < 4000000 && /(aweme_id|awemeId|play_addr|playAddr|video_model|videoModel)/i.test(txt)) {
          batch.push(...extractDouyinAwemeFromText(txt));
        }
      }
    } catch (e) {}
    if (batch.length) publishDouyinCatalog(batch);
  }

  function lookupDouyinPathInfo(url) {
    const keys = extractDouyinUrlKeys(url);
    for (const k of keys) {
      const hit = douyinPathMap.get(k);
      if (hit) return hit;
    }
    return null;
  }

  // 取某条嗅探请求所属视频在页面目录中的候选直链（普通直链排前），随任务发给客户端兜底
  function douyinCatalogLists(dyHit) {
    let item = null;
    if (dyHit && dyHit.awemeId && douyinAwemeStore.has(dyHit.awemeId)) item = douyinAwemeStore.get(dyHit.awemeId);
    if (!item && douyinCurrentActiveState.awemeId && douyinAwemeStore.has(douyinCurrentActiveState.awemeId)) item = douyinAwemeStore.get(douyinCurrentActiveState.awemeId);
    if (!item) return { videoUrlList: [], audioUrlList: [] };
    return { videoUrlList: (item.allVideoUrls || []).slice(0, 24), audioUrlList: (item.allAudioUrls || []).slice(0, 12) };
  }

  function getActiveDouyinVideoElement() {
    const activeWrap = document.querySelector('[data-e2e="feed-active-video"]');
    if (activeWrap) {
      const v = activeWrap.querySelector('video');
      if (v) return v;
    }
    const vw = window.innerWidth || 1280;
    const vh = window.innerHeight || 720;
    const videos = Array.from(document.querySelectorAll('video'));
    let bestEl = null;
    let bestScore = -1;
    for (const v of videos) {
      const rect = v.getBoundingClientRect();
      if (rect.width < 100 || rect.height < 100) continue;
      const visW = Math.max(0, Math.min(rect.right, vw) - Math.max(rect.left, 0));
      const visH = Math.max(0, Math.min(rect.bottom, vh) - Math.max(rect.top, 0));
      const area = visW * visH;
      if (area <= 0) continue;
      let score = area;
      if (!v.paused && !v.ended) score *= 4;
      if (v.closest('[data-e2e="feed-active-video"], [class*="swiper-slide-active"]')) score *= 3;
      if (score > bestScore) {
        bestScore = score;
        bestEl = v;
      }
    }
    return bestEl;
  }

  function isDouyinActiveMediaEl(el) {
    if (!isDouyinSite()) return true;
    if (!el || el.nodeType !== 1) return false;
    const activeWrap = document.querySelector('[data-e2e="feed-active-video"]');
    if (activeWrap) {
      if (activeWrap.contains(el)) return true;
      const feedItem = el.closest('[data-e2e="feed-item"], [data-e2e*="feed-video"]');
      if (feedItem && feedItem !== activeWrap) return false;
    }
    const activeEl = getActiveDouyinVideoElement();
    if (activeEl) return activeEl === el;
    const rect = el.getBoundingClientRect();
    const vw = window.innerWidth || 1280;
    const vh = window.innerHeight || 720;
    const visW = Math.max(0, Math.min(rect.right, vw) - Math.max(rect.left, 0));
    const visH = Math.max(0, Math.min(rect.bottom, vh) - Math.max(rect.top, 0));
    return visW * visH > 10000;
  }

  function inspectReactFiberForDouyin(startEl) {
    const result = { awemeId: '', awemeObj: null, playerUrl: '', playerAudioUrl: '' };
    if (!startEl) return result;
    const visitedObjs = new Set();

    function scanPropsObj(obj, depth) {
      if (!obj || typeof obj !== 'object' || visitedObjs.has(obj) || depth > 4) return;
      visitedObjs.add(obj);
      if (obj.video && typeof obj.video === 'object' && (obj.aweme_id || obj.awemeId || obj.video.play_addr || obj.video.bit_rate || obj.video.video_model)) {
        if (!result.awemeObj) result.awemeObj = obj;
        if ((obj.aweme_id || obj.awemeId) && !result.awemeId) result.awemeId = String(obj.aweme_id || obj.awemeId);
      } else if (obj.aweme_id || obj.awemeId) {
        if (!result.awemeId) result.awemeId = String(obj.aweme_id || obj.awemeId);
      }
      ['aweme', 'awemeInfo', 'aweme_info', 'videoInfo', 'item', 'data', 'currentVideo', 'videoData', 'detail'].forEach((k) => {
        const sub = obj[k];
        if (sub && typeof sub === 'object') {
          if ((sub.aweme_id || sub.awemeId) && !result.awemeId) {
            result.awemeId = String(sub.aweme_id || sub.awemeId);
          }
          if (sub.video && typeof sub.video === 'object' && !result.awemeObj) {
            result.awemeObj = sub;
          }
          if (depth < 3) scanPropsObj(sub, depth + 1);
        }
      });
      if (obj.player && typeof obj.player === 'object') {
        const cfg = obj.player.config || obj.player;
        if (cfg && typeof cfg.url === 'string' && /^https?:|^\/\//i.test(cfg.url)) {
          result.playerUrl = decodeDouyinMediaUrl(cfg.url);
        }
      }
      if (typeof obj.url === 'string' && isDouyinVodUrl(obj.url) && !result.playerUrl) {
        result.playerUrl = decodeDouyinMediaUrl(obj.url);
      }
    }

    let domCur = startEl;
    for (let domHop = 0; domHop < 24 && domCur && domCur !== document.body; domHop++) {
      const isActiveNode = domCur.getAttribute && domCur.getAttribute('data-e2e') === 'feed-active-video';
      if (domHop > 1 && !isActiveNode && domCur.querySelectorAll && domCur.querySelectorAll('video').length > 1) break;
      try {
        // 检查 DOM 节点上直接挂载的 xgplayer / player 实例
        ['player', '__xgplayer__', 'xgplayer', '_player'].forEach((pk) => {
          const p = domCur[pk];
          if (p && typeof p === 'object') scanPropsObj({ player: p }, 0);
        });
        const keys = Object.keys(domCur);
        for (const k of keys) {
          if (k.startsWith('__reactProps$')) {
            scanPropsObj(domCur[k], 0);
          } else if (k.startsWith('__reactFiber$') || k.startsWith('__reactInternalInstance$')) {
            let fiber = domCur[k];
            for (let fh = 0; fh < 40 && fiber; fh++) {
              if (fiber.memoizedProps) scanPropsObj(fiber.memoizedProps, 0);
              if (fiber.pendingProps && fiber.pendingProps !== fiber.memoizedProps) scanPropsObj(fiber.pendingProps, 0);
              if (fiber.memoizedState && typeof fiber.memoizedState === 'object') {
                let st = fiber.memoizedState;
                for (let sh = 0; sh < 8 && st; sh++) {
                  if (st.memoizedState && typeof st.memoizedState === 'object') scanPropsObj(st.memoizedState, 1);
                  st = st.next;
                }
              }
              if (result.awemeObj && result.awemeId) return result;
              fiber = fiber.return;
            }
          }
        }
      } catch (e) {}
      if (result.awemeObj && result.awemeId) break;
      domCur = domCur.parentElement;
    }
    return result;
  }

  function resolveActiveDouyinContext(targetVideoEl) {
    const el = (targetVideoEl && targetVideoEl.nodeType === 1) ? targetVideoEl : getActiveDouyinVideoElement();
    let awemeId = '';
    let matchedItem = null;
    let directSrc = el ? (el.currentSrc || el.src || '') : '';
    if (directSrc && directSrc.startsWith('blob:')) directSrc = '';

    // 1. 若有 <video>，优先通过 React Fiber / 容器属性 / src 映射精准匹配（避免被页外 URL 参数误导）
    if (el) {
      const fiberInfo = inspectReactFiberForDouyin(el);
      if (fiberInfo.awemeObj) {
        const parsed = parseDouyinAwemeObject(fiberInfo.awemeObj);
        if (parsed) {
          publishDouyinCatalog([parsed]);
          matchedItem = parsed;
          awemeId = parsed.awemeId;
        }
      }
      if (!awemeId && fiberInfo.awemeId) {
        awemeId = fiberInfo.awemeId;
      }

      if (!awemeId) {
        let cur = el;
        for (let i = 0; i < 10 && cur && cur !== document.body; i++) {
          if (i > 0 && cur.querySelectorAll && cur.querySelectorAll('video').length > 1) break;
          const attrId = cur.getAttribute && (cur.getAttribute('data-e2e-vid') || cur.getAttribute('data-aweme-id') || cur.getAttribute('data-vid'));
          if (attrId && /^\d{10,24}$/.test(attrId)) {
            awemeId = attrId;
            break;
          }
          const link = cur.querySelector && cur.querySelector('a[href*="/video/"]');
          if (link) {
            const lm = String(link.getAttribute('href') || '').match(/\/video\/(\d{10,24})/);
            if (lm) {
              awemeId = lm[1];
              break;
            }
          }
          cur = cur.parentElement;
        }
      }

      if (!awemeId && (directSrc || fiberInfo.playerUrl)) {
        const hit = lookupDouyinPathInfo(directSrc || fiberInfo.playerUrl);
        if (hit && hit.awemeId) awemeId = hit.awemeId;
      }
    }

    // 2. 页面 URL 匹配 (/video/12345 或 ?modal_id=12345)
    if (!awemeId) {
      const href = window.location.href || '';
      const um = href.match(/\/(?:video|note)\/(\d{10,24})/) || href.match(/[?&]modal_id=(\d{10,24})/);
      if (um) awemeId = um[1];
    }

    // 3. 容器文案匹配 douyinAwemeStore
    if (!awemeId && el && douyinAwemeStore.size > 0) {
      const ctxTitle = extractActiveVideoTitle(el, directSrc);
      const rawDesc = ctxTitle && ctxTitle.title ? ctxTitle.title.split(' - ')[0].trim() : '';
      if (rawDesc && rawDesc.length >= 4) {
        for (const item of douyinAwemeStore.values()) {
          if (item.title && (item.title.includes(rawDesc) || rawDesc.includes(item.title.split(' - ')[0]))) {
            awemeId = item.awemeId;
            matchedItem = item;
            break;
          }
        }
      }
    }

    if (!matchedItem && awemeId && douyinAwemeStore.has(awemeId)) {
      matchedItem = douyinAwemeStore.get(awemeId);
    }

    const elDur = (el && Number.isFinite(Number(el.duration)) && Number(el.duration) > 0) ? Math.floor(Number(el.duration)) : 0;
    const elRes = (el && el.videoWidth && el.videoHeight) ? `${el.videoWidth}x${el.videoHeight}` : '';

    if (matchedItem) {
      const ctxTitle = (!matchedItem.title || isGenericFeedTitle(matchedItem.title)) ? extractActiveVideoTitle(el, matchedItem.videoUrl) : null;
      const finalTitle = matchedItem.title || (ctxTitle && ctxTitle.title) || '';
      return {
        awemeId: matchedItem.awemeId,
        vid: matchedItem.vid,
        videoUrl: matchedItem.videoUrl,
        audioUrl: matchedItem.audioUrl || '',
        allVideoUrls: matchedItem.allVideoUrls || [],
        previewUrlList: matchedItem.previewUrlList || [],
        allAudioUrls: matchedItem.allAudioUrls || [],
        title: finalTitle,
        duration: matchedItem.duration || elDur,
        resolution: matchedItem.resolution || elRes,
        mediaEl: el
      };
    }

    if (directSrc && !isFragment(directSrc) && !isLikelyNoiseUrl(directSrc)) {
      const ctxTitle = extractActiveVideoTitle(el, directSrc);
      return {
        awemeId: awemeId || '',
        vid: '',
        videoUrl: directSrc,
        audioUrl: '',
        allVideoUrls: [],
        allAudioUrls: [],
        title: (ctxTitle && ctxTitle.title) || '',
        duration: elDur,
        resolution: elRes,
        mediaEl: el
      };
    }

    return { awemeId: awemeId || '', vid: '', videoUrl: '', audioUrl: '', allVideoUrls: [], allAudioUrls: [], title: '', duration: elDur, resolution: elRes, mediaEl: el };
  }

  function syncActiveDouyinVideo(forceEmit = false, targetEl = null) {
    if (!isDouyinSite()) return null;
    const ctx = resolveActiveDouyinContext(targetEl);
    douyinCurrentActiveState = {
      awemeId: ctx.awemeId,
      vid: ctx.vid,
      videoUrl: ctx.videoUrl,
      audioUrl: ctx.audioUrl,
      title: ctx.title,
      duration: ctx.duration,
      resolution: ctx.resolution
    };

    const sig = `${ctx.awemeId}|${ctx.videoUrl}|${ctx.audioUrl}|${ctx.duration}`;
    if (ctx.videoUrl) {
      if (forceEmit || sig !== douyinLastEmitSig) {
        douyinLastEmitSig = sig;
        notifyMedia({
          url: ctx.videoUrl,
          audioUrl: ctx.audioUrl || '',
          title: ctx.title || '',
          titleMatched: Boolean(ctx.title && !isGenericFeedTitle(ctx.title)),
          mediaType: ctx.audioUrl ? 'dual_dash' : 'video',
          sourceType: 'douyin_active',
          awemeId: ctx.awemeId,
          vid: ctx.vid,
          videoUrlList: ctx.allVideoUrls || [],
          previewUrlList: ctx.previewUrlList || [],
          audioUrlList: ctx.allAudioUrls || [],
          duration: ctx.duration,
          resolution: ctx.resolution,
          isActivePlay: true,
          _mediaEl: ctx.mediaEl || null
        });
      }
    } else if (ctx.awemeId && (forceEmit || sig !== douyinLastEmitSig)) {
      douyinLastEmitSig = sig;
      try {
        window.postMessage({
          source: 'CATCATCH_DOUYIN_ACTIVE',
          payload: {
            awemeId: ctx.awemeId,
            vid: ctx.vid,
            title: ctx.title,
            duration: ctx.duration,
            resolution: ctx.resolution,
            pageUrl: window.location.href
          }
        }, '*');
      } catch (e) {}
    }
    return douyinCurrentActiveState;
  }

  // 2. Hook HTMLMediaElement (Video / Audio 播放与属性赋值)
  const origPlay = HTMLMediaElement.prototype.play;
  HTMLMediaElement.prototype.play = function () {
    try {
      const selfEl = this;
      if (isDouyinSite()) {
        setTimeout(() => {
          if (isDouyinActiveMediaEl(selfEl)) syncActiveDouyinVideo(true, selfEl);
        }, 30);
      }
      const src = this.currentSrc || this.src;
      if (src && !src.startsWith('blob:') && !src.startsWith('data:') && !isFragment(src)) {
        if (!isDouyinSite() || isDouyinActiveMediaEl(this)) {
          const isAudio = this instanceof HTMLAudioElement || this.tagName.toLowerCase() === 'audio';
          notifyMedia({
            url: src,
            mediaType: isAudio ? 'audio' : (PLAYLIST_REGEX.test(src) ? 'm3u8' : 'video'),
            sourceType: 'media_play',
            isActivePlay: !isDouyinSite() || isDouyinActiveMediaEl(this),
            _mediaEl: this
          });
        }
      }
    } catch (e) {}
    return origPlay.apply(this, arguments);
  };

  const origLoad = HTMLMediaElement.prototype.load;
  HTMLMediaElement.prototype.load = function () {
    try {
      const src = this.currentSrc || this.src;
      if (src && !src.startsWith('blob:') && !src.startsWith('data:') && !isFragment(src)) {
        if (!isDouyinSite() || isDouyinActiveMediaEl(this)) {
          const isAudio = this instanceof HTMLAudioElement || this.tagName.toLowerCase() === 'audio';
          notifyMedia({
            url: src,
            mediaType: isAudio ? 'audio' : (PLAYLIST_REGEX.test(src) ? 'm3u8' : 'video'),
            sourceType: 'media_load',
            _mediaEl: this
          });
        }
      }
    } catch (e) {}
    return origLoad.apply(this, arguments);
  };

  const origSrcDesc = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, 'src');
  if (origSrcDesc && origSrcDesc.set) {
    Object.defineProperty(HTMLMediaElement.prototype, 'src', {
      set: function (val) {
        if (val && typeof val === 'string' && !val.startsWith('blob:') && !val.startsWith('data:') && !isFragment(val)) {
          if (MEDIA_REGEX.test(val) || SHORT_VIDEO_CDN_REGEX.test(val) || STREAM_KEYWORD_REGEX.test(val)) {
            if (!isDouyinSite() || isDouyinActiveMediaEl(this)) {
              const isAudio = this instanceof HTMLAudioElement || this.tagName.toLowerCase() === 'audio';
              notifyMedia({
                url: val,
                mediaType: isAudio ? 'audio' : (PLAYLIST_REGEX.test(val) ? 'm3u8' : 'video'),
                sourceType: 'src_setter',
                _mediaEl: this
              });
            }
          }
        }
        return origSrcDesc.set.call(this, val);
      },
      get: origSrcDesc.get,
      configurable: true
    });
  }

  // 3. Hook Source 标签赋值
  const origSourceSrc = Object.getOwnPropertyDescriptor(HTMLSourceElement.prototype, 'src');
  if (origSourceSrc && origSourceSrc.set) {
    Object.defineProperty(HTMLSourceElement.prototype, 'src', {
      set: function (val) {
        if (val && typeof val === 'string' && !val.startsWith('blob:') && !val.startsWith('data:') && !isFragment(val)) {
          const owner = this.closest ? (this.closest('video, audio') || this) : this;
          if (!isDouyinSite() || isDouyinActiveMediaEl(owner)) {
            notifyMedia({
              url: val,
              mediaType: PLAYLIST_REGEX.test(val) ? 'm3u8' : 'video',
              sourceType: 'source_src_setter'
            });
          }
        }
        return origSourceSrc.set.call(this, val);
      },
      get: origSourceSrc.get,
      configurable: true
    });
  }

  // 4. Hook Fetch (全量网络嗅探，支持 URL匹配 + Content-Type检测 + Magic Header识别 + 抖音 Feed API 结构化提取)
  const origFetch = window.fetch;
  window.fetch = function (input, init) {
    let reqUrl = '';
    if (typeof input === 'string') {
      reqUrl = input;
    } else if (input && input.url) {
      reqUrl = input.url;
    }

    const p = origFetch.apply(this, arguments);
    p.then((res) => {
      try {
        if (!res || !res.ok || !res.headers) return;
        const ctype = (res.headers.get('content-type') || '').toLowerCase();
        const rawFin = res.url || reqUrl;
        const finalUrl = isYouTubeVodUrl(rawFin) ? sanitizeYouTubeStreamUrl(rawFin) : rawFin;
        if (!finalUrl || finalUrl.startsWith('blob:') || isFragment(finalUrl) || isLikelyNoiseUrl(finalUrl)) return;

        if (ctype.includes('mpegurl') || ctype.includes('dash+xml') || ctype.startsWith('video/') || ctype.startsWith('audio/')) {
          if (isYouTubeVodUrl(finalUrl)) {
            const isYtAud = ctype.startsWith('audio/') || /[?&]mime=audio/i.test(finalUrl);
            notifyMedia({
              url: finalUrl,
              mediaType: isYtAud ? 'audio' : 'video',
              mimeType: ctype,
              sourceType: 'youtube_fetch'
            });
            return;
          }
          if (isDouyinSite() || isDouyinVodUrl(finalUrl)) {
            const dyHit = lookupDouyinPathInfo(finalUrl);
            if (dyHit && douyinCurrentActiveState.awemeId && dyHit.awemeId !== douyinCurrentActiveState.awemeId) {
              return; // 非当前正在播放的视频预加载流，不污染抓包列表
            }
            const isAud = ctype.startsWith('audio/') || isDouyinAudioUrl(finalUrl) || (dyHit && dyHit.role === 'audio');
            notifyMedia({
              url: finalUrl,
              mediaType: (ctype.includes('mpegurl') || PLAYLIST_REGEX.test(finalUrl)) ? 'm3u8' : (isAud ? 'audio' : 'video'),
              mimeType: ctype,
              awemeId: dyHit ? dyHit.awemeId : '',
              ...douyinCatalogLists(dyHit),
              sourceType: 'fetch_content_type'
            });
          } else {
            notifyMedia({
              url: finalUrl,
              mediaType: (ctype.includes('mpegurl') || PLAYLIST_REGEX.test(finalUrl)) ? 'm3u8' : (ctype.startsWith('audio/') ? 'audio' : 'video'),
              mimeType: ctype,
              sourceType: 'fetch_content_type'
            });
          }
        } else if (ctype.includes('json') || (isDouyinSite() && (ctype.includes('text/x-component') || ctype.includes('text/plain')))) {
          if (isDouyinSite()) {
            res.clone().text().then((text) => {
              if (!text || text.length > 4500000) return;
              if (!/(aweme_id|awemeId|play_addr|playAddr|video_model|videoModel|bit_rate_audio|bitRateAudio)/i.test(text)) return;
              const items = extractDouyinAwemeFromText(text);
              if (items.length) {
                publishDouyinCatalog(items);
                setTimeout(() => syncActiveDouyinVideo(false), 60);
              }
            }).catch(() => {});
            return;
          }
          // 仅从明确的播放信息接口中提取媒体流，避免推荐列表 API 污染抓包列表
          if (!/(playurl|play_url|playinfo|video_info|player|detail|stream|vod|graphql)/i.test(finalUrl)) return;
          res.clone().text().then((text) => {
            if (!text || text.length > 2500000) return;
            if (inspectPlayApiJsonText(finalUrl, text)) return;
            const norm = text.replace(/\\\//g, '/').replace(/\\u002[fF]/g, '/').replace(/\\u0026/g, '&');
            const matches = norm.match(/https?:\/\/[^"'<>\s\\]+\.(?:m3u8|mpd|mp4|flv|webm)(?:\?[^"'<>\s\\]*)?/gi);
            if (matches) {
              const seenApi = new Set();
              for (const rawU of matches) {
                if (seenApi.has(rawU) || isFragment(rawU) || isLikelyNoiseUrl(rawU) || AD_HOST_OR_PATH_REGEX.test(rawU) || seenApi.size >= 2) continue;
                const idx = norm.indexOf(rawU);
                const near = norm.slice(Math.max(0, idx - 320), Math.min(norm.length, idx + 320));
                if (/["'](?:recommend|related|guess|hot_list|ad_list|banner|thumb|preview|poster|avatar)["']/i.test(near)) continue;
                seenApi.add(rawU);
                const tm = near.match(/["'](?:title|video_title|vod_name|name|desc)["']\s*:\s*["']([^"'\\]{2,100})["']/i);
                const nearTitle = tm ? cleanFeedTitle(tm[1]) : '';
                notifyMedia({
                  url: rawU,
                  mediaType: guessMediaType(rawU),
                  title: nearTitle && !isGenericFeedTitle(nearTitle) ? nearTitle : '',
                  titleMatched: Boolean(nearTitle && !isGenericFeedTitle(nearTitle)),
                  sourceType: 'fetch_json_media'
                });
              }
            }
          }).catch(() => {});
        } else if (ctype.includes('octet-stream') || ctype.includes('text/plain') || !ctype) {
          if ((isDouyinSite() || isDouyinVodUrl(finalUrl)) && isDouyinVodUrl(finalUrl)) {
            const dyHit = lookupDouyinPathInfo(finalUrl);
            if (dyHit && douyinCurrentActiveState.awemeId && dyHit.awemeId !== douyinCurrentActiveState.awemeId) {
              return;
            }
            const isAud = isDouyinAudioUrl(finalUrl) || (dyHit && dyHit.role === 'audio');
            notifyMedia({
              url: finalUrl,
              mediaType: isAud ? 'audio' : 'video',
              mimeType: ctype || 'application/octet-stream',
              awemeId: dyHit ? dyHit.awemeId : '',
              ...douyinCatalogLists(dyHit),
              sourceType: 'fetch_douyin_octet'
            });
            return;
          }
          // 猫抓核心逻辑：克隆并嗅探响应前缀，若为 #EXTM3U 清单则放行
          res.clone().text().then((text) => {
            if (text && text.trim().startsWith('#EXTM3U')) {
              notifyMedia({
                url: finalUrl,
                mediaType: 'm3u8',
                sourceType: 'fetch_magic_m3u8'
              });
            } else if (text && text.includes('<MPD') && text.includes('xmlns="urn:mpeg:dash:schema:mpd:2011"')) {
              notifyMedia({
                url: finalUrl,
                mediaType: 'mpd',
                sourceType: 'fetch_magic_mpd'
              });
            }
          }).catch(() => {});
        }
      } catch (e) {}
    }).catch(() => {});
    return p;
  };

  // 5. Hook XMLHttpRequest (全量 XHR 响应与 Magic Header 分析；仅在确认响应成功后再收集，避免失败/预取噪声)
  const origOpen = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (method, url) {
    this.__catcatch_url = url;
    return origOpen.apply(this, arguments);
  };

  const origSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.send = function (data) {
    this.addEventListener('load', function () {
      try {
        const u = this.__catcatch_url || this.responseURL;
        if (!u || u.startsWith('blob:') || isFragment(u)) return;
        const ctype = (this.getResponseHeader('Content-Type') || '').toLowerCase();
        if ((ctype.includes('json') || ctype.includes('text/x-component') || ctype.includes('text/plain')) && isDouyinSite()) {
          try {
            let items = [];
            if ((!this.responseType || this.responseType === 'text') && typeof this.responseText === 'string') {
              if (this.responseText.length <= 4500000 && /(aweme_id|awemeId|play_addr|playAddr|video_model|videoModel|bit_rate_audio|bitRateAudio)/i.test(this.responseText)) {
                items = extractDouyinAwemeFromText(this.responseText);
              }
            } else if (this.responseType === 'json' && this.response && typeof this.response === 'object') {
              items = walkDouyinJsonForAweme(this.response);
            }
            if (items.length) {
              publishDouyinCatalog(items);
              setTimeout(() => syncActiveDouyinVideo(false), 60);
            }
          } catch (e) {}
          return;
        }
        if (ctype.includes('mpegurl') || ctype.includes('dash+xml') || ctype.startsWith('video/') || ctype.startsWith('audio/')) {
          if (isDouyinSite() || isDouyinVodUrl(u)) {
            const dyHit = lookupDouyinPathInfo(u);
            if (dyHit && douyinCurrentActiveState.awemeId && dyHit.awemeId !== douyinCurrentActiveState.awemeId) {
              return;
            }
            const isAud = ctype.startsWith('audio/') || isDouyinAudioUrl(u) || (dyHit && dyHit.role === 'audio');
            notifyMedia({
              url: u,
              mediaType: (ctype.includes('mpegurl') || PLAYLIST_REGEX.test(u)) ? 'm3u8' : (isAud ? 'audio' : 'video'),
              mimeType: ctype,
              awemeId: dyHit ? dyHit.awemeId : '',
              ...douyinCatalogLists(dyHit),
              sourceType: 'xhr_content_type'
            });
          } else {
            const cleanXhrUrl = isYouTubeVodUrl(u) ? sanitizeYouTubeStreamUrl(u) : u;
            const isYtAud = isYouTubeVodUrl(cleanXhrUrl) && /[?&]mime=audio/i.test(cleanXhrUrl);
            notifyMedia({
              url: cleanXhrUrl,
              mediaType: (ctype.includes('mpegurl') || PLAYLIST_REGEX.test(cleanXhrUrl)) ? 'm3u8' : ((ctype.startsWith('audio/') || isYtAud) ? 'audio' : 'video'),
              mimeType: ctype,
              sourceType: isYouTubeVodUrl(cleanXhrUrl) ? 'youtube_xhr' : 'xhr_content_type'
            });
          }
        } else if (ctype.includes('json') || this.responseType === 'json') {
          if (/(playurl|play_url|playinfo|video_info|player|detail|stream|vod|graphql)/i.test(u)) {
            if (this.responseType === 'json' && this.response && typeof this.response === 'object') {
              inspectPlayApiJsonObj(u, this.response);
            } else if ((!this.responseType || this.responseType === 'text') && typeof this.responseText === 'string' && this.responseText.length <= 2500000) {
              inspectPlayApiJsonText(u, this.responseText);
            }
          }
        } else if (!this.responseType || this.responseType === 'text') {
          const prefix = typeof this.responseText === 'string' ? this.responseText.substring(0, 240).trim() : '';
          if (prefix.startsWith('#EXTM3U')) {
            notifyMedia({
              url: u,
              mediaType: 'm3u8',
              sourceType: 'xhr_magic_m3u8'
            });
          } else if (prefix.includes('<MPD') && prefix.includes('mpd')) {
            notifyMedia({
              url: u,
              mediaType: 'mpd',
              sourceType: 'xhr_magic_mpd'
            });
          }
        }
      } catch (e) {}
    });
    return origSend.apply(this, arguments);
  };

  // 6. Hook 业界主流 H5 播放器核心库 (Hls.js, Flv.js, Dash.js, DPlayer)
  function hookPlayerLibraries() {
    try {
      if (window.Hls && window.Hls.prototype && !window.Hls.prototype.__cc_wrapped) {
        const origHls = window.Hls.prototype.loadSource;
        window.Hls.prototype.loadSource = function (url) {
          if (url && typeof url === 'string') {
            notifyMedia({ url, mediaType: 'm3u8', sourceType: 'hls_js' });
          }
          return origHls.apply(this, arguments);
        };
        window.Hls.prototype.__cc_wrapped = true;
      }
    } catch (e) {}

    try {
      if (window.flvjs && !window.flvjs.__cc_wrapped) {
        const origFlv = window.flvjs.createPlayer;
        window.flvjs.createPlayer = function (mediaDataSource, config) {
          if (mediaDataSource && mediaDataSource.url) {
            notifyMedia({ url: mediaDataSource.url, mediaType: 'video', sourceType: 'flv_js' });
          }
          return origFlv.apply(this, arguments);
        };
        window.flvjs.__cc_wrapped = true;
      }
    } catch (e) {}

    try {
      if (window.dashjs && window.dashjs.MediaPlayer && !window.dashjs.__cc_wrapped) {
        const origDash = window.dashjs.MediaPlayer.prototype.attachSource;
        if (origDash) {
          window.dashjs.MediaPlayer.prototype.attachSource = function (url) {
            if (url && typeof url === 'string') {
              notifyMedia({ url, mediaType: 'mpd', sourceType: 'dash_js' });
            }
            return origDash.apply(this, arguments);
          };
        }
        window.dashjs.__cc_wrapped = true;
      }
    } catch (e) {}
  }
  hookPlayerLibraries();
  let hookTries = 0;
  const hookTimer = setInterval(() => {
    hookTries++;
    hookPlayerLibraries();
    if (hookTries > 25) clearInterval(hookTimer);
  }, 400);

  function rankBiliStreamUrls(urls) {
    const uniq = Array.from(new Set((urls || []).filter((u) => typeof u === 'string' && u.trim()).map((u) => u.trim())));
    const tier = (u) => {
      const low = u.toLowerCase();
      const isPcdn = /mcdn|mountaintoys\.cn|szbdyd\.com|:\d{4,5}\//.test(low);
      const isUpos = (/upos-|bilivideo\.com/.test(low)) && !isPcdn;
      return isUpos ? 0 : (isPcdn ? 2 : 1);
    };
    return uniq.sort((a, b) => tier(a) - tier(b));
  }

  function notifyBilibiliDash(dash, durlList, apiUrl = '') {
    try {
      const bCtx = syncBiliPageContextFromDom();
      let explicitBvidMatch = false;
      if (apiUrl && typeof apiUrl === 'string') {
        try {
          const au = new URL(apiUrl, window.location.href);
          const apiBvid = (au.searchParams.get('bvid') || '').trim();
          const apiCid = (au.searchParams.get('cid') || '').trim();
          if (apiBvid && (dash || (Array.isArray(durlList) && durlList.length > 0))) {
            biliPlayUrlCache.set(apiBvid.toLowerCase(), { dash, durl: durlList, apiUrl, ts: Date.now() });
            while (biliPlayUrlCache.size > 12) {
              biliPlayUrlCache.delete(biliPlayUrlCache.keys().next().value);
            }
          }
          if (bCtx.bvid && apiBvid) {
            if (apiBvid.toLowerCase() !== bCtx.bvid.toLowerCase()) {
              return false;
            }
            explicitBvidMatch = true;
          }
          if (bCtx.authoritative && bCtx.activeCid && apiCid && apiCid !== String(bCtx.activeCid)) {
            return false;
          }
        } catch (e) {}
      }
      if (dash && Array.isArray(dash.video) && dash.video.length > 0) {
        const videos = dash.video;
        const audios = Array.isArray(dash.audio) ? dash.audio : [];
        const pickBestV = (arr) => arr.reduce((prev, curr) => {
          const pid = prev.id || 0;
          const cid = curr.id || 0;
          if (cid !== pid) return cid > pid ? curr : prev;
          const pCodec = prev.codecid === 7 ? 2 : (prev.codecid === 12 ? 1 : 0);
          const cCodec = curr.codecid === 7 ? 2 : (curr.codecid === 12 ? 1 : 0);
          if (cCodec !== pCodec) return cCodec > pCodec ? curr : prev;
          return (curr.bandwidth || 0) > (prev.bandwidth || 0) ? curr : prev;
        }, arr[0]);
        const bestVideo = pickBestV(videos);
        const avcVideos = videos.filter((v) => v && (v.codecid === 7 || /avc1/i.test(String(v.codecs || ''))));
        const bestAvcVideo = avcVideos.length > 0 ? pickBestV(avcVideos) : null;
        const bestAudio = audios.length > 0 ? audios.reduce((prev, curr) => ((curr.id || 0) > (prev.id || 0) ? curr : prev), audios[0]) : null;
        const extractTrackUrls = (obj) => obj ? rankBiliStreamUrls([
          obj.baseUrl, obj.base_url,
          ...(Array.isArray(obj.backupUrl) ? obj.backupUrl : []),
          ...(Array.isArray(obj.backup_url) ? obj.backup_url : [])
        ]) : [];
        const vList = extractTrackUrls(bestVideo);
        const previewVList = bestAvcVideo ? extractTrackUrls(bestAvcVideo) : vList;
        const aList = extractTrackUrls(bestAudio);
        const vUrl = vList[0] || '';
        const aUrl = aList[0] || '';
        const streamCid = extractBiliCidFromUrl(vUrl) || (apiUrl ? ((apiUrl.match(/[?&]cid=(\d{6,14})/) || [])[1] || '') : '') || bCtx.activeCid || '';
        if (bCtx.authoritative && bCtx.activeCid && streamCid && String(streamCid) !== String(bCtx.activeCid)) {
          return false;
        }
        const isAuthoritative = Boolean(bCtx.authoritative || explicitBvidMatch);
        if (isAuthoritative && streamCid && (!bCtx.activeCid || !bCtx.authoritative)) {
          biliCurrentPageState.activeCid = streamCid;
          biliCurrentPageState.authoritative = true;
          window.postMessage({
            source: 'CATCATCH_BILI_ACTIVE',
            payload: { cid: streamCid, bvid: bCtx.bvid || '', pageUrl: window.location.href, authoritative: true }
          }, '*');
        }
        if (vUrl) {
          const domVid = document.querySelector('video');
          const domDur = domVid && Number.isFinite(domVid.duration) && domVid.duration > 0 ? Math.round(domVid.duration) : 0;
          const dashDur = Math.round(Number(dash.duration) || 0) || domDur;
          notifyMedia({
            url: vUrl,
            audioUrl: aUrl,
            videoUrlList: vList.slice(0, 10),
            previewUrlList: previewVList.slice(0, 8),
            audioUrlList: aList.slice(0, 10),
            cid: streamCid,
            bvid: bCtx.bvid || '',
            authoritative: isAuthoritative,
            duration: dashDur,
            isActivePlay: isAuthoritative,
            title: document.title || 'B站高清视频',
            resolution: (bestVideo.width && bestVideo.height) ? `${bestVideo.width}x${bestVideo.height}` : '',
            mediaType: 'bili_dash',
            sourceType: isAuthoritative ? 'bili_playinfo' : 'bili_playurl_other'
          });
          return true;
        }
      }
      if (Array.isArray(durlList) && durlList.length > 0 && durlList[0].url) {
        const dCid = extractBiliCidFromUrl(durlList[0].url) || bCtx.activeCid || '';
        if (bCtx.authoritative && bCtx.activeCid && dCid && String(dCid) !== String(bCtx.activeCid)) {
          return false;
        }
        const isAuthoritative = Boolean(bCtx.authoritative || explicitBvidMatch);
        notifyMedia({
          url: durlList[0].url,
          cid: dCid,
          bvid: bCtx.bvid || '',
          authoritative: isAuthoritative,
          isActivePlay: isAuthoritative,
          title: document.title || 'B站视频',
          mediaType: 'video',
          sourceType: 'bili_playinfo'
        });
        return true;
      }
    } catch (e) {}
    return false;
  }

  function inspectPlayApiJsonObj(apiUrl, obj, rawText = '') {
    try {
      if (!obj || typeof obj !== 'object') return false;
      const dataObj = (obj.data || obj.result) || obj;
      if (dataObj && (dataObj.dash || dataObj.durl)) {
        return notifyBilibiliDash(dataObj.dash, dataObj.durl, apiUrl);
      }
      if (obj.streamingData && (Array.isArray(obj.streamingData.adaptiveFormats) || Array.isArray(obj.streamingData.formats))) {
        return notifyYouTubePlayerData(obj);
      }
      // 快手 Web GraphQL visionVideoDetail 精准提取无水印视频
      if (/kuaishou\.com/i.test(location.hostname || '') || (rawText && /visionVideoDetail|photoUrl/i.test(rawText)) || obj?.data?.visionVideoDetail || obj?.visionVideoDetail) {
        const photo = obj?.data?.visionVideoDetail?.photo || obj?.visionVideoDetail?.photo;
        if (photo) {
          const candUrls = [];
          if (photo.photoUrl) candUrls.push(photo.photoUrl);
          const reps = photo?.manifest?.adaptationSet?.[0]?.representation;
          if (Array.isArray(reps)) {
            reps.forEach((r) => {
              if (r && r.url) candUrls.push(r.url);
              if (Array.isArray(r && r.backupUrl)) candUrls.push(...r.backupUrl);
            });
          }
          const clean = candUrls.find((u) => typeof u === 'string' && u.startsWith('http'));
          if (clean) {
            notifyMedia({
              url: clean,
              title: photo.caption || document.title || '快手视频',
              titleMatched: Boolean(photo.caption),
              mediaType: PLAYLIST_REGEX.test(clean) ? 'm3u8' : 'video',
              sourceType: 'kuaishou_graphql'
            });
            return true;
          }
        }
      }
    } catch (e) {}
    return false;
  }

  function inspectPlayApiJsonText(apiUrl, text) {
    try {
      if (!text || text.length < 16) return false;
      const obj = JSON.parse(text);
      return inspectPlayApiJsonObj(apiUrl, obj, text);
    } catch (e) {}
    return false;
  }

  function notifyYouTubePlayerData(playerObj) {
    try {
      if (!playerObj || typeof playerObj !== 'object') return false;
      const sd = playerObj.streamingData;
      if (!sd || typeof sd !== 'object') return false;
      const vd = playerObj.videoDetails || {};
      const vidId = String(vd.videoId || '');
      const rawTitle = cleanFeedTitle(vd.title || document.title || '');
      const dur = Math.round(Number(vd.lengthSeconds) || 0);

      const adaptive = Array.isArray(sd.adaptiveFormats) ? sd.adaptiveFormats : [];
      const prog = Array.isArray(sd.formats) ? sd.formats : [];

      const vids = [];
      const auds = [];
      adaptive.forEach((f) => {
        if (!f || !f.url) return;
        const cleanU = sanitizeYouTubeStreamUrl(f.url);
        const mt = String(f.mimeType || '').toLowerCase();
        if (mt.startsWith('audio/')) {
          auds.push({
            url: cleanU,
            isAac: mt.includes('audio/mp4') || mt.includes('mp4a'),
            bitrate: Number(f.bitrate) || 0
          });
        } else if (mt.startsWith('video/')) {
          vids.push({
            url: cleanU,
            isH264: mt.includes('avc1') || mt.includes('video/mp4'),
            h: Number(f.height) || 0,
            fps: Number(f.fps) || 0,
            bitrate: Number(f.bitrate) || 0,
            len: Number(f.contentLength) || 0
          });
        }
      });
      vids.sort((a, b) => {
        if (a.h !== b.h) return b.h - a.h;
        if (a.isH264 !== b.isH264) return a.isH264 ? -1 : 1;
        return b.bitrate - a.bitrate;
      });
      auds.sort((a, b) => {
        if (a.isAac !== b.isAac) return a.isAac ? -1 : 1;
        return b.bitrate - a.bitrate;
      });
      const h264Prog = prog.filter((f) => f && f.url).sort((a, b) => (Number(b.height) || 0) - (Number(a.height) || 0)).map((f) => sanitizeYouTubeStreamUrl(f.url));
      const h264Vids = vids.filter((v) => v.isH264).map((v) => v.url);

      if (vids.length > 0) {
        const bestV = vids[0];
        const bestA = auds[0] || null;
        notifyMedia({
          url: bestV.url,
          audioUrl: bestA ? bestA.url : '',
          videoUrlList: vids.map((v) => v.url).slice(0, 10),
          previewUrlList: Array.from(new Set([...h264Prog, ...h264Vids])).slice(0, 6),
          audioUrlList: auds.map((a) => a.url).slice(0, 6),
          title: rawTitle || 'YouTube高清视频',
          titleMatched: Boolean(rawTitle),
          duration: dur || 0,
          resolution: bestV.h ? `${bestV.h}P` : '',
          mediaType: bestA ? 'dual_dash' : 'video',
          isActivePlay: true,
          vid: vidId,
          sourceType: 'youtube_player'
        });
        return true;
      }
      if (h264Prog.length > 0) {
        notifyMedia({
          url: h264Prog[0],
          videoUrlList: h264Prog.slice(0, 6),
          previewUrlList: h264Prog.slice(0, 6),
          title: rawTitle || 'YouTube视频',
          titleMatched: Boolean(rawTitle),
          duration: dur || 0,
          mediaType: 'video',
          isActivePlay: true,
          vid: vidId,
          sourceType: 'youtube_player'
        });
        return true;
      }
    } catch (e) {}
    return false;
  }

  function checkYouTubePlayerInfo() {
    if (!isYouTubeSite()) return;
    try {
      if (window.ytInitialPlayerResponse) {
        notifyYouTubePlayerData(window.ytInitialPlayerResponse);
      }
    } catch (e) {}
  }

  // 7. B站原生 DASH 音画双轨实时深度解析与自动配对
  function checkBilibiliPlayInfo() {
    try {
      const bCtx = syncBiliPageContextFromDom();
      const cached = bCtx && bCtx.bvid ? biliPlayUrlCache.get(bCtx.bvid.toLowerCase()) : null;
      if (cached && Date.now() - cached.ts < 60000) {
        notifyBilibiliDash(cached.dash, cached.durl, cached.apiUrl);
      }
      const pi = window.__playinfo__;
      if (pi) {
        const raw = pi.data || pi.result || pi;
        if (raw && (raw.dash || raw.durl)) {
          notifyBilibiliDash(raw.dash, raw.durl, '');
        }
      }
    } catch (e) {}
  }

  // 监听 B站 __playinfo__ 变量注入或更新
  try {
    let playInfoVal = window.__playinfo__;
    checkBilibiliPlayInfo();
    checkYouTubePlayerInfo();
    Object.defineProperty(window, '__playinfo__', {
      configurable: true,
      enumerable: true,
      get: function () {
        return playInfoVal;
      },
      set: function (newVal) {
        playInfoVal = newVal;
        setTimeout(checkBilibiliPlayInfo, 50);
      }
    });
  } catch (e) {}

  // 8. 深度扫描页面上所有媒体元素、分发源以及已加载的网络资源缓存
  function checkExistingMedia() {
    checkBilibiliPlayInfo();
    checkYouTubePlayerInfo();
    if (isDouyinSite()) {
      scanDouyinSsrScripts();
      syncActiveDouyinVideo(false);
    }

    // 扫描 performance 资源加载记录 (仅真实音视频后缀/流，避免图片/脚本/接口噪声；抖音跳过历史预加载全量扫描)
    try {
      if (!isDouyinSite() && window.performance && typeof window.performance.getEntriesByType === 'function') {
        const resources = window.performance.getEntriesByType('resource');
        for (let i = 0; i < resources.length; i++) {
          const entry = resources[i];
          const u = entry.name;
          if (!u || u.startsWith('blob:') || isFragment(u) || isLikelyNoiseUrl(u) || AD_HOST_OR_PATH_REGEX.test(u)) continue;
          const sz = Number(entry.encodedBodySize || entry.transferSize || 0);
          if (sz > 0 && sz < 80 * 1024 && !PLAYLIST_REGEX.test(u) && !isBiliDashUrl(u)) continue;
          const isExplicitMedia = MEDIA_REGEX.test(u) || PLAYLIST_REGEX.test(u) || isBiliDashUrl(u);
          const isRealVideoEntry = (entry.initiatorType === 'video' || entry.initiatorType === 'audio') && SHORT_VIDEO_CDN_REGEX.test(u);
          if (isExplicitMedia || isRealVideoEntry) {
            notifyMedia({
              url: u,
              mediaType: PLAYLIST_REGEX.test(u) ? 'm3u8' : (AUDIO_REGEX.test(u) ? 'audio' : 'video'),
              sourceType: 'performance_resource'
            });
          }
        }
      }
    } catch (e) {}

    // 扫描 DOM 中的 video, audio, source 标签（含 Shadow DOM 与 data-src 懒加载）
    try {
      walkDomDeep(document, (el) => {
        const tag = (el.tagName || '').toLowerCase();
        const ownerMedia = tag === 'source' ? (el.closest('video, audio') || el) : el;
        if (isDouyinSite() && !isDouyinActiveMediaEl(ownerMedia)) return;
        if (isDecorativeOrPreviewMediaEl(ownerMedia)) return;
        const candidates = [
          el.currentSrc,
          el.src,
          el.getAttribute && el.getAttribute('src'),
          el.getAttribute && el.getAttribute('data-src'),
          el.getAttribute && el.getAttribute('data-video'),
          el.getAttribute && el.getAttribute('data-hls'),
          el.getAttribute && el.getAttribute('data-mp4')
        ].filter(Boolean);
        candidates.forEach((rawSrc) => {
          let src = String(rawSrc).trim();
          if (src.startsWith('//')) src = window.location.protocol + src;
          if (!src || src.startsWith('blob:') || src.startsWith('data:') || isFragment(src) || isLikelyNoiseUrl(src) || AD_HOST_OR_PATH_REGEX.test(src)) return;
          if (MEDIA_REGEX.test(src) || PLAYLIST_REGEX.test(src) || SHORT_VIDEO_CDN_REGEX.test(src)) {
            notifyMedia({
              url: src,
              mediaType: tag === 'audio' ? 'audio' : (PLAYLIST_REGEX.test(src) ? 'm3u8' : 'video'),
              sourceType: 'dom_element',
              isActivePlay: isDouyinSite() && isDouyinActiveMediaEl(ownerMedia),
              _mediaEl: ownerMedia
            });
          }
        });
      });
    } catch (e) {}

    // 扫描常见播放器实例与内联脚本中的隐藏流地址 (含 91porn strencode2 / VideoJS / DPlayer / Artplayer / player_aaaa)
    try {
      if (window.videojs && typeof window.videojs.getAllPlayers === 'function') {
        window.videojs.getAllPlayers().forEach((p) => {
          try {
            const s = (typeof p.currentSrc === 'function' ? p.currentSrc() : '') || (typeof p.src === 'function' ? p.src() : '');
            if (s && typeof s === 'string' && !s.startsWith('blob:')) {
              notifyMedia({ url: s, mediaType: guessMediaType(s), sourceType: 'videojs_player', _mediaEl: p.el_ || null });
            }
          } catch (e) {}
        });
      }
      if (window.jwplayer) {
        const jp = window.jwplayer();
        const pl = jp && typeof jp.getPlaylist === 'function' ? jp.getPlaylist() : null;
        if (Array.isArray(pl)) {
          pl.forEach((it) => {
            const s = it && (it.file || (it.sources && it.sources[0] && it.sources[0].file));
            if (s) notifyMedia({ url: s, mediaType: guessMediaType(s), title: it.title || '', titleMatched: Boolean(it.title), sourceType: 'jwplayer' });
          });
        }
      }
      if (window.player_aaaa && window.player_aaaa.url && /^https?:|^\/\//i.test(window.player_aaaa.url)) {
        const vName = window.player_aaaa.vod_data && window.player_aaaa.vod_data.vod_name;
        notifyMedia({
          url: window.player_aaaa.url,
          mediaType: guessMediaType(window.player_aaaa.url),
          title: vName || '',
          titleMatched: Boolean(vName),
          sourceType: 'player_aaaa'
        });
      }
    } catch (e) {}

    try {
      const scripts = document.querySelectorAll('script:not([src])');
      for (const sc of scripts) {
        let txt = sc.textContent || '';
        if (!txt || txt.length > 800000) continue;
        if (!/(player|dplayer|artplayer|xgplayer|ckplayer|jwplayer|hls|source|strencode|vod_url|playurl|m3u8|videojs|photoUrl|__APOLLO_STATE__|adaptationSet)/i.test(txt)) continue;
        // 尝试还原 URI 编码片段（常见于播放器页面的 <source> / strencode2 文本）
        if (txt.includes('%3C') || txt.includes('%3c') || txt.includes('http%3A') || txt.includes('http%3a')) {
          try { txt += '\n' + decodeURIComponent(txt); } catch (e) {}
        }
        const norm = txt.replace(/\\\//g, '/').replace(/\\u002[fF]/g, '/').replace(/\\u0026/g, '&');
        const urls = norm.match(/https?:\/\/[^"'<>\s\\`]+\.(?:m3u8|mpd|mp4|flv)(?:\?[^"'<>\s\\`]*)?/gi);
        if (urls) {
          const seenSc = new Set();
          for (const rawU of urls) {
            if (seenSc.has(rawU) || isFragment(rawU) || isLikelyNoiseUrl(rawU) || AD_HOST_OR_PATH_REGEX.test(rawU) || seenSc.size >= 2) continue;
            const idx = norm.indexOf(rawU);
            const near = norm.slice(Math.max(0, idx - 320), Math.min(norm.length, idx + 320));
            if (/["'](?:recommend|related|guess|hot_list|ad_list|banner|thumb|preview|poster|avatar)["']/i.test(near)) continue;
            seenSc.add(rawU);
            const tm = near.match(/["'](?:title|video_title|vod_name|name)["']\s*:\s*["']([^"'\\]{2,100})["']/i);
            const nearT = tm ? cleanFeedTitle(tm[1]) : '';
            notifyMedia({
              url: rawU,
              mediaType: guessMediaType(rawU),
              title: nearT && !isGenericFeedTitle(nearT) ? nearT : '',
              titleMatched: Boolean(nearT && !isGenericFeedTitle(nearT)),
              sourceType: 'inline_script_media'
            });
          }
        }
      }
    } catch (e) {}

    // 扫描 iframe 引用
    try {
      document.querySelectorAll('iframe').forEach((ifr) => {
        try {
          const iSrc = ifr.src || ifr.getAttribute('src');
          if (iSrc && (MEDIA_REGEX.test(iSrc) || PLAYLIST_REGEX.test(iSrc)) && !isFragment(iSrc)) {
            notifyMedia({
              url: iSrc,
              mediaType: PLAYLIST_REGEX.test(iSrc) ? 'm3u8' : 'video',
              sourceType: 'dom_iframe'
            });
          }
        } catch (e) {}
      });
    } catch (e) {}
  }

  // 9. DOM 动态元素监听 (针对现代 SPA / 动态渲染网页 + 抖音活跃视频切换跟踪)
  let douyinMutateTimer = null;
  try {
    const observer = new MutationObserver((mutations) => {
      let douyinChanged = false;
      for (const m of mutations) {
        if (m.type === 'attributes') {
          if (isDouyinSite() && (m.attributeName === 'data-e2e' || m.attributeName === 'class')) {
            const t = m.target;
            if (t && t.getAttribute && (t.getAttribute('data-e2e') === 'feed-active-video' || String(t.className || '').includes('active'))) {
              douyinChanged = true;
            }
          }
          continue;
        }
        for (const node of m.addedNodes) {
          if (node.nodeType !== 1) continue;
          if (isDouyinSite() && (node.tagName === 'VIDEO' || (node.querySelector && node.querySelector('video')))) {
            douyinChanged = true;
          }
          if (node.tagName === 'VIDEO' || node.tagName === 'AUDIO') {
            if (isDouyinSite() && !isDouyinActiveMediaEl(node)) continue;
            const src = node.currentSrc || node.src;
            if (src && !src.startsWith('blob:') && !isFragment(src)) {
              notifyMedia({
                url: src,
                mediaType: node.tagName === 'AUDIO' ? 'audio' : (PLAYLIST_REGEX.test(src) ? 'm3u8' : 'video'),
                sourceType: 'mutation_media',
                isActivePlay: isDouyinSite() && isDouyinActiveMediaEl(node),
                _mediaEl: node
              });
            }
          } else if (node.querySelectorAll) {
            node.querySelectorAll('video, audio, source').forEach((el) => {
              const owner = el.tagName === 'SOURCE' ? (el.closest('video, audio') || el) : el;
              if (isDouyinSite() && !isDouyinActiveMediaEl(owner)) return;
              const src = el.currentSrc || el.src;
              if (src && !src.startsWith('blob:') && !isFragment(src)) {
                if (MEDIA_REGEX.test(src) || PLAYLIST_REGEX.test(src) || SHORT_VIDEO_CDN_REGEX.test(src)) {
                  notifyMedia({
                    url: src,
                    mediaType: el.tagName === 'AUDIO' ? 'audio' : (PLAYLIST_REGEX.test(src) ? 'm3u8' : 'video'),
                    sourceType: 'mutation_child',
                    isActivePlay: isDouyinSite() && isDouyinActiveMediaEl(owner),
                    _mediaEl: owner
                  });
                }
              }
            });
          }
        }
      }
      if (douyinChanged && isDouyinSite()) {
        clearTimeout(douyinMutateTimer);
        douyinMutateTimer = setTimeout(() => syncActiveDouyinVideo(false), 90);
      }
    });
    const obsOpts = isDouyinSite()
      ? { childList: true, subtree: true, attributes: true, attributeFilter: ['data-e2e', 'class'] }
      : { childList: true, subtree: true };
    observer.observe(document.documentElement || document.body, obsOpts);
  } catch (e) {}

  // 监听来自扩展弹窗/content_script 的指令
  window.addEventListener('message', (event) => {
    if (!event.data) return;
    if (event.data.action === 'CATCATCH_DO_RESNIFF') {
      if (isDouyinSite()) {
        scanDouyinSsrScripts();
        syncActiveDouyinVideo(true);
      }
      checkExistingMedia();
    } else if (event.data.action === 'CATCATCH_GET_ACTIVE_DOUYIN_INFO') {
      const info = isDouyinSite() ? syncActiveDouyinVideo(false) : null;
      try {
        window.postMessage({
          source: 'CATCATCH_ACTIVE_DOUYIN_INFO',
          reqId: event.data.reqId || '',
          payload: info || douyinCurrentActiveState
        }, '*');
      } catch (e) {}
    }
  });

  // 监听页面播放事件
  const handleActivePlayEvent = (e) => {
    try {
      const el = e.target;
      if (el && (el.tagName === 'VIDEO' || el.tagName === 'AUDIO')) {
        if (isDouyinSite()) {
          if (isDouyinActiveMediaEl(el)) {
            syncActiveDouyinVideo(true, el);
          }
          return;
        }
        const src = el.currentSrc || el.src;
        if (src && !src.startsWith('blob:') && !src.startsWith('data:') && !isFragment(src)) {
          notifyMedia({
            url: src,
            mediaType: el.tagName.toLowerCase() === 'audio' ? 'audio' : (PLAYLIST_REGEX.test(src) ? 'm3u8' : 'video'),
            sourceType: 'event_play',
            isActivePlay: true,
            _mediaEl: el
          });
        }
      }
    } catch (e) {}
  };
  document.addEventListener('play', handleActivePlayEvent, true);
  document.addEventListener('playing', handleActivePlayEvent, true);

  if (isDouyinSite()) {
    hookDouyinPaceF();
    try {
      const wrapHistory = (fnName) => {
        const orig = history[fnName];
        if (typeof orig === 'function') {
          history[fnName] = function () {
            const ret = orig.apply(this, arguments);
            setTimeout(() => syncActiveDouyinVideo(true), 120);
            return ret;
          };
        }
      };
      wrapHistory('pushState');
      wrapHistory('replaceState');
      window.addEventListener('popstate', () => setTimeout(() => syncActiveDouyinVideo(true), 120));
      window.addEventListener('load', () => {
        scanDouyinSsrScripts();
        setTimeout(() => syncActiveDouyinVideo(false), 100);
      });
      setInterval(() => {
        if (document.visibilityState !== 'hidden') {
          if (douyinAwemeStore.size < 4) scanDouyinSsrScripts();
          syncActiveDouyinVideo(false);
        }
      }, 900);
    } catch (e) {}
  }

  if (isYouTubeSite()) {
    try {
      window.addEventListener('yt-navigate-finish', () => setTimeout(checkYouTubePlayerInfo, 180));
      window.addEventListener('yt-page-data-updated', () => setTimeout(checkYouTubePlayerInfo, 180));
      window.addEventListener('popstate', () => setTimeout(checkYouTubePlayerInfo, 180));
    } catch (e) {}
  }

  if (isBiliSite()) {
    try {
      const wrapBiliHist = (fnName) => {
        const orig = history[fnName];
        if (typeof orig === 'function') {
          history[fnName] = function () {
            const ret = orig.apply(this, arguments);
            setTimeout(() => { syncBiliPageContextFromDom(); checkBilibiliPlayInfo(); }, 80);
            setTimeout(() => { syncBiliPageContextFromDom(); checkBilibiliPlayInfo(); }, 500);
            return ret;
          };
        }
      };
      wrapBiliHist('pushState');
      wrapBiliHist('replaceState');
      window.addEventListener('popstate', () => setTimeout(() => { syncBiliPageContextFromDom(); checkBilibiliPlayInfo(); }, 180));
    } catch (e) {}
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', checkExistingMedia);
  } else {
    checkExistingMedia();
  }
})();
