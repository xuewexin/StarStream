// inject.js - CatCatch In-Page Deep Media Sniffer & DOM Engine (猫抓同款深度媒体嗅探与多源挂载核心)
(function () {
  'use strict';
  if (window.__CATCATCH_INJECTED__) return;
  window.__CATCATCH_INJECTED__ = true;

  // 1. 媒体核心正则定义（严格对齐真实流媒体特征，避免误抓 HTML/JSON/图片/清单图标）
  const PLAYLIST_REGEX = /\.(m3u8|mpd)(\?|#|$)/i;
  const AUDIO_REGEX = /\.(mp3|m4a|aac|wav|ogg|flac|opus)(\?|#|$)|302\d{2}\.m4s|mime(?:_type)?=audio|\/ies-music\/|douyinstatic\.com.*\.(mp3|m4a)/i;
  const MEDIA_REGEX = /\.(m3u8|mpd|mp4|webm|flv|f4v|mkv|avi|mov|wmv|mp3|m4a|aac|wav|ogg|flac|opus)(\?|#|$)/i;
  const SHORT_VIDEO_CDN_REGEX = /(douyinvod\.com\/.*?(?:video|media|play|v\d)|bytevcloudvod\.com|bilivideo\.(com|cn)\/.*?\.(m4s|mp4|flv)|googlevideo\.com\/videoplayback)/i;
  const STREAM_KEYWORD_REGEX = /((\.m3u8|\.mpd|\.flv|\.mp4|\.m4s|\/playlist\.m3u8|\/master\.m3u8)([\?&#\/]|$))/i;
  const NOISE_MEDIA_URL_REGEX = /(\.(jpg|jpeg|png|webp|avif|gif|svg|ico|css|js|jsx|ts|tsx|json|xml|html|htm|php|asp|woff2?|ttf|eot|wasm|vtt|srt|ass)(\?|#|$))|(\/(manifest\.json|avatar|favicon|sprite|bvc_preview|storyboard|thumb(?:nail)?)\b)/i;

  function isLikelyNoiseUrl(u) {
    if (!u) return true;
    const clean = String(u).split('#')[0];
    if (PLAYLIST_REGEX.test(clean) || isBiliDashUrl(clean)) return false;
    return NOISE_MEDIA_URL_REGEX.test(clean);
  }

  function guessMediaType(url) {
    if (PLAYLIST_REGEX.test(url)) return 'm3u8';
    if (AUDIO_REGEX.test(url)) return 'audio';
    return 'video';
  }

  function isBiliDashUrl(url) {
    if (!url) return false;
    return /(bilivideo\.(com|cn)|hdslb\.com|\/upgcxcode\/|\bgen=playurlv3\b|bilibili\.com|\b\d{6,14}.*?\.m4s\b)/i.test(url);
  }

  function isFragment(url) {
    if (!url) return true;
    const clean = String(url).split('#')[0];
    if (PLAYLIST_REGEX.test(clean)) return false; // 清单永远放行
    if (isBiliDashUrl(clean)) return false; // B站DASH轨道为完整媒体，放行
    if (/(^|\/)(init\.mp4|init\.m4s)$/i.test(clean.split('?')[0])) return true;
    if (/(^|\/)(segment|chunk|frag|seg|part)[-_.]?\d+\.(ts|m4s|mp4|m4v)/i.test(clean)) return true;
    if (/\/stream\/segment\//i.test(clean)) return true;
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
    s = s.replace(/\s+#[^\s#]+/g, '').trim();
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
    // 2. 视频详情页 / 卡片容器精确标题（含 91porn #videodetails h4、列表卡片 a[title]）
    const selectors = [
      '#videodetails h4', 'h4.login_register_header', '.login_register_header',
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
    if (isFragment(url) || isLikelyNoiseUrl(url)) {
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

    const cacheKey = `${url}|${data.audioUrl || ''}`;
    const prevTitle = notifiedTitles.get(cacheKey);
    if (prevTitle !== undefined && (prevTitle === resolvedTitle || isGenericFeedTitle(resolvedTitle))) {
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
          audioUrl: data.audioUrl || '',
          title: resolvedTitle,
          titleMatched: titleMatched,
          pageUrl: window.location.href,
          referer: window.location.href,
          userAgent: navigator.userAgent,
          cookie: document.cookie || '',
          mediaType: data.mediaType || (PLAYLIST_REGEX.test(url) ? 'm3u8' : (data.audioUrl ? 'bili_dash' : 'video')),
          mimeType: data.mimeType || '',
          sourceType: data.sourceType || 'hook',
          timestamp: Date.now()
        }
      }, '*');
    } catch (e) {}
  }

  // 2. Hook HTMLMediaElement (Video / Audio 播放与属性赋值)
  const origPlay = HTMLMediaElement.prototype.play;
  HTMLMediaElement.prototype.play = function () {
    try {
      const src = this.currentSrc || this.src;
      if (src && !src.startsWith('blob:') && !src.startsWith('data:') && !isFragment(src)) {
        const isAudio = this instanceof HTMLAudioElement || this.tagName.toLowerCase() === 'audio';
        notifyMedia({
          url: src,
          mediaType: isAudio ? 'audio' : (PLAYLIST_REGEX.test(src) ? 'm3u8' : 'video'),
          sourceType: 'media_play',
          _mediaEl: this
        });
      }
    } catch (e) {}
    return origPlay.apply(this, arguments);
  };

  const origLoad = HTMLMediaElement.prototype.load;
  HTMLMediaElement.prototype.load = function () {
    try {
      const src = this.currentSrc || this.src;
      if (src && !src.startsWith('blob:') && !src.startsWith('data:') && !isFragment(src)) {
        const isAudio = this instanceof HTMLAudioElement || this.tagName.toLowerCase() === 'audio';
        notifyMedia({
          url: src,
          mediaType: isAudio ? 'audio' : (PLAYLIST_REGEX.test(src) ? 'm3u8' : 'video'),
          sourceType: 'media_load',
          _mediaEl: this
        });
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
            const isAudio = this instanceof HTMLAudioElement || this.tagName.toLowerCase() === 'audio';
            notifyMedia({
              url: val,
              mediaType: isAudio ? 'audio' : (PLAYLIST_REGEX.test(val) ? 'm3u8' : 'video'),
              sourceType: 'src_setter',
              _mediaEl: this
            });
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
          notifyMedia({
            url: val,
            mediaType: PLAYLIST_REGEX.test(val) ? 'm3u8' : 'video',
            sourceType: 'source_src_setter'
          });
        }
        return origSourceSrc.set.call(this, val);
      },
      get: origSourceSrc.get,
      configurable: true
    });
  }

  // 4. Hook Fetch (全量网络嗅探，支持 URL匹配 + Content-Type检测 + Magic Header识别)
  const origFetch = window.fetch;
  window.fetch = function (input, init) {
    let reqUrl = '';
    if (typeof input === 'string') {
      reqUrl = input;
    } else if (input && input.url) {
      reqUrl = input.url;
    }

    if (reqUrl && MEDIA_REGEX.test(reqUrl) && !isLikelyNoiseUrl(reqUrl) && !isFragment(reqUrl) && !reqUrl.startsWith('blob:')) {
      notifyMedia({
        url: reqUrl,
        mediaType: guessMediaType(reqUrl),
        sourceType: 'fetch_url'
      });
    }

    const p = origFetch.apply(this, arguments);
    p.then((res) => {
      try {
        if (!res || !res.ok || !res.headers) return;
        const ctype = (res.headers.get('content-type') || '').toLowerCase();
        const finalUrl = res.url || reqUrl;
        if (!finalUrl || finalUrl.startsWith('blob:') || isFragment(finalUrl) || isLikelyNoiseUrl(finalUrl)) return;

        if (ctype.includes('mpegurl') || ctype.includes('dash+xml') || ctype.startsWith('video/') || ctype.startsWith('audio/')) {
          notifyMedia({
            url: finalUrl,
            mediaType: (ctype.includes('mpegurl') || PLAYLIST_REGEX.test(finalUrl)) ? 'm3u8' : (ctype.startsWith('audio/') ? 'audio' : 'video'),
            mimeType: ctype,
            sourceType: 'fetch_content_type'
          });
        } else if (ctype.includes('json')) {
          // 仅从明确的播放信息接口中提取媒体流，避免推荐列表 API 污染抓包列表
          if (!/(playurl|play_url|video_info|player|detail|stream|vod)/i.test(finalUrl)) return;
          res.clone().text().then((text) => {
            if (!text || text.length > 350000) return;
            const norm = text.replace(/\\\//g, '/').replace(/\\u002[fF]/g, '/').replace(/\\u0026/g, '&');
            const matches = norm.match(/https?:\/\/[^"'<>\s\\]+\.(?:m3u8|mpd|mp4|flv|webm)(?:\?[^"'<>\s\\]*)?/gi);
            if (matches) {
              const seenApi = new Set();
              for (const rawU of matches) {
                if (seenApi.has(rawU) || isFragment(rawU) || isLikelyNoiseUrl(rawU) || seenApi.size >= 4) continue;
                seenApi.add(rawU);
                const idx = norm.indexOf(rawU);
                const near = norm.slice(Math.max(0, idx - 320), Math.min(norm.length, idx + 320));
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

  // 5. Hook XMLHttpRequest (全量 XHR 监听与 Magic Header 分析)
  const origOpen = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (method, url) {
    this.__catcatch_url = url;
    try {
      if (url && typeof url === 'string' && MEDIA_REGEX.test(url) && !isLikelyNoiseUrl(url) && !isFragment(url) && !url.startsWith('blob:')) {
        notifyMedia({
          url: url,
          mediaType: guessMediaType(url),
          sourceType: 'xhr_url'
        });
      }
    } catch (e) {}
    return origOpen.apply(this, arguments);
  };

  const origSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.send = function (data) {
    this.addEventListener('load', function () {
      try {
        const u = this.__catcatch_url || this.responseURL;
        if (!u || u.startsWith('blob:') || isFragment(u)) return;
        const ctype = (this.getResponseHeader('Content-Type') || '').toLowerCase();
        if (ctype.includes('mpegurl') || ctype.includes('dash+xml') || ctype.startsWith('video/') || ctype.startsWith('audio/')) {
          notifyMedia({
            url: u,
            mediaType: (ctype.includes('mpegurl') || PLAYLIST_REGEX.test(u)) ? 'm3u8' : (ctype.startsWith('audio/') ? 'audio' : 'video'),
            mimeType: ctype,
            sourceType: 'xhr_content_type'
          });
        } else {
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

  // 7. B站原生 DASH 音画双轨实时深度解析与自动配对
  function checkBilibiliPlayInfo() {
    try {
      const pi = window.__playinfo__;
      if (pi && pi.data && pi.data.dash) {
        const dash = pi.data.dash;
        const videos = dash.video || [];
        const audios = dash.audio || [];
        if (videos.length > 0) {
          const bestVideo = videos.reduce((prev, curr) => ((curr.id || 0) > (prev.id || 0) ? curr : prev), videos[0]);
          const bestAudio = audios.length > 0 ? audios.reduce((prev, curr) => ((curr.id || 0) > (prev.id || 0) ? curr : prev), audios[0]) : null;
          const vUrl = bestVideo.baseUrl || bestVideo.base_url || (bestVideo.backupUrl && bestVideo.backupUrl[0]) || '';
          const aUrl = bestAudio ? (bestAudio.baseUrl || bestAudio.base_url || (bestAudio.backupUrl && bestAudio.backupUrl[0]) || '') : '';
          if (vUrl) {
            notifyMedia({
              url: vUrl,
              audioUrl: aUrl,
              title: document.title || 'B站高清视频',
              mediaType: 'bili_dash',
              sourceType: 'bili_playinfo'
            });
          }
        }
      }
    } catch (e) {}
  }

  // 监听 B站 __playinfo__ 变量注入或更新
  try {
    let playInfoVal = window.__playinfo__;
    checkBilibiliPlayInfo();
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

    // 扫描 performance 资源加载记录 (仅真实音视频后缀/流，避免图片/脚本/接口噪声)
    try {
      if (window.performance && typeof window.performance.getEntriesByType === 'function') {
        const resources = window.performance.getEntriesByType('resource');
        for (let i = 0; i < resources.length; i++) {
          const entry = resources[i];
          const u = entry.name;
          if (!u || u.startsWith('blob:') || isFragment(u) || isLikelyNoiseUrl(u)) continue;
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
          if (!src || src.startsWith('blob:') || src.startsWith('data:') || isFragment(src)) return;
          if (tag === 'video' || tag === 'audio' || tag === 'source' || MEDIA_REGEX.test(src) || PLAYLIST_REGEX.test(src) || SHORT_VIDEO_CDN_REGEX.test(src) || STREAM_KEYWORD_REGEX.test(src)) {
            notifyMedia({
              url: src,
              mediaType: tag === 'audio' ? 'audio' : (PLAYLIST_REGEX.test(src) ? 'm3u8' : 'video'),
              sourceType: 'dom_element',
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
        if (!txt || txt.length > 300000) continue;
        // 尝试还原 URI 编码片段（常见于 91porn 等页面的 <source> / strencode2 文本）
        if (txt.includes('%3C') || txt.includes('%3c') || txt.includes('http%3A') || txt.includes('http%3a')) {
          try { txt += '\n' + decodeURIComponent(txt); } catch (e) {}
        }
        const norm = txt.replace(/\\\//g, '/').replace(/\\u002[fF]/g, '/').replace(/\\u0026/g, '&');
        const urls = norm.match(/https?:\/\/[^"'<>\s\\`]+\.(?:m3u8|mpd|mp4|flv)(?:\?[^"'<>\s\\`]*)?/gi);
        if (urls) {
          const seenSc = new Set();
          for (const rawU of urls) {
            if (seenSc.has(rawU) || isFragment(rawU) || isLikelyNoiseUrl(rawU) || seenSc.size >= 4) continue;
            seenSc.add(rawU);
            const idx = norm.indexOf(rawU);
            const near = norm.slice(Math.max(0, idx - 320), Math.min(norm.length, idx + 320));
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

  // 9. DOM 动态元素监听 (针对现代 SPA / 动态渲染网页)
  try {
    const observer = new MutationObserver((mutations) => {
      for (const m of mutations) {
        for (const node of m.addedNodes) {
          if (node.nodeType !== 1) continue;
          if (node.tagName === 'VIDEO' || node.tagName === 'AUDIO') {
            const src = node.currentSrc || node.src;
            if (src && !src.startsWith('blob:') && !isFragment(src)) {
              notifyMedia({
                url: src,
                mediaType: node.tagName === 'AUDIO' ? 'audio' : (PLAYLIST_REGEX.test(src) ? 'm3u8' : 'video'),
                sourceType: 'mutation_media',
                _mediaEl: node
              });
            }
          } else if (node.querySelectorAll) {
            node.querySelectorAll('video, audio, source').forEach((el) => {
              const src = el.currentSrc || el.src;
              if (src && !src.startsWith('blob:') && !isFragment(src)) {
                if (MEDIA_REGEX.test(src) || PLAYLIST_REGEX.test(src) || SHORT_VIDEO_CDN_REGEX.test(src)) {
                  notifyMedia({
                    url: src,
                    mediaType: el.tagName === 'AUDIO' ? 'audio' : (PLAYLIST_REGEX.test(src) ? 'm3u8' : 'video'),
                    sourceType: 'mutation_child',
                    _mediaEl: el
                  });
                }
              }
            });
          }
        }
      }
    });
    observer.observe(document.documentElement || document.body, { childList: true, subtree: true });
  } catch (e) {}

  // 监听来自扩展弹窗的手动深度重新嗅探指令
  window.addEventListener('message', (event) => {
    if (event.data && event.data.action === 'CATCATCH_DO_RESNIFF') {
      checkExistingMedia();
    }
  });

  // 监听页面播放事件
  document.addEventListener('play', (e) => {
    try {
      const el = e.target;
      if (el && (el.tagName === 'VIDEO' || el.tagName === 'AUDIO')) {
        const src = el.currentSrc || el.src;
        if (src && !src.startsWith('blob:') && !src.startsWith('data:') && !isFragment(src)) {
          notifyMedia({
            url: src,
            mediaType: el.tagName.toLowerCase() === 'audio' ? 'audio' : (PLAYLIST_REGEX.test(src) ? 'm3u8' : 'video'),
            sourceType: 'event_play',
            _mediaEl: el
          });
        }
      }
    } catch (e) {}
  }, true);

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', checkExistingMedia);
  } else {
    checkExistingMedia();
  }
})();
