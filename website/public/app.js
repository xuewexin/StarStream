(function () {
  "use strict";

  const REPO_OWNER = "xuewexin";
  const REPO_NAME = "StarStream";
  const CACHE_KEY = "starstream_site_stats_v1";
  const CACHE_TTL_MS = 5 * 60 * 1000;

  function safeUrl(raw) {
    try {
      const u = new URL(raw);
      if (u.protocol === "https:" && (u.hostname === "github.com" || u.hostname === "objects.githubusercontent.com")) {
        return u.toString();
      }
    } catch {
      // ignore invalid url
    }
    return `https://github.com/${REPO_OWNER}/${REPO_NAME}/releases`;
  }

  function formatBytes(bytes) {
    const n = Number(bytes) || 0;
    if (n <= 0) return "";
    if (n >= 1024 * 1024) return `${(n / (1024 * 1024)).toFixed(1)} MB`;
    if (n >= 1024) return `${Math.round(n / 1024)} KB`;
    return `${n} B`;
  }

  function formatDate(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return String(iso).slice(0, 10);
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return `${y}-${m}-${day}`;
  }

  function animateNumber(el, target) {
    if (!el) return;
    const end = Math.max(0, Math.round(Number(target) || 0));
    const start = Math.max(0, Math.round(end * 0.6));
    const duration = 650;
    const t0 = performance.now();
    function tick(now) {
      const p = Math.min(1, (now - t0) / duration);
      const eased = 1 - Math.pow(1 - p, 3);
      el.textContent = Math.round(start + (end - start) * eased).toLocaleString("zh-CN");
      if (p < 1) requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);
  }

  function showToast(msg) {
    const toast = document.getElementById("toast");
    if (!toast) return;
    toast.textContent = msg;
    toast.classList.add("show");
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(() => toast.classList.remove("show"), 2600);
  }

  // Safe DOM-based inline Markdown renderer (no innerHTML XSS risk)
  function appendInlineMarkdown(parent, text) {
    const pattern = /(`[^`\n]+`|\*\*[^*\n]+\*\*|\[[^\]]+\]\(https?:\/\/[^)\s]+\))/g;
    let last = 0;
    let m;
    while ((m = pattern.exec(text)) !== null) {
      if (m.index > last) {
        parent.appendChild(document.createTextNode(text.slice(last, m.index)));
      }
      const tok = m[0];
      if (tok.startsWith("`")) {
        const code = document.createElement("code");
        code.textContent = tok.slice(1, -1);
        parent.appendChild(code);
      } else if (tok.startsWith("**")) {
        const strong = document.createElement("strong");
        strong.textContent = tok.slice(2, -2);
        parent.appendChild(strong);
      } else {
        const lm = /^\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)$/.exec(tok);
        if (lm) {
          const a = document.createElement("a");
          a.textContent = lm[1];
          a.href = lm[2];
          a.target = "_blank";
          a.rel = "noopener noreferrer";
          parent.appendChild(a);
        } else {
          parent.appendChild(document.createTextNode(tok));
        }
      }
      last = pattern.lastIndex;
    }
    if (last < text.length) {
      parent.appendChild(document.createTextNode(text.slice(last)));
    }
  }

  function renderMarkdownSafely(container, md, dupHeading = "") {
    container.textContent = "";
    const lines = String(md || "").replace(/\r\n/g, "\n").split("\n");
    const normDup = String(dupHeading || "").trim().toLowerCase();
    let ul = null;
    let table = null;
    let skippedTopHeading = false;

    function closeList() { ul = null; }
    function closeTable() { table = null; }

    for (let i = 0; i < lines.length; i++) {
      const raw = lines[i].trim();
      if (!raw || (raw.startsWith("<!--") && raw.endsWith("-->")) || /^-{3,}$/.test(raw)) {
        closeList();
        closeTable();
        continue;
      }
      const hm = /^#{1,4}\s+(.*)$/.exec(raw);
      if (hm) {
        if (!skippedTopHeading && normDup && hm[1].trim().toLowerCase() === normDup) {
          skippedTopHeading = true;
          continue;
        }
        closeList();
        closeTable();
        const h = document.createElement(raw.startsWith("## ") ? "h3" : "h4");
        appendInlineMarkdown(h, hm[1]);
        container.appendChild(h);
        continue;
      }
      if (raw.startsWith("|") && raw.endsWith("|")) {
        const cells = raw.slice(1, -1).split("|").map((s) => s.trim());
        if (cells.every((c) => /^:?-{2,}:?$/.test(c))) continue;
        closeList();
        const isHeader = !table && i + 1 < lines.length && /^\s*\|[\s:\-|]+\|\s*$/.test(lines[i + 1]);
        if (!table) {
          table = document.createElement("table");
          container.appendChild(table);
        }
        const tr = document.createElement("tr");
        for (const c of cells) {
          const cell = document.createElement(isHeader ? "th" : "td");
          appendInlineMarkdown(cell, c);
          tr.appendChild(cell);
        }
        table.appendChild(tr);
        continue;
      }
      closeTable();
      const lm = /^[-*+]\s+(.*)$/.exec(raw);
      if (lm) {
        if (!ul) {
          ul = document.createElement("ul");
          container.appendChild(ul);
        }
        const li = document.createElement("li");
        appendInlineMarkdown(li, lm[1]);
        ul.appendChild(li);
        continue;
      }
      closeList();
      const p = document.createElement("p");
      appendInlineMarkdown(p, raw);
      container.appendChild(p);
    }
  }

  function classifyAsset(name) {
    const n = String(name || "").toLowerCase();
    if (n.endsWith(".apk")) return "apk";
    if (n.includes("extension") && n.endsWith(".zip")) return "extension";
    if (n.includes("portable") && n.endsWith(".zip")) return "portable";
    if (n.endsWith(".exe")) return "exe";
    return "other";
  }

  async function fetchFromWorker() {
    const res = await fetch("/api/stats", { headers: { Accept: "application/json" } });
    if (!res.ok) throw new Error(`Worker HTTP ${res.status}`);
    const data = await res.json();
    if (!data || typeof data.totalDownloads !== "number") throw new Error("Invalid stats");
    return data;
  }

  async function fetchFromGitHubDirect() {
    try {
      const cachedRaw = localStorage.getItem(CACHE_KEY);
      if (cachedRaw) {
        const cached = JSON.parse(cachedRaw);
        if (cached && cached.ts && Date.now() - cached.ts < CACHE_TTL_MS && cached.data) {
          return cached.data;
        }
      }
    } catch {
      // ignore storage errors
    }

    const headers = { Accept: "application/vnd.github+json" };
    const [repoRes, relRes] = await Promise.all([
      fetch(`https://api.github.com/repos/${REPO_OWNER}/${REPO_NAME}`, { headers }),
      fetch(`https://api.github.com/repos/${REPO_OWNER}/${REPO_NAME}/releases?per_page=100`, { headers }),
    ]);
    if (!repoRes.ok || !relRes.ok) throw new Error("GitHub API unreachable");
    const repo = await repoRes.json();
    const releasesRaw = await relRes.json();
    const published = Array.isArray(releasesRaw) ? releasesRaw.filter((r) => !r.draft) : [];

    let totalDownloads = 0;
    const releases = published.map((r) => {
      const assets = Array.isArray(r.assets) ? r.assets : [];
      const relDl = assets.reduce((s, a) => s + (Number(a.download_count) || 0), 0);
      totalDownloads += relDl;
      return {
        tagName: String(r.tag_name || ""),
        name: String(r.name || r.tag_name || ""),
        publishedAt: String(r.published_at || ""),
        prerelease: Boolean(r.prerelease),
        htmlUrl: safeUrl(r.html_url || ""),
        downloads: relDl,
        body: String(r.body || "").slice(0, 4000),
        assets: assets.map((a) => ({
          name: String(a.name || ""),
          kind: classifyAsset(a.name),
          size: Number(a.size) || 0,
          downloadCount: Number(a.download_count) || 0,
          url: safeUrl(a.browser_download_url || ""),
        })),
      };
    });

    const data = {
      source: "github-browser",
      updatedAt: new Date().toISOString(),
      stars: Number(repo.stargazers_count) || 0,
      totalDownloads,
      releaseCount: published.length,
      latest: releases.find((r) => !r.prerelease) || releases[0],
      releases: releases.slice(0, 8),
    };
    try {
      localStorage.setItem(CACHE_KEY, JSON.stringify({ ts: Date.now(), data }));
    } catch {
      // ignore storage errors
    }
    return data;
  }

  function applyStats(stats) {
    if (!stats) return;
    const latest = stats.latest;
    const tag = (latest && latest.tagName) || "v3.4.3";

    animateNumber(document.getElementById("stat-total-downloads"), stats.totalDownloads);
    animateNumber(document.getElementById("stat-stars"), stats.stars);
    animateNumber(document.getElementById("stat-releases"), stats.releaseCount || (stats.releases ? stats.releases.length : 0));

    const navStar = document.getElementById("nav-star-count");
    if (navStar) navStar.textContent = String(stats.stars ?? 20);
    const navVer = document.getElementById("nav-version");
    if (navVer) navVer.textContent = tag;
    const heroTag = document.getElementById("hero-latest-tag");
    if (heroTag) heroTag.textContent = tag;
    const heroCta = document.getElementById("hero-cta-label");
    if (heroCta) heroCta.textContent = `下载最新版 ${tag}`;
    const dlTag = document.getElementById("dl-section-tag");
    if (dlTag) dlTag.textContent = tag;
    const dlInline = document.getElementById("dl-total-inline");
    if (dlInline) dlInline.textContent = Number(stats.totalDownloads || 0).toLocaleString("zh-CN");

    if (latest && Array.isArray(latest.assets)) {
      const cards = document.querySelectorAll(".dl-card[data-kind]");
      cards.forEach((card) => {
        const kind = card.getAttribute("data-kind");
        const asset = latest.assets.find((a) => a.kind === kind);
        if (!asset) return;
        const fn = card.querySelector('[data-role="filename"]');
        const sz = card.querySelector('[data-role="size"]');
        const cnt = card.querySelector('[data-role="count"]');
        const lnk = card.querySelector('[data-role="link"]');
        if (fn) fn.textContent = asset.name;
        if (sz && asset.size) sz.textContent = formatBytes(asset.size);
        if (cnt) cnt.textContent = `${(asset.downloadCount || 0).toLocaleString("zh-CN")} 次下载`;
        if (lnk) lnk.href = safeUrl(asset.url);
      });
    }

    function renderSelectedRelease(rel) {
      if (!rel) return;
      const rTag = rel.tagName || tag;
      const rTitle = rel.name || `StarStream Pro ${rTag}`;
      const clTitle = document.getElementById("cl-title");
      const clDate = document.getElementById("cl-date");
      const clBody = document.getElementById("cl-body");
      const clLink = document.getElementById("cl-link");
      if (clTitle) clTitle.textContent = rTitle;
      if (clDate) clDate.textContent = formatDate(rel.publishedAt);
      if (clBody) {
        renderMarkdownSafely(clBody, rel.body || "请前往 GitHub Releases 查看完整更新说明。", rTitle);
        clBody.scrollTop = 0;
      }
      if (clLink && rel.htmlUrl) clLink.href = safeUrl(rel.htmlUrl);
    }

    if (latest) {
      renderSelectedRelease(latest);
    }

    const histEl = document.getElementById("release-history");
    if (histEl && Array.isArray(stats.releases) && stats.releases.length > 0) {
      histEl.textContent = "";
      stats.releases.forEach((rel) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "release-item";
        if (latest && rel.tagName === latest.tagName) {
          btn.classList.add("active");
        }
        const left = document.createElement("strong");
        left.textContent = rel.tagName;
        const right = document.createElement("span");
        right.textContent = `${Number(rel.downloads || 0).toLocaleString("zh-CN")} 下载`;
        btn.appendChild(left);
        btn.appendChild(right);
        btn.addEventListener("click", () => {
          histEl.querySelectorAll(".release-item").forEach((el) => el.classList.remove("active"));
          btn.classList.add("active");
          renderSelectedRelease(rel);
        });
        histEl.appendChild(btn);
      });
    }

    const syncNote = document.getElementById("sync-note");
    if (syncNote) {
      const label = stats.source === "github-live"
        ? "Cloudflare Edge + GitHub 实时同步"
        : stats.source === "github-browser"
          ? "GitHub API 直连同步"
          : "离线缓存快照";
      syncNote.textContent = `数据源：${label}`;
    }
  }

  async function initLiveStats() {
    try {
      const data = await fetchFromWorker();
      applyStats(data);
    } catch {
      try {
        const data = await fetchFromGitHubDirect();
        applyStats(data);
      } catch {
        // Keep built-in static snapshot gracefully
      }
    }
  }

  function initTheme() {
    const saved = (() => {
      try { return localStorage.getItem("starstream_theme"); } catch { return null; }
    })();
    const root = document.documentElement;
    const meta = document.getElementById("meta-theme-color");
    function setTheme(theme) {
      const next = theme === "dark" ? "dark" : "light";
      root.setAttribute("data-theme", next);
      if (meta) meta.setAttribute("content", next === "dark" ? "#0D1110" : "#F5F3EE");
      try { localStorage.setItem("starstream_theme", next); } catch { /* ignore */ }
    }
    setTheme(saved || "light");
    const btn = document.getElementById("theme-toggle");
    if (btn) {
      btn.addEventListener("click", () => {
        setTheme(root.getAttribute("data-theme") === "dark" ? "light" : "dark");
      });
    }
  }

  function initVideo() {
    const video = document.getElementById("promo-video");
    const overlay = document.getElementById("video-play-btn");
    const replay = document.getElementById("video-replay-btn");
    if (!video || !overlay) return;
    overlay.addEventListener("click", () => {
      video.play().catch(() => {});
    });
    video.addEventListener("play", () => overlay.classList.add("hidden"));
    video.addEventListener("pause", () => {
      if (video.currentTime === 0 || video.ended) overlay.classList.remove("hidden");
    });
    video.addEventListener("ended", () => overlay.classList.remove("hidden"));
    if (replay) {
      replay.addEventListener("click", () => {
        video.currentTime = 0;
        video.play().catch(() => {});
      });
    }
  }

  function initModals() {
    const lightbox = document.getElementById("lightbox");
    const lbImg = document.getElementById("lightbox-img");
    const lbCap = document.getElementById("lightbox-caption");
    const donate = document.getElementById("donate-modal");

    function openModal(el) {
      if (!el) return;
      el.hidden = false;
      document.body.style.overflow = "hidden";
    }
    function closeModal(el) {
      if (!el) return;
      el.hidden = true;
      document.body.style.overflow = "";
    }

    document.querySelectorAll("[data-full]").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (lbImg) lbImg.src = btn.getAttribute("data-full") || "";
        if (lbCap) lbCap.textContent = btn.getAttribute("data-caption") || "";
        openModal(lightbox);
      });
    });

    const donateBtn = document.getElementById("btn-open-donate");
    if (donateBtn) donateBtn.addEventListener("click", () => openModal(donate));

    document.querySelectorAll("[data-close]").forEach((el) => {
      el.addEventListener("click", () => closeModal(document.getElementById(el.getAttribute("data-close"))));
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        if (lightbox && !lightbox.hidden) closeModal(lightbox);
        if (donate && !donate.hidden) closeModal(donate);
      }
    });
  }

  function initShare() {
    const btn = document.getElementById("btn-copy-share");
    if (!btn) return;
    btn.addEventListener("click", async () => {
      const shareText = "StarStream Pro（星流）— 免费开源的三端媒体嗅探与下载器：https://github.com/xuewexin/StarStream";
      try {
        await navigator.clipboard.writeText(shareText);
        showToast("已复制推荐链接，感谢分享与 Star！");
      } catch {
        showToast("仓库地址：github.com/xuewexin/StarStream");
      }
    });
  }

  function initReveal() {
    const items = document.querySelectorAll(".reveal");
    if (!("IntersectionObserver" in window)) {
      items.forEach((el) => el.classList.add("visible"));
      return;
    }
    const io = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add("visible");
            io.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.12 }
    );
    items.forEach((el) => io.observe(el));
  }

  initTheme();
  initVideo();
  initModals();
  initShare();
  initReveal();
  initLiveStats();
})();
