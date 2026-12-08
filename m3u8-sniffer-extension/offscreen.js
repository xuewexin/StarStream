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

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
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
