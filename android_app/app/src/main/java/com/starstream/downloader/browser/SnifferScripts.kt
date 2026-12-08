package com.starstream.downloader.browser

import com.starstream.downloader.core.AppConfig

/**
 * 注入 WebView 的全类型媒体与文件嗅探脚本 & 同系列 DOM 扫描脚本
 * 支持根据用户在设置中添加/删除的扩展名列表动态生成嗅探过滤规则（IDM 风格）
 */
object SnifferScripts {

    fun buildInjectSnifferJs(extensions: List<String> = AppConfig.getSniffExtensions()): String {
        val cleanExts = extensions.map { it.trim().lowercase().trimStart('.') }
            .filter { it.matches(Regex("[a-z0-9]{1,12}")) }
            .distinct()
        val extRegexPart = if (cleanExts.isEmpty()) "mp4|m3u8" else cleanExts.joinToString("|")
        val tsAllowed = cleanExts.contains("ts")
        val ignoreNoiseExts = listOf("jpg", "jpeg", "png", "webp", "avif", "gif", "svg", "ico", "css", "js", "json", "woff", "woff2", "ttf", "vtt", "srt", "ass")
            .filter { it !in cleanExts }
            .let { list -> if (tsAllowed) list else list + "ts" }
            .joinToString("|")

        return """
            (function() {
              const __customExtRe = new RegExp('\\.($extRegexPart)(\\?|#|${'$'})', 'i');
              const __ignoreExtRe = new RegExp('\\.($ignoreNoiseExts)(${'$'}|\\?)', 'i');
              window.__starstream_ext_re = __customExtRe;
              window.__starstream_ignore_re = __ignoreExtRe;
              if (window.__starstream_hooked) return;
              window.__starstream_hooked = true;
              let lastDomDur = 0;
              let lastDomRes = '';

              function updateDomVideoMeta() {
                document.querySelectorAll('video').forEach(function(v) {
                  const d = (v.duration && isFinite(v.duration)) ? Math.round(v.duration) : 0;
                  if (d > lastDomDur) lastDomDur = d;
                  if (v.videoWidth > 0 && v.videoHeight > 0) {
                    lastDomRes = v.videoWidth + 'x' + v.videoHeight;
                  }
                });
              }

              function isGenericPageTitle(titleStr) {
                const s = (titleStr || '').trim();
                if (!s || /^(video|untitled|index|dplayer|ckplayer|artplayer|xgplayer|aliplayer|player|91porn|chinese\s+homemade\s+video|播放器|视频播放|无标题|首页)$/i.test(s)) return true;
                return /^[^\-—|]{1,12}\s*[-—|]\s*(记录美好生活|首页|推荐|发现|精选|热门)${'$'}/.test(s);
              }

              function cleanCandidateText(raw) {
                if (!raw) return '';
                let s = String(raw).replace(/[\r\n\t]+/g, ' ').replace(/\s+/g, ' ').trim();
                s = s.replace(/\s*[-_—|]\s*(DPlayer|ckplayer|Artplayer|xgplayer|Aliplayer|网页播放器|H5播放器)\s*${'$'}/i, '');
                s = s.replace(/\s*[-_—|]\s*(?:Chinese\s+homemade\s+video|91\s*Porn|91视频|国产自拍).*${'$'}/i, '');
                s = s.replace(/\s*[-_—|]\s*(在线播放|在线观看|高清在线|免费在线|完整版在线|高清播放).*${'$'}/i, '').trim();
                if (s.length > 110) s = s.slice(0, 108).trim();
                return s;
              }

              function cleanFeedTitle(raw) {
                if (!raw) return '';
                let s = String(raw).replace(/[\r\n\t]+/g, ' ').replace(/\s+/g, ' ').trim();
                s = s.replace(/\s+#[^\s#]+/g, '').trim();
                if (s.length > 96) s = s.slice(0, 94).trim();
                return s;
              }

              function extractUrlTokens(u) {
                const tokens = [];
                try {
                  const p = new URL(u, window.location.href);
                  tokens.push(u.split('#')[0]);
                  if (p.pathname && p.pathname.length > 6) tokens.push(p.pathname);
                  const fname = p.pathname.split('/').pop() || '';
                  const stem = fname.replace(/\.[a-z0-9]{1,6}${'$'}/i, '');
                  if (stem.length >= 6 && !/^(index|playlist|master|video|stream|chunklist)$/i.test(stem)) tokens.push(stem);
                  const vk = p.searchParams.get('viewkey') || p.searchParams.get('vid') || p.searchParams.get('id');
                  if (vk && vk.length >= 4) tokens.push(vk);
                } catch (e) {}
                return tokens;
              }

              function walkDomDeep(root, fn) {
                try {
                  root.querySelectorAll('video, audio, source, a[href], [data-src], [data-video], [data-hls], [data-mp4]').forEach(fn);
                  root.querySelectorAll('*').forEach(function(el) {
                    if (el.shadowRoot) walkDomDeep(el.shadowRoot, fn);
                  });
                } catch (e) {}
              }

              function findMediaElementForUrl(streamUrl) {
                if (!streamUrl) return null;
                const tokens = extractUrlTokens(streamUrl);
                let found = null;
                walkDomDeep(document, function(el) {
                  if (found) return;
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
                    el.querySelectorAll('source').forEach(function(s) {
                      if (s.src) vals.push(s.src);
                      const ds = s.getAttribute('data-src');
                      if (ds) vals.push(ds);
                    });
                  }
                  for (const a of vals) {
                    if (a === streamUrl || tokens.some(function(tk) { return tk && a.includes(tk); })) {
                      found = el.tagName === 'SOURCE' ? (el.closest('video, audio') || el) : el;
                      return;
                    }
                  }
                });
                return found;
              }

              function extractExclusiveContainerTitles(targetEl) {
                const out = [];
                if (!targetEl || targetEl.nodeType !== 1) return out;
                ['title', 'aria-label', 'data-title', 'data-name', 'alt'].forEach(function(attr) {
                  const v = targetEl.getAttribute(attr);
                  if (v) out.push(v);
                });
                let cur = targetEl.parentElement;
                for (let depth = 0; depth < 8 && cur && cur !== document.body && cur !== document.documentElement; depth++) {
                  if (cur.querySelectorAll && cur.querySelectorAll('video').length > 1) break;
                  const descEl = cur.querySelector('[data-e2e="video-desc"], [data-e2e*="video-info"] h1, [data-e2e*="detail"] h1, [class*="video-info-detail"] [class*="title"]');
                  if (descEl && descEl.textContent) out.push(cleanFeedTitle(descEl.textContent));
                  cur.querySelectorAll('#videodetails h4, .login_register_header, h1, h2, h3, h4, h5, .video-title, .vod-title, .vod_name, .title, figcaption, [class*="title"], a[title], img[alt]').forEach(function(node, idx) {
                    if (idx < 8) {
                      const raw = node.getAttribute('title') || node.getAttribute('alt') || node.textContent;
                      if (raw) out.push(raw);
                    }
                  });
                  if (out.some(function(x) { return x && !isGenericPageTitle(cleanCandidateText(x)); })) break;
                  cur = cur.parentElement;
                }
                return out;
              }

              function extractInlineJsonTitleForUrl(streamUrl) {
                if (!streamUrl) return '';
                const tokens = extractUrlTokens(streamUrl);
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
                        const t = cleanCandidateText(m[1]);
                        const d = Math.abs(m.index - localPos);
                        if (t && !isGenericPageTitle(t) && d < bestDist) {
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

              function pickActiveVideoTitle(mediaEl) {
                try {
                  const vw = window.innerWidth || 1080;
                  const vh = window.innerHeight || 1920;
                  let bestEl = (mediaEl && mediaEl.nodeType === 1) ? mediaEl : null;
                  if (!bestEl) {
                    const videos = Array.from(document.querySelectorAll('video'));
                    let bestScore = -1;
                    for (const v of videos) {
                      const rect = v.getBoundingClientRect();
                      if (rect.width < 120 || rect.height < 120) continue;
                      const visW = Math.max(0, Math.min(rect.right, vw) - Math.max(rect.left, 0));
                      const visH = Math.max(0, Math.min(rect.bottom, vh) - Math.max(rect.top, 0));
                      let score = visW * visH;
                      if (!v.paused) score *= 3;
                      if (score > bestScore) { bestScore = score; bestEl = v; }
                    }
                  }
                  const scopes = [];
                  if (bestEl) {
                    let cur = bestEl;
                    for (let i = 0; i < 8 && cur && cur !== document.body; i++) {
                      if (cur.querySelectorAll && cur.querySelectorAll('video').length > 1) break;
                      if (cur.matches && cur.matches('[data-e2e*="feed"], [class*="swiper-slide-active"], [class*="feed"], [class*="player"], article, .well, .item, .card')) {
                        scopes.push(cur);
                      }
                      cur = cur.parentElement;
                    }
                    if (bestEl.parentElement) scopes.push(bestEl.parentElement);
                  }
                  for (const sc of scopes) {
                    const descEl = sc.querySelector('[data-e2e="video-desc"], [data-e2e*="video-info"] h1, [data-e2e*="detail"] h1, [class*="video-info"] [class*="title"], [class*="desc"], [class*="caption"]');
                    const authEl = sc.querySelector('[data-e2e="feed-video-nickname"], [data-e2e*="author"] span, [class*="account-name"], [class*="author-name"]');
                    const desc = cleanFeedTitle(descEl ? descEl.textContent : '');
                    const auth = cleanFeedTitle((authEl ? authEl.textContent : '').replace(/^@+/, ''));
                    if (desc && desc.length >= 2) {
                      return auth && !desc.includes(auth) ? (desc + ' - ' + auth) : desc;
                    }
                    if (auth && auth.length >= 2) return auth;
                  }
                } catch (e) {}
                return '';
              }

              function collectTitleContext(streamUrl, mediaEl) {
                const cands = [];
                const seen = new Set();
                let matchedSpecific = false;
                function push(raw, splitSuffix, isSpecific) {
                  if (!raw) return;
                  let s = String(raw).replace(/[\r\n\t]+/g, ' ').replace(/\s+/g, ' ').trim();
                  if (s.length < 2) return;
                  if (s.length > 110) s = s.slice(0, 108).trim();
                  if (isGenericPageTitle(s)) return;
                  if (isSpecific) matchedSpecific = true;
                  if (splitSuffix) {
                    const cleaned = cleanCandidateText(s);
                    const seg = (cleaned || s).split(/\s*(?:\||—|–| - | _ )\s*/)[0].trim();
                    if (seg && seg.length >= 2 && seg.length < s.length && !isGenericPageTitle(seg) && !seen.has(seg.toLowerCase())) {
                      seen.add(seg.toLowerCase());
                      cands.push(seg);
                    }
                    if (cleaned && cleaned.length >= 2 && !isGenericPageTitle(cleaned) && !seen.has(cleaned.toLowerCase())) {
                      seen.add(cleaned.toLowerCase());
                      cands.push(cleaned);
                    }
                  }
                  const k = s.toLowerCase();
                  if (!seen.has(k)) { seen.add(k); cands.push(s); }
                }

                let targetEl = (mediaEl && mediaEl.nodeType === 1) ? mediaEl : (streamUrl ? findMediaElementForUrl(streamUrl) : null);
                if (!targetEl && streamUrl) {
                  const inlineT = extractInlineJsonTitleForUrl(streamUrl);
                  if (inlineT) push(inlineT, true, true);
                }
                if (targetEl) {
                  extractExclusiveContainerTitles(targetEl).forEach(function(t) { push(t, true, true); });
                }
                push(pickActiveVideoTitle(targetEl), false, Boolean(targetEl));

                try {
                  document.querySelectorAll('#videodetails h4, h4.login_register_header, #videodetails .login_register_header, .video_title, #video_title').forEach(function(el, idx) {
                    if (idx < 3) push(el.textContent, true, true);
                  });
                } catch (e) {}

                ['meta[property="og:title"]', 'meta[name="twitter:title"]', 'meta[itemprop="name"]', 'meta[name="title"]'].forEach(function(sel) {
                  try {
                    const el = document.querySelector(sel);
                    if (el) push(el.getAttribute('content'), true, false);
                  } catch (e) {}
                });
                try {
                  document.querySelectorAll('script[type="application/ld+json"]').forEach(function(sc, idx) {
                    if (idx > 3) return;
                    try {
                      const obj = JSON.parse((sc.textContent || '').trim());
                      (Array.isArray(obj) ? obj : [obj]).forEach(function(o) {
                        if (o && typeof o === 'object') {
                          push(o.headline, true, false);
                          push(o.name, true, false);
                        }
                      });
                    } catch (e) {}
                  });
                } catch (e) {}
                try {
                  document.querySelectorAll('h1, h2, .video-title, h1.tit, .vod_name, .detail-title, .entry-title, .post-title').forEach(function(el, idx) {
                    if (idx < 6) push(el.textContent, true, false);
                  });
                } catch (e) {}
                push(cleanCandidateText(document.title || ''), true, false);
                push(document.title || '', false, false);
                return { candidates: cands.slice(0, 12), matchedSpecific: matchedSpecific };
              }

              function syncTitleCandidates() {
                try {
                  const cands = collectTitleContext('', null).candidates;
                  if (cands.length > 0 && window.StarStreamBridge && window.StarStreamBridge.onTitleCandidatesFound) {
                    window.StarStreamBridge.onTitleCandidatesFound(JSON.stringify(cands), window.location.href);
                  }
                  return cands;
                } catch (e) { return []; }
              }

              function report(url, mediaType, durSec, resStr, mediaEl, hintTitle) {
                if (!url || typeof url !== 'string') return;
                let absUrl = String(url).trim().replace(/\\\//g, '/').replace(/\\u002[fF]/g, '/').replace(/\\u0026/g, '&');
                if (absUrl.startsWith('//')) absUrl = window.location.protocol + absUrl;
                if (absUrl.startsWith('blob:') || absUrl.startsWith('data:')) return;
                try { absUrl = new URL(absUrl, window.location.href).href; } catch (e) {}
                const clean = absUrl.split('#')[0].toLowerCase();
                const path = clean.split('?')[0];
                if (window.__starstream_ignore_re && window.__starstream_ignore_re.test(path)) return;
                if (/(init\.mp4|init\.m4s|\/bfs\/|bvc_preview|sprite|storyboard|manifest\.json|thumb(?:nail)?\.(jpg|png|webp|gif)|cover\.(jpg|png|webp)|avatar)/i.test(clean)) return;
                const matchedCustom = window.__starstream_ext_re && window.__starstream_ext_re.test(clean);
                const matchedAudio = /\.(mp3|m4a|aac|flac|wav|ogg|opus)(\?|#|${'$'})|302\d{2}\.m4s|mime(?:_type)?=audio|\/ies-music\/|douyinstatic\.com.*\.(mp3|m4a)/i.test(clean);
                const matchedPlatform = /(\/upgcxcode\/|douyinvod\.com\/.*?(?:video|media|play|v\d)|bytevcloudvod\.com|googlevideo\.com\/videoplayback|\/api\/hls\/|302\d{2}\.m4s)/i.test(clean);
                if (matchedCustom || matchedPlatform || matchedAudio || mediaType === 'm3u8' || mediaType === 'video') {
                  updateDomVideoMeta();
                  const isVid = !matchedAudio && (/\.(m3u8|mpd|mp4|m4s|flv|webm|mkv|mov|avi)(\?|#|${'$'})/i.test(clean) || matchedPlatform || mediaType === 'm3u8');
                  const resolvedType = mediaType || (matchedAudio ? 'audio' : (/\.(m3u8|mpd)(\?|#|${'$'})/i.test(clean) ? 'm3u8' : ''));
                  const finalDur = durSec || (isVid ? lastDomDur : 0);
                  const finalRes = resStr || (isVid ? lastDomRes : '');
                  const ctx = collectTitleContext(absUrl, mediaEl || null);
                  if (hintTitle && !isGenericPageTitle(hintTitle)) {
                    const ht = cleanCandidateText(hintTitle) || hintTitle;
                    if (ht && !ctx.candidates.includes(ht)) ctx.candidates.unshift(ht);
                    ctx.matchedSpecific = true;
                  }
                  const cands = ctx.candidates;
                  const bestTitle = cands[0] || cleanCandidateText(document.title || '') || (document.title || '');
                  try {
                    if (window.StarStreamBridge && window.StarStreamBridge.onMediaFoundDetailed) {
                      window.StarStreamBridge.onMediaFoundDetailed(
                        absUrl,
                        resolvedType,
                        bestTitle,
                        window.location.href,
                        finalDur,
                        finalRes,
                        JSON.stringify(cands),
                        ctx.matchedSpecific
                      );
                    } else if (window.StarStreamBridge && window.StarStreamBridge.onMediaFound) {
                      window.StarStreamBridge.onMediaFound(
                        absUrl,
                        resolvedType,
                        bestTitle,
                        window.location.href,
                        finalDur,
                        finalRes
                      );
                    }
                  } catch (e) {}
                }
              }

              function scanDomMedia() {
                updateDomVideoMeta();
                syncTitleCandidates();
                walkDomDeep(document, function(el) {
                  const tag = (el.tagName || '').toLowerCase();
                  if (tag === 'video' || tag === 'audio' || tag === 'source') {
                    const owner = tag === 'source' ? (el.closest('video, audio') || el) : el;
                    const s = el.currentSrc || el.src || (el.getAttribute && (el.getAttribute('data-src') || el.getAttribute('data-video') || el.getAttribute('data-hls') || el.getAttribute('data-mp4')));
                    if (s) {
                      const isAud = tag === 'audio';
                      const d = (owner.duration && isFinite(owner.duration)) ? Math.round(owner.duration) : 0;
                      const r = (owner.videoWidth && owner.videoHeight) ? (owner.videoWidth + 'x' + owner.videoHeight) : '';
                      report(s, isAud ? 'audio' : '', d, r, owner, '');
                    }
                  } else if (el.getAttribute) {
                    ['data-src', 'data-video', 'data-hls', 'data-mp4'].forEach(function(attr) {
                      const v = el.getAttribute(attr);
                      if (v && window.__starstream_ext_re && window.__starstream_ext_re.test(v)) {
                        report(v, '', 0, '', el, '');
                      }
                    });
                  }
                });
                document.querySelectorAll('a[href]').forEach(function(a) {
                  const h = a.getAttribute('href');
                  if (h && window.__starstream_ext_re && window.__starstream_ext_re.test(h)) {
                    report(h, '', 0, '', a, a.getAttribute('title') || a.textContent || '');
                  }
                });
                try {
                  if (window.player_aaaa && window.player_aaaa.url) {
                    const vn = window.player_aaaa.vod_data && window.player_aaaa.vod_data.vod_name;
                    report(window.player_aaaa.url, '', lastDomDur, lastDomRes, null, vn || '');
                  }
                  if (window.performance && typeof window.performance.getEntriesByType === 'function') {
                    window.performance.getEntriesByType('resource').forEach(function(res) {
                      if (res && res.name && window.__starstream_ext_re && window.__starstream_ext_re.test(res.name)) {
                        report(res.name, '', 0, '', null, '');
                      }
                    });
                  }
                  document.querySelectorAll('script:not([src])').forEach(function(sc) {
                    let txt = sc.textContent || '';
                    if (!txt || txt.length > 250000) return;
                    if (txt.includes('%3C') || txt.includes('http%3A') || txt.includes('http%3a')) {
                      try { txt += '\n' + decodeURIComponent(txt); } catch (e) {}
                    }
                    const norm = txt.replace(/\\\//g, '/').replace(/\\u002[fF]/g, '/').replace(/\\u0026/g, '&');
                    const urls = norm.match(/https?:\/\/[^"'<>\s\\`]+\.(?:m3u8|mpd|mp4|flv)(?:\?[^"'<>\s\\`]*)?/gi);
                    if (urls) {
                      urls.slice(0, 4).forEach(function(u) { report(u, '', 0, '', null, ''); });
                    }
                  });
                } catch (e) {}
              }

              const origFetch = window.fetch;
              if (origFetch) {
                window.fetch = function(input, init) {
                  try {
                    const u = typeof input === 'string' ? input : (input && input.url);
                    if (u && window.__starstream_ext_re && window.__starstream_ext_re.test(u)) report(u, '', 0, '', null, '');
                  } catch (e) {}
                  const p = origFetch.apply(this, arguments);
                  p.then(function(res) {
                    try {
                      if (!res || !res.ok || !res.headers) return;
                      const ctype = (res.headers.get('content-type') || '').toLowerCase();
                      const fu = res.url || '';
                      if (ctype.includes('mpegurl') || ctype.includes('dash+xml') || ctype.startsWith('video/') || ctype.startsWith('audio/')) {
                        report(fu, ctype.includes('mpegurl') ? 'm3u8' : (ctype.startsWith('audio/') ? 'audio' : 'video'), 0, '', null, '');
                      } else if (ctype.includes('text/plain') || (ctype.includes('json') && /(playurl|play_url|video_info|player|detail|stream|vod)/i.test(fu))) {
                        res.clone().text().then(function(txt) {
                          if (!txt || txt.length > 250000) return;
                          if (txt.trim().startsWith('#EXTM3U')) {
                            report(fu, 'm3u8', 0, '', null, '');
                          } else if (ctype.includes('json')) {
                            const norm = txt.replace(/\\\//g, '/').replace(/\\u002[fF]/g, '/').replace(/\\u0026/g, '&');
                            const m = norm.match(/https?:\/\/[^"'<>\s\\]+\.(?:m3u8|mpd|mp4|flv)(?:\?[^"'<>\s\\]*)?/gi);
                            if (m) m.slice(0, 4).forEach(function(mu) { report(mu, '', 0, '', null, ''); });
                          }
                        }).catch(function() {});
                      }
                    } catch (e) {}
                  }).catch(function() {});
                  return p;
                };
              }
              const origOpen = XMLHttpRequest.prototype.open;
              XMLHttpRequest.prototype.open = function(method, url) {
                this.__ss_url = url;
                try {
                  if (url && window.__starstream_ext_re && window.__starstream_ext_re.test(url)) report(url, '', 0, '', null, '');
                } catch (e) {}
                return origOpen.apply(this, arguments);
              };
              const origSend = XMLHttpRequest.prototype.send;
              XMLHttpRequest.prototype.send = function() {
                this.addEventListener('load', function() {
                  try {
                    const u = this.__ss_url || this.responseURL;
                    const ctype = (this.getResponseHeader('Content-Type') || '').toLowerCase();
                    if (ctype.includes('mpegurl') || ctype.startsWith('video/') || ctype.startsWith('audio/')) {
                      report(u, ctype.includes('mpegurl') ? 'm3u8' : (ctype.startsWith('audio/') ? 'audio' : 'video'), 0, '', null, '');
                    } else if (typeof this.responseText === 'string' && this.responseText.trim().startsWith('#EXTM3U')) {
                      report(u, 'm3u8', 0, '', null, '');
                    }
                  } catch (e) {}
                });
                return origSend.apply(this, arguments);
              };
              syncTitleCandidates();
              scanDomMedia();
              setInterval(scanDomMedia, 1800);
            })();
        """.trimIndent()
    }

    val SCAN_SERIES_JS = """
        (function() {
          const href = window.location.href;
          const host = window.location.hostname.toLowerCase();
          let seriesTitle = (document.title || '').replace(/\s*[-_|—].*${'$'}/, '').trim() || '同系列合集';
          const episodes = [];
          const seen = new Set();
          let curIdx = 0;

          function addEp(title, epUrl, isCur) {
            if (!epUrl) return;
            let abs = '';
            try { abs = new URL(epUrl, href).href; } catch (e) { return; }
            if (seen.has(abs)) return;
            seen.add(abs);
            const t = (title || '').replace(/\s+/g, ' ').trim();
            if (!t) return;
            if (isCur || abs === href) curIdx = episodes.length;
            episodes.push({ index: episodes.length + 1, title: t, page_url: abs });
          }

          if (host.includes('bilibili.com')) {
            const h = document.querySelector('.video-pod__header .title, .base-video-sections-v1 .first-line-title, .multi-page .head-con h3');
            if (h && h.textContent) seriesTitle = h.textContent.trim();
            const podItems = document.querySelectorAll('.video-pod__list .pod-item, .video-pod__list .video-pod__item');
            if (podItems.length > 1) {
              const bvM = href.match(/(BV[a-zA-Z0-9]+)/);
              const curBv = bvM ? bvM[1] : '';
              podItems.forEach((it, idx) => {
                const tEl = it.querySelector('.title-txt, .title, a');
                const aEl = it.tagName === 'A' ? it : it.querySelector('a');
                const dk = it.getAttribute('data-key') || '';
                let u = aEl ? aEl.getAttribute('href') : '';
                if (!u && dk.startsWith('BV')) u = 'https://www.bilibili.com/video/' + dk;
                else if (!u && curBv) u = 'https://www.bilibili.com/video/' + curBv + '?p=' + (idx + 1);
                addEp(tEl ? tEl.textContent : ('P' + (idx + 1)), u, it.classList.contains('active'));
              });
            }
          }

          if (episodes.length < 2) {
            const baseU = new URL(href);
            const basePath = baseU.pathname.replace(/\/${'$'}/, '');
            const prefix = basePath.replace(/\d+(?=(?:\.[a-z]+)?${'$'})/i, '');
            const epRe = /(第\s*\d+\s*[集话期章讲节课部回]|EP?\s*\d+|P\d+|^\d{1,3}${'$'}|^(?:集|话|期|课)\s*\d+|番外|先导|预告|全集)/i;
            const noiseRe = /(次觀看|次观看|views|已完結|已完结|全\s*\d+\s*集)/i;
            const actRe = /^(?:從|从|立即|开始|開始|观看|觀看|正在).*?(?:開始|开始|播放|观看|觀看)${'$'}|^(?:上一集|下一集|播放|正在播放)${'$'}/;
            const map = new Map();
            document.querySelectorAll('a[href]').forEach((a) => {
              const rh = a.getAttribute('href') || '';
              if (!rh || rh.startsWith('#') || rh.startsWith('javascript:')) return;
              let u; try { u = new URL(rh, href); } catch (e) { return; }
              if (u.hostname !== baseU.hostname) return;
              const txt = (a.getAttribute('title') || a.textContent || '').replace(/\s+/g, ' ').trim();
              if (!txt || txt.length > 50 || noiseRe.test(txt)) return;
              const up = u.pathname.replace(/\/${'$'}/, '');
              const samePat = prefix.length > 3 && up.startsWith(prefix) && up !== prefix;
              if (samePat || epRe.test(txt)) {
                if (map.has(u.href)) {
                  const prev = map.get(u.href);
                  if (actRe.test(prev.t) && !actRe.test(txt)) prev.t = txt;
                } else {
                  map.set(u.href, { t: txt, u: u.href, cur: u.href === href });
                }
              }
            });
            if (map.size >= 2) {
              Array.from(map.values()).slice(0, 150).forEach(x => addEp(x.t, x.u, x.cur));
            }
          }
          return JSON.stringify({ has_series: episodes.length > 1, series_title: seriesTitle, current_index: curIdx, page_url: href, episodes: episodes });
        })();
    """.trimIndent()
}
