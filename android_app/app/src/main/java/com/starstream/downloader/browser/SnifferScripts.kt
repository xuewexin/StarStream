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
              window.__starstream_playback = window.__starstream_playback || { rate: 1.0, volume: 1.0, muted: false };
              const __ssGainMap = new WeakMap();
              let __ssAudioCtx = null;

              async function ensureSsGain(el) {
                try {
                  const Ctx = window.AudioContext || window.webkitAudioContext;
                  if (!Ctx) return null;
                  if (!__ssAudioCtx) __ssAudioCtx = new Ctx();
                  if (__ssAudioCtx.state === 'suspended') {
                    await __ssAudioCtx.resume().catch(function() {});
                  }
                  if (__ssAudioCtx.state !== 'running') return null;
                  let entry = __ssGainMap.get(el);
                  if (!entry) {
                    const src = __ssAudioCtx.createMediaElementSource(el);
                    const gain = __ssAudioCtx.createGain();
                    src.connect(gain);
                    gain.connect(__ssAudioCtx.destination);
                    entry = { gain: gain };
                    __ssGainMap.set(el, entry);
                  }
                  return entry.gain;
                } catch (e) { return null; }
              }

              function applyControlToMediaEl(el, st) {
                if (!el || (el.tagName !== 'VIDEO' && el.tagName !== 'AUDIO') || !st) return;
                try {
                  el.playbackRate = Math.max(0.25, Math.min(16.0, Number(st.rate) || 1.0));
                  const mult = Math.max(0, Math.min(800.0, Number(st.volume)));
                  const safeMult = Number.isFinite(mult) ? mult : 1.0;
                  el.muted = Boolean(st.muted) || safeMult === 0;
                  if (safeMult <= 1.0) {
                    el.volume = safeMult;
                    const old = __ssGainMap.get(el);
                    if (old && old.gain) old.gain.gain.value = 1.0;
                  } else {
                    el.volume = 1.0;
                    ensureSsGain(el).then(function(g) {
                      if (g) g.gain.value = safeMult;
                    });
                  }
                } catch (e) {}
              }

              function applyPlaybackToEl(el) {
                const st = window.__starstream_playback;
                if (!st) return;
                const customized = Math.abs((st.rate || 1) - 1) > 0.01 || Math.abs((st.volume ?? 1) - 1) > 0.01 || Boolean(st.muted);
                if (!customized) return;
                applyControlToMediaEl(el, st);
              }

              window.__starstream_set_playback = function(rate, vol, muted) {
                const v = Number(vol);
                window.__starstream_playback = {
                  rate: Math.max(0.25, Math.min(16.0, Number(rate) || 1.0)),
                  volume: Number.isFinite(v) ? Math.max(0, Math.min(800.0, v)) : 1.0,
                  muted: Boolean(muted)
                };
                document.querySelectorAll('video, audio').forEach(function(el) {
                  applyControlToMediaEl(el, window.__starstream_playback);
                });
                return window.__starstream_playback;
              };

              document.addEventListener('play', function(e) {
                applyPlaybackToEl(e.target);
                if (isDouyinPage()) setTimeout(syncActiveDyVideo, 60);
              }, true);
              document.addEventListener('loadedmetadata', function(e) {
                applyPlaybackToEl(e.target);
                if (isDouyinPage()) setTimeout(syncActiveDyVideo, 80);
              }, true);

              function isDouyinPage() {
                try {
                  const h = (window.location.hostname || '').toLowerCase();
                  return h.includes('douyin.com') || h.includes('iesdouyin.com');
                } catch (e) { return false; }
              }

              function isYouTubePage() {
                try {
                  const h = (window.location.hostname || '').toLowerCase();
                  return h.includes('youtube.com') || h.includes('youtu.be') || h.includes('youtube-nocookie.com');
                } catch (e) { return false; }
              }

              function isYouTubeVodUrl(u) {
                return !!u && /googlevideo\.com\/videoplayback/i.test(String(u));
              }

              function sanitizeYouTubeUrl(u) {
                if (!isYouTubeVodUrl(u)) return u;
                try {
                  const p = new URL(String(u), window.location.href);
                  p.searchParams.delete('range');
                  p.searchParams.delete('rn');
                  p.searchParams.delete('rbuf');
                  return p.toString();
                } catch (e) { return u; }
              }

              let lastYtReportedKey = '';
              function notifyYtPlayerObj(obj) {
                try {
                  if (!obj || typeof obj !== 'object') return false;
                  const sd = obj.streamingData;
                  if (!sd || typeof sd !== 'object') return false;
                  const vd = obj.videoDetails || {};
                  const vidId = String(vd.videoId || '');
                  const title = cleanCandidateText(String(vd.title || '').trim()) || (document.title || 'YouTube高清视频');
                  const dur = Math.round(Number(vd.lengthSeconds) || 0);
                  const af = Array.isArray(sd.adaptiveFormats) ? sd.adaptiveFormats : [];
                  const pf = Array.isArray(sd.formats) ? sd.formats : [];
                  const vids = [];
                  const auds = [];
                  af.forEach(function(f) {
                    if (!f || !f.url) return;
                    const u = sanitizeYouTubeUrl(f.url);
                    const mt = String(f.mimeType || '').toLowerCase();
                    if (mt.startsWith('video/')) {
                      vids.push({ u: u, h: Number(f.height) || 0, c: (mt.includes('avc1') || mt.includes('video/mp4')) ? 2 : 1, br: Number(f.bitrate) || 0 });
                    } else if (mt.startsWith('audio/')) {
                      auds.push({ u: u, a: (mt.includes('audio/mp4') || mt.includes('mp4a')) ? 2 : 1, br: Number(f.bitrate) || 0 });
                    }
                  });
                  vids.sort((a, b) => (b.h - a.h) || (b.c - a.c) || (b.br - a.br));
                  auds.sort((a, b) => (b.a - a.a) || (b.br - a.br));
                  if (!vids.length && pf.length) {
                    pf.sort((a, b) => (Number(b.height) || 0) - (Number(a.height) || 0));
                    const bestP = pf.find(f => f && f.url);
                    if (bestP) vids.push({ u: sanitizeYouTubeUrl(bestP.url), h: Number(bestP.height) || 0 });
                  }
                  if (!vids.length) return false;
                  const key = vidId + '|' + vids[0].u.slice(0, 80);
                  if (key === lastYtReportedKey) return true;
                  lastYtReportedKey = key;
                  const resLabel = vids[0].h > 0 ? (vids[0].h + 'P') : '';
                  if (auds.length) report(auds[0].u, 'audio', dur, '', null, title);
                  report(vids[0].u, 'video', dur, resLabel, null, title);
                  return true;
                } catch (e) { return false; }
              }

              function checkYouTubePlayerInfo() {
                if (!isYouTubePage()) return;
                try {
                  if (window.ytInitialPlayerResponse) {
                    notifyYtPlayerObj(window.ytInitialPlayerResponse);
                  }
                } catch (e) {}
              }

              const dyStore = new Map();
              const dyPathMap = new Map();
              let lastReportedDyKey = '';

              function stripDyWm(u) {
                let out = String(u || '').replace(/playwm/g, 'play');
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

              function decodeDyUrl(raw) {
                if (!raw || typeof raw !== 'string') return '';
                let s = raw.trim().replace(/\\\//g, '/').replace(/\\u002[fF]/g, '/').replace(/\\u0026/g, '&');
                if (s.startsWith('http://') || s.startsWith('https://')) return stripDyWm(s);
                if (s.startsWith('//')) return stripDyWm(window.location.protocol + s);
                try {
                  const d = atob(s).trim();
                  if (d.startsWith('http://') || d.startsWith('https://')) return stripDyWm(d);
                  if (d.startsWith('//')) return stripDyWm(window.location.protocol + d);
                } catch (e) {}
                return '';
              }

              function extractDyKeys(u) {
                const keys = [];
                if (!u || typeof u !== 'string') return keys;
                try {
                  const parsed = new URL(u, window.location.href);
                  if (parsed.pathname && parsed.pathname.length > 8) keys.push('p:' + parsed.pathname);
                  const vid = parsed.searchParams.get('video_id') || parsed.searchParams.get('media_id');
                  if (vid) keys.push('v:' + vid);
                } catch (e) {}
                return keys;
              }

              function parseDyAweme(raw) {
                if (!raw || typeof raw !== 'object') return null;
                const awemeId = String(raw.aweme_id || raw.awemeId || '');
                const videoObj = raw.video;
                if (!awemeId || !videoObj || typeof videoObj !== 'object') return null;
                const vid = String(videoObj.vid || (videoObj.play_addr && videoObj.play_addr.uri) || '');
                const rawDur = Number(raw.duration || videoObj.duration || 0);
                const dur = rawDur > 1000 ? Math.round(rawDur / 1000) : Math.round(rawDur);
                let title = cleanFeedTitle(raw.desc || raw.item_title || '');
                if (raw.author && raw.author.nickname && title && !title.includes(raw.author.nickname)) {
                  title = title + ' - ' + raw.author.nickname;
                }
                const vCands = [];
                const aCands = [];
                const pushV = (u, w, h, br, codec) => {
                  const clean = decodeDyUrl(u);
                  if (!clean) return;
                  const minSide = (w && h) ? Math.min(w, h) : Math.max(w || 0, h || 0);
                  const score = minSide * 10000000 + (br || 0) + (String(codec || '').includes('h264') ? 5000 : 0);
                  vCands.push({ url: clean, height: minSide, score });
                };
                const pushA = (u, br) => {
                  const clean = decodeDyUrl(u);
                  if (!clean) return;
                  aCands.push({ url: clean, br: br || 0 });
                };

                let vm = videoObj.video_model;
                if (typeof vm === 'string' && vm.trim().startsWith('{')) {
                  try { vm = JSON.parse(vm); } catch (e) { vm = null; }
                }
                if (vm && typeof vm === 'object') {
                  const dyn = (vm.dynamic_video && typeof vm.dynamic_video === 'object') ? vm.dynamic_video : vm;
                  (dyn.dynamic_video_list || []).forEach((vn) => {
                    if (vn) pushV(vn.main_url || vn.backup_url, Number(vn.vwidth || vn.width || 0), Number(vn.vheight || vn.height || 0), Number(vn.bitrate || 0), vn.codec_type);
                  });
                  (dyn.dynamic_audio_list || []).forEach((an) => {
                    if (an) pushA(an.main_url || an.backup_url, Number(an.bitrate || 0));
                  });
                }
                (videoObj.bit_rate || []).forEach((bn) => {
                  const pa = bn && bn.play_addr;
                  if (pa && Array.isArray(pa.url_list) && pa.url_list.length) {
                    pushV(pa.url_list[0], Number(pa.width || 0), Number(pa.height || 0), Number(bn.bit_rate || 0), '');
                  }
                });
                (videoObj.bit_rate_audio || []).forEach((an) => {
                  const meta = (an && an.audio_meta) || an;
                  const ul = meta && meta.url_list;
                  if (ul && typeof ul === 'object' && !Array.isArray(ul)) pushA(ul.main_url || ul.backup_url, Number((an && an.bit_rate) || 0));
                  else if (Array.isArray(ul) && ul.length) pushA(ul[0], Number((an && an.bit_rate) || 0));
                  else if (meta && meta.play_addr && Array.isArray(meta.play_addr.url_list)) pushA(meta.play_addr.url_list[0], Number((an && an.bit_rate) || 0));
                });
                if (videoObj.play_addr && Array.isArray(videoObj.play_addr.url_list) && videoObj.play_addr.url_list.length) {
                  pushV(videoObj.play_addr.url_list[0], Number(videoObj.width || 0), Number(videoObj.height || 0), 1, '');
                }
                vCands.sort((a, b) => b.score - a.score);
                aCands.sort((a, b) => b.br - a.br);
                if (!vCands.length) return null;
                return {
                  awemeId,
                  vid,
                  title: title || ('抖音视频_' + awemeId),
                  duration: dur,
                  resolution: vCands[0].height > 0 ? (vCands[0].height + 'P') : '',
                  videoUrl: vCands[0].url,
                  audioUrl: aCands.length ? aCands[0].url : '',
                  allVideoUrls: Array.from(new Set(vCands.map(x => x.url))).slice(0, 12),
                  allAudioUrls: Array.from(new Set(aCands.map(x => x.url))).slice(0, 8)
                };
              }

              function publishDyCatalog(items) {
                if (!items || !items.length) return;
                const fresh = [];
                items.forEach((it) => {
                  if (!it || !it.awemeId) return;
                  dyStore.set(it.awemeId, it);
                  it.allVideoUrls.forEach((u) => extractDyKeys(u).forEach((k) => dyPathMap.set(k, { awemeId: it.awemeId, role: 'video' })));
                  it.allAudioUrls.forEach((u) => extractDyKeys(u).forEach((k) => dyPathMap.set(k, { awemeId: it.awemeId, role: 'audio' })));
                  fresh.push(it);
                });
                if (fresh.length && window.StarStreamBridge && window.StarStreamBridge.onDouyinCatalog) {
                  try { window.StarStreamBridge.onDouyinCatalog(JSON.stringify(fresh)); } catch (e) {}
                }
              }

              function walkDyJson(root) {
                const res = [];
                const stack = [root];
                let steps = 0;
                while (stack.length && steps < 4000) {
                  steps++;
                  const cur = stack.pop();
                  if (!cur || typeof cur !== 'object') continue;
                  const parsed = parseDyAweme(cur);
                  if (parsed) { res.push(parsed); continue; }
                  if (Array.isArray(cur)) {
                    for (let i = cur.length - 1; i >= 0; i--) stack.push(cur[i]);
                  } else {
                    const ks = Object.keys(cur);
                    for (let i = ks.length - 1; i >= 0; i--) {
                      const val = cur[ks[i]];
                      if (val && typeof val === 'object') stack.push(val);
                    }
                  }
                }
                return res;
              }

              function extractDyFromText(txt) {
                const out = [];
                if (!txt || typeof txt !== 'string' || txt.length > 3500000) return out;
                if (!/(aweme_id|awemeId|play_addr|playAddr|video_model|videoModel|bit_rate_audio|bitRateAudio)/i.test(txt)) return out;
                try {
                  const o = JSON.parse(txt.trim());
                  return walkDyJson(o);
                } catch (e) {}
                const lines = txt.split(/\r?\n/);
                for (let li = 0; li < lines.length; li++) {
                  const cl = lines[li].replace(/^[0-9a-fA-F]+:(?:T[0-9a-fA-F]+,)?/, '');
                  if (cl.length > 60 && /(aweme_id|awemeId|play_addr|playAddr|video_model)/i.test(cl)) {
                    try { out.push(...walkDyJson(JSON.parse(cl))); } catch (e) {}
                  }
                }
                if (out.length) return out;
                let cand = txt;
                if (cand.startsWith('%7B') || cand.startsWith('%5B')) {
                  try { cand = decodeURIComponent(cand); return walkDyJson(JSON.parse(cand)); } catch (e) {}
                }
                const norm = (cand.includes('\\"aweme_id\\"') || cand.includes('\\"awemeId\\"')) ? cand.replace(/\\"/g, '"').replace(/\\\\/g, '\\') : cand;
                let from = 0;
                for (let n = 0; n < 40; n++) {
                  const idx = norm.slice(from).search(/"(?:aweme_id|awemeId)"\s*:\s*"?\d{10,24}"?/);
                  if (idx === -1) break;
                  const hit = from + idx;
                  let endPos = -1;
                  let curP = hit;
                  for (let lv = 0; lv < 4; lv++) {
                    let sb = -1, bd = 0;
                    for (let i = curP; i >= Math.max(0, hit - 20000); i--) {
                      if (norm[i] === '}') bd++;
                      else if (norm[i] === '{') { if (bd === 0) { sb = i; break; } bd--; }
                    }
                    if (sb === -1) break;
                    let depth = 0, inS = false, esc = false, eb = -1;
                    for (let k = sb; k < Math.min(norm.length, sb + 160000); k++) {
                      const c = norm[k];
                      if (esc) { esc = false; continue; }
                      if (c === '\\' && inS) { esc = true; continue; }
                      if (c === '"') { inS = !inS; continue; }
                      if (!inS) {
                        if (c === '{') depth++;
                        else if (c === '}') { depth--; if (depth === 0) { eb = k; break; } }
                      }
                    }
                    if (eb !== -1) {
                      const slice = norm.slice(sb, eb + 1);
                      if (/"video"\s*:/.test(slice)) {
                        try { out.push(...walkDyJson(JSON.parse(slice))); } catch (e) {}
                        endPos = eb;
                        break;
                      }
                    }
                    curP = sb - 1;
                  }
                  from = endPos > hit ? endPos + 1 : hit + 24;
                }
                return out;
              }

              function scanDySsr() {
                if (!isDouyinPage()) return;
                const batch = [];
                try {
                  const rd = document.getElementById('RENDER_DATA');
                  if (rd && rd.textContent) batch.push(...extractDyFromText(rd.textContent));
                } catch (e) {}
                try {
                  ['__INITIAL_STATE__', '__ROUTER_DATA__', '_ROUTER_DATA', '__NEXT_DATA__'].forEach(function(gk) {
                    if (window[gk] && typeof window[gk] === 'object') batch.push(...walkDyJson(window[gk]));
                  });
                } catch (e) {}
                try {
                  if (Array.isArray(window.__pace_f)) {
                    const walkPace = (arr) => {
                      if (!Array.isArray(arr)) return;
                      arr.forEach((el) => {
                        if (typeof el === 'string') batch.push(...extractDyFromText(el));
                        else if (Array.isArray(el)) walkPace(el);
                        else if (el && typeof el === 'object') batch.push(...walkDyJson(el));
                      });
                    };
                    walkPace(window.__pace_f);
                  }
                } catch (e) {}
                if (batch.length) publishDyCatalog(batch);
              }

              function findActiveDyVideoEl() {
                const w = document.querySelector('[data-e2e="feed-active-video"]');
                if (w) { const v = w.querySelector('video'); if (v) return v; }
                const vw = window.innerWidth || 400, vh = window.innerHeight || 800;
                let best = null, bestScore = -1;
                document.querySelectorAll('video').forEach((v) => {
                  const r = v.getBoundingClientRect();
                  if (r.width < 80 || r.height < 80) return;
                  const area = Math.max(0, Math.min(r.right, vw) - Math.max(r.left, 0)) * Math.max(0, Math.min(r.bottom, vh) - Math.max(r.top, 0));
                  const score = area + (!v.paused ? 500000 : 0);
                  if (score > bestScore) { bestScore = score; best = v; }
                });
                return best;
              }

              function findActiveDyAwemeId(vEl) {
                if (!vEl) return '';
                const curSrc = vEl.currentSrc || vEl.src || '';
                if (curSrc && !curSrc.startsWith('blob:')) {
                  const ks = extractDyKeys(curSrc);
                  for (const k of ks) {
                    const hit = dyPathMap.get(k);
                    if (hit && hit.awemeId) return hit.awemeId;
                  }
                }
                let node = vEl;
                for (let hop = 0; hop < 14 && node; hop++) {
                  if (node.getAttribute) {
                    const aid = node.getAttribute('data-e2e-vid') || node.getAttribute('data-aweme-id') || node.getAttribute('data-id');
                    if (aid && /^\d{10,24}${'$'}/.test(aid)) return aid;
                  }
                  const fk = Object.keys(node).find((k) => k.startsWith('__reactFiber${'$'}') || k.startsWith('__reactInternalInstance${'$'}') || k.startsWith('__reactProps${'$'}'));
                  if (fk) {
                    let f = node[fk], step = 0;
                    while (f && step < 30) {
                      step++;
                      const p = f.memoizedProps || f.pendingProps || f;
                      if (p && typeof p === 'object') {
                        const cand = (p.awemeInfo && p.awemeInfo.aweme_id) || (p.aweme && p.aweme.aweme_id) || (p.data && p.data.aweme_id) || p.awemeId || p.aweme_id;
                        if (cand && /^\d{10,24}${'$'}/.test(String(cand))) return String(cand);
                      }
                      f = f.return;
                    }
                  }
                  node = node.parentElement;
                }
                const um = (window.location.href || '').match(/\/video\/(\d{10,24})|modal_id=(\d{10,24})/);
                if (um) return um[1] || um[2] || '';
                return '';
              }

              function syncActiveDyVideo() {
                if (!isDouyinPage()) return;
                scanDySsr();
                const vEl = findActiveDyVideoEl();
                if (!vEl) return;
                const awemeId = findActiveDyAwemeId(vEl);
                const item = awemeId ? dyStore.get(awemeId) : null;
                if (item && item.videoUrl && window.StarStreamBridge && window.StarStreamBridge.onDouyinActive) {
                  const sig = item.awemeId + '|' + item.videoUrl + '|' + (item.audioUrl || '');
                  if (sig === lastReportedDyKey) return;
                  lastReportedDyKey = sig;
                  const cands = collectTitleContext(item.videoUrl, vEl).candidates;
                  if (item.title && !cands.includes(item.title)) cands.unshift(item.title);
                  try {
                    window.StarStreamBridge.onDouyinActive(
                      item.videoUrl,
                      item.audioUrl || '',
                      item.awemeId,
                      item.vid || '',
                      cands[0] || item.title || '',
                      window.location.href,
                      item.duration || Math.round(vEl.duration || 0) || 0,
                      item.resolution || (vEl.videoHeight ? (vEl.videoHeight + 'P') : ''),
                      JSON.stringify(cands.slice(0, 12))
                    );
                  } catch (e) {}
                }
              }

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
                s = s.replace(/^(正在播放|当前播放|在线播放|高清观看|免费观看)[:：\s]*/i, '');
                s = s.replace(/\s*[-_—|]\s*(DPlayer|ckplayer|Artplayer|xgplayer|Aliplayer|网页播放器|H5播放器)\s*${'$'}/i, '');
                s = s.replace(/\s*[-_—|]\s*(?:Chinese\s+homemade\s+video|91\s*Porn|91视频|国产自拍).*${'$'}/i, '');
                s = s.replace(/\s*[-_—|]\s*(在线播放|在线观看|高清在线|免费在线|完整版在线|高清播放|高清观看|国产精品).*${'$'}/i, '');
                s = s.replace(/\s+第\s*\d+\s*[集话期章回](?:\s*[-_—|].*)?${'$'}/i, '').trim();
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
                let absUrl = sanitizeYouTubeUrl(String(url).trim().replace(/\\\//g, '/').replace(/\\u002[fF]/g, '/').replace(/\\u0026/g, '&'));
                if (absUrl.startsWith('//')) absUrl = window.location.protocol + absUrl;
                if (absUrl.startsWith('blob:') || absUrl.startsWith('data:')) return;
                try { absUrl = sanitizeYouTubeUrl(new URL(absUrl, window.location.href).href); } catch (e) {}
                const clean = absUrl.split('#')[0].toLowerCase();
                const path = clean.split('?')[0];
                if (window.__starstream_ignore_re && window.__starstream_ignore_re.test(path)) return;
                if (/\.(html?|php|asp|aspx|jsp|json|xml|css|js|jsx|mjs|tsx?|jpg|jpeg|png|webp|avif|gif|svg|ico|bmp|woff2?|ttf|eot|otf|wasm)(\?|#|${'$'})/i.test(path)) return;
                if (/(init\.mp4|init\.m4s|\/bfs\/|bvc_preview|_qe\d+(?:-\d+)?-\d+\.m4s|sprite|storyboard|manifest\.json|thumb(?:nail)?\.(jpg|png|webp|gif)|cover\.(jpg|png|webp)|avatar)/i.test(clean)) return;
                const matchedCustom = window.__starstream_ext_re && window.__starstream_ext_re.test(clean);
                const matchedAudio = /\.(mp3|m4a|aac|flac|wav|ogg|opus)(\?|#|${'$'})|302\d{2}\.m4s|mime(?:_type)?(?:=|%3d)audio|(?:[?&]|^)itag=(?:139|140|141|249|250|251|599|600)(?:&|${'$'})|\/ies-music\/|douyinstatic\.com.*\.(mp3|m4a)/i.test(clean);
                const matchedPlatform = /(\/upgcxcode\/|mountaintoys\.cn|szbdyd\.com|douyinvod\.com\/.*?(?:video|media|play|v\d)|bytevcloudvod\.com|googlevideo\.com\/videoplayback|\/api\/hls\/|302\d{2}\.m4s)/i.test(clean);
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
                if (isYouTubePage()) {
                  checkYouTubePlayerInfo();
                }
                if (isDouyinPage()) {
                  syncActiveDyVideo();
                  const activeV = findActiveDyVideoEl();
                  if (activeV) {
                    const s = activeV.currentSrc || activeV.src || '';
                    if (s && !s.startsWith('blob:')) {
                      const d = (activeV.duration && isFinite(activeV.duration)) ? Math.round(activeV.duration) : 0;
                      const r = (activeV.videoWidth && activeV.videoHeight) ? (activeV.videoWidth + 'x' + activeV.videoHeight) : '';
                      report(s, 'video', d, r, activeV, '');
                    }
                  }
                  return;
                }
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
                        report(fu, ctype.includes('mpegurl') ? 'm3u8' : ((ctype.startsWith('audio/') || /[?&]mime(?:=|%3D)audio/i.test(fu)) ? 'audio' : 'video'), 0, '', null, '');
                      } else if (ctype.includes('text/plain') || ctype.includes('text/x-component') || (ctype.includes('json') && (isDouyinPage() || isYouTubePage() || /(playurl|play_url|video_info|player|detail|stream|vod|aweme|feed)/i.test(fu)))) {
                        res.clone().text().then(function(txt) {
                          if (!txt || txt.length > 3500000) return;
                          if (txt.trim().startsWith('#EXTM3U')) {
                            report(fu, 'm3u8', 0, '', null, '');
                          } else if (ctype.includes('json') || ctype.includes('text/x-component') || isDouyinPage()) {
                            if (isYouTubePage() && txt.includes('"streamingData"')) {
                              try { notifyYtPlayerObj(JSON.parse(txt)); } catch (e) {}
                            }
                            if (isDouyinPage() && /(aweme_id|awemeId|play_addr|video_model|bit_rate_audio)/i.test(txt)) {
                              const dyItems = extractDyFromText(txt);
                              if (dyItems.length) {
                                publishDyCatalog(dyItems);
                                setTimeout(syncActiveDyVideo, 40);
                              }
                            }
                            const norm = txt.replace(/\\\//g, '/').replace(/\\u002[fF]/g, '/').replace(/\\u0026/g, '&');
                            const m = norm.match(/https?:\/\/[^"'<>\s\\]+\.(?:m3u8|mpd|mp4|flv)(?:\?[^"'<>\s\\]*)?/gi);
                            if (m && !isDouyinPage()) m.slice(0, 4).forEach(function(mu) { report(mu, '', 0, '', null, ''); });
                          }
                        }).catch(function() {});
                      } else if ((ctype.includes('octet-stream') || !ctype) && isDouyinPage() && /douyinvod\.com|bytevcloudvod\.com|bytevod\.com|bytecdn\.cn|zjcdn\.com|amemv\.com|dy\.ixigua\.com/i.test(fu)) {
                        report(fu, 'video', 0, '', null, '');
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
                      report(u, ctype.includes('mpegurl') ? 'm3u8' : ((ctype.startsWith('audio/') || /[?&]mime(?:=|%3D)audio/i.test(u)) ? 'audio' : 'video'), 0, '', null, '');
                    } else if ((!this.responseType || this.responseType === 'text') && typeof this.responseText === 'string' && this.responseText.trim().startsWith('#EXTM3U')) {
                      report(u, 'm3u8', 0, '', null, '');
                    } else if (isYouTubePage() && (ctype.includes('json') || this.responseType === 'json')) {
                      try {
                        if (this.responseType === 'json' && this.response && this.response.streamingData) {
                          notifyYtPlayerObj(this.response);
                        } else if ((!this.responseType || this.responseType === 'text') && typeof this.responseText === 'string' && this.responseText.includes('"streamingData"')) {
                          notifyYtPlayerObj(JSON.parse(this.responseText));
                        }
                      } catch (e) {}
                    } else if (isDouyinPage() && (ctype.includes('json') || ctype.includes('text/x-component') || ctype.includes('text/plain'))) {
                      var dyItems = [];
                      if ((!this.responseType || this.responseType === 'text') && typeof this.responseText === 'string' && /(aweme_id|play_addr|video_model|bit_rate_audio)/i.test(this.responseText)) {
                        dyItems = extractDyFromText(this.responseText);
                      } else if (this.responseType === 'json' && this.response && typeof this.response === 'object') {
                        dyItems = walkDyJson(this.response);
                      }
                      if (dyItems.length) {
                        publishDyCatalog(dyItems);
                        setTimeout(syncActiveDyVideo, 40);
                      }
                    } else if (isDouyinPage() && (!this.responseType || this.responseType === 'text') && typeof this.responseText === 'string' && /(aweme_id|play_addr|video_model|bit_rate_audio)/i.test(this.responseText)) {
                      const dyItems = extractDyFromText(this.responseText);
                      if (dyItems.length) {
                        publishDyCatalog(dyItems);
                        setTimeout(syncActiveDyVideo, 40);
                      }
                    }
                  } catch (e) {}
                });
                return origSend.apply(this, arguments);
              };
              syncTitleCandidates();
              scanDomMedia();
              setInterval(scanDomMedia, 4500);
              if (isYouTubePage()) {
                window.addEventListener('yt-navigate-finish', function() { setTimeout(checkYouTubePlayerInfo, 200); });
                window.addEventListener('yt-page-data-updated', function() { setTimeout(checkYouTubePlayerInfo, 200); });
                window.addEventListener('popstate', function() { setTimeout(checkYouTubePlayerInfo, 200); });
              }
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

    // 合规客户端视觉净化脚本：仅在抖音/B站网页隐藏下载App横幅与营销浮层，保留账号登录、个人主页、关注流、搜索与完整播放器
    val PURE_MEDIA_CSS_JS = """
        (function() {
          try {
            const host = (window.location.hostname || '').toLowerCase();
            const isDy = host.includes('douyin.com') || host.includes('iesdouyin.com');
            const isBili = host.includes('bilibili.com');
            if (!isDy && !isBili) return;
            const ID = '__starstream_pure_css__';
            if (document.getElementById(ID)) return;
            const st = document.createElement('style');
            st.id = ID;
            if (isDy) {
              st.textContent = `
                [data-e2e*="download-app"], [data-e2e*="download-client"],
                a[href*="app.douyin.com"], a[href*="ug/download"],
                [class*="download-guide"], [class*="open-app"], [class*="openApp"],
                [class*="bottom-banner"], [class*="footer-download"],
                .dy-account-close-tip { display: none !important; }
              `;
            } else if (isBili) {
              st.textContent = `
                .download-entry, .download-client-trigger, .desktop-download-tip,
                .open-app-btn, .launch-app-btn, .m-home-ad, .ad-report,
                .bili-header .right-entry .vip-wrap,
                .activity-banner, .fixed-top-banner, .bottom-open-app,
                [class*="openapp"], [class*="download-app"] { display: none !important; }
              `;
            }
            (document.head || document.documentElement).appendChild(st);
          } catch (e) {}
        })();
    """.trimIndent()
}
