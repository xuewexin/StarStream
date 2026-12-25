package com.starstream.downloader.core

import android.content.Context
import android.content.SharedPreferences

enum class TaskStatus {
    WAITING, DOWNLOADING, MUXING, COMPLETED, PAUSED, ERROR
}

data class DownloadTask(
    val id: String,
    var title: String,
    var url: String,
    var audioUrl: String = "",
    var coverUrl: String = "",
    var pageUrl: String = "",
    var mediaType: String = "video", // m3u8, video, audio, bili_dash, image, live_photo, file
    var resolution: String = "",
    var durationSec: Int = 0,
    var subDir: String = "",
    var headers: MutableMap<String, String> = mutableMapOf(),
    var status: TaskStatus = TaskStatus.WAITING,
    var progress: Int = 0,
    var downloadedBytes: Long = 0L,
    var totalBytes: Long = 0L,
    var speedText: String = "",
    var outputPath: String = "",
    var exportedUri: String = "",
    var errorMsg: String = "",
    var logSummary: String = "",
    var threadOverride: Int = 0,
    var segmentStart: Int = 0,
    var segmentEnd: Int = 0,
    var transcodeMp4: Boolean = false,
    var keepSegments: Boolean = false,
    var baseTitle: String = "",
    var segmentsOnly: Boolean = false,
    var mergeScope: String = "with_existing",
    var targetFolder: String = "",
    var cacheFolderPath: String = "",
    var missingSegmentsSummary: String = "",
    var targetFormat: String = "",
    var proxyOverride: String = "",
    var tokenRefreshEnabled: Boolean? = null,
    var excludedSegments: List<Int> = emptyList(),
    var keepAllSegments: Boolean = false,
    var autoFilterAds: Boolean? = null,
    var danmakuMergeMode: String = "",   // "", "save_only", "burn", "soft"
    var danmakuSource: String = ""
)

data class SniffedMedia(
    val id: String,
    var title: String,
    val url: String,
    var audioUrl: String = "",
    var mediaType: String = "video",
    var resolution: String = "",
    var durationSec: Int = 0,
    var contentLength: Long = 0L,
    var fileExt: String = "",
    var codecHint: String = "",
    val pageUrl: String = "",
    val headers: MutableMap<String, String> = mutableMapOf(),
    val titleCandidates: MutableList<String> = mutableListOf(),
    var titleMatched: Boolean = false,
    var awemeId: String = "",
    var vid: String = "",
    var isActive: Boolean = false,
    var activeTimestamp: Long = 0L,
    val timestamp: Long = System.currentTimeMillis()
)

data class SeriesEpisode(
    val index: Int,
    val title: String,
    val pageUrl: String,
    val durationSec: Int = 0,
    val bvid: String = "",
    val cid: Long = 0L,
    val epId: Long = 0L,
    val isPgc: Boolean = false,
    val audioSid: Long = 0L,
    val mediaType: String = "video",
    val directUrl: String = "",
    val audioUrl: String = "",
    val coverUrl: String = "",
    val format: String = "",
    var selected: Boolean = true
)

data class SeriesInfo(
    val seriesTitle: String,
    val seriesType: String,
    val total: Int,
    val currentIndex: Int = 0,
    val pageUrl: String = "",
    val episodes: List<SeriesEpisode> = emptyList()
)

data class ParseResult(
    val success: Boolean,
    val title: String = "",
    val url: String = "",
    val audioUrl: String = "",
    val mediaType: String = "video",
    val durationSec: Int = 0,
    val resolution: String = "",
    val coverUrl: String = "",
    val headers: MutableMap<String, String> = mutableMapOf(),
    val series: SeriesInfo? = null,
    val titleCandidates: List<String> = emptyList(),
    val error: String = "",
    val format: String = ""
)

object AppConfig {
    private const val PREF_NAME = "starstream_prefs"
    private lateinit var prefs: SharedPreferences

    private var deviceDefaultUa: String = ""

    fun init(context: Context) {
        if (!::prefs.isInitialized) {
            prefs = context.applicationContext.getSharedPreferences(PREF_NAME, Context.MODE_PRIVATE)
        }
        if (deviceDefaultUa.isEmpty()) {
            try {
                val raw = android.webkit.WebSettings.getDefaultUserAgent(context.applicationContext)
                deviceDefaultUa = raw
                    .replace("; wv)", ")")
                    .replace(Regex("\\s+Version/\\d+\\.\\d+\\s+"), " ")
                    .trim()
            } catch (_: Throwable) {}
        }
    }

    var hasSeenGuide: Boolean
        get() = prefs.getBoolean("has_seen_guide_v327", false)
        set(v) = prefs.edit().putBoolean("has_seen_guide_v327", v).apply()

    var hasSeenSpotlightGuide: Boolean
        get() = prefs.getBoolean("has_seen_spotlight_v340", false)
        set(v) = prefs.edit().putBoolean("has_seen_spotlight_v340", v).apply()

    var autoTokenRefresh: Boolean
        get() = prefs.getBoolean("auto_token_refresh", true)
        set(v) = prefs.edit().putBoolean("auto_token_refresh", v).apply()

    var autoFilterM3u8Ads: Boolean
        get() = prefs.getBoolean("auto_filter_m3u8_ads", true)
        set(v) = prefs.edit().putBoolean("auto_filter_m3u8_ads", v).apply()

    var livePhotoProfile: String
        get() = prefs.getString("live_photo_profile", "auto") ?: "auto"
        set(v) = prefs.edit().putString("live_photo_profile", v.trim().lowercase().ifBlank { "auto" }).apply()

    var starPromptPeriodWeeks: Int
        get() = prefs.getInt("star_prompt_period_weeks", 1).coerceIn(1, 12)
        set(v) = prefs.edit().putInt("star_prompt_period_weeks", v.coerceIn(1, 12)).apply()

    var starPromptLastShownMs: Long
        get() = prefs.getLong("star_prompt_last_shown_ms", 0L)
        set(v) = prefs.edit().putLong("star_prompt_last_shown_ms", v).apply()

    var starPromptLastVersion: String
        get() = prefs.getString("star_prompt_last_version", "") ?: ""
        set(v) = prefs.edit().putString("star_prompt_last_version", v.trim()).apply()

    var threadCount: Int
        get() = prefs.getInt("thread_count", 8).coerceIn(2, 24)
        set(v) = prefs.edit().putInt("thread_count", v.coerceIn(2, 24)).apply()

    var maxConcurrentTasks: Int
        get() = prefs.getInt("max_concurrent_tasks", 2).coerceIn(1, 6)
        set(v) = prefs.edit().putInt("max_concurrent_tasks", v.coerceIn(1, 6)).apply()

    var customSaveUri: String
        get() = prefs.getString("custom_save_uri", "") ?: ""
        set(v) = prefs.edit().putString("custom_save_uri", v.trim()).apply()

    var customSaveLabel: String
        get() = prefs.getString("custom_save_label", "") ?: ""
        set(v) = prefs.edit().putString("custom_save_label", v.trim()).apply()

    var bookmarksExpanded: Boolean
        get() = prefs.getBoolean("bookmarks_expanded", true)
        set(v) = prefs.edit().putBoolean("bookmarks_expanded", v).apply()

    var purePlatformsExpanded: Boolean
        get() = prefs.getBoolean("pure_platforms_expanded", true)
        set(v) = prefs.edit().putBoolean("pure_platforms_expanded", v).apply()

    var historyExpanded: Boolean
        get() = prefs.getBoolean("history_expanded", true)
        set(v) = prefs.edit().putBoolean("history_expanded", v).apply()

    fun getCustomScanPaths(): List<String> {
        val raw = prefs.getString("custom_scan_paths_json", "[]") ?: "[]"
        val out = mutableListOf<String>()
        try {
            val arr = org.json.JSONArray(raw)
            for (i in 0 until arr.length()) {
                val p = arr.optString(i).trim()
                if (p.isNotEmpty() && p !in out) out.add(p)
            }
        } catch (_: Throwable) {}
        return out
    }

    fun addCustomScanPath(path: String): Boolean {
        val clean = path.trim().trimEnd('/', '\\').ifBlank { return false }
        val list = getCustomScanPaths().toMutableList()
        if (list.any { it.equals(clean, ignoreCase = false) }) return false
        list.add(0, clean)
        val arr = org.json.JSONArray()
        list.take(40).forEach { arr.put(it) }
        prefs.edit().putString("custom_scan_paths_json", arr.toString()).apply()
        return true
    }

    fun removeCustomScanPath(path: String) {
        val list = getCustomScanPaths().filter { it != path }
        val arr = org.json.JSONArray()
        list.forEach { arr.put(it) }
        prefs.edit().putString("custom_scan_paths_json", arr.toString()).apply()
    }

    var uaBuildSeed: Int
        get() = prefs.getInt("ua_build_seed", 0)
        set(v) = prefs.edit().putInt("ua_build_seed", v).apply()

    var autoConvertMp4: Boolean
        get() = prefs.getBoolean("auto_convert_mp4", true)
        set(v) = prefs.edit().putBoolean("auto_convert_mp4", v).apply()

    var themeKey: String
        get() = prefs.getString("app_theme_key", "editorial") ?: "editorial"
        set(v) = prefs.edit().putString("app_theme_key", v.trim()).apply()

    var customBgPath: String
        get() = prefs.getString("custom_bg_path", "") ?: ""
        set(v) = prefs.edit().putString("custom_bg_path", v.trim()).apply()

    var bgDimPercent: Int
        get() = prefs.getInt("bg_dim_percent", 55).coerceIn(15, 90)
        set(v) = prefs.edit().putInt("bg_dim_percent", v.coerceIn(15, 90)).apply()

    var saveToGallery: Boolean
        get() = prefs.getBoolean("save_to_gallery", true)
        set(v) = prefs.edit().putBoolean("save_to_gallery", v).apply()

    var autoCheckUpdate: Boolean
        get() = prefs.getBoolean("auto_check_update", true)
        set(v) = prefs.edit().putBoolean("auto_check_update", v).apply()

    var proxyHost: String
        get() = prefs.getString("proxy_host", "") ?: ""
        set(v) = prefs.edit().putString("proxy_host", v.trim()).apply()

    var proxyPort: Int
        get() = prefs.getInt("proxy_port", 7890)
        set(v) = prefs.edit().putInt("proxy_port", v).apply()

    var useProxy: Boolean
        get() = prefs.getBoolean("use_proxy", false)
        set(v) = prefs.edit().putBoolean("use_proxy", v).apply()

    var homeUrl: String
        get() = prefs.getString("home_url", "") ?: ""
        set(v) = prefs.edit().putString("home_url", v.trim()).apply()

    var searchEngine: String
        get() = prefs.getString("search_engine", "baidu") ?: "baidu"
        set(v) = prefs.edit().putString("search_engine", v).apply()

    var uaProfile: String
        get() = prefs.getString("ua_profile", "native_android") ?: "native_android"
        set(v) = prefs.edit().putString("ua_profile", v).apply()

    var adBlockEnabled: Boolean
        get() = prefs.getBoolean("ad_block_enabled", true)
        set(v) = prefs.edit().putBoolean("ad_block_enabled", v).apply()

    var sniffVideo: Boolean
        get() = prefs.getBoolean("sniff_video", true)
        set(v) = prefs.edit().putBoolean("sniff_video", v).apply()

    var sniffAudio: Boolean
        get() = prefs.getBoolean("sniff_audio", true)
        set(v) = prefs.edit().putBoolean("sniff_audio", v).apply()

    var sniffDocs: Boolean
        get() = prefs.getBoolean("sniff_docs", true)
        set(v) = prefs.edit().putBoolean("sniff_docs", v).apply()

    private val defaultSniffExtensions = listOf(
        "mp4", "m3u8", "mpd", "flv", "mkv", "webm", "mov", "avi", "m4s",
        "mp3", "m4a", "aac", "flac", "wav", "ogg", "opus",
        "pdf", "zip", "rar", "7z", "apk", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "epub", "iso"
    )

    fun getSniffExtensions(): MutableList<String> {
        val raw = prefs.getString("sniff_extensions_json", null)
        if (raw.isNullOrBlank()) {
            return defaultSniffExtensions.toMutableList()
        }
        val list = mutableListOf<String>()
        try {
            val arr = org.json.JSONArray(raw)
            for (i in 0 until arr.length()) {
                val ext = arr.optString(i).trim().lowercase().trimStart('.')
                if (ext.isNotEmpty() && !list.contains(ext)) list.add(ext)
            }
        } catch (_: Exception) {}
        return list
    }

    fun saveSniffExtensions(exts: List<String>) {
        val clean = exts.map { it.trim().lowercase().trimStart('.') }.filter { it.isNotEmpty() }.distinct()
        val arr = org.json.JSONArray()
        clean.forEach { arr.put(it) }
        prefs.edit().putString("sniff_extensions_json", arr.toString()).apply()
    }

    fun addSniffExtensions(rawInput: String): Int {
        val current = getSniffExtensions()
        val tokens = rawInput.split(Regex("[,，\\s;；|]+"))
            .map { it.trim().lowercase().trimStart('.') }
            .filter { it.matches(Regex("[a-z0-9]{1,12}")) }
        var added = 0
        for (t in tokens) {
            if (!current.contains(t)) {
                current.add(t)
                added++
            }
        }
        if (added > 0) saveSniffExtensions(current)
        return added
    }

    fun removeSniffExtension(ext: String) {
        val clean = ext.trim().lowercase().trimStart('.')
        val current = getSniffExtensions()
        if (current.removeAll { it == clean }) {
            saveSniffExtensions(current)
        }
    }

    fun resetSniffExtensions() {
        saveSniffExtensions(defaultSniffExtensions)
    }

    fun getUserAgentString(): String {
        val patch = 110 + (uaBuildSeed % 89)
        val chromeVer = "126.0.6478.$patch"
        return when (uaProfile) {
            "native_android" -> deviceDefaultUa.ifBlank {
                "Mozilla/5.0 (Linux; Android 14; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/$chromeVer Mobile Safari/537.36"
            }
            "chrome_mobile" -> "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/$chromeVer Mobile Safari/537.36"
            "edge_pc" -> "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/$chromeVer Safari/537.36 Edg/126.0.2592.$patch"
            "safari_ios" -> "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.${5 + (uaBuildSeed % 2)} Mobile/15E148 Safari/604.1"
            "firefox_pc" -> "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:${128 + (uaBuildSeed % 3)}.0) Gecko/20100101 Firefox/${128 + (uaBuildSeed % 3)}.0"
            else -> "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/$chromeVer Safari/537.36"
        }
    }

    fun rotateIdentity(): String {
        uaBuildSeed += 1
        return getUserAgentString()
    }

    fun getUaLabel(): String {
        return when (uaProfile) {
            "native_android" -> "本机浏览器"
            "chrome_mobile" -> "Chrome 手机"
            "edge_pc" -> "Edge 桌面"
            "safari_ios" -> "Safari iOS"
            "firefox_pc" -> "Firefox 桌面"
            else -> "Chrome 桌面"
        }
    }

    fun buildSearchUrl(query: String): String {
        val q = android.net.Uri.encode(query.trim())
        return when (searchEngine) {
            "google" -> "https://www.google.com/search?q=$q"
            "bing" -> "https://www.bing.com/search?q=$q"
            "duckduckgo" -> "https://duckduckgo.com/?q=$q"
            "yandex" -> "https://yandex.com/search/?text=$q"
            else -> "https://www.baidu.com/s?wd=$q"
        }
    }

    fun getSearchEngineLabel(): String {
        return when (searchEngine) {
            "google" -> "Google"
            "bing" -> "Bing"
            "duckduckgo" -> "DuckDuckGo"
            "yandex" -> "Yandex"
            else -> "百度"
        }
    }

    // ---------- 浏览器收藏文件夹与书签持久化 ----------
    data class BookmarkEntry(val title: String, val url: String, val folder: String = "默认收藏")

    fun getBookmarkFolders(): MutableList<String> {
        val raw = prefs.getString("bookmark_folders_json", "[]") ?: "[]"
        val folders = mutableListOf<String>()
        try {
            val arr = org.json.JSONArray(raw)
            for (i in 0 until arr.length()) {
                val f = arr.optString(i).trim()
                if (f.isNotEmpty() && !folders.contains(f)) folders.add(f)
            }
        } catch (_: Exception) {}
        if (!folders.contains("默认收藏")) folders.add(0, "默认收藏")
        // Ensure any folders referenced by existing bookmarks are also present
        getBookmarks().forEach { b ->
            if (b.folder.isNotBlank() && !folders.contains(b.folder)) folders.add(b.folder)
        }
        return folders
    }

    private fun saveBookmarkFolders(folders: List<String>) {
        val clean = folders.map { it.trim() }.filter { it.isNotEmpty() }.distinct().toMutableList()
        if (!clean.contains("默认收藏")) clean.add(0, "默认收藏")
        val arr = org.json.JSONArray()
        clean.forEach { arr.put(it) }
        prefs.edit().putString("bookmark_folders_json", arr.toString()).apply()
    }

    fun createBookmarkFolder(name: String): Boolean {
        val clean = name.trim()
        if (clean.isEmpty()) return false
        val folders = getBookmarkFolders()
        if (folders.contains(clean)) return false
        folders.add(clean)
        saveBookmarkFolders(folders)
        return true
    }

    fun deleteBookmarkFolder(name: String) {
        val clean = name.trim()
        if (clean.isEmpty() || clean == "默认收藏") return
        val folders = getBookmarkFolders().filter { it != clean }
        saveBookmarkFolders(folders)
        val bms = getBookmarks().map {
            if (it.folder == clean) it.copy(folder = "默认收藏") else it
        }
        saveBookmarks(bms)
    }

    fun getBookmarks(): MutableList<BookmarkEntry> {
        val raw = prefs.getString("bookmarks_json", "[]") ?: "[]"
        val list = mutableListOf<BookmarkEntry>()
        try {
            val arr = org.json.JSONArray(raw)
            for (i in 0 until arr.length()) {
                val obj = arr.getJSONObject(i)
                val t = obj.optString("title")
                val u = obj.optString("url")
                val f = obj.optString("folder", "默认收藏").ifBlank { "默认收藏" }
                if (u.startsWith("http")) list.add(BookmarkEntry(t.ifBlank { u }, u, f))
            }
        } catch (_: Exception) {}
        return list
    }

    private fun saveBookmarks(list: List<BookmarkEntry>) {
        val arr = org.json.JSONArray()
        list.forEach { b ->
            arr.put(org.json.JSONObject().apply {
                put("title", b.title)
                put("url", b.url)
                put("folder", b.folder.ifBlank { "默认收藏" })
            })
        }
        prefs.edit().putString("bookmarks_json", arr.toString()).apply()
    }

    fun isBookmarked(url: String): Boolean {
        val clean = url.trim()
        return getBookmarks().any { it.url == clean }
    }

    fun addBookmarkToFolder(title: String, url: String, folder: String) {
        val clean = url.trim()
        if (!clean.startsWith("http")) return
        val targetFolder = folder.trim().ifBlank { "默认收藏" }
        createBookmarkFolder(targetFolder)
        val list = getBookmarks()
        list.removeAll { it.url == clean }
        list.add(0, BookmarkEntry(title.ifBlank { clean }, clean, targetFolder))
        saveBookmarks(list)
    }

    fun toggleBookmark(title: String, url: String, folder: String = "默认收藏"): Boolean {
        val clean = url.trim()
        if (!clean.startsWith("http")) return false
        val list = getBookmarks()
        val idx = list.indexOfFirst { it.url == clean }
        return if (idx >= 0) {
            list.removeAt(idx)
            saveBookmarks(list)
            false
        } else {
            addBookmarkToFolder(title, clean, folder)
            true
        }
    }

    fun removeBookmark(url: String) {
        val list = getBookmarks()
        list.removeAll { it.url == url }
        saveBookmarks(list)
    }

    // ---------- 浏览器访问历史记录持久化 ----------
    data class HistoryEntry(val title: String, val url: String, val timestamp: Long)

    fun getHistory(): MutableList<HistoryEntry> {
        val raw = prefs.getString("browser_history_json", "[]") ?: "[]"
        val list = mutableListOf<HistoryEntry>()
        try {
            val arr = org.json.JSONArray(raw)
            for (i in 0 until arr.length()) {
                val o = arr.getJSONObject(i)
                val u = o.optString("url")
                if (u.startsWith("http")) {
                    list.add(
                        HistoryEntry(
                            title = o.optString("title").ifBlank { u },
                            url = u,
                            timestamp = o.optLong("ts", System.currentTimeMillis())
                        )
                    )
                }
            }
        } catch (_: Exception) {}
        return list
    }

    private fun saveHistory(list: List<HistoryEntry>) {
        val arr = org.json.JSONArray()
        list.take(200).forEach { e ->
            arr.put(org.json.JSONObject().apply {
                put("title", e.title)
                put("url", e.url)
                put("ts", e.timestamp)
            })
        }
        prefs.edit().putString("browser_history_json", arr.toString()).apply()
    }

    fun recordHistory(title: String, url: String) {
        val clean = url.trim()
        if (!clean.startsWith("http")) return
        val list = getHistory()
        // Deduplicate consecutive or existing same URL cleanly so latest visit stays at top
        list.removeAll { it.url == clean }
        list.add(0, HistoryEntry(title.ifBlank { clean }, clean, System.currentTimeMillis()))
        saveHistory(list)
    }

    fun deleteHistoryItem(url: String) {
        val list = getHistory()
        list.removeAll { it.url == url }
        saveHistory(list)
    }

    fun clearHistory() {
        prefs.edit().putString("browser_history_json", "[]").apply()
    }

    // ---------- 浏览器打开标签页与当前页面持久化 ----------
    data class SavedTabState(
        val id: String,
        val currentUrl: String,
        val currentTitle: String,
        val isStartPage: Boolean
    )

    var savedActiveTabIndex: Int
        get() = prefs.getInt("saved_active_tab_index", 0)
        set(v) = prefs.edit().putInt("saved_active_tab_index", v).apply()

    var lanUpdateHost: String
        get() = prefs.getString("lan_update_host", "") ?: ""
        set(v) = prefs.edit().putString("lan_update_host", v.trim()).apply()

    fun exportAllPrefsJson(): org.json.JSONObject {
        val obj = org.json.JSONObject()
        for ((k, v) in prefs.all) {
            when (v) {
                is Boolean, is Int, is Long, is Float, is Double, is String -> obj.put(k, v)
            }
        }
        return obj
    }

    fun importAllPrefsJson(obj: org.json.JSONObject) {
        val editor = prefs.edit()
        val keys = obj.keys()
        while (keys.hasNext()) {
            val k = keys.next()
            val v = obj.opt(k) ?: continue
            when (v) {
                is Boolean -> editor.putBoolean(k, v)
                is Int -> editor.putInt(k, v)
                is Long -> editor.putLong(k, v)
                is Number -> editor.putInt(k, v.toInt())
                is String -> editor.putString(k, v)
            }
        }
        editor.apply()
    }

    fun saveTabsState(tabs: List<SavedTabState>, activeIdx: Int) {
        val arr = org.json.JSONArray()
        tabs.take(30).forEach { t ->
            arr.put(org.json.JSONObject().apply {
                put("id", t.id)
                put("url", t.currentUrl)
                put("title", t.currentTitle)
                put("isStartPage", t.isStartPage)
            })
        }
        prefs.edit()
            .putString("saved_browser_tabs_json", arr.toString())
            .putInt("saved_active_tab_index", activeIdx)
            .apply()
    }

    fun getSavedTabs(): List<SavedTabState> {
        val raw = prefs.getString("saved_browser_tabs_json", "[]") ?: "[]"
        val list = mutableListOf<SavedTabState>()
        try {
            val arr = org.json.JSONArray(raw)
            for (i in 0 until arr.length()) {
                val o = arr.getJSONObject(i)
                val url = o.optString("url", "")
                val isStart = o.optBoolean("isStartPage", !url.startsWith("http"))
                list.add(
                    SavedTabState(
                        id = o.optString("id").ifBlank { java.util.UUID.randomUUID().toString().take(8) },
                        currentUrl = url,
                        currentTitle = o.optString("title", if (isStart) "极简起始页" else url),
                        isStartPage = isStart
                    )
                )
            }
        } catch (_: Exception) {}
        return list
    }

    // ---------- 网站默认配置与下载偏好记忆 (名称与视频位置优先置顶) ----------
    data class SiteConfig(
        val domain: String,
        val downloadType: String = "auto",
        val targetFormat: String = "auto",
        val proxy: String = "",
        val autoFilterAds: Boolean = true,
        val tokenRefresh: Boolean? = null
    )

    data class SitePreference(
        val id: String,
        val domain: String,
        val pageUrl: String,
        val pageKey: String,
        val title: String,
        val videoUrl: String,
        val videoHost: String,
        val videoPathPrefix: String,
        val titleLocator: String = "",
        val videoLocator: String = "",
        val prefMode: String = "prefer",
        val autoFilterAds: Boolean? = null,
        val tokenRefresh: Boolean? = null,
        val targetFormat: String = "",
        val priority: Int = 0,
        val updatedAt: Long = System.currentTimeMillis()
    )

    fun inferLocatorsFromHtml(html: String, targetTitle: String, targetVideoUrl: String): Pair<String, String> {
        var tLoc = ""
        var vLoc = ""
        if (html.isBlank()) return tLoc to vLoc
        val cleanT = targetTitle.trim().trim('"', '\'', '《', '》', '「', '」')
        if (cleanT.length >= 2) {
            val tEsc = Regex.escape(cleanT.take(40))
            val unescHtml = android.text.Html.fromHtml(html, android.text.Html.FROM_HTML_MODE_LEGACY).toString()
            val genericCls = setOf("active", "clearfix", "wrap", "wrapper", "container", "content", "main", "box", "row", "col", "item", "inner", "header", "footer")

            fun selfVerify(candRule: String): Boolean {
                if (candRule.isBlank()) return false
                val (ext, _) = extractByLocatorsFromHtml(html, candRule, "")
                return ext.any { ex -> ex.isNotBlank() && (cleanT == ex || (ex.contains(cleanT) && ex.length <= cleanT.length + 12)) }
            }

            val rankedCands = mutableListOf<Pair<Pair<Int, Int>, String>>()
            Regex("""<(h[1-6]|span|p|li|div)\b[^>]*?\bid=["']([a-zA-Z0-9_-]+)["'][^>]*>(.*?)</\1>""", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL))
                .findAll(html).forEach { m ->
                    val tagL = m.groupValues[1].lowercase()
                    val inner = m.groupValues[3].replace(Regex("<[^>]+>"), " ").replace(Regex("\\s+"), " ").trim()
                    if (inner.contains(cleanT) && inner.length <= maxOf(cleanT.length + 40, 120)) {
                        val pri = (if (tagL.startsWith("h")) 0 else if (tagL != "div") 1 else 2) to inner.length
                        rankedCands.add(pri to "#${m.groupValues[2]}")
                    }
                }
            Regex("""<(h[1-6]|span|p|li|div)\b[^>]*?\bclass=["']([^"']+)["'][^>]*>(.*?)</\1>""", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL))
                .findAll(html).forEach { m ->
                    val tagL = m.groupValues[1].lowercase()
                    val inner = m.groupValues[3].replace(Regex("<[^>]+>"), " ").replace(Regex("\\s+"), " ").trim()
                    if (inner.contains(cleanT) && inner.length <= maxOf(cleanT.length + 40, 120)) {
                        val tokens = m.groupValues[2].split(Regex("\\s+")).filter { it.length >= 2 && it.lowercase() !in genericCls }
                        if (tokens.isNotEmpty()) {
                            val bestC = tokens.find { it.contains("title", true) || it.contains("name", true) } ?: tokens.first()
                            val pri = (if (tagL.startsWith("h")) 0 else if (tagL != "div") 1 else 2) to inner.length
                            rankedCands.add(pri to "$tagL.$bestC")
                        }
                    }
                }
            Regex("""id=["']([a-zA-Z0-9_-]+)["'][^>]*>(?:(?!</(?:div|section)>).){0,600}?<(h[1-6]|li|span|p)[^>]*>(.*?)</\2>""", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL))
                .findAll(html).forEach { m ->
                    val inner = m.groupValues[3].replace(Regex("<[^>]+>"), " ").replace(Regex("\\s+"), " ").trim()
                    if (inner.contains(cleanT) && inner.length <= maxOf(cleanT.length + 40, 120)) {
                        rankedCands.add((3 to inner.length) to "id:${m.groupValues[1]}>${m.groupValues[2].lowercase()}")
                    }
                }
            Regex("""class=["']([^"']+)["'][^>]*>\s*<(li|h[1-6]|span|a|p)[^>]*>(.*?)</\2>""", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL))
                .findAll(html).forEach { m ->
                    val inner = m.groupValues[3].replace(Regex("<[^>]+>"), " ").replace(Regex("\\s+"), " ").trim()
                    if (inner.contains(cleanT) && inner.length <= maxOf(cleanT.length + 40, 120)) {
                        val tokens = m.groupValues[1].split(Regex("\\s+")).filter { it.length >= 2 && it.lowercase() !in genericCls }
                        if (tokens.isNotEmpty()) {
                            val bestC = tokens.find { it.contains("title", true) || it.contains("name", true) } ?: tokens.first()
                            rankedCands.add((4 to inner.length) to "class:$bestC>${m.groupValues[2].lowercase()}")
                        }
                    }
                }
            listOf(
                Regex("""\"(vod_name|video_title|title|name)\"\s*:\s*\"[^\"]*$tEsc""", RegexOption.IGNORE_CASE) to { m: MatchResult -> "json:${m.groupValues[1]}" },
                Regex("""<meta[^>]+(?:property|name)=["']([^"']+)["'][^>]+content=["'][^"']*$tEsc""", RegexOption.IGNORE_CASE) to { m: MatchResult -> "meta:${m.groupValues[1]}" },
                Regex("""<(h[1-6])[^>]*>(?:(?!</\1>).)*?$tEsc.*?</\1>""", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL)) to { m: MatchResult -> "tag:${m.groupValues[1].lowercase()}" }
            ).forEach { (re, fn) ->
                (re.find(html) ?: re.find(unescHtml))?.let { rankedCands.add((5 to cleanT.length) to fn(it)) }
            }
            rankedCands.sortWith(compareBy({ it.first.first }, { it.first.second }))
            for ((_, cand) in rankedCands) {
                if (selfVerify(cand)) {
                    tLoc = cand
                    break
                }
            }
        }
        val cleanV = targetVideoUrl.trim()
        if (cleanV.isNotEmpty()) {
            val vBase = cleanV.substringBefore("?")
            val vTok = vBase.trimEnd('/').substringAfterLast('/')
            val vSearch = if (vTok.length >= 5) vTok else vBase
            val vEsc = Regex.escape(vSearch)
            vLoc = when {
                Regex("""player_aaaa\s*=\s*\{[^}]*$vEsc""", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL)).containsMatchIn(html) -> "script:player_aaaa"
                html.contains("strencode2") && (cleanV.contains(".mp4", true) || cleanV.contains("labtcb", true)) -> "script:strencode2"
                else -> {
                    val jm = Regex("""\"(url|video_url|videoUrl|file|play_url|src)\"\s*:\s*\"[^\"]*$vEsc""", RegexOption.IGNORE_CASE).find(html)
                    when {
                        jm != null -> "json:${jm.groupValues[1]}"
                        Regex("""<(?:video|source)[^>]+(?:src|data-src)=["'][^"']*$vEsc""", RegexOption.IGNORE_CASE).containsMatchIn(html) -> "tag:video_source"
                        else -> {
                            val (_, pre) = extractVideoLocationSig(cleanV)
                            if (pre.isNotEmpty()) "path:$pre" else ""
                        }
                    }
                }
            }
        }
        return tLoc to vLoc
    }

    fun extractByLocatorsFromHtml(html: String, titleLocator: String, videoLocator: String): Pair<List<String>, List<String>> {
        val titles = mutableListOf<String>()
        val streams = mutableListOf<String>()
        if (html.isBlank()) return titles to streams
        val noiseRe = Regex("^(?:首页|登录|注册|播放器|无标题|untitled|index|default|video|loading|请稍候)$", RegexOption.IGNORE_CASE)
        fun cleanTxt(s: String): String {
            return android.text.Html.fromHtml(s, android.text.Html.FROM_HTML_MODE_LEGACY).toString()
                .replace(Regex("\\s+"), " ").trim()
                .replace(Regex("^(?:正在播放|当前播放|在线播放|高清观看|免费观看)\\s*[:：]?\\s*", RegexOption.IGNORE_CASE), "")
                .trim()
        }
        fun matchRule(tl: String, src: String): String {
            val m = when {
                tl.startsWith("id:") && tl.contains(">") -> {
                    val (cid, ctag) = tl.removePrefix("id:").split(">", limit = 2)
                    Regex("""id=["']${Regex.escape(cid)}["'][^>]*>.*?<${Regex.escape(ctag)}[^>]*>(.*?)</${Regex.escape(ctag)}>""", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL)).find(src)
                }
                tl.startsWith("class:") && tl.contains(">") -> {
                    val (ccls, ctag) = tl.removePrefix("class:").split(">", limit = 2)
                    Regex("""class=["'][^"']*\b${Regex.escape(ccls)}\b[^"']*["'][^>]*>.*?<${Regex.escape(ctag)}[^>]*>(.*?)</${Regex.escape(ctag)}>""", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL)).find(src)
                }
                tl.startsWith("json:") -> {
                    val jk = tl.removePrefix("json:")
                    Regex("""\"${Regex.escape(jk)}\"\s*:\s*\"([^"\\]{2,120})\"""").find(src)
                }
                tl.startsWith("meta:") -> {
                    val mk = tl.removePrefix("meta:")
                    Regex("""<meta[^>]+(?:property|name)=["']${Regex.escape(mk)}["'][^>]+content=["']([^"']+)["']""", RegexOption.IGNORE_CASE).find(src)
                        ?: Regex("""<meta[^>]+content=["']([^"']+)["'][^>]+(?:property|name)=["']${Regex.escape(mk)}["']""", RegexOption.IGNORE_CASE).find(src)
                }
                tl.startsWith("tag:") -> {
                    val tk = tl.removePrefix("tag:").trim()
                    Regex("""<${Regex.escape(tk)}\b[^>]*>(.*?)</${Regex.escape(tk)}>""", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL)).find(src)
                }
                Regex("^(h[1-6]|title)$", RegexOption.IGNORE_CASE).matches(tl) -> {
                    Regex("""<${Regex.escape(tl)}\b[^>]*>(.*?)</${Regex.escape(tl)}>""", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL)).find(src)
                }
                Regex("^([a-z][a-z0-9]*)\\.([a-zA-Z0-9_-]+)$").matches(tl) -> {
                    val tname = tl.substringBefore(".")
                    val ccls = tl.substringAfter(".")
                    Regex("""<${Regex.escape(tname)}\b[^>]*?\bclass=["'][^"']*\b${Regex.escape(ccls)}\b[^"']*["'][^>]*>(.*?)</${Regex.escape(tname)}>""", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL)).find(src)
                }
                tl.startsWith(".") && tl.contains(" ") -> {
                    val ccls = tl.removePrefix(".").substringBefore(" ")
                    val ctag = tl.substringAfter(" ").trimStart('>', ' ').substringBefore(" ")
                    Regex("""class=["'][^"']*\b${Regex.escape(ccls)}\b[^"']*["'][^>]*>.*?<${Regex.escape(ctag)}\b[^>]*>(.*?)</${Regex.escape(ctag)}>""", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL)).find(src)
                }
                tl.startsWith("#") && tl.contains(" ") -> {
                    val cid = tl.removePrefix("#").substringBefore(" ")
                    val ctag = tl.substringAfter(" ").trimStart('>', ' ').substringBefore(" ")
                    Regex("""id=["']${Regex.escape(cid)}["'][^>]*>.*?<${Regex.escape(ctag)}\b[^>]*>(.*?)</${Regex.escape(ctag)}>""", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL)).find(src)
                }
                tl.startsWith(".") -> {
                    val ccls = tl.trimStart('.').substringBefore(" ")
                    val hit = Regex("""<([a-z][a-z0-9]*)\b[^>]*?\bclass=["'][^"']*\b${Regex.escape(ccls)}\b[^"']*["'][^>]*>(.*?)</\1>""", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL)).find(src)
                    if (hit != null) return cleanTxt(hit.groupValues[2])
                    null
                }
                tl.startsWith("#") -> {
                    val cid = tl.trimStart('#').substringBefore(" ")
                    val hit = Regex("""<([a-z][a-z0-9]*)\b[^>]*?\bid=["']${Regex.escape(cid)}["'][^>]*>(.*?)</\1>""", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL)).find(src)
                    if (hit != null) return cleanTxt(hit.groupValues[2])
                    null
                }
                else -> null
            }
            return if (m != null) cleanTxt(m.groupValues[1]) else ""
        }
        val tl = titleLocator.trim()
        if (tl.isNotEmpty()) {
            val unesc = android.text.Html.fromHtml(html, android.text.Html.FROM_HTML_MODE_LEGACY).toString()
            val txt = matchRule(tl, html).ifBlank { matchRule(tl, unesc) }
            if (txt.length >= 2 && !noiseRe.matches(txt)) titles.add(txt)
        }
        val vl = videoLocator.trim()
        if (vl.isNotEmpty()) {
            val unesc = html.replace("\\/", "/").replace("\\u002F", "/").replace("\\u002f", "/").replace("\\u0026", "&")
            when {
                vl.startsWith("json:") -> {
                    val jk = vl.removePrefix("json:")
                    Regex("""\"${Regex.escape(jk)}\"\s*:\s*\"(https?://[^\"]+)\"""", RegexOption.IGNORE_CASE).findAll(unesc).forEach { streams.add(it.groupValues[1]) }
                }
                vl == "tag:video_source" -> {
                    Regex("""<(?:video|source)[^>]+(?:src|data-src)=["'](https?://[^"']+)["']""", RegexOption.IGNORE_CASE).findAll(unesc).forEach { streams.add(it.groupValues[1]) }
                }
                vl.startsWith("path:") -> {
                    val pp = vl.removePrefix("path:")
                    Regex("""["'](https?://[^"'<>\s]*${Regex.escape(pp)}[^"'<>\s]+)["']""", RegexOption.IGNORE_CASE).findAll(unesc).forEach { streams.add(it.groupValues[1]) }
                }
            }
        }
        return titles to streams
    }

    fun extractSiteDomain(urlOrDomain: String): String {
        val s = urlOrDomain.trim()
        if (s.isEmpty()) return ""
        if (!s.contains("://") && !s.contains("/")) {
            return s.lowercase().substringBefore(":").removePrefix("www.")
        }
        return try {
            val u = java.net.URL(if (s.contains("://")) s else "https://$s")
            u.host.lowercase().removePrefix("www.")
        } catch (_: Exception) {
            ""
        }
    }

    fun normalizePageKey(url: String): String {
        val s = url.trim()
        if (s.isEmpty()) return ""
        return try {
            val u = java.net.URL(s)
            val host = u.host.lowercase().removePrefix("www.")
            val path = u.path.trimEnd('/')
            val dropKeys = setOf(
                "t", "ts", "timestamp", "_", "rand", "nonce", "c", "spm", "from",
                "ref", "share", "st", "e", "token", "sign", "sig", "expires",
                "expire", "exp", "auth", "auth_key", "key", "fbclid", "gclid"
            )
            val kept = (u.query ?: "").split("&")
                .mapNotNull { kv ->
                    val p = kv.split("=", limit = 2)
                    if (p.size == 2 && p[0].isNotBlank() && p[1].isNotBlank()) {
                        val kl = p[0].lowercase()
                        if (kl !in dropKeys && !kl.startsWith("utm_")) "${p[0]}=${p[1]}" else null
                    } else null
                }
                .sorted()
                .joinToString("&")
            if (kept.isNotEmpty()) "$host$path?$kept" else "$host$path"
        } catch (_: Exception) {
            s.substringBefore("#")
        }
    }

    fun extractVideoLocationSig(videoUrl: String): Pair<String, String> {
        val s = videoUrl.trim()
        if (!s.startsWith("http")) return "" to ""
        return try {
            val u = java.net.URL(s)
            val host = u.host.lowercase()
            val segs = u.path.split("/").filter { it.isNotBlank() }
            val prefix = when {
                segs.size >= 2 -> "/${segs[0]}/${segs[1]}"
                segs.size == 1 -> "/${segs[0]}"
                else -> ""
            }
            host to prefix
        } catch (_: Exception) {
            "" to ""
        }
    }

    fun getAllSiteConfigs(): List<SiteConfig> {
        val raw = prefs.getString("site_configs_json", "{}") ?: "{}"
        val out = mutableListOf<SiteConfig>()
        try {
            val obj = org.json.JSONObject(raw)
            val keys = obj.keys()
            while (keys.hasNext()) {
                val dom = keys.next()
                val c = obj.optJSONObject(dom) ?: continue
                val tokVal = if (c.isNull("tokenRefresh")) null else c.optBoolean("tokenRefresh")
                out.add(
                    SiteConfig(
                        domain = dom,
                        downloadType = c.optString("downloadType", "auto"),
                        targetFormat = c.optString("targetFormat", "auto"),
                        proxy = c.optString("proxy", ""),
                        autoFilterAds = c.optBoolean("autoFilterAds", true),
                        tokenRefresh = tokVal
                    )
                )
            }
        } catch (_: Exception) {}
        return out
    }

    fun getSiteConfig(urlOrDomain: String): SiteConfig? {
        val dom = extractSiteDomain(urlOrDomain)
        if (dom.isEmpty()) return null
        val all = getAllSiteConfigs()
        val exact = all.find { it.domain.equals(dom, true) }
        if (exact != null) return exact
        val parts = dom.split(".")
        if (parts.size >= 2) {
            val root = parts.takeLast(2).joinToString(".")
            return all.find { it.domain.equals(root, true) }
        }
        return null
    }

    fun saveSiteConfig(cfg: SiteConfig) {
        val dom = extractSiteDomain(cfg.domain)
        if (dom.isEmpty()) return
        val raw = prefs.getString("site_configs_json", "{}") ?: "{}"
        val obj = try { org.json.JSONObject(raw) } catch (_: Exception) { org.json.JSONObject() }
        obj.put(dom, org.json.JSONObject().apply {
            put("downloadType", cfg.downloadType)
            put("targetFormat", cfg.targetFormat)
            put("proxy", cfg.proxy)
            put("autoFilterAds", cfg.autoFilterAds)
            if (cfg.tokenRefresh == null) put("tokenRefresh", org.json.JSONObject.NULL)
            else put("tokenRefresh", cfg.tokenRefresh)
        })
        prefs.edit().putString("site_configs_json", obj.toString()).apply()
    }

    fun deleteSiteConfig(domain: String) {
        val dom = extractSiteDomain(domain)
        val raw = prefs.getString("site_configs_json", "{}") ?: "{}"
        val obj = try { org.json.JSONObject(raw) } catch (_: Exception) { return }
        obj.remove(dom)
        prefs.edit().putString("site_configs_json", obj.toString()).apply()
    }

    fun getSitePreferences(urlOrDomain: String = ""): List<SitePreference> {
        val raw = prefs.getString("site_prefs_json", "[]") ?: "[]"
        val list = mutableListOf<SitePreference>()
        try {
            val arr = org.json.JSONArray(raw)
            for (i in 0 until arr.length()) {
                val o = arr.optJSONObject(i) ?: continue
                list.add(
                    SitePreference(
                        id = o.optString("id"),
                        domain = o.optString("domain"),
                        pageUrl = o.optString("pageUrl"),
                        pageKey = o.optString("pageKey"),
                        title = o.optString("title"),
                        videoUrl = o.optString("videoUrl"),
                        videoHost = o.optString("videoHost"),
                        videoPathPrefix = o.optString("videoPathPrefix"),
                        titleLocator = o.optString("titleLocator", ""),
                        videoLocator = o.optString("videoLocator", ""),
                        prefMode = o.optString("prefMode", "prefer").ifBlank { "prefer" },
                        autoFilterAds = if (!o.has("autoFilterAds") || o.isNull("autoFilterAds")) null else o.optBoolean("autoFilterAds"),
                        tokenRefresh = if (!o.has("tokenRefresh") || o.isNull("tokenRefresh")) null else o.optBoolean("tokenRefresh"),
                        targetFormat = o.optString("targetFormat", ""),
                        priority = o.optInt("priority", 0),
                        updatedAt = o.optLong("updatedAt", 0L)
                    )
                )
            }
        } catch (_: Exception) {}
        val sortedAll = list.sortedWith(compareByDescending<SitePreference> { it.priority }.thenByDescending { it.updatedAt })
        if (urlOrDomain.isBlank()) return sortedAll
        val dom = extractSiteDomain(urlOrDomain)
        val parts = dom.split(".")
        val root = if (parts.size >= 2) parts.takeLast(2).joinToString(".") else dom
        return sortedAll.filter {
            it.domain.equals(dom, true) || it.domain.equals(root, true) || dom.endsWith(".${it.domain.lowercase()}")
        }
    }

    fun recordSitePreference(
        pageUrl: String,
        title: String,
        videoUrl: String = "",
        targetFormat: String = "",
        titleLocator: String = "",
        videoLocator: String = "",
        htmlText: String = "",
        prefMode: String = "prefer",
        autoFilterAds: Boolean? = null,
        tokenRefresh: Boolean? = null,
        prefId: String = "",
        priority: Int? = null
    ): SitePreference? {
        val dom = extractSiteDomain(pageUrl)
        if (dom.isEmpty()) return null
        val list = getSitePreferences().toMutableList()
        val pKey = normalizePageKey(pageUrl)
        val (vHost, vPrefix) = extractVideoLocationSig(videoUrl)
        var finalTLoc = titleLocator.trim()
        var finalVLoc = videoLocator.trim()
        if (htmlText.isNotBlank() && (finalTLoc.isEmpty() || finalVLoc.isEmpty())) {
            val (itLoc, ivLoc) = inferLocatorsFromHtml(htmlText, title, videoUrl)
            if (finalTLoc.isEmpty()) finalTLoc = itLoc
            if (finalVLoc.isEmpty()) finalVLoc = ivLoc
        }
        val modeVal = if (prefMode.equals("exclude", true)) "exclude" else "prefer"
        val entry = SitePreference(
            id = prefId.ifBlank { java.util.UUID.randomUUID().toString().take(8) },
            domain = dom,
            pageUrl = pageUrl.trim(),
            pageKey = pKey,
            title = title.trim(),
            videoUrl = videoUrl.trim(),
            videoHost = vHost,
            videoPathPrefix = vPrefix,
            titleLocator = finalTLoc,
            videoLocator = finalVLoc,
            prefMode = modeVal,
            autoFilterAds = autoFilterAds,
            tokenRefresh = tokenRefresh,
            targetFormat = targetFormat.trim().lowercase(),
            priority = priority ?: 0,
            updatedAt = System.currentTimeMillis()
        )
        val idx = if (prefId.isNotBlank()) {
            list.indexOfFirst { it.id == prefId }
        } else {
            list.indexOfFirst {
                it.prefMode == modeVal && (
                    (pKey.isNotEmpty() && it.pageKey == pKey) ||
                        (title.isNotBlank() && it.domain == dom && it.title == title.trim())
                    )
            }
        }
        if (idx >= 0) {
            val prev = list[idx]
            list[idx] = entry.copy(
                id = prev.id,
                priority = priority ?: prev.priority,
                titleLocator = entry.titleLocator.ifBlank { prev.titleLocator },
                videoLocator = entry.videoLocator.ifBlank { prev.videoLocator }
            )
        } else list.add(0, entry)
        saveSitePrefsList(list)
        return entry
    }

    private fun saveSitePrefsList(list: List<SitePreference>) {
        val arr = org.json.JSONArray()
        list.take(200).forEach { p ->
            arr.put(org.json.JSONObject().apply {
                put("id", p.id)
                put("domain", p.domain)
                put("pageUrl", p.pageUrl)
                put("pageKey", p.pageKey)
                put("title", p.title)
                put("videoUrl", p.videoUrl)
                put("videoHost", p.videoHost)
                put("videoPathPrefix", p.videoPathPrefix)
                put("titleLocator", p.titleLocator)
                put("videoLocator", p.videoLocator)
                put("prefMode", p.prefMode)
                if (p.autoFilterAds == null) put("autoFilterAds", org.json.JSONObject.NULL) else put("autoFilterAds", p.autoFilterAds)
                if (p.tokenRefresh == null) put("tokenRefresh", org.json.JSONObject.NULL) else put("tokenRefresh", p.tokenRefresh)
                put("targetFormat", p.targetFormat)
                put("priority", p.priority)
                put("updatedAt", p.updatedAt)
            })
        }
        prefs.edit().putString("site_prefs_json", arr.toString()).apply()
    }

    fun setSitePreferencePriority(prefId: String, priority: Int) {
        val list = getSitePreferences().map {
            if (it.id == prefId) it.copy(priority = priority, updatedAt = System.currentTimeMillis()) else it
        }
        saveSitePrefsList(list)
    }

    fun deleteSitePreference(prefId: String) {
        saveSitePrefsList(getSitePreferences().filter { it.id != prefId })
    }

    fun isExcludedBySitePreferences(siteUrl: String, streamUrl: String, title: String = ""): Boolean {
        val prefsList = getSitePreferences(siteUrl)
        if (prefsList.isEmpty()) return false
        val lowStream = streamUrl.lowercase()
        val cleanStream = lowStream.substringBefore("?")
        val (sHost, sPrefix) = extractVideoLocationSig(streamUrl)
        val lowTitle = title.trim().lowercase()
        for (p in prefsList) {
            if (p.prefMode != "exclude") continue
            val pv = p.videoUrl.trim().lowercase()
            if (pv.isNotEmpty()) {
                val pvBase = pv.substringBefore("?")
                if (cleanStream == pvBase || (pvBase.length >= 12 && lowStream.contains(pvBase))) return true
            }
            if (p.videoLocator.startsWith("path:", true) && lowStream.contains(p.videoLocator.substring(5).lowercase())) {
                return true
            }
            if (p.videoHost.isNotEmpty() && sHost == p.videoHost) {
                if (p.videoPathPrefix.isEmpty() || sPrefix.startsWith(p.videoPathPrefix)) return true
            } else if (p.videoPathPrefix.length >= 4 && lowStream.contains(p.videoPathPrefix.lowercase())) {
                return true
            }
            val pt = p.title.trim().lowercase()
            if (pt.length >= 2 && lowTitle.isNotEmpty() && lowTitle.contains(pt)) return true
        }
        return false
    }

    fun scoreStreamWithSitePreferences(siteUrl: String, streamUrl: String, title: String = ""): Int {
        if (isExcludedBySitePreferences(siteUrl, streamUrl, title)) return -10000
        val prefsList = getSitePreferences(siteUrl).filter { it.prefMode != "exclude" }
        if (prefsList.isEmpty()) return 0
        val pKey = normalizePageKey(siteUrl)
        val (sHost, sPrefix) = extractVideoLocationSig(streamUrl)
        var best = 0
        prefsList.forEachIndexed { idx, p ->
            val recency = (20 - idx).coerceAtLeast(0)
            val prioBonus = p.priority.coerceIn(0, 500) * 5
            var sc = 0
            if (pKey.isNotEmpty() && p.pageKey == pKey) sc += 100
            if (p.videoUrl.isNotEmpty() && streamUrl.substringBefore("?") == p.videoUrl.substringBefore("?")) {
                sc += 200
            } else if (sHost.isNotEmpty() && p.videoHost.isNotEmpty()) {
                val pStem = p.videoHost.substringBefore(".").replace(Regex("\\d+"), "")
                val sStem = sHost.substringBefore(".").replace(Regex("\\d+"), "")
                if (sHost == p.videoHost) sc += 60
                else if (pStem.isNotEmpty() && pStem == sStem) sc += 45
            }
            if (sPrefix.isNotEmpty() && p.videoPathPrefix.isNotEmpty()) {
                val pPre = p.videoPathPrefix.trimStart('/').substringBefore('/')
                if (sPrefix.startsWith(p.videoPathPrefix) || (pPre.isNotEmpty() && streamUrl.contains("/$pPre/"))) {
                    sc += 50
                }
            }
            if (title.isNotBlank() && p.title.isNotBlank() && (title.trim() == p.title || title.contains(p.title))) {
                sc += 40
            }
            if (sc > 0) best = maxOf(best, sc + recency + prioBonus)
        }
        return best
    }
}
