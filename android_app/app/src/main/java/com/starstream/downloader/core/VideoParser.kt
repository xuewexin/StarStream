package com.starstream.downloader.core

import android.content.Context
import android.util.Base64
import android.webkit.CookieManager
import kotlinx.coroutines.*
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.net.URL
import java.net.URLDecoder
import java.util.UUID

/**
 * 星流安卓全网解析与同系列/合集提取引擎 (完整移植并增强 PC 端 video_parser.py)
 * 修复要点：
 * 1. 自动维护并合并会话 Cookie（含 WebView 登录 Cookie 与 B站 buvid3 SPI 凭证），彻底解决 HTTP 412 / -352 风控解析失败
 * 2. B站支持 window.__INITIAL_STATE__ / window.__playinfo__ HTML 内嵌直提兜底 + av号/b23短链/移动端链接归一化 + 音频单曲/歌单
 * 3. 支持直链、抖音/TikTok、快手、小红书、MacCMS player_aaaa、ev加密、StreamitVideoPlyr、通用 HTML5 与转义 M3U8/MP4
 */
object VideoParser {

    private const val UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    private const val MOBILE_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"

    val IMAGE_EXTS = setOf("jpg", "jpeg", "jfif", "png", "apng", "webp", "gif", "bmp", "avif", "heic", "heif", "jxl", "svg", "ico", "tif", "tiff")
    val VIDEO_EXTS = setOf("mp4", "flv", "webm", "mkv", "ts", "mov", "avi", "m4v", "3gp")
    val AUDIO_EXTS = setOf("mp3", "m4a", "aac", "wav", "flac", "ogg", "opus", "wma")
    val FILE_EXTS = setOf(
        "pdf", "zip", "rar", "7z", "tar", "gz", "bz2", "xz", "iso",
        "apk", "exe", "msi", "dmg", "deb", "rpm", "pkg",
        "doc", "docx", "xls", "xlsx", "ppt", "pptx",
        "txt", "md", "csv", "json", "xml", "yaml", "yml", "toml", "sql", "log",
        "epub", "srt", "ass", "vtt", "lrc",
        "ttf", "otf", "woff", "woff2",
        "psd", "ai", "sketch", "fig", "glb", "gltf", "obj", "stl"
    )
    val ALL_RESOURCE_EXTS: Set<String> = IMAGE_EXTS + VIDEO_EXTS + AUDIO_EXTS + FILE_EXTS

    val CONTENT_TYPE_EXT_MAP = mapOf(
        "image/jpeg" to "jpg",
        "image/jpg" to "jpg",
        "image/png" to "png",
        "image/apng" to "apng",
        "image/webp" to "webp",
        "image/gif" to "gif",
        "image/bmp" to "bmp",
        "image/avif" to "avif",
        "image/heic" to "heic",
        "image/heif" to "heif",
        "image/jxl" to "jxl",
        "image/svg+xml" to "svg",
        "image/x-icon" to "ico",
        "image/vnd.microsoft.icon" to "ico",
        "image/tiff" to "tiff",
        "video/mp4" to "mp4",
        "video/webm" to "webm",
        "video/x-flv" to "flv",
        "video/quicktime" to "mov",
        "video/mp2t" to "ts",
        "video/x-matroska" to "mkv",
        "audio/mpeg" to "mp3",
        "audio/mp3" to "mp3",
        "audio/mp4" to "m4a",
        "audio/x-m4a" to "m4a",
        "audio/aac" to "aac",
        "audio/flac" to "flac",
        "audio/wav" to "wav",
        "audio/x-wav" to "wav",
        "audio/ogg" to "ogg",
        "audio/opus" to "opus",
        "application/pdf" to "pdf",
        "application/zip" to "zip",
        "application/x-zip-compressed" to "zip",
        "application/x-rar-compressed" to "rar",
        "application/vnd.rar" to "rar",
        "application/x-7z-compressed" to "7z",
        "application/x-tar" to "tar",
        "application/gzip" to "gz",
        "application/x-bzip2" to "bz2",
        "application/x-xz" to "xz",
        "application/epub+zip" to "epub",
        "application/vnd.android.package-archive" to "apk",
        "application/msword" to "doc",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document" to "docx",
        "application/vnd.ms-excel" to "xls",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" to "xlsx",
        "application/vnd.ms-powerpoint" to "ppt",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation" to "pptx",
        "application/json" to "json",
        "application/xml" to "xml",
        "text/xml" to "xml",
        "text/csv" to "csv",
        "text/plain" to "txt",
        "text/markdown" to "md",
        "text/vtt" to "vtt",
        "application/x-subrip" to "srt",
        "font/ttf" to "ttf",
        "font/otf" to "otf",
        "font/woff" to "woff",
        "font/woff2" to "woff2",
        "model/gltf-binary" to "glb",
        "model/gltf+json" to "gltf"
    )

    fun inferUrlExtension(url: String, contentType: String = "", defaultExt: String = ""): String {
        val cleanCt = contentType.substringBefore(";").trim().lowercase()
        CONTENT_TYPE_EXT_MAP[cleanCt]?.let { return it }
        try {
            val u = URL(url)
            val pathExt = u.path.substringAfterLast('/', "").substringAfterLast('.', "").lowercase()
            if (pathExt in ALL_RESOURCE_EXTS) return pathExt
            val query = u.query ?: ""
            for (qk in listOf("format", "fm", "fmt", "ext", "wx_fmt", "tp")) {
                val m = Regex("(?:^|&)$qk=([a-z0-9]{2,6})", RegexOption.IGNORE_CASE).find(query)
                val qv = m?.groupValues?.get(1)?.lowercase() ?: ""
                if (qv in ALL_RESOURCE_EXTS) return qv
            }
            val lowUrl = url.lowercase()
            val lowPath = u.path.lowercase()
            val mTpl = Regex("[~!](?:[^/?#]*?[.:_-])(gif|apng|webp|avif|png|jpe?g|heic|heif|bmp|jxl)(?=$|[/?#!&])").find(lowUrl)
            if (mTpl != null) {
                val tExt = mTpl.groupValues[1].replace("jpeg", "jpg")
                if (tExt in IMAGE_EXTS) return tExt
            }
            if (lowPath.endsWith(".image") || lowUrl.contains("douyinpic.com") || lowUrl.contains("byteimg.com") || lowUrl.contains("sns-webpic")) {
                if (cleanCt.startsWith("image/")) return cleanCt.substringAfter("/").substringBefore("+")
                return if (lowPath.endsWith(".image")) "jpg" else defaultExt.ifBlank { "jpg" }
            }
        } catch (_: Exception) {}
        if (cleanCt.startsWith("image/")) return cleanCt.substringAfter("/").substringBefore("+")
        if (cleanCt.startsWith("audio/")) return "m4a"
        if (cleanCt.startsWith("video/")) return "mp4"
        return defaultExt
    }

    data class DirectClassify(val mediaType: String, val ext: String, val resolutionLabel: String, val baseTitle: String)

    fun classifyDirectResource(url: String, contentType: String = "", contentDisposition: String = ""): DirectClassify? {
        val lowerUrl = url.trim().lowercase()
        val lowerPath = lowerUrl.substringBefore("?").substringBefore("#")
        val cleanCt = contentType.substringBefore(";").trim().lowercase()

        var fname = ""
        if (contentDisposition.isNotBlank()) {
            val mCd = Regex("filename\\*?=(?:UTF-8'')?[\"']?([^\"';\\r\\n]+)", RegexOption.IGNORE_CASE).find(contentDisposition)
            if (mCd != null) {
                fname = try { URLDecoder.decode(mCd.groupValues[1], "UTF-8").trim() } catch (_: Exception) { mCd.groupValues[1].trim() }
            }
        }

        var ext = inferUrlExtension(url, cleanCt)
        if (fname.contains('.')) {
            val cdExt = fname.substringAfterLast('.').lowercase()
            if (cdExt in ALL_RESOURCE_EXTS) ext = cdExt
        }

        val rawName = fname.ifBlank { lowerPath.substringAfterLast('/') }
        val baseTitle = try {
            URLDecoder.decode(rawName.substringBeforeLast('.'), "UTF-8").trim()
        } catch (_: Exception) {
            rawName.substringBeforeLast('.').trim()
        }

        if (lowerPath.contains(".m3u8") || lowerPath.contains(".mpd") || cleanCt in setOf("application/vnd.apple.mpegurl", "application/x-mpegurl", "application/dash+xml")) {
            return DirectClassify("m3u8", "mp4", "自适应", baseTitle.ifBlank { "流媒体视频" })
        }
        if (ext in VIDEO_EXTS || cleanCt.startsWith("video/")) {
            return DirectClassify("video", ext.ifBlank { "mp4" }, "原画", baseTitle.ifBlank { "直链视频" })
        }
        if (ext in AUDIO_EXTS || cleanCt.startsWith("audio/")) {
            return DirectClassify("audio", ext.ifBlank { "m4a" }, "无损/高音质", baseTitle.ifBlank { "直链音频" })
        }
        val looksCdnImg = cleanCt.isEmpty() && lowerPath.endsWith(".image") &&
            (lowerUrl.contains("douyinpic.com") || lowerUrl.contains("sns-webpic") || lowerUrl.contains("xhscdn.com/spectrum") || lowerUrl.contains("~tplv-"))
        if (ext in IMAGE_EXTS || cleanCt.startsWith("image/") || looksCdnImg) {
            val imgExt = if (ext in IMAGE_EXTS) ext else "jpg"
            val label = if (imgExt in setOf("gif", "apng")) "动图 (${imgExt.uppercase()})" else "原图 (${imgExt.uppercase()})"
            return DirectClassify("image", imgExt, label, baseTitle.ifBlank { if (imgExt in setOf("gif", "apng")) "直链动图" else "直链图片" })
        }
        if (ext in FILE_EXTS) {
            return DirectClassify("file", ext, "文件 (${ext.uppercase()})", baseTitle.ifBlank { "直链文件" })
        }
        if (cleanCt.isNotBlank() && !cleanCt.contains("html") && !cleanCt.contains("xhtml") && !cleanCt.contains("javascript") && !cleanCt.contains("css")) {
            if (listOf("application/", "font/", "text/plain", "text/csv", "text/markdown", "model/").any { cleanCt.startsWith(it) }) {
                val fExt = ext.ifBlank { "bin" }
                return DirectClassify("file", fExt, "文件 (${fExt.uppercase()})", baseTitle.ifBlank { "直链文件" })
            }
        }
        return null
    }

    private fun mergeCookieStrings(vararg cookieStrings: String?): String {
        val jar = linkedMapOf<String, String>()
        for (raw in cookieStrings) {
            if (raw.isNullOrBlank()) continue
            raw.split(";").forEach { part ->
                val idx = part.indexOf('=')
                if (idx > 0) {
                    val k = part.substring(0, idx).trim()
                    val v = part.substring(idx + 1).trim()
                    if (k.isNotEmpty() && v.isNotEmpty()) jar[k] = v
                }
            }
        }
        return jar.entries.joinToString("; ") { "${it.key}=${it.value}" }
    }

    private fun readWebViewCookie(url: String): String {
        return try {
            CookieManager.getInstance().getCookie(url) ?: ""
        } catch (_: Throwable) {
            ""
        }
    }

    private data class HttpFetchResult(
        val code: Int,
        val finalUrl: String,
        val body: String,
        val mergedCookies: String,
        val contentType: String = "",
        val contentDisposition: String = ""
    )

    private fun httpGetWithCookies(
        url: String,
        headers: MutableMap<String, String>,
        extraHeaders: Map<String, String> = emptyMap()
    ): HttpFetchResult {
        val client = HttpClientProvider.getClient()
        var currentUrl = url
        var cookieStr = mergeCookieStrings(
            headers["Cookie"],
            readWebViewCookie(url),
            if (url.contains("91porn", true)) "language=cn_CN" else null
        )

        // 最多手动跟踪 5 跳重定向并收集每跳 Set-Cookie（规避无状态请求丢 Cookie 导致 412）
        for (hop in 0..5) {
            val reqCookie = mergeCookieStrings(cookieStr, readWebViewCookie(currentUrl))
            val builder = Request.Builder()
                .url(currentUrl)
                .header("User-Agent", headers["User-Agent"] ?: UA)
                .header("Accept", "text/html,application/xhtml+xml,application/xml;q=0.9,application/json,*/*;q=0.8")
                .header("Accept-Language", "zh-CN,zh;q=0.9,en;q=0.8")
            extraHeaders.forEach { (k, v) -> if (v.isNotBlank() && !k.equals("Cookie", true)) builder.header(k, v) }
            headers.forEach { (k, v) -> if (v.isNotBlank() && !k.equals("Cookie", true) && !k.equals("User-Agent", true)) builder.header(k, v) }
            if (reqCookie.isNotBlank()) builder.header("Cookie", reqCookie)

            var nextRedirectUrl: String? = null
            var result: HttpFetchResult? = null
            client.newBuilder().followRedirects(false).followSslRedirects(false).build()
                .newCall(builder.build()).execute().use { resp ->
                    val setCookies = resp.headers("Set-Cookie")
                        .mapNotNull { it.substringBefore(";").takeIf { kv -> kv.contains("=") } }
                        .joinToString("; ")
                    cookieStr = mergeCookieStrings(cookieStr, setCookies)
                    if (cookieStr.isNotBlank()) headers["Cookie"] = cookieStr

                    val loc = resp.header("Location")
                    if (resp.code in 300..399 && !loc.isNullOrBlank()) {
                        nextRedirectUrl = URL(URL(currentUrl), loc).toString()
                    } else {
                        val ct = resp.header("Content-Type") ?: ""
                        val cd = resp.header("Content-Disposition") ?: ""
                        val lowCt = ct.lowercase()
                        val isBinaryDirect = lowCt.startsWith("image/") || lowCt.startsWith("video/") ||
                            lowCt.startsWith("audio/") || lowCt.contains("pdf") || lowCt.contains("zip") ||
                            lowCt.contains("octet-stream") || lowCt.contains("package-archive")
                        val body = if (isBinaryDirect) "" else (resp.body?.string() ?: "")
                        result = HttpFetchResult(resp.code, currentUrl, body, cookieStr, ct, cd)
                    }
                }
            if (result != null) return result!!
            if (nextRedirectUrl != null) {
                currentUrl = nextRedirectUrl!!
            } else {
                break
            }
        }
        return HttpFetchResult(0, currentUrl, "", cookieStr)
    }

    private fun ensureBiliSessionCookies(biliHeaders: MutableMap<String, String>) {
        val cur = biliHeaders["Cookie"] ?: ""
        if (cur.contains("buvid3=")) return
        // 通过 B站官方指纹 SPI 接口或首页种入 buvid3/buvid4 防止 412
        try {
            val res = httpGetWithCookies("https://api.bilibili.com/x/frontend/finger/spi", biliHeaders)
            val data = JSONObject(res.body).optJSONObject("data")
            val b3 = data?.optString("b_3", "") ?: ""
            val b4 = data?.optString("b_4", "") ?: ""
            if (b3.isNotBlank()) {
                biliHeaders["Cookie"] = mergeCookieStrings(biliHeaders["Cookie"], "buvid3=$b3; buvid4=$b4; b_nut=${System.currentTimeMillis() / 1000}")
                return
            }
        } catch (_: Exception) {}
        try {
            httpGetWithCookies("https://www.bilibili.com/", biliHeaders)
        } catch (_: Exception) {}
    }

    fun parseVideoUrl(rawInput: String, extraHeaders: Map<String, String> = emptyMap()): ParseResult {
        val trimmed = rawInput.trim()
        val mUrl = Regex("https?://[^\\s<>\"'\\]\\）】]+").find(trimmed)
        val targetUrl = mUrl?.value ?: trimmed
        if (!targetUrl.startsWith("http")) {
            return ParseResult(false, error = "未检测到有效的 http/https 链接")
        }

        classifyDirectResource(targetUrl)?.let { hit ->
            val hdrs = extraHeaders.toMutableMap()
            if (hit.mediaType in setOf("image", "file") && !hdrs.containsKey("Referer")) {
                hdrs["Referer"] = targetUrl
            }
            return ParseResult(
                success = true,
                title = hit.baseTitle,
                url = targetUrl,
                mediaType = hit.mediaType,
                resolution = hit.resolutionLabel,
                coverUrl = if (hit.mediaType == "image") targetUrl else "",
                format = hit.ext,
                headers = hdrs
            )
        }

        val host = try { URL(targetUrl).host.lowercase() } catch (_: Exception) { "" }
        val rawRes = when {
            host.contains("bilibili.com") || host.contains("b23.tv") || host.contains("bili2233.cn") -> parseBilibili(targetUrl, extraHeaders)
            host.contains("douyin.com") || host.contains("iesdouyin.com") -> parseDouyin(targetUrl)
            host.contains("youtube.com") || host.contains("youtu.be") || host.contains("youtube-nocookie.com") -> parseYouTube(targetUrl, extraHeaders)
            host.contains("tiktok.com") || host.contains("tiktokv.com") || host.contains("musical.ly") -> parseTikTok(targetUrl)
            host.contains("kuaishou.com") || host.contains("chenzhongtech.com") -> parseKuaishou(targetUrl, extraHeaders)
            host.contains("xiaohongshu.com") || host.contains("xhslink.com") -> parseXiaohongshu(targetUrl, extraHeaders)
            else -> parseGenericWeb(targetUrl, extraHeaders)
        }
        return applySitePreferencesToResult(targetUrl, rawRes)
    }

    private fun applySitePreferencesToResult(targetUrl: String, res: ParseResult): ParseResult {
        val prefs = AppConfig.getSitePreferences(targetUrl).filter { it.prefMode != "exclude" }
        val siteCfg = AppConfig.getSiteConfig(targetUrl)
        var out = res
        if (siteCfg != null && siteCfg.targetFormat.isNotBlank() && siteCfg.targetFormat != "auto" && out.format.isBlank()) {
            out = out.copy(format = siteCfg.targetFormat)
        }
        if (prefs.isEmpty()) return out
        val pageKey = AppConfig.normalizePageKey(targetUrl)
        val exact = prefs.find { pageKey.isNotEmpty() && it.pageKey == pageKey }
        if (exact != null) {
            val newCands = buildList {
                if (exact.title.isNotBlank()) add(exact.title)
                if (out.title.isNotBlank() && !contains(out.title)) add(out.title)
                out.titleCandidates.forEach { if (it.isNotBlank() && !contains(it)) add(it) }
            }
            val newTitle = exact.title.ifBlank { out.title }
            val newUrl = exact.videoUrl.ifBlank { out.url }
            val newMediaType = if (newUrl.isNotBlank()) {
                if (newUrl.contains(".m3u8", true)) "m3u8" else if (out.mediaType.isNotBlank()) out.mediaType else "video"
            } else out.mediaType
            val newFmt = exact.targetFormat.ifBlank { out.format }
            out = out.copy(
                success = out.success || newUrl.isNotBlank(),
                title = newTitle,
                url = newUrl,
                mediaType = newMediaType,
                titleCandidates = newCands.take(12),
                format = newFmt,
                error = if (newUrl.isNotBlank()) "" else out.error
            )
        }
        return out
    }

    private val biliWbiMixinTab = intArrayOf(
        46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35, 27, 43, 5, 49,
        33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13, 37, 48, 7, 16, 24, 55, 40,
        61, 26, 17, 0, 1, 60, 51, 30, 4, 22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11,
        36, 20, 34, 44, 52
    )

    @Volatile
    private var cachedBiliMixinKey: String = ""
    @Volatile
    private var cachedBiliMixinTs: Long = 0L

    private fun getBiliWbiMixinKey(headers: MutableMap<String, String>): String {
        val now = System.currentTimeMillis()
        if (cachedBiliMixinKey.isNotEmpty() && now - cachedBiliMixinTs < 600_000L) {
            return cachedBiliMixinKey
        }
        try {
            val res = httpGetWithCookies("https://api.bilibili.com/x/web-interface/nav", headers)
            if (res.code == 200 && res.body.trimStart().startsWith("{")) {
                val wbiImg = JSONObject(res.body).optJSONObject("data")?.optJSONObject("wbi_img")
                val imgUrl = wbiImg?.optString("img_url", "").orEmpty()
                val subUrl = wbiImg?.optString("sub_url", "").orEmpty()
                if (imgUrl.isNotEmpty() && subUrl.isNotEmpty()) {
                    val imgKey = imgUrl.substringAfterLast("/").substringBefore(".")
                    val subKey = subUrl.substringAfterLast("/").substringBefore(".")
                    val raw = imgKey + subKey
                    if (raw.length >= 64) {
                        val sb = StringBuilder(32)
                        for (i in 0 until 32) sb.append(raw[biliWbiMixinTab[i]])
                        cachedBiliMixinKey = sb.toString()
                        cachedBiliMixinTs = now
                        return cachedBiliMixinKey
                    }
                }
            }
        } catch (_: Exception) {}
        return cachedBiliMixinKey
    }

    private fun signBiliWbiQuery(params: Map<String, String>, mixinKey: String): String {
        val signed = java.util.TreeMap<String, String>()
        for ((k, v) in params) {
            signed[k] = v.replace(Regex("[!'()*]"), "")
        }
        signed["wts"] = (System.currentTimeMillis() / 1000L).toString()
        val query = signed.entries.joinToString("&") { (k, v) ->
            "${java.net.URLEncoder.encode(k, "UTF-8").replace("+", "%20")}=${java.net.URLEncoder.encode(v, "UTF-8").replace("+", "%20")}"
        }
        val md5 = java.security.MessageDigest.getInstance("MD5")
            .digest((query + mixinKey).toByteArray(Charsets.UTF_8))
            .joinToString("") { "%02x".format(it) }
        return "$query&w_rid=$md5"
    }

    private fun parseBilibili(url: String, extraHeaders: Map<String, String>): ParseResult {
        return try {
            // B站解析统一使用桌面端 UA（保留 WebView/传入 Cookie），防止 www.bilibili.com 被跳回无 __playinfo__ 的 m.bilibili.com
            val biliHeaders = mutableMapOf(
                "User-Agent" to UA,
                "Referer" to "https://www.bilibili.com/"
            )
            val initCookie = mergeCookieStrings(
                extraHeaders["Cookie"],
                readWebViewCookie("https://www.bilibili.com"),
                readWebViewCookie("https://m.bilibili.com"),
                readWebViewCookie(url)
            )
            if (initCookie.isNotBlank()) biliHeaders["Cookie"] = initCookie
            ensureBiliSessionCookies(biliHeaders)

            // 将移动端 m.bilibili.com 规范化为桌面域名，同时跟进 b23.tv / bili2233.cn 短链并保留 Cookie
            val reqUrl = url.replace(Regex("://m\\.bilibili\\.com/", RegexOption.IGNORE_CASE), "://www.bilibili.com/")
            val pageRes = httpGetWithCookies(reqUrl, biliHeaders)
            var finalUrl = pageRes.finalUrl.replace(Regex("://m\\.bilibili\\.com/", RegexOption.IGNORE_CASE), "://www.bilibili.com/")
            var pageHtml = pageRes.body
            if (finalUrl != pageRes.finalUrl) {
                val desktopRes = httpGetWithCookies(finalUrl, biliHeaders)
                finalUrl = desktopRes.finalUrl
                if (desktopRes.body.isNotBlank()) pageHtml = desktopRes.body
            }

            if (finalUrl.contains("/bangumi/play/")) {
                parseBiliBangumi(finalUrl, biliHeaders)?.let { return it }
            }
            if (finalUrl.contains("/audio/")) {
                parseBiliAudio(finalUrl, biliHeaders)?.let { return it }
            }

            // 支持 BV 号或 av 号（含 URL 路径、查询参数与 HTML canonical 兜底）
            var bvid = Regex("(BV[a-zA-Z0-9]+)").find(finalUrl)?.groupValues?.get(1)
                ?: Regex("[?&]bvid=(BV[a-zA-Z0-9]+)").find(finalUrl)?.groupValues?.get(1)
                ?: if (pageHtml.isNotBlank()) Regex("https?://www\\.bilibili\\.com/video/(BV[a-zA-Z0-9]+)").find(pageHtml)?.groupValues?.get(1) ?: "" else ""
            val aidVal = Regex("/video/av(\\d+)", RegexOption.IGNORE_CASE).find(finalUrl)?.groupValues?.get(1)?.toLongOrNull()
                ?: Regex("[?&]aid=(\\d+)").find(finalUrl)?.groupValues?.get(1)?.toLongOrNull()
                ?: if (bvid.isBlank() && pageHtml.isNotBlank()) Regex("\"aid\"\\s*:\\s*(\\d{3,})").find(pageHtml)?.groupValues?.get(1)?.toLongOrNull() else null
            if (bvid.isBlank() && aidVal == null) {
                extractBiliOpusOrArticle(finalUrl, pageHtml, biliHeaders)?.let { return it }
                return parseGenericWeb(finalUrl, biliHeaders)
            }

            val pMatch = Regex("[?&]p=(\\d+)").find(finalUrl)
            val targetP = (pMatch?.groupValues?.get(1)?.toIntOrNull() ?: 1).coerceAtLeast(1)

            // 1. 尝试调用官方 view API（带上已收集的 buvid3/登录 Cookie）
            var vData: JSONObject? = null
            var apiErrorMsg = ""
            val viewApi = if (bvid.isNotBlank()) {
                "https://api.bilibili.com/x/web-interface/view?bvid=$bvid"
            } else {
                "https://api.bilibili.com/x/web-interface/view?aid=$aidVal"
            }
            try {
                val viewRes = httpGetWithCookies(viewApi, biliHeaders)
                if (viewRes.body.trimStart().startsWith("{")) {
                    val viewJson = JSONObject(viewRes.body)
                    if (viewJson.optInt("code") == 0) {
                        vData = viewJson.optJSONObject("data")
                        if (bvid.isBlank() && vData != null) bvid = vData.optString("bvid", "")
                    } else {
                        apiErrorMsg = viewJson.optString("message")
                    }
                }
            } catch (_: Exception) {}

            // 2. HTML 内嵌 window.__INITIAL_STATE__ 兜底（当 API 412/限流时直接从网页源码取）
            if (vData == null && pageHtml.contains("videoData")) {
                extractJsonVar(pageHtml, "window.__INITIAL_STATE__")?.optJSONObject("videoData")?.let {
                    vData = it
                    if (bvid.isBlank()) bvid = it.optString("bvid", "")
                }
            }

            var title = vData?.optString("title", "")?.ifBlank { "bilibili_$bvid" }
                ?: Regex("<title>([^<]+)</title>").find(pageHtml)?.groupValues?.get(1)?.replace("_哔哩哔哩_bilibili", "")?.trim()
                ?: if (bvid.isNotBlank()) "bilibili_$bvid" else "bilibili_av$aidVal"
            var cid = vData?.optLong("cid", 0L) ?: 0L
            var duration = vData?.optInt("duration", 0) ?: 0
            var cover = vData?.optString("pic", "") ?: ""
            if (cover.startsWith("http://")) cover = "https://${cover.substring(7)}"

            val pages = vData?.optJSONArray("pages")
            if (pages != null && targetP <= pages.length()) {
                val pObj = pages.getJSONObject(targetP - 1)
                cid = pObj.optLong("cid", cid)
                duration = pObj.optInt("duration", duration)
                if (pages.length() > 1) {
                    val partName = pObj.optString("part", "")
                    if (partName.isNotBlank()) title = "$title - P$targetP $partName"
                }
            }

            val seriesInfo = vData?.let { if (bvid.isNotBlank()) extractBiliSeries(it, bvid, targetP) else null }

            // 3. 获取音视频流：优先 playurl/wbi API (含 try_look=1 解锁 1080P)，其次 HTML window.__playinfo__ 内嵌直提
            var stream: Triple<String, String, String>? = if (cid > 0L && (bvid.isNotBlank() || aidVal != null)) {
                fetchBiliPlayUrl(bvid, cid, biliHeaders, aid = aidVal ?: 0L)
            } else null

            if (stream == null && pageHtml.contains("__playinfo__")) {
                val playInfo = extractJsonVar(pageHtml, "window.__playinfo__")
                val piData = playInfo?.optJSONObject("data") ?: playInfo?.optJSONObject("result")
                val dashObj = piData?.optJSONObject("dash")
                if (dashObj != null) {
                    stream = pickBestDashPair(dashObj)
                } else {
                    val durlArr = piData?.optJSONArray("durl")
                    if (durlArr != null && durlArr.length() > 0) {
                        val u0 = durlArr.getJSONObject(0).optString("url")
                        if (u0.startsWith("http")) stream = Triple(u0, "", "720P")
                    }
                }
            }

            if (stream != null) {
                return ParseResult(
                    success = true,
                    title = title,
                    url = stream.first,
                    audioUrl = stream.second,
                    mediaType = if (stream.second.isNotBlank()) "bili_dash" else "video",
                    durationSec = duration,
                    resolution = stream.third,
                    coverUrl = cover,
                    headers = biliHeaders,
                    series = seriesInfo
                )
            }
            val errDetail = if (apiErrorMsg.isNotBlank()) "B站接口($apiErrorMsg)" else "未能提取到 B站视频流"
            ParseResult(false, title = title, series = seriesInfo, error = "$errDetail，请尝试使用右上角「浏览器」打开该页播放即可自动嗅探！")
        } catch (e: Exception) {
            ParseResult(false, error = "B站解析异常: ${e.message}")
        }
    }

    private fun extractJsonVar(html: String, varName: String): JSONObject? {
        val idx = html.indexOf(varName)
        if (idx == -1) return null
        val start = html.indexOf('{', idx)
        if (start == -1) return null
        var depth = 0
        var inStr = false
        var esc = false
        val limit = minOf(html.length, start + 2_500_000)
        for (i in start until limit) {
            val ch = html[i]
            if (esc) { esc = false; continue }
            if (ch == '\\' && inStr) { esc = true; continue }
            if (ch == '"') { inStr = !inStr; continue }
            if (!inStr) {
                if (ch == '{') depth++
                else if (ch == '}') {
                    depth--
                    if (depth == 0) {
                        val slice = html.substring(start, i + 1)
                        return try {
                            JSONObject(slice)
                        } catch (_: Exception) {
                            try {
                                val fixed = Regex("(?<![A-Za-z0-9_\"])undefined(?![A-Za-z0-9_\"])").replace(slice, "null")
                                    .replace(Regex("(?<![A-Za-z0-9_\"])(?:NaN|Infinity)(?![A-Za-z0-9_\"])"), "null")
                                JSONObject(fixed)
                            } catch (_: Exception) {
                                null
                            }
                        }
                    }
                }
            }
        }
        return null
    }

    private fun rankBiliUrls(item: JSONObject): List<String> {
        val cands = mutableListOf<String>()
        for (k in listOf("baseUrl", "base_url")) {
            val v = item.optString(k, "").trim()
            if (v.startsWith("http") && v !in cands) cands.add(v)
        }
        for (k in listOf("backupUrl", "backup_url")) {
            val arr = item.optJSONArray(k) ?: continue
            for (i in 0 until arr.length()) {
                val v = arr.optString(i, "").trim()
                if (v.startsWith("http") && v !in cands) cands.add(v)
            }
        }
        fun tier(u: String): Int {
            val low = u.lowercase()
            val isPcdn = low.contains("mcdn") || low.contains("mountaintoys.cn") || low.contains("szbdyd.com") || Regex(":\\d{4,5}/").containsMatchIn(low)
            val isUpos = (low.contains("upos-") || low.contains("bilivideo.com")) && !isPcdn
            return if (isUpos) 0 else if (isPcdn) 2 else 1
        }
        return cands.sortedBy { tier(it) }
    }

    private fun pickBestDashPair(dash: JSONObject): Triple<String, String, String>? {
        val videos = dash.optJSONArray("video") ?: return null
        if (videos.length() == 0) return null
        val vList = (0 until videos.length()).map { videos.getJSONObject(it) }
        // 同清晰度优先 H.264(avc1 / codecid=7) > HEVC(hev1 / codecid=12)，避免部分设备硬解异常无画面
        val bestV = vList.maxWithOrNull(compareBy<JSONObject>(
            { it.optInt("id") },
            {
                val c = it.optString("codecs").lowercase()
                val cidNum = it.optInt("codecid")
                when {
                    cidNum == 7 || c.startsWith("avc") -> 2
                    cidNum == 12 || c.startsWith("hev") || c.startsWith("hvc") -> 1
                    else -> 0
                }
            },
            { it.optLong("bandwidth") }
        )) ?: vList[0]
        val vUrl = rankBiliUrls(bestV).firstOrNull().orEmpty()
        if (vUrl.isBlank()) return null

        var aUrl = ""
        val audios = dash.optJSONArray("audio")
        if (audios != null && audios.length() > 0) {
            val candidates = (0 until audios.length()).map { audios.getJSONObject(it) }
            val aacOnly = candidates.filter { obj ->
                val c = obj.optString("codecs").lowercase()
                val cidA = obj.optInt("id")
                c.startsWith("mp4a") || cidA in setOf(30216, 30232, 30280)
            }
            val bestA = (if (aacOnly.isNotEmpty()) aacOnly else candidates).maxByOrNull { it.optInt("id") }
            if (bestA != null) {
                aUrl = rankBiliUrls(bestA).firstOrNull().orEmpty()
            }
        }
        val qId = bestV.optInt("id", 80)
        val qName = when {
            qId >= 127 -> "8K"
            qId >= 120 -> "4K"
            qId == 116 -> "1080P60"
            qId == 112 -> "1080P+"
            qId >= 80 -> "1080P"
            qId >= 64 -> "720P"
            qId >= 32 -> "480P"
            else -> "360P"
        }
        return Triple(vUrl, aUrl, qName)
    }

    private fun fetchBiliPlayUrl(bvid: String, cid: Long, headers: MutableMap<String, String>, isPgc: Boolean = false, epId: Long = 0L, aid: Long = 0L): Triple<String, String, String>? {
        val hasSess = (headers["Cookie"] ?: "").contains("SESSDATA=")
        val idParam = if (bvid.isNotBlank()) "bvid=$bvid" else "aid=$aid"

        fun tryApi(apiUrl: String): Triple<String, String, String>? {
            try {
                val res = httpGetWithCookies(apiUrl, headers)
                if (res.code == 200 && res.body.trimStart().startsWith("{")) {
                    val json = JSONObject(res.body)
                    if (json.optInt("code") == 0) {
                        val dataObj = if (isPgc) json.optJSONObject("result") else json.optJSONObject("data")
                        val dash = dataObj?.optJSONObject("dash")
                        if (dash != null) {
                            pickBestDashPair(dash)?.let { return it }
                        }
                        val durl = dataObj?.optJSONArray("durl")
                        if (durl != null && durl.length() > 0) {
                            val u0 = durl.getJSONObject(0).optString("url")
                            if (u0.startsWith("http")) {
                                val qId = dataObj.optInt("quality", 80)
                                val qLbl = when {
                                    qId >= 80 -> "1080P"
                                    qId >= 64 -> "720P"
                                    else -> "480P"
                                }
                                return Triple(u0, "", qLbl)
                            }
                        }
                    }
                }
            } catch (_: Exception) {}
            return null
        }

        val apiCandidates = mutableListOf<String>()
        if (isPgc && epId > 0) {
            apiCandidates.add("https://api.bilibili.com/pgc/player/web/playurl?ep_id=$epId&cid=$cid&qn=120&fnval=4048&fourk=1&try_look=1")
            apiCandidates.add("https://api.bilibili.com/pgc/player/web/playurl?ep_id=$epId&cid=$cid&qn=80&fnval=4048&fourk=1")
        } else {
            val stdUrl = "https://api.bilibili.com/x/player/playurl?$idParam&cid=$cid&qn=80&fnval=4048&fnver=0&fourk=1&try_look=1"
            val mk = getBiliWbiMixinKey(headers)
            val wbiUrl = if (mk.isNotEmpty()) {
                val wp = mutableMapOf(
                    "cid" to cid.toString(),
                    "qn" to (if (hasSess) "127" else "80"),
                    "fnval" to "4048",
                    "fnver" to "0",
                    "fourk" to "1",
                    "try_look" to "1"
                )
                if (bvid.isNotBlank()) wp["bvid"] = bvid else wp["avid"] = aid.toString()
                "https://api.bilibili.com/x/player/wbi/playurl?${signBiliWbiQuery(wp, mk)}"
            } else ""
            if (hasSess && wbiUrl.isNotEmpty()) {
                apiCandidates.add(wbiUrl)
                apiCandidates.add(stdUrl)
            } else {
                apiCandidates.add(stdUrl)
                if (wbiUrl.isNotEmpty()) apiCandidates.add(wbiUrl)
            }
        }
        for (u in apiCandidates) {
            tryApi(u)?.let { return it }
        }

        // 兜底 durl / HTML5 MP4 单流接口 (high_quality=1&platform=html5)
        val fallbackApis = if (isPgc && epId > 0) {
            listOf(
                "https://api.bilibili.com/pgc/player/web/playurl?ep_id=$epId&cid=$cid&qn=80&fnval=0&fourk=1&try_look=1",
                "https://api.bilibili.com/pgc/player/web/playurl?ep_id=$epId&cid=$cid&qn=80&fnval=1&platform=html5&high_quality=1"
            )
        } else {
            listOf(
                "https://api.bilibili.com/x/player/playurl?$idParam&cid=$cid&qn=80&fnval=0&fnver=0&fourk=1&try_look=1",
                "https://api.bilibili.com/x/player/playurl?$idParam&cid=$cid&qn=80&fnval=1&platform=html5&high_quality=1"
            )
        }
        for (u in fallbackApis) {
            tryApi(u)?.let { return it }
        }

        return null
    }

    private fun extractBiliSeries(vData: JSONObject, bvid: String, curP: Int): SeriesInfo? {
        val baseTitle = vData.optString("title", "B站合集")
        val pages = vData.optJSONArray("pages")
        if (pages != null && pages.length() > 1) {
            val eps = mutableListOf<SeriesEpisode>()
            for (i in 0 until pages.length()) {
                val p = pages.getJSONObject(i)
                val pNum = p.optInt("page", i + 1)
                eps.add(
                    SeriesEpisode(
                        index = i + 1,
                        title = p.optString("part", "P$pNum"),
                        pageUrl = "https://www.bilibili.com/video/$bvid?p=$pNum",
                        durationSec = p.optInt("duration", 0),
                        bvid = bvid,
                        cid = p.optLong("cid", 0L),
                        mediaType = "bili_dash"
                    )
                )
            }
            return SeriesInfo(baseTitle, "bili_pages", eps.size, (curP - 1).coerceIn(0, eps.size - 1), "https://www.bilibili.com/video/$bvid", eps)
        }

        val ugc = vData.optJSONObject("ugc_season")
        val sections = ugc?.optJSONArray("sections")
        if (sections != null && sections.length() > 0) {
            val eps = mutableListOf<SeriesEpisode>()
            var curIdx = 0
            var counter = 0
            for (s in 0 until sections.length()) {
                val epArr = sections.getJSONObject(s).optJSONArray("episodes") ?: continue
                for (i in 0 until epArr.length()) {
                    counter++
                    val ep = epArr.getJSONObject(i)
                    val epBvid = ep.optString("bvid", "")
                    val arc = ep.optJSONObject("arc")
                    if (epBvid == bvid) curIdx = eps.size
                    eps.add(
                        SeriesEpisode(
                            index = counter,
                            title = ep.optString("title").ifBlank { arc?.optString("title") ?: "第${counter}集" },
                            pageUrl = "https://www.bilibili.com/video/$epBvid",
                            durationSec = arc?.optInt("duration", 0) ?: 0,
                            bvid = epBvid,
                            cid = ep.optLong("cid", 0L),
                            mediaType = "bili_dash"
                        )
                    )
                }
            }
            if (eps.size > 1) {
                return SeriesInfo(ugc.optString("title", baseTitle), "bili_season", eps.size, curIdx, "https://www.bilibili.com/video/$bvid", eps)
            }
        }
        return null
    }

    private fun parseBiliBangumi(finalUrl: String, headers: MutableMap<String, String>): ParseResult? {
        val mEp = Regex("/ep(\\d+)").find(finalUrl)
        val mSs = Regex("/ss(\\d+)").find(finalUrl)
        if (mEp == null && mSs == null) return null
        val param = if (mEp != null) "ep_id=${mEp.groupValues[1]}" else "season_id=${mSs!!.groupValues[1]}"
        return try {
            val txt = httpGetWithCookies("https://api.bilibili.com/pgc/view/web/season?$param", headers).body
            val json = JSONObject(txt)
            if (json.optInt("code") != 0) return null
            val res = json.getJSONObject("result")
            val seasonTitle = res.optString("season_title").ifBlank { res.optString("title", "B站番剧") }
            var epsRaw = res.optJSONArray("episodes")
            if (epsRaw == null || epsRaw.length() == 0) {
                val secs = res.optJSONArray("section")
                if (secs != null) {
                    for (s in 0 until secs.length()) {
                        val secEps = secs.optJSONObject(s)?.optJSONArray("episodes")
                        if (secEps != null && secEps.length() > 0) {
                            epsRaw = secEps
                            break
                        }
                    }
                }
            }
            if (epsRaw == null || epsRaw.length() == 0) return null

            val targetEpId = mEp?.groupValues?.get(1)?.toLongOrNull() ?: 0L
            var curIdx = 0
            val eps = mutableListOf<SeriesEpisode>()
            for (i in 0 until epsRaw.length()) {
                val ep = epsRaw.getJSONObject(i)
                val epId = ep.optLong("id", 0L)
                if (targetEpId > 0 && epId == targetEpId) curIdx = i
                val rawDur = ep.optInt("duration", 0)
                val durSec = if (rawDur > 10000) rawDur / 1000 else rawDur
                eps.add(
                    SeriesEpisode(
                        index = i + 1,
                        title = ep.optString("share_copy").ifBlank { ep.optString("long_title").ifBlank { "第${i + 1}话" } },
                        pageUrl = ep.optString("link").ifBlank { "https://www.bilibili.com/bangumi/play/ep$epId" },
                        durationSec = durSec,
                        bvid = ep.optString("bvid", ""),
                        cid = ep.optLong("cid", 0L),
                        epId = epId,
                        isPgc = true,
                        mediaType = "bili_dash"
                    )
                )
            }
            val curEp = eps[curIdx]
            val stream = fetchBiliPlayUrl(curEp.bvid, curEp.cid, headers, isPgc = true, epId = curEp.epId)
            val series = if (eps.size > 1) SeriesInfo(seasonTitle, "bili_bangumi", eps.size, curIdx, finalUrl, eps) else null
            if (stream != null) {
                ParseResult(true, curEp.title, stream.first, stream.second, "bili_dash", curEp.durationSec, stream.third, res.optString("cover", ""), HashMap(headers), series)
            } else {
                ParseResult(false, title = seasonTitle, series = series, error = "该番剧需大会员或登录凭证，已识别全集清单，可在内置浏览器登录后嗅探")
            }
        } catch (_: Exception) {
            null
        }
    }

    private fun parseBiliAudio(finalUrl: String, headers: MutableMap<String, String>): ParseResult? {
        val mAm = Regex("/audio/am(\\d+)").find(finalUrl)
        val mAu = Regex("/audio/au(\\d+)").find(finalUrl)
        return try {
            if (mAm != null) {
                val menuId = mAm.groupValues[1]
                val infoRes = JSONObject(httpGetWithCookies("https://www.bilibili.com/audio/music-service-c/web/menu/info?sid=$menuId", headers).body)
                val songsRes = JSONObject(httpGetWithCookies("https://www.bilibili.com/audio/music-service-c/web/song/of-menu?sid=$menuId&pn=1&ps=100", headers).body)
                val menuTitle = infoRes.optJSONObject("data")?.optString("title")?.ifBlank { "B站音频歌单_$menuId" } ?: "B站音频歌单"
                val songs = songsRes.optJSONObject("data")?.optJSONArray("data") ?: return null
                if (songs.length() == 0) return null
                val eps = mutableListOf<SeriesEpisode>()
                for (i in 0 until songs.length()) {
                    val s = songs.getJSONObject(i)
                    val sid = s.optLong("id", 0L)
                    eps.add(
                        SeriesEpisode(
                            index = i + 1,
                            title = s.optString("title", "音频_$sid"),
                            pageUrl = "https://www.bilibili.com/audio/au$sid",
                            durationSec = s.optInt("duration", 0),
                            audioSid = sid,
                            mediaType = "audio"
                        )
                    )
                }
                val firstSid = eps[0].audioSid
                val firstUrl = fetchBiliAudioStream(firstSid, headers)
                val series = if (eps.size > 1) SeriesInfo(menuTitle, "bili_audio", eps.size, 0, finalUrl, eps) else null
                return if (firstUrl.isNotBlank()) {
                    ParseResult(true, eps[0].title, firstUrl, "", "audio", eps[0].durationSec, "高品质音频", "", HashMap(headers), series)
                } else {
                    ParseResult(false, title = menuTitle, series = series, error = "已提取音频歌单，请登录后再试或选集嗅探")
                }
            } else if (mAu != null) {
                val sid = mAu.groupValues[1].toLongOrNull() ?: return null
                val infoRes = JSONObject(httpGetWithCookies("https://www.bilibili.com/audio/music-service-c/web/song/info?sid=$sid", headers).body)
                val sData = infoRes.optJSONObject("data")
                val title = sData?.optString("title")?.ifBlank { "au$sid" } ?: "au$sid"
                val streamUrl = fetchBiliAudioStream(sid, headers)
                if (streamUrl.isNotBlank()) {
                    return ParseResult(true, title, streamUrl, "", "audio", sData?.optInt("duration", 0) ?: 0, "高品质音频", sData?.optString("cover", "") ?: "", HashMap(headers))
                }
            }
            null
        } catch (_: Exception) {
            null
        }
    }

    private fun fetchBiliAudioStream(sid: Long, headers: MutableMap<String, String>): String {
        return try {
            val res = httpGetWithCookies("https://www.bilibili.com/audio/music-service-c/web/url?sid=$sid&privilege=2&quality=2", headers).body
            val cdns = JSONObject(res).optJSONObject("data")?.optJSONArray("cdns")
            if (cdns != null && cdns.length() > 0) cdns.optString(0, "") else ""
        } catch (_: Exception) {
            ""
        }
    }

    private fun buildGalleryOrFilesResult(
        rawItems: List<Triple<String, String, String>>,
        title: String,
        headers: MutableMap<String, String>,
        seriesType: String = "gallery",
        titleCandidates: List<String> = emptyList()
    ): ParseResult? {
        if (rawItems.isEmpty()) return null
        val cleanTitle = title.replace(Regex("[\\r\\n\\t]+"), " ").trim().take(80).ifBlank { "网页资源" }
        val eps = mutableListOf<SeriesEpisode>()
        val seen = HashSet<String>()
        for ((uRaw, hintType, itemTitle) in rawItems) {
            val u = cleanResourceWatermarkUrl(uRaw.trim())
            if (!u.startsWith("http") || !seen.add(u)) continue
            val mType = hintType.ifBlank { classifyDirectResource(u)?.mediaType ?: "file" }
            val defExt = when (mType) {
                "image" -> "jpg"
                "audio" -> "m4a"
                "video" -> "mp4"
                else -> "bin"
            }
            val ext = inferUrlExtension(u, defaultExt = defExt)
            val idx = eps.size + 1
            val epTitle = itemTitle.ifBlank { String.format("%s_%02d", cleanTitle, idx) }
            eps.add(
                SeriesEpisode(
                    index = idx,
                    title = epTitle,
                    pageUrl = u,
                    mediaType = mType,
                    directUrl = u,
                    format = ext
                )
            )
        }
        if (eps.isEmpty()) return null
        val first = eps[0]
        val imgCnt = eps.count { it.mediaType == "image" }
        val resLabel = when {
            imgCnt > 1 && eps.size == imgCnt -> "图文共 ${imgCnt} 张"
            eps.size > 1 -> "共 ${eps.size} 项资源"
            first.mediaType == "image" && first.format in setOf("gif", "apng") -> "动图 (${first.format.uppercase()})"
            first.mediaType == "image" -> "原图 (${first.format.uppercase()})"
            else -> "文件 (${first.format.uppercase()})"
        }
        val seriesObj = if (eps.size > 1) {
            SeriesInfo(cleanTitle, seriesType, eps.size, 0, first.directUrl, eps)
        } else null
        return ParseResult(
            success = true,
            title = cleanTitle,
            url = first.directUrl,
            mediaType = first.mediaType,
            resolution = resLabel,
            coverUrl = if (first.mediaType == "image") first.directUrl else "",
            format = first.format,
            headers = headers,
            series = seriesObj,
            titleCandidates = if (titleCandidates.isNotEmpty()) titleCandidates else listOf(cleanTitle)
        )
    }

    private fun extractBiliOpusOrArticle(finalUrl: String, html: String, biliHeaders: MutableMap<String, String>): ParseResult? {
        if (html.isBlank() || listOf("/opus/", "t.bilibili.com", "/read/cv", "h.bilibili.com").none { finalUrl.contains(it) }) {
            return null
        }
        val title = Regex("<meta[^>]+(?:property|name)=[\"'](?:og:title|title)[\"'][^>]+content=[\"']([^\"']+)[\"']", RegexOption.IGNORE_CASE)
            .find(html)?.groupValues?.get(1)
            ?.replace("_哔哩哔哩_bilibili", "")?.replace("- 哔哩哔哩", "")?.trim()
            ?: Regex("<title>([^<]+)</title>", RegexOption.IGNORE_CASE).find(html)?.groupValues?.get(1)
                ?.replace("_哔哩哔哩_bilibili", "")?.replace("- 哔哩哔哩", "")?.trim()
            ?: "B站动态图文"
        val unesc = unescapeWebHtml(html)
        val items = mutableListOf<Triple<String, String, String>>()
        val seen = HashSet<String>()
        for (re in listOf(
            Regex("[\"'](https?://[^\"'<>\\s]+\\.hdslb\\.com/bfs/(?:new_dyn|opus|article|album|archive)/[^\"'<>\\s]+?\\.(?:jpg|jpeg|png|webp|gif|avif)[^\"'<>\\s]*)[\"']", RegexOption.IGNORE_CASE),
            Regex("property=[\"']og:image[\"'][^>]+content=[\"'](https?://[^\"']+)[\"']", RegexOption.IGNORE_CASE),
            Regex("<img[^>]+(?:src|data-src)=[\"'](https?:?//[^\"']+\\.hdslb\\.com/bfs/(?:new_dyn|opus|article|album)/[^\"']+)[\"']", RegexOption.IGNORE_CASE)
        )) {
            for (m in re.findAll(unesc)) {
                var u = m.groupValues[1].trim()
                if (u.startsWith("//")) u = "https:$u"
                val low = u.lowercase()
                if (listOf("/bfs/face/", "/bfs/garb/", "/bfs/sycp/", "/bfs/activity", "@1e_", "@48w_", "favicon", "avatar").any { low.contains(it) }) continue
                val cleanU = u.replace(Regex("@[0-9]+w_[^\"'\\s]*$"), "")
                if (seen.add(cleanU)) items.add(Triple(cleanU, "image", ""))
            }
        }
        return buildGalleryOrFilesResult(items, title, HashMap(biliHeaders), "gallery")
    }

    private fun findDouyinPlayNode(obj: Any?): JSONObject? {
        when (obj) {
            is JSONObject -> {
                val vid = obj.optJSONObject("video")
                if (vid != null && (vid.has("play_addr") || vid.has("video_model") || vid.has("bit_rate") || vid.has("playAddr"))) return obj
                val imgs = obj.optJSONArray("images") ?: obj.optJSONArray("imageList")
                if (imgs != null && imgs.length() > 0) return obj
                val keys = obj.keys()
                while (keys.hasNext()) {
                    val found = findDouyinPlayNode(obj.opt(keys.next()))
                    if (found != null) return found
                }
            }
            is org.json.JSONArray -> {
                for (i in 0 until obj.length()) {
                    val found = findDouyinPlayNode(obj.opt(i))
                    if (found != null) return found
                }
            }
        }
        return null
    }

    private fun pickBestDouyinImageUrl(imgNode: JSONObject): String {
        val noWmCands = mutableListOf<String>()
        val fallbackCands = mutableListOf<String>()
        fun isWatermarkedImg(u: String): Boolean {
            val l = u.lowercase()
            return l.contains("tplv-dy-water") || l.contains("watermark=1") || l.contains("is_watermark=1") || l.contains("/watermark/")
        }
        // 严格优先 url_list / urlList（无水印原图）；绝不因扩展名过滤跨入带水印的 download_url_list
        for (k in listOf("url_list", "urlList")) {
            val arr = imgNode.optJSONArray(k) ?: continue
            for (i in 0 until arr.length()) {
                val u = decodeDouyinUrl(arr.optString(i, ""))
                if (u.startsWith("http")) {
                    if (isWatermarkedImg(u)) fallbackCands.add(u) else noWmCands.add(u)
                }
            }
        }
        if (noWmCands.isEmpty()) {
            for (k in listOf("url", "uri", "src")) {
                val v = imgNode.optString(k, "")
                if (v.startsWith("http")) {
                    val u = cleanResourceWatermarkUrl(v)
                    if (isWatermarkedImg(u)) fallbackCands.add(u) else noWmCands.add(u)
                }
            }
        }
        val pool = if (noWmCands.isNotEmpty()) noWmCands else {
            for (k in listOf("download_url_list", "downloadUrlList")) {
                val arr = imgNode.optJSONArray(k) ?: continue
                for (i in 0 until arr.length()) {
                    val u = decodeDouyinUrl(arr.optString(i, ""))
                    if (u.startsWith("http") && !isWatermarkedImg(u)) fallbackCands.add(u)
                }
            }
            fallbackCands
        }
        if (pool.isEmpty()) return ""
        pool.firstOrNull { u ->
            val p = u.lowercase().substringBefore("?")
            listOf(".jpg", ".jpeg", ".png", ".webp").any { p.endsWith(it) || p.contains(it) }
        }?.let { return it }
        return pool.firstOrNull { !it.lowercase().contains(".heic") } ?: pool.first()
    }

    private fun extractDouyinGallery(item: JSONObject, fallbackTitle: String): ParseResult? {
        val rawImgs = item.optJSONArray("images") ?: item.optJSONArray("imageList") ?: return null
        if (rawImgs.length() == 0) return null
        val desc = item.optString("desc").ifBlank { item.optString("title") }.trim()
            .ifBlank { fallbackTitle }.replace(Regex("[\\r\\n\\t]+"), " ").take(80)
        val hdrs = mutableMapOf("User-Agent" to MOBILE_UA, "Referer" to "https://www.douyin.com/")
        val eps = mutableListOf<SeriesEpisode>()
        var firstImg = ""
        var imgCount = 0

        for (i in 0 until rawImgs.length()) {
            val elem = rawImgs.opt(i)
            val imgUrl = when (elem) {
                is String -> if (elem.startsWith("http")) elem else ""
                is JSONObject -> pickBestDouyinImageUrl(elem)
                else -> ""
            }
            if (imgUrl.isBlank()) continue
            imgCount++
            if (firstImg.isBlank()) firstImg = imgUrl
            val ext = inferUrlExtension(imgUrl, defaultExt = "jpg")
            var liveV = ""
            var liveA = ""
            var liveRes = ""
            var liveDur = 0
            if (elem is JSONObject) {
                val vObj = elem.optJSONObject("video")
                if (vObj != null) {
                    val wrap = JSONObject().put("video", vObj)
                    val live = extractDouyinStreams(wrap)
                    liveV = live[0] as String
                    liveA = live[1] as String
                    liveRes = live[2] as String
                    liveDur = live[3] as Int
                }
            }
            if (liveV.startsWith("http")) {
                // 动态实况图：合并封面图与动态视频为单一 live_photo 条目，下载阶段封装为标准原生实况图 (MVIMG_*.jpg)
                val lpLabel = if (liveRes.isNotBlank()) "实况图($liveRes)" else "实况图"
                eps.add(
                    SeriesEpisode(
                        index = eps.size + 1,
                        title = String.format("%s_图%02d_%s", desc, imgCount, lpLabel),
                        pageUrl = liveV,
                        durationSec = liveDur,
                        mediaType = "live_photo",
                        directUrl = liveV,
                        audioUrl = if (liveA.startsWith("http")) liveA else "",
                        coverUrl = imgUrl,
                        format = "jpg"
                    )
                )
            } else {
                eps.add(
                    SeriesEpisode(
                        index = eps.size + 1,
                        title = String.format("%s_图%02d", desc, imgCount),
                        pageUrl = imgUrl,
                        mediaType = "image",
                        directUrl = imgUrl,
                        coverUrl = imgUrl,
                        format = ext
                    )
                )
            }
        }

        if (eps.isEmpty() || firstImg.isBlank()) return null

        val music = item.optJSONObject("music")
        val playUrl = music?.optJSONObject("play_url") ?: music?.optJSONObject("playUrl")
        val mUrls = playUrl?.optJSONArray("url_list") ?: playUrl?.optJSONArray("urlList")
        if (mUrls != null && mUrls.length() > 0) {
            val bgmUrl = decodeDouyinUrl(mUrls.optString(0, ""))
            if (bgmUrl.startsWith("http")) {
                val mTitle = music?.optString("title")?.trim().orEmpty().ifBlank { "背景音乐" }
                eps.add(
                    SeriesEpisode(
                        index = eps.size + 1,
                        title = "BGM - $mTitle",
                        pageUrl = bgmUrl,
                        durationSec = music?.optInt("duration", 0) ?: 0,
                        mediaType = "audio",
                        directUrl = bgmUrl,
                        format = inferUrlExtension(bgmUrl, defaultExt = "mp3")
                    )
                )
            }
        }

        val firstEp = eps[0]
        val liveCnt = eps.count { it.mediaType == "live_photo" }
        val resLabel = when {
            liveCnt > 0 && liveCnt == imgCount -> if (liveCnt > 1) "动态实况图共 ${liveCnt} 张" else "动态实况图"
            liveCnt > 0 -> "图文共 ${imgCount} 张 (含 ${liveCnt} 张实况图)"
            imgCount > 1 -> "图文共 ${imgCount} 张"
            else -> "高清原图"
        }
        val seriesObj = if (eps.size > 1) SeriesInfo(desc, "gallery", eps.size, 0, firstImg, eps) else null
        return ParseResult(
            success = true,
            title = desc,
            url = firstEp.directUrl,
            audioUrl = firstEp.audioUrl,
            mediaType = firstEp.mediaType,
            durationSec = firstEp.durationSec,
            resolution = resLabel,
            coverUrl = firstEp.coverUrl.ifBlank { firstImg },
            format = firstEp.format,
            headers = hdrs,
            series = seriesObj
        )
    }

    private fun stripDouyinWatermarkUrl(rawUrl: String): String {
        var u = rawUrl.trim()
            .replace("\\u0026", "&")
            .replace("\\u002F", "/")
            .replace("\\/", "/")
            .replace("playwm", "play")
        if (!u.startsWith("http://") && !u.startsWith("https://")) return u
        try {
            val uri = android.net.Uri.parse(u)
            val qLow = (uri.query ?: "").lowercase()
            val isPlayEp = Regex("/aweme/v\\d+/play/?$", RegexOption.IGNORE_CASE).containsMatchIn(uri.path ?: "")
            val hasSig = listOf("signature=", "x-expires=", "tk=", "is_ssr=", "x-signature=").any { qLow.contains(it) }
            if (isPlayEp || (!hasSig && (qLow.contains("watermark=") || qLow.contains("logo_name=") || qLow.contains("is_watermark=")))) {
                val b = uri.buildUpon().clearQuery()
                for (name in uri.queryParameterNames) {
                    val lowName = name.lowercase()
                    if (lowName == "logo_name") continue
                    val value = uri.getQueryParameter(name) ?: ""
                    if (lowName == "watermark" || lowName == "is_watermark") {
                        b.appendQueryParameter(name, "0")
                    } else {
                        b.appendQueryParameter(name, value)
                    }
                }
                u = b.build().toString()
            }
        } catch (_: Exception) {}
        return u
    }

    internal fun cleanResourceWatermarkUrl(rawUrl: String): String {
        val s0 = stripDouyinWatermarkUrl(rawUrl)
        if (!s0.startsWith("http://") && !s0.startsWith("https://")) return s0
        var u = stripKuaishouWatermarkUrl(s0)
        // 小红书无水印图片模板后缀替换
        u = Regex("!nd_(?:dft|prv)_wlteh_").replace(u, "!nd_dft_wgth_")
        // 微博图床缩略/水印规格升级为无水印原图 large（兼容 GIF 动图）
        if (u.contains("sinaimg.cn/", ignoreCase = true)) {
            u = Regex("(sinaimg\\.cn/)(?:mw690|mw1024|bmiddle|orj360|orj480|thumb150|thumb180|wap180|small|square)(/)", RegexOption.IGNORE_CASE)
                .replace(u) { m -> "${m.groupValues[1]}large${m.groupValues[2]}" }
        }
        // 非签名通用云存储图片水印参数清理（OSS / COS / 七牛）
        try {
            val uri = android.net.Uri.parse(u)
            val qLow = (uri.query ?: "").lowercase()
            val hasSig = listOf("signature=", "x-signature=", "x-expires=", "sign=", "auth_key=", "q-sign-algorithm=", "tk=", "token=", "e=").any { qLow.contains(it) }
            if (!hasSig && listOf("watermark", "x-oss-process", "imagemogr2", "imageview2").any { qLow.contains(it) }) {
                val b = uri.buildUpon().clearQuery()
                var changed = false
                for (name in uri.queryParameterNames) {
                    val kl = name.lowercase()
                    val valStr = uri.getQueryParameter(name) ?: ""
                    if (kl in setOf("watermark", "is_watermark", "wm", "logo_name")) {
                        changed = true
                        continue
                    }
                    if (kl == "x-oss-process" && valStr.contains("/watermark", ignoreCase = true)) {
                        val v2 = Regex("/watermark,[^/]*", RegexOption.IGNORE_CASE).replace(valStr, "")
                        if (v2 != valStr) changed = true
                        if (v2.isNotBlank() && !v2.equals("image", ignoreCase = true)) b.appendQueryParameter(name, v2)
                        continue
                    }
                    if (kl in setOf("imagemogr2", "imageview2") && valStr.contains("/watermark", ignoreCase = true)) {
                        val v2 = Regex("/watermark/[^/]*", RegexOption.IGNORE_CASE).replace(valStr, "")
                        if (v2 != valStr) changed = true
                        if (v2.isNotBlank()) b.appendQueryParameter(name, v2)
                        continue
                    }
                    b.appendQueryParameter(name, valStr)
                }
                if (changed) u = b.build().toString()
            }
        } catch (_: Exception) {}
        return u
    }

    private fun pickBestSrcsetUrl(srcsetVal: String): String {
        if (srcsetVal.isBlank()) return ""
        var bestU = ""
        var bestScore = -1.0
        for (part in srcsetVal.split(",")) {
            val toks = part.trim().split(Regex("\\s+")).filter { it.isNotBlank() }
            if (toks.isEmpty()) continue
            val cand = toks[0]
            if (cand.startsWith("data:")) continue
            var score = 1.0
            if (toks.size > 1) {
                val d = toks[1].lowercase()
                Regex("^(\\d+)w$").find(d)?.let { score = it.groupValues[1].toDoubleOrNull() ?: 1.0 }
                Regex("^([\\d.]+)x$").find(d)?.let { score = (it.groupValues[1].toDoubleOrNull() ?: 1.0) * 1000.0 }
            }
            if (score >= bestScore) {
                bestScore = score
                bestU = cand
            }
        }
        return bestU
    }

    private fun decodeDouyinUrl(rawVal: String): String {
        val s = rawVal.trim()
        if (s.isEmpty()) return ""
        if (s.startsWith("http://") || s.startsWith("https://")) return stripDouyinWatermarkUrl(s)
        if (s.startsWith("//")) return stripDouyinWatermarkUrl("https:$s")
        return try {
            val decoded = String(android.util.Base64.decode(s, android.util.Base64.DEFAULT), Charsets.UTF_8).trim()
            when {
                decoded.startsWith("http://") || decoded.startsWith("https://") -> stripDouyinWatermarkUrl(decoded)
                decoded.startsWith("//") -> stripDouyinWatermarkUrl("https:$decoded")
                else -> ""
            }
        } catch (_: Exception) {
            ""
        }
    }

    private fun douyinUrlTier(url: String): Int {
        if (url.isBlank()) return 9
        val low = url.lowercase()
        if (low.contains("-prime.") || low.contains("signature=") || low.contains("is_ssr=") || low.contains("tk=")) return 2
        if (Regex("/aweme/v\\d+/play/?", RegexOption.IGNORE_CASE).containsMatchIn(low.substringBefore("?"))) return 1
        return 0
    }

    private fun probeDouyinMediaUrl(url: String, headers: Map<String, String>): String? {
        if (!url.startsWith("http")) return null
        return try {
            val reqB = Request.Builder().url(url).get().header("Range", "bytes=0-0")
            headers.forEach { (k, v) -> if (v.isNotBlank() && !k.equals("Range", true)) reqB.header(k, v) }
            HttpClientProvider.getClient().newCall(reqB.build()).execute().use { resp ->
                val ct = (resp.header("Content-Type") ?: "").lowercase()
                if (resp.code in listOf(200, 206) && !ct.contains("text/html")) {
                    val cr = resp.header("Content-Range") ?: ""
                    val cl = resp.header("Content-Length")?.toLongOrNull() ?: -1L
                    val hasSize = cr.contains("/") || (resp.code == 200 && cl != 0L) || resp.code == 206
                    if (hasSize) resp.request.url.toString() else null
                } else null
            }
        } catch (_: Exception) {
            null
        }
    }

    private fun extractDouyinStreams(item: JSONObject): Array<Any> {
        val video = item.optJSONObject("video") ?: return arrayOf("", "", "1080P", 0, emptyList<String>(), emptyList<String>())
        val rawDur = item.optLong("duration", 0L).takeIf { it > 0L } ?: video.optLong("duration", 0L)
        val durSec = (if (rawDur > 1000L) rawDur / 1000L else rawDur).toInt()

        data class DyCand(val url: String, val score: Long, val height: Int, val tier: Int)
        val vCands = mutableListOf<DyCand>()
        val aCands = mutableListOf<DyCand>()

        fun addVideoUrls(urls: JSONArray?, w: Int, h: Int, br: Long, codec: String = "", bonus: Long = 0L) {
            if (urls == null) return
            val minSide = if (w > 0 && h > 0) minOf(w, h) else maxOf(w, h)
            val baseScore = minSide * 10_000_000L + br + (if (codec.contains("h264")) 5000L else 0L) + bonus
            for (i in 0 until urls.length()) {
                val cand = decodeDouyinUrl(urls.optString(i, ""))
                if (cand.startsWith("http")) vCands.add(DyCand(cand, baseScore, minSide, douyinUrlTier(cand)))
            }
        }

        val vmRaw = video.opt("video_model")
        val vmObj: JSONObject? = when (vmRaw) {
            is JSONObject -> vmRaw
            is String -> if (vmRaw.trim().startsWith("{")) try { JSONObject(vmRaw) } catch (_: Exception) { null } else null
            else -> null
        }
        if (vmObj != null) {
            val dyn = vmObj.optJSONObject("dynamic_video") ?: vmObj
            val vList = dyn.optJSONArray("dynamic_video_list")
            if (vList != null) {
                for (i in 0 until vList.length()) {
                    val vn = vList.optJSONObject(i) ?: continue
                    val vw = vn.optInt("vwidth", vn.optInt("width", 0))
                    val vh = vn.optInt("vheight", vn.optInt("height", 0))
                    val br = vn.optLong("bitrate", 0L)
                    val codec = vn.optString("codec_type", "")
                    val minSide = if (vw > 0 && vh > 0) minOf(vw, vh) else maxOf(vw, vh)
                    val score = minSide * 10_000_000L + br + (if (codec.contains("h264")) 5000L else 0L)
                    for (k in listOf("main_url", "backup_url")) {
                        val cand = decodeDouyinUrl(vn.optString(k))
                        if (cand.startsWith("http")) vCands.add(DyCand(cand, score, minSide, douyinUrlTier(cand)))
                    }
                }
            }
            val aList = dyn.optJSONArray("dynamic_audio_list")
            if (aList != null) {
                for (i in 0 until aList.length()) {
                    val an = aList.optJSONObject(i) ?: continue
                    val br = an.optLong("bitrate", 0L)
                    for (k in listOf("main_url", "backup_url")) {
                        val candA = decodeDouyinUrl(an.optString(k))
                        if (candA.startsWith("http")) aCands.add(DyCand(candA, br, 0, douyinUrlTier(candA)))
                    }
                }
            }
        }

        val bitRateArr = video.optJSONArray("bit_rate")
        if (bitRateArr != null) {
            for (i in 0 until bitRateArr.length()) {
                val bn = bitRateArr.optJSONObject(i) ?: continue
                val pa = bn.optJSONObject("play_addr") ?: continue
                addVideoUrls(
                    pa.optJSONArray("url_list"),
                    pa.optInt("width", bn.optInt("width", 0)),
                    pa.optInt("height", bn.optInt("height", 0)),
                    bn.optLong("bit_rate", 0L)
                )
            }
        }

        val audArr = video.optJSONArray("bit_rate_audio")
        if (audArr != null) {
            for (i in 0 until audArr.length()) {
                val an = audArr.optJSONObject(i) ?: continue
                val meta = an.optJSONObject("audio_meta") ?: an
                val br = an.optLong("bit_rate", meta.optLong("bitrate", 0L))
                val ulObj = meta.optJSONObject("url_list")
                val ulArr = meta.optJSONArray("url_list")
                val paArr = meta.optJSONObject("play_addr")?.optJSONArray("url_list")
                if (ulObj != null) {
                    for (k in listOf("main_url", "backup_url")) {
                        val c = decodeDouyinUrl(ulObj.optString(k))
                        if (c.startsWith("http")) aCands.add(DyCand(c, br, 0, douyinUrlTier(c)))
                    }
                }
                if (ulArr != null) {
                    for (j in 0 until ulArr.length()) {
                        val c = decodeDouyinUrl(ulArr.optString(j, ""))
                        if (c.startsWith("http")) aCands.add(DyCand(c, br, 0, douyinUrlTier(c)))
                    }
                }
                if (paArr != null) {
                    for (j in 0 until paArr.length()) {
                        val c = decodeDouyinUrl(paArr.optString(j, ""))
                        if (c.startsWith("http")) aCands.add(DyCand(c, br, 0, douyinUrlTier(c)))
                    }
                }
            }
        }

        for (paKey in listOf("play_addr_h264", "play_addr")) {
            val pa = video.optJSONObject(paKey) ?: continue
            addVideoUrls(pa.optJSONArray("url_list"), pa.optInt("width", video.optInt("width", 0)), pa.optInt("height", video.optInt("height", 0)), 1L)
        }

        val sortedV = vCands.distinctBy { it.url }.sortedWith(compareBy<DyCand>({ it.tier }, { -it.score }))
        val sortedA = aCands.distinctBy { it.url }.sortedWith(compareBy<DyCand>({ it.tier }, { -it.score }))
        val bestV = sortedV.firstOrNull()
        val bestA = sortedA.firstOrNull()
        val bestHeight = bestV?.height?.takeIf { it > 0 } ?: video.optInt("height", 0)
        val resLabel = if (bestHeight > 0) "${bestHeight}P" else "1080P"
        return arrayOf(bestV?.url.orEmpty(), bestA?.url.orEmpty(), resLabel, durSec, sortedV.map { it.url }, sortedA.map { it.url })
    }

    @Suppress("UNCHECKED_CAST")
    private fun buildDouyinParseResult(item: JSONObject, fallbackTitle: String, headers: MutableMap<String, String>): ParseResult? {
        extractDouyinGallery(item, fallbackTitle)?.let { return it }
        val streams = extractDouyinStreams(item)
        var vUrl = streams[0] as String
        var aUrl = streams[1] as String
        val resLabel = streams[2] as String
        val durSec = streams[3] as Int
        val vCands = streams.getOrNull(4) as? List<String> ?: listOfNotNull(vUrl.takeIf { it.isNotBlank() })
        val aCands = streams.getOrNull(5) as? List<String> ?: listOfNotNull(aUrl.takeIf { it.isNotBlank() })
        if (vCands.isEmpty()) return null

        val dyHeaders = mutableMapOf(
            "User-Agent" to (headers["User-Agent"] ?: MOBILE_UA),
            "Referer" to "https://www.douyin.com/"
        )
        headers["Cookie"]?.takeIf { it.isNotBlank() }?.let { dyHeaders["Cookie"] = it }
        for (cand in vCands.take(6)) {
            val okUrl = probeDouyinMediaUrl(cand, dyHeaders)
            if (okUrl != null) {
                vUrl = okUrl
                break
            }
        }
        if (aCands.isNotEmpty()) {
            var pickedA = ""
            for (candA in aCands.take(6)) {
                val okA = probeDouyinMediaUrl(candA, dyHeaders)
                if (okA != null) {
                    pickedA = okA
                    break
                }
            }
            aUrl = pickedA.ifBlank { aUrl }
        } else {
            aUrl = ""
        }
        if (!vUrl.startsWith("http")) return null
        val desc = item.optString("desc").trim().ifBlank { fallbackTitle }
            .replace(Regex("[\\r\\n\\t]+"), " ").take(80)
        return ParseResult(
            success = true,
            title = desc,
            url = vUrl,
            audioUrl = aUrl,
            mediaType = if (aUrl.isNotBlank()) "dual_dash" else "video",
            durationSec = durSec,
            resolution = resLabel,
            headers = dyHeaders
        )
    }

    private fun fetchDouyinDetailApi(awemeId: String, headers: Map<String, String>): JSONObject? {
        if (awemeId.isBlank() || !awemeId.all { it.isDigit() }) return null
        val apiUrl = "https://so.douyin.com/aweme/v1/web/aweme/detail/?aweme_id=$awemeId&aid=6383"
        val apiHdrs = LinkedHashMap<String, String>()
        apiHdrs["User-Agent"] = headers["User-Agent"] ?: MOBILE_UA
        apiHdrs["Referer"] = "https://www.iesdouyin.com/"
        apiHdrs["Accept"] = "application/json, text/plain, */*"
        return try {
            val res = httpGetWithCookies(apiUrl, apiHdrs)
            val body = res.body.trim()
            if (res.code == 200 && body.startsWith("{")) {
                val detail = JSONObject(body).optJSONObject("aweme_detail")
                if (detail != null && (detail.has("images") || detail.has("video") || detail.has("aweme_id"))) {
                    detail
                } else null
            } else null
        } catch (_: Exception) {
            null
        }
    }

    private fun parseDouyin(url: String): ParseResult {
        return try {
            val mobHeaders = mutableMapOf("User-Agent" to MOBILE_UA)
            val pageRes = httpGetWithCookies(url, mobHeaders)
            val finalUrl = pageRes.finalUrl
            val vidMatch = Regex("/(?:video|note|slides)/(\\d+)").find(finalUrl)
                ?: Regex("(?:item_ids|modal_id|aweme_id)=(\\d+)").find(finalUrl)
                ?: Regex("\"aweme_?[iI]d\"\\s*:\\s*\"(\\d+)\"").find(pageRes.body)

            // 引擎 0a: 优先请求 so.douyin.com 完整详情接口（保留实况图 images[i].video 动态流与高清源）
            // 引擎 0b: 失败时回退至移动端 UA 访问 iesdouyin /share/video/{id}/ 或 /share/note/{id}/ 解析内置 _ROUTER_DATA
            if (vidMatch != null) {
                val vid = vidMatch.groupValues[1]
                fetchDouyinDetailApi(vid, mobHeaders)?.let { detailItem ->
                    buildDouyinParseResult(detailItem, "douyin_$vid", mobHeaders)?.let { return it }
                }
                val shareUrls = if (finalUrl.contains("/note/") || finalUrl.contains("/slides/")) {
                    listOf("https://www.iesdouyin.com/share/note/$vid/", "https://www.iesdouyin.com/share/video/$vid/")
                } else {
                    listOf("https://www.iesdouyin.com/share/video/$vid/", "https://www.iesdouyin.com/share/note/$vid/")
                }
                for (sUrl in shareUrls) {
                    try {
                        val shareRes = httpGetWithCookies(sUrl, mobHeaders)
                        val routerJson = extractJsonVar(shareRes.body, "_ROUTER_DATA")
                        val item = findDouyinPlayNode(routerJson)
                        if (item != null) {
                            val built = buildDouyinParseResult(item, "douyin_$vid", mobHeaders)
                            if (built != null) return built
                        }
                    } catch (_: Exception) {}
                }
            }

            val html = pageRes.body
            val title = Regex("<title>([^<]+)</title>").find(html)?.groupValues?.get(1)?.replace(" - 抖音", "")?.trim() ?: "抖音视频"
            val decoded = try { URLDecoder.decode(html, "UTF-8") } catch (_: Exception) { html }
            val routerOrRender = extractJsonVar(decoded, "_ROUTER_DATA") ?: extractJsonVar(decoded, "RENDER_DATA")
            val htmlItem = findDouyinPlayNode(routerOrRender)
            if (htmlItem != null) {
                val built = buildDouyinParseResult(htmlItem, title, mobHeaders)
                if (built != null) return built
            }
            var cleanPlayUrl = ""
            for (pat in listOf(
                Regex("\"play_addr\":\\{\"uri\":\"[^\"]*\",\"url_list\":\\[\"([^\"]+)\""),
                Regex("\"(https://[^\\s\"'<>]+\\.douyinvod\\.com/[^\\s\"'<>]+)\"")
            )) {
                for (mr in pat.findAll(decoded)) {
                    val ctx = decoded.substring((mr.range.first - 80).coerceAtLeast(0), mr.range.first).lowercase()
                    if (ctx.contains("download_addr") || ctx.contains("downloadaddr")) continue
                    val cand = stripDouyinWatermarkUrl(mr.groupValues[1])
                    if (cand.startsWith("http")) {
                        cleanPlayUrl = cand
                        break
                    }
                }
                if (cleanPlayUrl.isNotEmpty()) break
            }
            if (cleanPlayUrl.isNotEmpty()) {
                ParseResult(true, title, cleanPlayUrl, mediaType = "video", resolution = "1080P", headers = mutableMapOf("User-Agent" to MOBILE_UA, "Referer" to "https://www.douyin.com/"))
            } else {
                ParseResult(false, title = title, error = "NEED_WEBVIEW:抖音当前链接启用了动态 JS 验证")
            }
        } catch (e: Exception) {
            ParseResult(false, error = "抖音解析失败: ${e.message}")
        }
    }

    private fun findTikTokItem(obj: Any?): JSONObject? {
        when (obj) {
            is JSONObject -> {
                val vid = obj.optJSONObject("video")
                if (vid != null && (vid.optString("playAddr").isNotBlank() || vid.optJSONArray("bitrateInfo") != null || obj.optJSONObject("imagePost") != null)) {
                    return obj
                }
                obj.optJSONObject("itemStruct")?.let { return it }
                val keys = obj.keys()
                while (keys.hasNext()) {
                    val found = findTikTokItem(obj.opt(keys.next()))
                    if (found != null) return found
                }
            }
            is JSONArray -> {
                for (i in 0 until obj.length()) {
                    val found = findTikTokItem(obj.opt(i))
                    if (found != null) return found
                }
            }
        }
        return null
    }

    private fun parseTikTok(url: String): ParseResult {
        return try {
            val hdrs = mutableMapOf("User-Agent" to UA, "Referer" to "https://www.tiktok.com/")
            val pageRes = httpGetWithCookies(url, hdrs)
            val html = pageRes.body
            val unesc = unescapeWebHtml(html)
            val title = Regex("<title>([^<]+)</title>", RegexOption.IGNORE_CASE).find(html)?.groupValues?.get(1)
                ?.replace(" | TikTok", "")?.trim()?.ifBlank { "TikTok Video" } ?: "TikTok Video"

            val item = listOf("<script id=\"__UNIVERSAL_DATA_FOR_REHYDRATION__\"", "<script id=\"SIGI_STATE\"", "\"itemInfo\"")
                .firstNotNullOfOrNull { marker -> extractJsonVar(html, marker)?.let { findTikTokItem(it) } }
            if (item != null) {
                val desc = item.optString("desc").trim().ifBlank { title }.replace(Regex("[\\r\\n\\t]+"), " ").take(80)
                val imgPost = item.optJSONObject("imagePost")?.optJSONArray("images")
                if (imgPost != null && imgPost.length() > 0) {
                    val imgs = mutableListOf<Triple<String, String, String>>()
                    for (i in 0 until imgPost.length()) {
                        val ul = imgPost.optJSONObject(i)?.optJSONObject("imageURL")?.optJSONArray("urlList")
                        val u = if (ul != null && ul.length() > 0) stripDouyinWatermarkUrl(ul.optString(0)) else ""
                        if (u.startsWith("http")) imgs.add(Triple(u, "image", ""))
                    }
                    buildGalleryOrFilesResult(imgs, desc, mutableMapOf("User-Agent" to UA, "Referer" to "https://www.tiktok.com/"), "gallery")?.let { return it }
                }
                val video = item.optJSONObject("video")
                if (video != null) {
                    var bestUrl = ""
                    var bestScore = -1L
                    var bestRes = "1080P"
                    val brArr = video.optJSONArray("bitrateInfo")
                    if (brArr != null) {
                        for (i in 0 until brArr.length()) {
                            val br = brArr.optJSONObject(i) ?: continue
                            val pa = br.optJSONObject("PlayAddr") ?: br.optJSONObject("playAddr") ?: continue
                            val ul = pa.optJSONArray("UrlList") ?: pa.optJSONArray("urlList") ?: continue
                            val h = pa.optInt("Height", video.optInt("height", 0))
                            val w = pa.optInt("Width", video.optInt("width", 0))
                            val bRate = br.optLong("Bitrate", br.optLong("bitrate", 0L))
                            val shortSide = if (w > 0 && h > 0) minOf(w, h) else maxOf(w, h)
                            val score = shortSide * 10000000L + bRate
                            for (j in 0 until ul.length()) {
                                val cu = stripDouyinWatermarkUrl(ul.optString(j))
                                if (cu.startsWith("http") && !cu.lowercase().contains("watermark=1") && score > bestScore) {
                                    bestScore = score
                                    bestUrl = cu
                                    if (h > 0) bestRes = "${h}P"
                                    break
                                }
                            }
                        }
                    }
                    if (bestUrl.isBlank()) {
                        val paObj = video.optJSONObject("playAddr")
                        if (paObj != null) {
                            val ul = paObj.optJSONArray("UrlList") ?: paObj.optJSONArray("urlList")
                            if (ul != null) {
                                for (j in 0 until ul.length()) {
                                    val cu = stripDouyinWatermarkUrl(ul.optString(j))
                                    if (cu.startsWith("http") && !cu.lowercase().contains("watermark=1")) {
                                        bestUrl = cu
                                        break
                                    }
                                }
                            }
                        } else {
                            val pa = stripDouyinWatermarkUrl(video.optString("playAddr"))
                            if (pa.startsWith("http")) bestUrl = pa
                        }
                    }
                    if (bestUrl.startsWith("http")) {
                        return ParseResult(
                            success = true,
                            title = desc,
                            url = bestUrl,
                            mediaType = "video",
                            resolution = bestRes,
                            durationSec = video.optInt("duration", 0),
                            coverUrl = video.optString("originCover").ifBlank { video.optString("cover") },
                            headers = mutableMapOf("User-Agent" to UA, "Referer" to "https://www.tiktok.com/")
                        )
                    }
                }
            }
            val mPa = Regex("\"playAddr\"\\s*:\\s*\"(https?://[^\"]+)\"").find(unesc)
            if (mPa != null) {
                return ParseResult(true, title, stripDouyinWatermarkUrl(mPa.groupValues[1]), mediaType = "video", resolution = "1080P", headers = mutableMapOf("User-Agent" to UA, "Referer" to "https://www.tiktok.com/"))
            }
            parseGenericWeb(pageRes.finalUrl, hdrs)
        } catch (e: Exception) {
            ParseResult(false, error = "TikTok 解析失败: ${e.message}")
        }
    }

    internal fun extractYouTubeVideoId(url: String): String {
        val m = Regex("(?:youtu\\.be/|/shorts/|/embed/|/live/|/v/|[?&]v=)([A-Za-z0-9_-]{11})").find(url)
        return m?.groupValues?.getOrNull(1) ?: ""
    }

    private fun parseYouTubeStreamingJson(playerObj: JSONObject, pageUrl: String, clientUa: String): ParseResult? {
        val sd = playerObj.optJSONObject("streamingData") ?: return null
        val vd = playerObj.optJSONObject("videoDetails") ?: JSONObject()
        val title = vd.optString("title").trim().ifBlank { "YouTube Video" }
            .replace(Regex("[\\r\\n\\t]+"), " ").take(90)
        val duration = vd.optString("lengthSeconds").toIntOrNull() ?: 0
        val thumbs = vd.optJSONObject("thumbnail")?.optJSONArray("thumbnails")
        val cover = if (thumbs != null && thumbs.length() > 0) thumbs.optJSONObject(thumbs.length() - 1)?.optString("url") ?: "" else ""

        data class YtTrack(val url: String, val score: Long, val height: Int)
        val vids = mutableListOf<YtTrack>()
        val auds = mutableListOf<YtTrack>()
        val progs = mutableListOf<YtTrack>()

        val af = sd.optJSONArray("adaptiveFormats")
        if (af != null) {
            for (i in 0 until af.length()) {
                val f = af.optJSONObject(i) ?: continue
                val u = f.optString("url").trim()
                if (!u.startsWith("http")) continue
                val mt = f.optString("mimeType").lowercase()
                val br = f.optLong("bitrate", 0L)
                if (mt.startsWith("video/")) {
                    val h = f.optInt("height", 0)
                    val cScore = if (mt.contains("avc1") || mt.contains("video/mp4")) 2L else 1L
                    vids.add(YtTrack(u, h * 100000000L + cScore * 10000000L + br, h))
                } else if (mt.startsWith("audio/")) {
                    val aScore = if (mt.contains("audio/mp4") || mt.contains("mp4a")) 2L else 1L
                    auds.add(YtTrack(u, aScore * 100000000L + br, 0))
                }
            }
        }
        val pf = sd.optJSONArray("formats")
        if (pf != null) {
            for (i in 0 until pf.length()) {
                val f = pf.optJSONObject(i) ?: continue
                val u = f.optString("url").trim()
                if (!u.startsWith("http")) continue
                val h = f.optInt("height", 0)
                val br = f.optLong("bitrate", 0L)
                progs.add(YtTrack(u, h * 10000000L + br, h))
            }
        }
        vids.sortByDescending { it.score }
        auds.sortByDescending { it.score }
        progs.sortByDescending { it.score }

        val hdrs = mutableMapOf("User-Agent" to clientUa, "Referer" to pageUrl)
        if (vids.isNotEmpty() && auds.isNotEmpty()) {
            val bestV = vids.first()
            val bestA = auds.first()
            return ParseResult(
                success = true,
                title = title,
                url = bestV.url,
                audioUrl = bestA.url,
                mediaType = "dual_dash",
                durationSec = duration,
                resolution = if (bestV.height > 0) "${bestV.height}P" else "1080P",
                coverUrl = cover,
                headers = hdrs,
                format = "mp4"
            )
        }
        if (progs.isNotEmpty()) {
            val bestP = progs.first()
            return ParseResult(
                success = true,
                title = title,
                url = bestP.url,
                mediaType = "video",
                durationSec = duration,
                resolution = if (bestP.height > 0) "${bestP.height}P" else "720P",
                coverUrl = cover,
                headers = hdrs,
                format = "mp4"
            )
        }
        return null
    }

    private fun parseYouTube(url: String, extraHeaders: Map<String, String> = emptyMap()): ParseResult {
        val videoId = extractYouTubeVideoId(url)
        if (videoId.isBlank()) {
            return parseGenericWeb(url, mutableMapOf("User-Agent" to UA))
        }
        val ytCookie = mergeCookieStrings(
            extraHeaders["Cookie"],
            readWebViewCookie("https://www.youtube.com"),
            readWebViewCookie("https://m.youtube.com")
        )
        data class ClientSpec(val ua: String, val clientObj: JSONObject)
        val clients = listOf(
            ClientSpec(
                "Mozilla/5.0 (Linux; Android 14; Quest 3) AppleWebKit/537.36 (KHTML, like Gecko) OculusBrowser/36.0.0.0 Chrome/131.0.0.0 VR Safari/537.36",
                JSONObject().apply {
                    put("clientName", "ANDROID_VR")
                    put("clientVersion", "1.60.19")
                    put("osName", "Android")
                    put("osVersion", "14")
                    put("androidSdkVersion", 34)
                    put("hl", "zh-CN")
                    put("gl", "US")
                }
            ),
            ClientSpec(
                "com.google.ios.youtube/19.45.4 (iPhone16,2; U; CPU iOS 18_1_0 like Mac OS X;)",
                JSONObject().apply {
                    put("clientName", "IOS")
                    put("clientVersion", "19.45.4")
                    put("deviceMake", "Apple")
                    put("deviceModel", "iPhone16,2")
                    put("osName", "iPhone")
                    put("osVersion", "18.1.0.22B83")
                    put("hl", "zh-CN")
                    put("gl", "US")
                }
            )
        )
        for (spec in clients) {
            try {
                val payload = JSONObject().apply {
                    put("videoId", videoId)
                    put("context", JSONObject().apply { put("client", spec.clientObj) })
                    put("contentCheckOk", true)
                    put("racyCheckOk", true)
                }
                val reqB = Request.Builder()
                    .url("https://www.youtube.com/youtubei/v1/player?prettyPrint=false")
                    .post(payload.toString().toRequestBody("application/json; charset=utf-8".toMediaType()))
                    .header("User-Agent", spec.ua)
                    .header("Origin", "https://www.youtube.com")
                if (ytCookie.isNotBlank()) reqB.header("Cookie", ytCookie)
                HttpClientProvider.getClient().newCall(reqB.build()).execute().use { resp ->
                    if (resp.isSuccessful) {
                        val raw = resp.body?.string() ?: "{}"
                        parseYouTubeStreamingJson(JSONObject(raw), url, spec.ua)?.let { return it }
                    }
                }
            } catch (_: Exception) {}
        }
        return try {
            val ytHdrs = mutableMapOf("User-Agent" to UA)
            if (ytCookie.isNotBlank()) ytHdrs["Cookie"] = ytCookie
            val pageRes = httpGetWithCookies(url, ytHdrs)
            val obj = extractJsonVar(pageRes.body, "ytInitialPlayerResponse")
            if (obj != null) {
                parseYouTubeStreamingJson(obj, pageRes.finalUrl, UA)?.let { return it }
            }
            parseGenericWeb(pageRes.finalUrl, mutableMapOf("User-Agent" to UA))
        } catch (e: Exception) {
            ParseResult(false, error = "YouTube 解析失败: ${e.message}")
        }
    }

    private fun stripKuaishouWatermarkUrl(rawU: String): String {
        var u = rawU.trim().replace("\\u0026", "&").replace("\\u002F", "/").replace("\\/", "/")
        if (u.startsWith("//")) u = "https:$u"
        try {
            val uri = android.net.Uri.parse(u)
            val qLow = (uri.query ?: "").lowercase()
            if (qLow.contains("watermark=1") || qLow.contains("watermark=true")) {
                val b = uri.buildUpon().clearQuery()
                for (name in uri.queryParameterNames) {
                    val valStr = uri.getQueryParameter(name) ?: ""
                    b.appendQueryParameter(name, if (name.equals("watermark", true)) "0" else valStr)
                }
                u = b.build().toString()
            }
        } catch (_: Exception) {}
        return u
    }

    private fun parseKuaishou(url: String, extraHeaders: Map<String, String> = emptyMap()): ParseResult {
        return try {
            val isWebDetail = listOf("www.kuaishou.com/short-video", "www.kuaishou.com/f/", "/fw/photo/").any { url.lowercase().contains(it) }
            val primaryUa = if (isWebDetail) UA else MOBILE_UA
            val initKsCookie = mergeCookieStrings(
                extraHeaders["Cookie"],
                readWebViewCookie("https://www.kuaishou.com"),
                readWebViewCookie(url)
            )
            val h = mutableMapOf("User-Agent" to primaryUa, "Referer" to "https://www.kuaishou.com/")
            if (initKsCookie.isNotBlank()) h["Cookie"] = initKsCookie
            var pageRes = httpGetWithCookies(url, h)
            var html = pageRes.body
            if (!html.contains("srcNoMark") && !html.contains("photoUrl") && !html.contains("mainMvUrls")) {
                val altUa = if (primaryUa == UA) MOBILE_UA else UA
                val altHdrs = mutableMapOf("User-Agent" to altUa, "Referer" to "https://www.kuaishou.com/")
                if (h["Cookie"]?.isNotBlank() == true) altHdrs["Cookie"] = h["Cookie"]!!
                val altRes = httpGetWithCookies(pageRes.finalUrl.ifBlank { url }, altHdrs)
                if (altRes.body.length > html.length) {
                    html = altRes.body
                    pageRes = altRes
                }
            }
            val finalUrl = pageRes.finalUrl.ifBlank { url }
            val unesc = unescapeWebHtml(html)
            val mCap = Regex("\"(?:caption|shareDesc|title)\"\\s*:\\s*\"([^\"\\\\]{2,120})\"").find(unesc)?.groupValues?.get(1)?.trim()
            val mTitle = Regex("<title>([^<]+)</title>", RegexOption.IGNORE_CASE).find(html)?.groupValues?.get(1)?.split("-")?.firstOrNull()?.trim()
            var title = (mCap?.ifBlank { null } ?: mTitle?.ifBlank { null } ?: "快手视频").replace(Regex("[\\r\\n\\t]+"), " ").take(80)

            var bestUrl = ""
            var bestPrio = -1
            for ((prio, pat) in listOf(
                6 to Regex("\"srcNoMark\"\\s*:\\s*\"(https?:[^\"]+)\""),
                5 to Regex("\"photoUrl\"\\s*:\\s*\"(https?:[^\"]+)\""),
                4 to Regex("\"mainMvUrls\"\\s*:\\s*\\[\\s*\\{[^}]*?\"url\"\\s*:\\s*\"(https?:[^\"]+)\""),
                3 to Regex("\"representation\"\\s*:\\s*\\[[\\s\\S]{0,600}?\"url\"\\s*:\\s*\"(https?:[^\"]+)\""),
                2 to Regex("\"url\"\\s*:\\s*\"(https?://[^\"]*(?:kwaicdn|kwimgs|yximgs)\\.com[^\"]*\\.(?:mp4|m3u8)[^\"]*)\""),
                1 to Regex("\"url\"\\s*:\\s*\"(https?://[^\"]+\\.mp4[^\"]*)\"")
            )) {
                for (m in pat.findAll(unesc)) {
                    val cand = stripKuaishouWatermarkUrl(m.groupValues[1])
                    val low = cand.lowercase()
                    if (!cand.startsWith("http")) continue
                    if (listOf("avatar", "thumb", "poster", "/watermark/", "watermark=1", "ad_video").any { low.contains(it) }) continue
                    val ctx = unesc.substring((m.range.first - 60).coerceAtLeast(0), m.range.first).lowercase()
                    if (ctx.contains("downloadurl")) continue
                    if (prio > bestPrio) {
                        bestPrio = prio
                        bestUrl = cand
                        break
                    }
                }
                if (bestUrl.isNotEmpty() && bestPrio >= 4) break
            }

            if (bestUrl.isEmpty()) {
                val mPid = Regex("/(?:short-video|photo|fw/photo)/([A-Za-z0-9_-]{6,32})").find(finalUrl)
                    ?: Regex("/(?:short-video|photo|fw/photo)/([A-Za-z0-9_-]{6,32})").find(url)
                    ?: Regex("\"photoId\"\\s*:\\s*\"([A-Za-z0-9_-]{6,32})\"").find(unesc)
                if (mPid != null) {
                    val pid = mPid.groupValues[1]
                    try {
                        val payload = JSONObject().apply {
                            put("operationName", "visionVideoDetail")
                            put("variables", JSONObject().apply {
                                put("photoId", pid)
                                put("page", "detail")
                            })
                            put("query", "query visionVideoDetail(\$photoId: String, \$page: String, \$webPageArea: String) { visionVideoDetail(photoId: \$photoId, page: \$page, webPageArea: \$webPageArea) { status type photo { id caption photoUrl h265Url manifest { adaptationSet { representation { url backupUrl } } } } } }")
                        }
                        val ck = listOf(h["Cookie"].orEmpty(), readWebViewCookie(finalUrl), readWebViewCookie("https://www.kuaishou.com/"))
                            .filter { it.isNotBlank() }
                            .joinToString("; ")
                        val reqB = Request.Builder()
                            .url("https://www.kuaishou.com/graphql")
                            .post(payload.toString().toRequestBody("application/json; charset=utf-8".toMediaType()))
                            .header("User-Agent", UA)
                            .header("Referer", finalUrl)
                            .header("Origin", "https://www.kuaishou.com")
                        if (ck.isNotBlank()) reqB.header("Cookie", ck)
                        HttpClientProvider.getClient().newCall(reqB.build()).execute().use { resp ->
                            if (resp.isSuccessful) {
                                val g = JSONObject(resp.body?.string() ?: "{}")
                                val photo = g.optJSONObject("data")?.optJSONObject("visionVideoDetail")?.optJSONObject("photo")
                                if (photo != null) {
                                    photo.optString("caption", "").takeIf { it.isNotBlank() }?.let {
                                        title = it.replace(Regex("[\\r\\n\\t]+"), " ").trim().take(80)
                                    }
                                    val pu = stripKuaishouWatermarkUrl(photo.optString("photoUrl", "").ifBlank { photo.optString("h265Url", "") })
                                    if (pu.startsWith("http")) bestUrl = pu
                                    if (bestUrl.isEmpty()) {
                                        val aset = photo.optJSONObject("manifest")?.optJSONArray("adaptationSet")
                                        val reps = aset?.optJSONObject(0)?.optJSONArray("representation")
                                        val rep0 = reps?.optJSONObject(0)
                                        val ru = stripKuaishouWatermarkUrl(
                                            rep0?.optString("url", "")?.ifBlank { rep0.optJSONArray("backupUrl")?.optString(0) ?: "" }.orEmpty()
                                        )
                                        if (ru.startsWith("http")) bestUrl = ru
                                    }
                                }
                            }
                        }
                    } catch (_: Throwable) {}
                }
            }

            if (bestUrl.isNotEmpty()) {
                ParseResult(true, title, bestUrl, mediaType = if (bestUrl.lowercase().contains(".m3u8")) "m3u8" else "video", resolution = "高清", headers = mutableMapOf("Referer" to "https://www.kuaishou.com/", "User-Agent" to primaryUa))
            } else {
                val atlasObj = extractJsonVar(unesc, "\"atlas\"") ?: extractJsonVar(html, "\"atlas\"")
                val imgList = atlasObj?.optJSONArray("list")
                if (imgList != null && imgList.length() > 0) {
                    val cdnArr = atlasObj.optJSONArray("cdn") ?: atlasObj.optJSONArray("cdnList")
                    val cdnHost = if (cdnArr != null && cdnArr.length() > 0) {
                        cdnArr.optJSONObject(0)?.optString("cdn")?.ifBlank { cdnArr.optString(0) } ?: cdnArr.optString(0)
                    } else ""
                    val ksImgs = mutableListOf<Triple<String, String, String>>()
                    for (i in 0 until imgList.length()) {
                        val p = imgList.optString(i).trim()
                        if (p.isBlank()) continue
                        val u = if (p.startsWith("http")) p else if (cdnHost.isNotBlank()) "https://${cdnHost.trimEnd('/')}/${p.trimStart('/')}" else ""
                        if (u.startsWith("http")) ksImgs.add(Triple(stripKuaishouWatermarkUrl(u), "image", ""))
                    }
                    buildGalleryOrFilesResult(ksImgs, title.ifBlank { "快手图集" }, mutableMapOf("Referer" to "https://www.kuaishou.com/"), "gallery")?.let { return it }
                }
                val lowHtml = html.lowercase()
                if (lowHtml.contains("h5-share/client/assets/") || lowHtml.contains("open-in-browser-line-up")) {
                    return ParseResult(false, title = title, error = "NEED_WEBVIEW:快手当前链接需网页验证或作品已失效")
                }
                parseGenericWeb(pageRes.finalUrl, h)
            }
        } catch (e: Exception) {
            ParseResult(false, error = "快手解析失败: ${e.message}")
        }
    }

    private fun resolveXhsCleanImageUrl(rawU: String, probeCache: MutableMap<String, Boolean>): String {
        val u = rawU.trim().replace("\\u0026", "&").replace("\\u002F", "/").replace("\\/", "/")
        if (!u.startsWith("http")) return ""
        val cleanCand = Regex("!nd_(?:dft|prv)_wlteh_").replace(u, "!nd_dft_wgth_")
        if (cleanCand == u) return u
        val key = cleanCand.substringBefore("?")
        probeCache[key]?.let { return if (it) cleanCand else u }
        val ok = try {
            val req = Request.Builder().url(cleanCand).head().header("Referer", "https://www.xiaohongshu.com/").header("User-Agent", UA).build()
            HttpClientProvider.getClient().newCall(req).execute().use { it.code in 200..299 }
        } catch (_: Exception) { false }
        probeCache[key] = ok
        return if (ok) cleanCand else u
    }

    private fun parseXiaohongshu(url: String, extraHeaders: Map<String, String> = emptyMap()): ParseResult {
        return try {
            val xhsCookie = mergeCookieStrings(
                extraHeaders["Cookie"],
                readWebViewCookie("https://www.xiaohongshu.com"),
                readWebViewCookie(url)
            )
            val h = mutableMapOf(
                "User-Agent" to UA,
                "Referer" to "https://www.xiaohongshu.com/"
            )
            if (xhsCookie.isNotBlank()) h["Cookie"] = xhsCookie
            val pageRes = httpGetWithCookies(url, h)
            val finalUrl = pageRes.finalUrl
            val html = pageRes.body
            val unesc = unescapeWebHtml(html)
            if (finalUrl.contains("/404") || finalUrl.contains("error_code=300031") ||
                html.contains("你访问的页面不见了") || html.contains("当前笔记暂时无法浏览")
            ) {
                return ParseResult(false, title = "小红书笔记", error = "NEED_WEBVIEW:小红书触发访问校验或缺少有效 xsec_token")
            }
            val noteTitle = Regex("<meta[^>]+name=[\"']description[\"'][^>]+content=[\"']([^\"']+)[\"']", RegexOption.IGNORE_CASE).find(html)
                ?.groupValues?.get(1)?.take(60)?.trim()?.ifBlank { "小红书视频" } ?: "小红书视频"
            val xhsTitle = Regex("<title>([^<]+)</title>", RegexOption.IGNORE_CASE).find(html)?.groupValues?.get(1)
                ?.replace("- 小红书", "")?.trim()?.ifBlank { noteTitle } ?: noteTitle
            val probeCache = HashMap<String, Boolean>()

            // 0. 优先解析 window.__INITIAL_STATE__ 的 imageList（同时提取无水印原图与 Live Photo 实况动图视频）
            val initObj = extractJsonVar(unesc, "window.__INITIAL_STATE__")
            if (initObj != null) {
                val structEps = mutableListOf<SeriesEpisode>()
                val seenS = HashSet<String>()
                fun walkXhs(node: Any?) {
                    when (node) {
                        is JSONObject -> {
                            val il = node.optJSONArray("imageList")
                            if (il != null && il.length() > 0) {
                                for (i in 0 until il.length()) {
                                    val imObj = il.optJSONObject(i) ?: continue
                                    val rawIm = imObj.optString("urlDefault").ifBlank { imObj.optString("url") }.ifBlank { imObj.optString("urlPre") }
                                    val cl = if (rawIm.startsWith("http")) resolveXhsCleanImageUrl(rawIm, probeCache) else ""
                                    var liveU = ""
                                    if (imObj.optBoolean("livePhoto", false) || imObj.optJSONObject("stream") != null) {
                                        val st = imObj.optJSONObject("stream")
                                        for (ck in listOf("h264", "h265", "av1")) {
                                            val arr = st?.optJSONArray(ck)
                                            val first = arr?.optJSONObject(0)
                                            val mu = first?.optString("masterUrl")?.ifBlank { first.optJSONArray("backupUrls")?.optString(0) ?: "" }.orEmpty()
                                            if (mu.startsWith("http")) {
                                                liveU = cleanResourceWatermarkUrl(mu)
                                                break
                                            }
                                        }
                                    }
                                    if (liveU.isNotBlank() && seenS.add(liveU)) {
                                        if (cl.isNotBlank()) seenS.add(cl)
                                        structEps.add(
                                            SeriesEpisode(
                                                index = structEps.size + 1,
                                                title = String.format("%s_图%02d_实况图", xhsTitle, i + 1),
                                                pageUrl = liveU,
                                                mediaType = "live_photo",
                                                directUrl = liveU,
                                                coverUrl = cl,
                                                format = "jpg"
                                            )
                                        )
                                    } else if (cl.isNotBlank() && seenS.add(cl)) {
                                        structEps.add(
                                            SeriesEpisode(
                                                index = structEps.size + 1,
                                                title = String.format("%s_图%02d", xhsTitle, i + 1),
                                                pageUrl = cl,
                                                mediaType = "image",
                                                directUrl = cl,
                                                coverUrl = cl,
                                                format = inferUrlExtension(cl, defaultExt = "jpg")
                                            )
                                        )
                                    }
                                }
                                return
                            }
                            val ks = node.keys()
                            while (ks.hasNext()) walkXhs(node.opt(ks.next()))
                        }
                        is JSONArray -> {
                            for (i in 0 until node.length()) walkXhs(node.opt(i))
                        }
                    }
                }
                walkXhs(initObj)
                val liveCnt = structEps.count { it.mediaType == "live_photo" }
                val hasXhsVideoInHtml = Regex("\"originVideoKey\"\\s*:\\s*\"[^\"]+\"").containsMatchIn(unesc) ||
                    Regex("\"masterUrl\"\\s*:\\s*\"https?://[^\"]+xhscdn\\.com/[^\"]+\\.mp4[^\"]*\"", RegexOption.IGNORE_CASE).containsMatchIn(unesc)
                if (structEps.isNotEmpty() && (liveCnt > 0 || !hasXhsVideoInHtml)) {
                    val first = structEps[0]
                    val resLbl = when {
                        liveCnt > 0 && structEps.size == 1 -> "动态实况图"
                        liveCnt > 0 && liveCnt == structEps.size -> "动态实况图共 ${liveCnt} 张"
                        liveCnt > 0 -> "图文共 ${structEps.size} 张 (含 ${liveCnt} 张实况图)"
                        structEps.size > 1 -> "图文共 ${structEps.size} 张"
                        else -> "高清原图"
                    }
                    val seriesObj = if (structEps.size > 1) SeriesInfo(xhsTitle, "gallery", structEps.size, 0, first.coverUrl.ifBlank { first.directUrl }, structEps) else null
                    return ParseResult(
                        success = true,
                        title = xhsTitle,
                        url = first.directUrl,
                        audioUrl = first.audioUrl,
                        mediaType = first.mediaType,
                        resolution = resLbl,
                        coverUrl = first.coverUrl.ifBlank { first.directUrl },
                        format = first.format,
                        headers = mutableMapOf("Referer" to "https://www.xiaohongshu.com/"),
                        series = seriesObj
                    )
                }
            }

            val mMaster = Regex("\"masterUrl\"\\s*:\\s*\"(https?://[^\"]+xhscdn\\.com/[^\"]+\\.mp4[^\"]*)\"", RegexOption.IGNORE_CASE).find(unesc)
            if (mMaster != null) {
                return ParseResult(true, noteTitle, stripKuaishouWatermarkUrl(mMaster.groupValues[1]), mediaType = "video", resolution = "高清", headers = mutableMapOf("Referer" to "https://www.xiaohongshu.com/"))
            }
            val mKey = Regex("\"originVideoKey\"\\s*:\\s*\"([^\"]+)\"").find(unesc)
            if (mKey != null) {
                val key = mKey.groupValues[1].trimStart('/')
                ParseResult(true, noteTitle, "https://sns-video-bd.xhscdn.com/$key", mediaType = "video", resolution = "高清", headers = mutableMapOf("Referer" to "https://www.xiaohongshu.com/"))
            } else {
                val xhsImgs = mutableListOf<Triple<String, String, String>>()
                val seenStems = HashSet<String>()
                for (re in listOf(
                    Regex("\"urlDefault\"\\s*:\\s*\"(https?://[^\"]+(?:xhscdn\\.com|xiaohongshu\\.com)[^\"]+)\"", RegexOption.IGNORE_CASE),
                    Regex("\"url\"\\s*:\\s*\"(https?://[^\"]+(?:xhscdn\\.com|xiaohongshu\\.com)[^\"]+)\"", RegexOption.IGNORE_CASE),
                    Regex("<meta[^>]+(?:name|property)=[\"']og:image[\"'][^>]+content=[\"'](https?://[^\"']+)[\"']", RegexOption.IGNORE_CASE),
                    Regex("\"urlPre\"\\s*:\\s*\"(https?://[^\"]+(?:xhscdn\\.com|xiaohongshu\\.com)[^\"]+)\"", RegexOption.IGNORE_CASE)
                )) {
                    for (m in re.findAll(unesc)) {
                        val u = m.groupValues[1].trim()
                        val low = u.lowercase()
                        if (listOf("avatar", "favicon", "logo", "emoji", "fe-static.xhscdn.com", "/as/v1/", "/as/v2/", "formula-static").any { low.contains(it) }) continue
                        val stem = u.substringBefore("!").substringBefore("?").substringAfterLast("/").ifBlank { u }
                        if (!seenStems.add(stem)) continue
                        val cleanImg = resolveXhsCleanImageUrl(u, probeCache)
                        xhsImgs.add(Triple(cleanImg.ifBlank { u }, "image", ""))
                    }
                }
                buildGalleryOrFilesResult(xhsImgs, xhsTitle, mutableMapOf("Referer" to "https://www.xiaohongshu.com/"), "gallery")?.let { return it }
                parseGenericWeb(pageRes.finalUrl, h)
            }
        } catch (e: Exception) {
            ParseResult(false, error = "小红书解析失败: ${e.message}")
        }
    }

    private fun cleanSiteTitleSuffix(raw: String): String {
        var s = android.text.Html.fromHtml(raw, android.text.Html.FROM_HTML_MODE_LEGACY).toString()
        s = s.replace(Regex("<[^>]+>"), " ").replace(Regex("[\\r\\n\\t]+"), " ").replace(Regex("\\s+"), " ").trim()
        s = s.replace(Regex("^(?:正在播放|当前播放|在线播放|高清观看|免费观看)[:：\\s]*", RegexOption.IGNORE_CASE), "")
        s = s.replace(Regex("\\s*[-_—|]\\s*(?:DPlayer|ckplayer|Artplayer|xgplayer|Aliplayer|网页播放器|H5播放器)\\s*$", RegexOption.IGNORE_CASE), "")
        s = s.replace(Regex("\\s*[-_—|]\\s*(?:Chinese\\s+homemade\\s+video|91\\s*Porn|91视频|国产自拍).*$", RegexOption.IGNORE_CASE), "")
        s = s.replace(Regex("\\s*[-_—|]\\s*(?:在线播放|在线观看|高清在线|免费在线|完整版在线|高清播放|高清观看|国产精品).*$", RegexOption.IGNORE_CASE), "")
        s = s.replace(Regex("\\s+第\\s*\\d+\\s*[集话期章回](?:\\s*[-_—|].*)?$", RegexOption.IGNORE_CASE), "")
        return s.trim()
    }

    private fun extractStreamContextTitles(html: String, streamUrl: String, genericRe: Regex): List<String> {
        if (html.isBlank() || streamUrl.isBlank()) return emptyList()
        val out = mutableListOf<String>()
        try {
            val u = URL(streamUrl)
            val fname = u.path.trimEnd('/').substringAfterLast('/')
            val stem = fname.replace(Regex("\\.[a-z0-9]{1,6}$", RegexOption.IGNORE_CASE), "")
            val tokens = mutableListOf(streamUrl)
            if (u.path.length > 6) tokens.add(u.path)
            if (stem.length >= 6 && !Regex("^(?:index|playlist|master|video|stream|chunklist)$", RegexOption.IGNORE_CASE).matches(stem)) {
                tokens.add(stem)
            }
            for (tk in tokens) {
                val idx = html.indexOf(tk)
                if (idx == -1) continue
                val winStart = maxOf(0, idx - 600)
                val winEnd = minOf(html.length, idx + 600)
                var win = html.substring(winStart, winEnd)
                var localPos = idx - winStart
                val lbrace = win.lastIndexOf('{', localPos.coerceAtMost(win.length - 1).coerceAtLeast(0))
                val rbrace = win.indexOf('}', localPos)
                if (lbrace != -1 && rbrace != -1 && rbrace - lbrace < 900) {
                    win = win.substring(lbrace, rbrace + 1)
                    localPos -= lbrace
                }
                val scored = mutableListOf<Pair<Int, String>>()
                listOf(
                    Regex("[\"'](?:title|video_title|vod_name|name|caption)[\"']\\s*:\\s*[\"']([^\"'\\\\]{2,120})[\"']", RegexOption.IGNORE_CASE),
                    Regex("(?:title|aria-label|data-title|alt)=[\"']([^\"']{2,120})[\"']", RegexOption.IGNORE_CASE),
                    Regex("<h[1-5][^>]*>(.*?)</h[1-5]>", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL))
                ).forEach { pat ->
                    pat.findAll(win).forEach { m ->
                        val cleaned = cleanSiteTitleSuffix(m.groupValues[1])
                        if (cleaned.length >= 2 && !genericRe.matches(cleaned)) {
                            scored.add(kotlin.math.abs(m.range.first - localPos) to cleaned)
                        }
                    }
                }
                scored.sortedBy { it.first }.forEach { (_, cleaned) ->
                    if (!out.contains(cleaned)) out.add(cleaned)
                }
                if (out.isNotEmpty()) break
            }
        } catch (_: Exception) {}
        return out.take(4)
    }

    private fun collectHtmlTitleCandidates(html: String, preferred: List<String> = emptyList(), targetStreamUrl: String = ""): List<String> {
        val cands = mutableListOf<String>()
        val seen = HashSet<String>()
        val genericRe = Regex("^(?:dplayer|ckplayer|artplayer|xgplayer|aliplayer|player|video|iframe|play|mp4|m3u8|media|91porn|chinese\\s+homemade\\s+video|播放器|视频播放|无标题|untitled|index|default|首页|网页视频)$", RegexOption.IGNORE_CASE)

        fun push(raw: String?, splitSuffix: Boolean = true) {
            if (raw.isNullOrBlank()) return
            var s = android.text.Html.fromHtml(raw, android.text.Html.FROM_HTML_MODE_LEGACY).toString()
            s = s.replace(Regex("<[^>]+>"), " ").replace(Regex("[\\r\\n\\t]+"), " ").replace(Regex("\\s+"), " ").trim()
            if (s.length < 2) return
            if (s.length > 110) s = s.substring(0, 108).trim()
            if (genericRe.matches(s)) return
            if (splitSuffix) {
                val cleaned = cleanSiteTitleSuffix(s)
                val seg = (cleaned.ifBlank { s }).split(Regex("\\s*(?:\\||—|–| - | _ )\\s*")).firstOrNull()?.trim().orEmpty()
                if (seg.length in 2 until s.length && !genericRe.matches(seg) && seen.add(seg.lowercase())) {
                    cands.add(seg)
                }
                if (cleaned.length >= 2 && !genericRe.matches(cleaned) && seen.add(cleaned.lowercase())) {
                    cands.add(cleaned)
                }
            }
            if (seen.add(s.lowercase())) cands.add(s)
        }

        preferred.forEach {
            push(it, false)
            push(it, true)
        }
        if (targetStreamUrl.isNotBlank()) {
            extractStreamContextTitles(html, targetStreamUrl, genericRe).forEach { push(it, true) }
        }

        // 高优详情标题容器（适配 91Porn #videodetails h4 / login_register_header / MacCMS 正在播放）
        listOf(
            Regex("<div[^>]+id=[\"']videodetails[\"'][^>]*>.*?<h4[^>]*>(.*?)</h4>", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL)),
            Regex("<h4[^>]+class=[\"'][^\"']*login_register_header[^\"']*[\"'][^>]*>(.*?)</h4>", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL)),
            Regex("<div[^>]+class=[\"'][^\"']*\\btitle\\b[^\"']*[\"'][^>]*>\\s*<li[^>]*>\\s*(?:正在播放|当前播放)[:：]?\\s*(.*?)</li>", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL)),
            Regex("<(?:div|span|p)[^>]+class=[\"'][^\"']*(?:video[-_]?title|vod[-_]?name|detail[-_]?title|post[-_]?title|entry[-_]?title)[^\"']*[\"'][^>]*>(.*?)</(?:div|span|p)>", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL))
        ).forEach { re ->
            re.findAll(html).take(4).forEach { push(it.groupValues[1], true) }
        }

        listOf("og:title", "twitter:title", "name", "title").forEach { key ->
            listOf(
                Regex("<meta[^>]+(?:property|name|itemprop)=[\"']${Regex.escape(key)}[\"'][^>]+content=[\"']([^\"']+)[\"']", RegexOption.IGNORE_CASE),
                Regex("<meta[^>]+content=[\"']([^\"']+)[\"'][^>]+(?:property|name|itemprop)=[\"']${Regex.escape(key)}[\"']", RegexOption.IGNORE_CASE)
            ).forEach { re ->
                re.findAll(html).take(3).forEach { push(it.groupValues[1], true) }
            }
        }

        Regex("<script[^>]+type=[\"']application/ld\\+json[\"'][^>]*>(.*?)</script>", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL))
            .findAll(html).take(4).forEach { m ->
                val rawJson = m.groupValues[1].trim()
                if (rawJson.length in 2..50000) {
                    try {
                        val arr = if (rawJson.startsWith("[")) JSONArray(rawJson) else JSONArray().put(JSONObject(rawJson))
                        for (i in 0 until arr.length()) {
                            val o = arr.optJSONObject(i) ?: continue
                            push(o.optString("headline"), true)
                            push(o.optString("name"), true)
                        }
                    } catch (_: Exception) {}
                }
            }

        listOf(
            Regex("<h1\\b[^>]*>(.*?)</h1>", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL)),
            Regex("<h2\\b[^>]*>(.*?)</h2>", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL)),
            Regex("<h4\\b[^>]*>(.*?)</h4>", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL))
        ).forEach { re ->
            re.findAll(html).take(6).forEach { push(it.groupValues[1], true) }
        }

        Regex("<title[^>]*>(.*?)</title>", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL))
            .find(html)?.groupValues?.get(1)?.let { push(it, true) }

        Regex("<meta[^>]+name=[\"']description[\"'][^>]+content=[\"']([^\"']+)[\"']", RegexOption.IGNORE_CASE)
            .find(html)?.groupValues?.get(1)?.let { desc ->
                val first = desc.trim().split(Regex("[。！？\\n]")).firstOrNull()?.trim().orEmpty()
                if (first.length in 4..60) push(first, false)
            }

        return cands.take(12)
    }

    private fun unescapeWebHtml(html: String): String {
        var s = html
        if (s.contains("strencode2(")) {
            s = Regex("strencode2\\(\\s*[\"']([^\"']{20,4000})[\"']").replace(s) { mr ->
                try {
                    val dec = URLDecoder.decode(mr.groupValues[1], "UTF-8")
                    if (dec.contains("<source") || dec.contains("<video") || dec.contains("http")) dec else mr.value
                } catch (_: Exception) {
                    mr.value
                }
            }
        }
        return s.replace("\\/", "/").replace("\\u002F", "/").replace("\\u002f", "/").replace("\\u0026", "&").replace("&amp;", "&")
    }

    fun parseGenericWeb(url: String, extraHeaders: Map<String, String>): ParseResult {
        return try {
            val hdrs = extraHeaders.toMutableMap()
            val pageRes = httpGetWithCookies(url, hdrs)
            val finalUrl = pageRes.finalUrl
            classifyDirectResource(finalUrl, pageRes.contentType, pageRes.contentDisposition)?.let { directHit ->
                return ParseResult(
                    success = true,
                    title = directHit.baseTitle,
                    url = finalUrl,
                    mediaType = directHit.mediaType,
                    resolution = directHit.resolutionLabel,
                    coverUrl = if (directHit.mediaType == "image") finalUrl else "",
                    format = directHit.ext,
                    headers = mutableMapOf("Referer" to url),
                    titleCandidates = listOf(directHit.baseTitle)
                )
            }
            val html = unwrapBase64DocumentWrite(pageRes.body)
            val unescapedHtml = unescapeWebHtml(html)

            val locTitles = mutableListOf<String>()
            val locStreams = mutableListOf<String>()
            for (sp in AppConfig.getSitePreferences(finalUrl)) {
                if (sp.prefMode == "exclude") continue
                val effVLoc = sp.videoLocator.ifBlank { if (sp.videoPathPrefix.isNotBlank()) "path:${sp.videoPathPrefix}" else "" }
                if (sp.titleLocator.isNotBlank() || effVLoc.isNotBlank()) {
                    var (lt, ls) = AppConfig.extractByLocatorsFromHtml(html, sp.titleLocator, effVLoc)
                    if (lt.isEmpty() && sp.titleLocator.isNotBlank()) {
                        lt = AppConfig.extractByLocatorsFromHtml(unescapedHtml, sp.titleLocator, "").first
                    }
                    if (ls.isEmpty() && effVLoc.isNotBlank()) {
                        ls = AppConfig.extractByLocatorsFromHtml(unescapedHtml, "", effVLoc).second
                    }
                    lt.forEach { if (it.isNotBlank() && it !in locTitles) locTitles.add(it) }
                    ls.forEach { if (it.isNotBlank() && !AppConfig.isExcludedBySitePreferences(finalUrl, it) && it !in locStreams) locStreams.add(it) }
                }
            }

            val p4 = extractPlayerAaaa(html, finalUrl)
            val pref = buildList {
                locTitles.forEach { add(it) }
                if (p4 != null && p4.title.isNotBlank() && p4.title !in this) add(p4.title)
            }
            val titleCandidates = collectHtmlTitleCandidates(html, pref)
            val title = titleCandidates.firstOrNull() ?: "网页视频"
            val seriesInfo = extractGenericSeries(html, finalUrl, title)

            extract91PornInfo(html, unescapedHtml, finalUrl, titleCandidates)?.let { return it }

            if (locStreams.isNotEmpty()) {
                val sortedLoc = locStreams.sortedByDescending { AppConfig.scoreStreamWithSitePreferences(finalUrl, it, title) }
                val bestLoc = sortedLoc.first()
                val cands = collectHtmlTitleCandidates(html, pref, bestLoc)
                return ParseResult(
                    true, cands.firstOrNull() ?: title, bestLoc,
                    mediaType = if (bestLoc.contains(".m3u8", true)) "m3u8" else "video",
                    resolution = "偏好位置优先",
                    headers = mutableMapOf("Referer" to finalUrl),
                    series = seriesInfo,
                    titleCandidates = cands
                )
            }

            p4?.let {
                val cands = collectHtmlTitleCandidates(html, pref, it.url)
                val finalTitle = locTitles.firstOrNull()?.takeIf { t -> t.isNotBlank() } ?: it.title.ifBlank { cands.firstOrNull() ?: title }
                val refinedSeries = if (seriesInfo != null && finalTitle.isNotBlank()) seriesInfo.copy(seriesTitle = finalTitle) else seriesInfo
                return ParseResult(true, finalTitle, it.url, mediaType = it.mediaType, resolution = "高清", coverUrl = it.coverUrl, headers = it.headers, series = refinedSeries, titleCandidates = cands)
            }

            decodeEmbeddedEvPayload(html, finalUrl)?.let { ev ->
                val cands = collectHtmlTitleCandidates(html, pref, ev.url)
                return ParseResult(true, cands.firstOrNull() ?: title, ev.url, mediaType = ev.mediaType, resolution = "高清", headers = ev.headers, series = seriesInfo, titleCandidates = cands)
            }

            val noiseStreamRe = Regex("(?:jads\\.co|juicyads|91selfie|exoclick|exosrv|doubleclick|googleads|popads|preroll|midroll|postroll|/ads?/|bvc_preview|storyboard|/thumb(?:nail)?s?/[-_.a-z0-9]*\\.(?:mp4|webm|m3u8)|preview[-_]?(?:video|clip)|\\.gif\\.mp4)", RegexOption.IGNORE_CASE)

            val m3u8Cands = Regex("[\"'](https?://[^\"'<>\\s]+\\.m3u8(?:\\?[^\"'<>\\s]*)?)[\"']", RegexOption.IGNORE_CASE)
                .findAll(unescapedHtml).map { it.groupValues[1] }
                .filter { !noiseStreamRe.containsMatchIn(it) && !AppConfig.isExcludedBySitePreferences(finalUrl, it, title) }
                .distinct().toList()
            if (m3u8Cands.isNotEmpty()) {
                val su = m3u8Cands.maxByOrNull { AppConfig.scoreStreamWithSitePreferences(finalUrl, it, title) } ?: m3u8Cands.first()
                val cands = collectHtmlTitleCandidates(html, pref, su)
                return ParseResult(true, cands.firstOrNull() ?: title, su, mediaType = "m3u8", resolution = "自适应", headers = mutableMapOf("Referer" to finalUrl), series = seriesInfo, titleCandidates = cands)
            }

            val vidCands = buildList {
                Regex("<(?:video|source)[^>]+(?:src|data-src)=[\"'](https?://[^\"']+)[\"']", RegexOption.IGNORE_CASE).findAll(unescapedHtml).forEach { add(it.groupValues[1]) }
                Regex("property=[\"']og:video(?::url|:secure_url)?[\"'][^>]+content=[\"'](https?://[^\"']+)[\"']", RegexOption.IGNORE_CASE).findAll(unescapedHtml).forEach {
                    val uCand = it.groupValues[1]
                    val pLow = uCand.substringBefore("?").substringBefore("#").lowercase()
                    val isHtmlIframe = pLow.endsWith(".html") || pLow.endsWith(".htm") || pLow.endsWith(".php") || pLow.endsWith(".swf") ||
                        uCand.lowercase().let { l -> l.contains("player.bilibili.com") || l.contains("/embed/") || l.contains("player.html") }
                    if (!isHtmlIframe) add(uCand)
                }
                Regex("[\"'](https?://[^\"'<>\\s]+\\.(?:mp4|webm|mkv|flv)(?:\\?[^\"'<>\\s]*)?)[\"']", RegexOption.IGNORE_CASE).findAll(unescapedHtml).forEach { add(it.groupValues[1]) }
            }.filter {
                !noiseStreamRe.containsMatchIn(it) && !AppConfig.isExcludedBySitePreferences(finalUrl, it, title)
            }.distinct()
            if (vidCands.isNotEmpty()) {
                val su = vidCands.maxByOrNull { AppConfig.scoreStreamWithSitePreferences(finalUrl, it, title) } ?: vidCands.first()
                val cands = collectHtmlTitleCandidates(html, pref, su)
                return ParseResult(true, cands.firstOrNull() ?: title, su, mediaType = "video", resolution = "高清", headers = mutableMapOf("Referer" to finalUrl), series = seriesInfo, titleCandidates = cands)
            }

            val mAud = Regex("<audio[^>]+src=[\"'](https?://[^\"']+)[\"']", RegexOption.IGNORE_CASE).find(html)
                ?: Regex("[\"'](https?://[^\"'<>\\s]+\\.(?:mp3|m4a|aac|flac)(?:\\?[^\"'<>\\s]*)?)[\"']", RegexOption.IGNORE_CASE).find(unescapedHtml)
            if (mAud != null) {
                return ParseResult(true, title, mAud.groupValues[1], mediaType = "audio", resolution = "高音质", headers = mutableMapOf("Referer" to finalUrl), series = seriesInfo, titleCandidates = titleCandidates)
            }

            val mSapi = Regex("var\\s+streamApi\\s*=\\s*[\"']([^\"']+)[\"']").find(html)
            val mVuid = Regex("var\\s+videoUid\\s*=\\s*[\"']([^\"']+)[\"']").find(html)
            if (mSapi != null && mVuid != null) {
                try {
                    val epUid = Regex("var\\s+currentEpisodeUid\\s*=\\s*[\"']([^\"']*)[\"']").find(html)?.groupValues?.get(1).orEmpty()
                    val apiBase = java.net.URI(finalUrl).resolve(mSapi.groupValues[1]).toString()
                    val sep = if (apiBase.contains("?")) "&" else "?"
                    var apiUrl = "$apiBase${sep}video_uid=${java.net.URLEncoder.encode(mVuid.groupValues[1], "UTF-8")}"
                    if (epUid.isNotBlank()) apiUrl += "&episode_uid=${java.net.URLEncoder.encode(epUid, "UTF-8")}"
                    val apiBody = httpGetWithCookies(apiUrl, hdrs, mapOf("Referer" to finalUrl)).body
                    val obj = JSONObject(apiBody)
                    val plist = obj.optJSONArray("playlist")
                    if (plist != null && plist.length() > 0) {
                        val first = plist.getJSONObject(0)
                        val sUrl = first.optString("url")
                        if (sUrl.startsWith("http")) {
                            val uType = first.optString("urlType").lowercase()
                            val mType = if (uType == "m3u8" || sUrl.lowercase().contains(".m3u8") || sUrl.lowercase().contains("/api/hls/")) "m3u8" else "video"
                            return ParseResult(true, title, sUrl, mediaType = mType, resolution = "高清", headers = mutableMapOf("Referer" to finalUrl), series = seriesInfo, titleCandidates = titleCandidates)
                        }
                    }
                } catch (_: Exception) {}
            }

            val resItems = mutableListOf<Triple<String, String, String>>()
            val seenRes = HashSet<String>()
            val skipImgRe = Regex("(?:favicon|logo|icon|avatar|emoji|spacer|blank\\.gif|1x1|/assets/static/|badge|sprite)", RegexOption.IGNORE_CASE)
            val wmImgRe = Regex("(?:tplv-dy-water|watermark=1|is_watermark=1|_wlteh_|/watermark/)", RegexOption.IGNORE_CASE)

            fun pushWebRes(rawU: String, hintType: String, itemTitle: String = "", allowSvg: Boolean = false) {
                val ru = android.text.Html.fromHtml(rawU.trim(), android.text.Html.FROM_HTML_MODE_LEGACY).toString().trim()
                if (ru.isEmpty() || ru.startsWith("data:") || ru.startsWith("javascript:") || ru.startsWith("blob:") || ru.startsWith("#")) return
                val absURaw = try { URL(URL(finalUrl), ru).toString() } catch (_: Exception) { return }
                val absU = cleanResourceWatermarkUrl(absURaw)
                if (!absU.startsWith("http") || !seenRes.add(absU)) return
                val low = absU.lowercase()
                if (hintType == "image" && (skipImgRe.containsMatchIn(low) || (!allowSvg && low.substringBefore("?").endsWith(".svg")))) return
                if (hintType == "image" && wmImgRe.containsMatchIn(low)) return
                val cls = classifyDirectResource(absU)
                val mt = cls?.mediaType ?: hintType.ifBlank { "image" }
                resItems.add(Triple(absU, mt, itemTitle))
            }

            listOf(
                Regex("<meta[^>]+(?:property|name)=[\"'](?:og:image(?::url|:secure_url)?|twitter:image)[\"'][^>]+content=[\"']([^\"']+)[\"']", RegexOption.IGNORE_CASE),
                Regex("<meta[^>]+content=[\"']([^\"']+)[\"'][^>]+(?:property|name)=[\"'](?:og:image(?::url|:secure_url)?|twitter:image)[\"']", RegexOption.IGNORE_CASE)
            ).forEach { re ->
                re.findAll(html).forEach { pushWebRes(it.groupValues[1], "image") }
            }

            Regex("<a\\b[^>]+href=[\"']([^\"'#]+)[\"'][^>]*>(.*?)</a>", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL))
                .findAll(html).forEach { m ->
                    val absHref = try { URL(URL(finalUrl), m.groupValues[1].trim()).toString() } catch (_: Exception) { return@forEach }
                    val cls = classifyDirectResource(absHref)
                    if (cls != null && cls.mediaType in setOf("file", "audio", "video", "image")) {
                        val txt = cleanSiteTitleSuffix(m.groupValues[2]).take(60)
                        pushWebRes(absHref, cls.mediaType, txt, allowSvg = true)
                    }
                }

            for (m in Regex("<(?:source|img)\\b[^>]*?\\bsrcset=[\"']([^\"']+)[\"']", RegexOption.IGNORE_CASE).findAll(unescapedHtml)) {
                val bestSs = pickBestSrcsetUrl(m.groupValues[1])
                if (bestSs.isNotBlank()) pushWebRes(bestSs, "image")
                if (resItems.size >= 100) break
            }

            for (m in Regex("<img\\b[^>]*?(?:data-gif|data-webp|data-zoom-image|data-full|data-original|data-src|data-lazy-src|src)=[\"']([^\"']+)[\"']", RegexOption.IGNORE_CASE).findAll(unescapedHtml)) {
                pushWebRes(m.groupValues[1], "image")
                if (resItems.size >= 100) break
            }

            for (m in Regex("<(?:embed|source)\\b[^>]+src=[\"']([^\"']+)[\"']", RegexOption.IGNORE_CASE).findAll(html)) {
                val absE = try { URL(URL(finalUrl), m.groupValues[1].trim()).toString() } catch (_: Exception) { continue }
                classifyDirectResource(absE)?.let { pushWebRes(absE, it.mediaType, allowSvg = true) }
            }
            for (m in Regex("<object\\b[^>]+data=[\"']([^\"']+)[\"']", RegexOption.IGNORE_CASE).findAll(html)) {
                val absO = try { URL(URL(finalUrl), m.groupValues[1].trim()).toString() } catch (_: Exception) { continue }
                classifyDirectResource(absO)?.let { pushWebRes(absO, it.mediaType, allowSvg = true) }
            }
            for (m in Regex("background(?:-image)?\\s*:\\s*[^;}]*url\\(\\s*[\"']?([^\"')]+)[\"']?\\s*\\)", RegexOption.IGNORE_CASE).findAll(html)) {
                val absBg = try { URL(URL(finalUrl), m.groupValues[1].trim()).toString() } catch (_: Exception) { continue }
                val clsBg = classifyDirectResource(absBg)
                if (clsBg != null && clsBg.mediaType == "image") pushWebRes(absBg, "image")
                if (resItems.size >= 120) break
            }

            if (resItems.isNotEmpty()) {
                val sType = if (resItems.all { it.second == "image" }) "gallery" else "resource_list"
                buildGalleryOrFilesResult(resItems, title, mutableMapOf("Referer" to finalUrl), sType, titleCandidates)?.let { built ->
                    return if (seriesInfo != null && built.series == null) built.copy(series = seriesInfo) else built
                }
            }

            ParseResult(false, title = title, series = seriesInfo, titleCandidates = titleCandidates, error = if (seriesInfo != null) "已识别合集共 ${seriesInfo.total} 集，可选集批量爬取！" else "该网页通过 JS 动态加载内容，点击「在内置浏览器中打开」或等待静默内核提取！")
        } catch (e: Exception) {
            ParseResult(false, error = "网页请求失败: ${e.message}")
        }
    }

    private fun extract91PornInfo(html: String, unescapedHtml: String, pageUrl: String, titleCandidates: List<String>): ParseResult? {
        if (!pageUrl.contains("91porn", true) && !html.contains("videodetails", true)) return null
        val vid = Regex("(?:VID=|vbV\\s*=\\s*|/mp43/|/mp4hd/|/m3u8/)(\\d{5,10})").find(html)?.groupValues?.get(1).orEmpty()
        var durSec = Regex("videoDuration\\s*=\\s*([\\d.]+)").find(html)?.groupValues?.get(1)?.toDoubleOrNull()?.toInt() ?: 0
        if (durSec <= 0) {
            Regex("<span[^>]+class=[\"']video-info-span[\"'][^>]*>\\s*(\\d+):(\\d{2})(?::(\\d{2}))?\\s*</span>")
                .find(html)?.let { m ->
                    durSec = if (m.groupValues[3].isNotEmpty()) {
                        (m.groupValues[1].toIntOrNull() ?: 0) * 3600 + (m.groupValues[2].toIntOrNull() ?: 0) * 60 + (m.groupValues[3].toIntOrNull() ?: 0)
                    } else {
                        (m.groupValues[1].toIntOrNull() ?: 0) * 60 + (m.groupValues[2].toIntOrNull() ?: 0)
                    }
                }
        }
        val adRe = Regex("(?:jads\\.co|juicyads|91selfie|xo4ivo|1rrl4h|l5ass3|rotator|ad_img)", RegexOption.IGNORE_CASE)
        val cands = mutableListOf<String>()
        listOf(
            Regex("<(?:video|source)[^>]+(?:src|data-src)=[\"'](https?://[^\"']+)[\"']", RegexOption.IGNORE_CASE),
            Regex("[\"'](https?://[^\"'<>\\s]+\\.(?:mp4|m3u8)(?:\\?[^\"'<>\\s]*)?)[\"']", RegexOption.IGNORE_CASE)
        ).forEach { re ->
            re.findAll(unescapedHtml).forEach { m ->
                val su = android.text.Html.fromHtml(m.groupValues[1].trim(), android.text.Html.FROM_HTML_MODE_LEGACY).toString().trim()
                if (su.startsWith("http") && !adRe.containsMatchIn(su) && !cands.contains(su)) cands.add(su)
            }
        }
        if (cands.isNotEmpty()) {
            val best = cands.maxByOrNull { su ->
                var sc = AppConfig.scoreStreamWithSitePreferences(pageUrl, su, titleCandidates.firstOrNull() ?: "")
                val low = su.lowercase()
                if (vid.isNotEmpty() && (low.contains("/$vid.mp4") || low.contains("/$vid/"))) sc += 80
                if (low.contains("/mp4hd/") || low.contains("/mp43/") || low.contains("labtcb") || low.contains("killcovid")) sc += 50
                sc
            } ?: cands.first()
            return ParseResult(
                success = true,
                title = titleCandidates.firstOrNull() ?: "91Porn 视频",
                url = best,
                mediaType = if (best.contains(".m3u8", true)) "m3u8" else "video",
                durationSec = durSec,
                resolution = "高清",
                headers = mutableMapOf("Referer" to pageUrl),
                titleCandidates = titleCandidates
            )
        }
        if (html.contains("最新视频仅限登录用户观看") || (html.contains("login.php") && html.contains("signup.php"))) {
            return ParseResult(
                success = false,
                title = titleCandidates.firstOrNull() ?: "91Porn 视频",
                durationSec = durSec,
                titleCandidates = titleCandidates,
                error = "该 91Porn 视频为近期新片（仅限登录用户观看），请在内置浏览器登录后抓取，或在网站偏好中记录直链地址"
            )
        }
        return null
    }

    private fun unwrapBase64DocumentWrite(html: String): String {
        if (!html.contains("document.write")) return html
        val m = Regex("<script[^>]*>\\s*var\\s+[a-zA-Z_]\\w*\\s*=\\s*[\"']([A-Za-z0-9+/=]{200,})[\"']").find(html) ?: return html
        return try {
            var raw = String(Base64.decode(m.groupValues[1], Base64.DEFAULT), Charsets.UTF_8)
            raw = raw.replace("\\/", "/").replace("\\\"", "\"").replace("\\\\", "\\")
            if (raw.startsWith("\"") && raw.endsWith("\"")) raw = raw.substring(1, raw.length - 1)
            raw = Regex("\\\\u([0-9a-fA-F]{4})").replace(raw) { mr -> mr.groupValues[1].toInt(16).toChar().toString() }
            if (raw.contains("<html", true) || raw.contains("player_aaaa") || raw.contains("<a ", true)) raw else html
        } catch (_: Exception) {
            html
        }
    }

    private fun extractPlayerAaaa(html: String, pageUrl: String): ParseResult? {
        val idx = html.indexOf("player_aaaa")
        if (idx == -1) return null
        val start = html.indexOf('{', idx)
        if (start == -1) return null
        var depth = 0
        var inStr = false
        var esc = false
        var end = -1
        for (i in start until minOf(html.length, start + 8000)) {
            val ch = html[i]
            if (esc) { esc = false; continue }
            if (ch == '\\' && inStr) { esc = true; continue }
            if (ch == '"') { inStr = !inStr; continue }
            if (!inStr) {
                if (ch == '{') depth++
                else if (ch == '}') {
                    depth--
                    if (depth == 0) { end = i + 1; break }
                }
            }
        }
        if (end == -1) return null
        return try {
            val obj = JSONObject(html.substring(start, end))
            var vUrl = obj.optString("url", "").trim()
            if (vUrl.isNotEmpty() && !vUrl.startsWith("http") && obj.optInt("encrypt") == 1) {
                vUrl = URLDecoder.decode(vUrl, "UTF-8")
            } else if (vUrl.isNotEmpty() && !vUrl.startsWith("http") && obj.optInt("encrypt") == 2) {
                vUrl = URLDecoder.decode(String(Base64.decode(vUrl, Base64.DEFAULT), Charsets.UTF_8), "UTF-8")
            }
            if (vUrl.startsWith("http")) {
                val vod = obj.optJSONObject("vod_data")
                val u = URL(pageUrl)
                ParseResult(
                    success = true,
                    title = vod?.optString("vod_name", "")?.trim() ?: "",
                    url = vUrl,
                    mediaType = if (vUrl.lowercase().contains("m3u8")) "m3u8" else "video",
                    coverUrl = vod?.optString("vod_pic", "")?.trim() ?: "",
                    headers = mutableMapOf("Referer" to pageUrl, "Origin" to "${u.protocol}://${u.host}")
                )
            } else null
        } catch (_: Exception) {
            null
        }
    }

    private fun decodeEmbeddedEvPayload(html: String, pageUrl: String): ParseResult? {
        val m = Regex("ev:.*?\\{d:\\s*[\"']([^\"']+)[\"']\\s*,\\s*k:\\s*(\\d+)\\}").find(html) ?: return null
        return try {
            val rawBytes = Base64.decode(m.groupValues[1], Base64.DEFAULT)
            val shiftK = m.groupValues[2].toInt()
            val sb = StringBuilder(rawBytes.size)
            for (b in rawBytes) {
                sb.append(((b.toInt() and 0xFF) - shiftK).toChar())
            }
            val obj = JSONObject(sb.toString())
            val vUrl = obj.optString("videoUrl").ifBlank { obj.optString("url") }.trim()
            if (vUrl.isNotEmpty()) {
                val absUrl = URL(URL(pageUrl), vUrl).toString()
                val u = URL(pageUrl)
                ParseResult(
                    success = true,
                    url = absUrl,
                    mediaType = if (absUrl.lowercase().contains("hls") || absUrl.lowercase().contains("m3u8")) "m3u8" else "video",
                    headers = mutableMapOf("Referer" to pageUrl, "Origin" to "${u.protocol}://${u.host}")
                )
            } else null
        } catch (_: Exception) {
            null
        }
    }

    private fun extractGenericSeries(html: String, baseUrl: String, pageTitle: String): SeriesInfo? {
        return try {
            val baseUri = URL(baseUrl)
            val baseHost = baseUri.host.lowercase()
            val basePath = baseUri.path.trimEnd('/')
            val pathPrefix = basePath.replace(Regex("\\d+(?=(?:\\.[a-z]+)?$)"), "")

            val anchorRe = Regex("<a\\b[^>]*?href=(?:[\"']([^\"'#]+)[\"']|([^\\s>\"'#]+))[^>]*>(.*?)</a>", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL))
            val epLabelRe = Regex("(第\\s*\\d+\\s*[集话期章讲节课部回]|EP?\\s*\\d+|P\\d+|^\\d{1,3}$|^(?:集|话|期|课)\\s*\\d+|番外|先导|预告|全集)", RegexOption.IGNORE_CASE)
            val noiseRe = Regex("(次觀看|次观看|views|已完結|已完结|全\\s*\\d+\\s*集)", RegexOption.IGNORE_CASE)
            val actionPrefixRe = Regex("^(?:從|从|立即|开始|開始|观看|觀看|正在).*?(?:開始|开始|播放|观看|觀看)$|^(?:上一集|下一集|播放|正在播放)$", RegexOption.IGNORE_CASE)

            data class Cand(var title: String, val url: String, val isEpText: Boolean, val isSamePattern: Boolean)
            val cands = mutableListOf<Cand>()
            val seenIdx = mutableMapOf<String, Int>()

            for (m in anchorRe.findAll(html)) {
                val rawHref = (m.groupValues[1].ifEmpty { m.groupValues[2] }).trim()
                if (rawHref.isEmpty() || rawHref.startsWith("javascript:") || rawHref.startsWith("mailto:") || rawHref.startsWith("tel:")) continue
                val cleanText = m.groupValues[3].replace(Regex("<[^>]+>"), " ").replace(Regex("\\s+"), " ").trim()
                if (cleanText.isEmpty() || cleanText.length > 50 || noiseRe.containsMatchIn(cleanText)) continue

                val absUrl = try { URL(baseUri, rawHref).toString() } catch (_: Exception) { continue }
                val uAbs = try { URL(absUrl) } catch (_: Exception) { continue }
                if (!uAbs.host.equals(baseHost, true)) continue

                val absPath = uAbs.path.trimEnd('/')
                val isEpText = epLabelRe.containsMatchIn(cleanText)
                val isSamePattern = pathPrefix.length > 3 && absPath.startsWith(pathPrefix) && absPath != pathPrefix

                if (isEpText || isSamePattern) {
                    val existIdx = seenIdx[absUrl]
                    if (existIdx != null) {
                        val old = cands[existIdx]
                        if (actionPrefixRe.matches(old.title) && !actionPrefixRe.matches(cleanText)) {
                            old.title = cleanText
                        }
                        continue
                    }
                    seenIdx[absUrl] = cands.size
                    cands.add(Cand(cleanText, absUrl, isEpText, isSamePattern))
                }
            }

            val samePat = cands.filter { it.isSamePattern }
            val pool = if (samePat.size >= 2) samePat else cands.filter { it.isEpText }
            if (pool.size < 2) return null

            var curIdx = 0
            val eps = pool.take(150).mapIndexed { i, c ->
                if (c.url == baseUrl) curIdx = i
                SeriesEpisode(index = i + 1, title = c.title, pageUrl = c.url)
            }
            val cleanSeriesTitle = pageTitle.replace(Regex("\\s*[-_|—].*$"), "").trim().ifEmpty { "同系列合集" }
            SeriesInfo(cleanSeriesTitle, "web_series", eps.size, curIdx, baseUrl, eps)
        } catch (_: Exception) {
            null
        }
    }

    fun submitSeriesDownloads(
        context: Context,
        episodes: List<SeriesEpisode>,
        seriesTitle: String,
        createSubDir: Boolean,
        addPrefix: Boolean,
        extraHeaders: Map<String, String>,
        onStatus: (String) -> Unit
    ) {
        val seriesBase = seriesTitle.replace(Regex("[\\\\/*?:\"<>|]"), "_").trim().take(50)
        val safeSubDir = if (createSubDir) seriesBase else ""
        CoroutineScope(Dispatchers.IO).launch {
            var okCount = 0
            episodes.forEachIndexed { idx, ep ->
                val epClean = ep.title.replace(Regex("[\\\\/*?:\"<>|]"), "_").trim()
                val hasNumPrefix = Regex("^(?:0?${ep.index}(?:[\\s._\\-]|$)|第\\s*0?${ep.index}\\s*[集话期章节讲回])").containsMatchIn(epClean)
                val title = if (seriesBase.isNotBlank() && !epClean.contains(seriesBase, ignoreCase = true)) {
                    val epSuffix = if (addPrefix && !hasNumPrefix) String.format("%02d_%s", ep.index, epClean) else epClean
                    "$seriesBase - $epSuffix"
                } else {
                    val prefix = if (addPrefix && !hasNumPrefix) String.format("%02d_", ep.index) else ""
                    "$prefix$epClean"
                }.trim()
                withContext(Dispatchers.Main) {
                    onStatus("正在解析 (${idx + 1}/${episodes.size}): $title")
                }

                val biliHeaders = mutableMapOf(
                    "Referer" to "https://www.bilibili.com/",
                    "Origin" to "https://www.bilibili.com",
                    "User-Agent" to UA
                ).apply {
                    mergeCookieStrings(extraHeaders["Cookie"], readWebViewCookie("https://www.bilibili.com")).takeIf { it.isNotBlank() }?.let { put("Cookie", it) }
                }

                val res: ParseResult = when {
                    ep.directUrl.isNotBlank() -> {
                        val cleanDirect = cleanResourceWatermarkUrl(ep.directUrl)
                        val cleanAud = if (ep.audioUrl.isNotBlank()) cleanResourceWatermarkUrl(ep.audioUrl) else ""
                        val cleanCover = if (ep.coverUrl.isNotBlank()) cleanResourceWatermarkUrl(ep.coverUrl) else ""
                        val directHdrs = HashMap(extraHeaders)
                        if (directHdrs["User-Agent"].isNullOrBlank()) {
                            directHdrs["User-Agent"] = UA
                        }
                        if (directHdrs["Referer"].isNullOrBlank() && ep.pageUrl.isNotBlank() && ep.pageUrl != cleanDirect) {
                            directHdrs["Referer"] = ep.pageUrl
                        }
                        ParseResult(
                            success = true,
                            title = title,
                            url = cleanDirect,
                            audioUrl = cleanAud,
                            mediaType = ep.mediaType,
                            durationSec = ep.durationSec,
                            resolution = if (ep.mediaType == "live_photo") "动态实况图" else (if (ep.mediaType == "image") "原图" else "高清"),
                            coverUrl = cleanCover,
                            format = ep.format,
                            headers = directHdrs
                        )
                    }
                    ep.audioSid > 0L -> {
                        ensureBiliSessionCookies(biliHeaders)
                        val aUrl = fetchBiliAudioStream(ep.audioSid, biliHeaders)
                        if (aUrl.isNotBlank()) ParseResult(true, title, aUrl, "", "audio", ep.durationSec, "高品质音频", headers = HashMap(biliHeaders))
                        else parseVideoUrl(ep.pageUrl, extraHeaders)
                    }
                    (ep.bvid.isNotBlank() || (ep.isPgc && ep.epId > 0L)) && ep.cid > 0L -> {
                        ensureBiliSessionCookies(biliHeaders)
                        val stream = fetchBiliPlayUrl(ep.bvid, ep.cid, biliHeaders, ep.isPgc, ep.epId)
                        if (stream != null) {
                            ParseResult(true, title, stream.first, stream.second, if (stream.second.isNotBlank()) "bili_dash" else "video", ep.durationSec, stream.third, headers = HashMap(biliHeaders))
                        } else {
                            parseVideoUrl(ep.pageUrl, extraHeaders)
                        }
                    }
                    else -> parseVideoUrl(ep.pageUrl, extraHeaders)
                }

                if (res.success && res.url.isNotBlank()) {
                    val mergedHeaders = HashMap(extraHeaders).apply { putAll(res.headers) }
                    if (ep.pageUrl.isNotBlank() && ep.pageUrl != res.url && !mergedHeaders.containsKey("Referer")) {
                        mergedHeaders["Referer"] = ep.pageUrl
                    }
                    val task = DownloadTask(
                        id = UUID.randomUUID().toString().take(8),
                        title = title,
                        url = res.url,
                        audioUrl = res.audioUrl,
                        coverUrl = res.coverUrl.ifBlank { ep.coverUrl },
                        pageUrl = ep.pageUrl,
                        mediaType = res.mediaType,
                        resolution = res.resolution,
                        durationSec = ep.durationSec,
                        subDir = safeSubDir,
                        headers = mergedHeaders,
                        targetFormat = if (res.mediaType == "live_photo") "jpg" else ""
                    )
                    TaskManager.addTask(context, task, autoStart = true)
                    okCount++
                }
                delay(200)
            }
            withContext(Dispatchers.Main) {
                onStatus("已加入下载队列: 成功 $okCount / ${episodes.size} 项")
            }
        }
    }
}
