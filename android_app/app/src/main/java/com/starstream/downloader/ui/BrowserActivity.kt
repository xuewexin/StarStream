package com.starstream.downloader.ui

import android.annotation.SuppressLint
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.inputmethod.EditorInfo
import android.webkit.*
import android.widget.*
import androidx.activity.OnBackPressedCallback
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.core.view.GravityCompat
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.drawerlayout.widget.DrawerLayout
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import androidx.swiperefreshlayout.widget.SwipeRefreshLayout
import com.google.android.material.bottomsheet.BottomSheetDialog
import com.starstream.downloader.R
import com.starstream.downloader.browser.SnifferScripts
import com.starstream.downloader.core.*
import kotlinx.coroutines.*
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.util.UUID
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.TimeUnit

class BrowserActivity : AppCompatActivity() {

    private data class BrowserTab(
        val id: String = UUID.randomUUID().toString().take(8),
        var webView: WebView? = null,
        @Volatile var currentUrl: String = "",
        @Volatile var currentTitle: String = "新标签页",
        var isStartPage: Boolean = true,
        val sniffedList: CopyOnWriteArrayList<SniffedMedia> = CopyOnWriteArrayList(),
        val seenKeys: MutableSet<String> = mutableSetOf(),
        val titleCandidates: CopyOnWriteArrayList<String> = CopyOnWriteArrayList(),
        @Volatile var prefExtractedTitle: String = ""
    )

    private lateinit var drawerLayout: DrawerLayout
    private lateinit var swipeBrowser: SwipeRefreshLayout
    private lateinit var webViewContainer: FrameLayout
    private lateinit var etUrl: EditText
    private lateinit var progressBar: ProgressBar
    private lateinit var tvSniffedCount: TextView
    private lateinit var btnTabsDrawer: TextView
    private lateinit var btnBookmark: ImageButton
    private lateinit var startPageContainer: View
    private lateinit var tvEngineHint: TextView
    private lateinit var uaChipsRow: LinearLayout
    private lateinit var engineChipsRow: LinearLayout
    private lateinit var bookmarkFoldersRow: LinearLayout
    private lateinit var bookmarksBody: View
    private lateinit var ivBookmarksChevron: ImageView
    private lateinit var bookmarksContainer: LinearLayout
    private lateinit var tvBookmarksEmpty: TextView
    private lateinit var purePlatformsBody: View
    private lateinit var ivPureChevron: ImageView
    private lateinit var btnIncognito: TextView
    private lateinit var incognitoBanner: View
    private lateinit var historyBody: View
    private lateinit var ivHistoryChevron: ImageView
    private lateinit var historyPreviewContainer: LinearLayout
    private lateinit var tvHistoryEmpty: TextView
    private lateinit var etHomeSearch: EditText
    private lateinit var drawerTabsList: LinearLayout
    private lateinit var drawerBookmarksList: LinearLayout

    private var selectedBookmarkFolder: String = "全部"

    private val tabs = mutableListOf<BrowserTab>()
    private var activeTabIndex = 0
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)

    @Volatile private var cachedUserAgent: String = ""
    @Volatile private var cachedAdBlock: Boolean = true
    @Volatile private var cachedSniffExts: Set<String> = emptySet()

    private val probeClient by lazy {
        OkHttpClient.Builder()
            .connectTimeout(6, TimeUnit.SECONDS)
            .readTimeout(8, TimeUnit.SECONDS)
            .followRedirects(true)
            .build()
    }

    private val uaProfiles = listOf(
        "native_android" to "本机默认(过CF)",
        "chrome_pc" to "Chrome 桌面",
        "chrome_mobile" to "Chrome 手机",
        "edge_pc" to "Edge 桌面",
        "safari_ios" to "Safari iOS",
        "firefox_pc" to "Firefox 桌面"
    )

    private val engines = listOf(
        "baidu" to "百度",
        "google" to "Google",
        "bing" to "Bing",
        "duckduckgo" to "DuckDuckGo",
        "yandex" to "Yandex"
    )

    private val adTrackerHosts = setOf(
        "doubleclick.net", "googlesyndication.com", "google-analytics.com",
        "googletagmanager.com", "cnzz.com", "umeng.com", "hm.baidu.com",
        "pos.baidu.com", "cpro.baidu.com", "adservice.google.com"
    )

    private fun syncConfigFlags() {
        cachedUserAgent = AppConfig.getUserAgentString()
        cachedAdBlock = AppConfig.adBlockEnabled
        cachedSniffExts = AppConfig.getSniffExtensions().map { it.lowercase() }.toSet()
    }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        AppConfig.init(this)
        setContentView(R.layout.activity_browser)
        syncConfigFlags()

        drawerLayout = findViewById(R.id.browser_drawer_layout)
        val mainRoot = findViewById<View>(R.id.browser_main_root)
        val leftDrawer = findViewById<View>(R.id.drawer_tabs_panel)
        val rightDrawer = findViewById<View>(R.id.drawer_bookmarks_panel)

        ViewCompat.setOnApplyWindowInsetsListener(mainRoot) { v, wi ->
            val insets = wi.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
            v.setPadding(insets.left, insets.top, insets.right, insets.bottom)
            wi
        }
        ViewCompat.setOnApplyWindowInsetsListener(leftDrawer) { v, wi ->
            val insets = wi.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
            v.setPadding(36, insets.top + 28, 36, insets.bottom + 28)
            wi
        }
        ViewCompat.setOnApplyWindowInsetsListener(rightDrawer) { v, wi ->
            val insets = wi.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
            v.setPadding(36, insets.top + 28, 36, insets.bottom + 28)
            wi
        }

        swipeBrowser = findViewById(R.id.swipe_browser)
        webViewContainer = findViewById(R.id.webview_container)
        etUrl = findViewById(R.id.et_url)
        progressBar = findViewById(R.id.web_progress)
        tvSniffedCount = findViewById(R.id.tv_sniffed_count)
        btnTabsDrawer = findViewById(R.id.btn_tabs_drawer)
        btnBookmark = findViewById(R.id.btn_bookmark)
        startPageContainer = findViewById(R.id.start_page_container)
        tvEngineHint = findViewById(R.id.tv_engine_hint)
        uaChipsRow = findViewById(R.id.ua_chips_row)
        engineChipsRow = findViewById(R.id.engine_chips_row)
        bookmarkFoldersRow = findViewById(R.id.bookmark_folders_row)
        purePlatformsBody = findViewById(R.id.pure_platforms_body)
        ivPureChevron = findViewById(R.id.iv_pure_chevron)
        btnIncognito = findViewById(R.id.btn_incognito)
        incognitoBanner = findViewById(R.id.incognito_banner)
        bookmarksBody = findViewById(R.id.bookmarks_body)
        ivBookmarksChevron = findViewById(R.id.iv_bookmarks_chevron)
        bookmarksContainer = findViewById(R.id.bookmarks_container)
        tvBookmarksEmpty = findViewById(R.id.tv_bookmarks_empty)
        historyBody = findViewById(R.id.history_body)
        ivHistoryChevron = findViewById(R.id.iv_history_chevron)
        historyPreviewContainer = findViewById(R.id.history_preview_container)
        tvHistoryEmpty = findViewById(R.id.tv_history_empty)
        findViewById<View>(R.id.btn_all_history).setOnClickListener { showHistoryDialog() }
        findViewById<View>(R.id.btn_refresh_identity).setOnClickListener { refreshIdentity() }
        findViewById<View>(R.id.btn_new_bookmark_folder).setOnClickListener { promptCreateBookmarkFolder() }
        btnIncognito.setOnClickListener { setIncognitoMode(!incognitoMode) }
        findViewById<View>(R.id.btn_exit_incognito).setOnClickListener { setIncognitoMode(false) }
        findViewById<View>(R.id.header_pure_toggle).setOnClickListener {
            AppConfig.purePlatformsExpanded = !AppConfig.purePlatformsExpanded
            applyExpandStates()
        }
        findViewById<View>(R.id.header_bookmarks_toggle).setOnClickListener {
            AppConfig.bookmarksExpanded = !AppConfig.bookmarksExpanded
            applyExpandStates()
        }
        findViewById<View>(R.id.header_history_toggle).setOnClickListener {
            AppConfig.historyExpanded = !AppConfig.historyExpanded
            applyExpandStates()
        }
        applyExpandStates()
        updateIncognitoUi()
        etHomeSearch = findViewById(R.id.et_home_search)
        drawerTabsList = findViewById(R.id.drawer_tabs_list)
        drawerBookmarksList = findViewById(R.id.drawer_bookmarks_list)

        val p = ThemeManager.current()
        swipeBrowser.setColorSchemeColors(p.accent)
        swipeBrowser.setProgressBackgroundColorSchemeColor(p.bgCard)
        swipeBrowser.setOnChildScrollUpCallback { _, _ ->
            val tab = currentTab()
            tab.isStartPage || (tab.webView?.scrollY ?: 0) > 0
        }
        swipeBrowser.setOnRefreshListener {
            val tab = currentTab()
            if (!tab.isStartPage && tab.webView != null) {
                tab.webView?.reload()
            } else {
                swipeBrowser.isRefreshing = false
            }
        }

        if (tabs.isEmpty()) {
            val saved = AppConfig.getSavedTabs()
            if (saved.isNotEmpty()) {
                saved.forEach { st ->
                    tabs.add(
                        BrowserTab(
                            id = st.id,
                            currentUrl = st.currentUrl,
                            currentTitle = st.currentTitle,
                            isStartPage = st.isStartPage || !st.currentUrl.startsWith("http")
                        )
                    )
                }
                activeTabIndex = AppConfig.savedActiveTabIndex.coerceIn(0, tabs.lastIndex)
            } else {
                tabs.add(BrowserTab())
                activeTabIndex = 0
            }
        }

        findViewById<View>(R.id.btn_exit_browser).setOnClickListener { finish() }
        btnTabsDrawer.setOnClickListener {
            renderTabsDrawer()
            drawerLayout.openDrawer(GravityCompat.START)
        }
        findViewById<View>(R.id.btn_new_tab).setOnClickListener {
            tabs.add(BrowserTab())
            switchToTab(tabs.lastIndex)
            drawerLayout.closeDrawer(GravityCompat.START)
        }

        findViewById<View>(R.id.btn_home).setOnClickListener { showStartPageForActiveTab() }
        findViewById<View>(R.id.btn_back).setOnClickListener {
            val tab = currentTab()
            val wv = tab.webView
            if (!tab.isStartPage && wv != null && wv.canGoBack()) wv.goBack() else showStartPageForActiveTab()
        }
        findViewById<View>(R.id.btn_forward).setOnClickListener {
            val tab = currentTab()
            if (!tab.isStartPage) tab.webView?.takeIf { it.canGoForward() }?.goForward()
        }
        findViewById<View>(R.id.btn_refresh).setOnClickListener {
            val tab = currentTab()
            if (tab.isStartPage) {
                renderStartPageHeaders()
                renderBookmarks()
            } else {
                tab.webView?.reload()
            }
        }

        btnBookmark.setOnClickListener {
            val tab = currentTab()
            val u = tab.currentUrl.ifBlank { etUrl.text.toString().trim() }
            if (tab.isStartPage || !u.startsWith("http")) {
                Toast.makeText(this, "请先打开一个网页再收藏", Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            if (AppConfig.isBookmarked(u)) {
                ThemeManager.dialogBuilder(this)
                    .setTitle("管理当前网页收藏")
                    .setItems(arrayOf("更换所在文件夹", "取消收藏该网页")) { _, w ->
                        if (w == 0) {
                            promptBookmarkIntoFolder(tab.currentTitle, u)
                        } else {
                            AppConfig.removeBookmark(u)
                            updateBookmarkIcon(u)
                            renderBookmarks()
                            Toast.makeText(this, "已取消收藏", Toast.LENGTH_SHORT).show()
                        }
                    }
                    .show()
            } else {
                promptBookmarkIntoFolder(tab.currentTitle, u)
            }
        }

        etUrl.setOnEditorActionListener { _, actionId, _ ->
            if (actionId == EditorInfo.IME_ACTION_GO) {
                navigateTo(etUrl.text.toString())
                true
            } else false
        }
        findViewById<Button>(R.id.btn_home_search).setOnClickListener { navigateTo(etHomeSearch.text.toString()) }
        findViewById<View>(R.id.btn_pure_douyin)?.setOnClickListener { openPurePlatform("douyin") }
        findViewById<View>(R.id.btn_pure_bili)?.setOnClickListener { openPurePlatform("bilibili") }
        findViewById<View>(R.id.btn_pure_xhs)?.setOnClickListener { openPurePlatform("xiaohongshu") }
        findViewById<View>(R.id.btn_pure_kuaishou)?.setOnClickListener { openPurePlatform("kuaishou") }
        findViewById<View>(R.id.btn_pure_youtube)?.setOnClickListener { openPurePlatform("youtube") }
        findViewById<View>(R.id.btn_pure_tiktok)?.setOnClickListener { openPurePlatform("tiktok") }
        etHomeSearch.setOnEditorActionListener { _, actionId, _ ->
            if (actionId == EditorInfo.IME_ACTION_SEARCH || actionId == EditorInfo.IME_ACTION_GO) {
                navigateTo(etHomeSearch.text.toString())
                true
            } else false
        }

        findViewById<View>(R.id.btn_sniffed_sheet).setOnClickListener { showSniffedBottomSheet() }
        findViewById<View>(R.id.btn_series_crawl).setOnClickListener { openSeriesPicker() }
        findViewById<View>(R.id.btn_deep_parse).setOnClickListener {
            val tab = currentTab()
            val u = tab.currentUrl.ifBlank { etUrl.text.toString().trim() }
            if (u.startsWith("http")) {
                startActivity(Intent(this, ParserActivity::class.java).putExtra("initial_url", u))
            } else {
                Toast.makeText(this, "请先打开网页或输入链接", Toast.LENGTH_SHORT).show()
            }
        }
        findViewById<View>(R.id.btn_browser_menu).setOnClickListener { showBrowserMenu() }

        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                if (drawerLayout.isDrawerOpen(GravityCompat.START)) {
                    drawerLayout.closeDrawer(GravityCompat.START)
                } else if (drawerLayout.isDrawerOpen(GravityCompat.END)) {
                    drawerLayout.closeDrawer(GravityCompat.END)
                } else if (!currentTab().isStartPage) {
                    val wv = currentTab().webView
                    if (wv != null && wv.canGoBack()) {
                        wv.goBack()
                    } else {
                        // 仅剩单个网页时，左滑返回先回到浏览器主页
                        showStartPageForActiveTab()
                    }
                } else {
                    persistTabsState()
                    isEnabled = false
                    onBackPressedDispatcher.onBackPressed()
                }
            }
        })

        switchToTab(activeTabIndex)
        val openUrlExtra = intent?.getStringExtra("open_url") ?: ""
        if (openUrlExtra.startsWith("http")) {
            navigateTo(openUrlExtra)
        }
    }

    override fun onResume() {
        super.onResume()
        syncConfigFlags()
        ThemeManager.applyTheme(this, findViewById(R.id.browser_drawer_layout))
        tabs.forEach { t ->
            val lowU = t.currentUrl.lowercase()
            if (!lowU.contains("kuaishou.com") && !lowU.contains("chenzhongtech.com") && !lowU.contains("gifshow.com")) {
                t.webView?.settings?.userAgentString = cachedUserAgent
            }
        }
        if (currentTab().isStartPage) {
            renderStartPageHeaders()
            renderBookmarks()
            renderHistoryPreview()
        }
    }

    override fun onPause() {
        super.onPause()
        persistTabsState()
    }

    override fun onStop() {
        super.onStop()
        persistTabsState()
    }

    override fun onDestroy() {
        if (incognitoMode) {
            wipeIncognitoTraces()
        } else {
            persistTabsState()
        }
        scope.cancel()
        tabs.forEach { tab ->
            tab.webView?.let { wv ->
                wv.stopLoading()
                wv.removeJavascriptInterface("StarStreamBridge")
                wv.destroy()
            }
            tab.webView = null
        }
        super.onDestroy()
    }

    private fun currentTab(): BrowserTab {
        if (tabs.isEmpty()) tabs.add(BrowserTab())
        activeTabIndex = activeTabIndex.coerceIn(0, tabs.lastIndex)
        return tabs[activeTabIndex]
    }

    private fun persistTabsState() {
        if (incognitoMode) return
        val stateList = tabs.map {
            AppConfig.SavedTabState(
                id = it.id,
                currentUrl = it.currentUrl,
                currentTitle = it.currentTitle,
                isStartPage = it.isStartPage
            )
        }
        AppConfig.saveTabsState(stateList, activeTabIndex)
    }

    private fun switchToTab(index: Int) {
        if (tabs.isEmpty()) tabs.add(BrowserTab())
        activeTabIndex = index.coerceIn(0, tabs.lastIndex)
        val tab = currentTab()
        btnTabsDrawer.text = tabs.size.toString()

        webViewContainer.removeAllViews()
        swipeBrowser.isRefreshing = false
        if (tab.isStartPage || !tab.currentUrl.startsWith("http")) {
            tab.isStartPage = true
            swipeBrowser.visibility = View.GONE
            startPageContainer.visibility = View.VISIBLE
            progressBar.visibility = View.GONE
            etUrl.setText("")
            updateBookmarkIcon("")
            renderStartPageHeaders()
            renderBookmarks()
            renderHistoryPreview()
        } else {
            val needInitialLoad = tab.webView == null
            val wv = ensureWebViewForTab(tab)
            if (wv == null) {
                tab.isStartPage = true
                switchToTab(activeTabIndex)
                return
            }
            startPageContainer.visibility = View.GONE
            swipeBrowser.visibility = View.VISIBLE
            webViewContainer.addView(
                wv,
                FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
            )
            etUrl.setText(tab.currentUrl)
            updateBookmarkIcon(tab.currentUrl)
            if (needInitialLoad) {
                wv.loadUrl(tab.currentUrl)
            }
        }
        updateSniffBadge()
        persistTabsState()
    }

    private fun showStartPageForActiveTab() {
        val tab = currentTab()
        tab.isStartPage = true
        tab.currentUrl = ""
        tab.currentTitle = "新标签页"
        switchToTab(activeTabIndex)
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun ensureWebViewForTab(tab: BrowserTab): WebView? {
        tab.webView?.let { return it }
        val wv = try {
            WebView(this)
        } catch (e: Throwable) {
            Toast.makeText(this, "WebView 初始化失败: ${e.message}", Toast.LENGTH_LONG).show()
            return null
        }
        try {
            CookieManager.getInstance().setAcceptCookie(true)
            CookieManager.getInstance().setAcceptThirdPartyCookies(wv, true)
        } catch (_: Throwable) {}

        wv.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            databaseEnabled = !incognitoMode
            saveFormData = !incognitoMode
            cacheMode = if (incognitoMode) WebSettings.LOAD_NO_CACHE else WebSettings.LOAD_DEFAULT
            javaScriptCanOpenWindowsAutomatically = true
            setSupportMultipleWindows(true)
            mediaPlaybackRequiresUserGesture = false
            mixedContentMode = WebSettings.MIXED_CONTENT_ALWAYS_ALLOW
            useWideViewPort = true
            loadWithOverviewMode = true
            builtInZoomControls = true
            displayZoomControls = false
            userAgentString = cachedUserAgent
        }

        wv.addJavascriptInterface(object {
            @JavascriptInterface
            fun onMediaFound(
                url: String,
                mediaType: String,
                title: String,
                pageUrl: String,
                durationSec: Int,
                resolution: String
            ) {
                recordCandidate(tab, url, mediaType, title, pageUrl, durationSec, resolution, 0L)
            }

            @JavascriptInterface
            fun onMediaFoundDetailed(
                url: String,
                mediaType: String,
                title: String,
                pageUrl: String,
                durationSec: Int,
                resolution: String,
                candidatesJson: String,
                titleMatched: Boolean
            ) {
                val parsed = mutableListOf<String>()
                try {
                    val arr = org.json.JSONArray(candidatesJson)
                    for (i in 0 until arr.length()) {
                        val s = arr.optString(i).trim()
                        if (s.isNotEmpty() && !parsed.contains(s)) parsed.add(s)
                    }
                } catch (_: Throwable) {}
                recordCandidate(tab, url, mediaType, title, pageUrl, durationSec, resolution, 0L, parsed, titleMatched)
            }

            @JavascriptInterface
            fun onDouyinCatalog(itemsJson: String) {
                try {
                    val arr = org.json.JSONArray(itemsJson)
                    val map = dyCatalogByTab.getOrPut(tab) { java.util.concurrent.ConcurrentHashMap() }
                    for (i in 0 until arr.length()) {
                        val obj = arr.optJSONObject(i) ?: continue
                        val aid = obj.optString("awemeId", "").trim()
                        if (aid.isEmpty()) continue
                        val vArr = obj.optJSONArray("allVideoUrls")
                        if (vArr != null) {
                            for (j in 0 until vArr.length()) {
                                extractDouyinUrlKeys(vArr.optString(j)).forEach { k -> map[k] = "$aid|video" }
                            }
                        }
                        val aArr = obj.optJSONArray("allAudioUrls")
                        if (aArr != null) {
                            for (j in 0 until aArr.length()) {
                                extractDouyinUrlKeys(aArr.optString(j)).forEach { k -> map[k] = "$aid|audio" }
                            }
                        }
                    }
                } catch (_: Throwable) {}
            }

            @JavascriptInterface
            fun onDouyinActive(
                videoUrl: String,
                audioUrl: String,
                awemeId: String,
                vid: String,
                title: String,
                pageUrl: String,
                durationSec: Int,
                resolution: String,
                candidatesJson: String
            ) {
                if (awemeId.isBlank() || videoUrl.isBlank()) return
                if (AppConfig.isExcludedBySitePreferences(pageUrl.ifBlank { tab.currentUrl }, videoUrl, title)) return
                dyActiveAwemeByTab[tab] = awemeId
                val parsedCands = mutableListOf<String>()
                try {
                    val arr = org.json.JSONArray(candidatesJson)
                    for (i in 0 until arr.length()) {
                        val s = arr.optString(i).trim()
                        if (s.isNotEmpty() && !parsedCands.contains(s)) parsedCands.add(s)
                    }
                } catch (_: Throwable) {}

                val headers = mutableMapOf<String, String>()
                headers["Referer"] = if (pageUrl.startsWith("http")) pageUrl else "https://www.douyin.com/"
                headers["User-Agent"] = cachedUserAgent
                val cookie = try { CookieManager.getInstance().getCookie(pageUrl.ifEmpty { videoUrl }) ?: "" } catch (_: Throwable) { "" }
                if (cookie.isNotBlank()) headers["Cookie"] = cookie

                val cleanTitle = title.trim().ifBlank { "抖音视频" }
                    .removePrefix("[音画合一] ").removePrefix("[抖音音画合一] ")
                val displayTitle = if (audioUrl.isNotBlank()) "[抖音音画合一] $cleanTitle" else cleanTitle
                val mType = if (audioUrl.isNotBlank()) "dual_dash" else "video"

                synchronized(tab.seenKeys) {
                    tab.sniffedList.forEach { it.isActive = false }
                    val existingIdx = tab.sniffedList.indexOfFirst {
                        (it.awemeId.isNotBlank() && it.awemeId == awemeId && it.mediaType != "audio") ||
                            normalizeDedupKey(it.url) == normalizeDedupKey(videoUrl)
                    }
                    if (existingIdx >= 0) {
                        val existing = tab.sniffedList.removeAt(existingIdx)
                        existing.awemeId = awemeId
                        if (vid.isNotBlank()) existing.vid = vid
                        if (audioUrl.isNotBlank()) {
                            existing.audioUrl = audioUrl
                            existing.mediaType = "dual_dash"
                        }
                        if (durationSec > 0) existing.durationSec = durationSec
                        if (resolution.isNotBlank()) existing.resolution = resolution
                        existing.title = displayTitle
                        existing.titleMatched = true
                        existing.isActive = true
                        existing.activeTimestamp = System.currentTimeMillis()
                        tab.sniffedList.add(0, existing)
                    } else {
                        tab.seenKeys.add(normalizeDedupKey(videoUrl))
                        tab.sniffedList.add(
                            0,
                            SniffedMedia(
                                id = "dy_$awemeId",
                                title = displayTitle,
                                url = videoUrl,
                                audioUrl = audioUrl,
                                mediaType = mType,
                                resolution = resolution,
                                durationSec = durationSec,
                                fileExt = "mp4",
                                pageUrl = pageUrl,
                                headers = headers,
                                titleCandidates = parsedCands.take(12).toMutableList(),
                                titleMatched = parsedCands.isNotEmpty(),
                                awemeId = awemeId,
                                vid = vid,
                                isActive = true,
                                activeTimestamp = System.currentTimeMillis()
                            )
                        )
                    }
                    // 移除同 awemeId 的冗余纯音频轨卡片
                    tab.sniffedList.removeAll { it.awemeId == awemeId && it.mediaType == "audio" }
                }
                if (currentTab() === tab) updateSniffBadge()
            }

            @JavascriptInterface
            fun onTitleCandidatesFound(candidatesJson: String, pageUrl: String) {
                try {
                    val arr = org.json.JSONArray(candidatesJson)
                    val parsed = mutableListOf<String>()
                    for (i in 0 until arr.length()) {
                        val s = arr.optString(i).trim()
                        if (s.isNotEmpty() && !parsed.contains(s)) parsed.add(s)
                    }
                    if (parsed.isNotEmpty()) {
                        tab.titleCandidates.clear()
                        tab.titleCandidates.addAll(parsed.take(12))
                        tab.sniffedList.forEach { item ->
                            if (pageUrl.isBlank() || item.pageUrl.isBlank() || item.pageUrl == pageUrl) {
                                parsed.forEach { c ->
                                    if (!item.titleCandidates.contains(c)) item.titleCandidates.add(c)
                                }
                            }
                        }
                    }
                } catch (_: Throwable) {}
            }
        }, "StarStreamBridge")

        wv.setDownloadListener { url, _, contentDisposition, mimetype, contentLength ->
            if (!url.startsWith("http")) return@setDownloadListener
            val guessedTitle = URLUtil.guessFileName(url, contentDisposition, mimetype)
            recordCandidate(tab, url, "", guessedTitle, tab.currentUrl, 0, "", contentLength.coerceAtLeast(0L))
            runOnUiThread {
                if (!isFinishing) {
                    Toast.makeText(this, "已捕获可下载文件: $guessedTitle", Toast.LENGTH_SHORT).show()
                    showSniffedBottomSheet()
                }
            }
        }

        wv.webChromeClient = object : WebChromeClient() {
            override fun onProgressChanged(view: WebView?, newProgress: Int) {
                if (isFinishing || currentTab() !== tab || tab.isStartPage) return
                progressBar.visibility = if (newProgress < 100) View.VISIBLE else View.GONE
                progressBar.progress = newProgress
                if (newProgress >= 100) {
                    swipeBrowser.isRefreshing = false
                }
            }

            override fun onReceivedTitle(view: WebView?, title: String?) {
                if (!title.isNullOrBlank()) {
                    tab.currentTitle = title
                    if (tab.currentUrl.startsWith("http") && !incognitoMode) {
                        AppConfig.recordHistory(title, tab.currentUrl)
                        persistTabsState()
                    }
                }
            }

            override fun onCreateWindow(
                view: WebView?,
                isDialog: Boolean,
                isUserGesture: Boolean,
                resultMsg: android.os.Message?
            ): Boolean {
                val msg = resultMsg ?: return false
                val transport = msg.obj as? WebView.WebViewTransport ?: return false
                val mainHandler = android.os.Handler(android.os.Looper.getMainLooper())
                val tmpWv = WebView(this@BrowserActivity).apply {
                    settings.javaScriptEnabled = true
                    settings.userAgentString = view?.settings?.userAgentString ?: cachedUserAgent
                    var cleaned = false
                    fun safeDestroy(w: WebView?) {
                        if (cleaned) return
                        cleaned = true
                        mainHandler.post {
                            try {
                                w?.stopLoading()
                                w?.destroy()
                            } catch (_: Throwable) {}
                        }
                    }
                    mainHandler.postDelayed({ safeDestroy(this) }, 8000L)
                    webViewClient = object : WebViewClient() {
                        override fun onPageStarted(v: WebView?, url: String?, favicon: android.graphics.Bitmap?) {
                            if (!url.isNullOrBlank() && url.startsWith("http")) {
                                view?.loadUrl(url)
                                safeDestroy(v)
                            }
                        }
                        override fun shouldOverrideUrlLoading(v: WebView?, request: WebResourceRequest?): Boolean {
                            val targetUrl = request?.url?.toString() ?: return true
                            if (targetUrl.startsWith("http")) {
                                view?.loadUrl(targetUrl)
                            }
                            safeDestroy(v)
                            return true
                        }
                    }
                }
                transport.webView = tmpWv
                msg.sendToTarget()
                return true
            }
        }

        wv.webViewClient = object : WebViewClient() {
            override fun onPageStarted(view: WebView?, url: String?, favicon: android.graphics.Bitmap?) {
                val safeUrl = url ?: ""
                tab.currentUrl = safeUrl
                if (safeUrl.startsWith("http")) {
                    tab.isStartPage = false
                    persistTabsState()
                }
                if (!isFinishing && currentTab() === tab && safeUrl.isNotEmpty()) {
                    etUrl.setText(safeUrl)
                    updateBookmarkIcon(safeUrl)
                }
                tab.sniffedList.clear()
                tab.titleCandidates.clear()
                tab.prefExtractedTitle = ""
                dyCatalogByTab.remove(tab)
                dyActiveAwemeByTab.remove(tab)
                synchronized(tab.seenKeys) { tab.seenKeys.clear() }
                if (currentTab() === tab) updateSniffBadge()
                val lowStart = safeUrl.lowercase()
                if (lowStart.contains("91porn")) {
                    try {
                        val cm = CookieManager.getInstance()
                        val cur = cm.getCookie(safeUrl) ?: ""
                        if (!cur.contains("language=")) {
                            cm.setCookie(safeUrl, "language=cn_CN; path=/")
                            cm.flush()
                        }
                    } catch (_: Throwable) {}
                }
                if (lowStart.startsWith("http") && (lowStart.contains("douyin.com") || lowStart.contains("iesdouyin.com"))) {
                    view?.evaluateJavascript(SnifferScripts.buildInjectSnifferJs(AppConfig.getSniffExtensions()), null)
                }
            }

            override fun onPageFinished(view: WebView?, url: String?) {
                val safeUrl = url ?: ""
                tab.currentUrl = safeUrl
                if (!isFinishing) {
                    swipeBrowser.isRefreshing = false
                    if (currentTab() === tab && safeUrl.isNotEmpty()) {
                        etUrl.setText(safeUrl)
                        updateBookmarkIcon(safeUrl)
                    }
                    val pageTitle = view?.title?.trim().orEmpty()
                    if (pageTitle.isNotBlank()) tab.currentTitle = pageTitle
                    if (safeUrl.startsWith("http") && !incognitoMode) {
                        AppConfig.recordHistory(tab.currentTitle, safeUrl)
                        persistTabsState()
                    }
                    try {
                        CookieManager.getInstance().flush()
                    } catch (_: Throwable) {}

                    // 关键防风控：处于 Cloudflare / 人机验证质询页时，严禁注入嗅探钩子，避免破坏 Turnstile 原生浏览器完整性校验
                    val lowUrl = safeUrl.lowercase()
                    val lowTitle = pageTitle.lowercase()
                    val isCfChallenge =
                        lowUrl.contains("/cdn-cgi/challenge-platform") ||
                        lowUrl.contains("challenges.cloudflare.com") ||
                        lowUrl.contains("/cdn-cgi/l/chk_") ||
                        lowTitle.contains("just a moment") ||
                        lowTitle.contains("attention required") ||
                        lowTitle.contains("请稍候")

                    if (isCfChallenge) {
                        if (AppConfig.uaProfile != "native_android" && AppConfig.uaProfile != "chrome_mobile") {
                            Toast.makeText(
                                this@BrowserActivity,
                                "检测到 Cloudflare 验证：建议切为「本机默认(过CF)」UA 以避免桌面指纹冲突",
                                Toast.LENGTH_LONG
                            ).show()
                        }
                    } else {
                        view?.evaluateJavascript(SnifferScripts.buildInjectSnifferJs(AppConfig.getSniffExtensions()), null)
                        val sitePrefs = AppConfig.getSitePreferences(safeUrl).filter { it.prefMode != "exclude" }
                        val tLocs = sitePrefs.mapNotNull { it.titleLocator.takeIf { tl -> tl.isNotBlank() } }.distinct()
                        if (tLocs.isNotEmpty()) {
                            val tLocArr = org.json.JSONArray(tLocs).toString()
                            val probeJs = """
                                (function(){
                                  try {
                                    var rules = $tLocArr;
                                    var res = [];
                                    for (var i = 0; i < rules.length; i++) {
                                      var r = String(rules[i] || '').trim();
                                      var el = null;
                                      if (r.indexOf('id:') === 0 && r.indexOf('>') > 0) {
                                        var p = r.slice(3).split('>');
                                        el = document.querySelector('#' + p[0] + ' ' + p[1]);
                                      } else if (r.indexOf('class:') === 0 && r.indexOf('>') > 0) {
                                        var p2 = r.slice(6).split('>');
                                        el = document.querySelector('.' + p2[0] + ' ' + p2[1]);
                                      } else if (r.indexOf('tag:') === 0) {
                                        el = document.querySelector(r.slice(4));
                                      } else if (r.indexOf('meta:') === 0) {
                                        var mk = r.slice(5);
                                        var mel = document.querySelector('meta[property="' + mk + '"],meta[name="' + mk + '"]');
                                        if (mel && mel.content) { res.push(mel.content.trim()); continue; }
                                      } else if (r.charAt(0) === '.' || r.charAt(0) === '#' || /^[a-z0-9]+(\.[a-z0-9_-]+)?$/i.test(r)) {
                                        el = document.querySelector(r);
                                      }
                                      if (el && el.textContent) {
                                        var t = el.textContent.replace(/\s+/g, ' ').replace(/^(?:正在播放|当前播放|在线播放|高清观看|免费观看)\s*[:：]?\s*/i, '').trim();
                                        if (t.length >= 2) res.push(t);
                                      }
                                    }
                                    return res.length ? JSON.stringify(res) : '';
                                  } catch(e) { return ''; }
                                })();
                            """.trimIndent()
                            view?.evaluateJavascript(probeJs) { jsonOut ->
                                val cleaned = jsonOut?.trim()?.removeSurrounding("\"")?.replace("\\\"", "\"")?.replace("\\\\", "\\").orEmpty()
                                if (cleaned.startsWith("[")) {
                                    try {
                                        val arr = org.json.JSONArray(cleaned)
                                        if (arr.length() > 0) {
                                            val topT = arr.optString(0).trim()
                                            if (topT.isNotBlank()) {
                                                tab.prefExtractedTitle = topT
                                                tab.titleCandidates.remove(topT)
                                                tab.titleCandidates.add(0, topT)
                                                tab.currentTitle = topT
                                                val pk = AppConfig.normalizePageKey(safeUrl)
                                                val hasExactTitle = pk.isNotEmpty() && sitePrefs.any { it.pageKey == pk && it.title.isNotBlank() }
                                                if (!hasExactTitle) {
                                                    var changed = false
                                                    tab.sniffedList.forEach { sm ->
                                                        if (sm.pageUrl.isBlank() || sm.pageUrl == safeUrl) {
                                                            val pfx = when {
                                                                sm.title.startsWith("[抖音音画合一] ") -> "[抖音音画合一] "
                                                                sm.title.startsWith("[音画合一] ") -> "[音画合一] "
                                                                sm.title.startsWith("[独立音频] ") -> "[独立音频] "
                                                                else -> ""
                                                            }
                                                            sm.title = "$pfx$topT"
                                                            sm.titleCandidates.remove(topT)
                                                            sm.titleCandidates.add(0, topT)
                                                            sm.titleMatched = true
                                                            changed = true
                                                        }
                                                    }
                                                    if (changed && currentTab() === tab) updateSniffBadge()
                                                }
                                            }
                                        }
                                    } catch (_: Throwable) {}
                                }
                            }
                        }
                        if (pureMediaMode) {
                            view?.evaluateJavascript(SnifferScripts.PURE_MEDIA_CSS_JS, null)
                        }
                    }
                }
            }

            override fun onReceivedError(
                view: WebView?,
                request: WebResourceRequest?,
                error: android.webkit.WebResourceError?
            ) {
                super.onReceivedError(view, request, error)
                if (request?.isForMainFrame == true && !isFinishing) {
                    swipeBrowser.isRefreshing = false
                    val desc = error?.description?.toString().orEmpty()
                    Toast.makeText(this@BrowserActivity, "页面加载失败: $desc", Toast.LENGTH_SHORT).show()
                }
            }

            override fun onReceivedHttpError(
                view: WebView?,
                request: WebResourceRequest?,
                errorResponse: WebResourceResponse?
            ) {
                super.onReceivedHttpError(view, request, errorResponse)
                if (request?.isForMainFrame == true && !isFinishing) {
                    val code = errorResponse?.statusCode ?: 0
                    if (code >= 400) {
                        swipeBrowser.isRefreshing = false
                        Toast.makeText(this@BrowserActivity, "目标网页返回 HTTP $code", Toast.LENGTH_SHORT).show()
                    }
                }
            }

            override fun onRenderProcessGone(
                view: WebView?,
                detail: android.webkit.RenderProcessGoneDetail?
            ): Boolean {
                // onRenderProcessGone 后原 WebView 已永久失效，绝不能再调用 reload()，必须在主线程销毁并重建
                runOnUiThread {
                    try {
                        if (!isFinishing && !isDestroyed && tabs.contains(tab)) {
                            val resumeUrl = tab.currentUrl.takeIf { it.startsWith("http") }
                            (view?.parent as? android.view.ViewGroup)?.removeView(view)
                            try {
                                view?.removeJavascriptInterface("StarStreamBridge")
                                view?.stopLoading()
                                view?.destroy()
                            } catch (_: Throwable) {}
                            if (tab.webView === view) tab.webView = null
                            swipeBrowser.isRefreshing = false
                            Toast.makeText(this@BrowserActivity, "网页渲染进程异常，正在重建页面", Toast.LENGTH_SHORT).show()
                            val fresh = ensureWebViewForTab(tab)
                            if (tabs.getOrNull(activeTabIndex) === tab) {
                                switchToTab(activeTabIndex)
                            }
                            if (!resumeUrl.isNullOrBlank()) fresh?.loadUrl(resumeUrl)
                        }
                    } catch (_: Throwable) {}
                }
                return true
            }

            override fun shouldOverrideUrlLoading(view: WebView?, request: WebResourceRequest?): Boolean {
                val u = request?.url?.toString() ?: return false
                val scheme = request.url?.scheme?.lowercase() ?: ""
                if (scheme == "http" || scheme == "https" || scheme == "about" || scheme == "javascript" || scheme == "blob" || scheme == "data") {
                    return false
                }
                // 处理 intent:// 中携带的 browser_fallback_url，否则拦截外部 App 唤醒协议停留在网页
                if (scheme == "intent") {
                    val mFb = Regex("S\\.browser_fallback_url=([^;]+)").find(u)
                    val fb = mFb?.groupValues?.getOrNull(1)?.let {
                        try { java.net.URLDecoder.decode(it, "UTF-8") } catch (_: Throwable) { "" }
                    }.orEmpty()
                    if (fb.startsWith("http://") || fb.startsWith("https://")) {
                        view?.loadUrl(fb)
                    }
                }
                return true
            }

            override fun shouldInterceptRequest(view: WebView?, request: WebResourceRequest?): WebResourceResponse? {
                val uri = request?.url ?: return null
                val host = uri.host?.lowercase() ?: ""
                if (cachedAdBlock && adTrackerHosts.any { host == it || host.endsWith(".$it") }) {
                    return WebResourceResponse("text/plain", "utf-8", ByteArrayInputStream(ByteArray(0)))
                }
                val u = uri.toString()
                val lowU = u.lowercase()
                if (!lowU.contains("challenges.cloudflare.com") && !lowU.contains("/cdn-cgi/challenge-platform") && isMediaCandidate(u)) {
                    var skipDyPreload = false
                    if (isDouyinMediaUrl(u)) {
                        val activeAid = dyActiveAwemeByTab[tab] ?: ""
                        val catMap = dyCatalogByTab[tab]
                        var matchedAid = ""
                        var matchedRole = ""
                        if (catMap != null) {
                            for (k in extractDouyinUrlKeys(u)) {
                                val hit = catMap[k]
                                if (hit != null) {
                                    matchedAid = hit.substringBefore("|")
                                    matchedRole = hit.substringAfter("|", "")
                                    break
                                }
                            }
                        }
                        if (activeAid.isNotBlank() && matchedAid.isNotBlank() && matchedAid != activeAid) {
                            skipDyPreload = true
                        } else if (matchedRole == "audio" && matchedAid.isNotBlank()) {
                            val alreadyHasAudio = synchronized(tab.seenKeys) {
                                tab.sniffedList.any { it.awemeId == matchedAid && it.audioUrl.isNotBlank() }
                            }
                            if (alreadyHasAudio) skipDyPreload = true
                        }
                    }
                    if (!skipDyPreload) {
                        recordCandidate(tab, u, "", tab.currentTitle, tab.currentUrl, 0, "", 0L)
                    }
                }
                return super.shouldInterceptRequest(view, request)
            }
        }

        tab.webView = wv
        return wv
    }

    private fun navigateTo(raw: String) {
        var u = raw.trim()
        if (u.isEmpty()) return
        if (!u.startsWith("http://") && !u.startsWith("https://")) {
            u = if (u.contains(".") && !u.contains(" ")) "https://$u"
            else AppConfig.buildSearchUrl(u)
        }
        val tab = currentTab()
        val wv = ensureWebViewForTab(tab) ?: return
        tab.isStartPage = false
        tab.currentUrl = u
        switchToTab(activeTabIndex)
        wv.loadUrl(u)
    }

    private fun renderStartPageHeaders() {
        val p = ThemeManager.current()
        tvEngineHint.text = "${AppConfig.getUaLabel()} · ${AppConfig.getSearchEngineLabel()} · 下拉网页即可刷新"
        tvEngineHint.setTextColor(p.textMuted)

        uaChipsRow.removeAllViews()
        val curUa = AppConfig.uaProfile
        uaProfiles.forEach { (id, name) ->
            val selected = id == curUa
            val tv = TextView(this).apply {
                text = name
                textSize = 11.5f
                setPadding(24, 10, 24, 10)
                setTextColor(if (selected) ThemeManager.contrastOn(p.accent) else p.textSecondary)
                background = if (selected) {
                    ThemeManager.makeRoundedBg(p.accent, 8f, 0, 0f, this@BrowserActivity)
                } else {
                    ThemeManager.makeRoundedBg(p.bgInput, 8f, p.border, 1f, this@BrowserActivity)
                }
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    marginEnd = 12
                }
                setOnClickListener {
                    AppConfig.uaProfile = id
                    cachedUserAgent = AppConfig.getUserAgentString()
                    tabs.forEach { it.webView?.settings?.userAgentString = cachedUserAgent }
                    renderStartPageHeaders()
                }
            }
            uaChipsRow.addView(tv)
        }

        engineChipsRow.removeAllViews()
        val curEngine = AppConfig.searchEngine
        engines.forEach { (id, name) ->
            val selected = id == curEngine
            val tv = TextView(this).apply {
                text = name
                textSize = 11.5f
                setPadding(24, 10, 24, 10)
                setTextColor(if (selected) ThemeManager.contrastOn(p.accent) else p.textSecondary)
                background = if (selected) {
                    ThemeManager.makeRoundedBg(p.accent, 8f, 0, 0f, this@BrowserActivity)
                } else {
                    ThemeManager.makeRoundedBg(p.bgInput, 8f, p.border, 1f, this@BrowserActivity)
                }
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    marginEnd = 12
                }
                setOnClickListener {
                    AppConfig.searchEngine = id
                    renderStartPageHeaders()
                }
            }
            engineChipsRow.addView(tv)
        }
    }

    private fun applyExpandStates() {
        val pExp = AppConfig.purePlatformsExpanded
        purePlatformsBody.visibility = if (pExp) View.VISIBLE else View.GONE
        ivPureChevron.setImageResource(if (pExp) R.drawable.ic_expand_less else R.drawable.ic_expand_more)

        val bExp = AppConfig.bookmarksExpanded
        bookmarksBody.visibility = if (bExp) View.VISIBLE else View.GONE
        ivBookmarksChevron.setImageResource(if (bExp) R.drawable.ic_expand_less else R.drawable.ic_expand_more)

        val hExp = AppConfig.historyExpanded
        historyBody.visibility = if (hExp) View.VISIBLE else View.GONE
        ivHistoryChevron.setImageResource(if (hExp) R.drawable.ic_expand_less else R.drawable.ic_expand_more)
    }

    private fun updateIncognitoUi() {
        val p = ThemeManager.current()
        if (::btnIncognito.isInitialized) {
            btnIncognito.text = if (incognitoMode) "无痕中" else "无痕"
            btnIncognito.setTextColor(if (incognitoMode) ThemeManager.contrastOn(p.accent) else p.textSecondary)
            btnIncognito.background = if (incognitoMode) {
                ThemeManager.makeRoundedBg(p.accent, 8f, 0, 0f, this)
            } else {
                ThemeManager.makeRoundedBg(p.bgInput, 8f, p.border, 1f, this)
            }
        }
        if (::incognitoBanner.isInitialized) {
            incognitoBanner.visibility = if (incognitoMode) View.VISIBLE else View.GONE
        }
    }

    private fun wipeIncognitoTraces() {
        try {
            // 仅清理当前浏览器的缓存、历史与表单痕迹，避免误清全局 CookieManager/WebStorage 导致所有站点掉线
            tabs.forEach { tab ->
                tab.webView?.let { wv ->
                    wv.clearCache(true)
                    wv.clearHistory()
                    wv.clearFormData()
                }
            }
        } catch (_: Throwable) {}
    }

    private fun setIncognitoMode(enabled: Boolean) {
        if (incognitoMode == enabled) return
        incognitoMode = enabled
        updateIncognitoUi()
        if (enabled) {
            tabs.forEach { tab ->
                tab.webView?.settings?.apply {
                    cacheMode = WebSettings.LOAD_NO_CACHE
                    saveFormData = false
                    databaseEnabled = false
                }
            }
            Toast.makeText(this, "已开启无痕浏览：不记录历史与标签，退出时清理本地缓存痕迹（保留已登录站点 Cookie）", Toast.LENGTH_SHORT).show()
        } else {
            wipeIncognitoTraces()
            tabs.forEach { tab ->
                tab.webView?.settings?.apply {
                    cacheMode = WebSettings.LOAD_DEFAULT
                    saveFormData = true
                    databaseEnabled = true
                }
            }
            Toast.makeText(this, "已退出无痕浏览并清理临时缓存与历史痕迹", Toast.LENGTH_SHORT).show()
        }
    }

    private fun refreshIdentity() {
        cachedUserAgent = AppConfig.rotateIdentity()
        tabs.forEach { tab ->
            tab.webView?.settings?.userAgentString = cachedUserAgent
            tab.webView?.clearCache(false)
        }
        val tab = currentTab()
        if (tab.isStartPage) {
            renderStartPageHeaders()
        } else {
            tab.webView?.reload()
        }
        Toast.makeText(this, "已刷新浏览器身份指纹并重置会话 (${AppConfig.getUaLabel()})", Toast.LENGTH_SHORT).show()
    }

    private fun promptCreateBookmarkFolder(onCreated: ((String) -> Unit)? = null) {
        val input = EditText(this).apply {
            hint = "输入文件夹名称 (如: 影视 / 学习 / 工具)"
            setPadding(40, 30, 40, 30)
        }
        ThemeManager.dialogBuilder(this)
            .setTitle("新建收藏文件夹")
            .setView(input)
            .setPositiveButton("创建") { _, _ ->
                val name = input.text.toString().trim()
                if (name.isEmpty()) {
                    Toast.makeText(this, "文件夹名不能为空", Toast.LENGTH_SHORT).show()
                } else {
                    AppConfig.createBookmarkFolder(name)
                    selectedBookmarkFolder = name
                    renderBookmarks()
                    Toast.makeText(this, "已创建文件夹：$name", Toast.LENGTH_SHORT).show()
                    onCreated?.invoke(name)
                }
            }
            .setNegativeButton("取消", null)
            .show()
    }

    private fun promptBookmarkIntoFolder(title: String, url: String) {
        val folders = AppConfig.getBookmarkFolders()
        val options = (folders + "+ 新建文件夹...").toTypedArray()
        ThemeManager.dialogBuilder(this)
            .setTitle("选择保存到的收藏文件夹")
            .setItems(options) { _, which ->
                if (which == folders.size) {
                    promptCreateBookmarkFolder { newName ->
                        AppConfig.addBookmarkToFolder(title, url, newName)
                        updateBookmarkIcon(url)
                        renderBookmarks()
                        Toast.makeText(this, "已收藏到「$newName」", Toast.LENGTH_SHORT).show()
                    }
                } else {
                    val chosen = folders[which]
                    AppConfig.addBookmarkToFolder(title, url, chosen)
                    updateBookmarkIcon(url)
                    renderBookmarks()
                    Toast.makeText(this, "已收藏到「$chosen」", Toast.LENGTH_SHORT).show()
                }
            }
            .show()
    }

    private fun renderBookmarks() {
        val folders = listOf("全部") + AppConfig.getBookmarkFolders()
        if (selectedBookmarkFolder !in folders) selectedBookmarkFolder = "全部"

        val p = ThemeManager.current()
        bookmarkFoldersRow.removeAllViews()
        folders.forEach { folderName ->
            val selected = folderName == selectedBookmarkFolder
            val chip = TextView(this).apply {
                text = folderName
                textSize = 11.5f
                setPadding(24, 10, 24, 10)
                setTextColor(if (selected) ThemeManager.contrastOn(p.accent) else p.textSecondary)
                background = if (selected) {
                    ThemeManager.makeRoundedBg(p.accent, 8f, 0, 0f, this@BrowserActivity)
                } else {
                    ThemeManager.makeRoundedBg(p.bgInput, 8f, p.border, 1f, this@BrowserActivity)
                }
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    marginEnd = 10
                }
                setOnClickListener {
                    selectedBookmarkFolder = folderName
                    renderBookmarks()
                }
                setOnLongClickListener {
                    if (folderName != "全部" && folderName != "默认收藏") {
                        ThemeManager.dialogBuilder(this@BrowserActivity)
                            .setTitle("删除收藏文件夹")
                            .setMessage("确定删除「$folderName」吗？其中的书签会自动移回「默认收藏」。")
                            .setPositiveButton("删除") { _, _ ->
                                AppConfig.deleteBookmarkFolder(folderName)
                                selectedBookmarkFolder = "默认收藏"
                                renderBookmarks()
                            }
                            .setNegativeButton("取消", null)
                            .show()
                    }
                    true
                }
            }
            bookmarkFoldersRow.addView(chip)
        }

        val all = AppConfig.getBookmarks()
        val shown = if (selectedBookmarkFolder == "全部") all else all.filter { it.folder == selectedBookmarkFolder }
        renderBookmarkRowsInto(bookmarksContainer, shown) { }
        tvBookmarksEmpty.visibility = if (shown.isEmpty()) View.VISIBLE else View.GONE
        renderBookmarkRowsInto(drawerBookmarksList, all) { drawerLayout.closeDrawer(GravityCompat.END) }
    }

    private fun renderBookmarkRowsInto(container: LinearLayout, list: List<AppConfig.BookmarkEntry>, onOpen: () -> Unit) {
        val p = ThemeManager.current()
        container.removeAllViews()
        list.forEach { bm ->
            val row = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                background = ThemeManager.makeRoundedBg(p.bgInput, 10f, p.border, 0.8f, this@BrowserActivity)
                setPadding(24, 18, 14, 18)
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    bottomMargin = 10
                }
                setOnClickListener {
                    onOpen()
                    navigateTo(bm.url)
                }
            }
            val textCol = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
            textCol.addView(TextView(this).apply {
                text = "[${bm.folder}] ${bm.title}"
                setTextColor(p.textPrimary)
                textSize = 13f
                maxLines = 1
                ellipsize = android.text.TextUtils.TruncateAt.END
            })
            textCol.addView(TextView(this).apply {
                text = bm.url
                setTextColor(p.textMuted)
                textSize = 10.5f
                maxLines = 1
                ellipsize = android.text.TextUtils.TruncateAt.END
            })
            row.addView(textCol)
            row.addView(ImageButton(this).apply {
                setImageResource(R.drawable.ic_close)
                setColorFilter(getColor(R.color.accent_red))
                background = null
                setPadding(16, 10, 12, 10)
                setOnClickListener {
                    AppConfig.removeBookmark(bm.url)
                    renderBookmarks()
                }
            })
            container.addView(row)
        }
    }

    private fun renderTabsDrawer() {
        val p = ThemeManager.current()
        drawerTabsList.removeAllViews()
        tabs.forEachIndexed { idx, tab ->
            val isActive = idx == activeTabIndex
            val row = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                background = if (isActive) {
                    ThemeManager.makeRoundedBg(p.bgCard, 10f, p.accent, 1.2f, this@BrowserActivity)
                } else {
                    ThemeManager.makeRoundedBg(p.bgInput, 10f, p.border, 0.8f, this@BrowserActivity)
                }
                setPadding(20, 18, 14, 18)
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    bottomMargin = 10
                }
                setOnClickListener {
                    switchToTab(idx)
                    drawerLayout.closeDrawer(GravityCompat.START)
                }
            }
            row.addView(ImageView(this).apply {
                setImageResource(if (tab.isStartPage) R.drawable.ic_home else R.drawable.ic_browser)
                setColorFilter(if (isActive) p.accent else p.textMuted)
                layoutParams = LinearLayout.LayoutParams(36, 36).apply { marginEnd = 16 }
            })
            row.addView(TextView(this).apply {
                text = if (tab.isStartPage) "极简起始页" else "${tab.currentTitle} (${tab.sniffedList.size})"
                setTextColor(if (isActive) p.accent else p.textPrimary)
                textSize = 13f
                maxLines = 1
                ellipsize = android.text.TextUtils.TruncateAt.END
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            })
            if (tabs.size > 1) {
                row.addView(ImageButton(this).apply {
                    setImageResource(R.drawable.ic_close)
                    setColorFilter(getColor(R.color.accent_red))
                    background = null
                    setPadding(16, 10, 12, 10)
                    setOnClickListener {
                        tab.webView?.let { wv ->
                            wv.stopLoading()
                            wv.removeJavascriptInterface("StarStreamBridge")
                            wv.destroy()
                        }
                        tabs.removeAt(idx)
                        if (activeTabIndex >= tabs.size) activeTabIndex = tabs.lastIndex
                        switchToTab(activeTabIndex)
                        renderTabsDrawer()
                    }
                })
            }
            drawerTabsList.addView(row)
        }
    }

    private fun updateBookmarkIcon(url: String) {
        if (!::btnBookmark.isInitialized) return
        val saved = url.startsWith("http") && AppConfig.isBookmarked(url)
        btnBookmark.setImageResource(if (saved) R.drawable.ic_star_filled else R.drawable.ic_star_outline)
    }

    private var pureMediaMode = true
    private var incognitoMode = false
    private val dyCatalogByTab = java.util.Collections.synchronizedMap(java.util.WeakHashMap<BrowserTab, MutableMap<String, String>>())
    private val dyActiveAwemeByTab = java.util.Collections.synchronizedMap(java.util.WeakHashMap<BrowserTab, String>())

    private fun openPurePlatform(platform: String) {
        pureMediaMode = true
        // 若用户未手动切换过或当前为移动端 UA，桌面模式更能完整呈现官方登录、个人主页与音画流
        val tab = currentTab()
        val (targetUrl, label) = when (platform) {
            "bilibili" -> "https://www.bilibili.com/" to "纯净 B 站"
            "xiaohongshu" -> "https://www.xiaohongshu.com/explore" to "纯净小红书"
            "kuaishou" -> "https://www.kuaishou.com/new-reco" to "纯净快手"
            "youtube" -> "https://www.youtube.com/" to "纯净 YouTube"
            "tiktok" -> "https://www.tiktok.com/" to "纯净 TikTok"
            else -> "https://www.douyin.com/?recommend=1" to "纯净抖音"
        }
        // 快手网页端在强制桌面 UA + Android Client Hints 冲突或含 "; wv)" 标记时会被风控拦截或白屏，
        // 快手统一使用剔除 "; wv)" 的原生 UA 以保证 Sec-CH-UA 指纹完全一致且视口正常；其余平台按用户设置保留
        if (platform == "kuaishou") {
            val cleanNativeUa = android.webkit.WebSettings.getDefaultUserAgent(this)
                .replace("; wv)", ")")
                .replace(Regex("Version/\\d+\\.\\d+\\s*"), "")
                .trim()
            // 仅对当前快手标签页应用原生 UA，绝不污染全局 cachedUserAgent 影响其他桌面标签页
            tab.webView?.settings?.userAgentString = cleanNativeUa
        } else if (AppConfig.uaProfile == "native_android" || AppConfig.uaProfile == "chrome_mobile") {
            AppConfig.uaProfile = "chrome_pc"
            cachedUserAgent = AppConfig.getUserAgentString()
            tab.webView?.settings?.userAgentString = cachedUserAgent
        }
        Toast.makeText(this, "已打开$label（官方网页视图，已屏蔽跳 App 弹窗）", Toast.LENGTH_SHORT).show()
        navigateTo(targetUrl)
    }

    private fun isDouyinMediaUrl(url: String): Boolean {
        val low = url.lowercase()
        return low.contains("douyinvod.com") ||
            low.contains("bytevcloudvod.com") ||
            low.contains("bytevod.com") ||
            low.contains("bytecdn.cn") ||
            low.contains("zjcdn.com") ||
            low.contains("amemv.com") ||
            low.contains("dy.ixigua.com") ||
            low.contains("iesdouyin.com")
    }

    private fun extractDouyinUrlKeys(url: String): List<String> {
        val keys = mutableListOf<String>()
        try {
            val u = java.net.URI(url)
            val p = u.path ?: ""
            if (p.length > 8) keys.add("p:$p")
            val q = u.rawQuery ?: ""
            Regex("(?:video_id|media_id)=([^&]+)").find(q)?.let {
                keys.add("v:${it.groupValues[1]}")
            }
        } catch (_: Throwable) {}
        return keys
    }

    private fun showPagePlaybackControlDialog(wv: WebView?) {
        if (wv == null) {
            Toast.makeText(this, "请先打开一个包含视频的网页", Toast.LENGTH_SHORT).show()
            return
        }
        val pal = ThemeManager.current()
        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(pal.bgPanel)
            setPadding(44, 34, 44, 28)
        }
        var curRate = 1.0f
        var curVol = 1.0f
        var curMuted = false

        fun pushPlayback() {
            wv.evaluateJavascript("window.__starstream_set_playback && window.__starstream_set_playback($curRate, $curVol, $curMuted);", null)
        }

        box.addView(TextView(this).apply {
            text = "网页视频倍速(最高16x)与音量增强(最高800倍)"
            setTextColor(pal.textPrimary)
            textSize = 15f
            setTypeface(null, android.graphics.Typeface.BOLD)
            setPadding(0, 0, 0, 20)
        })

        val speedScroll = android.widget.HorizontalScrollView(this).apply {
            isHorizontalScrollBarEnabled = false
        }
        val speedRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        val rates = listOf(0.5f, 1.0f, 1.5f, 2.0f, 4.0f, 8.0f, 12.0f, 16.0f)
        val rateViews = mutableListOf<TextView>()
        fun refreshRates() {
            rateViews.forEachIndexed { idx, tv ->
                val act = kotlin.math.abs(rates[idx] - curRate) < 0.02f
                tv.setTextColor(if (act) pal.accent else pal.textSecondary)
                tv.background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, if (act) pal.accent else pal.border, 1f, this@BrowserActivity)
            }
        }
        rates.forEach { r ->
            val tv = TextView(this).apply {
                text = if (r == 1.0f) "1x" else "${r}x".replace(".0x", "x")
                textSize = 12f
                setPadding(16, 10, 16, 10)
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    marginEnd = 10
                }
                setOnClickListener {
                    curRate = r
                    refreshRates()
                    pushPlayback()
                }
            }
            rateViews.add(tv)
            speedRow.addView(tv)
        }
        refreshRates()
        speedScroll.addView(speedRow)
        box.addView(speedScroll)

        val volRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, 22, 0, 10)
        }
        val dlgPal = ThemeManager.current()
        val volText = TextView(this).apply {
            text = "100%"
            setTextColor(dlgPal.textPrimary)
            textSize = 12f
            minWidth = 108
        }
        val muteBtn = TextView(this).apply {
            text = "🔊 音量"
            setTextColor(dlgPal.textSecondary)
            textSize = 12f
            background = ThemeManager.makeRoundedBg(dlgPal.bgInput, 10f, dlgPal.border, context = this@BrowserActivity)
            setPadding(16, 10, 16, 10)
            setOnClickListener {
                curMuted = !curMuted
                text = if (curMuted) "🔇 静音" else "🔊 音量"
                pushPlayback()
            }
        }
        val volBar = android.widget.SeekBar(this).apply {
            max = 800
            progress = 100
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply {
                marginStart = 14
                marginEnd = 10
            }
            setOnSeekBarChangeListener(object : android.widget.SeekBar.OnSeekBarChangeListener {
                override fun onProgressChanged(sb: android.widget.SeekBar?, p: Int, fromUser: Boolean) {
                    if (!fromUser) return
                    curVol = (p / 100f).coerceIn(0f, 800f)
                    if (p > 0 && curMuted) {
                        curMuted = false
                        muteBtn.text = "🔊 音量"
                    }
                    volText.text = "$p%"
                    pushPlayback()
                }
                override fun onStartTrackingTouch(sb: android.widget.SeekBar?) {}
                override fun onStopTrackingTouch(sb: android.widget.SeekBar?) {}
            })
        }
        volRow.addView(muteBtn)
        volRow.addView(volBar)
        volRow.addView(volText)
        box.addView(volRow)

        val boostScroll = android.widget.HorizontalScrollView(this).apply {
            isHorizontalScrollBarEnabled = false
            setPadding(0, 8, 0, 4)
        }
        val boostRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        boostRow.addView(TextView(this).apply {
            text = "大倍率声音放大："
            setTextColor(dlgPal.textMuted)
            textSize = 11.5f
            setPadding(0, 0, 12, 0)
        })
        listOf(1f, 3f, 8f, 20f, 100f, 400f, 800f).forEach { mult ->
            boostRow.addView(TextView(this).apply {
                text = "${mult.toInt()}倍"
                textSize = 11.5f
                setTextColor(dlgPal.accent)
                background = ThemeManager.makeRoundedBg(dlgPal.bgInput, 10f, dlgPal.border, context = this@BrowserActivity)
                setPadding(16, 8, 16, 8)
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    marginEnd = 8
                }
                setOnClickListener {
                    curVol = mult
                    curMuted = false
                    muteBtn.text = "🔊 音量"
                    volBar.progress = (mult * 100).toInt().coerceIn(0, 800)
                    volText.text = if (mult > 8f) "${mult.toInt()}倍" else "${(mult * 100).toInt()}%"
                    pushPlayback()
                }
            })
        }
        boostScroll.addView(boostRow)
        box.addView(boostScroll)

        ThemeManager.dialogBuilder(this)
            .setView(box)
            .setPositiveButton("完成", null)
            .show()
    }

    private fun showBrowserMenu() {
        val items = listOf(
            IconMenuItem(
                R.drawable.ic_fingerprint,
                if (incognitoMode) "无痕浏览：已开启" else "无痕浏览：已关闭",
                "不记历史与标签，关闭自动清理 Cookie 与缓存"
            ),
            IconMenuItem(R.drawable.ic_video, "纯净抖音（可登录/看主页）", "官方网页视图 · 拦截跳App弹窗 · 音画合并"),
            IconMenuItem(R.drawable.ic_video, "纯净 B 站（可登录/看主页）", "官方网页视图 · 去下载引导 · 关注/收藏同步"),
            IconMenuItem(R.drawable.ic_video, "纯净小红书 / 快手", "官方网页直达（小红书笔记视频）"),
            IconMenuItem(R.drawable.ic_video, "纯净 YouTube / TikTok", "国际短视频网页端纯净视图"),
            IconMenuItem(
                R.drawable.ic_shield,
                if (pureMediaMode) "纯净视觉过滤：已开启" else "纯净视觉过滤：已关闭",
                "仅在前端隐藏跳App引导与营销浮层"
            ),
            IconMenuItem(R.drawable.ic_history, "浏览历史记录", "查看或重新打开访问过的网页"),
            IconMenuItem(R.drawable.ic_fingerprint, "身份刷新 (重置指纹与缓存)", "轮换内核版本号并清理当前会话 Cookie"),
            IconMenuItem(R.drawable.ic_browser, "切换内置浏览器内核", "当前: ${AppConfig.getUaLabel()}"),
            IconMenuItem(R.drawable.ic_search, "切换默认搜索引擎", "当前: ${AppConfig.getSearchEngineLabel()}"),
            IconMenuItem(
                R.drawable.ic_shield,
                if (cachedAdBlock) "广告追踪拦截：已开启" else "广告追踪拦截：已关闭",
                "点击立即切换过滤状态"
            ),
            IconMenuItem(R.drawable.ic_star_filled, "打开收藏夹抽屉", "快速访问或管理收藏网页"),
            IconMenuItem(R.drawable.ic_add, "新建浏览器标签页", "隔离浏览会话与媒体嗅探列表"),
            IconMenuItem(R.drawable.ic_settings, "自定义嗅探类型 / 下载存储设置", "增删爬取文件扩展名、并发数、线程数、路径"),
            IconMenuItem(R.drawable.ic_video, "网页视频倍速与音量", "调节倍速 (最高16x) 与音量扩大 (最高800倍)")
        )
        showIconMenuDialog(this, "星流浏览器菜单", items) { which ->
            when (which) {
                0 -> setIncognitoMode(!incognitoMode)
                1 -> openPurePlatform("douyin")
                2 -> openPurePlatform("bilibili")
                3 -> {
                    ThemeManager.dialogBuilder(this)
                        .setTitle("选择国内短视频平台")
                        .setItems(arrayOf("小红书", "快手")) { _, i ->
                            openPurePlatform(if (i == 0) "xiaohongshu" else "kuaishou")
                        }
                        .show()
                }
                4 -> {
                    ThemeManager.dialogBuilder(this)
                        .setTitle("选择国际平台")
                        .setItems(arrayOf("YouTube", "TikTok")) { _, i ->
                            openPurePlatform(if (i == 0) "youtube" else "tiktok")
                        }
                        .show()
                }
                5 -> {
                    pureMediaMode = !pureMediaMode
                    Toast.makeText(this, if (pureMediaMode) "已开启纯净视图模式（刷新后生效）" else "已关闭纯净视图模式", Toast.LENGTH_SHORT).show()
                    currentTab().webView?.reload()
                }
                6 -> showHistoryDialog()
                7 -> refreshIdentity()
                8 -> showUaPickerDialog()
                9 -> showEnginePickerDialog()
                10 -> {
                    AppConfig.adBlockEnabled = !cachedAdBlock
                    cachedAdBlock = AppConfig.adBlockEnabled
                    Toast.makeText(this, if (cachedAdBlock) "已开启广告拦截" else "已关闭广告拦截", Toast.LENGTH_SHORT).show()
                }
                11 -> {
                    renderBookmarks()
                    drawerLayout.openDrawer(GravityCompat.END)
                }
                12 -> {
                    tabs.add(BrowserTab())
                    switchToTab(tabs.lastIndex)
                }
                13 -> startActivity(Intent(this, SettingsActivity::class.java))
                14 -> showPagePlaybackControlDialog(currentTab().webView)
            }
        }
    }

    private fun renderHistoryPreview() {
        if (!::historyPreviewContainer.isInitialized) return
        val p = ThemeManager.current()
        val list = AppConfig.getHistory().take(5)
        historyPreviewContainer.removeAllViews()
        tvHistoryEmpty.visibility = if (list.isEmpty()) View.VISIBLE else View.GONE
        val fmt = java.text.SimpleDateFormat("MM-dd HH:mm", java.util.Locale.getDefault())
        list.forEach { entry ->
            val row = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                background = ThemeManager.makeRoundedBg(p.bgInput, 10f, p.border, 0.8f, this@BrowserActivity)
                setPadding(24, 16, 14, 16)
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    bottomMargin = 10
                }
                setOnClickListener { navigateTo(entry.url) }
            }
            val col = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
            col.addView(TextView(this).apply {
                text = entry.title
                setTextColor(p.textPrimary)
                textSize = 13f
                maxLines = 1
                ellipsize = android.text.TextUtils.TruncateAt.END
            })
            col.addView(TextView(this).apply {
                text = "${fmt.format(java.util.Date(entry.timestamp))} · ${entry.url}"
                setTextColor(p.textMuted)
                textSize = 10.5f
                maxLines = 1
                ellipsize = android.text.TextUtils.TruncateAt.END
            })
            row.addView(col)
            row.addView(ImageButton(this).apply {
                setImageResource(R.drawable.ic_close)
                setColorFilter(getColor(R.color.accent_red))
                background = null
                setPadding(16, 8, 10, 8)
                setOnClickListener {
                    AppConfig.deleteHistoryItem(entry.url)
                    renderHistoryPreview()
                }
            })
            historyPreviewContainer.addView(row)
        }
    }

    private fun showHistoryDialog() {
        val dlg = BottomSheetDialog(this)
        ThemeManager.styleBottomSheet(dlg, this)
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(ThemeManager.current().bgPanel)
            setPadding(36, 32, 36, 32)
        }
        val header = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, 0, 0, 18)
        }
        header.addView(ImageView(this).apply {
            setImageResource(R.drawable.ic_history)
            setColorFilter(getColor(R.color.accent_cyan))
            layoutParams = LinearLayout.LayoutParams(48, 48).apply { marginEnd = 14 }
        })
        val tvTitle = TextView(this).apply {
            setTextColor(getColor(R.color.text_primary))
            textSize = 15.5f
            setTypeface(null, android.graphics.Typeface.BOLD)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        }
        header.addView(tvTitle)
        val btnClear = TextView(this).apply {
            text = "清空全部"
            setTextColor(getColor(R.color.accent_red))
            textSize = 12.5f
            setBackgroundResource(R.drawable.bg_input)
            setPadding(24, 12, 24, 12)
        }
        header.addView(btnClear)
        root.addView(header)

        val scroll = ScrollView(this)
        val listBox = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        scroll.addView(listBox)
        root.addView(scroll, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 820))

        val fmt = java.text.SimpleDateFormat("MM-dd HH:mm", java.util.Locale.getDefault())
        fun rebuild() {
            val list = AppConfig.getHistory()
            tvTitle.text = "浏览器访问历史 (${list.size})"
            listBox.removeAllViews()
            if (list.isEmpty()) {
                listBox.addView(TextView(this).apply {
                    text = "暂无访问记录"
                    setTextColor(getColor(R.color.text_muted))
                    textSize = 13f
                    gravity = Gravity.CENTER
                    setPadding(0, 80, 0, 80)
                })
                return
            }
            list.forEach { entry ->
                val row = LinearLayout(this).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                    setBackgroundResource(R.drawable.bg_card)
                    setPadding(24, 18, 12, 18)
                    layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                        bottomMargin = 12
                    }
                    setOnClickListener {
                        dlg.dismiss()
                        navigateTo(entry.url)
                    }
                }
                val col = LinearLayout(this).apply {
                    orientation = LinearLayout.VERTICAL
                    layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                }
                col.addView(TextView(this).apply {
                    text = entry.title
                    setTextColor(getColor(R.color.text_primary))
                    textSize = 13.5f
                    maxLines = 1
                    ellipsize = android.text.TextUtils.TruncateAt.END
                })
                col.addView(TextView(this).apply {
                    text = "${fmt.format(java.util.Date(entry.timestamp))} · ${entry.url}"
                    setTextColor(getColor(R.color.text_muted))
                    textSize = 10.5f
                    maxLines = 1
                    ellipsize = android.text.TextUtils.TruncateAt.END
                })
                row.addView(col)
                row.addView(ImageButton(this).apply {
                    setImageResource(R.drawable.ic_close)
                    setColorFilter(getColor(R.color.accent_red))
                    background = null
                    setPadding(16, 10, 12, 10)
                    setOnClickListener {
                        AppConfig.deleteHistoryItem(entry.url)
                        rebuild()
                        renderHistoryPreview()
                    }
                })
                listBox.addView(row)
            }
        }

        btnClear.setOnClickListener {
            AppConfig.clearHistory()
            rebuild()
            renderHistoryPreview()
            Toast.makeText(this, "已清空访问历史", Toast.LENGTH_SHORT).show()
        }

        rebuild()
        dlg.setContentView(root)
        dlg.show()
    }

    private fun showUaPickerDialog() {
        val names = uaProfiles.map { it.second }.toTypedArray()
        val curIdx = uaProfiles.indexOfFirst { it.first == AppConfig.uaProfile }.coerceAtLeast(0)
        ThemeManager.dialogBuilder(this)
            .setTitle("选择内置浏览器内核 (UA)")
            .setSingleChoiceItems(names, curIdx) { dlg, which ->
                AppConfig.uaProfile = uaProfiles[which].first
                cachedUserAgent = AppConfig.getUserAgentString()
                tabs.forEach { it.webView?.settings?.userAgentString = cachedUserAgent }
                if (currentTab().isStartPage) renderStartPageHeaders() else currentTab().webView?.reload()
                Toast.makeText(this, "已切换为 ${uaProfiles[which].second}", Toast.LENGTH_SHORT).show()
                dlg.dismiss()
            }
            .show()
    }

    private fun showEnginePickerDialog() {
        val names = engines.map { it.second }.toTypedArray()
        val curIdx = engines.indexOfFirst { it.first == AppConfig.searchEngine }.coerceAtLeast(0)
        ThemeManager.dialogBuilder(this)
            .setTitle("选择默认搜索引擎")
            .setSingleChoiceItems(names, curIdx) { dlg, which ->
                AppConfig.searchEngine = engines[which].first
                if (currentTab().isStartPage) renderStartPageHeaders()
                dlg.dismiss()
            }
            .show()
    }

    private fun classifyCandidate(url: String, hintType: String): Pair<String, String>? {
        val clean = url.substringBefore("#").lowercase()
        val path = clean.substringBefore("?")
        val ext = path.substringAfterLast(".", "").takeIf { it.length in 1..10 } ?: ""
        val customExts = cachedSniffExts

        val alwaysNoise = setOf("jpg", "jpeg", "png", "webp", "avif", "gif", "svg", "ico", "css", "js", "json", "woff", "woff2", "ttf", "eot", "vtt", "srt", "ass")
        if (ext in alwaysNoise && ext !in customExts) {
            return null
        }
        if (ext == "ts" && "ts" !in customExts) return null
        if (path.endsWith("init.mp4") || path.endsWith("init.m4s")) return null
        if (clean.contains("/bfs/") || clean.contains("bvc_preview") || clean.contains("sprite") || clean.contains("avatar") ||
            Regex("_qe\\d+(?:-\\d+)?-\\d+\\.m4s(\\?|#|$)", RegexOption.IGNORE_CASE).containsMatchIn(clean) ||
            Regex("thumb\\.(jpg|png|webp|gif)").containsMatchIn(clean)) {
            return null
        }

        val audioExts = setOf("mp3", "m4a", "aac", "flac", "wav", "ogg", "opus")
        val streamExts = setOf("m3u8", "mpd")
        val videoExts = setOf("mp4", "flv", "webm", "mkv", "mov", "avi", "m4s", "ts", "rmvb", "m4v")

        if (hintType == "audio" ||
            Regex("302\\d{2}\\.m4s|mime(?:_type)?(?:=|%3D)audio|(?:[?&]|^)itag=(?:139|140|141|249|250|251|599|600)(?:&|$)|/ies-music/|douyinstatic\\.com.*\\.(?:mp3|m4a|aac)", RegexOption.IGNORE_CASE).containsMatchIn(clean) ||
            (ext in audioExts && ext in customExts)
        ) {
            return "audio" to (ext.ifBlank { "m4a" })
        }
        if ((ext in streamExts && ext in customExts) || clean.contains("/api/hls/")) {
            return "m3u8" to (ext.ifBlank { "m3u8" })
        }
        if (Regex("(bilivideo\\.(com|cn)|hdslb\\.com|mountaintoys\\.cn|szbdyd\\.com|/upgcxcode/)", RegexOption.IGNORE_CASE).containsMatchIn(clean) &&
            Regex("\\.(m4s|mp4|flv|m3u8)(\\?|#|$)|playurl", RegexOption.IGNORE_CASE).containsMatchIn(clean)
        ) {
            return "bili_dash" to (ext.ifBlank { "mp4" })
        }
        if (Regex("(douyinvod\\.com|iesdouyin\\.com|bytevcloudvod\\.com|bytevod\\.com|bytecdn\\.cn|zjcdn\\.com|amemv\\.com|dy\\.ixigua\\.com|kwaicdn\\.com|xhscdn\\.com|googlevideo\\.com/videoplayback)", RegexOption.IGNORE_CASE).containsMatchIn(clean)) {
            return "video" to (ext.ifBlank { "mp4" })
        }
        if (ext.isNotEmpty() && ext in customExts) {
            return when {
                ext in audioExts -> "audio" to ext
                ext in streamExts -> "m3u8" to ext
                ext in videoExts -> "video" to ext
                else -> "file" to ext
            }
        }
        return null
    }

    private fun isMediaCandidate(url: String): Boolean = classifyCandidate(url, "") != null

    private fun normalizeDedupKey(url: String): String {
        val noHash = url.substringBefore("#")
        if (noHash.contains("googlevideo.com/videoplayback", ignoreCase = true)) {
            return try {
                val uri = android.net.Uri.parse(noHash)
                val volatile = setOf("range", "rn", "rbuf", "cpn", "alr", "ump", "sabr", "rqh")
                val kept = uri.queryParameterNames
                    .filter { qn -> qn.lowercase() !in volatile }
                    .sorted()
                    .mapNotNull { k -> uri.getQueryParameter(k)?.let { v -> "$k=$v" } }
                val base = "${uri.scheme ?: "https"}://${uri.host?.lowercase() ?: ""}${uri.path ?: ""}"
                if (kept.isNotEmpty()) "$base?${kept.joinToString("&")}" else base
            } catch (_: Exception) {
                noHash.substringBefore("?")
            }
        }
        val path = noHash.substringBefore("?")
        return if (path.endsWith(".m4s") || path.endsWith(".mp4") || path.endsWith(".m3u8")) path else noHash
    }

    private fun recordCandidate(
        tab: BrowserTab,
        url: String,
        hintType: String,
        pageTitle: String,
        pageUrl: String,
        durationSec: Int,
        resolution: String,
        contentLength: Long,
        explicitCandidates: List<String> = emptyList(),
        isTitleMatched: Boolean = false
    ) {
        val (mType, fileExt) = classifyCandidate(url, hintType) ?: return
        val siteUrlCheck = pageUrl.ifBlank { tab.currentUrl }
        if (AppConfig.isExcludedBySitePreferences(siteUrlCheck, url, pageTitle)) {
            return
        }
        val key = normalizeDedupKey(url)

        synchronized(tab.seenKeys) {
            if (tab.seenKeys.contains(key)) {
                val existing = tab.sniffedList.find { normalizeDedupKey(it.url) == key }
                if (existing != null) {
                    if (durationSec > 0 && existing.durationSec == 0) existing.durationSec = durationSec
                    if (resolution.isNotBlank() && existing.resolution.isBlank()) existing.resolution = resolution
                    if (contentLength > 0 && existing.contentLength == 0L) existing.contentLength = contentLength
                    if (isTitleMatched && !existing.titleMatched && pageTitle.isNotBlank()) {
                        val prefixTag = when {
                            existing.title.startsWith("[音画合一] ") -> "[音画合一] "
                            existing.title.startsWith("[独立音频] ") -> "[独立音频] "
                            else -> ""
                        }
                        existing.title = "$prefixTag$pageTitle"
                        existing.titleMatched = true
                        val merged = mutableListOf<String>()
                        merged.add(pageTitle)
                        explicitCandidates.forEach { if (it.isNotBlank() && !merged.contains(it)) merged.add(it) }
                        existing.titleCandidates.forEach { if (it.isNotBlank() && !merged.contains(it)) merged.add(it) }
                        existing.titleCandidates.clear()
                        existing.titleCandidates.addAll(merged.take(12))
                    }
                }
                return
            }
            if (tab.sniffedList.size >= 80) return
            tab.seenKeys.add(key)
        }

        val lower = url.lowercase()
        val isBili = lower.contains("bilivideo") || lower.contains("hdslb.com") || lower.contains("/upgcxcode/") || lower.contains("mountaintoys.cn") || lower.contains("szbdyd.com")
        val isAudio = mType == "audio"

        val headers = mutableMapOf<String, String>()
        if (isBili) {
            headers["Referer"] = if (pageUrl.startsWith("http")) pageUrl else "https://www.bilibili.com/"
            headers["Origin"] = "https://www.bilibili.com"
        } else if (pageUrl.startsWith("http")) {
            headers["Referer"] = pageUrl
        }
        val cookie = try { CookieManager.getInstance().getCookie(pageUrl.ifEmpty { url }) ?: "" } catch (_: Throwable) { "" }
        if (cookie.isNotBlank()) headers["Cookie"] = cookie
        headers["User-Agent"] = cachedUserAgent

        // 全站通用音画自动配对：仿照 B站 DASH 模式推广至抖音、YouTube 及所有音视频分离网站
        // 抖音严格按同 awemeId/活跃视频隔离，绝不跨视频错配
        val isDyUrl = isDouyinMediaUrl(url) || pageUrl.lowercase().contains("douyin.com")
        val resolvedAid = run {
            val catMap = dyCatalogByTab[tab]
            var aid = ""
            if (catMap != null) {
                for (k in extractDouyinUrlKeys(url)) {
                    val h = catMap[k]
                    if (h != null) { aid = h.substringBefore("|"); break }
                }
            }
            aid
        }
        if (isAudio) {
            val isCompatAac = Regex("302(80|32|16)\\.m4s|mp4a|\\.m4a|\\.aac", RegexOption.IGNORE_CASE).containsMatchIn(lower)
            var pairedCount = 0
            tab.sniffedList.forEach { v ->
                val samePage = pageUrl.isBlank() || v.pageUrl.isBlank() || v.pageUrl == pageUrl
                val isVideoTarget = v.mediaType == "bili_dash" || v.mediaType == "dual_dash" || v.mediaType == "video"
                val dyMatch = !isDyUrl || (
                    (resolvedAid.isNotBlank() && v.awemeId == resolvedAid) ||
                    (resolvedAid.isBlank() && v.isActive)
                )
                if (samePage && isVideoTarget && dyMatch && (v.audioUrl.isBlank() || (!isDyUrl && isCompatAac))) {
                    v.audioUrl = url
                    val vIsBili = v.url.lowercase().contains("bilivideo") || v.url.lowercase().contains("hdslb.com") || v.url.lowercase().contains("/upgcxcode/") || v.url.lowercase().contains("mountaintoys.cn") || v.mediaType == "bili_dash"
                    v.mediaType = if (vIsBili) "bili_dash" else "dual_dash"
                    val muxTag = if (isDyUrl) "[抖音音画合一] " else "[音画合一] "
                    if (!v.title.contains("音画合一")) {
                        v.title = "$muxTag${v.title.removePrefix("[音画合一] ").removePrefix("[抖音音画合一] ")}"
                    }
                    pairedCount++
                }
            }
            if ((isBili || isDyUrl) && (pairedCount > 0 || (resolvedAid.isNotBlank() && tab.sniffedList.any { it.awemeId == resolvedAid && it.audioUrl.isNotBlank() }))) {
                if (currentTab() === tab) updateSniffBadge()
                return
            }
        }

        var pairedAudio = ""
        var finalType = mType
        if (!isAudio && (mType == "video" || mType == "bili_dash")) {
            val matchA = tab.sniffedList.find {
                it.mediaType == "audio" &&
                    (!isDyUrl || (resolvedAid.isNotBlank() && it.awemeId == resolvedAid)) &&
                    (pageUrl.isBlank() || it.pageUrl.isBlank() || it.pageUrl == pageUrl) &&
                    Regex("302(80|32|16)\\.m4s|mp4a|\\.m4a|\\.aac", RegexOption.IGNORE_CASE).containsMatchIn(it.url.lowercase())
            } ?: if (!isDyUrl) tab.sniffedList.find {
                it.mediaType == "audio" && (pageUrl.isBlank() || it.pageUrl.isBlank() || it.pageUrl == pageUrl)
            } else null
            if (matchA != null) {
                pairedAudio = matchA.url
                finalType = if (isBili) "bili_dash" else "dual_dash"
            }
        }

        val bestFromTab = tab.titleCandidates.firstOrNull().orEmpty()
        val cleanTitle = when {
            isTitleMatched && pageTitle.isNotBlank() -> pageTitle
            pageTitle.isNotBlank() && !Regex("^(video|untitled|index|dplayer|ckplayer|artplayer|xgplayer|91porn|chinese homemade video|网页捕获媒体)$", RegexOption.IGNORE_CASE).matches(pageTitle.trim()) -> pageTitle
            bestFromTab.isNotBlank() -> bestFromTab
            else -> pageTitle.ifBlank { "网页捕获媒体" }
        }
        val displayTitle = when {
            pairedAudio.isNotBlank() && !cleanTitle.startsWith("[音画合一]") -> "[音画合一] $cleanTitle"
            isAudio -> "[独立音频] $cleanTitle"
            else -> cleanTitle
        }
        val itemCands = mutableListOf<String>()
        if (cleanTitle.isNotBlank() && cleanTitle != "网页捕获媒体") itemCands.add(cleanTitle)
        explicitCandidates.forEach { c -> if (c.isNotBlank() && !itemCands.contains(c)) itemCands.add(c) }
        tab.titleCandidates.forEach { c -> if (c.isNotBlank() && !itemCands.contains(c)) itemCands.add(c) }

        val siteUrlRef = pageUrl.ifBlank { tab.currentUrl }
        val prefsForSite = AppConfig.getSitePreferences(siteUrlRef).filter { it.prefMode != "exclude" }
        val exactPref = prefsForSite.find {
            val pk = AppConfig.normalizePageKey(siteUrlRef)
            pk.isNotEmpty() && it.pageKey == pk
        }
        val prefExactTitle = exactPref?.title?.takeIf { it.isNotBlank() }
        val prefLocTitle = tab.prefExtractedTitle.takeIf { it.isNotBlank() && (pageUrl.isBlank() || pageUrl == tab.currentUrl) }
        val resolvedItemTitle = when {
            prefExactTitle != null -> prefExactTitle
            prefLocTitle != null -> {
                when {
                    pairedAudio.isNotBlank() -> "[音画合一] $prefLocTitle"
                    isAudio -> "[独立音频] $prefLocTitle"
                    else -> prefLocTitle
                }
            }
            else -> displayTitle
        }
        if (prefExactTitle != null && !itemCands.contains(prefExactTitle)) {
            itemCands.add(0, prefExactTitle)
        }
        if (prefLocTitle != null && !itemCands.contains(prefLocTitle)) {
            itemCands.add(0, prefLocTitle)
        }

        val item = SniffedMedia(
            id = UUID.randomUUID().toString().take(8),
            title = resolvedItemTitle,
            url = url,
            audioUrl = pairedAudio,
            mediaType = finalType,
            resolution = resolution,
            durationSec = durationSec,
            contentLength = contentLength,
            fileExt = fileExt,
            pageUrl = pageUrl,
            headers = headers,
            titleCandidates = itemCands.take(12).toMutableList(),
            titleMatched = isTitleMatched || prefExactTitle != null || prefLocTitle != null,
            awemeId = resolvedAid
        )
        synchronized(tab.seenKeys) {
            if (isAudio) {
                tab.sniffedList.add(item)
            } else {
                tab.sniffedList.add(0, item)
            }
            if (prefsForSite.isNotEmpty() && tab.sniffedList.size > 1) {
                val sorted = tab.sniffedList.sortedByDescending {
                    AppConfig.scoreStreamWithSitePreferences(siteUrlRef, it.url, it.title)
                }
                tab.sniffedList.clear()
                tab.sniffedList.addAll(sorted)
            }
        }
        if (currentTab() === tab) updateSniffBadge()
    }

    private fun updateSniffBadge() {
        runOnUiThread {
            if (!isFinishing && ::tvSniffedCount.isInitialized) {
                tvSniffedCount.text = currentTab().sniffedList.size.toString()
            }
        }
    }

    private fun showSniffedBottomSheet() {
        val tab = currentTab()
        val dlg = BottomSheetDialog(this)
        ThemeManager.styleBottomSheet(dlg, this)
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(ThemeManager.current().bgPanel)
            setPadding(36, 32, 36, 32)
        }

        val headerRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, 0, 0, 20)
        }
        headerRow.addView(ImageView(this).apply {
            setImageResource(R.drawable.ic_download)
            setColorFilter(getColor(R.color.accent_cyan))
            layoutParams = LinearLayout.LayoutParams(48, 48).apply { marginEnd = 16 }
        })
        headerRow.addView(TextView(this).apply {
            text = if (tab.sniffedList.isEmpty()) {
                "暂未捕获资源 (可播放视频或点击下载链接)"
            } else {
                "已捕获媒体与文件 (${tab.sniffedList.size}) · 点击查看详情"
            }
            setTextColor(getColor(R.color.text_primary))
            textSize = 14.5f
            setTypeface(null, android.graphics.Typeface.BOLD)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        })
        headerRow.addView(Button(this).apply {
            text = "本地分片"
            textSize = 11.5f
            setTextColor(getColor(R.color.accent_purple))
            setBackgroundResource(R.drawable.bg_input)
            setPadding(18, 0, 18, 0)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, 80)
            setOnClickListener {
                SegmentPickerDialog.showCachedSegmentsManager(this@BrowserActivity, scope)
            }
        })
        root.addView(headerRow)

        val sortedSniffed = if (AppConfig.getSitePreferences(tab.currentUrl).isNotEmpty()) {
            tab.sniffedList.sortedByDescending {
                AppConfig.scoreStreamWithSitePreferences(tab.currentUrl, it.url, it.title)
            }.toMutableList()
        } else {
            tab.sniffedList.toMutableList()
        }
        val pal = ThemeManager.current()
        lateinit var sniffAdapter: SniffedAdapter
        lateinit var btnBatchDl: Button
        val enableBatch = sortedSniffed.size > 1
        sniffAdapter = SniffedAdapter(
            sortedSniffed,
            onInspect = { item ->
                showMediaDetailDialog(item) {
                    sniffAdapter.notifyDataSetChanged()
                }
            },
            onPreview = { item ->
                launchExternalPreview(item)
            },
            onDownload = { item ->
                TaskManager.addFromSniffed(this@BrowserActivity, item)
                Toast.makeText(this@BrowserActivity, "已加入后台下载队列（停留在当前页面）: ${item.title}", Toast.LENGTH_SHORT).show()
                dlg.dismiss()
            },
            onSegments = { item ->
                val cands = (item.titleCandidates + currentTab().titleCandidates).distinct()
                SegmentPickerDialog.show(
                    activity = this@BrowserActivity,
                    scope = scope,
                    initialTitle = item.title,
                    m3u8Url = item.url,
                    headers = item.headers,
                    candidateTitles = cands
                ) { cfg ->
                    item.title = cfg.baseTitle
                    sniffAdapter.notifyDataSetChanged()
                    TaskManager.addFromSniffed(
                        context = this@BrowserActivity,
                        m = item,
                        segmentStart = cfg.startIdx,
                        segmentEnd = cfg.endIdx,
                        transcodeMp4 = cfg.transcodeMp4,
                        keepSegments = cfg.keepSegments,
                        segmentsOnly = cfg.segmentsOnly,
                        mergeScope = cfg.mergeScope,
                        targetFolder = cfg.targetFolder,
                        baseTitle = cfg.baseTitle
                    )
                    val msg = if (cfg.segmentsOnly) "已开始仅下载分片（不合并，停留在当前页）: ${cfg.resolvedTitle}"
                    else "已开始分片下载（停留在当前页面）: ${cfg.resolvedTitle}"
                    Toast.makeText(this@BrowserActivity, msg, Toast.LENGTH_SHORT).show()
                }
            },
            showSelectionBoxes = enableBatch,
            onSelectionChanged = { cnt ->
                if (enableBatch) {
                    btnBatchDl.text = "批量下载选中 ($cnt)"
                    btnBatchDl.isEnabled = cnt > 0
                }
            }
        )

        if (enableBatch) {
            val batchBar = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                setPadding(0, 0, 0, 14)
            }
            batchBar.addView(Button(this).apply {
                text = "全选"
                ThemeManager.styleCompactButton(this, pal.bgInput, pal.textPrimary, pal.border, 8f, 11.5f, 10f, 6f, 34f)
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { marginEnd = 8 }
                setOnClickListener { sniffAdapter.selectAll() }
            })
            batchBar.addView(Button(this).apply {
                text = "全不选"
                ThemeManager.styleCompactButton(this, pal.bgInput, pal.textSecondary, pal.border, 8f, 11.5f, 10f, 6f, 34f)
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { marginEnd = 8 }
                setOnClickListener { sniffAdapter.deselectAll() }
            })
            btnBatchDl = Button(this).apply {
                text = "批量下载选中 (0)"
                isEnabled = false
                ThemeManager.styleCompactButton(this, pal.accent, ThemeManager.contrastOn(pal.accent), pal.accent, 8f, 11.5f, 12f, 6f, 34f)
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                setOnClickListener {
                    val chosen = sortedSniffed.filter { sniffAdapter.selectedUrls.contains(it.url) }
                    if (chosen.isEmpty()) return@setOnClickListener
                    chosen.forEach { TaskManager.addFromSniffed(this@BrowserActivity, it) }
                    Toast.makeText(this@BrowserActivity, "已批量加入下载队列 (${chosen.size} 项)", Toast.LENGTH_SHORT).show()
                    dlg.dismiss()
                }
            }
            batchBar.addView(btnBatchDl)
            root.addView(batchBar)
        }

        val rv = RecyclerView(this).apply {
            layoutManager = LinearLayoutManager(this@BrowserActivity)
            adapter = sniffAdapter
        }
        root.addView(rv, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 780))
        dlg.setContentView(root)
        dlg.show()
    }

    private fun showMediaDetailDialog(item: SniffedMedia, onMetadataUpdated: () -> Unit) {
        val box = LinearLayout(this).apply {
            val p = ThemeManager.current()
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(p.bgPanel)
            setPadding(44, 34, 44, 24)
        }
        val pal = ThemeManager.current()

        val etTitle = EditText(this).apply {
            setText(item.title)
            hint = "输入或修改保存标题..."
            setTextColor(pal.textPrimary)
            setHintTextColor(pal.textMuted)
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, this@BrowserActivity)
            setPadding(24, 18, 24, 18)
            textSize = 13.5f
        }
        box.addView(TextView(this).apply {
            text = "媒体标题 (可直接编辑或在下方切换网页候选标题)："
            setTextColor(pal.accent)
            textSize = 11.5f
            setPadding(0, 0, 0, 8)
        })
        box.addView(etTitle)

        val candList = mutableListOf<String>()
        if (item.title.isNotBlank()) candList.add(item.title)
        item.titleCandidates.forEach { c -> if (c.isNotBlank() && !candList.contains(c)) candList.add(c) }
        currentTab().titleCandidates.forEach { c -> if (c.isNotBlank() && !candList.contains(c)) candList.add(c) }
        if (candList.size > 1) {
            val labels = candList.mapIndexed { idx, c -> if (idx == 0) "★ 当前/推荐: $c" else "备选 $idx: $c" }
            val spinner = Spinner(this).apply {
                adapter = ThemeManager.makeThemedSpinnerAdapter(this@BrowserActivity, labels, pal)
                background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, this@BrowserActivity)
                var initSkipped = false
                onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
                    override fun onItemSelected(parent: AdapterView<*>?, view: View?, pos: Int, id: Long) {
                        if (!initSkipped) {
                            initSkipped = true
                            return
                        }
                        val chosen = candList.getOrNull(pos) ?: return
                        etTitle.setText(chosen)
                        item.title = chosen
                        onMetadataUpdated()
                    }
                    override fun onNothingSelected(parent: AdapterView<*>?) {}
                }
            }
            box.addView(spinner, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin = 10
                bottomMargin = 14
            })
        } else {
            (etTitle.layoutParams as? LinearLayout.LayoutParams)?.bottomMargin = 14
        }

        val typeName = when {
            item.audioUrl.isNotBlank() || item.mediaType == "bili_dash" || item.mediaType == "dual_dash" -> "音画双流分离合并 (FFmpeg 一键合成 MP4)"
            item.mediaType == "m3u8" -> "M3U8 HLS 分片流"
            item.mediaType == "audio" -> "音频文件 (.${item.fileExt.ifBlank { "m4a" }})"
            item.mediaType == "file" -> "文档 / 压缩包 / 安装包 (.${item.fileExt.ifBlank { "bin" }})"
            else -> "视频直链 (.${item.fileExt.ifBlank { "mp4" }})"
        }

        val tvInfo = TextView(this).apply {
            setTextColor(pal.textSecondary)
            textSize = 13f
            setLineSpacing(8f, 1.15f)
            background = ThemeManager.makeRoundedBg(pal.bgCard, 12f, pal.border, 1f, this@BrowserActivity)
            setPadding(28, 24, 28, 24)
        }

        fun renderDetailText(probing: Boolean) {
            val durStr = if (item.durationSec > 0) "${SniffedAdapter.formatDuration(item.durationSec)} (${item.durationSec} 秒)" else if (probing) "正在探测..." else "未知 / 直播流"
            val resStr = item.resolution.ifBlank { if (probing) "正在探测..." else "未知 (下载后原生封装保留原画)" }
            val sizeStr = if (item.contentLength > 0) SniffedAdapter.formatBytes(item.contentLength) else if (item.mediaType == "m3u8") "流媒体分片 (按播放时长估算)" else if (probing) "正在探测..." else "未知"
            val codecLine = if (item.codecHint.isNotBlank()) "\n编码信息：${item.codecHint}" else ""

            tvInfo.text = buildString {
                append("标题：${item.title}\n")
                append("类型：$typeName\n")
                append("时长：$durStr\n")
                append("分辨率：$resStr\n")
                append("文件大小：$sizeStr")
                append(codecLine)
                append("\n\n直链地址：\n${item.url}")
                if (item.pageUrl.isNotBlank()) {
                    append("\n\n来源网页：\n${item.pageUrl}")
                }
            }
        }

        renderDetailText(probing = true)
        box.addView(tvInfo)

        if (item.mediaType == "m3u8" || item.url.lowercase().contains(".m3u8")) {
            val btnSeg = Button(this).apply {
                text = "分片下载 / 指定区间合成转码 MP4"
                ThemeManager.styleCompactButton(this, pal.bgInput, pal.accent, pal.border, 8f, 12.5f, 12f, 9f, 40f)
            }
            box.addView(btnSeg, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin = 14
            })
            btnSeg.setOnClickListener {
                val edited = etTitle.text.toString().trim().ifBlank { item.title }
                val cands = (item.titleCandidates + currentTab().titleCandidates).distinct()
                SegmentPickerDialog.show(
                    activity = this,
                    scope = scope,
                    initialTitle = edited,
                    m3u8Url = item.url,
                    headers = item.headers,
                    candidateTitles = cands
                ) { cfg ->
                    item.title = cfg.baseTitle
                    etTitle.setText(cfg.baseTitle)
                    onMetadataUpdated()
                    TaskManager.addFromSniffed(
                        context = this,
                        m = item,
                        segmentStart = cfg.startIdx,
                        segmentEnd = cfg.endIdx,
                        transcodeMp4 = cfg.transcodeMp4,
                        keepSegments = cfg.keepSegments,
                        segmentsOnly = cfg.segmentsOnly,
                        mergeScope = cfg.mergeScope,
                        targetFolder = cfg.targetFolder,
                        baseTitle = cfg.baseTitle
                    )
                    val msg = if (cfg.segmentsOnly) "已开始仅下载分片（不合并，停留在当前页）: ${cfg.resolvedTitle}"
                    else "已开始分片下载（停留在当前页面）: ${cfg.resolvedTitle}"
                    Toast.makeText(this, msg, Toast.LENGTH_SHORT).show()
                }
            }
        }

        val btnSavePref = Button(this).apply {
            text = "记住为该网站偏好 (正确片名 + 视频位置)"
            ThemeManager.styleCompactButton(this, pal.bgInput, pal.accent, pal.border, 8f, 12f, 12f, 9f, 40f)
            setOnClickListener {
                val edited = etTitle.text.toString().trim().ifBlank { item.title }
                val targetPage = item.pageUrl.ifBlank { currentTab().currentUrl }
                val wv = currentTab().webView
                if (wv != null && !currentTab().isStartPage) {
                    wv.evaluateJavascript("(function(){try{return document.documentElement?document.documentElement.outerHTML:'';}catch(e){return '';}})()") { rawJsonHtml ->
                        val liveHtml = try {
                            if (rawJsonHtml != null && rawJsonHtml != "null" && rawJsonHtml.startsWith("\"")) {
                                org.json.JSONTokener(rawJsonHtml).nextValue() as? String ?: ""
                            } else ""
                        } catch (_: Throwable) { "" }
                        TaskDetailAndPrefsDialogs.showSiteConfigAndPrefsDialog(
                            this@BrowserActivity,
                            initialPageUrl = targetPage,
                            initialTitle = edited,
                            initialVideoUrl = item.url,
                            initialHtml = liveHtml
                        )
                    }
                } else {
                    TaskDetailAndPrefsDialogs.showSiteConfigAndPrefsDialog(
                        this@BrowserActivity,
                        initialPageUrl = targetPage,
                        initialTitle = edited,
                        initialVideoUrl = item.url
                    )
                }
            }
        }
        box.addView(btnSavePref, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            topMargin = 12
        })

        val dlg = ThemeManager.dialogBuilder(this)
            .setTitle("资源详细信息")
            .setView(box)
            .setPositiveButton("立即下载") { _, _ ->
                val edited = etTitle.text.toString().trim()
                if (edited.isNotEmpty()) {
                    item.title = edited
                    onMetadataUpdated()
                }
                TaskManager.addFromSniffed(this, item)
                Toast.makeText(this, "已加入后台下载队列（停留在当前页面）: ${item.title}", Toast.LENGTH_SHORT).show()
            }
            .setNeutralButton(if (item.mediaType == "file") "复制链接" else "外部在线预览") { _, _ ->
                val edited = etTitle.text.toString().trim()
                if (edited.isNotEmpty()) {
                    item.title = edited
                    onMetadataUpdated()
                }
                if (item.mediaType == "file") {
                    val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                    cm.setPrimaryClip(ClipData.newPlainText("url", item.url))
                    Toast.makeText(this, "已复制资源链接到剪贴板", Toast.LENGTH_SHORT).show()
                } else {
                    launchExternalPreview(item)
                }
            }
            .setNegativeButton("关闭") { _, _ ->
                val edited = etTitle.text.toString().trim()
                if (edited.isNotEmpty() && edited != item.title) {
                    item.title = edited
                    onMetadataUpdated()
                }
            }
            .create()
        dlg.show()

        scope.launch(Dispatchers.IO) {
            probeMediaMetadata(item)
            withContext(Dispatchers.Main) {
                if (!isFinishing && dlg.isShowing) {
                    renderDetailText(probing = false)
                    onMetadataUpdated()
                }
            }
        }
    }

    private fun launchExternalPreview(item: SniffedMedia) {
        val isDy = isDouyinMediaUrl(item.url) ||
            item.pageUrl.contains("douyin.com", ignoreCase = true) ||
            item.pageUrl.contains("iesdouyin.com", ignoreCase = true)
        if (isDy && item.url.startsWith("http", ignoreCase = true)) {
            val siblingDy = currentTab().sniffedList
                .filter { it.mediaType == item.mediaType && it.url != item.url && (item.pageUrl.isBlank() || it.pageUrl == item.pageUrl) }
                .map { it.url }
            val allDy = (listOf(item.url) + siblingDy).filter { it.isNotBlank() }.distinct()
            val directDyUrl = allDy.firstOrNull { u ->
                val l = u.lowercase()
                !l.contains("-prime.") && !Regex("(?:^|[?&])(?:signature|tk|is_ssr)=", RegexOption.IGNORE_CASE).containsMatchIn(l)
            } ?: item.url
            try {
                val mime = if (item.mediaType == "audio") "audio/*" else "video/*"
                val intent = Intent(Intent.ACTION_VIEW).apply {
                    setDataAndType(android.net.Uri.parse(directDyUrl), mime)
                }
                startActivity(Intent.createChooser(intent, "选择外部播放器直链在线预览"))
            } catch (_: Throwable) {
                startActivity(
                    Intent(this@BrowserActivity, PlayerActivity::class.java)
                        .putExtra("play_url", directDyUrl)
                        .putExtra("title", item.title)
                )
            }
            return
        }
        Toast.makeText(this, "正在建立本地防盗链代理通道...", Toast.LENGTH_SHORT).show()
        scope.launch {
            val siblingUrls = currentTab().sniffedList
                .filter { it.mediaType == item.mediaType && it.url != item.url && (item.pageUrl.isBlank() || it.pageUrl == item.pageUrl) }
                .map { it.url }
            val allCands = (listOf(item.url) + siblingUrls).filter { it.isNotBlank() }.distinct()
            val primaryUrl = allCands.firstOrNull { u ->
                val l = u.lowercase()
                !l.contains("mountaintoys.cn") && !l.contains("szbdyd.com")
            } ?: item.url
            val backups = allCands.filter { it != primaryUrl }
            val proxyUrl = LocalStreamProxy.openExternalPreview(
                this@BrowserActivity,
                primaryUrl,
                item.mediaType,
                item.headers,
                backupUrls = backups
            )
            if (isFinishing) return@launch
            try {
                val mime = if (item.mediaType == "audio") "audio/*" else "video/*"
                val intent = Intent(Intent.ACTION_VIEW).apply {
                    setDataAndType(android.net.Uri.parse(proxyUrl), mime)
                }
                startActivity(Intent.createChooser(intent, "选择外部播放器在线预览"))
            } catch (_: Throwable) {
                Toast.makeText(this@BrowserActivity, "未找到可用的外部播放器，正在尝试内置播放", Toast.LENGTH_SHORT).show()
                startActivity(
                    Intent(this@BrowserActivity, PlayerActivity::class.java)
                        .putExtra("play_url", proxyUrl)
                        .putExtra("title", item.title)
                )
            }
        }
    }

    private fun probeMediaMetadata(item: SniffedMedia) {
        try {
            val reqB = Request.Builder().url(item.url)
            item.headers.forEach { (k, v) -> if (k.isNotBlank() && v.isNotBlank()) reqB.header(k, v) }

            if (item.mediaType == "m3u8") {
                probeClient.newCall(reqB.get().build()).execute().use { resp ->
                    val body = resp.body?.string()?.take(65536) ?: return
                    if (item.resolution.isBlank()) {
                        Regex("RESOLUTION=(\\d+x\\d+)", RegexOption.IGNORE_CASE).findAll(body).maxByOrNull { m ->
                            m.groupValues[1].substringAfter("x").toIntOrNull() ?: 0
                        }?.let { m -> item.resolution = m.groupValues[1] }
                    }
                    if (item.codecHint.isBlank()) {
                        Regex("CODECS=\"([^\"]+)\"", RegexOption.IGNORE_CASE).find(body)?.let { m ->
                            item.codecHint = m.groupValues[1]
                        }
                    }
                    if (item.durationSec <= 0) {
                        var sum = 0.0
                        Regex("#EXTINF:([0-9.]+)").findAll(body).forEach { m ->
                            sum += m.groupValues[1].toDoubleOrNull() ?: 0.0
                        }
                        if (sum > 0.5) item.durationSec = sum.toInt()
                    }
                }
            } else {
                probeClient.newCall(reqB.head().build()).execute().use { resp ->
                    val len = resp.header("Content-Length")?.toLongOrNull() ?: 0L
                    if (len > 0L) item.contentLength = len
                    val cType = resp.header("Content-Type") ?: ""
                    if (item.codecHint.isBlank() && cType.isNotBlank()) {
                        item.codecHint = cType.substringBefore(";")
                    }
                }
            }
        } catch (_: Throwable) {}
    }

    private fun openSeriesPicker() {
        val tab = currentTab()
        val wv = tab.webView
        val curUrl = wv?.url ?: tab.currentUrl
        if (tab.isStartPage || !curUrl.startsWith("http")) {
            Toast.makeText(this, "请先打开一个剧集/视频网页", Toast.LENGTH_SHORT).show()
            return
        }

        val cookie = try { CookieManager.getInstance().getCookie(curUrl) ?: "" } catch (_: Throwable) { "" }
        val hdrs = mapOf("Cookie" to cookie, "User-Agent" to cachedUserAgent)

        Toast.makeText(this, "正在探测当前网页同系列合集...", Toast.LENGTH_SHORT).show()
        wv?.evaluateJavascript(SnifferScripts.SCAN_SERIES_JS) { jsRes ->
            scope.launch(Dispatchers.IO) {
                val apiRes = VideoParser.parseVideoUrl(curUrl, hdrs)
                var chosenSeries = apiRes.series

                if (chosenSeries == null && !jsRes.isNullOrBlank() && jsRes != "null") {
                    try {
                        val unquoted = JSONObject("{\"v\":$jsRes}").getString("v")
                        val obj = JSONObject(unquoted)
                        if (obj.optBoolean("has_series")) {
                            val arr = obj.getJSONArray("episodes")
                            val eps = (0 until arr.length()).map { i ->
                                val o = arr.getJSONObject(i)
                                SeriesEpisode(o.getInt("index"), o.getString("title"), o.getString("page_url"))
                            }
                            if (eps.size > 1) {
                                chosenSeries = SeriesInfo(obj.optString("series_title", "同系列合集"), "web_dom", eps.size, obj.optInt("current_index"), curUrl, eps)
                            }
                        }
                    } catch (_: Exception) {}
                }

                withContext(Dispatchers.Main) {
                    if (isFinishing) return@withContext
                    val finalSeries = chosenSeries
                    if (finalSeries == null || finalSeries.episodes.size < 2) {
                        Toast.makeText(this@BrowserActivity, "当前页面未检测到多集或合集列表", Toast.LENGTH_SHORT).show()
                    } else {
                        showSeriesPickerDialog(finalSeries, hdrs)
                    }
                }
            }
        }
    }

    private fun showSeriesPickerDialog(series: SeriesInfo, extraHeaders: Map<String, String>) {
        val dlg = BottomSheetDialog(this)
        ThemeManager.styleBottomSheet(dlg, this)
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(ThemeManager.current().bgPanel)
            setPadding(36, 32, 36, 32)
        }
        val titleRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, 0, 0, 16)
        }
        titleRow.addView(ImageView(this).apply {
            setImageResource(R.drawable.ic_series)
            setColorFilter(getColor(R.color.accent_cyan))
            layoutParams = LinearLayout.LayoutParams(46, 46).apply { marginEnd = 14 }
        })
        titleRow.addView(TextView(this).apply {
            text = "${series.seriesTitle} (共 ${series.total} 集)"
            setTextColor(getColor(R.color.accent_cyan))
            textSize = 15.5f
            setTypeface(null, android.graphics.Typeface.BOLD)
        })
        root.addView(titleRow)

        lateinit var dlBtn: Button
        val adapter = SeriesAdapter(series.episodes) {
            val cnt = series.episodes.count { it.selected }
            dlBtn.text = "一键爬取选中 ($cnt 集)"
            dlBtn.isEnabled = cnt > 0
        }

        val palSeries = ThemeManager.current()
        val quickRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, 0, 0, 12)
        }
        val updateSerUi = {
            adapter.notifyDataSetChanged()
            val cnt = series.episodes.count { it.selected }
            dlBtn.text = "一键爬取选中 ($cnt 集)"
            dlBtn.isEnabled = cnt > 0
        }
        quickRow.addView(Button(this).apply {
            text = "全选"
            ThemeManager.styleCompactButton(this, palSeries.bgInput, palSeries.textPrimary, palSeries.border, 8f, 11.5f, 10f, 6f, 34f)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = 6 }
            setOnClickListener {
                series.episodes.forEach { it.selected = true }
                updateSerUi()
            }
        })
        quickRow.addView(Button(this).apply {
            text = "全不选"
            ThemeManager.styleCompactButton(this, palSeries.bgInput, palSeries.textSecondary, palSeries.border, 8f, 11.5f, 10f, 6f, 34f)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = 6 }
            setOnClickListener {
                series.episodes.forEach { it.selected = false }
                updateSerUi()
            }
        })
        val openRangePicker = { autoDlAfter: Boolean ->
            val palD = ThemeManager.current()
            val row = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                setPadding(36, 20, 36, 12)
            }
            val etStart = EditText(this).apply {
                hint = "起始集"
                setText("1")
                inputType = android.text.InputType.TYPE_CLASS_NUMBER
                gravity = Gravity.CENTER
                setTextColor(palD.textPrimary)
                setHintTextColor(palD.textMuted)
                background = ThemeManager.makeRoundedBg(palD.bgInput, 8f, palD.border, 1f, this@BrowserActivity)
                setPadding(16, 14, 16, 14)
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
            val tvDash = TextView(this).apply {
                text = "  ~  "
                textSize = 15f
                setTextColor(palD.textPrimary)
            }
            val etEnd = EditText(this).apply {
                hint = "结束集"
                setText(series.episodes.size.toString())
                inputType = android.text.InputType.TYPE_CLASS_NUMBER
                gravity = Gravity.CENTER
                setTextColor(palD.textPrimary)
                setHintTextColor(palD.textMuted)
                background = ThemeManager.makeRoundedBg(palD.bgInput, 8f, palD.border, 1f, this@BrowserActivity)
                setPadding(16, 14, 16, 14)
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
            row.addView(etStart)
            row.addView(tvDash)
            row.addView(etEnd)
            ThemeManager.dialogBuilder(this)
                .setTitle(if (autoDlAfter) "区间下载 (共 ${series.episodes.size} 集)" else "区间选择集数 (共 ${series.episodes.size} 集)")
                .setView(row)
                .setPositiveButton(if (autoDlAfter) "立即区间下载" else "确定选中") { _, _ ->
                    val n = series.episodes.size
                    val sNum = (etStart.text.toString().toIntOrNull() ?: 1).coerceIn(1, n)
                    val eNum = (etEnd.text.toString().toIntOrNull() ?: n).coerceIn(sNum, n)
                    series.episodes.forEachIndexed { idx, ep ->
                        val epNo = idx + 1
                        ep.selected = epNo in sNum..eNum
                    }
                    updateSerUi()
                    if (autoDlAfter) {
                        val chosen = series.episodes.filter { it.selected }
                        if (chosen.isNotEmpty()) {
                            VideoParser.submitSeriesDownloads(this@BrowserActivity, chosen, series.seriesTitle, true, true, extraHeaders) { msg ->
                                if (!isFinishing) Toast.makeText(this@BrowserActivity, msg, Toast.LENGTH_SHORT).show()
                            }
                            dlg.dismiss()
                        }
                    }
                }
                .setNegativeButton("取消", null)
                .show()
        }
        quickRow.addView(Button(this).apply {
            text = "区间选择"
            ThemeManager.styleCompactButton(this, palSeries.bgInput, palSeries.accent, palSeries.border, 8f, 11.5f, 8f, 6f, 34f)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.15f).apply { marginEnd = 6 }
            setOnClickListener { openRangePicker(false) }
        })
        quickRow.addView(Button(this).apply {
            text = "区间下载"
            ThemeManager.styleCompactButton(this, palSeries.accent, ThemeManager.contrastOn(palSeries.accent), palSeries.accent, 8f, 11.5f, 8f, 6f, 34f)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.15f)
            setOnClickListener { openRangePicker(true) }
        })
        root.addView(quickRow)

        val rv = RecyclerView(this).apply {
            layoutManager = LinearLayoutManager(this@BrowserActivity)
            this.adapter = adapter
        }
        root.addView(rv, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 680))

        dlBtn = Button(this).apply {
            text = "一键爬取选中 (${series.episodes.count { it.selected }} 集)"
            setBackgroundResource(R.drawable.bg_pill_series)
            setTextColor(0xFFFFFFFF.toInt())
            isAllCaps = false
            includeFontPadding = false
            textSize = 13f
            minHeight = ThemeManager.dp(this@BrowserActivity, 42f)
            setPadding(ThemeManager.dp(this@BrowserActivity, 14f), ThemeManager.dp(this@BrowserActivity, 10f), ThemeManager.dp(this@BrowserActivity, 14f), ThemeManager.dp(this@BrowserActivity, 10f))
            setOnClickListener {
                val chosen = series.episodes.filter { it.selected }
                if (chosen.isEmpty()) return@setOnClickListener
                VideoParser.submitSeriesDownloads(this@BrowserActivity, chosen, series.seriesTitle, true, true, extraHeaders) { msg ->
                    if (!isFinishing) Toast.makeText(this@BrowserActivity, msg, Toast.LENGTH_SHORT).show()
                }
                dlg.dismiss()
            }
        }
        val lpBtn = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = 20 }
        root.addView(dlBtn, lpBtn)
        dlg.setContentView(root)
        dlg.show()
    }
}
