package com.starstream.downloader.core

import android.content.Context
import android.media.MediaMetadataRetriever
import com.arthenica.ffmpegkit.FFmpegKit
import com.arthenica.ffmpegkit.FFmpegKitConfig
import com.arthenica.ffmpegkit.ReturnCode
import okhttp3.FormBody
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject
import org.xmlpull.v1.XmlPullParser
import org.xmlpull.v1.XmlPullParserFactory
import java.io.ByteArrayInputStream
import java.io.File
import java.io.StringReader
import java.net.URL
import java.util.Locale
import java.util.zip.GZIPInputStream
import java.util.zip.Inflater
import java.util.zip.InflaterInputStream
import kotlin.math.ceil
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/**
 * Android 端弹幕爬取、ASS 排版生成与 FFmpegKit 视频烧录/无损封装引擎
 * 原生支持 B站 (Protobuf seg.so + XML)、AcFun、DPlayer JSON 与本地 XML/ASS。
 */
object DanmakuEngine {

    data class DanmakuItem(
        val timeSec: Double,
        val mode: Int = 1,       // 1/2/3=滚动, 4=底部, 5=顶部, 6=逆向滚动
        val fontSize: Int = 25,
        val color: Int = 0xFFFFFF,
        val timestamp: Long = 0L,
        val text: String,
        val dmid: String = ""
    )

    data class CrawlResult(
        val items: List<DanmakuItem>,
        val cid: Long,
        val title: String
    )

    private const val UA =
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

    private fun httpGetBytes(url: String, headers: Map<String, String> = emptyMap()): ByteArray {
        val reqB = Request.Builder()
            .url(url)
            .header("User-Agent", UA)
            .header("Accept", "*/*")
        if (url.contains("bilibili.com") || url.contains("b23.tv")) {
            reqB.header("Referer", "https://www.bilibili.com/")
        } else if (url.contains("acfun.cn")) {
            reqB.header("Referer", "https://www.acfun.cn/")
        }
        headers.forEach { (k, v) -> if (k.isNotBlank() && v.isNotBlank()) reqB.header(k, v) }
        HttpClientProvider.getClient().newCall(reqB.build()).execute().use { resp ->
            if (!resp.isSuccessful) error("HTTP ${resp.code}")
            val raw = resp.body?.bytes() ?: ByteArray(0)
            val enc = (resp.header("Content-Encoding") ?: "").lowercase(Locale.ROOT)
            return when (enc) {
                "gzip" -> GZIPInputStream(ByteArrayInputStream(raw)).use { it.readBytes() }
                "deflate" -> try {
                    InflaterInputStream(ByteArrayInputStream(raw), Inflater(true)).use { it.readBytes() }
                } catch (_: Throwable) {
                    InflaterInputStream(ByteArrayInputStream(raw), Inflater(false)).use { it.readBytes() }
                }
                else -> raw
            }
        }
    }

    // ── Protobuf Wire Decoder for Bilibili seg.so ─────────────────────────

    private fun readVarint(buf: ByteArray, start: Int): Pair<Long, Int> {
        var res = 0L
        var shift = 0
        var pos = start
        while (pos < buf.size) {
            val b = buf[pos++].toInt() and 0xFF
            res = res or ((b and 0x7F).toLong() shl shift)
            if ((b and 0x80) == 0) return res to pos
            shift += 7
            if (shift > 70) break
        }
        return res to pos
    }

    private fun skipField(buf: ByteArray, pos: Int, wireType: Int): Int {
        return when (wireType) {
            0 -> readVarint(buf, pos).second
            1 -> pos + 8
            2 -> {
                val (ln, p2) = readVarint(buf, pos)
                p2 + ln.toInt()
            }
            5 -> pos + 4
            else -> buf.size
        }
    }

    private fun decodeElem(bytes: ByteArray): DanmakuItem? {
        var pos = 0
        var dmid = ""
        var progressMs = 0L
        var mode = 1
        var fontSize = 25
        var color = 0xFFFFFF
        var content = ""
        var ctime = 0L

        while (pos < bytes.size) {
            val (tag, nextPos) = readVarint(bytes, pos)
            pos = nextPos
            val fNum = (tag ushr 3).toInt()
            val wType = (tag and 0x07).toInt()
            when {
                fNum == 1 && wType == 0 -> {
                    val (v, p2) = readVarint(bytes, pos)
                    if (dmid.isEmpty()) dmid = v.toString()
                    pos = p2
                }
                fNum == 2 && wType == 0 -> {
                    val (v, p2) = readVarint(bytes, pos)
                    progressMs = v
                    pos = p2
                }
                fNum == 3 && wType == 0 -> {
                    val (v, p2) = readVarint(bytes, pos)
                    mode = v.toInt()
                    pos = p2
                }
                fNum == 4 && wType == 0 -> {
                    val (v, p2) = readVarint(bytes, pos)
                    fontSize = v.toInt()
                    pos = p2
                }
                fNum == 5 && wType == 0 -> {
                    val (v, p2) = readVarint(bytes, pos)
                    color = (v and 0xFFFFFFL).toInt()
                    pos = p2
                }
                fNum == 7 && wType == 2 -> {
                    val (ln, p2) = readVarint(bytes, pos)
                    val end = (p2 + ln.toInt()).coerceAtMost(bytes.size)
                    content = String(bytes, p2, end - p2, Charsets.UTF_8)
                    pos = end
                }
                fNum == 8 && wType == 0 -> {
                    val (v, p2) = readVarint(bytes, pos)
                    ctime = v
                    pos = p2
                }
                fNum == 12 && wType == 2 -> {
                    val (ln, p2) = readVarint(bytes, pos)
                    val end = (p2 + ln.toInt()).coerceAtMost(bytes.size)
                    dmid = String(bytes, p2, end - p2, Charsets.UTF_8)
                    pos = end
                }
                else -> pos = skipField(bytes, pos, wType)
            }
        }
        val txt = content.trim()
        if (txt.isEmpty()) return null
        return DanmakuItem(
            timeSec = max(0.0, progressMs / 1000.0),
            mode = if (mode in 1..6) mode else 1,
            fontSize = if (fontSize > 0) fontSize else 25,
            color = color and 0xFFFFFF,
            timestamp = ctime,
            text = txt,
            dmid = dmid
        )
    }

    fun parseBiliSegProtobuf(payload: ByteArray): List<DanmakuItem> {
        val out = mutableListOf<DanmakuItem>()
        var pos = 0
        while (pos < payload.size) {
            val (tag, p2) = readVarint(payload, pos)
            pos = p2
            val fNum = (tag ushr 3).toInt()
            val wType = (tag and 0x07).toInt()
            if (fNum == 1 && wType == 2) {
                val (ln, p3) = readVarint(payload, pos)
                val end = (p3 + ln.toInt()).coerceAtMost(payload.size)
                decodeElem(payload.copyOfRange(p3, end))?.let { out.add(it) }
                pos = end
            } else {
                pos = skipField(payload, pos, wType)
            }
        }
        return out
    }

    fun parseXml(xmlText: String): List<DanmakuItem> {
        val out = mutableListOf<DanmakuItem>()
        val clean = xmlText.replace(Regex("[\\x00-\\x08\\x0b\\x0c\\x0e-\\x1f]"), "")
        try {
            val factory = XmlPullParserFactory.newInstance()
            val parser = factory.newPullParser()
            parser.setInput(StringReader(clean))
            var ev = parser.eventType
            while (ev != XmlPullParser.END_DOCUMENT) {
                if (ev == XmlPullParser.START_TAG && parser.name == "d") {
                    val pAttr = parser.getAttributeValue(null, "p") ?: ""
                    val txt = try { parser.nextText() } catch (_: Throwable) { "" }.trim()
                    if (txt.isNotEmpty() && pAttr.isNotEmpty()) {
                        val parts = pAttr.split(",")
                        val tSec = parts.getOrNull(0)?.toDoubleOrNull()?.coerceAtLeast(0.0) ?: 0.0
                        val mode = parts.getOrNull(1)?.toDoubleOrNull()?.toInt() ?: 1
                        val fSize = parts.getOrNull(2)?.toDoubleOrNull()?.toInt() ?: 25
                        val col = ((parts.getOrNull(3)?.toLongOrNull() ?: 0xFFFFFFL) and 0xFFFFFFL).toInt()
                        val ts = parts.getOrNull(4)?.toLongOrNull() ?: 0L
                        val dmid = parts.getOrNull(7) ?: ""
                        out.add(DanmakuItem(tSec, if (mode in 1..6) mode else 1, if (fSize > 0) fSize else 25, col, ts, txt, dmid))
                    }
                }
                ev = parser.next()
            }
        } catch (_: Throwable) {
        }
        return out.sortedBy { it.timeSec }
    }

    fun parseJson(jsonText: String): List<DanmakuItem> {
        val out = mutableListOf<DanmakuItem>()
        val trimmed = jsonText.trim()
        val arr: JSONArray = when {
            trimmed.startsWith("[") -> JSONArray(trimmed)
            trimmed.startsWith("{") -> JSONObject(trimmed).optJSONArray("data") ?: JSONArray()
            else -> JSONArray()
        }
        for (i in 0 until arr.length()) {
            val item = arr.opt(i)
            if (item is JSONArray && item.length() >= 5) {
                val tSec = item.optDouble(0, 0.0).coerceAtLeast(0.0)
                val mRaw = item.optInt(1, 0)
                val mode = when (mRaw) { 1 -> 5; 2 -> 4; else -> 1 }
                val colStr = item.optString(2, "#ffffff")
                val col = if (colStr.startsWith("#")) colStr.substring(1).toIntOrNull(16) ?: 0xFFFFFF
                else item.optInt(2, 0xFFFFFF)
                val txt = item.optString(4, "").trim()
                if (txt.isNotEmpty()) out.add(DanmakuItem(tSec, mode, 25, col and 0xFFFFFF, 0L, txt))
            } else if (item is JSONObject) {
                val txt = item.optString("body", item.optString("content", item.optString("text", ""))).trim()
                if (txt.isNotEmpty()) {
                    val tSec = if (item.has("position")) item.optDouble("position", 0.0) / 1000.0
                    else item.optDouble("time", item.optDouble("progress", 0.0))
                    val mode = item.optInt("mode", 1)
                    val col = item.optInt("color", 0xFFFFFF) and 0xFFFFFF
                    out.add(DanmakuItem(max(0.0, tSec), if (mode in 1..6) mode else 1, 25, col, 0L, txt, item.optString("danmakuId", "")))
                }
            }
        }
        return out.sortedBy { it.timeSec }
    }

    fun crawlAuto(source: String, explicitCid: Long = 0L, headers: Map<String, String> = emptyMap()): CrawlResult {
        val raw = source.trim()
        if (raw.isEmpty() && explicitCid <= 0L) error("请填写视频网址、BV号、CID 或本地弹幕文件路径")

        val localFile = File(raw)
        if (raw.isNotEmpty() && localFile.isFile) {
            val txt = localFile.readText(Charsets.UTF_8)
            val items = if (localFile.extension.equals("json", true)) parseJson(txt) else parseXml(txt)
            return CrawlResult(items, 0L, localFile.nameWithoutExtension)
        }

        val lower = raw.lowercase(Locale.ROOT)
        if (explicitCid > 0L || lower.contains("bilibili.com") || lower.contains("b23.tv") ||
            Regex("\\bBV[0-9A-Za-z]{10}\\b").containsMatchIn(raw) || Regex("^av\\d+$", RegexOption.IGNORE_CASE).matches(raw) ||
            Regex("^\\d{6,14}$").matches(raw)
        ) {
            return crawlBilibili(raw, explicitCid, headers)
        }

        if (lower.contains("acfun.cn") || Regex("^ac\\d+$", RegexOption.IGNORE_CASE).matches(raw)) {
            return crawlAcFun(raw, headers)
        }

        if (raw.startsWith("http://") || raw.startsWith("https://")) {
            val text = String(httpGetBytes(raw, headers), Charsets.UTF_8)
            val tr = text.trimStart()
            if (tr.startsWith("{") || tr.startsWith("[")) {
                return CrawlResult(parseJson(text), 0L, "json_danmaku")
            }
            if (text.contains("<d ") && text.contains("p=")) {
                return CrawlResult(parseXml(text), 0L, "xml_danmaku")
            }
            val xmlMatch = Regex("""https?://[^\s"'<>]+?(?:danmaku|comment)[^\s"'<>]*?\.(?:xml|json)[^\s"'<>]*""", RegexOption.IGNORE_CASE).find(text)
            if (xmlMatch != null) return crawlAuto(xmlMatch.value, 0L, headers)
            error("未在该网址发现支持的弹幕接口（原生支持 B站、AcFun、DPlayer JSON 与 XML/ASS）")
        }

        error("无法识别的弹幕来源")
    }

    private fun crawlBilibili(urlOrId: String, explicitCid: Long, headers: Map<String, String>): CrawlResult {
        var resolvedUrl = urlOrId
        if (resolvedUrl.contains("b23.tv/")) {
            try {
                val req = Request.Builder().url(resolvedUrl).header("User-Agent", UA).build()
                HttpClientProvider.getClient().newCall(req).execute().use { r -> resolvedUrl = r.request.url.toString() }
            } catch (_: Throwable) {}
        }

        var cid = explicitCid
        var durationSec = 0
        var title = "bilibili_danmaku"

        val mComment = Regex("(?:comment\\.bilibili\\.com/|oid=)(\\d+)").find(resolvedUrl)
        if (cid <= 0L && mComment != null) cid = mComment.groupValues[1].toLongOrNull() ?: 0L
        if (cid <= 0L && Regex("^\\d{6,14}$").matches(resolvedUrl)) cid = resolvedUrl.toLongOrNull() ?: 0L

        val pIdx = Regex("[?&]p=(\\d+)").find(resolvedUrl)?.groupValues?.get(1)?.toIntOrNull()?.coerceAtLeast(1) ?: 1
        if (cid <= 0L) {
            val mEp = Regex("/ep(\\d+)").find(resolvedUrl)
            val mSs = Regex("/ss(\\d+)").find(resolvedUrl)
            if (mEp != null || mSs != null) {
                val param = if (mEp != null) "ep_id=${mEp.groupValues[1]}" else "season_id=${mSs!!.groupValues[1]}"
                try {
                    val obj = JSONObject(String(httpGetBytes("https://api.bilibili.com/pgc/view/web/season?$param", headers), Charsets.UTF_8))
                    val eps = obj.optJSONObject("result")?.optJSONArray("episodes")
                    if (eps != null && eps.length() > 0) {
                        var target = eps.getJSONObject(0)
                        if (mEp != null) {
                            for (i in 0 until eps.length()) {
                                val ep = eps.getJSONObject(i)
                                if (ep.optString("id") == mEp.groupValues[1]) { target = ep; break }
                            }
                        }
                        cid = target.optLong("cid", 0L)
                        durationSec = (target.optLong("duration", 0L) / 1000L).toInt()
                        title = target.optString("share_copy", target.optString("long_title", title))
                    }
                } catch (_: Throwable) {}
            }
        }

        if (cid <= 0L) {
            val mBv = Regex("(BV[0-9A-Za-z]{10})").find(resolvedUrl)
            val mAv = Regex("\\bav(\\d+)\\b", RegexOption.IGNORE_CASE).find(resolvedUrl)
            if (mBv != null || mAv != null) {
                val q = if (mBv != null) "bvid=${mBv.groupValues[1]}" else "aid=${mAv!!.groupValues[1]}"
                val obj = JSONObject(String(httpGetBytes("https://api.bilibili.com/x/web-interface/view?$q", headers), Charsets.UTF_8))
                val d = obj.optJSONObject("data") ?: JSONObject()
                title = d.optString("title", title)
                durationSec = d.optInt("duration", 0)
                val pages = d.optJSONArray("pages")
                if (pages != null && pages.length() > 0) {
                    val page = pages.getJSONObject(min(pIdx - 1, pages.length() - 1))
                    cid = page.optLong("cid", d.optLong("cid", 0L))
                    durationSec = page.optInt("duration", durationSec)
                } else {
                    cid = d.optLong("cid", 0L)
                }
            }
        }

        if (cid <= 0L) error("未能解析出 B站 视频 CID，请核对链接或直接输入 CID")

        val maxSegs = if (durationSec > 0) max(1, min(30, ceil(durationSec / 360.0).toInt())) else 20
        val seen = HashSet<String>()
        val items = mutableListOf<DanmakuItem>()
        var segFailed = false

        for (segIdx in 1..maxSegs) {
            try {
                val raw = httpGetBytes("https://api.bilibili.com/x/v2/dm/web/seg.so?type=1&oid=$cid&segment_index=$segIdx", headers)
                if (raw.size < 4) break
                val chunk = parseBiliSegProtobuf(raw)
                if (chunk.isEmpty() && durationSec <= 0) break
                for (dm in chunk) {
                    val k = dm.dmid.ifEmpty { String.format(Locale.US, "%.2f:%s", dm.timeSec, dm.text) }
                    if (seen.add(k)) items.add(dm)
                }
            } catch (_: Throwable) {
                if (segIdx == 1) segFailed = true
                break
            }
        }

        if (items.isEmpty() || segFailed) {
            for (xmlUrl in listOf("https://comment.bilibili.com/$cid.xml", "https://api.bilibili.com/x/v1/dm/list.so?oid=$cid")) {
                try {
                    val xmlStr = String(httpGetBytes(xmlUrl, headers), Charsets.UTF_8)
                    val parsed = parseXml(xmlStr)
                    for (dm in parsed) {
                        val k = dm.dmid.ifEmpty { String.format(Locale.US, "%.2f:%s", dm.timeSec, dm.text) }
                        if (seen.add(k)) items.add(dm)
                    }
                    if (parsed.isNotEmpty()) break
                } catch (_: Throwable) {}
            }
        }

        return CrawlResult(items.sortedBy { it.timeSec }, cid, title)
    }

    private fun crawlAcFun(urlOrId: String, headers: Map<String, String>): CrawlResult {
        var url = urlOrId
        if (Regex("^(ac)?\\d+$", RegexOption.IGNORE_CASE).matches(url)) {
            url = "https://www.acfun.cn/v/ac${url.replace(Regex("\\D"), "")}"
        }
        val html = String(httpGetBytes(url, headers), Charsets.UTF_8)
        val vid = (Regex("\"danmakuId\"\\s*:\\s*(\\d+)").find(html) ?: Regex("\"videoId\"\\s*:\\s*(\\d+)").find(html))?.groupValues?.get(1)
            ?: error("未能从 AcFun 页面解析出 danmakuId")
        val title = Regex("\"title\"\\s*:\\s*\"([^\"]+)\"").find(html)?.groupValues?.get(1) ?: "AcFun"
        val form = FormBody.Builder()
            .add("resourceId", vid)
            .add("resourceType", "9")
            .add("enableAdvanced", "true")
            .add("count", "5000")
            .build()
        val req = Request.Builder()
            .url("https://www.acfun.cn/rest/pc-direct/new-danmaku/list")
            .post(form)
            .header("User-Agent", UA)
            .header("Referer", url)
            .build()
        val out = mutableListOf<DanmakuItem>()
        HttpClientProvider.getClient().newCall(req).execute().use { resp ->
            val obj = JSONObject(resp.body?.string() ?: "{}")
            val arr = obj.optJSONArray("danmakus") ?: JSONArray()
            for (i in 0 until arr.length()) {
                val r = arr.getJSONObject(i)
                val txt = r.optString("body", "").trim()
                if (txt.isEmpty()) continue
                val mode = r.optInt("mode", 1)
                out.add(DanmakuItem(
                    timeSec = max(0.0, r.optDouble("position", 0.0) / 1000.0),
                    mode = if (mode in 1..6) mode else 1,
                    fontSize = r.optInt("size", 25).let { if (it > 0) it else 25 },
                    color = r.optInt("color", 0xFFFFFF) and 0xFFFFFF,
                    text = txt,
                    dmid = r.optString("danmakuId", "")
                ))
            }
        }
        return CrawlResult(out.sortedBy { it.timeSec }, vid.toLongOrNull() ?: 0L, title)
    }

    fun saveXml(items: List<DanmakuItem>, outFile: File): File {
        outFile.parentFile?.mkdirs()
        val sb = StringBuilder()
        sb.append("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<i>\n")
        for (dm in items.sortedBy { it.timeSec }) {
            val esc = dm.text
                .replace("&", "&amp;")
                .replace("<", "&lt;")
                .replace(">", "&gt;")
                .replace("\"", "&quot;")
                .replace("\r", " ")
                .replace("\n", " ")
            val ts = if (dm.timestamp > 0) dm.timestamp else System.currentTimeMillis() / 1000L
            sb.append("  <d p=\"")
                .append(String.format(Locale.US, "%.3f,%d,%d,%d,%d,0,0,%s", dm.timeSec, dm.mode, dm.fontSize, dm.color, ts, dm.dmid.ifEmpty { "0" }))
                .append("\">")
                .append(esc)
                .append("</d>\n")
        }
        sb.append("</i>\n")
        outFile.writeText(sb.toString(), Charsets.UTF_8)
        return outFile
    }

    private fun fmtAssTime(secIn: Double): String {
        val csTotal = (max(0.0, secIn) * 100.0).roundToInt()
        val h = csTotal / 360000
        val rem1 = csTotal % 360000
        val m = rem1 / 6000
        val rem2 = rem1 % 6000
        val s = rem2 / 100
        val cs = rem2 % 100
        return String.format(Locale.US, "%d:%02d:%02d.%02d", h, m, s, cs)
    }

    private fun assColor(rgb: Int): String {
        val r = (rgb ushr 16) and 0xFF
        val g = (rgb ushr 8) and 0xFF
        val b = rgb and 0xFF
        return String.format(Locale.US, "&H00%02X%02X%02X", b, g, r)
    }

    private fun estTextWidth(text: String, fontPx: Int): Double {
        var w = 0.0
        for (ch in text) w += fontPx * (if (ch.code > 127) 1.0 else 0.56)
        return max(fontPx.toDouble(), w)
    }

    fun convertToAss(
        items: List<DanmakuItem>,
        outFile: File,
        width: Int = 1920,
        height: Int = 1080,
        fontName: String = "Noto Sans CJK SC",
        fontSize: Int = 44,
        alpha: Double = 0.85,
        durationScroll: Double = 8.0,
        durationFixed: Double = 4.5,
        maxLines: Int = 14
    ): File {
        outFile.parentFile?.mkdirs()
        val aClamp = alpha.coerceIn(0.1, 1.0)
        val assAlpha = String.format(Locale.US, "%02X", ((1.0 - aClamp) * 255.0).roundToInt())
        val lineH = max(24, (fontSize * 1.18).roundToInt())
        val tracks = max(4, min(maxLines, (height - 40) / lineH))

        val scrollTracks = Array(tracks) { 0.0 to 0.0 }
        val topTracks = DoubleArray(tracks) { 0.0 }
        val bottomTracks = DoubleArray(tracks) { 0.0 }

        val sb = StringBuilder()
        sb.append("[Script Info]\nScriptType: v4.00+\nPlayResX: $width\nPlayResY: $height\nCollisions: Normal\nWrapStyle: 2\nScaledBorderAndShadow: yes\n\n")
        sb.append("[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n")
        sb.append("Style: R2L,$fontName,$fontSize,&H${assAlpha}FFFFFF,&H00FFFFFF,&H${assAlpha}000000,&H${assAlpha}000000,1,0,0,0,100,100,0,0,1,2.0,1.0,7,0,0,0,1\n")
        sb.append("Style: TOP,$fontName,$fontSize,&H${assAlpha}FFFFFF,&H00FFFFFF,&H${assAlpha}000000,&H${assAlpha}000000,1,0,0,0,100,100,0,0,1,2.0,1.0,8,0,0,0,1\n")
        sb.append("Style: BTM,$fontName,$fontSize,&H${assAlpha}FFFFFF,&H00FFFFFF,&H${assAlpha}000000,&H${assAlpha}000000,1,0,0,0,100,100,0,0,1,2.0,1.0,2,0,0,0,1\n\n")
        sb.append("[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")

        for (dm in items.sortedBy { it.timeSec }) {
            val t0 = max(0.0, dm.timeSec)
            val txtClean = dm.text
                .replace("\\", "\\\\")
                .replace("{", "\\{")
                .replace("}", "\\}")
                .replace("\r\n", "\\N")
                .replace("\n", "\\N")
            val scale = (dm.fontSize.toDouble() / 25.0).coerceIn(0.65, 1.5)
            val effFont = max(18, (fontSize * scale).roundToInt())
            val txtW = estTextWidth(dm.text, effFont)
            val colTag = if ((dm.color and 0xFFFFFF) != 0xFFFFFF) "\\c${assColor(dm.color)}" else ""
            val szTag = if (effFont != fontSize) "\\fs$effFont" else ""

            when (dm.mode) {
                5 -> {
                    var chosen = topTracks.indexOfFirst { it <= t0 }
                    if (chosen < 0) chosen = topTracks.indices.minByOrNull { topTracks[it] } ?: 0
                    topTracks[chosen] = t0 + durationFixed
                    val y = 18 + chosen * lineH
                    sb.append("Dialogue: 1,${fmtAssTime(t0)},${fmtAssTime(t0 + durationFixed)},TOP,,0,0,0,,{\\an8\\pos(${width / 2},$y)$colTag$szTag}$txtClean\n")
                }
                4 -> {
                    var chosen = bottomTracks.indexOfFirst { it <= t0 }
                    if (chosen < 0) chosen = bottomTracks.indices.minByOrNull { bottomTracks[it] } ?: 0
                    bottomTracks[chosen] = t0 + durationFixed
                    val y = height - 24 - chosen * lineH
                    sb.append("Dialogue: 1,${fmtAssTime(t0)},${fmtAssTime(t0 + durationFixed)},BTM,,0,0,0,,{\\an2\\pos(${width / 2},$y)$colTag$szTag}$txtClean\n")
                }
                else -> {
                    val totalDist = width + txtW
                    val speed = totalDist / max(1.0, durationScroll)
                    var chosen = -1
                    for (idx in 0 until tracks) {
                        val (prevLeave, prevEnd) = scrollTracks[idx]
                        if (prevLeave <= t0 && t0 + (width / speed) >= prevEnd - 0.15) {
                            chosen = idx
                            break
                        }
                    }
                    if (chosen < 0) chosen = (0 until tracks).minByOrNull { scrollTracks[it].first } ?: 0
                    scrollTracks[chosen] = (t0 + (txtW + 36.0) / speed) to (t0 + durationScroll)
                    val y = 14 + chosen * lineH
                    val (x1, x2) = if (dm.mode == 6) (-txtW.roundToInt()) to (width + 20) else (width + 10) to (-txtW.roundToInt() - 20)
                    sb.append("Dialogue: 0,${fmtAssTime(t0)},${fmtAssTime(t0 + durationScroll)},R2L,,0,0,0,,{\\an7\\move($x1,$y,$x2,$y)$colTag$szTag}$txtClean\n")
                }
            }
        }
        outFile.writeText("\uFEFF" + sb.toString(), Charsets.UTF_8)
        return outFile
    }

    fun probeVideoResolution(videoFile: File): Pair<Int, Int> {
        val r = MediaMetadataRetriever()
        return try {
            r.setDataSource(videoFile.absolutePath)
            val w = r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_WIDTH)?.toIntOrNull() ?: 1920
            val h = r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_HEIGHT)?.toIntOrNull() ?: 1080
            max(640, w) to max(360, h)
        } catch (_: Throwable) {
            1920 to 1080
        } finally {
            try { r.release() } catch (_: Throwable) {}
        }
    }

    private fun escapeFilterPath(path: String): String {
        return path.replace("\\", "/")
            .replace(":", "\\:")
            .replace("'", "\\'")
            .replace(",", "\\,")
            .replace("[", "\\[")
            .replace("]", "\\]")
    }

    fun mergeWithVideo(
        context: Context,
        videoFile: File,
        danmakuFile: File,
        outputFile: File,
        mode: String = "burn", // "burn" | "soft"
        fontSize: Int = 44
    ): Boolean {
        if (!videoFile.isFile || !danmakuFile.isFile) return false
        try {
            FFmpegKitConfig.setFontDirectoryList(context, listOf("/system/fonts", "/product/fonts", "/system/font"), null)
        } catch (_: Throwable) {}

        val assFile = if (danmakuFile.extension.equals("ass", true)) {
            danmakuFile
        } else {
            val txt = danmakuFile.readText(Charsets.UTF_8)
            val items = if (danmakuFile.extension.equals("json", true)) parseJson(txt) else parseXml(txt)
            if (items.isEmpty()) return false
            val (w, h) = probeVideoResolution(videoFile)
            convertToAss(items, File(danmakuFile.parentFile, "${danmakuFile.nameWithoutExtension}.ass"), w, h, fontSize = fontSize)
        }

        if (outputFile.exists()) outputFile.delete()
        val args = if (mode == "soft") {
            arrayOf(
                "-y", "-i", videoFile.absolutePath, "-i", assFile.absolutePath,
                "-map", "0:v", "-map", "0:a?", "-map", "1:0",
                "-c", "copy", "-c:s", "ass",
                outputFile.absolutePath
            )
        } else {
            val escAss = escapeFilterPath(assFile.absolutePath)
            arrayOf(
                "-y", "-i", videoFile.absolutePath,
                "-vf", "ass='$escAss':fontsdir='/system/fonts'",
                "-c:v", "libx264", "-crf", "22", "-preset", "veryfast", "-c:a", "copy",
                "-movflags", "+faststart",
                outputFile.absolutePath
            )
        }
        val session = FFmpegKit.executeWithArguments(args)
        return ReturnCode.isSuccess(session.returnCode) && outputFile.isFile && outputFile.length() > 4096
    }
}
