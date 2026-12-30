// content_script.js - CatCatch Content Script & IDM Floating Bar
(function () {
  'use strict';

  // 1. 注入 inject.js 到宿主页面上下文
  function injectHookScript() {
    try {
      const script = document.createElement('script');
      script.src = chrome.runtime.getURL('inject.js');
      script.onload = function () {
        this.remove();
      };
      (document.head || document.documentElement).appendChild(script);
    } catch (e) {}
  }
  injectHookScript();

  // 兜底通道：部分站点 CSP 会拦截 <script src="chrome-extension://...">，
  // 改由 background 用 scripting API 注入 MAIN world（含深层 iframe），
  // inject.js 自带幂等标志，双通道不会重复 hook。
  const getBiliRouteKey = (href) => {
    try {
      const u = new URL(href || window.location.href);
      if (!/(?:^|\.)bilibili\.com$/i.test(u.hostname)) return '';
      const bv = (u.pathname || '').match(/\/video\/(BV[a-zA-Z0-9]+)/i);
      if (bv) return `bv:${bv[1]}:${u.searchParams.get('p') || '1'}`;
      const ep = (u.pathname || '').match(/\/bangumi\/play\/((?:ep|ss)\d+)/i);
      if (ep) return `pgc:${ep[1]}`;
    } catch (e) {}
    return '';
  };
  let lastBiliRouteKey = '';

  try {
    if (window === window.top) {
      const topHref = window.location.href;
      lastBiliRouteKey = getBiliRouteKey(topHref);
      chrome.runtime.sendMessage({ action: 'PAGE_RELOADED', pageUrl: topHref }).catch(() => {});
      if (lastBiliRouteKey) {
        chrome.runtime.sendMessage({ action: 'BILI_RESOLVE_TAB', data: { pageUrl: topHref, force: false } }).catch(() => {});
      }
      if (/(?:^|\.)bilibili\.com$/i.test(window.location.hostname || '')) {
        const checkBiliSpaNav = () => {
          const curHref = window.location.href;
          const curKey = getBiliRouteKey(curHref);
          if (curKey && curKey !== lastBiliRouteKey) {
            lastBiliRouteKey = curKey;
            chrome.runtime.sendMessage({ action: 'BILI_RESOLVE_TAB', data: { pageUrl: curHref, force: true } }).catch(() => {});
            try { window.postMessage({ action: 'CATCATCH_DO_RESNIFF' }, '*'); } catch (e) {}
          } else if (!curKey) {
            lastBiliRouteKey = '';
          }
        };
        window.addEventListener('popstate', () => setTimeout(checkBiliSpaNav, 80));
        window.addEventListener('hashchange', () => setTimeout(checkBiliSpaNav, 80));
        setInterval(checkBiliSpaNav, 450);
      }
    }
    chrome.runtime.sendMessage({ action: 'ENSURE_MAIN_INJECT' }).catch(() => {});
  } catch (e) {}

  // 网页视频倍速与音量增强控制（支持 0.25x~16.0x 倍速与最高 800 倍音量增益）
  const pageMediaControl = { rate: 1.0, volume: 1.0, muted: false };
  const gainNodeMap = new WeakMap();
  let sharedAudioCtx = null;

  async function ensureGainNode(el) {
    try {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtx) return null;
      if (!sharedAudioCtx) sharedAudioCtx = new AudioCtx();
      if (sharedAudioCtx.state === 'suspended') {
        await sharedAudioCtx.resume().catch(() => {});
      }
      if (sharedAudioCtx.state !== 'running') {
        return null;
      }
      let entry = gainNodeMap.get(el);
      if (!entry) {
        const src = sharedAudioCtx.createMediaElementSource(el);
        const gain = sharedAudioCtx.createGain();
        src.connect(gain);
        gain.connect(sharedAudioCtx.destination);
        entry = { gain };
        gainNodeMap.set(el, entry);
      }
      return entry.gain;
    } catch (e) {
      return null;
    }
  }

  function applyMediaControlToEl(el) {
    if (!el || (el.tagName !== 'VIDEO' && el.tagName !== 'AUDIO')) return;
    try {
      const targetRate = Math.max(0.25, Math.min(16.0, Number(pageMediaControl.rate) || 1.0));
      if (Math.abs((el.playbackRate || 1) - targetRate) > 0.01) {
        el.playbackRate = targetRate;
      }
      const vol = Math.max(0, Math.min(800.0, Number(pageMediaControl.volume)));
      const normalizedVol = Number.isFinite(vol) ? vol : 1.0;
      if (pageMediaControl.viaTabCapture && normalizedVol > 1.0) {
        el.muted = Boolean(pageMediaControl.muted);
        el.volume = 1.0;
        return;
      }
      el.muted = Boolean(pageMediaControl.muted) || normalizedVol === 0;
      if (normalizedVol <= 1.0) {
        el.volume = normalizedVol;
        const existingGain = gainNodeMap.get(el);
        if (existingGain && existingGain.gain) {
          existingGain.gain.gain.value = 1.0;
        }
      } else {
        el.volume = 1.0;
        ensureGainNode(el).then((g) => {
          if (g) g.gain.value = Math.max(0, Math.min(800.0, Number(pageMediaControl.volume) || 1.0));
        });
      }
    } catch (e) {}
  }

  function applyPageMediaControl(nextState, persist = true) {
    if (nextState) {
      if (nextState.rate !== undefined) {
        pageMediaControl.rate = Math.max(0.25, Math.min(16.0, Number(nextState.rate) || 1.0));
      }
      if (nextState.volume !== undefined) {
        const v = Number(nextState.volume);
        if (Number.isFinite(v)) pageMediaControl.volume = Math.max(0, Math.min(800.0, v));
      }
      if (nextState.muted !== undefined) {
        pageMediaControl.muted = Boolean(nextState.muted);
      }
      if (nextState.viaTabCapture !== undefined) {
        pageMediaControl.viaTabCapture = Boolean(nextState.viaTabCapture);
      }
    }
    document.querySelectorAll('video, audio').forEach((el) => applyMediaControlToEl(el));
    if (persist) {
      try {
        chrome.storage.local.set({ mediaPlayerControl: { ...pageMediaControl } }).catch(() => {});
      } catch (e) {}
    }
    return { ...pageMediaControl };
  }

  function isCustomizedMediaControl() {
    return (
      Math.abs(pageMediaControl.rate - 1.0) > 0.01 ||
      Math.abs(pageMediaControl.volume - 1.0) > 0.01 ||
      pageMediaControl.muted
    );
  }

  try {
    chrome.storage.local.get(['mediaPlayerControl'], (res) => {
      if (res && res.mediaPlayerControl) {
        if (res.mediaPlayerControl.rate !== undefined) {
          pageMediaControl.rate = Math.max(0.25, Math.min(16.0, Number(res.mediaPlayerControl.rate) || 1.0));
        }
        if (res.mediaPlayerControl.volume !== undefined) {
          pageMediaControl.volume = Math.max(0, Math.min(800.0, Number(res.mediaPlayerControl.volume)));
        }
        if (res.mediaPlayerControl.muted !== undefined) pageMediaControl.muted = Boolean(res.mediaPlayerControl.muted);
        if (isCustomizedMediaControl()) {
          applyPageMediaControl(null, false);
        }
      }
    });
    document.addEventListener('play', (e) => {
      if (e.target && (e.target.tagName === 'VIDEO' || e.target.tagName === 'AUDIO') && isCustomizedMediaControl()) {
        applyMediaControlToEl(e.target);
      }
    }, true);
    document.addEventListener('loadedmetadata', (e) => {
      if (e.target && (e.target.tagName === 'VIDEO' || e.target.tagName === 'AUDIO') && isCustomizedMediaControl()) {
        applyMediaControlToEl(e.target);
      }
    }, true);
  } catch (e) {}

  // ==================== 网站视频偏好记忆 & 实时 DOM 定位提取 ====================
  let extSitePrefs = [];
  function loadExtSitePrefs() {
    try {
      chrome.storage.local.get(['sitePreferences'], (res) => {
        if (res && Array.isArray(res.sitePreferences)) {
          extSitePrefs = res.sitePreferences;
        }
      });
    } catch (e) {}
  }
  loadExtSitePrefs();

  function extNormalizeHost(u) {
    try {
      const h = new URL(u.includes('://') ? u : `https://${u}`).hostname.toLowerCase();
      return h.startsWith('www.') && h.length > 4 ? h.slice(4) : h;
    } catch (e) {
      return '';
    }
  }

  function extDomainMatches(pageHost, prefDom) {
    if (!pageHost || !prefDom) return false;
    const d = prefDom.toLowerCase().replace(/^www\./, '');
    if (pageHost === d || pageHost.endsWith('.' + d)) return true;
    const hp = pageHost.split('.');
    const dp = d.split('.');
    if (hp.length >= 2 && dp.length >= 2) {
      return hp.slice(-2).join('.') === dp.slice(-2).join('.');
    }
    return false;
  }

  function extNormalizePageKey(u) {
    try {
      const urlObj = new URL(u);
      const drop = new Set(['t', 'ts', 'timestamp', '_', 'rand', 'nonce', 'c', 'spm', 'from', 'ref', 'share', 'st', 'e', 'token', 'sign', 'sig', 'expires', 'expire', 'exp', 'auth', 'auth_key', 'key', 'fbclid', 'gclid']);
      const kept = [];
      Array.from(urlObj.searchParams.keys()).sort().forEach((k) => {
        const kl = k.toLowerCase();
        if (drop.has(kl) || kl.startsWith('utm_')) return;
        const v = urlObj.searchParams.get(k);
        if (v) kept.push(`${k}=${v}`);
      });
      const host = urlObj.hostname.toLowerCase().replace(/^www\./, '');
      const path = (urlObj.pathname || '').replace(/\/+$/, '');
      return kept.length ? `${host}${path}?${kept.join('&')}` : `${host}${path}`;
    } catch (e) {
      return String(u || '').split('#')[0];
    }
  }

  function getSortedDomainPreferRules(pageUrl) {
    const pageHost = extNormalizeHost(pageUrl || window.location.href);
    if (!pageHost || !Array.isArray(extSitePrefs)) return [];
    return extSitePrefs
      .filter((p) => (p.pref_mode || 'prefer') !== 'exclude' && extDomainMatches(pageHost, p.domain || ''))
      .slice()
      .sort((a, b) => {
        const pa = Number(a.priority) || 0;
        const pb = Number(b.priority) || 0;
        if (pa !== pb) return pb - pa;
        return (Number(b.updated_at) || 0) - (Number(a.updated_at) || 0);
      });
  }

  function extractTitleByLocatorFromDom(rule) {
    const r = String(rule || '').trim();
    if (!r) return '';
    const noiseRe = /^(?:首页|登录|注册|播放器|无标题|untitled|index|default|video|loading|请稍候)$/i;
    const cleanTxt = (s) => String(s || '')
      .replace(/\s+/g, ' ')
      .replace(/^(?:正在播放|当前播放|在线播放|高清观看|免费观看)\s*[:：]?\s*/i, '')
      .trim();
    try {
      let el = null;
      if (r.startsWith('meta:')) {
        const mk = r.slice(5).trim();
        const m = document.querySelector(`meta[property="${CSS.escape(mk)}"], meta[name="${CSS.escape(mk)}"]`);
        if (m && m.getAttribute('content')) {
          const val = cleanTxt(m.getAttribute('content'));
          return val.length >= 2 && !noiseRe.test(val) ? val : '';
        }
        return '';
      }
      if (r.startsWith('json:')) {
        const jk = r.slice(5).trim();
        const re = new RegExp(`"${jk.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}"\\s*:\\s*"([^"\\\\]{2,120})"`, 'i');
        const scripts = document.querySelectorAll('script');
        for (const sc of scripts) {
          const mm = (sc.textContent || '').match(re);
          if (mm && mm[1]) {
            const val = cleanTxt(mm[1]);
            if (val.length >= 2 && !noiseRe.test(val)) return val;
          }
        }
        return '';
      }
      if (r.startsWith('id:') && r.includes('>')) {
        const [cid, ctag] = r.slice(3).split('>', 2);
        el = document.querySelector(`#${CSS.escape(cid.trim())} ${ctag.trim()}`);
      } else if (r.startsWith('class:') && r.includes('>')) {
        const [ccls, ctag] = r.slice(6).split('>', 2);
        el = document.querySelector(`.${CSS.escape(ccls.trim())} ${ctag.trim()}`);
      } else if (r.startsWith('tag:')) {
        el = document.querySelector(r.slice(4).trim());
      } else {
        el = document.querySelector(r);
      }
      if (el && el.textContent) {
        const val = cleanTxt(el.textContent);
        if (val.length >= 2 && !noiseRe.test(val)) return val;
      }
    } catch (e) {}
    return '';
  }

  function inferLocatorsFromLiveDom(targetTitle, targetVideoUrl) {
    let tLoc = '';
    let vLoc = '';
    const rawT = String(targetTitle || '').trim();
    const cleanT = rawT.replace(/^[《「【"'\s]+|[》」】"'\s]+$/g, '').trim();
    const genericCls = new Set(['active', 'clearfix', 'wrap', 'wrapper', 'container', 'content', 'main', 'box', 'row', 'col', 'item', 'inner', 'header', 'footer']);

    if (cleanT.length >= 2) {
      const cands = [];
      try {
        const nodes = document.querySelectorAll('h1,h2,h3,h4,h5,h6,span,p,li,a,div');
        nodes.forEach((el) => {
          const txt = (el.textContent || '').replace(/\s+/g, ' ').trim();
          if (!txt || (!txt.includes(cleanT) && (!rawT || !txt.includes(rawT)))) return;
          if (txt.length > Math.max(cleanT.length + 50, 140)) return;
          const tagL = el.tagName.toLowerCase();
          const priBase = tagL.startsWith('h') ? 0 : (tagL !== 'div' ? 1 : 2);
          if (el.id && /^[a-zA-Z0-9_-]+$/.test(el.id)) {
            cands.push({ pri: priBase, len: txt.length, rule: `#${el.id}` });
          }
          if (el.classList && el.classList.length > 0) {
            const clsList = Array.from(el.classList).filter((c) => c.length >= 2 && !genericCls.has(c.toLowerCase()));
            if (clsList.length > 0) {
              const bestC = clsList.find((c) => /title|name/i.test(c)) || clsList[0];
              if (/^[a-zA-Z0-9_-]+$/.test(bestC)) {
                cands.push({ pri: priBase, len: txt.length, rule: `${tagL}.${bestC}` });
              }
            }
          }
          const parent = el.parentElement;
          if (parent) {
            if (parent.id && /^[a-zA-Z0-9_-]+$/.test(parent.id)) {
              cands.push({ pri: 3, len: txt.length, rule: `id:${parent.id}>${tagL}` });
            } else if (parent.classList && parent.classList.length > 0) {
              const pCls = Array.from(parent.classList).filter((c) => c.length >= 2 && !genericCls.has(c.toLowerCase()));
              if (pCls.length > 0 && /^[a-zA-Z0-9_-]+$/.test(pCls[0])) {
                cands.push({ pri: 4, len: txt.length, rule: `class:${pCls[0]}>${tagL}` });
              }
            }
          }
          if (tagL.startsWith('h')) {
            cands.push({ pri: 5, len: txt.length, rule: `tag:${tagL}` });
          }
        });
      } catch (e) {}

      try {
        document.querySelectorAll('meta[property], meta[name]').forEach((m) => {
          const content = (m.getAttribute('content') || '').trim();
          const key = m.getAttribute('property') || m.getAttribute('name') || '';
          if (key && content.includes(cleanT)) {
            cands.push({ pri: 5, len: content.length, rule: `meta:${key}` });
          }
        });
      } catch (e) {}

      cands.sort((a, b) => (a.pri - b.pri) || (a.len - b.len));
      for (const c of cands) {
        const ext = extractTitleByLocatorFromDom(c.rule);
        if (ext && (ext === cleanT || ext === rawT || (ext.includes(cleanT) && ext.length <= cleanT.length + 16))) {
          tLoc = c.rule;
          break;
        }
      }
    }

    const cleanV = String(targetVideoUrl || '').trim();
    if (cleanV) {
      const vBase = cleanV.split('?')[0];
      const vTok = vBase.replace(/\/+$/, '').split('/').pop() || vBase;
      const vSearch = vTok.length >= 5 ? vTok : vBase;
      try {
        const htmlTxt = document.documentElement ? document.documentElement.innerHTML : '';
        if (htmlTxt.includes('player_aaaa') && htmlTxt.includes(vSearch)) {
          vLoc = 'script:player_aaaa';
        } else {
          const esc = vSearch.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
          const jm = htmlTxt.match(new RegExp(`"(url|video_url|videoUrl|file|play_url|src)"\\s*:\\s*"[^"]*${esc}`, 'i'));
          if (jm && jm[1]) {
            vLoc = `json:${jm[1]}`;
          } else if (document.querySelector(`video[src*="${vSearch}"], video source[src*="${vSearch}"]`)) {
            vLoc = 'tag:video_source';
          } else {
            try {
              const uo = new URL(cleanV);
              const segs = uo.pathname.split('/').filter(Boolean);
              if (segs.length >= 2) vLoc = `path:/${segs[0]}/${segs[1]}`;
              else if (segs.length === 1) vLoc = `path:/${segs[0]}`;
            } catch (e) {}
          }
        }
      } catch (e) {}
    }
    return { title_locator: tLoc, video_locator: vLoc };
  }

  function extractPrefTitlesFromDom(pageUrl) {
    const rules = getSortedDomainPreferRules(pageUrl || window.location.href);
    const out = [];
    const seen = new Set();
    const curKey = extNormalizePageKey(pageUrl || window.location.href);
    for (const r of rules) {
      if (curKey && r.page_key && r.page_key === curKey && r.title) {
        const t0 = String(r.title).trim();
        if (t0 && !seen.has(t0.toLowerCase())) {
          seen.add(t0.toLowerCase());
          out.push(t0);
        }
      }
      if (r.title_locator) {
        const ext = extractTitleByLocatorFromDom(r.title_locator);
        if (ext && !seen.has(ext.toLowerCase())) {
          seen.add(ext.toLowerCase());
          out.push(ext);
        }
      }
    }
    return out;
  }

  if (typeof ExtI18n !== 'undefined') {
    ExtI18n.initLang();
  }
  try {
    chrome.storage.onChanged.addListener((changes, area) => {
      if (area === 'local') {
        if (changes.extension_language && typeof ExtI18n !== 'undefined') {
          ExtI18n.setLang(changes.extension_language.newValue);
        }
        if (changes.sitePreferences) {
          extSitePrefs = Array.isArray(changes.sitePreferences.newValue) ? changes.sitePreferences.newValue : [];
        }
      }
    });
  } catch (e) {}

  function toBase64(str) {
    if (!str) return '';
    try {
      return btoa(unescape(encodeURIComponent(str)));
    } catch (e) {
      return btoa(str);
    }
  }

  // 精确分片识别：清单 (m3u8/mpd) 永不被当作切片丢弃
  const PLAYLIST_REGEX = /\.(m3u8|mpd)(\?|#|$)/i;
  const SEGMENT_REGEX = /\.(ts|m4s|m4v|mp2t|cmfv|cmfa|vtt|srt|ass|key)(\?|#|$)/i;
  const NON_MEDIA_EXT_REGEX = /\.(html?|php|asp|aspx|jsp|json|xml|css|js|jsx|mjs|tsx?|jpg|jpeg|png|webp|avif|gif|svg|ico|bmp|woff2?|ttf|eot|otf|wasm)(\?|#|$)/i;
  function isBiliDashUrl(url) {
    if (!url || typeof url !== 'string') return false;
    const clean = url.split('#')[0];
    const pathPart = clean.split('?')[0];
    if (NON_MEDIA_EXT_REGEX.test(pathPart)) return false;
    return /(?:(?:bilivideo\.(?:com|cn)|mountaintoys\.cn|szbdyd\.com|hdslb\.com).*?(?:\.(?:m4s|mp4|flv)(?:\?|#|$)|\/upgcxcode\/|\bgen=playurlv3\b)|\/upgcxcode\/\d+\/\d+\/\d+.*?\.(?:m4s|mp4|flv)|\b\d{6,14}(?:_[a-z0-9]+)?(?:-\d+)?-\d{2,6}\.m4s(?:\?|#|$))/i.test(clean);
  }
  function isDouyinSite() {
    const host = (window.location.hostname || '').toLowerCase();
    return host.includes('douyin.com') || host.includes('iesdouyin.com');
  }
  function isDouyinVodUrl(url) {
    if (!url) return false;
    return /(douyinvod\.com|bytevcloudvod\.com|(?:douyin|iesdouyin|snssdk)\.com\/aweme\/v\d+\/play)/i.test(url);
  }
  function isFragmentUrl(url) {
    if (!url) return true;
    const clean = String(url).split('#')[0];
    if (PLAYLIST_REGEX.test(clean)) return false;
    if (isBiliDashUrl(clean)) return false;
    if (/(^|\/)(init\.mp4|init\.m4s)$/i.test(clean.split('?')[0])) return true;
    if (/(^|\/)(segment|chunk|frag|seg|part)[-_.]?\d+\.(ts|m4s|mp4|m4v)/i.test(clean)) return true;
    if (isDouyinVodUrl(clean)) return false;
    if (SEGMENT_REGEX.test(clean)) return true;
    return false;
  }
  function getActiveDouyinVideoEl() {
    const activeWrap = document.querySelector('[data-e2e="feed-active-video"]');
    if (activeWrap) {
      const v = activeWrap.querySelector('video');
      if (v) return v;
    }
    const vw = window.innerWidth || 1280;
    const vh = window.innerHeight || 720;
    const videos = Array.from(document.querySelectorAll('video'));
    let best = null;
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
      if (score > bestScore) { bestScore = score; best = v; }
    }
    return best;
  }
  function queryActiveDouyinInfoFromPage(timeoutMs = 150) {
    if (!isDouyinSite()) return Promise.resolve(null);
    return new Promise((resolve) => {
      const reqId = 'dy_' + Date.now() + '_' + Math.random().toString(36).slice(2, 7);
      let done = false;
      const timer = setTimeout(() => {
        if (!done) {
          done = true;
          window.removeEventListener('message', onMsg);
          resolve(null);
        }
      }, timeoutMs);
      function onMsg(ev) {
        if (ev.source !== window || !ev.data || ev.data.source !== 'CATCATCH_ACTIVE_DOUYIN_INFO' || ev.data.reqId !== reqId) return;
        if (!done) {
          done = true;
          clearTimeout(timer);
          window.removeEventListener('message', onMsg);
          resolve(ev.data.payload || null);
        }
      }
      window.addEventListener('message', onMsg);
      try {
        window.postMessage({ action: 'CATCATCH_GET_ACTIVE_DOUYIN_INFO', reqId }, '*');
      } catch (e) {
        if (!done) {
          done = true;
          clearTimeout(timer);
          window.removeEventListener('message', onMsg);
          resolve(null);
        }
      }
    });
  }

  // 标题清理与播放器名字剔除助手
  function isPlayerOrGenericTitle(title) {
    if (!title) return true;
    const t = title.trim().toLowerCase();
    const generic = [
      'dplayer', 'ckplayer', 'artplayer', 'xgplayer', 'aliplayer', 'player',
      'video', 'iframe', 'play', 'mp4', 'm3u8', 'media', '播放器', '视频播放',
      '全屏视频播放器', '全屏播放器', 'html5视频播放器', '网页视频播放器',
      '无标题', 'untitled', 'index', 'default', '91porn', 'chinese homemade video'
    ];
    if (generic.includes(t) || generic.some(g => t === `${g}.html` || t === `${g}.php`)) return true;
    if (t.includes('播放器') || t.includes('player') || t === '全屏视频' || t === '视频播放') return true;
    return false;
  }

  function cleanVideoTitle(raw, fallbackTabTitle) {
    let title = (raw || '').replace(/[\r\n\t]+/g, ' ').replace(/\s+/g, ' ').trim();
    if (isPlayerOrGenericTitle(title)) {
      if (fallbackTabTitle && !isPlayerOrGenericTitle(fallbackTabTitle)) {
        title = fallbackTabTitle.trim();
      } else {
        title = '';
      }
    }
    // 移除前缀与末尾播放器标识与站点噪声后缀（含 91Porn / MacCMS 影视站）
    title = title.replace(/^(?:正在播放|当前播放|在线播放|高清观看)\s*[:：]?\s*/i, '');
    title = title.replace(/\s*[-_—|]?\s*(?:第\s*\d+\s*[集话期]|高清观看|完整版在线|免费在线).*$/i, '');
    title = title.replace(/\s*[-_—|]\s*(DPlayer|ckplayer|Artplayer|xgplayer|Aliplayer|网页播放器|H5播放器)\s*$/i, '');
    title = title.replace(/\s*[-_—|]\s*(?:Chinese\s+homemade\s+video|91\s*Porn|91视频|国产自拍).*$/i, '');
    title = title.replace(/\s*[-_—|]\s*(在线播放|在线观看|高清在线|免费在线|完整版在线|高清播放).*$/i, '');
    const defaultTitle = typeof ExtI18n !== 'undefined' ? ExtI18n.t('cap_default_video_title') : '网页视频';
    return title.trim() || fallbackTabTitle || defaultTitle;
  }

  // 2. 接收来自 inject.js 的深层嗅探消息与抖音目录/活跃视频状态
  window.addEventListener('message', (event) => {
    if (event.source !== window || !event.data) return;
    if (event.data.source === 'CATCATCH_BILI_ACTIVE' && event.data.payload) {
      chrome.runtime.sendMessage({
        action: 'BILI_ACTIVE_VIDEO',
        data: event.data.payload
      }).catch(() => {});
      return;
    }
    if (event.data.source === 'CATCATCH_BILI_ROUTE' && event.data.payload) {
      const rUrl = event.data.payload.pageUrl || window.location.href;
      const rKey = getBiliRouteKey(rUrl);
      if (rKey) {
        lastBiliRouteKey = rKey;
        chrome.runtime.sendMessage({
          action: 'BILI_RESOLVE_TAB',
          data: { pageUrl: rUrl, force: true }
        }).catch(() => {});
      }
      return;
    }
    if (event.data.source === 'CATCATCH_DOUYIN_CATALOG' && event.data.payload) {
      chrome.runtime.sendMessage({
        action: 'DOUYIN_CATALOG',
        data: event.data.payload
      }).catch(() => {});
      return;
    }
    if (event.data.source === 'CATCATCH_DOUYIN_ACTIVE' && event.data.payload) {
      chrome.runtime.sendMessage({
        action: 'DOUYIN_ACTIVE_VIDEO',
        data: event.data.payload
      }).catch(() => {});
      return;
    }
    if (event.data.source !== 'CATCATCH_INJECTOR') return;
    const payload = event.data.payload;
    if (!payload || !payload.url || payload.url.startsWith('blob:') || isFragmentUrl(payload.url)) return;

    try {
      const ctx = collectTitleContext(null, '', payload.url);
      if (ctx.matchedSpecific) {
        if (!payload.titleMatched || isPlayerOrGenericTitle(payload.title)) {
          payload.title = ctx.candidates[0] || payload.title;
        }
        payload.titleMatched = true;
        const merged = [];
        if (payload.title && !merged.includes(payload.title)) merged.push(payload.title);
        ctx.candidates.forEach((c) => { if (c && !merged.includes(c)) merged.push(c); });
        payload.titleCandidates = merged.slice(0, 12);
      } else if (!Array.isArray(payload.titleCandidates) || payload.titleCandidates.length === 0) {
        payload.titleCandidates = ctx.candidates;
        if (payload.titleCandidates.length > 0 && isPlayerOrGenericTitle(payload.title)) {
          payload.title = payload.titleCandidates[0];
        }
      }
    } catch (e) {}

    chrome.runtime.sendMessage({
      action: 'SNIFFED_MEDIA',
      data: payload
    }).catch(() => {});
  });

  // 通用网页与主流平台同系列 / 合集列表智能 DOM 扫描器
  function scanPageSeriesList() {
    const href = window.location.href;
    const host = window.location.hostname.toLowerCase();
    const pageTitle = cleanVideoTitle(document.title);
    const episodes = [];
    const seen = new Set();
    let seriesTitle = pageTitle;
    let currentIndex = 0;

    function addEp(title, epUrl, durText, isCurrent) {
      if (!epUrl) return;
      let absUrl = '';
      try {
        absUrl = new URL(epUrl, href).href;
      } catch (e) {
        return;
      }
      if (seen.has(absUrl)) return;
      seen.add(absUrl);
      const cleanTitle = (title || '').replace(/\s+/g, ' ').trim();
      if (!cleanTitle) return;

      let durSec = 0;
      if (durText) {
        const parts = durText.trim().split(':').map(n => parseInt(n, 10));
        if (parts.length === 2 && !isNaN(parts[0]) && !isNaN(parts[1])) {
          durSec = parts[0] * 60 + parts[1];
        } else if (parts.length === 3 && !isNaN(parts[0]) && !isNaN(parts[1]) && !isNaN(parts[2])) {
          durSec = parts[0] * 3600 + parts[1] * 60 + parts[2];
        }
      }

      if (isCurrent || absUrl === href) {
        currentIndex = episodes.length;
      }
      episodes.push({
        index: episodes.length + 1,
        title: cleanTitle,
        page_url: absUrl,
        duration: durSec
      });
    }

    // 1. Bilibili DOM 结构探测 (新版 video-pod、多P分集、UP主合集、番剧)
    if (host.includes('bilibili.com')) {
      const podHeader = document.querySelector('.video-pod__header .title, .base-video-sections-v1 .first-line-title, .multi-page .head-con h3');
      if (podHeader && podHeader.textContent) {
        seriesTitle = podHeader.textContent.trim();
      }

      // 新版 video-pod 分P / 合集卡片
      const podItems = document.querySelectorAll('.video-pod__list .pod-item, .video-pod__list .video-pod__item');
      if (podItems.length > 1) {
        const bvMatch = href.match(/(BV[a-zA-Z0-9]+)/);
        const curBv = bvMatch ? bvMatch[1] : '';
        podItems.forEach((item, idx) => {
          const titleEl = item.querySelector('.title-txt, .title, a');
          const durEl = item.querySelector('.stat-item.duration, .duration');
          const linkEl = item.tagName === 'A' ? item : item.querySelector('a');
          const dataKey = item.getAttribute('data-key') || '';
          let epUrl = linkEl ? linkEl.getAttribute('href') : '';
          if (!epUrl && dataKey && dataKey.startsWith('BV')) {
            epUrl = `https://www.bilibili.com/video/${dataKey}`;
          } else if (!epUrl && curBv) {
            epUrl = `https://www.bilibili.com/video/${curBv}?p=${idx + 1}`;
          }
          const isCur = item.classList.contains('active') || !!item.querySelector('.active');
          addEp(titleEl ? titleEl.textContent : `P${idx + 1}`, epUrl, durEl ? durEl.textContent : '', isCur);
        });
      }

      // 经典多P列表 (.multi-page .list-box li)
      if (episodes.length < 2) {
        const pItems = document.querySelectorAll('.multi-page .list-box li, .cur-list .list-box li');
        if (pItems.length > 1) {
          pItems.forEach((li, idx) => {
            const a = li.querySelector('a');
            const partEl = li.querySelector('.part') || a;
            const durEl = li.querySelector('.duration');
            const epHref = a ? a.getAttribute('href') : `?p=${idx + 1}`;
            const isCur = li.classList.contains('on') || li.classList.contains('watched');
            addEp(partEl ? partEl.textContent : `P${idx + 1}`, epHref, durEl ? durEl.textContent : '', isCur);
          });
        }
      }

      // 旧版合集列表 (.video-episode-card)
      if (episodes.length < 2) {
        const epCards = document.querySelectorAll('.base-video-sections-v1 .video-episode-card');
        if (epCards.length > 1) {
          epCards.forEach((card) => {
            const titleEl = card.querySelector('.video-episode-card__info-title');
            const durEl = card.querySelector('.video-episode-card__info-duration');
            const a = card.querySelector('a');
            const isCur = !!card.querySelector('.video-episode-card__info-playing');
            if (a) addEp(titleEl ? titleEl.textContent : a.textContent, a.getAttribute('href'), durEl ? durEl.textContent : '', isCur);
          });
        }
      }

      // 番剧选集
      if (episodes.length < 2) {
        const bgItems = document.querySelectorAll('[class*="eplist"] a, [class*="ep-list"] a');
        if (bgItems.length > 1) {
          bgItems.forEach((a) => {
            const h = a.getAttribute('href') || '';
            if (h.includes('/bangumi/play/')) {
              addEp(a.getAttribute('title') || a.textContent, h, '', a.className.includes('active'));
            }
          });
        }
      }
    }

    // 2. YouTube 播放列表 DOM 探测
    if (episodes.length < 2 && host.includes('youtube.com')) {
      const ytItems = document.querySelectorAll('ytd-playlist-panel-video-renderer');
      if (ytItems.length > 1) {
        const ytTitle = document.querySelector('ytd-playlist-panel-renderer .title');
        if (ytTitle && ytTitle.textContent) seriesTitle = ytTitle.textContent.trim();
        ytItems.forEach((el) => {
          const a = el.querySelector('a#wc-endpoint');
          const tEl = el.querySelector('#video-title');
          const dEl = el.querySelector('span.ytd-thumbnail-overlay-time-status-renderer');
          if (a) addEp(tEl ? tEl.textContent : a.textContent, a.getAttribute('href'), dEl ? dEl.textContent : '', el.hasAttribute('selected'));
        });
      }
    }

    // 3. 通用网页（影视剧/课程/播客/专辑）剧集链路智能启发式探测
    if (episodes.length < 2) {
      const baseParsed = new URL(href);
      const basePath = baseParsed.pathname.replace(/\/$/, '');
      const pathPrefix = basePath.replace(/\d+(?=(?:\.[a-z]+)?$)/i, '');
      const epRegex = /(第\s*\d+\s*[集话期章讲节课部回]|EP?\s*\d+|P\d+|^\d{1,3}$|^(?:集|话|期|课)\s*\d+)/i;
      const noiseRegex = /(次觀看|次观看|views|已完結|已完结|全\s*\d+\s*集)/i;

      const matchedPattern = [];
      const matchedLabel = [];
      document.querySelectorAll('a[href]').forEach((a) => {
        const rawHref = a.getAttribute('href') || '';
        if (!rawHref || rawHref.startsWith('javascript:') || rawHref.startsWith('#') || rawHref.startsWith('mailto:')) return;
        let u;
        try { u = new URL(rawHref, href); } catch (e) { return; }
        if (u.hostname !== baseParsed.hostname) return;

        const txt = (a.getAttribute('title') || a.textContent || '').replace(/\s+/g, ' ').trim();
        if (!txt || txt.length > 50 || noiseRegex.test(txt)) return;

        const uPath = u.pathname.replace(/\/$/, '');
        const samePattern = pathPrefix && pathPrefix.length > 3 && uPath.startsWith(pathPrefix) && uPath !== pathPrefix;
        if (samePattern) {
          matchedPattern.push({ title: txt, url: u.href, cur: u.href === href });
        } else if (epRegex.test(txt)) {
          matchedLabel.push({ title: txt, url: u.href, cur: u.href === href });
        }
      });

      const pool = matchedPattern.length >= 2 ? matchedPattern : matchedLabel;
      if (pool.length >= 2) {
        const actionPrefixRe = /^(?:從|从|立即|开始|開始|观看|觀看|正在).*?(?:開始|开始|播放|观看|觀看)$|^(?:上一集|下一集|播放|正在播放)$/;
        const dedupMap = new Map();
        pool.slice(0, 150).forEach((it) => {
          if (dedupMap.has(it.url)) {
            const prev = dedupMap.get(it.url);
            if (actionPrefixRe.test(prev.title) && !actionPrefixRe.test(it.title)) {
              prev.title = it.title;
            }
          } else {
            dedupMap.set(it.url, { ...it });
          }
        });
        dedupMap.forEach((it) => addEp(it.title, it.url, '', it.cur));
      }
    }

    // 优化合集文件夹命名：优先提取 "系列 · 剧名" 或多集共同前缀，避免取到网站品牌名
    const mSer = (document.title || '').match(/(?:系列|合集|剧集)\s*[·:：]\s*([^|—\-]+)/);
    if (mSer && mSer[1].trim()) {
      seriesTitle = mSer[1].trim();
    } else if (episodes.length >= 2) {
      const ep0Base = String(episodes[0].title || '').replace(/\s*[·\-—]\s*第?\s*\d+\s*[集话期章节].*$/, '').trim();
      if (ep0Base.length >= 2 && episodes.slice(0, 3).every((ep) => String(ep.title || '').includes(ep0Base))) {
        seriesTitle = ep0Base;
      }
    }
    if (episodes.length >= 2) {
      const hasNum = episodes.some((ep) => /第\s*\d+\s*[集话期章节]/.test(ep.title || ''));
      if (hasNum) {
        episodes.sort((a, b) => {
          const ma = String(a.title || '').match(/第\s*(\d+)\s*[集话期章节]/);
          const mb = String(b.title || '').match(/第\s*(\d+)\s*[集话期章节]/);
          const na = ma ? parseInt(ma[1], 10) : 999999;
          const nb = mb ? parseInt(mb[1], 10) : 999999;
          return na !== nb ? na - nb : a.index - b.index;
        });
        episodes.forEach((ep, idx) => { ep.index = idx + 1; });
      }
    }

    return {
      has_series: episodes.length > 1,
      series_title: seriesTitle || pageTitle,
      total: episodes.length,
      current_index: currentIndex,
      page_url: href,
      episodes: episodes
    };
  }

  // 响应来自 popup 的深度重新嗅探与同系列扫描指令
  function isGenericFeedTitle(title) {
    const s = (title || '').trim();
    if (!s || /^(video|untitled|index)$/i.test(s) || s.includes('未命名')) return true;
    return /^[^\-—|]{1,12}\s*[-—|]\s*(记录美好生活|首页|推荐|发现|精选|热门)$/.test(s);
  }

  function cleanFeedTitle(raw) {
    if (!raw) return '';
    let s = String(raw).replace(/[\r\n\t]+/g, ' ').replace(/\s+/g, ' ').trim();
    s = s.replace(/\s+#[^\s#]+/g, '').trim();
    if (s.length > 96) s = s.slice(0, 94).trim();
    return s;
  }

  function extractUrlTokensForMatch(u) {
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

  function walkElementsDeep(root, fn) {
    try {
      root.querySelectorAll('video, audio, source, a[href], [data-src], [data-video], [data-hls], [data-mp4]').forEach(fn);
      root.querySelectorAll('*').forEach((el) => {
        if (el.shadowRoot) walkElementsDeep(el.shadowRoot, fn);
      });
    } catch (e) {}
  }

  function findElementByStreamUrl(streamUrl) {
    if (!streamUrl) return null;
    const tokens = extractUrlTokensForMatch(streamUrl);
    let bestEl = null;
    walkElementsDeep(document, (el) => {
      if (bestEl) return;
      const vals = [
        el.currentSrc, el.src,
        el.getAttribute && el.getAttribute('src'),
        el.getAttribute && el.getAttribute('href'),
        el.getAttribute && el.getAttribute('data-src'),
        el.getAttribute && el.getAttribute('data-video'),
        el.getAttribute && el.getAttribute('data-hls'),
        el.getAttribute && el.getAttribute('data-mp4')
      ].filter(Boolean);
      if (el.tagName === 'VIDEO' || el.tagName === 'AUDIO') {
        el.querySelectorAll('source').forEach((s) => {
          if (s.src) vals.push(s.src);
          const ds = s.getAttribute('data-src');
          if (ds) vals.push(ds);
        });
      }
      for (const v of vals) {
        if (v === streamUrl || tokens.some((tk) => tk && v.includes(tk))) {
          bestEl = el.tagName === 'SOURCE' ? (el.closest('video, audio') || el) : el;
          return;
        }
      }
    });
    return bestEl;
  }

  function extractExclusiveContainerTitles(targetEl) {
    const out = [];
    if (!targetEl || targetEl.nodeType !== 1) return out;
    const addTxt = (raw) => {
      if (raw && typeof raw === 'string') out.push(raw);
    };
    ['title', 'aria-label', 'data-title', 'data-name', 'alt'].forEach((attr) => {
      addTxt(targetEl.getAttribute(attr));
    });
    let cur = targetEl.parentElement;
    for (let depth = 0; depth < 8 && cur && cur !== document.body && cur !== document.documentElement; depth++) {
      // 如果此祖先包含多个 video，停止继续向上以防止跨卡片串用同一个标题
      if (cur.querySelectorAll && cur.querySelectorAll('video').length > 1) break;
      const descEl = cur.querySelector('[data-e2e="video-desc"], [data-e2e*="video-info"] h1, [data-e2e*="detail"] h1, [class*="video-info-detail"] [class*="title"]');
      if (descEl) addTxt(cleanFeedTitle(descEl.textContent));
      cur.querySelectorAll('#videodetails h4, .login_register_header, h1, h2, h3, h4, h5, .video-title, .vod-title, .vod_name, .title, figcaption, [class*="title"], a[title], img[alt]').forEach((node, idx) => {
        if (idx < 8) {
          addTxt(node.getAttribute('title') || node.getAttribute('alt') || node.textContent);
        }
      });
      if (out.some((x) => x && !isPlayerOrGenericTitle(x) && !isGenericFeedTitle(x))) break;
      cur = cur.parentElement;
    }
    return out;
  }

  function extractInlineScriptTitleForUrl(streamUrl) {
    if (!streamUrl) return '';
    const tokens = extractUrlTokensForMatch(streamUrl);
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
          let slice = txt.slice(winStart, Math.min(txt.length, idx + 500));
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
            const t = cleanVideoTitle(m[1]);
            const d = Math.abs(m.index - localPos);
            if (t && !isPlayerOrGenericTitle(t) && d < bestDist) {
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

  function extractActiveVideoTitle(mediaEl) {
    try {
      const vw = window.innerWidth || 1280;
      const vh = window.innerHeight || 720;
      let target = (mediaEl && mediaEl.nodeType === 1) ? mediaEl : null;
      if (!target) {
        const videos = Array.from(document.querySelectorAll('video'));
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
      }
      const scopes = [];
      if (target) {
        let cur = target;
        for (let i = 0; i < 8 && cur && cur !== document.body; i++) {
          if (cur.querySelectorAll && cur.querySelectorAll('video').length > 1) break;
          if (cur.matches && cur.matches('[data-e2e*="feed"], [data-e2e*="video"], [class*="swiper-slide-active"], [class*="xgplayer"], [class*="player"], [class*="feed"], article, .well, .item, .card')) {
            scopes.push(cur);
          }
          cur = cur.parentElement;
        }
        if (target.parentElement) scopes.push(target.parentElement);
      }
      for (const sc of scopes) {
        const descEl = sc.querySelector('[data-e2e="video-desc"], [data-e2e*="video-info"] h1, [data-e2e*="detail"] h1, [class*="video-info-detail"] [class*="title"], [class*="desc"], [class*="caption"]');
        const authEl = sc.querySelector('[data-e2e="feed-video-nickname"], [data-e2e*="user-info"] [class*="name"], [data-e2e*="author"] span, [class*="account-name"], [class*="author-name"]');
        const desc = cleanFeedTitle(descEl ? descEl.textContent : '');
        const auth = cleanFeedTitle((authEl ? authEl.textContent : '').replace(/^@+/, ''));
        if (desc && desc.length >= 2) {
          return auth && !desc.includes(auth) ? `${desc} - ${auth}` : desc;
        }
        if (auth && auth.length >= 2) return auth;
      }
    } catch (e) {}
    return '';
  }

  function resolveBestPageTitle(mediaEl, streamUrl) {
    const cands = collectTitleCandidates(mediaEl, '', streamUrl);
    if (cands.length > 0) return cands[0];
    return cleanVideoTitle(document.title);
  }

  function collectTitleContext(mediaEl, extraTabTitle = '', streamUrl = '') {
    const list = [];
    const seen = new Set();
    let matchedSpecific = false;
    let prefMatched = false;

    function pushCand(raw, cleanSuffix = true, isSpecific = false) {
      if (!raw || typeof raw !== 'string') return;
      let s = raw.replace(/[\r\n\t]+/g, ' ').replace(/\s+/g, ' ').trim();
      if (!s || s.length < 2) return;
      if (s.length > 120) s = s.slice(0, 118).trim();
      if (isPlayerOrGenericTitle(s) || isGenericFeedTitle(s)) return;
      if (isSpecific) matchedSpecific = true;
      if (cleanSuffix) {
        const stripped = cleanVideoTitle(s);
        // 优先提取清洗并拆分分隔符后的精简正片标题作为首选，再保留完整原标题供备选
        const firstSeg = (stripped || s).split(/\s*(?:\||—|–| - | _ )\s*/)[0].trim();
        if (firstSeg && firstSeg.length >= 2 && firstSeg.length < s.length && !isPlayerOrGenericTitle(firstSeg) && !isGenericFeedTitle(firstSeg)) {
          const fkey = firstSeg.toLowerCase();
          if (!seen.has(fkey)) {
            seen.add(fkey);
            list.push(firstSeg);
          }
        }
        if (stripped && stripped.length >= 2 && !isPlayerOrGenericTitle(stripped) && !isGenericFeedTitle(stripped)) {
          const skey = stripped.toLowerCase();
          if (!seen.has(skey)) {
            seen.add(skey);
            list.push(stripped);
          }
        }
      }
      const key = s.toLowerCase();
      if (!seen.has(key)) {
        seen.add(key);
        list.push(s);
      }
    }

    // -1. 最高优先级：按网站偏好定位规则（支持全站域名生效 + 自定义优先级/时间排序）实时抓取当前页片名
    try {
      const prefTitles = extractPrefTitlesFromDom(window.location.href);
      if (prefTitles.length > 0) {
        prefMatched = true;
        prefTitles.forEach((pt) => pushCand(pt, false, true));
      }
    } catch (e) {}

    // 0. 若传入 streamUrl，优先精准定位该流所属的 DOM 节点 / 卡片容器 / 内联 JSON，实现多视频页面一视频一标题！
    let resolvedEl = (mediaEl && mediaEl.nodeType === 1) ? mediaEl : null;
    if (!resolvedEl && streamUrl) {
      resolvedEl = findElementByStreamUrl(streamUrl);
      const inlineT = extractInlineScriptTitleForUrl(streamUrl);
      if (inlineT) pushCand(inlineT, true, true);
    }
    if (resolvedEl) {
      const containerTitles = extractExclusiveContainerTitles(resolvedEl);
      containerTitles.forEach((ct) => pushCand(ct, true, true));
    }

    // 1. 活跃视频容器 / 播放器上下文标题
    pushCand(extractActiveVideoTitle(resolvedEl), false, Boolean(resolvedEl));

    // 2. 视频详情页高优先级标题节点（适配 91Porn #videodetails h4 等 H4 详情站点，优先于整页 <title>）
    try {
      document.querySelectorAll('#videodetails h4, h4.login_register_header, #videodetails .login_register_header, .video_title, #video_title').forEach((el, idx) => {
        if (idx < 3) pushCand(el.textContent, true, true);
      });
    } catch (e) {}

    // 3. 结构化 Meta 标签 (og:title / twitter:title / itemprop)
    [
      'meta[property="og:title"]',
      'meta[name="twitter:title"]',
      'meta[itemprop="name"]',
      'meta[name="title"]',
      'meta[name="keywords"]'
    ].forEach((sel) => {
      try {
        const el = document.querySelector(sel);
        if (el) {
          const content = el.getAttribute('content') || '';
          if (sel.includes('keywords')) {
            const kwFirst = content.split(/[,，]/)[0];
            if (kwFirst && kwFirst.length >= 3) pushCand(kwFirst, false);
          } else {
            pushCand(content, true);
          }
        }
      } catch (e) {}
    });

    // 4. JSON-LD 结构化数据标题
    try {
      document.querySelectorAll('script[type="application/ld+json"]').forEach((sc, idx) => {
        if (idx > 4) return;
        const txt = (sc.textContent || '').trim();
        if (!txt || txt.length > 50000) return;
        try {
          const obj = JSON.parse(txt);
          const arr = Array.isArray(obj) ? obj : [obj];
          arr.forEach((o) => {
            if (o && typeof o === 'object') {
              if (o.headline) pushCand(String(o.headline), true);
              if (o.name) pushCand(String(o.name), true);
            }
          });
        } catch (e) {}
      });
    } catch (e) {}

    // 5. 页面主标题 (h1 / h2 / h4 / 常见视频标题选择器)
    try {
      document.querySelectorAll('h1, h2, .video-title, h1.tit, .vod_name, .detail-title, .entry-title, .post-title').forEach((el, idx) => {
        if (idx < 8) pushCand(el.textContent, true);
      });
    } catch (e) {}

    // 6. 网页 document.title（先加清洗后版本，再保留完整原标题供选择）
    const cleanedDoc = cleanVideoTitle(document.title);
    pushCand(cleanedDoc, true);
    pushCand(document.title, false);
    if (extraTabTitle) pushCand(extraTabTitle, true);

    return { candidates: list.slice(0, 12), matchedSpecific, prefMatched };
  }

  function collectTitleCandidates(mediaEl, extraTabTitle = '', streamUrl = '') {
    return collectTitleContext(mediaEl, extraTabTitle, streamUrl).candidates;
  }

  chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
    if (message && message.action === 'FIND_PREF_LOCATORS') {
      try {
        const loc = inferLocatorsFromLiveDom(message.title || '', message.videoUrl || '');
        sendResponse({ success: true, ...loc });
      } catch (e) {
        sendResponse({ success: false, title_locator: '', video_locator: '' });
      }
      return true;
    }

    if (message && message.action === 'GET_ACTIVE_VIDEO_TITLE') {
      try {
        const ctx = collectTitleContext(null, '', message.streamUrl || '');
        sendResponse({
          success: true,
          title: ctx.candidates[0] || cleanVideoTitle(document.title),
          candidates: ctx.candidates,
          matchedSpecific: ctx.matchedSpecific,
          prefMatched: ctx.prefMatched
        });
      } catch (e) {
        sendResponse({ success: false, title: cleanVideoTitle(document.title), candidates: [], matchedSpecific: false, prefMatched: false });
      }
      return true;
    }

    if (message && message.action === 'SCAN_SERIES_LIST') {
      try {
        const result = scanPageSeriesList();
        sendResponse({ success: true, series: result });
      } catch (e) {
        sendResponse({ success: false, error: String(e) });
      }
      return true;
    }

    if (message && message.action === 'GET_PAGE_MEDIA_STATE') {
      const mediaNodes = document.querySelectorAll('video, audio');
      const activeEl = (isDouyinSite() && getActiveDouyinVideoEl()) || mediaNodes[0] || null;
      const curRate = activeEl ? Number(activeEl.playbackRate || pageMediaControl.rate || 1) : pageMediaControl.rate;
      const existingGain = activeEl ? gainNodeMap.get(activeEl) : null;
      const curVol = (pageMediaControl.viaTabCapture && pageMediaControl.volume > 1)
        ? pageMediaControl.volume
        : (existingGain && existingGain.gain && existingGain.gain.gain.value > 1
          ? existingGain.gain.gain.value
          : (activeEl ? Number(activeEl.volume) : pageMediaControl.volume));
      const curMuted = activeEl ? Boolean(activeEl.muted) : pageMediaControl.muted;
      sendResponse({
        hasMedia: mediaNodes.length > 0,
        rate: Number((curRate || 1).toFixed(2)),
        volume: Number((Number.isFinite(curVol) ? curVol : 1).toFixed(2)),
        muted: curMuted
      });
      return true;
    }

    if (message && message.action === 'SET_PAGE_MEDIA_STATE') {
      const applied = applyPageMediaControl(message.data || {}, true);
      sendResponse({ status: 'ok', ...applied });
      return true;
    }

    if (message && message.action === 'RESNIFF_ACTIVE_TAB') {
      try {
        window.postMessage({ action: 'CATCATCH_DO_RESNIFF' }, '*');
      } catch (e) {}
      try {
        const targets = isDouyinSite()
          ? (() => { const av = getActiveDouyinVideoEl(); return av ? [av] : []; })()
          : Array.from(document.querySelectorAll('video, audio'));
        targets.forEach((el) => {
          const src = el.currentSrc || el.src || el.getAttribute('data-src') || el.getAttribute('data-video');
          const ctx = collectTitleContext(el, '', src || '');
          const titleCandidates = ctx.candidates;
          const resolvedTitle = titleCandidates[0] || resolveBestPageTitle(el, src || '');
          if (src && !src.startsWith('blob:') && !isFragmentUrl(src)) {
            chrome.runtime.sendMessage({
              action: 'SNIFFED_MEDIA',
              data: {
                url: src,
                title: resolvedTitle,
                titleMatched: ctx.matchedSpecific,
                titleCandidates: titleCandidates,
                pageUrl: window.location.href,
                referer: window.location.href,
                mediaType: el.tagName.toLowerCase() === 'audio' ? 'audio' : (PLAYLIST_REGEX.test(src) ? 'm3u8' : 'video'),
                isActivePlay: isDouyinSite(),
                sourceType: 'content_script_resniff'
              }
            }).catch(() => {});
          }
          el.querySelectorAll('source').forEach((s) => {
            const sSrc = s.src || s.getAttribute('src') || s.getAttribute('data-src');
            if (sSrc && !sSrc.startsWith('blob:') && !isFragmentUrl(sSrc)) {
              const sCtx = collectTitleContext(el, '', sSrc);
              chrome.runtime.sendMessage({
                action: 'SNIFFED_MEDIA',
                data: {
                  url: sSrc,
                  title: (sCtx.candidates[0] || resolvedTitle),
                  titleMatched: sCtx.matchedSpecific || ctx.matchedSpecific,
                  titleCandidates: sCtx.candidates.length ? sCtx.candidates : titleCandidates,
                  pageUrl: window.location.href,
                  referer: window.location.href,
                  mediaType: PLAYLIST_REGEX.test(sSrc) ? 'm3u8' : 'video',
                  isActivePlay: isDouyinSite(),
                  sourceType: 'content_script_resniff_source'
                }
              }).catch(() => {});
            }
          });
        });
      } catch (e) {}
      sendResponse({ status: 'ok' });
    }
    return true;
  });

  // 3. IDM 悬浮下载条 (支持闲置自动渐隐、标签页切换清理与一键关闭)
  let activeFloatingBtn = null;
  let activePanel = null;
  let autoHideTimer = null;
  let isMouseOverBtn = false;

  const SVG_DOWNLOAD_ICON = `<svg class="catcatch-icon-svg" viewBox="0 0 24 24" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
    <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path>
    <polyline points="7 10 12 15 17 10"></polyline>
    <line x1="12" y1="15" x2="12" y2="3"></line>
  </svg>`;

  function resetAutoHideTimer(delay = 3500) {
    if (autoHideTimer) clearTimeout(autoHideTimer);
    if (activePanel) return; // 详情面板展开时不自动隐藏
    autoHideTimer = setTimeout(() => {
      if (activeFloatingBtn && !activePanel && !isMouseOverBtn) {
        activeFloatingBtn.classList.add('catcatch-btn-hidden');
        activeFloatingBtn.style.display = 'none';
      }
    }, delay);
  }

  function initFloatingDownloadBar() {
    document.addEventListener('mouseover', handleMouseOver, true);

    document.addEventListener('play', (e) => {
      if (e.target && (e.target.tagName === 'VIDEO' || e.target.tagName === 'AUDIO')) {
        showFloatingBarForMedia(e.target);
      }
    }, true);

    // 点击页面任意外部空白处关闭详情面板
    document.addEventListener('click', (e) => {
      if (activePanel && !activePanel.contains(e.target) && (!activeFloatingBtn || !activeFloatingBtn.contains(e.target))) {
        if (activePanel) {
          activePanel.remove();
          activePanel = null;
        }
        resetAutoHideTimer(2000);
      }
    }, true);
  }

  function handleMouseOver(e) {
    const target = e.target;
    if (!target) return;
    if (target.tagName === 'VIDEO' || (target.tagName === 'DIV' && target.querySelector('video'))) {
      const videoEl = target.tagName === 'VIDEO' ? target : target.querySelector('video');
      if (videoEl && !videoEl.__catcatch_dismissed) {
        showFloatingBarForMedia(videoEl);
      }
    }
  }

  /**
   * 把播放器真实元数据同步回后台。
   * streamUrl 会把更新精确锁定到"当前正在播的这条流"，
   * 避免把整片时长写到同页面的 6 秒广告切片上。
   */
  function syncMediaMetadata(mediaEl) {
    if (!mediaEl) return;
    const rawDur = Number(mediaEl.duration);
    const dur = Number.isFinite(rawDur) && rawDur > 0 ? Math.floor(rawDur) : 0;
    const res = (mediaEl.videoWidth && mediaEl.videoHeight) ? `${mediaEl.videoWidth}x${mediaEl.videoHeight}` : '';
    const streamUrl = mediaEl.__catcatch_stream_url || '';
    if (dur > 0 || res || streamUrl) {
      chrome.runtime.sendMessage({
        action: 'UPDATE_MEDIA_METADATA',
        data: {
          duration: dur,
          resolution: res,
          streamUrl,
          videoSrc: mediaEl.currentSrc || mediaEl.src || ''
        }
      }).catch(() => {});
    }
  }

  function showFloatingBarForMedia(mediaEl) {
    if (mediaEl.__catcatch_dismissed) return;

    // 监听播放器的实际播放元数据，将真实的视频时长和分辨率实时同步回后台
    function syncRealMetadata() {
      syncMediaMetadata(mediaEl);
    }
    if (!mediaEl.__catcatch_meta_bound) {
      mediaEl.__catcatch_meta_bound = true;
      mediaEl.addEventListener('durationchange', syncRealMetadata);
      mediaEl.addEventListener('loadedmetadata', syncRealMetadata);
      mediaEl.addEventListener('playing', syncRealMetadata);
    }
    syncRealMetadata();

    const rect = mediaEl.getBoundingClientRect();
    if (rect.width < 160 || rect.height < 100) return;

    if (activeFloatingBtn && activeFloatingBtn.__targetMedia === mediaEl) {
      // 唤醒并重新开始倒计时自动消失
      activeFloatingBtn.style.display = 'inline-flex';
      activeFloatingBtn.classList.remove('catcatch-btn-hidden');
      resetAutoHideTimer(3500);
      return;
    }
    removeFloatingBar();

    const btn = document.createElement('div');
    btn.className = 'catcatch-floating-btn';
    const t = (k, def) => (typeof ExtI18n !== 'undefined' ? ExtI18n.t(k) : def);
    const iconHtml = (() => {
      try {
        if (chrome && chrome.runtime && typeof chrome.runtime.getURL === 'function') {
          return `<img src="${chrome.runtime.getURL('icons/icon48.png')}" style="width:16px;height:16px;border-radius:4px;object-fit:cover;flex-shrink:0;" alt="StarStream" />`;
        }
      } catch (e) {}
      return SVG_DOWNLOAD_ICON;
    })();
    btn.innerHTML = `
      <div class="catcatch-btn-main" style="display:inline-flex;align-items:center;gap:5px;">
        ${iconHtml}
        <span>${t('cap_download_video', '下载视频')}</span>
      </div>
      <span class="catcatch-close-badge" title="${t('cap_close_badge', '关闭悬浮角标')}">×</span>
    `;
    btn.__targetMedia = mediaEl;

    const topPos = window.scrollY + rect.top + 10;
    const rightPos = window.innerWidth - (window.scrollX + rect.right) + 12;
    btn.style.top = `${topPos}px`;
    btn.style.right = `${rightPos}px`;

    // 鼠标在按钮上时阻止自动隐藏
    btn.addEventListener('mouseenter', () => {
      isMouseOverBtn = true;
      if (autoHideTimer) clearTimeout(autoHideTimer);
      btn.style.display = 'inline-flex';
      btn.classList.remove('catcatch-btn-hidden');
    });

    btn.addEventListener('mouseleave', () => {
      isMouseOverBtn = false;
      resetAutoHideTimer(2000);
    });

    // 点击主区域展开下载面板
    const mainArea = btn.querySelector('.catcatch-btn-main');
    mainArea.addEventListener('click', (e) => {
      e.stopPropagation();
      toggleMediaPanel(mediaEl, btn);
    });

    // 点击右上角 × 彻底关闭此视频的角标
    const closeBadge = btn.querySelector('.catcatch-close-badge');
    closeBadge.addEventListener('click', (e) => {
      e.stopPropagation();
      mediaEl.__catcatch_dismissed = true;
      removeFloatingBar();
    });

    // 监听播放器上的鼠标移动，有操作时唤醒，闲置 3.5 秒后自动隐去
    mediaEl.addEventListener('mousemove', () => {
      if (activeFloatingBtn && !mediaEl.__catcatch_dismissed) {
        activeFloatingBtn.style.display = 'inline-flex';
        activeFloatingBtn.classList.remove('catcatch-btn-hidden');
        resetAutoHideTimer(3500);
      }
    }, { passive: true });

    document.body.appendChild(btn);
    activeFloatingBtn = btn;
    resetAutoHideTimer(3500);
  }

  function getResolutionScore(res) {
    if (!res) return 0;
    const s = String(res).toUpperCase();
    if (s.includes('4K') || s.includes('2160')) return 2160;
    if (s.includes('2K') || s.includes('1440')) return 1440;
    if (s.includes('1080')) return 1080;
    if (s.includes('720')) return 720;
    if (s.includes('480')) return 480;
    if (s.includes('360')) return 360;
    if (s.includes('240')) return 240;
    const m = s.match(/(\d{3,4})[xX*](\d{3,4})/);
    if (m) {
      return Math.min(parseInt(m[1]), parseInt(m[2]));
    }
    return 0;
  }

  /** 从地址里提取真实画质（/720p/、_1080p.、4k），优先于播放器渲染尺寸 */
  function extractQualityFromUrl(url) {
    const u = String(url || '');
    const m = u.match(/(?:^|[\/_.-])(\d{3,4})p(?:[\/_.-]|$)/i);
    if (m) {
      const h = parseInt(m[1], 10);
      if (h >= 144 && h <= 4320) return `${h}P`;
    }
    if (/(?:^|[\/_.-])(4k|2160p?)(?:[\/_.-]|$)/i.test(u)) return '2160P';
    if (/(?:^|[\/_.-])2k(?:[\/_.-]|$)/i.test(u)) return '1440P';
    return '';
  }

  function bestResOf(item) {
    if (!item) return '';
    return extractQualityFromUrl(item.url) || item.resolution || '';
  }

  /** 画面分辨率展示：1920x1080 → 1080P */
  function formatResLabel(value) {
    if (!value) {
      return (typeof ExtI18n !== 'undefined' && typeof ExtI18n.t === 'function')
        ? (ExtI18n.t('cap_hd_stream') || '高清流')
        : '高清流';
    }
    const s = String(value).toUpperCase();
    const dim = s.match(/(\d{3,4})[X×*](\d{3,4})/);
    if (dim) return `${Math.min(parseInt(dim[1], 10), parseInt(dim[2], 10))}P`;
    const h = getResolutionScore(value);
    if (h) return `${h}P`;
    return String(value);
  }

  /** 时长展示：超过 1 小时显示 h:mm:ss，避免出现 "117分22秒" */
  function formatDurLabel(sec) {
    const total = Math.round(Number(sec) || 0);
    if (!Number.isFinite(total) || total <= 0) return '';
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = total % 60;
    const mm = h > 0 ? String(m).padStart(2, '0') : String(m);
    const ss = String(s).padStart(2, '0');
    return h > 0 ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
  }

  async function resolveRealMediaUrl(mediaEl) {
    const rawSrc = mediaEl.currentSrc || mediaEl.src || '';
    let directMedia = null;
    if (rawSrc && !rawSrc.startsWith('blob:') && (rawSrc.startsWith('http://') || rawSrc.startsWith('https://')) && !isFragmentUrl(rawSrc)) {
      directMedia = { url: rawSrc, mediaType: 'video', format: 'MP4' };
    }

    const dyInfo = isDouyinSite() ? await queryActiveDouyinInfoFromPage(150) : null;

    // 若为 blob: 协议（MediaSource 流）或需要获取标签页元数据，向 background 查询
    return new Promise((resolve) => {
      chrome.runtime.sendMessage({
        action: 'GET_MEDIA_FOR_TAB',
        pageUrl: window.location.href
      }, (res) => {
        const tabTitle = (res && res.tabTitle) || '';
        if (res && res.media && res.media.length > 0) {
          // 智能过滤广告切片: 过滤标记为 isAd 的流（若播放器实际时长 > 45秒，避免误把正片过滤）
          const rawDurSec = Number(mediaEl.duration);
          const durSec = Number.isFinite(rawDurSec) && rawDurSec > 0 ? Math.floor(rawDurSec) : 0;
          const nonAds = res.media.filter((i) => !i.isAd || durSec > 45);
          const pool = nonAds.length > 0 ? nonAds : res.media;
          const isExactMatch = (it) => {
            if (!it) return false;
            if (directMedia && it.url === directMedia.url) return true;
            if (dyInfo && dyInfo.awemeId && it.awemeId && it.awemeId === dyInfo.awemeId && it.mediaType !== 'audio') return true;
            if (dyInfo && dyInfo.videoUrl && it.url === dyInfo.videoUrl) return true;
            return false;
          };
          // 优先精确匹配当前播放器 / 活跃视频，其次「正在播放 → 时长最长 → 画质最高」
          pool.sort((a, b) => {
            const exA = isExactMatch(a) ? 1 : 0;
            const exB = isExactMatch(b) ? 1 : 0;
            if (exA !== exB) return exB - exA;

            const actA = a.isActive ? 1 : 0;
            const actB = b.isActive ? 1 : 0;
            if (actA !== actB) return actB - actA;
            if (actA && actB && (a.activeTimestamp || 0) !== (b.activeTimestamp || 0)) {
              return (b.activeTimestamp || 0) - (a.activeTimestamp || 0);
            }

            if (!a.isAd && b.isAd) return -1;
            if (a.isAd && !b.isAd) return 1;

            // 1. 时长降序（时长未知的排在已知之后）
            const durA = Number(a.duration) || 0;
            const durB = Number(b.duration) || 0;
            if (durA !== durB) return durB - durA;

            // 2. 画面分辨率降序（优先地址里的真实画质标签）
            const resA = getResolutionScore(bestResOf(a));
            const resB = getResolutionScore(bestResOf(b));
            if (resA !== resB) return resB - resA;

            // 3. 体积降序
            const sizeDiff = (b.contentLength || 0) - (a.contentLength || 0);
            if (sizeDiff) return sizeDiff;

            // 4. 流媒体格式优先
            if (a.mediaType === 'm3u8' && b.mediaType !== 'm3u8') return -1;
            if (a.mediaType !== 'm3u8' && b.mediaType === 'm3u8') return 1;

            return (b.timestamp || 0) - (a.timestamp || 0);
          });
          let chosen = pool[0];
          if (dyInfo && dyInfo.videoUrl && !isExactMatch(chosen)) {
            chosen = {
              url: dyInfo.videoUrl,
              audioUrl: dyInfo.audioUrl || '',
              mediaType: dyInfo.audioUrl ? 'dual_dash' : 'video',
              resolution: dyInfo.resolution || '',
              duration: dyInfo.duration || 0,
              pageTitle: dyInfo.title || '',
              awemeId: dyInfo.awemeId || '',
              referer: window.location.href,
              userAgent: navigator.userAgent,
              cookie: document.cookie || ''
            };
          } else if (dyInfo && dyInfo.audioUrl && isExactMatch(chosen) && !chosen.audioUrl) {
            chosen = { ...chosen, audioUrl: dyInfo.audioUrl, mediaType: 'dual_dash' };
          }

          if (!chosen.audioUrl && (chosen.mediaType === 'bili_dash' || chosen.mediaType === 'dual_dash' || chosen.mediaType === 'video' || (chosen.url && chosen.url.includes('bilivideo')))) {
            const isDyChosen = isDouyinVodUrl(chosen.url) || isDouyinSite();
            const aTrack = pool.find((it) => {
              const isAud = it.mediaType === 'audio' || (it.url && it.url.includes('30280.m4s'));
              if (!isAud) return false;
              if (isDyChosen) {
                if (chosen.awemeId && it.awemeId) return it.awemeId === chosen.awemeId;
                if (chosen.vid && it.vid) return it.vid === chosen.vid;
                return false;
              }
              return true;
            });
            if (aTrack) {
              chosen.audioUrl = aTrack.url;
              chosen.mediaType = isDyChosen ? 'dual_dash' : 'bili_dash';
            }
          }
          const isDual = Boolean(chosen.audioUrl) || chosen.mediaType === 'bili_dash' || chosen.mediaType === 'dual_dash';
          const chosenTitle = (dyInfo && dyInfo.title && !isGenericFeedTitle(dyInfo.title))
            ? dyInfo.title
            : (!isGenericFeedTitle(chosen.pageTitle) ? chosen.pageTitle : (!isGenericFeedTitle(tabTitle) ? tabTitle : resolveBestPageTitle(mediaEl)));
          resolve({
            url: chosen.url,
            audioUrl: chosen.audioUrl || '',
            mediaType: isDual ? (isDouyinSite() || isDouyinVodUrl(chosen.url) ? 'dual_dash' : (chosen.mediaType || 'bili_dash')) : (chosen.mediaType || 'm3u8'),
            format: isDual ? '音画合一' : (chosen.mediaType || 'm3u8').toUpperCase(),
            resolution: bestResOf(chosen) || (dyInfo && dyInfo.resolution) || '',
            duration: chosen.duration || (dyInfo && dyInfo.duration) || 0,
            tabTitle: chosenTitle,
            referer: chosen.referer || window.location.href,
            userAgent: chosen.userAgent || navigator.userAgent,
            cookie: chosen.cookie || ''
          });
        } else if (dyInfo && dyInfo.videoUrl) {
          const isDual = Boolean(dyInfo.audioUrl);
          resolve({
            url: dyInfo.videoUrl,
            audioUrl: dyInfo.audioUrl || '',
            mediaType: isDual ? 'dual_dash' : 'video',
            format: isDual ? '音画合一' : 'MP4',
            resolution: dyInfo.resolution || '',
            duration: dyInfo.duration || 0,
            tabTitle: dyInfo.title || (!isGenericFeedTitle(tabTitle) ? tabTitle : resolveBestPageTitle(mediaEl)),
            referer: window.location.href,
            userAgent: navigator.userAgent,
            cookie: document.cookie || ''
          });
        } else if (directMedia) {
          directMedia.tabTitle = !isGenericFeedTitle(tabTitle) ? tabTitle : resolveBestPageTitle(mediaEl);
          resolve(directMedia);
        } else {
          resolve(null);
        }
      });
    });
  }

  async function toggleMediaPanel(mediaEl, anchorBtn) {
    if (activePanel) {
      activePanel.remove();
      activePanel = null;
      return;
    }

    let titleCandidates = collectTitleCandidates(mediaEl);
    let currentTitle = titleCandidates[0] || resolveBestPageTitle(mediaEl);
    const rect = anchorBtn.getBoundingClientRect();
    const t = (k, def) => (typeof ExtI18n !== 'undefined' ? ExtI18n.t(k) : def);

    const panel = document.createElement('div');
    panel.className = 'catcatch-floating-panel';
    panel.style.top = `${window.scrollY + rect.bottom + 6}px`;
    panel.style.right = `${window.innerWidth - (window.scrollX + rect.right)}px`;

    function refreshFloatingTitleUI(cands, preferredTitle) {
      const titleInp = panel.querySelector('#catcatchTitleInput');
      const titleSel = panel.querySelector('#catcatchTitleSelect');
      if (preferredTitle && titleInp && (!titleInp.dataset.userEdited || isPlayerOrGenericTitle(titleInp.value))) {
        currentTitle = preferredTitle;
        titleInp.value = preferredTitle;
        titleInp.title = preferredTitle;
      }
      if (titleSel && Array.isArray(cands)) {
        titleSel.innerHTML = '';
        if (cands.length > 1) {
          titleSel.style.display = 'block';
          cands.forEach((c, idx) => {
            const opt = document.createElement('option');
            opt.value = c;
            opt.textContent = idx === 0 ? `★ 推荐: ${c}` : `备选 ${idx}: ${c}`;
            if (c === (titleInp ? titleInp.value : currentTitle)) opt.selected = true;
            titleSel.appendChild(opt);
          });
        } else {
          titleSel.style.display = 'none';
        }
      }
    }

    // 若当前在通用播放器 iframe 中，立即向上层标签页请求主网页标题进行标题纠正
    if (!currentTitle || isPlayerOrGenericTitle(document.title)) {
      try {
        chrome.runtime.sendMessage({ action: 'GET_TAB_INFO' }, (res) => {
          if (res && res.title) {
            const refinedCands = collectTitleCandidates(mediaEl, res.title);
            const refined = refinedCands[0] || cleanVideoTitle(res.title);
            if (refined && !isPlayerOrGenericTitle(refined)) {
              titleCandidates = refinedCands;
              refreshFloatingTitleUI(titleCandidates, refined);
            }
          }
        });
      } catch (e) {}
    }

    const escAttr = (s) => String(s || '').replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    panel.innerHTML = `
      <div style="display:flex;flex-direction:column;gap:4px;">
        <input id="catcatchTitleInput" type="text" value="${escAttr(currentTitle)}" title="${escAttr(currentTitle)}" placeholder="输入或修改视频标题..." style="width:100%;box-sizing:border-box;background:#27272a;color:#f4f4f5;border:1px solid #3f3f46;border-radius:4px;padding:5px 8px;font-size:12.5px;font-weight:600;outline:none;" />
        <select id="catcatchTitleSelect" style="display:${titleCandidates.length > 1 ? 'block' : 'none'};width:100%;box-sizing:border-box;background:#1f2026;color:#a1a1aa;border:1px solid #30333b;border-radius:4px;padding:3px 6px;font-size:11px;outline:none;"></select>
      </div>
      <div id="catcatchPanelContent" class="catcatch-panel-info">${t('cap_locating', '正在定位真实视频流...')}</div>
      <div class="catcatch-config-row" style="display:flex;align-items:center;gap:5px;margin:6px 0;font-size:11px;color:#a1a1aa;flex-wrap:wrap;">
        <span>倍速:</span>
        <select id="catcatchSpeedSelect" style="background:#27272a;color:#f4f4f5;border:1px solid #3f3f46;border-radius:4px;padding:3px 5px;font-size:11px;outline:none;">
          <option value="0.5">0.5x</option>
          <option value="1">1.0x</option>
          <option value="1.5">1.5x</option>
          <option value="2">2.0x</option>
          <option value="4">4.0x</option>
          <option value="8">8.0x</option>
          <option value="12">12x</option>
          <option value="16">16x</option>
        </select>
        <button id="catcatchMuteBtn" type="button" style="background:#27272a;color:#f4f4f5;border:1px solid #3f3f46;border-radius:4px;padding:2px 6px;font-size:11px;cursor:pointer;">🔊</button>
        <input id="catcatchVolSlider" type="range" min="0" max="800" step="10" value="100" style="flex:1;min-width:60px;accent-color:#3b82f6;cursor:pointer;" />
        <input id="catcatchBoostInput" type="number" min="0" max="800" step="1" value="1" title="声音倍数 (最高 800 倍)" style="width:44px;background:#27272a;color:#f4f4f5;border:1px solid #3f3f46;border-radius:4px;padding:2px 4px;font-size:11px;text-align:center;" />
        <span id="catcatchVolVal" style="min-width:34px;text-align:right;color:#e4e4e7;">100%</span>
      </div>
      <div class="catcatch-config-row" style="display:flex;align-items:center;gap:6px;margin:6px 0;font-size:11px;color:#a1a1aa;">
        <span>${t('cap_proxy_label', '下载代理:')}</span>
        <select id="catcatchProxySelect" style="flex:1;background:#27272a;color:#f4f4f5;border:1px solid #3f3f46;border-radius:4px;padding:3px 6px;font-size:11px;outline:none;">
          <option value="auto" selected>${t('cfg_proxy_auto', '自动匹配浏览器代理 (推荐)')}</option>
          <option value="default">${t('cfg_proxy_default', '跟随客户端全局设置')}</option>
          <option value="direct">${t('cfg_proxy_direct', '直连 (不使用代理)')}</option>
          <option value="http://127.0.0.1:7890">Clash / Verge (7890)</option>
          <option value="socks5://127.0.0.1:10808">v2rayN SOCKS5 (10808)</option>
          <option value="http://127.0.0.1:10809">v2rayN HTTP (10809)</option>
        </select>
      </div>
      <div class="catcatch-panel-actions">
        <button id="catcatchPushBtn" class="catcatch-btn primary" disabled>${t('cap_push_btn', '推送到星流下载器')}</button>
        <button id="catcatchCopyCmdBtn" class="catcatch-btn" disabled>${t('cap_copy_cmd', '复制命令')}</button>
        <button id="catcatchCopyBtn" class="catcatch-btn" disabled>${t('cap_copy_link', '复制原链')}</button>
        <button id="catcatchCopyB64Btn" class="catcatch-btn" disabled>${t('cap_copy_b64', '复制Base64')}</button>
        <button id="catcatchCloseBtn" class="catcatch-btn">${t('cap_close', '关闭')}</button>
      </div>
    `;

    document.body.appendChild(panel);
    activePanel = panel;

    const titleInpEl = panel.querySelector('#catcatchTitleInput');
    const titleSelEl = panel.querySelector('#catcatchTitleSelect');
    const speedSelEl = panel.querySelector('#catcatchSpeedSelect');
    const muteBtnEl = panel.querySelector('#catcatchMuteBtn');
    const volSliderEl = panel.querySelector('#catcatchVolSlider');
    const boostInpEl = panel.querySelector('#catcatchBoostInput');
    const volValEl = panel.querySelector('#catcatchVolVal');

    const syncPanelPlaybackUI = () => {
      const rateVal = Number(pageMediaControl.rate || mediaEl.playbackRate || 1);
      if (speedSelEl) speedSelEl.value = String(rateVal);
      const gain = gainNodeMap.get(mediaEl);
      const curVol = gain && gain.gain && gain.gain.gain.value > 1
        ? gain.gain.gain.value
        : (isCustomizedMediaControl() ? pageMediaControl.volume : mediaEl.volume);
      const safeVol = Math.max(0, Math.min(800, Number(curVol) || 0));
      const pct = Math.round(safeVol * 100);
      const isMuted = Boolean(pageMediaControl.muted || mediaEl.muted || safeVol === 0);
      if (volSliderEl) volSliderEl.value = String(Math.min(800, pct));
      if (boostInpEl) boostInpEl.value = String(Number(safeVol.toFixed(2)));
      if (volValEl) volValEl.textContent = safeVol > 8 ? `${safeVol.toFixed(safeVol >= 10 ? 0 : 1)}倍` : `${pct}%`;
      if (muteBtnEl) muteBtnEl.textContent = isMuted ? '🔇' : '🔊';
    };
    syncPanelPlaybackUI();

    if (speedSelEl) {
      speedSelEl.addEventListener('change', () => {
        applyPageMediaControl({ rate: parseFloat(speedSelEl.value) || 1.0 }, true);
        syncPanelPlaybackUI();
      });
    }
    if (volSliderEl) {
      volSliderEl.addEventListener('input', () => {
        const pct = parseInt(volSliderEl.value, 10) || 0;
        applyPageMediaControl({ volume: pct / 100, muted: pct === 0 }, true);
        syncPanelPlaybackUI();
      });
    }
    if (boostInpEl) {
      boostInpEl.addEventListener('change', () => {
        const mult = Math.max(0, Math.min(800, parseFloat(boostInpEl.value) || 0));
        applyPageMediaControl({ volume: mult, muted: mult === 0 }, true);
        syncPanelPlaybackUI();
      });
    }
    if (muteBtnEl) {
      muteBtnEl.addEventListener('click', () => {
        const nextMuted = !(pageMediaControl.muted || mediaEl.muted);
        applyPageMediaControl({ muted: nextMuted }, true);
        syncPanelPlaybackUI();
      });
    }
    refreshFloatingTitleUI(titleCandidates, currentTitle);
    if (titleInpEl) {
      titleInpEl.addEventListener('input', () => {
        titleInpEl.dataset.userEdited = '1';
        currentTitle = titleInpEl.value.trim() || currentTitle;
      });
    }
    if (titleSelEl) {
      titleSelEl.addEventListener('change', () => {
        const picked = titleSelEl.value;
        if (picked && titleInpEl) {
          titleInpEl.value = picked;
          titleInpEl.title = picked;
          titleInpEl.dataset.userEdited = '1';
          currentTitle = picked;
        }
      });
    }

    // 解析真实地址
    const mediaInfo = await resolveRealMediaUrl(mediaEl);
    if (mediaInfo && mediaInfo.url) {
      // 记录"这个播放器当前对应的流地址"，后续元数据同步只更新这一条
      mediaEl.__catcatch_stream_url = mediaInfo.url;
      syncMediaMetadata(mediaEl);
    }
    const contentDiv = panel.querySelector('#catcatchPanelContent');
    const proxySelect = panel.querySelector('#catcatchProxySelect');
    const pushBtn = panel.querySelector('#catcatchPushBtn');
    const copyCmdBtn = panel.querySelector('#catcatchCopyCmdBtn');
    const copyBtn = panel.querySelector('#catcatchCopyBtn');
    const copyB64Btn = panel.querySelector('#catcatchCopyB64Btn');
    const closeBtn = panel.querySelector('#catcatchCloseBtn');

    closeBtn.addEventListener('click', () => removeFloatingBar());

    if (!mediaInfo) {
      contentDiv.innerHTML = `<span style="color:#fbbf24;">${t('cap_no_stream', '未抓取到流地址，请点击播放视频后重试')}</span>`;
      return;
    }

    // 智能修正标题: 若在 iframe 中且原标题为 DPlayer 等通用播放器名，替换为主网页真实标题
    if (mediaInfo.tabTitle) {
      const mergedCands = collectTitleCandidates(mediaEl, mediaInfo.tabTitle);
      const refined = mergedCands[0] || cleanVideoTitle(document.title, mediaInfo.tabTitle);
      titleCandidates = mergedCands;
      refreshFloatingTitleUI(titleCandidates, refined);
    }

    // 直播流的 duration 可能为 Infinity，先过滤再格式化
    const rawDurSec = Number(mediaEl.duration);
    const durSec = (Number.isFinite(rawDurSec) && rawDurSec > 0 ? Math.floor(rawDurSec) : 0) || mediaInfo.duration || 0;
    const durStr = formatDurLabel(durSec);
    const resLabel = formatResLabel(mediaInfo.resolution || ((mediaEl.videoWidth && mediaEl.videoHeight) ? `${mediaEl.videoWidth}x${mediaEl.videoHeight}` : ''));

    const hasDualAudio = Boolean(mediaInfo.audioUrl);
    contentDiv.innerHTML = `
      <span class="catcatch-badge accent">${mediaInfo.format}</span>
      ${hasDualAudio ? `<span class="catcatch-badge" style="background:rgba(16,185,129,0.2);color:#34d399;border:1px solid rgba(16,185,129,0.4);">已配对音频</span>` : ''}
      <span class="catcatch-badge">${resLabel}</span>
      ${durStr ? `<span class="catcatch-badge">${durStr}</span>` : ''}
    `;

    if (hasDualAudio) {
      pushBtn.textContent = '一键合并下载';
    }
    pushBtn.disabled = false;
    copyCmdBtn.disabled = false;
    copyBtn.disabled = false;
    copyB64Btn.disabled = false;

    copyCmdBtn.addEventListener('click', () => {
      const pChoice = proxySelect.value;
      const pickedTitle = (titleInpEl && titleInpEl.value.trim()) || currentTitle || 'video';
      const safeTitle = pickedTitle.replace(/[\\/*?:"<>|]/g, '_');
      const refVal = mediaInfo.referer || window.location.href;
      const uaVal = mediaInfo.userAgent || navigator.userAgent;
      let cmd = '';
      if (mediaInfo.audioUrl) {
        const hdr = `Referer: ${refVal}\\r\\nUser-Agent: ${uaVal}${mediaInfo.cookie ? `\\r\\nCookie: ${mediaInfo.cookie}` : ''}\\r\\n`;
        cmd = `ffmpeg -y -headers "${hdr}" -i "${mediaInfo.url}" -headers "${hdr}" -i "${mediaInfo.audioUrl}" -map 0:v:0 -map 1:a:0 -c copy "${safeTitle}.mp4"`;
      } else {
        cmd = `N_m3u8DL-RE "${mediaInfo.url}" --save-name "${safeTitle}" --auto-select -M format=mp4`;
        if (pChoice && pChoice !== 'default' && pChoice !== 'direct' && pChoice !== 'auto') {
          cmd += ` --custom-proxy "${pChoice}"`;
        }
        cmd += ` -H "Referer: ${refVal}" -H "User-Agent: ${uaVal}"`;
        if (mediaInfo.cookie) cmd += ` -H "Cookie: ${mediaInfo.cookie}"`;
      }

      navigator.clipboard.writeText(cmd).then(() => {
        copyCmdBtn.textContent = t('cap_copied_cmd', '已复制命令');
        setTimeout(() => (copyCmdBtn.textContent = t('cap_copy_cmd', '复制命令')), 1500);
      });
    });

    pushBtn.addEventListener('click', async () => {
      pushBtn.textContent = t('cap_pushing', '正在推送...');
      pushBtn.disabled = true;

      const pVal = proxySelect.value;
      let finalProxy = pVal;

      if (pVal === 'auto') {
        try {
          const proxyInfo = await new Promise((res) => {
            chrome.runtime.sendMessage({ action: 'DETECT_BROWSER_PROXY' }, res);
          });
          if (proxyInfo && proxyInfo.proxyUrl) {
            finalProxy = proxyInfo.proxyUrl;
          } else if (proxyInfo && proxyInfo.mode === 'direct') {
            finalProxy = 'none';
          } else {
            finalProxy = 'auto';
          }
        } catch (e) {
          finalProxy = 'auto';
        }
      }

      const ua = mediaInfo.userAgent || navigator.userAgent;
      const isEdge = /Edg\//i.test(ua);
      const browserName = isEdge ? "Edge" : (/Firefox\//i.test(ua) ? "Firefox" : "Chrome");

      const chosenTitle = (titleInpEl && titleInpEl.value.trim()) || currentTitle || 'video';
      const taskData = {
        url: mediaInfo.url,
        audioUrl: mediaInfo.audioUrl || '',
        title: chosenTitle,
        saveName: chosenTitle,
        mediaType: mediaInfo.mediaType,
        resolution: mediaInfo.resolution || resLabel || '',
        duration: mediaInfo.duration || durSec || 0,
        proxy: finalProxy,
        browserName: browserName,
        userAgent: ua,
        pageUrl: window.location.href,
        referer: mediaInfo.referer || window.location.href,
        headers: {
          Referer: mediaInfo.referer || window.location.href,
          Origin: (() => { try { return new URL(mediaInfo.referer || window.location.href).origin; } catch (e) { return window.location.origin; } })(),
          'User-Agent': ua,
          Cookie: mediaInfo.cookie || ''
        }
      };

      let pushed = false;
      let timedOut = false;
      let gotHttpResponse = false;
      try {
        Object.keys(taskData.headers).forEach((k) => {
          if (!taskData.headers[k]) delete taskData.headers[k];
        });
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), 15000);
        let pushPort = 18910;
        try {
          const pCfg = await chrome.storage.local.get({ settings: null, clientPort: 18910 });
          pushPort = Number((pCfg.settings && pCfg.settings.serverPort) || pCfg.clientPort) || 18910;
        } catch (e) {}
        const resp = await fetch(`http://127.0.0.1:${pushPort}/api/tasks`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(taskData),
          signal: controller.signal
        });
        clearTimeout(timer);
        if (resp) {
          gotHttpResponse = true;
          if (resp.ok) {
            pushed = true;
            pushBtn.textContent = t('cap_pushed', '已加入下载队列');
            pushBtn.className = 'catcatch-btn success';
            setTimeout(() => removeFloatingBar(), 1500);
            return;
          }
          pushBtn.textContent = '推送失败 (HTTP ' + resp.status + ')';
          setTimeout(() => removeFloatingBar(), 1800);
          return;
        }
      } catch (err) {
        if (err && err.name === 'AbortError') timedOut = true;
      }

      if (!pushed && !timedOut && !gotHttpResponse) {
        chrome.runtime.sendMessage({
          action: 'PUSH_TO_CLIENT',
          data: taskData
        }, (res) => {
          if (res && res.success) {
            pushBtn.textContent = t('cap_pushed', '已加入下载队列');
            pushBtn.className = 'catcatch-btn success';
          } else {
            pushBtn.textContent = (res && res.error) ? '推送失败' : t('cap_client_offline', '客户端未连接');
          }
          setTimeout(() => removeFloatingBar(), 1800);
        });
      } else if (timedOut) {
        pushBtn.textContent = t('cap_pushed', '已提交');
        pushBtn.className = 'catcatch-btn success';
        setTimeout(() => removeFloatingBar(), 1500);
      }
    });

    copyBtn.addEventListener('click', () => {
      navigator.clipboard.writeText(mediaInfo.url).then(() => {
        copyBtn.textContent = t('cap_copied_link', '已复制原链');
        setTimeout(() => (copyBtn.textContent = t('cap_copy_link', '复制原链')), 1500);
      });
    });

    copyB64Btn.addEventListener('click', () => {
      const b64 = toBase64(mediaInfo.url);
      navigator.clipboard.writeText(b64).then(() => {
        copyB64Btn.textContent = t('cap_copied_b64', '已复制Base64');
        setTimeout(() => (copyB64Btn.textContent = t('cap_copy_b64', '复制Base64')), 1500);
      });
    });
  }

  function removeFloatingBar() {
    if (autoHideTimer) {
      clearTimeout(autoHideTimer);
      autoHideTimer = null;
    }
    isMouseOverBtn = false;
    if (activeFloatingBtn) {
      activeFloatingBtn.remove();
      activeFloatingBtn = null;
    }
    if (activePanel) {
      activePanel.remove();
      activePanel = null;
    }
  }

  window.addEventListener('scroll', () => {
    if (activeFloatingBtn && activeFloatingBtn.__targetMedia) {
      const rect = activeFloatingBtn.__targetMedia.getBoundingClientRect();
      if (rect.bottom < 0 || rect.top > window.innerHeight) {
        removeFloatingBar();
      } else {
        activeFloatingBtn.style.top = `${window.scrollY + rect.top + 10}px`;
        activeFloatingBtn.style.right = `${window.innerWidth - (window.scrollX + rect.right) + 12}px`;
      }
    }
  }, { passive: true });

  // 4. 针对主流短视频平台 (抖音/B站/快手/小红书) 的全自动嗅探与智能解析
  function initShortVideoAutoSniffer() {
    const host = window.location.hostname.toLowerCase();
    const isDouyin = host.includes('douyin.com') || host.includes('iesdouyin.com');
    const isBili = host.includes('bilibili.com');
    const isKwai = host.includes('kuaishou.com') || host.includes('kwai.com');
    const isXhs = host.includes('xiaohongshu.com');

    if (!isDouyin && !isBili && !isKwai && !isXhs) return;

    const seenUrls = new Set();
    let lastDouyinActiveSrc = '';

    function scanShortVideoElements() {
      if (isDouyin) {
        const activeV = getActiveDouyinVideoEl();
        if (!activeV) return;
        const src = activeV.currentSrc || activeV.src || '';
        if (!src || src.startsWith('blob:') || isFragmentUrl(src)) return;
        if (src === lastDouyinActiveSrc) return;
        lastDouyinActiveSrc = src;
        const ctx = collectTitleContext(activeV, '', src);
        const title = ctx.candidates[0] || resolveBestPageTitle(activeV, src);
        chrome.runtime.sendMessage({
          action: 'SNIFFED_MEDIA',
          data: {
            url: src,
            title: title,
            titleMatched: ctx.matchedSpecific,
            titleCandidates: ctx.candidates,
            pageUrl: window.location.href,
            mediaType: 'video',
            isActivePlay: true,
            sourceType: 'short_video_auto'
          }
        }).catch(() => {});
        return;
      }

      const videos = document.querySelectorAll('video');
      videos.forEach((v) => {
        const src = v.currentSrc || v.src || '';
        if (!src || src.startsWith('blob:') || seenUrls.has(src) || isFragmentUrl(src)) return;

        seenUrls.add(src);

        // 提取精准标题
        let title = '';
        if (isBili) {
          const titleEl = document.querySelector('.video-title, h1.tit, .bpx-player-top-left');
          if (titleEl && titleEl.textContent) title = titleEl.textContent.trim();
        } else if (isKwai) {
          const titleEl = document.querySelector('.video-info-title, .caption, h1');
          if (titleEl && titleEl.textContent) title = titleEl.textContent.trim();
        } else if (isXhs) {
          const titleEl = document.querySelector('.note-content .title, .title, #detail-title');
          if (titleEl && titleEl.textContent) title = titleEl.textContent.trim();
        }

        if (!title) {
          title = cleanVideoTitle(document.title);
        }

        chrome.runtime.sendMessage({
          action: 'SNIFFED_MEDIA',
          data: {
            url: src,
            title: title,
            pageUrl: window.location.href,
            mediaType: 'video',
            sourceType: 'short_video_auto'
          }
        }).catch(() => {});
      });
    }

    // 初始扫描 + 定时轮询 + 动态 DOM 监听
    scanShortVideoElements();
    setInterval(scanShortVideoElements, 1500);

    const observer = new MutationObserver(() => {
      scanShortVideoElements();
    });
    observer.observe(document.body || document.documentElement, {
      childList: true,
      subtree: true
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => {
      initFloatingDownloadBar();
      initShortVideoAutoSniffer();
    });
  } else {
    initFloatingDownloadBar();
    initShortVideoAutoSniffer();
  }
})();
