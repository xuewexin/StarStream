// popup.js - CatCatch Pro Modern Minimalist Controller
// 支持：仅抓取整个完整视频、页面消失自动刷新清除、本地活跃代理自动对齐、分片文件夹管理
(function () {
  'use strict';

  // 精确分片识别：m3u8/mpd 清单永远放行，避免误杀深层高画质地址
  const PLAYLIST_REGEX = /\.(m3u8|mpd)(\?|#|$)/i;
  const SEGMENT_REGEX = /\.(ts|m4s|m4v|mp2t|cmfv|cmfa|vtt|srt|ass|key)(\?|#|$)/i;
  function isBiliDashUrl(url) {
    if (!url) return false;
    return /(bilivideo\.(com|cn)|hdslb\.com|\/upgcxcode\/|\bgen=playurlv3\b|\b\d{6,14}-\d+-\d+\.m4s\b)/i.test(url);
  }
  function isDouyinVodUrl(url) {
    if (!url) return false;
    return /(douyinvod\.com|bytevcloudvod\.com|(?:douyin|iesdouyin|snssdk)\.com\/aweme\/v\d+\/play)/i.test(url);
  }
  function isFragmentUrl(url) {
    if (!url) return true;
    const clean = String(url).split('#')[0];
    if (PLAYLIST_REGEX.test(clean)) return false;
    if (isBiliDashUrl(clean)) return false; // B站音视频完整轨放行！
    if (/(^|\/)(init\.mp4|init\.m4s)$/i.test(clean.split('?')[0])) return true;
    if (/(^|\/)(segment|chunk|frag|seg|part)[-_.]?\d+\.(ts|m4s|mp4|m4v)/i.test(clean)) return true;
    if (isDouyinVodUrl(clean)) return false; // 抖音音视频独立轨放行！
    if (SEGMENT_REGEX.test(clean)) return true;
    return false;
  }

  let currentCategory = 'all';
  let currentScope = 'current'; // 'current': 仅当前网页 | 'all': 全部仍打开网页
  let currentActiveTabId = -1;
  let currentActiveTabUrl = '';
  let liveTabIds = new Set();
  let searchKeyword = '';
  let mediaList = [];
  let selectedIds = new Set();
  let clientOnline = false;
  let clientPort = 18910;
  let activeHls = null;
  let currentPreviewItem = null;
  const PREVIEW_RULE_ID = 20001;
  const expandedConfigState = new Map();
  let detectedProxy = { mode: 'system', proxyUrl: '', label: '跟随系统代理' };
  let clientDetectedProxies = [];
  let clientEffectiveProxy = '';
  let clientTempDir = 'Temp_Segments';
  let activeTabTitleCandidates = [];

  function toBase64(str) {
    if (!str) return '';
    try {
      return btoa(unescape(encodeURIComponent(str)));
    } catch (e) {
      return btoa(str);
    }
  }

  // DOM 元素引用
  const mediaListContainer = document.getElementById('mediaListContainer');
  const emptyPlaceholder = document.getElementById('emptyPlaceholder');
  const clientStatusBadge = document.getElementById('clientStatusBadge');
  const clientStatusText = document.getElementById('clientStatusText');
  const selectAllCheckbox = document.getElementById('selectAllCheckbox');
  const searchInput = document.getElementById('searchInput');
  const batchBar = document.getElementById('batchBar');
  const batchCountText = document.getElementById('batchCountText');
  const previewModal = document.getElementById('previewModal');
  const previewVideo = document.getElementById('previewVideo');
  const previewAudio = document.getElementById('previewAudio');
  const previewTitle = document.getElementById('previewTitle');
  const settingsPanel = document.getElementById('settingsPanel');
  const fragmentsModal = document.getElementById('fragmentsModal');

  function applyI18nUI() {
    if (typeof ExtI18n === 'undefined') return;
    const t = ExtI18n.t;
    const el = (id) => document.getElementById(id);

    if (el('brandTitle')) el('brandTitle').textContent = t('brand_title');
    if (el('clientStatusText')) el('clientStatusText').textContent = clientOnline ? t('status_online') : t('status_offline');
    if (el('btnResniff')) el('btnResniff').title = typeof ExtI18n !== 'undefined' ? (ExtI18n.t('tip_resniff') || '重新嗅探 / 深度扫描当前网页视频') : '重新嗅探 / 深度扫描当前网页视频';
    if (el('btnFragments')) el('btnFragments').title = t('tip_fragments');
    if (el('btnSettings')) el('btnSettings').title = t('tip_settings');
    if (el('btnClear')) el('btnClear').title = t('tip_clear');
    if (el('btnLang')) el('btnLang').title = t('tip_lang');

    if (el('scopeCurrentTab')) el('scopeCurrentTab').textContent = t('scope_current');
    if (el('scopeAllTabs')) el('scopeAllTabs').textContent = t('scope_all');
    if (el('btnSeriesLabel')) el('btnSeriesLabel').textContent = t('scope_series_crawl');
    if (el('btnSeriesCrawl')) el('btnSeriesCrawl').title = t('tip_series_crawl');
    if (el('abnormalBadge')) el('abnormalBadge').textContent = t('abnormal_badge');
    if (el('btnOpenVerificationPage')) el('btnOpenVerificationPage').textContent = t('btn_open_verify');
    if (el('btnSyncAndResume')) el('btnSyncAndResume').textContent = t('btn_sync_resume');
    if (el('lblFragDir')) el('lblFragDir').textContent = t('frag_dir_label');
    if (el('previewInlineBtn')) el('previewInlineBtn').textContent = t('preview_inline');
    if (el('previewRawBtn')) el('previewRawBtn').textContent = t('preview_raw');
    if (el('seriesModalTitle')) el('seriesModalTitle').textContent = t('series_modal_title');
    if (el('btnSeriesAll')) el('btnSeriesAll').textContent = t('series_all');
    if (el('btnSeriesNone')) el('btnSeriesNone').textContent = t('series_none');
    if (el('btnSeriesAfter')) el('btnSeriesAfter').textContent = t('series_after');
    if (el('btnSeriesRange')) el('btnSeriesRange').textContent = t('series_range');
    if (el('btnSeriesRescan')) el('btnSeriesRescan').textContent = t('series_rescan');
    if (el('lblSeriesSubdir')) el('lblSeriesSubdir').textContent = t('series_subdir');
    if (el('lblSeriesPrefix')) el('lblSeriesPrefix').textContent = t('series_prefix');

    const tabAll = document.querySelector('.tab-item[data-cat="all"]');
    if (tabAll && tabAll.childNodes[0]) tabAll.childNodes[0].textContent = t('tab_all') + ' ';
    const tabM3u8 = document.querySelector('.tab-item[data-cat="m3u8"]');
    if (tabM3u8 && tabM3u8.childNodes[0]) tabM3u8.childNodes[0].textContent = t('tab_stream') + ' ';
    const tabVideo = document.querySelector('.tab-item[data-cat="video"]');
    if (tabVideo && tabVideo.childNodes[0]) tabVideo.childNodes[0].textContent = t('tab_video') + ' ';
    const tabAudio = document.querySelector('.tab-item[data-cat="audio"]');
    if (tabAudio && tabAudio.childNodes[0]) tabAudio.childNodes[0].textContent = t('tab_audio') + ' ';
    const tabOther = document.querySelector('.tab-item[data-cat="other"]');
    if (tabOther && tabOther.childNodes[0]) tabOther.childNodes[0].textContent = t('tab_other') + ' ';

    const selAllLabel = document.querySelector('.search-bar label:nth-child(1)');
    if (selAllLabel && selAllLabel.childNodes.length > 1) {
      selAllLabel.childNodes[selAllLabel.childNodes.length - 1].textContent = ' ' + t('select_all');
    }
    const filterAdsLabel = document.querySelector('.search-bar label:nth-child(2)');
    if (filterAdsLabel && filterAdsLabel.childNodes.length > 1) {
      filterAdsLabel.title = t('filter_ads');
      filterAdsLabel.childNodes[filterAdsLabel.childNodes.length - 1].textContent = ' ' + t('filter_ads');
    }

    if (el('searchInput')) el('searchInput').placeholder = t('search_placeholder');
    if (el('btnBatchPush')) el('btnBatchPush').textContent = t('batch_push');
    if (el('btnBatchCopy')) el('btnBatchCopy').textContent = t('batch_copy');
    if (el('btnBatchCopyB64')) el('btnBatchCopyB64').textContent = t('batch_copy_b64');
    if (el('btnBatchDelete')) el('btnBatchDelete').textContent = t('batch_delete');

    const emptyTitle = document.querySelector('.empty-title');
    if (emptyTitle) emptyTitle.textContent = t('empty_title');
    const emptyDesc = document.querySelector('.empty-desc');
    if (emptyDesc) emptyDesc.textContent = t('empty_desc');

    if (el('previewTitle')) el('previewTitle').textContent = t('btn_preview');
    const fragTitle = document.querySelector('#fragmentsModal .modal-title');
    if (fragTitle) fragTitle.textContent = t('frag_title');
    if (el('btnCleanAllFrags')) el('btnCleanAllFrags').textContent = t('btn_clean_all');
    if (el('btnRefreshFrags')) el('btnRefreshFrags').textContent = t('btn_refresh');
    if (el('btnCloseFrags')) el('btnCloseFrags').textContent = t('btn_close');

    if (el('settingsTitle')) el('settingsTitle').textContent = t('settings_title');
    if (el('lblSettingLang')) el('lblSettingLang').textContent = t('setting_lang');
    if (el('lblSettingPort')) el('lblSettingPort').textContent = t('setting_port');
    if (el('lblSettingMinSize')) el('lblSettingMinSize').textContent = t('setting_min_size');
    if (el('lblSettingFilterFrags')) {
      const span = el('lblSettingFilterFrags').querySelector('span');
      if (span) span.innerHTML = `<strong>${t('setting_filter_frags')}</strong>`;
    }
    if (el('lblSettingAutoPurge')) {
      const span = el('lblSettingAutoPurge').querySelector('span');
      if (span) span.innerHTML = `<strong>${t('setting_auto_purge')}</strong>`;
    }
    if (el('lblSettingAutoPush')) {
      const span = el('lblSettingAutoPush').querySelector('span');
      if (span) span.textContent = t('setting_auto_push');
    }
    if (el('helpTitle')) el('helpTitle').textContent = t('setting_help_title');
    if (el('helpDesc')) el('helpDesc').textContent = t('setting_help_desc');
    if (el('saveSettingsBtn')) el('saveSettingsBtn').textContent = t('btn_save_settings');
    updateBatchBar();
    updateProxyTips();
  }

  function initLanguageUI() {
    if (typeof ExtI18n === 'undefined') return;
    const langSelect = document.getElementById('settingLang');
    if (!langSelect) return;
    langSelect.innerHTML = '';
    const langs = ExtI18n.getSupportedLanguages();
    const cur = ExtI18n.getLang();
    for (const [code, name] of Object.entries(langs)) {
      const opt = document.createElement('option');
      opt.value = code;
      opt.textContent = name;
      if (code === cur) opt.selected = true;
      langSelect.appendChild(opt);
    }
    langSelect.onchange = (e) => {
      ExtI18n.setLang(e.target.value);
      applyI18nUI();
      checkClientStatus();
      renderList();
      syncLanguageToClient(e.target.value);
    };

    const btnLang = document.getElementById('btnLang');
    if (btnLang) {
      btnLang.onclick = () => {
        const langCodes = Object.keys(langs);
        const idx = langCodes.indexOf(ExtI18n.getLang());
        const nextLang = langCodes[(idx + 1) % langCodes.length];
        ExtI18n.setLang(nextLang);
        langSelect.value = nextLang;
        applyI18nUI();
        checkClientStatus();
        renderList();
        syncLanguageToClient(nextLang);
      };
    }
  }

  function syncLanguageToClient(langCode) {
    fetch(`http://127.0.0.1:${clientPort}/api/language`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ language: langCode })
    }).catch(() => {});
  }

  async function initPopup() {
    if (typeof ExtI18n !== 'undefined') {
      try {
        await ExtI18n.initLang();
        initLanguageUI();
        applyI18nUI();
      } catch (e) {}
    }
    try {
      await initTabTracking();
    } catch (e) {}

    if (currentActiveTabId >= 0) {
      chrome.action.setBadgeText({ tabId: currentActiveTabId, text: '' });
    }
    chrome.action.setBadgeText({ text: '' });

    try {
      bindEvents();
    } catch (e) {
      console.error('bindEvents error:', e);
    }
    try {
      bindTabLifecycleListeners();
    } catch (e) {}

    try {
      chrome.runtime.sendMessage({ action: 'DETECT_BROWSER_PROXY' }, (res) => {
        if (res) {
          detectedProxy = res;
          updateProxyTips();
        }
      });
    } catch (e) {}

    // 立即渲染已捕获的媒体记录，不阻塞等待网络响应
    try {
      loadAndRenderMedia();
    } catch (e) {}

    try {
      chrome.runtime.sendMessage({ action: 'PURGE_CLOSED_TABS' }, () => {
        loadAndRenderMedia();
      });
    } catch (e) {}

    try {
      await loadSettings();
    } catch (e) {}


    try {
      checkClientStatus(); // 异步探测客户端，更新在线状态标记
      checkAbnormalAccessReports(); // 监测是否存在待人工认证的异常风控
      probeActiveTabSeriesQuietly(); // 静默探测当前页是否存在同系列合集
      probeActiveTabTitleCandidates(); // 抓取当前网页多来源候选标题
      syncPagePlaybackStateFromTab();
      if (currentActiveTabId >= 0 && /(?:douyin|iesdouyin)\.com/i.test(currentActiveTabUrl || '')) {
        chrome.tabs.sendMessage(currentActiveTabId, { action: 'RESNIFF_ACTIVE_TAB' }, () => { void chrome.runtime.lastError; });
      }
    } catch (e) {}

    chrome.storage.onChanged.addListener((changes, area) => {
      if (area === 'local' && changes.mediaList) {
        mediaList = (changes.mediaList.newValue || []).filter((it) => !isFragmentUrl(it.url));
        renderList();
        updateCategoryCounts();
      }
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initPopup);
  } else {
    initPopup();
  }

  async function initTabTracking() {
    return new Promise((resolve) => {
      chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
        if (tabs && tabs[0]) {
          currentActiveTabId = tabs[0].id;
          currentActiveTabUrl = tabs[0].url || '';
        }
        chrome.tabs.query({}, (allTabs) => {
          liveTabIds = new Set((allTabs || []).map((t) => t.id));
          resolve();
        });
      });
    });
  }

  function bindTabLifecycleListeners() {
    chrome.tabs.onActivated.addListener(async (activeInfo) => {
      currentActiveTabId = activeInfo.tabId;
      try {
        const tab = await chrome.tabs.get(activeInfo.tabId);
        if (tab) currentActiveTabUrl = tab.url || '';
      } catch (e) {}
      await refreshLiveTabs();
      if (currentScope === 'current') {
        renderList();
        updateCategoryCounts();
      }
    });

    chrome.tabs.onUpdated.addListener(async (tabId, changeInfo) => {
      if (changeInfo.status === 'loading') {
        await refreshLiveTabs();
        loadAndRenderMedia();
      }
    });

    chrome.tabs.onRemoved.addListener(async (tabId) => {
      liveTabIds.delete(tabId);
      loadAndRenderMedia();
    });
  }

  async function refreshLiveTabs() {
    return new Promise((resolve) => {
      chrome.tabs.query({}, (tabs) => {
        liveTabIds = new Set((tabs || []).map((t) => t.id));
        resolve();
      });
    });
  }

  function bindEvents() {
    const t = typeof ExtI18n !== 'undefined' ? ExtI18n.t : (k => k);

    document.querySelectorAll('.category-tabs .tab-item').forEach((tab) => {
      tab.addEventListener('click', (e) => {
        document.querySelectorAll('.category-tabs .tab-item').forEach((el) => el.classList.remove('active'));
        e.currentTarget.classList.add('active');
        currentCategory = e.currentTarget.getAttribute('data-cat');
        renderList();
      });
    });

    const btnScopeCurrent = document.getElementById('scopeCurrentTab');
    const btnScopeAll = document.getElementById('scopeAllTabs');

    btnScopeCurrent.addEventListener('click', () => {
      currentScope = 'current';
      btnScopeCurrent.classList.add('active');
      btnScopeAll.classList.remove('active');
      renderList();
      updateCategoryCounts();
    });

    btnScopeAll.addEventListener('click', () => {
      currentScope = 'all';
      btnScopeAll.classList.add('active');
      btnScopeCurrent.classList.remove('active');
      renderList();
      updateCategoryCounts();
    });

    searchInput.addEventListener('input', (e) => {
      searchKeyword = e.target.value.trim().toLowerCase();
      renderList();
    });

    selectAllCheckbox.addEventListener('change', (e) => {
      const checked = e.target.checked;
      const filtered = getFilteredMedia();
      if (checked) {
        filtered.forEach((it) => selectedIds.add(it.id));
      } else {
        selectedIds.clear();
      }
      renderList();
      updateBatchBar();
    });

    document.getElementById('filterAdsCheckbox').addEventListener('change', () => {
      renderList();
      updateCategoryCounts();
    });

    document.getElementById('btnClear').addEventListener('click', async () => {
      mediaList = [];
      selectedIds.clear();
      await chrome.storage.local.set({ mediaList: [] });
      chrome.action.setBadgeText({ text: '' });
      renderList();
      updateCategoryCounts();
      updateBatchBar();
    });

    document.getElementById('btnFragments').addEventListener('click', () => {
      openFragmentsModal();
    });
    const closeFragsBtn = document.getElementById('closeFragmentsBtn') || document.getElementById('closeFragsBtn');
    if (closeFragsBtn) {
      closeFragsBtn.addEventListener('click', () => {
        fragmentsModal.classList.add('hidden');
      });
    }
    document.getElementById('btnRefreshFrags').addEventListener('click', () => {
      loadFragmentsStatus();
    });
    document.getElementById('btnCleanAllFrags').addEventListener('click', () => {
      cleanAllFragments();
    });
    const btnSelectLocalSegs = document.getElementById('btnSelectLocalSegs');
    const localSegFilesInput = document.getElementById('localSegFilesInput');
    if (btnSelectLocalSegs && localSegFilesInput) {
      btnSelectLocalSegs.addEventListener('click', () => {
        localSegFilesInput.value = '';
        localSegFilesInput.click();
      });
      localSegFilesInput.addEventListener('change', (e) => {
        const files = Array.from(e.target.files || []);
        if (files.length > 0) {
          uploadAndMergeLocalSegmentFiles(files);
        }
      });
    }

    bindSegmentModalEvents();

    document.getElementById('btnBatchPush').addEventListener('click', async () => {
      const selectedItems = mediaList.filter((it) => selectedIds.has(it.id));
      if (!selectedItems.length) return;

      const btn = document.getElementById('btnBatchPush');
      btn.textContent = t('cap_pushing', '推送中...');
      btn.disabled = true;

      if (chrome.cookies) {
        for (const it of selectedItems) {
          if (!it.cookie) {
            try {
              const u = it.pageUrl || it.referer || it.url;
              const dom = new URL(u).hostname;
              const cks = await chrome.cookies.getAll({ domain: dom });
              if (cks && cks.length > 0) {
                it.cookie = cks.map(c => `${c.name}=${c.value}`).join('; ');
              }
            } catch (e) {}
          }
        }
      }

      const tasks = selectedItems.map((it) => {
        const ref = it.referer || it.pageUrl || '';
        let orig = '';
        if (ref) {
          try { orig = new URL(ref).origin; } catch (e) {}
        }
        const ua = it.userAgent || navigator.userAgent;
        const isEdge = /Edg\//i.test(ua);
        const browserName = isEdge ? "Edge" : (/Firefox\//i.test(ua) ? "Firefox" : "Chrome");

        return {
          url: it.url,
          audioUrl: it.audioUrl || '',
          title: it.pageTitle || 'video',
          saveName: it.pageTitle || 'video',
          mediaType: it.mediaType,
          resolution: getItemResolution(it),
          duration: it.duration || 0,
          referer: ref,
          pageUrl: it.pageUrl || ref,
          browserName: browserName,
          userAgent: ua,
          headers: {
            Referer: ref,
            Origin: orig,
            'User-Agent': ua,
            Cookie: it.cookie || ''
          },
          baseUrl: it.baseUrl || ''
        };
      });

      tasks.forEach((task) => {
        Object.keys(task.headers || {}).forEach((k) => {
          if (!task.headers[k]) delete task.headers[k];
        });
      });

      let pushed = false;
      try {
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), 2500);
        const resp = await fetch(`http://127.0.0.1:${clientPort}/api/tasks`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(tasks),
          signal: controller.signal
        });
        clearTimeout(timer);
        if (resp && resp.ok) {
          pushed = true;
          btn.textContent = t('pushed_count', tasks.length);
          setTimeout(() => {
            btn.textContent = t('batch_push', '批量推送到客户端');
            btn.disabled = false;
          }, 2000);
          return;
        }
      } catch (err) {}

      if (!pushed) {
        chrome.runtime.sendMessage({ action: 'PUSH_TO_CLIENT', data: tasks }, (res) => {
          const ok = !!(res && res.success);
          btn.textContent = ok ? t('pushed_count', tasks.length) : t('status_offline', '客户端离线');
          setTimeout(() => {
            btn.textContent = t('batch_push', '批量推送到客户端');
            btn.disabled = false;
          }, 2000);
        });
      }
    });

    document.getElementById('btnBatchCopy').addEventListener('click', () => {
      const selectedItems = mediaList.filter((it) => selectedIds.has(it.id));
      const urls = selectedItems.map((it) => it.url).join('\n');
      navigator.clipboard.writeText(urls).then(() => {
        const btn = document.getElementById('btnBatchCopy');
        btn.textContent = t('cap_copied_link', '已复制原链');
        setTimeout(() => (btn.textContent = t('batch_copy', '复制原链')), 1500);
      });
    });

    const batchCopyB64Btn = document.getElementById('btnBatchCopyB64');
    if (batchCopyB64Btn) {
      batchCopyB64Btn.addEventListener('click', () => {
        const selectedItems = mediaList.filter((it) => selectedIds.has(it.id));
        const urls = selectedItems.map((it) => toBase64(it.url)).join('\n');
        navigator.clipboard.writeText(urls).then(() => {
          batchCopyB64Btn.textContent = t('cap_copied_b64', '已复制Base64');
          setTimeout(() => (batchCopyB64Btn.textContent = t('batch_copy_b64', '复制Base64')), 1500);
        });
      });
    }

    document.getElementById('btnBatchDelete').addEventListener('click', async () => {
      mediaList = mediaList.filter((it) => !selectedIds.has(it.id));
      selectedIds.clear();
      await chrome.storage.local.set({ mediaList });
      renderList();
      updateCategoryCounts();
      updateBatchBar();
    });

    document.getElementById('closePreviewBtn').addEventListener('click', closePreviewModal);
    previewModal.addEventListener('click', (e) => {
      if (e.target === previewModal) closePreviewModal();
    });

    const previewInlineBtn = document.getElementById('previewInlineBtn');
    if (previewInlineBtn) {
      previewInlineBtn.addEventListener('click', () => {
        if (currentPreviewItem) {
          chrome.runtime.sendMessage({ action: 'INJECT_HLS_PLAYER', data: currentPreviewItem }, (res) => {
            const t = typeof ExtI18n !== 'undefined' ? ExtI18n.t : (k => k);
            const statusEl = document.getElementById('previewStatus');
            if (res && res.success) {
              if (statusEl) statusEl.innerHTML = `<span style="color:#22c55e;">${t('preview_inline_ok')}</span>`;
            } else {
              if (statusEl) statusEl.innerHTML = `<span style="color:#ef4444;">${t('preview_inline_err')}</span>`;
            }
          });
        }
      });
    }

    const previewRawBtn = document.getElementById('previewRawBtn');
    if (previewRawBtn) {
      previewRawBtn.addEventListener('click', () => {
        if (currentPreviewItem && currentPreviewItem.url) {
          window.open(currentPreviewItem.url, '_blank');
        }
      });
    }

    const btnResniff = document.getElementById('btnResniff');
    if (btnResniff) {
      btnResniff.addEventListener('click', () => {
        triggerResniff();
      });
    }

    bindPlaybackControls();

    document.getElementById('btnSettings').addEventListener('click', () => {
      settingsPanel.classList.remove('hidden');
    });
    settingsPanel.addEventListener('click', (e) => {
      if (e.target === settingsPanel) settingsPanel.classList.add('hidden');
    });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && !settingsPanel.classList.contains('hidden')) {
        settingsPanel.classList.add('hidden');
      }
    });
    document.getElementById('closeSettingsBtn').addEventListener('click', () => {
      settingsPanel.classList.add('hidden');
    });
    document.getElementById('saveSettingsBtn').addEventListener('click', saveSettings);

    // 同系列 / 合集爬取模态事件绑定
    const seriesModal = document.getElementById('seriesModal');
    const btnSeriesCrawl = document.getElementById('btnSeriesCrawl');
    if (btnSeriesCrawl && seriesModal) {
      btnSeriesCrawl.addEventListener('click', () => openSeriesModal());
      document.getElementById('closeSeriesBtn').addEventListener('click', () => seriesModal.classList.add('hidden'));
      seriesModal.addEventListener('click', (e) => {
        if (e.target === seriesModal) seriesModal.classList.add('hidden');
      });
      document.getElementById('btnSeriesAll').addEventListener('click', () => setSeriesAllChecked(true));
      document.getElementById('btnSeriesNone').addEventListener('click', () => setSeriesAllChecked(false));
      document.getElementById('btnSeriesAfter').addEventListener('click', () => selectSeriesFromCurrent());
      document.getElementById('btnSeriesRange').addEventListener('click', () => applySeriesRange());
      document.getElementById('btnSeriesRescan').addEventListener('click', () => scanAndRenderSeries(true));
      document.getElementById('btnSeriesDownload').addEventListener('click', () => submitSeriesDownload());
    }
  }

  let currentDetectedSeries = null;

  async function probeActiveTabTitleCandidates() {
    try {
      const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
      const activeTab = tabs && tabs[0];
      if (!activeTab || !activeTab.id || !activeTab.url || !activeTab.url.startsWith('http')) return;
      const sendTitleMsg = (streamUrl = '') => new Promise((resolve) => {
        chrome.tabs.sendMessage(activeTab.id, { action: 'GET_ACTIVE_VIDEO_TITLE', streamUrl }, (res) => {
          if (chrome.runtime.lastError || !res) resolve(null);
          else resolve(res);
        });
      });

      const pageRes = await sendTitleMsg('');
      if (pageRes) {
        const cands = Array.isArray(pageRes.candidates) ? pageRes.candidates.filter(Boolean) : [];
        if (pageRes.title && !cands.includes(pageRes.title)) cands.unshift(pageRes.title);
        if (cands.length > 0) activeTabTitleCandidates = cands;
      }

      // 针对多视频网页：对尚未精确绑定专属标题的条目，按各自 streamUrl 单独向页面请求专属标题，避免全部变成同一个标题
      const targets = mediaList.filter((it) => (it.tabId === activeTab.id || it.pageUrl === activeTab.url)).slice(0, 12);
      let updated = false;
      for (const it of targets) {
        let itemCands = [];
        let matchedSpec = Boolean(it.titleMatched);
        if (!it.titleMatched) {
          const itemRes = await sendTitleMsg(it.url);
          if (itemRes) {
            itemCands = Array.isArray(itemRes.candidates) ? itemRes.candidates.filter(Boolean) : [];
            if (itemRes.title && !itemCands.includes(itemRes.title)) itemCands.unshift(itemRes.title);
            if (itemRes.matchedSpecific && itemRes.title) {
              it.pageTitle = itemRes.title;
              it.titleMatched = true;
              matchedSpec = true;
              updated = true;
            }
          }
        }
        const fallbackCands = itemCands.length > 0 ? itemCands : activeTabTitleCandidates;
        const existing = Array.isArray(it.titleCandidates) ? it.titleCandidates : [];
        const merged = matchedSpec && itemCands.length > 0
          ? [...itemCands, ...existing]
          : [...existing, ...fallbackCands];
        const dedup = [];
        merged.forEach((c) => { if (c && !dedup.includes(c)) dedup.push(c); });
        const nextCands = dedup.slice(0, 12);
        if (JSON.stringify(nextCands) !== JSON.stringify(existing)) {
          it.titleCandidates = nextCands;
          updated = true;
        }
        const cardEl = mediaListContainer.querySelector(`.media-card[data-id="${it.id}"]`);
        if (cardEl) {
          const sel = cardEl.querySelector('.card-title-select');
          const inp = cardEl.querySelector('.card-title-input');
          if (sel && inp) {
            if (matchedSpec && it.pageTitle) inp.value = it.pageTitle;
            populateTitleSelectOptions(sel, it.titleCandidates, inp.value.trim());
          }
        }
      }
      if (updated) chrome.storage.local.set({ mediaList });
    } catch (e) {}
  }

  function populateTitleSelectOptions(selEl, candidates, currentVal) {
    if (!selEl) return;
    selEl.innerHTML = '';
    const list = [];
    if (currentVal && !candidates.includes(currentVal)) list.push(currentVal);
    candidates.forEach((c) => { if (c && !list.includes(c)) list.push(c); });
    if (list.length <= 1) {
      selEl.classList.add('hidden');
      return;
    }
    selEl.classList.remove('hidden');
    list.forEach((c, idx) => {
      const opt = document.createElement('option');
      opt.value = c;
      opt.textContent = idx === 0 ? `★ 默认推荐: ${c}` : `备选标题 ${idx}: ${c}`;
      if (c === currentVal) opt.selected = true;
      selEl.appendChild(opt);
    });
  }

  async function probeActiveTabSeriesQuietly() {
    try {
      const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
      const activeTab = tabs && tabs[0];
      if (!activeTab || !activeTab.id || !activeTab.url || !activeTab.url.startsWith('http')) return;
      chrome.tabs.sendMessage(activeTab.id, { action: 'SCAN_SERIES_LIST' }, (res) => {
        if (chrome.runtime.lastError) return;
        const badge = document.getElementById('seriesCountBadge');
        if (res && res.success && res.series && res.series.has_series && badge) {
          currentDetectedSeries = res.series;
          badge.textContent = res.series.total;
          badge.classList.remove('hidden');
        }
      });
    } catch (e) {}
  }

  async function openSeriesModal() {
    const modal = document.getElementById('seriesModal');
    if (!modal) return;
    modal.classList.remove('hidden');
    await scanAndRenderSeries(false);
  }

  async function scanAndRenderSeries(forceRescan) {
    const titleEl = document.getElementById('seriesTitleDisplay');
    const metaEl = document.getElementById('seriesMetaDisplay');
    const listBox = document.getElementById('seriesListContainer');
    const dlBtn = document.getElementById('btnSeriesDownload');

    const t = typeof ExtI18n !== 'undefined' ? ExtI18n.t : (k => k);
    titleEl.textContent = t('series_scanning');
    metaEl.textContent = t('series_meta_hint');
    listBox.innerHTML = `<div class="series-loading">${t('series_loading')}</div>`;
    dlBtn.disabled = true;

    const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
    const activeTab = tabs && tabs[0];
    if (!activeTab || !activeTab.url || !activeTab.url.startsWith('http')) {
      titleEl.textContent = t('series_unsupported');
      listBox.innerHTML = `<div class="series-empty">${t('series_unsupported_desc')}</div>`;
      return;
    }

    const pageUrl = activeTab.url;
    let cookieStr = '';
    if (chrome.cookies) {
      try {
        const dom = new URL(pageUrl).hostname;
        const cks = await chrome.cookies.getAll({ domain: dom });
        if (cks && cks.length) cookieStr = cks.map(c => `${c.name}=${c.value}`).join('; ');
      } catch (e) {}
    }

    // 1. 并发尝试页面 DOM 扫描与桌面端后端解析引擎 (/api/series/parse)
    const domPromise = new Promise((resolve) => {
      chrome.tabs.sendMessage(activeTab.id, { action: 'SCAN_SERIES_LIST' }, (res) => {
        if (chrome.runtime.lastError || !res || !res.success) resolve(null);
        else resolve(res.series);
      });
    });

    const apiPromise = (async () => {
      try {
        const controller = new AbortController();
        const tmr = setTimeout(() => controller.abort(), 7500);
        const resp = await fetch(`http://127.0.0.1:${clientPort}/api/series/parse`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ url: pageUrl, cookie: cookieStr, userAgent: navigator.userAgent }),
          signal: controller.signal
        });
        clearTimeout(tmr);
        if (resp && resp.ok) {
          const data = await resp.json();
          if (data && data.success && data.series) return data.series;
        }
      } catch (e) {}
      return null;
    })();

    const [domSeries, apiSeries] = await Promise.all([domPromise, apiPromise]);

    // 后端结构化 API（含 B站 cid/bvid/音频sid 等直达字段）优先，DOM 作为通用网站强力补全
    let chosen = null;
    if (apiSeries && apiSeries.episodes && apiSeries.episodes.length > 1) {
      chosen = apiSeries;
    } else if (domSeries && domSeries.episodes && domSeries.episodes.length > 1) {
      chosen = domSeries;
    }

    currentDetectedSeries = chosen;
    const badge = document.getElementById('seriesCountBadge');

    if (!chosen || !chosen.episodes || chosen.episodes.length < 2) {
      titleEl.textContent = t('series_none_found');
      metaEl.textContent = activeTab.title || pageUrl;
      listBox.innerHTML = `<div class="series-empty">${t('series_none_found_desc')}</div>`;
      if (badge) badge.classList.add('hidden');
      updateSeriesDownloadBtnCount();
      return;
    }

    if (badge) {
      badge.textContent = chosen.total || chosen.episodes.length;
      badge.classList.remove('hidden');
    }

    titleEl.textContent = chosen.series_title || activeTab.title || t('series_default_title');
    metaEl.textContent = t('series_found_meta', chosen.episodes.length);

    listBox.innerHTML = '';
    const curIdx = chosen.current_index || 0;
    chosen.episodes.forEach((ep, idx) => {
      const row = document.createElement('label');
      row.className = `series-ep-item ${idx === curIdx ? 'is-current' : ''}`;
      const dur = Number(ep.duration) || 0;
      const durTxt = dur > 0 ? `${String(Math.floor(dur / 60)).padStart(2, '0')}:${String(dur % 60).padStart(2, '0')}` : '';
      const curTag = idx === curIdx ? `<span style="color:#38bdf8;font-size:10px;font-weight:700;margin-left:4px;">${t('series_current_tag')}</span>` : '';
      row.innerHTML = `
        <input type="checkbox" class="series-ep-cb" data-idx="${idx}" checked>
        <span style="color:#64748b;font-size:11px;min-width:22px;">${String(ep.index || idx + 1).padStart(2, '0')}</span>
        <span class="series-ep-title" title="${escapeHtml(ep.title)}">${escapeHtml(ep.title)}${curTag}</span>
        ${durTxt ? `<span class="series-ep-dur">${durTxt}</span>` : ''}
      `;
      row.querySelector('.series-ep-cb').addEventListener('change', updateSeriesDownloadBtnCount);
      listBox.appendChild(row);
    });
    updateSeriesDownloadBtnCount();
  }

  function setSeriesAllChecked(checked) {
    document.querySelectorAll('#seriesListContainer .series-ep-cb').forEach((cb) => {
      cb.checked = checked;
    });
    updateSeriesDownloadBtnCount();
  }

  function selectSeriesFromCurrent() {
    const curIdx = (currentDetectedSeries && currentDetectedSeries.current_index) || 0;
    document.querySelectorAll('#seriesListContainer .series-ep-cb').forEach((cb, i) => {
      cb.checked = i >= curIdx;
    });
    updateSeriesDownloadBtnCount();
  }

  function applySeriesRange() {
    const t = typeof ExtI18n !== 'undefined' ? ExtI18n.t : (k => k);
    const val = (document.getElementById('seriesRangeInput').value || '').trim();
    const m = val.match(/^(\d+)\s*[-~到]\s*(\d+)$/);
    if (!m) {
      showToast(t('series_range_err'));
      return;
    }
    const start = Math.max(1, parseInt(m[1], 10)) - 1;
    const end = parseInt(m[2], 10) - 1;
    document.querySelectorAll('#seriesListContainer .series-ep-cb').forEach((cb, i) => {
      cb.checked = i >= start && i <= end;
    });
    updateSeriesDownloadBtnCount();
  }

  function updateSeriesDownloadBtnCount() {
    const t = typeof ExtI18n !== 'undefined' ? ExtI18n.t : (k => k);
    const dlBtn = document.getElementById('btnSeriesDownload');
    if (!dlBtn) return;
    const checkedCount = document.querySelectorAll('#seriesListContainer .series-ep-cb:checked').length;
    dlBtn.textContent = t('series_dl_btn', checkedCount);
    dlBtn.disabled = checkedCount === 0;
  }

  async function submitSeriesDownload() {
    const t = typeof ExtI18n !== 'undefined' ? ExtI18n.t : (k => k);
    if (!currentDetectedSeries || !currentDetectedSeries.episodes) return;
    const selected = [];
    document.querySelectorAll('#seriesListContainer .series-ep-cb:checked').forEach((cb) => {
      const idx = parseInt(cb.getAttribute('data-idx'), 10);
      if (currentDetectedSeries.episodes[idx]) {
        selected.push(currentDetectedSeries.episodes[idx]);
      }
    });
    if (!selected.length) return;

    const dlBtn = document.getElementById('btnSeriesDownload');
    dlBtn.disabled = true;
    dlBtn.textContent = t('series_submitting', selected.length);

    let cookieStr = '';
    const refUrl = currentDetectedSeries.page_url || currentActiveTabUrl || '';
    if (chrome.cookies && refUrl) {
      try {
        const dom = new URL(refUrl).hostname;
        const cks = await chrome.cookies.getAll({ domain: dom });
        if (cks && cks.length) cookieStr = cks.map(c => `${c.name}=${c.value}`).join('; ');
      } catch (e) {}
    }

    try {
      const resp = await fetch(`http://127.0.0.1:${clientPort}/api/series/download`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          seriesTitle: currentDetectedSeries.series_title || '合集系列',
          episodes: selected,
          createSubdir: document.getElementById('chkSeriesSubdir').checked,
          addIndexPrefix: document.getElementById('chkSeriesPrefix').checked,
          cookie: cookieStr,
          userAgent: navigator.userAgent,
          headers: {
            Referer: refUrl,
            'User-Agent': navigator.userAgent,
            Cookie: cookieStr
          }
        })
      });
      if (resp && resp.ok) {
        const resData = await resp.json();
        showToast(`✅ ${resData.message || `已提交 ${selected.length} 集连爬任务！`}`);
        document.getElementById('seriesModal').classList.add('hidden');
      } else {
        showToast('提交失败：请确认星流桌面客户端已启动');
      }
    } catch (e) {
      showToast('客户端离线，请先启动星流下载器客户端后重试！');
    } finally {
      updateSeriesDownloadBtnCount();
    }
  }

  async function triggerResniff() {
    const btn = document.getElementById('btnResniff');
    if (btn) btn.classList.add('spinning');
    try {
      const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
      if (tabs && tabs[0] && tabs[0].id) {
        chrome.tabs.sendMessage(tabs[0].id, { action: 'RESNIFF_ACTIVE_TAB' }, () => {
          if (chrome.runtime.lastError) {
            try {
              chrome.scripting.executeScript({
                target: { tabId: tabs[0].id },
                files: ['content_script.js']
              }).catch(() => {});
            } catch (e) {}
          }
        });
      }
    } catch (e) {}

    setTimeout(() => {
      loadAndRenderMedia();
    }, 350);

    setTimeout(() => {
      loadAndRenderMedia();
      if (btn) btn.classList.remove('spinning');
    }, 1200);
  }

  function handleClientStatusOnline(data) {
    clientOnline = true;
    clientStatusBadge.className = 'status-pill online';
    clientStatusText.textContent = typeof ExtI18n !== 'undefined' ? ExtI18n.t('status_online') : '客户端已连接';
    if (data.detected_proxies) clientDetectedProxies = data.detected_proxies;
    if (data.effective_proxy) clientEffectiveProxy = data.effective_proxy;
    if (data.temp_segments_dir) clientTempDir = data.temp_segments_dir;
    if (data.language && typeof ExtI18n !== 'undefined') {
      if (data.language !== ExtI18n.getLang()) {
        ExtI18n.setLang(data.language);
        initLanguageUI();
        applyI18nUI();
        renderList();
      }
    }
    updateProxyTips();
    checkAbnormalAccessReports();
  }

  function showToast(msg) {
    let tEl = document.getElementById('popupToast');
    if (!tEl) {
      tEl = document.createElement('div');
      tEl.id = 'popupToast';
      tEl.style.cssText = 'position:fixed;bottom:20px;left:50%;transform:translateX(-50%);background:#1e293b;border:1px solid #3875f6;color:#ffffff;padding:8px 16px;border-radius:6px;font-size:12px;z-index:99999;box-shadow:0 4px 12px rgba(0,0,0,0.5);pointer-events:none;transition:opacity 0.3s;';
      document.body.appendChild(tEl);
    }
    tEl.textContent = msg;
    tEl.style.opacity = '1';
    setTimeout(() => { tEl.style.opacity = '0'; }, 2500);
  }

  async function checkAbnormalAccessReports() {
    const banner = document.getElementById('abnormalAccessBanner');
    if (!banner) return;

    let reports = [];
    try {
      const resp = await fetch(`http://127.0.0.1:${clientPort}/api/browser/abnormal-access`, { method: 'GET', cache: 'no-store' });
      if (resp && resp.ok) {
        const data = await resp.json();
        if (data && data.reports) reports = data.reports;
      }
    } catch (e) {
      try {
        const stored = await chrome.storage.local.get(['activeAbnormalReports']);
        if (stored && stored.activeAbnormalReports) reports = stored.activeAbnormalReports;
      } catch (err) {}
    }

    if (reports && reports.length > 0) {
      const rep = reports[0];
      banner.classList.remove('hidden');
      const domEl = document.getElementById('abnormalDomain');
      const titEl = document.getElementById('abnormalTitle');
      const descEl = document.getElementById('abnormalDesc');
      const t = typeof ExtI18n !== 'undefined' ? ExtI18n.t : (k => k);
      if (domEl) domEl.textContent = rep.domain || '';
      if (titEl) titEl.textContent = rep.title ? `${rep.title} - ${t('abnormal_title')}` : t('abnormal_title');
      if (descEl) descEl.textContent = rep.reason || t('abnormal_desc');

      const btnOpen = document.getElementById('btnOpenVerificationPage');
      if (btnOpen) {
        btnOpen.onclick = async () => {
          const targetUrl = rep.verification_url || (rep.domain ? `https://${rep.domain}` : 'https://www.bilibili.com');
          chrome.tabs.query({}, (tabs) => {
            let found = null;
            if (rep.domain) {
              found = tabs.find((t) => t.url && t.url.includes(rep.domain));
            }
            if (found) {
              chrome.tabs.update(found.id, { active: true });
              if (found.windowId) chrome.windows.update(found.windowId, { focused: true });
            } else {
              chrome.tabs.create({ url: targetUrl });
            }
          });
        };
      }

      const btnSync = document.getElementById('btnSyncAndResume');
      if (btnSync) {
        btnSync.onclick = async () => {
          btnSync.disabled = true;
          btnSync.textContent = t('btn_syncing');
          try {
            if (rep.domain && chrome.cookies) {
              const cks = await chrome.cookies.getAll({ domain: rep.domain });
              if (cks && cks.length > 0) {
                const cookieStr = cks.map((c) => `${c.name}=${c.value}`).join('; ');
                await fetch(`http://127.0.0.1:${clientPort}/api/browser/cookies`, {
                  method: 'POST',
                  headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify({
                    domain: rep.domain,
                    cookie: cookieStr,
                    browserName: /Edg\//i.test(navigator.userAgent) ? 'Edge' : 'Chrome',
                    userAgent: navigator.userAgent
                  })
                });
              }
            }
            await fetch(`http://127.0.0.1:${clientPort}/api/browser/abnormal-access/resolve`, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ domain: rep.domain, task_id: rep.task_id })
            });
            await chrome.storage.local.remove(['activeAbnormalReports']);
            banner.classList.add('hidden');
            showToast(t('toast_sync_ok'));
          } catch (e) {
            showToast(t('toast_sync_err') + e.message);
          } finally {
            btnSync.disabled = false;
            btnSync.textContent = t('btn_sync_resume');
          }
        };
      }
    } else {
      banner.classList.add('hidden');
    }
  }

  async function checkClientStatus() {
    // 1. 直连 fetch 探测
    for (const host of ['127.0.0.1', 'localhost']) {
      try {
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), 3000);
        const resp = await fetch(`http://${host}:${clientPort}/api/status`, {
          method: 'GET',
          cache: 'no-store',
          signal: controller.signal
        });
        clearTimeout(timer);
        if (resp && resp.ok) {
          const data = await resp.json();
          handleClientStatusOnline(data);
          return;
        }
      } catch (e) {}
    }

    // 2. 兜底回退：通过后台 Service Worker 隧道查询
    try {
      const res = await new Promise((resolve) => {
        chrome.runtime.sendMessage({ action: 'CHECK_CLIENT_STATUS' }, (resp) => {
          resolve(chrome.runtime.lastError ? null : resp);
        });
      });
      if (res && res.online && res.data) {
        handleClientStatusOnline(res.data);
        return;
      }
    } catch (e) {}

    clientOnline = false;
    clientStatusBadge.className = 'status-pill offline';
    clientStatusText.textContent = typeof ExtI18n !== 'undefined' ? ExtI18n.t('status_offline') : '客户端离线';
    clientStatusBadge.onclick = () => {
      settingsPanel.classList.remove('hidden');
    };
  }

  async function openFragmentsModal() {
    fragmentsModal.classList.remove('hidden');
    document.getElementById('fragDirPath').textContent = clientTempDir || 'Temp_Segments';
    loadFragmentsStatus();
  }

  async function loadFragmentsStatus() {
    const statsEl = document.getElementById('fragStats');
    const container = document.getElementById('fragListContainer');
    const t = typeof ExtI18n !== 'undefined' ? ExtI18n.t : (k => k);
    statsEl.textContent = t('frag_loading');
    container.innerHTML = '<div style="color:#71717a; text-align:center; padding:10px;">...</div>';

    try {
      const res = await fetch(`http://127.0.0.1:${clientPort}/api/fragments`, { method: 'GET' });
      if (!res.ok) throw new Error();
      const data = await res.json();
      statsEl.textContent = `${t('frag_count')} ${data.folder_count} | ${t('frag_size')} ${data.total_size_formatted}`;

      if (data.folders.length === 0) {
        container.innerHTML = `<div style="color:#10b981; text-align:center; padding:20px 10px;">${t('frag_empty')}</div>`;
        return;
      }

      container.innerHTML = '';
      data.folders.forEach((f) => {
        const item = document.createElement('div');
        item.className = 'frag-item';
        item.innerHTML = `
          <div class="frag-item-info">
            <span class="frag-item-name" title="${escapeHtml(f.name)}">${escapeHtml(f.name)}</span>
            <span class="frag-item-meta">${f.size_formatted || formatSize(f.size || 0)} · ${f.file_count ?? f.ts_count ?? 0} files</span>
          </div>
          <div style="display:flex;align-items:center;flex-shrink:0;">
            <button class="frag-merge-btn" title="将此目录分片合成转码为完整 MP4">${t('frag_merge_mp4') || '合成MP4'}</button>
            <button class="frag-del-btn" title="${t('frag_del_tip')}">${t('btn_delete')}</button>
          </div>
        `;
        item.querySelector('.frag-merge-btn').addEventListener('click', () => {
          mergeFragmentFolderToMp4(f.name);
        });
        item.querySelector('.frag-del-btn').addEventListener('click', async () => {
          try {
            await fetch(`http://127.0.0.1:${clientPort}/api/fragments/${encodeURIComponent(f.name)}`, { method: 'DELETE' });
            loadFragmentsStatus();
          } catch (e) {}
        });
        container.appendChild(item);
      });
    } catch (e) {
      statsEl.textContent = t('frag_offline');
      container.innerHTML = `<div style="color:#ef4444; text-align:center; padding:20px 10px;">${t('frag_conn_err')}</div>`;
    }
  }

  async function cleanAllFragments() {
    const t = typeof ExtI18n !== 'undefined' ? ExtI18n.t : (k => k);
    if (!confirm(t('frag_confirm_clean'))) return;
    try {
      const res = await fetch(`http://127.0.0.1:${clientPort}/api/fragments`, { method: 'DELETE' });
      if (res.ok) {
        const d = await res.json();
        alert(t('frag_cleaned_prefix') + (d.deleted_count || 0) + t('frag_cleaned_suffix'));
        loadFragmentsStatus();
      }
    } catch (e) {
      alert(t('frag_clean_fail'));
    }
  }

  async function loadSettings() {
    const res = await chrome.storage.local.get('settings');
    const settings = res.settings || {};
    clientPort = settings.serverPort || 18910;
    document.getElementById('settingPort').value = clientPort;
    document.getElementById('settingFilterFragments').checked = settings.filterFragments !== false;
    document.getElementById('settingAutoPurge').checked = settings.onlyLiveTabs !== false;
    document.getElementById('settingAutoPush').checked = !!settings.autoPush;
    document.getElementById('settingMinSize').value = settings.minSizeKB || 0;
  }

  async function saveSettings() {
    const port = parseInt(document.getElementById('settingPort').value, 10) || 18910;
    const filterFragments = document.getElementById('settingFilterFragments').checked;
    const onlyLiveTabs = document.getElementById('settingAutoPurge').checked;
    const autoPush = document.getElementById('settingAutoPush').checked;
    const minSizeKB = parseInt(document.getElementById('settingMinSize').value, 10) || 0;

    clientPort = port;
    const settings = {
      serverPort: port,
      filterFragments,
      onlyLiveTabs,
      autoPush,
      minSizeKB
    };

    await chrome.storage.local.set({ settings });
    settingsPanel.classList.add('hidden');
    await checkClientStatus();
    loadAndRenderMedia();
  }

  let _renderTimer = null;
  function scheduleLoadAndRenderMedia() {
    if (_renderTimer) clearTimeout(_renderTimer);
    _renderTimer = setTimeout(() => {
      _renderTimer = null;
      loadAndRenderMedia();
    }, 65);
  }

  async function loadAndRenderMedia() {
    const res = await chrome.storage.local.get('mediaList');
    mediaList = (res.mediaList || []).filter((it) => !isFragmentUrl(it.url));
    requestAnimationFrame(() => {
      renderList();
      updateCategoryCounts();
      updateBatchBar();
    });
  }

  /** 把 "1920x1080" / "1080P" / "4K" 等写法统一换成画面高度数值，解析不出来返回 0 */
  function parseResolutionHeight(value) {
    if (!value) return 0;
    const s = String(value).toUpperCase().trim();
    const dim = s.match(/(\d{3,4})\s*[X×*]\s*(\d{3,4})/);
    if (dim) {
      const h = Math.min(parseInt(dim[1], 10), parseInt(dim[2], 10));
      return Number.isFinite(h) ? h : 0;
    }
    if (s.includes('4K') || s.includes('2160')) return 2160;
    if (s.includes('2K') || s.includes('1440')) return 1440;
    const p = s.match(/(\d{3,4})\s*P(?![A-Z0-9])/);
    if (p) {
      const h = parseInt(p[1], 10);
      return h >= 144 && h <= 4320 ? h : 0;
    }
    return 0;
  }

  /** 卡片上展示的清晰度标签：1920x1080 → 1080P，已是 1080P 就原样 */
  function formatResolutionLabel(value) {
    const h = parseResolutionHeight(value);
    if (h) return `${h}P`;
    const s = String(value || '').trim();
    return s && s !== '最高画质' ? s : '';
  }

  /** 时长展示：小于 1 小时用 m:ss，超过 1 小时用 h:mm:ss，避免出现 117:22 这类怪值 */
  function formatDurationLabel(seconds) {
    const total = Math.round(Number(seconds) || 0);
    if (!Number.isFinite(total) || total <= 0) return '';
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = total % 60;
    const mm = h > 0 ? String(m).padStart(2, '0') : String(m);
    const ss = String(s).padStart(2, '0');
    return h > 0 ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
  }

  /** 从地址里提取真实画质（/720p/video.m3u8、xxx_1080p.mp4、4k） */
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

  /** 展示与排序统一取值：地址里的画质标签优先于可能被播放器尺寸污染的 resolution */
  function getItemResolution(item) {
    if (!item) return '';
    return extractQualityFromUrl(item.url) || item.resolution || item.variantLabel || '';
  }

  function getMediaQualityScore(item) {
    // 优先用地址里的真实画质，其次清单解析值，最后才用码率反推
    let score = parseResolutionHeight(extractQualityFromUrl(item.url));
    if (!score) score = parseResolutionHeight(item.resolution);
    if (!score) score = parseResolutionHeight(item.variantLabel);
    if (!score && item.url) {
      const m = String(item.url).match(/(\d{3,4})P(?![A-Z0-9])/i);
      if (m) {
        const h = parseInt(m[1], 10);
        if (h >= 144 && h <= 4320) score = h;
      }
    }
    // 实在没有分辨率时，用码率反推一个近似画质，仅用于排序
    if (!score && item.bandwidth > 0) {
      const kbps = item.bandwidth / 1000;
      if (kbps >= 8000) score = 2160;
      else if (kbps >= 3500) score = 1440;
      else if (kbps >= 1800) score = 1080;
      else if (kbps >= 900) score = 720;
      else if (kbps >= 450) score = 480;
      else score = 360;
    }
    return score;
  }

  function getMediaEffectiveSize(item) {
    if (item.contentLength && item.contentLength > 0) {
      return item.contentLength;
    }
    if (item.duration && item.duration > 0) {
      const q = getMediaQualityScore(item);
      let byteRate = 250 * 1024;
      if (q >= 2160) byteRate = 600 * 1024;
      else if (q >= 1080) byteRate = 320 * 1024;
      else if (q >= 720) byteRate = 180 * 1024;
      else if (q >= 480) byteRate = 100 * 1024;
      else if (q >= 240) byteRate = 45 * 1024;
      return item.duration * byteRate;
    }
    return 0;
  }

  function getFilteredMedia() {
    const isFilterAds = document.getElementById('filterAdsCheckbox').checked;
    const filtered = mediaList.filter((item) => {
      if (isFilterAds && item.isAd && !item.isMaster) {
        return false;
      }
      if (currentScope === 'current') {
        const matchTab = currentActiveTabId >= 0 && item.tabId === currentActiveTabId;
        const matchUrl = currentActiveTabUrl && item.pageUrl && item.pageUrl === currentActiveTabUrl;
        if (!matchTab && !matchUrl && currentActiveTabId >= 0) {
          return false;
        }
      } else {
        if (item.tabId && !liveTabIds.has(item.tabId)) {
          return false;
        }
      }
      if (currentCategory !== 'all') {
        if (currentCategory === 'm3u8' && item.mediaType !== 'm3u8' && item.mediaType !== 'mpd') return false;
        if (currentCategory === 'video' && item.mediaType !== 'video' && item.mediaType !== 'bili_dash' && item.mediaType !== 'dual_dash') return false;
        if (currentCategory === 'audio' && item.mediaType !== 'audio') return false;
        if (currentCategory === 'other' && (item.mediaType === 'm3u8' || item.mediaType === 'mpd' || item.mediaType === 'video' || item.mediaType === 'bili_dash' || item.mediaType === 'dual_dash' || item.mediaType === 'audio')) return false;
      }
      if (searchKeyword) {
        const titleMatch = (item.pageTitle || '').toLowerCase().includes(searchKeyword);
        const urlMatch = (item.url || '').toLowerCase().includes(searchKeyword);
        const resMatch = (item.resolution || '').toLowerCase().includes(searchKeyword);
        if (!titleMatch && !urlMatch && !resMatch) return false;
      }
      return true;
    });

    // 排序规则：当前正在播放视频优先置顶 → 时长降序 → 画面分辨率降序 → 体积降序 → 最新嗅探时间
    filtered.sort((a, b) => {
      const aAct = a.isActive ? 1 : 0;
      const bAct = b.isActive ? 1 : 0;
      if (aAct !== bAct) return bAct - aAct;
      if (aAct && bAct && (a.activeTimestamp || 0) !== (b.activeTimestamp || 0)) {
        return (b.activeTimestamp || 0) - (a.activeTimestamp || 0);
      }

      // 1. 时长降序（时长未知的排在已知时长之后）
      const aDur = Number(a.duration) || 0;
      const bDur = Number(b.duration) || 0;
      if (aDur !== bDur) return bDur - aDur;

      // 2. 画面分辨率降序 (2160P > 1440P > 1080P > 720P > 480P > 360P > 240P)
      const aQ = getMediaQualityScore(a);
      const bQ = getMediaQualityScore(b);
      if (aQ !== bQ) return bQ - aQ;

      // 3. 体积降序
      const aSize = getMediaEffectiveSize(a);
      const bSize = getMediaEffectiveSize(b);
      if (aSize !== bSize) return bSize - aSize;

      // 4. 最新嗅探时间
      return (b.timestamp || 0) - (a.timestamp || 0);
    });

    return filtered;
  }

  function updateCategoryCounts() {
    const isFilterAds = document.getElementById('filterAdsCheckbox').checked;
    const scopedList = mediaList.filter((item) => {
      if (isFilterAds && item.isAd && !item.isMaster) return false;
      if (currentScope === 'current') {
        const matchTab = currentActiveTabId >= 0 && item.tabId === currentActiveTabId;
        const matchUrl = currentActiveTabUrl && item.pageUrl && item.pageUrl === currentActiveTabUrl;
        return currentActiveTabId >= 0 ? (matchTab || matchUrl) : true;
      } else {
        return item.tabId ? liveTabIds.has(item.tabId) : true;
      }
    });

    const counts = { all: 0, m3u8: 0, video: 0, audio: 0, other: 0 };
    scopedList.forEach((it) => {
      counts.all++;
      if (it.mediaType === 'm3u8' || it.mediaType === 'mpd') counts.m3u8++;
      else if (it.mediaType === 'video' || it.mediaType === 'bili_dash' || it.mediaType === 'dual_dash') counts.video++;
      else if (it.mediaType === 'audio') counts.audio++;
      else counts.other++;
    });

    document.getElementById('countAll').textContent = counts.all;
    document.getElementById('countM3u8').textContent = counts.m3u8;
    document.getElementById('countVideo').textContent = counts.video;
    document.getElementById('countAudio').textContent = counts.audio;
    document.getElementById('countOther').textContent = counts.other;
  }

  function pairDualAudioIfNeeded(item) {
    if (!item || item.audioUrl) return;
    if (!(item.mediaType === 'bili_dash' || item.mediaType === 'dual_dash' || item.mediaType === 'video' || (item.url && /bilivideo|douyinvod|googlevideo/i.test(item.url)))) {
      return;
    }
    const isDy = isDouyinVodUrl(item.url) || /(?:douyin|iesdouyin)\.com/i.test(item.pageUrl || '') || Boolean(item.awemeId);
    const pairedAudio = (mediaList || []).find((other) => {
      if (other.mediaType !== 'audio') return false;
      const sameTab = other.tabId === item.tabId || (other.pageUrl && other.pageUrl === item.pageUrl);
      if (!sameTab) return false;
      if (isDy) {
        if (item.awemeId && other.awemeId) return item.awemeId === other.awemeId;
        if (item.vid && other.vid) return item.vid === other.vid;
        if (item.douyinKey && other.douyinKey) return item.douyinKey === other.douyinKey;
        return false;
      }
      return true;
    });
    if (pairedAudio) {
      item.audioUrl = pairedAudio.url;
      item.mediaType = (item.url && /bilivideo|hdslb/i.test(item.url)) ? 'bili_dash' : 'dual_dash';
    }
  }

  function buildMediaCardTagsHtml(item, domain, t) {
    const isDualMux = (item.mediaType === 'bili_dash' || item.mediaType === 'dual_dash' || !!item.audioUrl);
    let tagsHtml = '';
    if (item.isActive) {
      tagsHtml += `<span class="tag-badge tag-active-playing">${t('tag_active_playing', '正在播放')}</span>`;
    }
    tagsHtml += `<span class="tag-badge tag-type" style="${isDualMux ? 'background: linear-gradient(135deg, rgba(236,72,153,0.22), rgba(139,92,246,0.24)); border: 1px solid rgba(236,72,153,0.45); color: #f472b6; font-weight: 600;' : ''}">${isDualMux ? t('tag_dual_mux') : (item.mediaType || 'media').toUpperCase()}</span>`;
    if (isDualMux) {
      if (item.audioUrl) {
        tagsHtml += `<span class="tag-badge" style="background:rgba(16,185,129,0.16);border:1px solid rgba(16,185,129,0.38);color:#34d399;">${t('tag_audio_paired')}</span>`;
      } else {
        tagsHtml += `<span class="tag-badge" style="background:rgba(245,158,11,0.16);border:1px solid rgba(245,158,11,0.38);color:#fbbf24;">${t('tag_audio_wait')}</span>`;
      }
    }
    if (item.isMaster) {
      tagsHtml += `<span class="tag-badge" style="background:rgba(37,99,235,0.18);border:1px solid rgba(59,130,246,0.4);color:#60a5fa;font-weight:600;">${t('tag_master_hd')}</span>`;
    }
    if (item.isAd && !item.isMaster) {
      tagsHtml += `<span class="tag-badge" style="background:rgba(239,68,68,0.14);border:1px solid rgba(239,68,68,0.35);color:#f87171;" title="${item.adReason || t('tag_ad')}">${t('tag_ad')}${item.duration ? ' (' + item.duration + 's)' : ''}</span>`;
    } else if (item.isFeature || item.isMaster) {
      tagsHtml += `<span class="tag-badge" style="background:rgba(16,185,129,0.15);border:1px solid rgba(16,185,129,0.35);color:#4ade80;" title="${t('tip_feature_video')}">${t('tag_feature')}</span>`;
    }
    const resLabel = formatResolutionLabel(getItemResolution(item));
    if (resLabel) {
      tagsHtml += `<span class="tag-badge tag-res">${escapeHtml(resLabel)}</span>`;
    }
    if (item.fps && item.fps > 0) {
      tagsHtml += `<span class="tag-badge tag-fps">${item.fps}fps</span>`;
    }
    if (item.codecs) {
      tagsHtml += `<span class="tag-badge tag-codec">${escapeHtml(item.codecs)}</span>`;
    }
    if (item.bandwidth && item.bandwidth > 0) {
      const mbps = (item.bandwidth / 1000000).toFixed(1);
      tagsHtml += `<span class="tag-badge tag-bitrate">${mbps} Mbps</span>`;
    }
    const durLabel = formatDurationLabel(item.duration);
    if (durLabel) {
      tagsHtml += `<span class="tag-badge tag-dur">${durLabel}</span>`;
    } else if (item.isLive) {
      tagsHtml += `<span class="tag-badge tag-dur">${t('tag_live')}</span>`;
    }
    if (item.contentLength > 0) {
      tagsHtml += `<span class="tag-badge tag-size">${formatSize(item.contentLength)}</span>`;
    } else if (item.estimatedSize > 0) {
      tagsHtml += `<span class="tag-badge tag-size">~${formatSize(item.estimatedSize)}</span>`;
    }
    if (item.segmentCount > 0) {
      tagsHtml += `<span class="tag-badge tag-segs">${item.segmentCount} ${t('tag_seg_unit')}</span>`;
    }
    if (item.hasKey) {
      tagsHtml += `<span class="tag-badge tag-key">${t('tag_encrypted')}</span>`;
    }
    tagsHtml += `<span class="tag-badge tag-domain">${domain}</span>`;
    return tagsHtml;
  }

  function renderList() {
    const filtered = getFilteredMedia();

    if (filtered.length === 0) {
      emptyPlaceholder.classList.remove('hidden');
      mediaListContainer.innerHTML = '';
      return;
    }
    emptyPlaceholder.classList.add('hidden');

    // 增量 DOM 对齐更新：保留已存在卡片的原生 DOM 状态，同时同步活跃状态与音画配对标签
    const existingCards = new Map();
    Array.from(mediaListContainer.children).forEach((el) => {
      if (el.dataset && el.dataset.id) {
        existingCards.set(el.dataset.id, el);
      }
    });

    const newIds = new Set(filtered.map((it) => it.id));

    // 移除已不在列表中的卡片
    existingCards.forEach((el, id) => {
      if (!newIds.has(id)) {
        el.remove();
      }
    });

    const t = typeof ExtI18n !== 'undefined' ? ExtI18n.t : (k => k);

    // 增量插入或按顺序排列卡片
    filtered.forEach((item, index) => {
      let card = existingCards.get(item.id);
      if (!card) {
        card = createMediaCard(item);
        const refNode = mediaListContainer.children[index] || null;
        mediaListContainer.insertBefore(card, refNode);
      } else {
        pairDualAudioIfNeeded(item);
        card.classList.toggle('master-card', Boolean(item.isMaster));
        card.classList.toggle('active-playing-card', Boolean(item.isActive));
        const tagsEl = card.querySelector('.card-tags');
        if (tagsEl) {
          tagsEl.innerHTML = buildMediaCardTagsHtml(item, getDomain(item.url), t);
        }
        const pushEl = card.querySelector('.action-push');
        if (pushEl && !pushEl.disabled) {
          const isDualMux = (item.mediaType === 'bili_dash' || item.mediaType === 'dual_dash' || !!item.audioUrl);
          pushEl.textContent = isDualMux ? '一键合并下载' : t('btn_push');
        }
        const urlBoxEl = card.querySelector('.card-url-box');
        if (urlBoxEl && urlBoxEl.textContent !== item.url && !urlBoxEl.textContent.includes('已复制')) {
          urlBoxEl.textContent = item.url;
        }
        const curAtPos = mediaListContainer.children[index];
        if (curAtPos !== card) {
          mediaListContainer.insertBefore(card, curAtPos || null);
        }
      }
    });
  }

  function createMediaCard(item) {
    const t = typeof ExtI18n !== 'undefined' ? ExtI18n.t : (k => k);
    const card = document.createElement('div');
    card.className = `media-card ${item.isMaster ? 'master-card' : ''} ${item.isActive ? 'active-playing-card' : ''}`.trim();
    card.dataset.id = item.id;

    const isChecked = selectedIds.has(item.id);
    const domain = getDomain(item.url);
    const title = item.pageTitle || t('video_stream');

    // 智能配对：全网音视频分离站点的跨轨就地配对（抖音严格按 awemeId/vid 隔离）
    pairDualAudioIfNeeded(item);

    const isDualMux = (item.mediaType === 'bili_dash' || item.mediaType === 'dual_dash' || !!item.audioUrl);
    const tagsHtml = buildMediaCardTagsHtml(item, domain, t);

    const proxyTipText = detectedProxy.proxyUrl
      ? `${t('proxy_browser_lbl')} ${detectedProxy.proxyUrl}`
      : (clientEffectiveProxy ? `${t('proxy_local_lbl')} ${clientEffectiveProxy}` : t('proxy_direct_sys'));

    const browserProxyLabel = detectedProxy.proxyUrl
      ? `${t('cfg_proxy_browser')} (${detectedProxy.proxyUrl})`
      : (detectedProxy.mode === 'direct' ? `${t('cfg_proxy_browser')} (${t('cfg_proxy_direct')})` : t('cfg_proxy_browser'));

    const savedCfg = expandedConfigState.get(item.id) || {};
    const isExpanded = !!savedCfg.expanded;
    const curP = savedCfg.proxy || 'auto';

    let proxyOptionsHtml = `
      <option value="auto" ${curP === 'auto' ? 'selected' : ''}>${browserProxyLabel}</option>
      <option value="direct" ${curP === 'direct' ? 'selected' : ''}>${t('cfg_proxy_direct')}</option>
      <option value="default" ${curP === 'default' ? 'selected' : ''}>${t('cfg_proxy_default')}</option>
    `;
    if (clientDetectedProxies && clientDetectedProxies.length > 0) {
      clientDetectedProxies.forEach((p) => {
        const isSel = curP === p.url ? 'selected' : '';
        proxyOptionsHtml += `<option value="${p.url}" ${isSel}>${p.name}</option>`;
      });
    } else {
      proxyOptionsHtml += `
        <option value="http://127.0.0.1:7890" ${curP === 'http://127.0.0.1:7890' ? 'selected' : ''}>Clash / Verge (7890)</option>
        <option value="http://127.0.0.1:1080" ${curP === 'http://127.0.0.1:1080' ? 'selected' : ''}>sing-box / SOCKS5 (1080)</option>
        <option value="socks5://127.0.0.1:10808" ${curP === 'socks5://127.0.0.1:10808' ? 'selected' : ''}>v2rayN SOCKS5 (10808)</option>
        <option value="http://127.0.0.1:10809" ${curP === 'http://127.0.0.1:10809' ? 'selected' : ''}>v2rayN HTTP (10809)</option>
      `;
    }
    proxyOptionsHtml += `<option value="custom" ${curP === 'custom' ? 'selected' : ''}>${t('cfg_proxy_custom')}</option>`;

    const titleCandidates = (() => {
      const merged = [];
      if (title && !merged.includes(title)) merged.push(title);
      if (Array.isArray(item.titleCandidates)) {
        item.titleCandidates.forEach((c) => { if (c && !merged.includes(c)) merged.push(c); });
      }
      if (item.tabId === currentActiveTabId && Array.isArray(activeTabTitleCandidates)) {
        activeTabTitleCandidates.forEach((c) => { if (c && !merged.includes(c)) merged.push(c); });
      }
      return merged.slice(0, 12);
    })();

    const isM3u8Item = item.mediaType === 'm3u8' || /\.m3u8(\?|#|$)/i.test(item.url || '');
    const segBtnHtml = isM3u8Item
      ? `<button class="btn-sm btn-secondary action-segments" title="分片下载与指定区间合成转码 MP4">${t('btn_segments') || '分片下载'}</button>`
      : '';

    card.innerHTML = `
      <div class="card-top">
        <input type="checkbox" class="card-checkbox" ${isChecked ? 'checked' : ''}>
        <div class="card-title-wrap">
          <input type="text" class="card-title-input" value="${escapeHtml(title)}" title="${t('tip_edit_title', '点击修改保存名称')}">
          <select class="card-title-select ${titleCandidates.length > 1 ? '' : 'hidden'}" title="切换网页抓取到的其他候选标题"></select>
        </div>
      </div>
      <div class="card-tags">${tagsHtml}</div>
      <div class="card-url-box" title="${t('tip_copy_url', '点击复制完整直链')}">${escapeHtml(item.url)}</div>
      <div class="card-actions">
        <button class="btn-sm btn-primary action-push">${isDualMux ? '一键合并下载' : t('btn_push')}</button>
        ${segBtnHtml}
        <button class="btn-sm btn-secondary action-config" title="${t('btn_config')}">${t('btn_config')}</button>
        <button class="btn-sm btn-secondary action-copy-cmd" title="${t('btn_copy_cmd')}">${t('btn_copy_cmd')}</button>
        <button class="btn-sm btn-secondary action-preview">${t('btn_preview')}</button>
        <button class="btn-sm btn-secondary action-copy" title="${t('tip_copy_url', '点击复制完整直链')}">${t('btn_copy')}</button>
        <button class="btn-sm btn-secondary action-copy-b64" title="${t('tip_copy_b64', '点击复制Base64编码链接')}">${t('btn_copy_b64')}</button>
        <button class="btn-sm btn-danger action-del">${t('btn_delete')}</button>
      </div>
      <div class="card-config-panel ${isExpanded ? '' : 'hidden'}">
        <div class="config-row">
          <span class="config-label">${t('cfg_savedir')}</span>
          <input type="text" class="config-input cfg-savedir" placeholder="${t('cfg_savedir_placeholder')}" value="${escapeHtml(savedCfg.saveDir || '')}">
        </div>
        <div class="config-row">
          <span class="config-label">${t('cfg_threads')}</span>
          <select class="config-select cfg-threads">
            <option value="" ${!savedCfg.threadCount ? 'selected' : ''}>${t('cfg_threads_follow')}</option>
            <option value="4" ${savedCfg.threadCount === '4' ? 'selected' : ''}>${t('cfg_threads_4')}</option>
            <option value="8" ${savedCfg.threadCount === '8' ? 'selected' : ''}>${t('cfg_threads_8')}</option>
            <option value="16" ${savedCfg.threadCount === '16' ? 'selected' : ''}>${t('cfg_threads_16')}</option>
            <option value="32" ${savedCfg.threadCount === '32' ? 'selected' : ''}>${t('cfg_threads_32')}</option>
          </select>
        </div>
        <div class="config-row">
          <span class="config-label">${t('cfg_proxy')}</span>
          <select class="config-select cfg-proxy">
            ${proxyOptionsHtml}
          </select>
        </div>
        <div class="config-row cfg-custom-proxy-row ${savedCfg.proxy === 'custom' ? '' : 'hidden'}">
          <span class="config-label">${t('cfg_proxy_addr', '代理地址:')}</span>
          <input type="text" class="config-input cfg-custom-proxy" placeholder="${t('cfg_custom_proxy_placeholder')}" value="${escapeHtml(savedCfg.customProxy || '')}">
        </div>
        <div class="config-tip cfg-proxy-tip">${proxyTipText}</div>
        <button class="btn-copy-cli-inside">${t('btn_copy_cli')}</button>
      </div>
    `;

    const checkbox = card.querySelector('.card-checkbox');
    checkbox.addEventListener('change', (e) => {
      if (e.target.checked) selectedIds.add(item.id);
      else selectedIds.delete(item.id);
      updateBatchBar();
    });

    const titleInput = card.querySelector('.card-title-input');
    const titleSelect = card.querySelector('.card-title-select');
    populateTitleSelectOptions(titleSelect, titleCandidates, title);
    titleInput.addEventListener('change', (e) => {
      item.pageTitle = e.target.value.trim();
      chrome.storage.local.set({ mediaList });
    });
    if (titleSelect) {
      titleSelect.addEventListener('change', (e) => {
        const picked = e.target.value;
        if (picked) {
          titleInput.value = picked;
          item.pageTitle = picked;
          chrome.storage.local.set({ mediaList });
        }
      });
    }

    const urlBox = card.querySelector('.card-url-box');
    urlBox.addEventListener('click', () => {
      navigator.clipboard.writeText(item.url).then(() => {
        const oldText = urlBox.textContent;
        urlBox.textContent = t('cap_copied_link', '已复制直链到剪贴板');
        setTimeout(() => (urlBox.textContent = oldText), 1500);
      });
    });

    const configBtn = card.querySelector('.action-config');
    const configPanel = card.querySelector('.card-config-panel');
    const proxySelect = configPanel.querySelector('.cfg-proxy');
    const customProxyRow = configPanel.querySelector('.cfg-custom-proxy-row');
    const customProxyInput = configPanel.querySelector('.cfg-custom-proxy');
    const saveDirInput = configPanel.querySelector('.cfg-savedir');
    const threadsSelect = configPanel.querySelector('.cfg-threads');

    if (savedCfg.proxy) {
      proxySelect.value = savedCfg.proxy;
    }

    function syncState() {
      expandedConfigState.set(item.id, {
        expanded: !configPanel.classList.contains('hidden'),
        saveDir: saveDirInput.value.trim(),
        threadCount: threadsSelect.value,
        proxy: proxySelect.value,
        customProxy: customProxyInput.value.trim()
      });
    }

    configBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      configPanel.classList.toggle('hidden');
      syncState();
    });

    saveDirInput.addEventListener('input', syncState);
    threadsSelect.addEventListener('change', syncState);
    proxySelect.addEventListener('change', () => {
      if (proxySelect.value === 'custom') {
        customProxyRow.classList.remove('hidden');
      } else {
        customProxyRow.classList.add('hidden');
      }
      syncState();
    });
    customProxyInput.addEventListener('input', syncState);

    function getTaskConfigOptions() {
      const saveDir = configPanel.querySelector('.cfg-savedir').value.trim();
      const threadCount = configPanel.querySelector('.cfg-threads').value;
      const pVal = proxySelect.value;
      let finalProxy = '';
      if (pVal === 'auto' || pVal === 'browser') {
        finalProxy = detectedProxy.proxyUrl || (detectedProxy.mode === 'direct' ? 'direct' : 'auto');
      } else if (pVal === 'custom') {
        finalProxy = customProxyInput.value.trim();
      } else {
        finalProxy = pVal;
      }
      return { saveDir, threadCount, proxy: finalProxy };
    }

    function copyCliCommand(btnSource) {
      const cfg = getTaskConfigOptions();
      let proxyForCmd = '';
      if (cfg.proxy && cfg.proxy !== 'default' && cfg.proxy !== 'direct') {
        proxyForCmd = cfg.proxy;
      } else if ((cfg.proxy === 'auto' || cfg.proxy === 'browser') && detectedProxy.proxyUrl) {
        proxyForCmd = detectedProxy.proxyUrl;
      }

      const safeTitle = (titleInput.value.trim() || item.pageTitle || 'video').replace(/[\\/*?:"<>|]/g, '_');
      let cmd = '';
      if (item.audioUrl) {
        const refVal = item.referer || item.pageUrl || '';
        const uaVal = item.userAgent || navigator.userAgent;
        const hdr = `${refVal ? `Referer: ${refVal}\\r\\n` : ''}User-Agent: ${uaVal}${item.cookie ? `\\r\\nCookie: ${item.cookie}` : ''}\\r\\n`;
        const outPath = cfg.saveDir ? `${cfg.saveDir.replace(/[\\/]+$/, '')}/${safeTitle}.mp4` : `${safeTitle}.mp4`;
        cmd = `ffmpeg -y -headers "${hdr}" -i "${item.url}" -headers "${hdr}" -i "${item.audioUrl}" -map 0:v:0 -map 1:a:0 -c copy "${outPath}"`;
      } else {
        cmd = `N_m3u8DL-RE "${item.url}"`;
        if (cfg.saveDir) {
          cmd += ` --save-dir "${cfg.saveDir}"`;
        }
        cmd += ` --save-name "${safeTitle}"`;
        cmd += ` --tmp-dir "${clientTempDir || 'Temp_Segments'}"`;
        if (cfg.threadCount) {
          cmd += ` --thread-count ${cfg.threadCount}`;
        }
        cmd += ` --auto-select --live-perform-as-vod --append-url-params -M format=mp4`;
        if (proxyForCmd) {
          cmd += ` --custom-proxy "${proxyForCmd}"`;
        }
        if (item.referer) {
          cmd += ` -H "Referer: ${item.referer}"`;
        }
        if (item.userAgent) {
          cmd += ` -H "User-Agent: ${item.userAgent}"`;
        }
        if (item.cookie) {
          cmd += ` -H "Cookie: ${item.cookie}"`;
        }
      }

      navigator.clipboard.writeText(cmd).then(() => {
        const originalText = btnSource.textContent;
        btnSource.textContent = t('cap_copied_cmd', '已复制 N_m3u8DL 命令！');
        setTimeout(() => (btnSource.textContent = originalText), 1800);
      });
    }

    const copyCmdBtn = card.querySelector('.action-copy-cmd');
    copyCmdBtn.addEventListener('click', () => copyCliCommand(copyCmdBtn));

    const copyInsideBtn = configPanel.querySelector('.btn-copy-cli-inside');
    copyInsideBtn.addEventListener('click', () => copyCliCommand(copyInsideBtn));

    const pushBtn = card.querySelector('.action-push');
    pushBtn.addEventListener('click', async () => {
      pushBtn.textContent = t('cap_pushing', '推送中...');
      pushBtn.disabled = true;

      const cfg = getTaskConfigOptions();
      const ref = item.referer || item.pageUrl || '';
      let orig = '';
      if (ref) {
        try { orig = new URL(ref).origin; } catch (e) {}
      }

      // 推送前确保拥有最新 Cookie 凭证
      if (!item.cookie && chrome.cookies) {
        try {
          const dom = (ref ? new URL(ref).hostname : (item.url ? new URL(item.url).hostname : ''));
          if (dom) {
            const cks = await chrome.cookies.getAll({ domain: dom });
            if (cks && cks.length > 0) {
              item.cookie = cks.map(c => `${c.name}=${c.value}`).join('; ');
            }
          }
        } catch (e) {}
      }
      const ua = item.userAgent || navigator.userAgent;
      const isEdge = /Edg\//i.test(ua);
      const browserName = isEdge ? "Edge" : (/Firefox\//i.test(ua) ? "Firefox" : "Chrome");

      const taskData = {
        url: item.url,
        audioUrl: item.audioUrl || '',
        title: titleInput.value.trim() || item.pageTitle || 'video',
        saveName: titleInput.value.trim() || item.pageTitle || 'video',
        mediaType: item.mediaType,
        resolution: getItemResolution(item),
        duration: item.duration || 0,
        referer: ref,
        pageUrl: item.pageUrl || ref,
        browserName: browserName,
        userAgent: ua,
        headers: {
          Referer: ref,
          Origin: orig,
          'User-Agent': ua,
          Cookie: item.cookie || ''
        },
        baseUrl: item.baseUrl || '',
        saveDir: cfg.saveDir,
        threadCount: cfg.threadCount,
        proxy: cfg.proxy
      };
      Object.keys(taskData.headers).forEach((k) => {
        if (!taskData.headers[k]) delete taskData.headers[k];
      });

      let pushed = false;
      let serverErr = '';
      let timedOut = false;
      try {
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), 15000);
        const resp = await fetch(`http://127.0.0.1:${clientPort}/api/tasks`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(taskData),
          signal: controller.signal
        });
        clearTimeout(timer);
        if (resp && resp.ok) {
          pushed = true;
          pushBtn.textContent = t('cap_pushed', '已加入队列');
          pushBtn.style.backgroundColor = '#166534';
          pushBtn.style.color = '#ffffff';
          pushBtn.disabled = false;
          return;
        } else if (resp) {
          try {
            const errJson = await resp.json();
            serverErr = errJson.error || errJson.message || `HTTP ${resp.status}`;
          } catch (e) {
            serverErr = `HTTP ${resp.status}`;
          }
        }
      } catch (err) {
        if (err && err.name === 'AbortError') timedOut = true;
      }

      if (!pushed) {
        if (serverErr || timedOut) {
          pushBtn.textContent = timedOut ? t('cap_pushed', '已提交(等待解析)') : t('push_failed');
          if (serverErr) pushBtn.title = serverErr;
          pushBtn.disabled = false;
          return;
        }
        chrome.runtime.sendMessage({ action: 'PUSH_TO_CLIENT', data: taskData }, (res) => {
          if (res && res.success) {
            pushBtn.textContent = t('cap_pushed');
            pushBtn.style.backgroundColor = '#166534';
            pushBtn.style.color = '#ffffff';
          } else {
            pushBtn.textContent = res && res.error ? t('push_failed') : t('status_offline');
            if (res && res.error) pushBtn.title = res.error;
          }
          pushBtn.disabled = false;
        });
      }
    });

    const previewBtn = card.querySelector('.action-preview');
    previewBtn.addEventListener('click', () => {
      openPreviewModal(item);
    });

    const segBtn = card.querySelector('.action-segments');
    if (segBtn) {
      segBtn.addEventListener('click', () => {
        openSegmentsModal(item);
      });
    }

    const copyBtn = card.querySelector('.action-copy');
    copyBtn.addEventListener('click', () => {
      navigator.clipboard.writeText(item.url).then(() => {
        copyBtn.textContent = t('cap_copied_link', '已复制原链');
        setTimeout(() => (copyBtn.textContent = t('btn_copy', '复制原链')), 1500);
      });
    });

    const copyB64Btn = card.querySelector('.action-copy-b64');
    if (copyB64Btn) {
      copyB64Btn.addEventListener('click', () => {
        const b64 = toBase64(item.url);
        navigator.clipboard.writeText(b64).then(() => {
          copyB64Btn.textContent = t('cap_copied_b64', '已复制Base64');
          setTimeout(() => (copyB64Btn.textContent = t('btn_copy_b64', '复制Base64')), 1500);
        });
      });
    }

    const delBtn = card.querySelector('.action-del');
    delBtn.addEventListener('click', async () => {
      mediaList = mediaList.filter((it) => it.id !== item.id);
      selectedIds.delete(item.id);
      await chrome.storage.local.set({ mediaList });
      renderList();
      updateCategoryCounts();
      updateBatchBar();
    });

    return card;
  }

  function setPreviewHeaders(item, callback) {
    const ref = item.referer || item.pageUrl || '';
    let origin = '';
    if (ref) {
      try { origin = new URL(ref).origin; } catch (e) {}
    }
    const headers = [
      { header: 'Referer', operation: 'set', value: ref },
      { header: 'User-Agent', operation: 'set', value: item.userAgent || navigator.userAgent }
    ];
    if (origin) {
      headers.push({ header: 'Origin', operation: 'set', value: origin });
    }
    if (item.cookie) {
      headers.push({ header: 'Cookie', operation: 'set', value: item.cookie });
    }

    if (chrome.declarativeNetRequest && chrome.declarativeNetRequest.updateSessionRules) {
      chrome.declarativeNetRequest.updateSessionRules({
        removeRuleIds: [PREVIEW_RULE_ID],
        addRules: [{
          id: PREVIEW_RULE_ID,
          priority: 100,
          action: {
            type: 'modifyHeaders',
            requestHeaders: headers
          },
          condition: {
            resourceTypes: ['xmlhttprequest', 'media', 'image', 'other'],
            initiatorDomains: [chrome.runtime.id]
          }
        }]
      }, () => {
        if (callback) callback();
      });
    } else {
      chrome.runtime.sendMessage({ action: 'SET_PREVIEW_HEADERS', data: item }, () => {
        if (callback) callback();
      });
    }
  }

  function clearPreviewHeaders(callback) {
    if (chrome.declarativeNetRequest && chrome.declarativeNetRequest.updateSessionRules) {
      chrome.declarativeNetRequest.updateSessionRules({
        removeRuleIds: [PREVIEW_RULE_ID]
      }, () => {
        if (callback) callback();
      });
    } else {
      chrome.runtime.sendMessage({ action: 'CLEAR_PREVIEW_HEADERS' }, () => {
        if (callback) callback();
      });
    }
  }

  function openPreviewModal(item) {
    const t = typeof ExtI18n !== 'undefined' ? ExtI18n.t : (k => k);
    currentPreviewItem = item;
    const statusEl = document.getElementById('previewStatus');
    if (statusEl) {
      statusEl.textContent = t('preview_connecting');
      statusEl.style.color = '#a1a1aa';
    }
    previewTitle.textContent = item.pageTitle || t('btn_preview');
    previewModal.classList.remove('hidden');

    setPreviewHeaders(item, () => {
      if (item.mediaType === 'audio') {
        previewVideo.classList.add('hidden');
        previewAudio.classList.remove('hidden');
        previewAudio.src = item.url;
        applyPreviewPlaybackUI();
        previewAudio.play().catch(() => {});
        if (statusEl) statusEl.textContent = `▶ ${t('preview_audio_playing')}`;
      } else {
        previewAudio.classList.add('hidden');
        previewVideo.classList.remove('hidden');

        if (item.mediaType === 'm3u8' && window.Hls && Hls.isSupported()) {
          if (activeHls) activeHls.destroy();
          activeHls = new Hls({
            enableWorker: true,
            lowLatencyMode: false
          });
          activeHls.loadSource(item.url);
          activeHls.attachMedia(previewVideo);

          let totalFragments = 0;
          activeHls.on(Hls.Events.MANIFEST_PARSED, (event, data) => {
            if (statusEl) statusEl.textContent = `▶ ${t('preview_hls_probing')}`;
            applyPreviewPlaybackUI();
            previewVideo.play().catch(() => {});
          });

          activeHls.on(Hls.Events.LEVEL_LOADED, (event, data) => {
            if (data.details && data.details.fragments) {
              totalFragments = data.details.fragments.length;
              if (data.details.totalduration && !item.duration) {
                item.duration = data.details.totalduration;
              }
            }
          });

          const sampleFrags = [];
          function onFragLoaded(event, data) {
            const frag = data.frag;
            const stats = frag && frag.stats;
            if (!frag || !stats || !frag.duration) return;
            const bytes = stats.total || stats.loaded || 0;
            const dur = frag.duration || 0;
            if (!bytes || !dur) return;
            sampleFrags.push({ bytes, dur });
            if (sampleFrags.length >= 3) {
              const totBytes = sampleFrags.reduce((a, b) => a + b.bytes, 0);
              const totDur = sampleFrags.reduce((a, b) => a + b.dur, 0);
              const bps = (totBytes * 8) / totDur;
              const mbps = (bps / (1024 * 1024)).toFixed(2) + ' Mbps';
              let estSizeStr = '';
              if (totalFragments > 0) {
                const avgBytes = totBytes / sampleFrags.length;
                const estBytes = avgBytes * totalFragments;
                estSizeStr = ` | ${t('preview_est_size')} ${formatSize(estBytes)}`;
              }
              const resStr = item.resolution ? `[${item.resolution}] ` : '';
              if (statusEl) {
                statusEl.innerHTML = `<span style="color:#22c55e;">● ${t('preview_normal')}</span> · ${resStr}${t('preview_bitrate')} ${mbps}${estSizeStr}`;
              }
              activeHls.off(Hls.Events.FRAG_LOADED, onFragLoaded);
            }
          }
          activeHls.on(Hls.Events.FRAG_LOADED, onFragLoaded);

          activeHls.on(Hls.Events.ERROR, (event, data) => {
            if (data.fatal) {
              if (statusEl) {
                statusEl.innerHTML = `<span style="color:#ef4444;">${t('preview_blocked')}</span>`;
              }
            }
          });
        } else {
          previewVideo.src = item.url;
          if (item.audioUrl) {
            previewAudio.src = item.audioUrl;
            previewAudio.currentTime = 0;
            previewAudio.playbackRate = previewVideo.playbackRate || 1;
            previewAudio.volume = previewVideo.volume;
            previewAudio.muted = previewVideo.muted;
            previewAudio.play().catch(() => {});
            previewVideo.onplay = () => previewAudio.play().catch(() => {});
            previewVideo.onpause = () => previewAudio.pause();
            previewVideo.onseeking = () => { previewAudio.currentTime = previewVideo.currentTime; };
            previewVideo.onratechange = () => { previewAudio.playbackRate = previewVideo.playbackRate; };
            previewVideo.onvolumechange = () => {
              previewAudio.volume = previewVideo.volume;
              previewAudio.muted = previewVideo.muted;
            };
          }
          applyPreviewPlaybackUI();
          previewVideo.play().catch(() => {});
          if (statusEl) statusEl.textContent = item.audioUrl ? `▶ ${t('preview_dual_playing')}` : `▶ ${t('preview_playing')}`;
        }
      }
    });
  }

  let currentPagePlayback = { rate: 1.0, volume: 1.0, muted: false };
  let tabCaptureBoostedTabs = new Set();
  let tabGainPending = Promise.resolve();
  let previewAudioCtx = null;
  const previewGainMap = new WeakMap();

  async function ensurePreviewGainNode(el) {
    try {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtx) return null;
      if (!previewAudioCtx) previewAudioCtx = new AudioCtx();
      if (previewAudioCtx.state === 'suspended') {
        await previewAudioCtx.resume().catch(() => {});
      }
      if (previewAudioCtx.state !== 'running') return null;
      let entry = previewGainMap.get(el);
      if (!entry) {
        const src = previewAudioCtx.createMediaElementSource(el);
        const gain = previewAudioCtx.createGain();
        src.connect(gain);
        gain.connect(previewAudioCtx.destination);
        entry = { gain };
        previewGainMap.set(el, entry);
      }
      return entry.gain;
    } catch (e) {
      return null;
    }
  }

  function renderPagePlaybackUI(state) {
    if (state) {
      currentPagePlayback = {
        rate: Math.max(0.25, Math.min(16.0, Number(state.rate) || 1.0)),
        volume: state.volume !== undefined ? Math.max(0, Math.min(800.0, Number(state.volume))) : 1.0,
        muted: Boolean(state.muted)
      };
    }
    const speedValEl = document.getElementById('pageSpeedVal');
    const volSlider = document.getElementById('pageVolumeSlider');
    const boostInput = document.getElementById('pageVolumeBoostInput');
    const volValEl = document.getElementById('pageVolumeVal');
    const muteBtn = document.getElementById('btnPageMute');
    const maxBtn = document.getElementById('btnPageMaxBoost');
    if (speedValEl) speedValEl.textContent = `${Number(currentPagePlayback.rate.toFixed(2))}x`;
    document.querySelectorAll('#pageSpeedChips .speed-chip[data-rate]').forEach((btn) => {
      const r = parseFloat(btn.dataset.rate);
      btn.classList.toggle('active', Math.abs(r - currentPagePlayback.rate) < 0.02);
    });
    const safeVol = Math.max(0, Math.min(800, Number(currentPagePlayback.volume) || 0));
    const pct = Math.round(safeVol * 100);
    if (volSlider) volSlider.value = String(Math.min(800, pct));
    if (boostInput) boostInput.value = String(Number(safeVol.toFixed(2)));
    if (volValEl) volValEl.textContent = safeVol > 8 ? `${safeVol.toFixed(safeVol >= 10 ? 0 : 1)}倍` : `${pct}%`;
    if (muteBtn) muteBtn.textContent = (currentPagePlayback.muted || safeVol === 0) ? '🔇' : '🔊';
    if (maxBtn) maxBtn.classList.toggle('active', safeVol >= 799);
  }

  async function applyTabAudioBoost(tabId, volume, muted) {
    if (!(tabId >= 0)) return false;
    const needCapture = volume > 1.0 && !muted;
    const alreadyActive = tabCaptureBoostedTabs.has(tabId);
    if (!needCapture && !alreadyActive) return false;

    let streamId = '';
    if (needCapture && !alreadyActive && chrome.tabCapture && typeof chrome.tabCapture.getMediaStreamId === 'function') {
      streamId = await new Promise((resolve) => {
        try {
          chrome.tabCapture.getMediaStreamId({ targetTabId: tabId }, (id) => {
            if (chrome.runtime.lastError || !id) resolve('');
            else resolve(id);
          });
        } catch (e) {
          resolve('');
        }
      });
    }
    const resp = await new Promise((resolve) => {
      chrome.runtime.sendMessage(
        { action: 'SET_TAB_AUDIO_GAIN', tabId, streamId, volume, muted },
        (r) => {
          void chrome.runtime.lastError;
          resolve(r || { ok: false });
        }
      );
    });
    if (resp && resp.ok) {
      if (resp.active) tabCaptureBoostedTabs.add(tabId);
      else tabCaptureBoostedTabs.delete(tabId);
      return Boolean(resp.active);
    }
    return false;
  }

  function pushPagePlaybackToTab(patch) {
    const nextState = { ...currentPagePlayback, ...patch };
    renderPagePlaybackUI(nextState);
    if (currentActiveTabId < 0) return;

    const volChanged = patch.volume !== undefined || patch.muted !== undefined;
    if (volChanged) {
      const targetTabId = currentActiveTabId;
      const targetVol = nextState.volume;
      const targetMuted = nextState.muted;
      tabGainPending = tabGainPending.then(async () => {
        const usedTabCap = await applyTabAudioBoost(targetTabId, targetVol, targetMuted);
        chrome.tabs.sendMessage(
          targetTabId,
          { action: 'SET_PAGE_MEDIA_STATE', data: { ...patch, viaTabCapture: usedTabCap } },
          (res) => {
            void chrome.runtime.lastError;
            if (res && res.status === 'ok') renderPagePlaybackUI(res);
          }
        );
      }).catch(() => {});
      return;
    }

    chrome.tabs.sendMessage(currentActiveTabId, { action: 'SET_PAGE_MEDIA_STATE', data: patch }, (res) => {
      void chrome.runtime.lastError;
      if (res && res.status === 'ok') {
        renderPagePlaybackUI(res);
      }
    });
  }

  function syncPagePlaybackStateFromTab() {
    chrome.storage.local.get(['mediaPlayerControl'], (st) => {
      if (st && st.mediaPlayerControl) renderPagePlaybackUI(st.mediaPlayerControl);
    });
    if (currentActiveTabId < 0) return;
    const tid = currentActiveTabId;
    chrome.runtime.sendMessage({ action: 'GET_TAB_AUDIO_GAIN', tabId: tid }, (tcRes) => {
      void chrome.runtime.lastError;
      if (tcRes && tcRes.active) {
        tabCaptureBoostedTabs.add(tid);
        renderPagePlaybackUI({ volume: tcRes.volume, muted: tcRes.muted });
      }
      chrome.tabs.sendMessage(tid, { action: 'GET_PAGE_MEDIA_STATE' }, (res) => {
        void chrome.runtime.lastError;
        if (res) {
          if (tcRes && tcRes.active) {
            renderPagePlaybackUI({ ...res, volume: tcRes.volume, muted: tcRes.muted });
          } else {
            renderPagePlaybackUI(res);
          }
        }
      });
    });
  }

  function applyPreviewPlaybackUI(explicitMult) {
    const speedSel = document.getElementById('previewSpeedSelect');
    const volSlider = document.getElementById('previewVolumeSlider');
    const boostInp = document.getElementById('previewVolumeBoostInput');
    const volVal = document.getElementById('previewVolumeVal');
    const muteBtn = document.getElementById('previewMuteBtn');
    const rate = Math.max(0.25, Math.min(16.0, speedSel ? (parseFloat(speedSel.value) || 1.0) : 1.0));
    let mult = 1.0;
    if (explicitMult !== undefined) {
      mult = Math.max(0, Math.min(800.0, Number(explicitMult) || 0));
    } else if (boostInp) {
      mult = Math.max(0, Math.min(800.0, parseFloat(boostInp.value) || 0));
    } else if (volSlider) {
      mult = Math.max(0, Math.min(8.0, (parseInt(volSlider.value, 10) || 0) / 100));
    }
    const isMuted = (muteBtn && muteBtn.dataset.muted === '1') || mult === 0;
    previewVideo.playbackRate = rate;
    previewAudio.playbackRate = rate;
    previewVideo.muted = isMuted;
    previewAudio.muted = isMuted;
    if (mult <= 1.0) {
      previewVideo.volume = mult;
      previewAudio.volume = mult;
      const gV = previewGainMap.get(previewVideo);
      const gA = previewGainMap.get(previewAudio);
      if (gV && gV.gain) gV.gain.gain.value = 1.0;
      if (gA && gA.gain) gA.gain.gain.value = 1.0;
    } else {
      previewVideo.volume = 1.0;
      previewAudio.volume = 1.0;
      [previewVideo, previewAudio].forEach((el) => {
        if (!el.classList.contains('hidden') || el.src) {
          ensurePreviewGainNode(el).then((g) => {
            if (g) g.gain.value = mult;
          });
        }
      });
    }
    const pct = Math.round(mult * 100);
    if (volSlider) volSlider.value = String(Math.min(800, pct));
    if (boostInp) boostInp.value = String(Number(mult.toFixed(2)));
    if (volVal) volVal.textContent = mult > 8 ? `${mult.toFixed(mult >= 10 ? 0 : 1)}倍` : `${pct}%`;
    if (muteBtn) muteBtn.textContent = isMuted ? '🔇' : '🔊';
  }

  function bindPlaybackControls() {
    document.querySelectorAll('#pageSpeedChips .speed-chip[data-rate]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const rate = parseFloat(btn.dataset.rate) || 1.0;
        pushPagePlaybackToTab({ rate });
      });
    });
    const minusBtn = document.getElementById('btnSpeedMinus');
    const plusBtn = document.getElementById('btnSpeedPlus');
    if (minusBtn) {
      minusBtn.addEventListener('click', () => {
        const step = currentPagePlayback.rate > 4 ? 1.0 : (currentPagePlayback.rate > 2 ? 0.5 : 0.25);
        const next = Math.max(0.25, Number((currentPagePlayback.rate - step).toFixed(2)));
        pushPagePlaybackToTab({ rate: next });
      });
    }
    if (plusBtn) {
      plusBtn.addEventListener('click', () => {
        const step = currentPagePlayback.rate >= 4 ? 1.0 : (currentPagePlayback.rate >= 2 ? 0.5 : 0.25);
        const next = Math.min(16.0, Number((currentPagePlayback.rate + step).toFixed(2)));
        pushPagePlaybackToTab({ rate: next });
      });
    }
    const pageMute = document.getElementById('btnPageMute');
    const pageVol = document.getElementById('pageVolumeSlider');
    const pageBoostInp = document.getElementById('pageVolumeBoostInput');
    const pageMaxBtn = document.getElementById('btnPageMaxBoost');
    if (pageMute) {
      pageMute.addEventListener('click', () => {
        pushPagePlaybackToTab({ muted: !currentPagePlayback.muted });
      });
    }
    if (pageVol) {
      pageVol.addEventListener('input', () => {
        const pct = parseInt(pageVol.value, 10) || 0;
        pushPagePlaybackToTab({ volume: pct / 100, muted: pct === 0 });
      });
    }
    if (pageBoostInp) {
      pageBoostInp.addEventListener('change', () => {
        const mult = Math.max(0, Math.min(800.0, parseFloat(pageBoostInp.value) || 0));
        pushPagePlaybackToTab({ volume: mult, muted: mult === 0 });
      });
    }
    if (pageMaxBtn) {
      pageMaxBtn.addEventListener('click', () => {
        const next = currentPagePlayback.volume >= 799 ? 1.0 : 800.0;
        pushPagePlaybackToTab({ volume: next, muted: false });
      });
    }

    const previewSpeed = document.getElementById('previewSpeedSelect');
    const previewMute = document.getElementById('previewMuteBtn');
    const previewVol = document.getElementById('previewVolumeSlider');
    const previewBoostInp = document.getElementById('previewVolumeBoostInput');
    if (previewSpeed) previewSpeed.addEventListener('change', () => applyPreviewPlaybackUI());
    if (previewMute) {
      previewMute.addEventListener('click', () => {
        previewMute.dataset.muted = previewMute.dataset.muted === '1' ? '0' : '1';
        applyPreviewPlaybackUI();
      });
    }
    if (previewVol) {
      previewVol.addEventListener('input', () => {
        const pct = parseInt(previewVol.value, 10) || 0;
        if (previewMute && pct > 0) previewMute.dataset.muted = '0';
        applyPreviewPlaybackUI(pct / 100);
      });
    }
    if (previewBoostInp) {
      previewBoostInp.addEventListener('change', () => {
        const mult = Math.max(0, Math.min(800.0, parseFloat(previewBoostInp.value) || 0));
        if (previewMute && mult > 0) previewMute.dataset.muted = '0';
        applyPreviewPlaybackUI(mult);
      });
    }
  }

  function closePreviewModal() {
    const t = typeof ExtI18n !== 'undefined' ? ExtI18n.t : (k => k);
    previewModal.classList.add('hidden');
    currentPreviewItem = null;
    clearPreviewHeaders();
    if (activeHls) {
      activeHls.destroy();
      activeHls = null;
    }
    previewVideo.pause();
    previewVideo.removeAttribute('src');
    previewVideo.load();
    previewAudio.pause();
    previewAudio.removeAttribute('src');
    previewAudio.load();
    const statusEl = document.getElementById('previewStatus');
    if (statusEl) statusEl.textContent = t('preview_preparing');
  }

  function getDomain(url) {
    const t = typeof ExtI18n !== 'undefined' ? ExtI18n.t : (k => k);
    try {
      return new URL(url).hostname;
    } catch (e) {
      return t('unknown_site');
    }
  }

  function formatSize(bytes) {
    const t = typeof ExtI18n !== 'undefined' ? ExtI18n.t : (k => k);
    if (!bytes || bytes <= 0) return t('unknown');
    const units = ['B', 'KB', 'MB', 'GB'];
    let idx = 0;
    while (bytes >= 1024 && idx < units.length - 1) {
      bytes /= 1024;
      idx++;
    }
    return `${bytes.toFixed(1)} ${units[idx]}`;
  }

  function updateBatchBar() {
    const t = typeof ExtI18n !== 'undefined' ? ExtI18n.t : (k => k);
    if (selectedIds.size > 0) {
      batchBar.classList.remove('hidden');
      batchCountText.textContent = `${t('batch_selected_prefix')} ${selectedIds.size} ${t('batch_selected_suffix')}`;
    } else {
      batchBar.classList.add('hidden');
    }
  }

  function updateProxyTips() {
    const t = typeof ExtI18n !== 'undefined' ? ExtI18n.t : (k => k);
    const tipText = detectedProxy.proxyUrl
      ? `${t('proxy_browser_lbl')} ${detectedProxy.proxyUrl}`
      : (clientEffectiveProxy ? `${t('proxy_local_lbl')} ${clientEffectiveProxy}` : t('proxy_direct_sys'));
    document.querySelectorAll('.cfg-proxy-tip').forEach((el) => {
      el.textContent = tipText;
    });

    const browserProxyLabel = detectedProxy.proxyUrl
      ? `${t('cfg_proxy_browser')} (${detectedProxy.proxyUrl})`
      : (detectedProxy.mode === 'direct' ? `${t('cfg_proxy_browser')} (${t('cfg_proxy_direct')})` : t('cfg_proxy_browser'));
    document.querySelectorAll('.cfg-proxy option[value="auto"]').forEach((opt) => {
      opt.textContent = browserProxyLabel;
    });
  }

  function escapeHtml(str) {
    return (str || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  // ==================== 本地分片合成转码 MP4 与区间分片下载引擎 ====================
  let currentSegItem = null;
  let currentSegPlaylistUrl = '';
  let currentSegVariants = [];
  let currentSegList = [];
  let currentSegMapUrl = '';
  let segDownloadAborted = false;
  let segDownloading = false;

  async function mergeFragmentFolderToMp4(folderName) {
    const statusEl = document.getElementById('fragMergeStatus');
    const transcode = !!document.getElementById('fragTranscodeChk')?.checked;
    if (statusEl) {
      statusEl.classList.remove('hidden');
      statusEl.style.color = '#38bdf8';
      statusEl.textContent = `正在调用本地 FFmpeg ${transcode ? '转码' : '无损'}合成「${folderName}」为 MP4，请稍候...`;
    }
    try {
      const res = await fetch(`http://127.0.0.1:${clientPort}/api/fragments/merge`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ folder_name: folderName, transcode })
      });
      const data = await res.json();
      if (res.ok && data.success) {
        if (statusEl) {
          statusEl.style.color = '#4ade80';
          statusEl.textContent = `✅ 合成成功: ${data.output_file} (${data.duration_str || ''} · ${data.size_formatted || ''})`;
        }
        showToast(`✅ 已合成 MP4: ${data.filename}`);
      } else {
        if (statusEl) {
          statusEl.style.color = '#f87171';
          statusEl.textContent = `❌ 合成失败: ${data.error || '未知错误'}`;
        }
      }
    } catch (e) {
      if (statusEl) {
        statusEl.style.color = '#f87171';
        statusEl.textContent = '❌ 无法连接本地客户端，请确认星流下载器已启动！';
      }
    }
  }

  async function uploadAndMergeLocalSegmentFiles(files) {
    const statusEl = document.getElementById('fragMergeStatus');
    const transcode = !!document.getElementById('fragTranscodeChk')?.checked;
    const sorted = [...files].sort((a, b) => {
      const na = a.name.match(/\d+/g);
      const nb = b.name.match(/\d+/g);
      const va = na ? parseInt(na[na.length - 1], 10) : 0;
      const vb = nb ? parseInt(nb[nb.length - 1], 10) : 0;
      return va !== vb ? va - vb : a.name.localeCompare(b.name);
    });
    const sessionId = 'local_' + Date.now();
    if (statusEl) {
      statusEl.classList.remove('hidden');
      statusEl.style.color = '#38bdf8';
      statusEl.textContent = `正在上传 ${sorted.length} 个本地分片到本地 FFmpeg 合成会话...`;
    }
    try {
      for (let i = 0; i < sorted.length; i++) {
        const f = sorted[i];
        const isInit = /^init\.(mp4|m4s)$/i.test(f.name);
        const buf = await f.arrayBuffer();
        const upRes = await fetch(
          `http://127.0.0.1:${clientPort}/api/segments/session/upload?session_id=${encodeURIComponent(sessionId)}&index=${i + 1}&is_init=${isInit ? 1 : 0}`,
          { method: 'POST', body: buf }
        );
        if (!upRes.ok) throw new Error(`上传分片 ${f.name} 失败`);
        if (statusEl && (i % 5 === 0 || i === sorted.length - 1)) {
          statusEl.textContent = `正在准备本地分片 (${i + 1}/${sorted.length})...`;
        }
      }
      if (statusEl) {
        statusEl.textContent = `分片就绪，正在本地 FFmpeg ${transcode ? '转码' : '封装'}合成为完整 MP4...`;
      }
      const baseOut = sorted[0].name.replace(/\.[^.]+$/, '').replace(/[_-]?\d+$/, '') || `local_merged_${Date.now()}`;
      const mRes = await fetch(`http://127.0.0.1:${clientPort}/api/segments/session/merge`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          session_id: sessionId,
          output_name: baseOut,
          transcode,
          keep_segments: false
        })
      });
      const mData = await mRes.json();
      if (mRes.ok && mData.success) {
        if (statusEl) {
          statusEl.style.color = '#4ade80';
          statusEl.textContent = `✅ 本地分片合成 MP4 成功: ${mData.output_file} (${mData.duration_str || ''} · ${mData.size_formatted || ''})`;
        }
        showToast(`✅ 合成完成: ${mData.filename}`);
      } else {
        throw new Error(mData.error || '合成失败');
      }
    } catch (e) {
      if (statusEl) {
        statusEl.style.color = '#f87171';
        statusEl.textContent = `❌ 合成失败: ${e.message || '请确认本地星流客户端已启动'}`;
      }
    }
  }

  function formatHms(sec) {
    const s = Math.max(0, Math.round(Number(sec) || 0));
    const hh = String(Math.floor(s / 3600)).padStart(2, '0');
    const mm = String(Math.floor((s % 3600) / 60)).padStart(2, '0');
    const ss = String(s % 60).padStart(2, '0');
    return `${hh}:${mm}:${ss}`;
  }

  function parseHmsToSec(str) {
    const s = String(str || '').trim();
    if (!s) return 0;
    if (/^\d+(\.\d+)?$/.test(s)) return parseFloat(s);
    const parts = s.split(':').map((x) => parseFloat(x) || 0);
    if (parts.length === 2) return parts[0] * 60 + parts[1];
    if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2];
    return 0;
  }

  function bindSegmentModalEvents() {
    const modal = document.getElementById('segmentsModal');
    if (!modal) return;

    document.getElementById('closeSegmentsBtn')?.addEventListener('click', () => {
      modal.classList.add('hidden');
      if (!segDownloading) {
        clearPreviewHeaders();
      }
    });


    const startInput = document.getElementById('segStartInput');
    const endInput = document.getElementById('segEndInput');
    startInput?.addEventListener('change', syncSegmentRangeUI);
    endInput?.addEventListener('change', syncSegmentRangeUI);

    document.getElementById('btnSegApplyTime')?.addEventListener('click', applyTimeRangeToSegments);
    document.getElementById('btnSegAll')?.addEventListener('click', () => setSegRange(1, currentSegList.length));
    document.getElementById('btnSegFirst25')?.addEventListener('click', () => setSegRange(1, Math.max(1, Math.ceil(currentSegList.length * 0.25))));
    document.getElementById('btnSegLast25')?.addEventListener('click', () => setSegRange(Math.max(1, Math.floor(currentSegList.length * 0.75) + 1), currentSegList.length));
    document.getElementById('btnSegFirst50')?.addEventListener('click', () => setSegRange(1, Math.min(50, currentSegList.length)));
    document.getElementById('btnSegLast50')?.addEventListener('click', () => setSegRange(Math.max(1, currentSegList.length - 49), currentSegList.length));

    document.getElementById('btnSegToggleList')?.addEventListener('click', () => {
      const box = document.getElementById('segListContainer');
      const btn = document.getElementById('btnSegToggleList');
      if (!box) return;
      box.classList.toggle('hidden');
      btn.textContent = box.classList.contains('hidden') ? '展开分片列表' : '收起分片列表';
      if (!box.classList.contains('hidden')) renderSegmentPreviewList();
    });

    document.getElementById('segVariantSelect')?.addEventListener('change', async (e) => {
      const vUrl = e.target.value;
      if (vUrl && currentSegItem) {
        await loadM3u8Segments(currentSegItem, vUrl);
      }
    });

    document.getElementById('btnSegCancel')?.addEventListener('click', () => {
      segDownloadAborted = true;
      chrome.runtime.sendMessage({ action: 'CANCEL_SEGMENT_JOB' }, () => { void chrome.runtime.lastError; });
    });

    document.getElementById('btnSegPushClient')?.addEventListener('click', pushRangeTaskToClient);
    document.getElementById('btnSegBrowserMerge')?.addEventListener('click', downloadSegmentsInBrowserAndMerge);

    const mergeModeSel = document.getElementById('segMergeMode');
    const mergeScopeSel = document.getElementById('segMergeScopeSelect');
    const titleSel = document.getElementById('segTitleSelect');
    const outNameInp = document.getElementById('segOutputName');
    const scopeRow = document.getElementById('segMergeScopeRow');
    const keepChk = document.getElementById('segKeepSegments');
    const btnBrowserRun = document.getElementById('btnSegBrowserMerge');
    const btnPushRun = document.getElementById('btnSegPushClient');

    window.__stripSegSuffix = (nameStr) => {
      return String(nameStr || '')
        .replace(/(?:_seg\d+[-~_]\d+|\s*\[分片\d+[-~]\d+\])$/i, '')
        .replace(/[\\/*?:"<>|]/g, '_')
        .trim() || 'video';
    };

    window.__computeSegFinalName = (rawBase, sIdx, eIdx, mode, scopeVal) => {
      const base = window.__stripSegSuffix(rawBase);
      if (mode === 'segments_only') return base;
      if (scopeVal === 'current_only') {
        const a = Math.max(1, parseInt(sIdx, 10) || 1);
        const b = Math.max(a, parseInt(eIdx, 10) || a);
        return `${base}_seg${a}-${b}`;
      }
      return base;
    };

    const updateSegNamePreview = () => {
      const prevEl = document.getElementById('segNamePreview');
      if (!prevEl) return;
      const mode = mergeModeSel ? mergeModeSel.value : 'copy';
      const scopeVal = mergeScopeSel ? mergeScopeSel.value : 'with_existing';
      const sIdx = parseInt(document.getElementById('segStartInput')?.value, 10) || 1;
      const eIdx = parseInt(document.getElementById('segEndInput')?.value, 10) || (currentSegList.length || 1);
      const rawBase = (outNameInp?.value || currentSegItem?.pageTitle || 'video').trim();
      const base = window.__stripSegSuffix(rawBase);
      if (mode === 'segments_only') {
        prevEl.textContent = `缓存目录视频名：${base}（仅下载分片，暂不生成 MP4）`;
      } else if (scopeVal === 'current_only') {
        const fn = window.__computeSegFinalName(rawBase, sIdx, eIdx, mode, scopeVal);
        prevEl.textContent = `合并本次输出：${fn}.mp4`;
      } else {
        prevEl.textContent = `完整合并输出：${base}.mp4`;
      }
    };
    window.__updateSegNamePreview = updateSegNamePreview;

    const updateSegModeButtons = () => {
      const segOnly = mergeModeSel && mergeModeSel.value === 'segments_only';
      if (scopeRow) scopeRow.classList.toggle('hidden', segOnly);
      if (segOnly && keepChk) keepChk.checked = true;
      if (btnBrowserRun) btnBrowserRun.textContent = segOnly ? '浏览器仅下载分片（不合并）' : '浏览器下载并合并 MP4';
      if (btnPushRun) btnPushRun.textContent = segOnly ? '推送只下分片到客户端' : '推送区间到客户端';
      updateSegNamePreview();
    };
    window.__updateSegModeButtons = updateSegModeButtons;
    mergeModeSel?.addEventListener('change', updateSegModeButtons);
    mergeScopeSel?.addEventListener('change', updateSegNamePreview);
    outNameInp?.addEventListener('input', updateSegNamePreview);
    titleSel?.addEventListener('change', (e) => {
      const chosen = (e.target.value || '').trim();
      if (chosen && outNameInp) {
        outNameInp.value = chosen.replace(/[\\/*?:"<>|]/g, '_').trim();
        if (currentSegItem) currentSegItem.pageTitle = chosen;
        updateSegNamePreview();
      }
    });
    updateSegModeButtons();

    const folderSel = document.getElementById('segTargetFolderSelect');
    const missingTip = document.getElementById('segMissingTipBar');
    folderSel?.addEventListener('change', () => {
      const opt = folderSel.options[folderSel.selectedIndex];
      const missStr = opt ? (opt.dataset.missing || '') : '';
      const fStart = opt ? parseInt(opt.dataset.firstStart || '0', 10) : 0;
      const fEnd = opt ? parseInt(opt.dataset.firstEnd || '0', 10) : 0;
      if (missingTip) {
        if (missStr) {
          missingTip.textContent = `⚠️ 该目录缺失分片: ${missStr}${fStart > 0 ? ' （点此自动填入首段缺失区间）' : ''}`;
          missingTip.dataset.firstStart = String(fStart || 0);
          missingTip.dataset.firstEnd = String(fEnd || 0);
          missingTip.classList.remove('hidden');
        } else {
          missingTip.classList.add('hidden');
        }
      }
    });
    missingTip?.addEventListener('click', () => {
      const a = parseInt(missingTip.dataset.firstStart || '0', 10);
      const b = parseInt(missingTip.dataset.firstEnd || '0', 10);
      if (a > 0 && b >= a && currentSegList.length > 0) {
        setSegRange(a, Math.min(b, currentSegList.length));
        showToast(`✅ 已自动定位缺失区间 #${a} ~ #${b}`);
      }
    });

    chrome.runtime.onMessage.addListener((msg) => {
      if (msg && msg.action === 'SEGMENT_JOB_UPDATE' && msg.state) {
        applySegmentJobStateToUI(msg.state);
      }
    });
  }

  async function loadClientTargetFolders() {
    const sel = document.getElementById('segTargetFolderSelect');
    const missingTip = document.getElementById('segMissingTipBar');
    if (!sel) return;
    const prevVal = sel.value;
    sel.innerHTML = '<option value="">自动对齐本视频统一分片目录（默认）</option>';
    if (missingTip) missingTip.classList.add('hidden');
    try {
      const vidUrl = encodeURIComponent(currentSegPlaylistUrl || (currentSegItem && currentSegItem.url) || '');
      const resp = await fetch(`http://127.0.0.1:${clientPort}/api/fragments?url=${vidUrl}`, { cache: 'no-store' });
      if (!resp.ok) return;
      const data = await resp.json();
      const folders = Array.isArray(data.folders) ? data.folders : [];
      folders.forEach((f) => {
        const opt = document.createElement('option');
        opt.value = f.name;
        const missText = f.missing_ranges ? ` · 缺 ${f.missing_ranges}` : '';
        const matchTag = f.is_video_match ? '★ 同视频 · ' : '';
        opt.textContent = `${matchTag}${f.name} (${f.file_count || 0}片${missText})`;
        if (f.missing_ranges) opt.dataset.missing = f.missing_ranges;
        if (Array.isArray(f.first_missing_range) && f.first_missing_range.length === 2) {
          opt.dataset.firstStart = String(f.first_missing_range[0]);
          opt.dataset.firstEnd = String(f.first_missing_range[1]);
        }
        sel.appendChild(opt);
      });
      if (data.matched_folder && data.matched_folder.name) {
        sel.value = data.matched_folder.name;
      } else if (prevVal) {
        sel.value = prevVal;
      }
      sel.dispatchEvent(new Event('change'));
    } catch (e) {}
  }

  function applySegmentJobStateToUI(state) {
    if (!state || state.status === 'idle') return;
    segDownloading = Boolean(state.running);
    const btnRun = document.getElementById('btnSegBrowserMerge');
    const progBox = document.getElementById('segProgressBox');
    const progText = document.getElementById('segProgressText');
    const progBar = document.getElementById('segProgressBar');
    if (btnRun) btnRun.disabled = Boolean(state.running);
    if (progBox && (state.running || state.statusText)) {
      progBox.classList.remove('hidden');
    }
    if (progBar && typeof state.percent === 'number') {
      progBar.style.width = `${Math.max(0, Math.min(100, state.percent))}%`;
    }
    if (progText && state.statusText) {
      progText.textContent = state.statusText;
    }
  }

  function syncSegModalTitleCandidates(item, activeTitle = '') {
    const row = document.getElementById('segTitleSelectRow');
    const sel = document.getElementById('segTitleSelect');
    if (!row || !sel || !item) return;
    const cands = [];
    if (activeTitle && !cands.includes(activeTitle)) cands.push(activeTitle);
    if (item.pageTitle && !cands.includes(item.pageTitle)) cands.push(item.pageTitle);
    if (Array.isArray(item.titleCandidates)) {
      item.titleCandidates.forEach((c) => { if (c && !cands.includes(c)) cands.push(c); });
    }
    if (item.tabId === currentActiveTabId && Array.isArray(activeTabTitleCandidates)) {
      activeTabTitleCandidates.forEach((c) => { if (c && !cands.includes(c)) cands.push(c); });
    }
    populateTitleSelectOptions(sel, cands, activeTitle || item.pageTitle || '');
    row.classList.toggle('hidden', cands.length <= 1);
  }

  async function openSegmentsModal(item) {
    const modal = document.getElementById('segmentsModal');
    if (!modal) return;
    currentSegItem = item;
    currentSegPlaylistUrl = item.url;
    currentSegVariants = [];
    currentSegList = [];
    currentSegMapUrl = '';
    segDownloadAborted = false;

    const cardTitleVal = mediaListContainer?.querySelector(`.media-card[data-id="${item.id}"] .card-title-input`)?.value?.trim() || '';
    const initialTitle = cardTitleVal || item.pageTitle || 'video';
    const cleanTitle = (typeof window.__stripSegSuffix === 'function')
      ? window.__stripSegSuffix(initialTitle)
      : initialTitle.replace(/[\\/*?:"<>|]/g, '_').trim();
    const outInput = document.getElementById('segOutputName');
    if (outInput) outInput.value = cleanTitle;

    syncSegModalTitleCandidates(item, initialTitle);

    document.getElementById('segVariantRow')?.classList.add('hidden');
    document.getElementById('segListContainer')?.classList.add('hidden');
    document.getElementById('btnSegToggleList').textContent = '展开分片列表';
    document.getElementById('segProgressBox')?.classList.add('hidden');
    if (typeof window.__updateSegModeButtons === 'function') window.__updateSegModeButtons();
    modal.classList.remove('hidden');

    loadClientTargetFolders();
    probeActiveTabTitleCandidates().then(() => {
      if (currentSegItem === item && !modal.classList.contains('hidden')) {
        syncSegModalTitleCandidates(item, document.getElementById('segOutputName')?.value?.trim() || initialTitle);
      }
    });

    chrome.runtime.sendMessage({ action: 'GET_SEGMENT_JOB_STATE' }, (resp) => {
      if (!chrome.runtime.lastError && resp && resp.state) {
        const st = resp.state;
        if (st.running || (st.playlistUrl && st.playlistUrl === item.url && st.statusText)) {
          applySegmentJobStateToUI(st);
        }
      }
    });

    await loadM3u8Segments(item, item.url);
  }

  function parseM3u8Attr(tagLine, attrName) {
    const m = tagLine.match(new RegExp(`${attrName}=(?:"([^"]*)"|'([^']*)'|([^,\\s]+))`, 'i'));
    return m ? (m[1] || m[2] || m[3] || '').trim() : '';
  }

  function parseM3u8TextJS(text, baseUrl) {
    const lines = String(text || '').split(/\r?\n/);
    const isMaster = lines.some((l) => l.trim().startsWith('#EXT-X-STREAM-INF'));
    if (isMaster) {
      const variants = [];
      for (let i = 0; i < lines.length; i++) {
        const ls = lines[i].trim();
        if (ls.startsWith('#EXT-X-STREAM-INF')) {
          let cand = '';
          for (let j = i + 1; j < lines.length; j++) {
            const cl = lines[j].trim();
            if (cl && !cl.startsWith('#')) { cand = cl; break; }
          }
          if (cand) {
            const rm = ls.match(/RESOLUTION=\s*(\d+x\d+)/i);
            const bm = ls.match(/(?:AVERAGE-)?BANDWIDTH=\s*(\d+)/i);
            let absUrl = cand;
            try { absUrl = new URL(cand, baseUrl).href; } catch (e) {}
            variants.push({
              url: absUrl,
              resolution: rm ? rm[1] : '',
              bandwidth: bm ? parseInt(bm[1], 10) : 0
            });
          }
        }
      }
      variants.sort((a, b) => {
        const ha = a.resolution ? parseInt(a.resolution.split('x')[1], 10) || 0 : 0;
        const hb = b.resolution ? parseInt(b.resolution.split('x')[1], 10) || 0 : 0;
        return hb !== ha ? hb - ha : b.bandwidth - a.bandwidth;
      });
      return { isMaster: true, variants };
    }

    let mediaSeq = 0;
    let discGroup = 0;
    let curDur = 0;
    let elapsed = 0;
    let curKey = null;
    let mapUrl = '';
    let lastByteEnd = 0;
    let nextByteRange = null;
    const segments = [];

    for (const rawL of lines) {
      const ls = rawL.trim();
      if (!ls) continue;
      if (ls.startsWith('#EXT-X-MEDIA-SEQUENCE:')) {
        mediaSeq = parseInt(ls.split(':')[1], 10) || 0;
      } else if (ls.startsWith('#EXT-X-DISCONTINUITY')) {
        if (segments.length > 0) discGroup++;
      } else if (ls.startsWith('#EXTINF:')) {
        curDur = parseFloat(ls.split(':')[1].split(',')[0]) || 0;
      } else if (ls.startsWith('#EXT-X-BYTERANGE:')) {
        const spec = ls.split(':')[1].trim();
        if (spec.includes('@')) {
          const [lenS, offS] = spec.split('@');
          const bl = parseInt(lenS, 10), bo = parseInt(offS, 10);
          if (bl > 0) { nextByteRange = [bo, bo + bl - 1]; lastByteEnd = bo + bl; }
        } else {
          const bl = parseInt(spec, 10);
          if (bl > 0) { nextByteRange = [lastByteEnd, lastByteEnd + bl - 1]; lastByteEnd += bl; }
        }
      } else if (ls.startsWith('#EXT-X-MAP:')) {
        const mu = parseM3u8Attr(ls, 'URI');
        if (mu) {
          try { mapUrl = new URL(mu, baseUrl).href; } catch (e) { mapUrl = mu; }
        }
      } else if (ls.startsWith('#EXT-X-KEY:')) {
        const method = parseM3u8Attr(ls, 'METHOD').toUpperCase();
        if (!method || method === 'NONE') {
          curKey = null;
        } else {
          const ku = parseM3u8Attr(ls, 'URI');
          const iv = parseM3u8Attr(ls, 'IV');
          let fullK = ku;
          if (ku) { try { fullK = new URL(ku, baseUrl).href; } catch (e) {} }
          curKey = { method, keyUrl: fullK, iv };
        }
      } else if (!ls.startsWith('#')) {
        let segUrl = ls;
        try { segUrl = new URL(ls, baseUrl).href; } catch (e) {}
        const idx = segments.length + 1;
        segments.push({
          index: idx,
          seq: mediaSeq + idx - 1,
          url: segUrl,
          duration: curDur,
          startTime: elapsed,
          endTime: elapsed + curDur,
          discGroup,
          key: curKey,
          byteRange: nextByteRange
        });
        elapsed += curDur;
        curDur = 0;
        nextByteRange = null;
      }
    }
    return { isMaster: false, mapUrl, segments, totalDuration: elapsed };
  }

  async function loadM3u8Segments(item, targetUrl) {
    const titleEl = document.getElementById('segTitleDisplay');
    const metaEl = document.getElementById('segMetaDisplay');
    titleEl.textContent = item.pageTitle || 'M3U8 分片解析';
    metaEl.textContent = '正在拉取并解析 M3U8 分片清单...';

    await new Promise((resolve) => setPreviewHeaders(item, resolve));

    let parsedData = null;
    try {
      const resp = await fetch(targetUrl, { credentials: 'omit' });
      if (resp.ok) {
        const text = await resp.text();
        if (text && text.includes('#EXTM3U')) {
          const r = parseM3u8TextJS(text, targetUrl);
          if (r.isMaster && r.variants.length > 0) {
            currentSegVariants = r.variants;
            populateVariantSelect(r.variants);
            const chosenUrl = r.variants[0].url;
            const subResp = await fetch(chosenUrl, { credentials: 'omit' });
            if (subResp.ok) {
              const subTxt = await subResp.text();
              const subR = parseM3u8TextJS(subTxt, chosenUrl);
              if (!subR.isMaster) {
                parsedData = {
                  playlistUrl: chosenUrl,
                  variants: r.variants,
                  mapUrl: subR.mapUrl,
                  segments: subR.segments,
                  totalDuration: subR.totalDuration,
                  hasKey: subR.segments.some((s) => !!s.key)
                };
              }
            }
          } else if (!r.isMaster) {
            parsedData = {
              playlistUrl: targetUrl,
              variants: currentSegVariants,
              mapUrl: r.mapUrl,
              segments: r.segments,
              totalDuration: r.totalDuration,
              hasKey: r.segments.some((s) => !!s.key)
            };
          }
        }
      }
    } catch (e) {}

    // 浏览器端被 CORS/请求头阻拦时自动由本地客户端代理拉取解析
    if (!parsedData) {
      try {
        const apiResp = await fetch(`http://127.0.0.1:${clientPort}/api/segments/parse`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            url: item.url,
            variantUrl: targetUrl !== item.url ? targetUrl : '',
            headers: {
              Referer: item.referer || item.pageUrl || '',
              'User-Agent': item.userAgent || navigator.userAgent,
              Cookie: item.cookie || ''
            }
          })
        });
        const j = await apiResp.json();
        if (apiResp.ok && j.success) {
          parsedData = j;
          if (j.variants && j.variants.length > 0 && currentSegVariants.length === 0) {
            currentSegVariants = j.variants;
            populateVariantSelect(j.variants, j.playlistUrl);
          }
        }
      } catch (e) {}
    }

    if (!parsedData || !parsedData.segments || parsedData.segments.length === 0) {
      metaEl.textContent = '❌ 解析分片列表失败（请检查网络、代理或先启动星流客户端）';
      currentSegList = [];
      return;
    }

    currentSegPlaylistUrl = parsedData.playlistUrl || targetUrl;
    currentSegMapUrl = parsedData.mapUrl || '';
    currentSegList = parsedData.segments;

    const encLabel = parsedData.hasKey ? ' · AES-128加密' : ' · 无加密';
    const mapLabel = currentSegMapUrl ? ' · fMP4' : '';
    metaEl.textContent = `共 ${currentSegList.length} 个分片 · 总时长 ${formatHms(parsedData.totalDuration)}${encLabel}${mapLabel}`;

    const startInp = document.getElementById('segStartInput');
    const endInp = document.getElementById('segEndInput');
    startInp.max = currentSegList.length;
    endInp.max = currentSegList.length;
    setSegRange(1, currentSegList.length);
    if (!document.getElementById('segListContainer').classList.contains('hidden')) {
      renderSegmentPreviewList();
    }
  }

  function populateVariantSelect(variants, selectedUrl = '') {
    const row = document.getElementById('segVariantRow');
    const sel = document.getElementById('segVariantSelect');
    if (!row || !sel || !variants.length) return;
    row.classList.remove('hidden');
    sel.innerHTML = '';
    variants.forEach((v, idx) => {
      const opt = document.createElement('option');
      opt.value = v.url;
      const bwMb = v.bandwidth > 0 ? ` (${(v.bandwidth / 1000000).toFixed(1)} Mbps)` : '';
      opt.textContent = `${v.resolution || `轨道 ${idx + 1}`}${bwMb}`;
      if (selectedUrl && v.url === selectedUrl) opt.selected = true;
      sel.appendChild(opt);
    });
  }

  function setSegRange(s, e) {
    if (!currentSegList.length) return;
    const total = currentSegList.length;
    let a = Math.max(1, Math.min(total, parseInt(s, 10) || 1));
    let b = Math.max(1, Math.min(total, parseInt(e, 10) || total));
    if (a > b) [a, b] = [b, a];
    document.getElementById('segStartInput').value = a;
    document.getElementById('segEndInput').value = b;
    syncSegmentRangeUI();
  }

  function syncSegmentRangeUI() {
    if (!currentSegList.length) return;
    const total = currentSegList.length;
    let a = Math.max(1, Math.min(total, parseInt(document.getElementById('segStartInput').value, 10) || 1));
    let b = Math.max(1, Math.min(total, parseInt(document.getElementById('segEndInput').value, 10) || total));
    if (a > b) [a, b] = [b, a];
    document.getElementById('segStartInput').value = a;
    document.getElementById('segEndInput').value = b;

    const firstSeg = currentSegList[a - 1];
    const lastSeg = currentSegList[b - 1];
    document.getElementById('segTimeStartInput').value = formatHms(firstSeg.startTime);
    document.getElementById('segTimeEndInput').value = formatHms(lastSeg.endTime);

    const selDur = Math.max(0, lastSeg.endTime - firstSeg.startTime);
    document.getElementById('segSelCountLabel').textContent = `已选 ${b - a + 1}/${total} 片 (${formatHms(selDur)})`;
    if (typeof window.__updateSegNamePreview === 'function') window.__updateSegNamePreview();

    if (!document.getElementById('segListContainer').classList.contains('hidden')) {
      renderSegmentPreviewList();
    }
  }

  function applyTimeRangeToSegments() {
    if (!currentSegList.length) return;
    const tStart = parseHmsToSec(document.getElementById('segTimeStartInput').value);
    const tEnd = parseHmsToSec(document.getElementById('segTimeEndInput').value);
    let sIdx = 1;
    let eIdx = currentSegList.length;
    for (let i = 0; i < currentSegList.length; i++) {
      if (currentSegList[i].endTime > tStart) {
        sIdx = i + 1;
        break;
      }
    }
    for (let i = currentSegList.length - 1; i >= 0; i--) {
      if (currentSegList[i].startTime < tEnd || tEnd <= 0) {
        eIdx = i + 1;
        break;
      }
    }
    setSegRange(sIdx, Math.max(sIdx, eIdx));
  }

  function renderSegmentPreviewList() {
    const box = document.getElementById('segListContainer');
    if (!box) return;
    box.innerHTML = '';
    const a = parseInt(document.getElementById('segStartInput').value, 10) || 1;
    const b = parseInt(document.getElementById('segEndInput').value, 10) || currentSegList.length;
    const maxRender = Math.min(currentSegList.length, 600);
    for (let i = 0; i < maxRender; i++) {
      const seg = currentSegList[i];
      const row = document.createElement('div');
      row.className = `seg-item-row ${seg.index >= a && seg.index <= b ? 'in-range' : ''}`;
      const shortName = seg.url.split('?')[0].split('/').pop() || seg.url;
      row.innerHTML = `
        <span class="seg-item-idx">#${seg.index}</span>
        <span class="seg-item-url" title="${escapeHtml(seg.url)}">${escapeHtml(shortName)}</span>
        <span class="seg-item-dur">${formatHms(seg.startTime)} (${seg.duration.toFixed(1)}s)</span>
      `;
      row.title = '单击设为起始分片，Shift+单击设为结束分片';
      row.addEventListener('click', (ev) => {
        if (ev.shiftKey) {
          setSegRange(a, seg.index);
        } else {
          setSegRange(seg.index, Math.max(seg.index, b));
        }
      });
      box.appendChild(row);
    }
    if (currentSegList.length > maxRender) {
      const tip = document.createElement('div');
      tip.style.cssText = 'text-align:center;color:#64748b;font-size:11px;padding:4px;';
      tip.textContent = `列表仅预览前 ${maxRender} 片（全部 ${currentSegList.length} 片均可通过上方分片号/时间区间选择）`;
      box.appendChild(tip);
    }
  }

  function unwrapMediaBytesJS(uint8) {
    if (!uint8 || uint8.length < 16) return uint8;
    // PNG 伪装头部剥离 (IEND 后直连 MPEG-TS)
    if (uint8[0] === 0x89 && uint8[1] === 0x50 && uint8[2] === 0x4E && uint8[3] === 0x47) {
      for (let i = 8; i < uint8.length - 8; i++) {
        if (uint8[i] === 0x49 && uint8[i + 1] === 0x45 && uint8[i + 2] === 0x4E && uint8[i + 3] === 0x44) {
          return uint8.subarray(i + 8);
        }
      }
    }
    // JPEG / GIF / BMP 伪装头剥离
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

  async function decryptAes128JS(uint8, keyBuf, ivHex, seqNum) {
    if (!keyBuf || !uint8 || uint8.length < 16) return uint8;
    const iv = new Uint8Array(16);
    if (ivHex) {
      const clean = ivHex.toLowerCase().replace(/^0x/, '').padStart(32, '0').slice(0, 32);
      for (let i = 0; i < 16; i++) iv[i] = parseInt(clean.substr(i * 2, 2), 16);
    } else {
      let n = seqNum;
      for (let i = 15; i >= 0; i--) {
        iv[i] = n & 0xff;
        n = Math.floor(n / 256);
      }
    }
    const cryptoKey = await crypto.subtle.importKey('raw', keyBuf, { name: 'AES-CBC' }, false, ['decrypt']);
    const alignedLen = uint8.length - (uint8.length % 16);
    const encSlice = uint8.subarray(0, alignedLen);
    const plainBuf = await crypto.subtle.decrypt({ name: 'AES-CBC', iv }, cryptoKey, encSlice);
    return new Uint8Array(plainBuf);
  }

  async function pushRangeTaskToClient() {
    if (!currentSegItem || !currentSegList.length) return;
    const sIdx = parseInt(document.getElementById('segStartInput').value, 10) || 1;
    const eIdx = parseInt(document.getElementById('segEndInput').value, 10) || currentSegList.length;
    const rawBase = (document.getElementById('segOutputName').value || currentSegItem.pageTitle || 'video').trim();
    const baseTitle = (typeof window.__stripSegSuffix === 'function') ? window.__stripSegSuffix(rawBase) : rawBase.replace(/[\\/*?:"<>|]/g, '_').trim();
    const mergeMode = document.getElementById('segMergeMode').value;
    const segmentsOnly = mergeMode === 'segments_only';
    const transcodeMp4 = mergeMode === 'transcode';
    const mergeScope = document.getElementById('segMergeScopeSelect')?.value || 'with_existing';
    const keepSegments = segmentsOnly || !!document.getElementById('segKeepSegments').checked;
    const targetFolder = (document.getElementById('segTargetFolderSelect')?.value || '').trim();
    const finalName = (typeof window.__computeSegFinalName === 'function')
      ? window.__computeSegFinalName(rawBase, sIdx, eIdx, mergeMode, mergeScope)
      : (mergeScope === 'current_only' && !segmentsOnly ? `${baseTitle}_seg${sIdx}-${eIdx}` : baseTitle);
    const ref = currentSegItem.referer || currentSegItem.pageUrl || '';
    const ua = currentSegItem.userAgent || navigator.userAgent;

    const taskPayload = {
      url: currentSegPlaylistUrl || currentSegItem.url,
      title: finalName,
      baseTitle,
      saveName: finalName,
      mediaType: 'm3u8',
      resolution: getItemResolution(currentSegItem),
      duration: currentSegList.slice(sIdx - 1, eIdx).reduce((acc, x) => acc + (x.duration || 0), 0),
      referer: ref,
      pageUrl: currentSegItem.pageUrl || ref,
      userAgent: ua,
      headers: {
        Referer: ref,
        'User-Agent': ua,
        Cookie: currentSegItem.cookie || ''
      },
      segmentStart: sIdx,
      segmentEnd: eIdx,
      transcodeMp4,
      segmentsOnly,
      autoMerge: !segmentsOnly,
      mergeScope,
      keepSegments,
      targetFolder,
      proxy: detectedProxy.proxyUrl || (detectedProxy.mode === 'direct' ? 'direct' : 'auto'),
      auto_start: true
    };
    try {
      const resp = await fetch(`http://127.0.0.1:${clientPort}/api/tasks`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(taskPayload)
      });
      if (resp.ok) {
        showToast(segmentsOnly ? `✅ 已推送仅分片下载任务 (#${sIdx}~#${eIdx}，不合并)！` : `✅ 已推送区间任务 (#${sIdx}~#${eIdx}) 到星流客户端！`);
      } else {
        showToast('❌ 推送失败，请确认星流客户端在线');
      }
    } catch (e) {
      showToast('❌ 客户端离线，可直接使用左侧「浏览器下载分片并本地合成 MP4」');
    }
  }

  async function downloadSegmentsInBrowserAndMerge() {
    if (segDownloading || !currentSegItem || !currentSegList.length) return;
    segDownloading = true;
    segDownloadAborted = false;

    const btnRun = document.getElementById('btnSegBrowserMerge');
    const progBox = document.getElementById('segProgressBox');
    const progText = document.getElementById('segProgressText');
    const progBar = document.getElementById('segProgressBar');
    btnRun.disabled = true;
    progBox.classList.remove('hidden');
    progBar.style.width = '0%';
    progText.textContent = '正在移交后台引擎开始下载（关闭弹窗不会中断）...';

    const sIdx = parseInt(document.getElementById('segStartInput').value, 10) || 1;
    const eIdx = parseInt(document.getElementById('segEndInput').value, 10) || currentSegList.length;
    const slice = currentSegList.slice(sIdx - 1, eIdx);
    const rawOutName = (document.getElementById('segOutputName').value || currentSegItem.pageTitle || 'video').trim();
    const baseTitle = (typeof window.__stripSegSuffix === 'function') ? window.__stripSegSuffix(rawOutName) : rawOutName.replace(/[\\/*?:"<>|]/g, '_').trim();
    const mergeMode = document.getElementById('segMergeMode').value;
    const segmentsOnly = mergeMode === 'segments_only';
    const transcode = mergeMode === 'transcode';
    const mergeScope = document.getElementById('segMergeScopeSelect')?.value || 'with_existing';
    const outName = (typeof window.__computeSegFinalName === 'function')
      ? window.__computeSegFinalName(rawOutName, sIdx, eIdx, mergeMode, mergeScope)
      : (mergeScope === 'current_only' && !segmentsOnly ? `${baseTitle}_seg${sIdx}-${eIdx}` : baseTitle);
    const keepSegments = segmentsOnly || !!document.getElementById('segKeepSegments').checked;
    const targetFolder = (document.getElementById('segTargetFolderSelect')?.value || '').trim();
    const sessionId = 'ext_' + Date.now();

    chrome.runtime.sendMessage({
      action: 'START_SEGMENT_JOB',
      data: {
        sessionId,
        targetFolder,
        totalPlaylistCount: currentSegList.length,
        clientPort,
        baseTitle,
        outName,
        transcode,
        segmentsOnly,
        mergeScope,
        keepSegments,
        mapUrl: currentSegMapUrl || '',
        playlistUrl: currentSegPlaylistUrl || currentSegItem.url,
        slice,
        item: {
          url: currentSegItem.url,
          referer: currentSegItem.referer || currentSegItem.pageUrl || '',
          pageUrl: currentSegItem.pageUrl || '',
          userAgent: currentSegItem.userAgent || navigator.userAgent,
          cookie: currentSegItem.cookie || ''
        }
      }
    }, (res) => {
      if (chrome.runtime.lastError || !res || !res.success) {
        segDownloading = false;
        btnRun.disabled = false;
        const errMsg = (chrome.runtime.lastError && chrome.runtime.lastError.message) || (res && res.error) || '后台服务启动失败';
        progText.textContent = `❌ 错误: ${errMsg}`;
      } else if (res.state) {
        applySegmentJobStateToUI(res.state);
      }
    });
  }
})();
