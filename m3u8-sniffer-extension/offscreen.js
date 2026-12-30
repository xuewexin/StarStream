// offscreen.js - 构建离线分片 Blob URL，使 Service Worker 在弹窗关闭后也能完整导出本地流文件
const DB_NAME = 'StarStreamOfflineSegDB';
const STORE_NAME = 'chunks';

function openSegDb() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, 1);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(STORE_NAME)) {
        db.createObjectStore(STORE_NAME);
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error || new Error('IndexedDB open failed'));
  });
}

function idbGet(db, key) {
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, 'readonly');
    const req = tx.objectStore(STORE_NAME).get(key);
    req.onsuccess = () => resolve(req.result || null);
    req.onerror = () => reject(req.error);
  });
}

function idbDeleteKeys(db, keys) {
  return new Promise((resolve) => {
    const tx = db.transaction(STORE_NAME, 'readwrite');
    const store = tx.objectStore(STORE_NAME);
    keys.forEach((k) => store.delete(k));
    tx.oncomplete = () => resolve();
    tx.onerror = () => resolve();
  });
}

const tabBoosters = new Map();

async function setOffscreenTabGain(msg) {
  const tabId = msg && msg.tabId;
  const muted = Boolean(msg && msg.muted);
  const rawVol = Number(msg && msg.volume);
  const volume = Number.isFinite(rawVol) ? Math.max(0, Math.min(800, rawVol)) : 1.0;
  if (!(tabId >= 0)) return { ok: false, error: 'invalid tabId' };

  if (volume <= 1.0 && !muted) {
    const old = tabBoosters.get(tabId);
    if (old) {
      try { if (old.gain) old.gain.gain.value = 1.0; } catch (_) {}
      try { old.stream.getTracks().forEach((t) => t.stop()); } catch (_) {}
      try { await old.ctx.close(); } catch (_) {}
      tabBoosters.delete(tabId);
    }
    return { ok: true, active: false, volume: 1.0, muted: false };
  }

  let entry = tabBoosters.get(tabId);
  if (!entry) {
    const streamId = msg.streamId;
    if (!streamId) return { ok: false, error: 'missing streamId' };
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        mandatory: {
          chromeMediaSource: 'tab',
          chromeMediaSourceId: streamId
        }
      },
      video: false
    });
    const Ctx = window.AudioContext || window.webkitAudioContext;
    const ctx = new Ctx();
    if (ctx.state === 'suspended') {
      await ctx.resume();
    }
    const source = ctx.createMediaStreamSource(stream);
    const gain = ctx.createGain();
    source.connect(gain);
    gain.connect(ctx.destination);
    entry = { stream, ctx, source, gain };
    tabBoosters.set(tabId, entry);
  }
  if (entry.ctx.state === 'suspended') {
    await entry.ctx.resume().catch(() => {});
  }
  entry.volume = Number.isFinite(volume) ? volume : 1.0;
  entry.muted = Boolean(muted);
  entry.gain.gain.value = entry.muted ? 0 : entry.volume;
  return { ok: true, active: true, volume: entry.volume, muted: entry.muted };
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg && msg.action === 'OFFSCREEN_TAB_GAIN_STATUS') {
    const entry = tabBoosters.get(msg.tabId);
    if (entry && entry.gain) {
      const savedVol = Number.isFinite(entry.volume) ? entry.volume : entry.gain.gain.value;
      const savedMuted = typeof entry.muted === 'boolean' ? entry.muted : (entry.gain.gain.value === 0);
      sendResponse({ active: true, volume: savedVol, muted: savedMuted });
    } else {
      sendResponse({ active: false, volume: 1.0, muted: false });
    }
    return true;
  }
  if (msg && msg.action === 'OFFSCREEN_TAB_GAIN') {
    setOffscreenTabGain(msg)
      .then((res) => sendResponse(res))
      .catch((e) => sendResponse({ ok: false, error: String(e && e.message ? e.message : e) }));
    return true;
  }
  if (msg && msg.action === 'OFFSCREEN_TAB_GAIN_STOP') {
    const entry = tabBoosters.get(msg.tabId);
    if (entry) {
      try { entry.stream.getTracks().forEach((t) => t.stop()); } catch (_) {}
      try { entry.ctx.close(); } catch (_) {}
      tabBoosters.delete(msg.tabId);
    }
    sendResponse({ ok: true });
    return true;
  }
  if (!msg || (msg.action !== 'OFFSCREEN_BUILD_BLOB' && msg.action !== 'OFFSCREEN_BUILD_SINGLE_CHUNKS')) return;
  (async () => {
    const { sessionId, total, hasInit, mimeType } = msg;
    const db = await openSegDb();
    const keysToClean = [];

    try {
      if (msg.action === 'OFFSCREEN_BUILD_SINGLE_CHUNKS') {
        const urls = [];
        const indices = Array.isArray(msg.indices) ? msg.indices : [];
        if (hasInit) {
          const initKey = `${sessionId}_init`;
          keysToClean.push(initKey);
          const initBuf = await idbGet(db, initKey);
          if (initBuf) {
            const bUrl = URL.createObjectURL(new Blob([initBuf], { type: 'application/octet-stream' }));
            urls.push({ isInit: true, index: 0, url: bUrl });
          }
        }
        for (let i = 0; i < total; i++) {
          const k = `${sessionId}_${i}`;
          keysToClean.push(k);
          const buf = await idbGet(db, k);
          if (buf) {
            const bUrl = URL.createObjectURL(new Blob([buf], { type: mimeType || 'video/mp2t' }));
            urls.push({ isInit: false, index: indices[i] || (i + 1), url: bUrl });
          }
        }
        await idbDeleteKeys(db, keysToClean);
        setTimeout(() => {
          urls.forEach((u) => { try { URL.revokeObjectURL(u.url); } catch (_) {} });
        }, 120000);
        sendResponse({ ok: true, items: urls });
        return;
      }

      const parts = [];
      if (hasInit) {
        const initKey = `${sessionId}_init`;
        keysToClean.push(initKey);
        const initBuf = await idbGet(db, initKey);
        if (initBuf) parts.push(initBuf);
      }
      for (let i = 0; i < total; i++) {
        const k = `${sessionId}_${i}`;
        keysToClean.push(k);
        const buf = await idbGet(db, k);
        if (buf) parts.push(buf);
      }
      const blob = new Blob(parts, { type: mimeType || 'video/mp2t' });
      const blobUrl = URL.createObjectURL(blob);
      await idbDeleteKeys(db, keysToClean);
      setTimeout(() => {
        try { URL.revokeObjectURL(blobUrl); } catch (_) {}
      }, 120000);
      sendResponse({ ok: true, blobUrl });
    } catch (e) {
      await idbDeleteKeys(db, keysToClean).catch(() => {});
      sendResponse({ ok: false, error: String(e && e.message ? e.message : e) });
    } finally {
      try { db.close(); } catch (_) {}
    }
  })();
  return true;
});
