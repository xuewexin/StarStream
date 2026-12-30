package com.starstream.downloader.core

import android.content.Context
import android.net.Uri
import android.webkit.CookieManager
import kotlinx.coroutines.*
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit
import okhttp3.ConnectionPool
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileOutputStream
import java.io.RandomAccessFile
import java.net.InetSocketAddress
import java.net.Proxy
import java.net.URL
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.security.MessageDigest
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicLong
import java.util.zip.Inflater
import javax.crypto.Cipher
import javax.crypto.spec.IvParameterSpec
import javax.crypto.spec.SecretKeySpec

object HttpClientProvider {
    private val pool = ConnectionPool(16, 2, TimeUnit.MINUTES)

    private val directClient: OkHttpClient by lazy {
        OkHttpClient.Builder()
            .connectionPool(pool)
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(30, TimeUnit.SECONDS)
            .followRedirects(true)
            .followSslRedirects(true)
            .build()
    }

    fun resetConnections() {
        try {
            pool.evictAll()
        } catch (_: Throwable) {}
    }

    fun getClient(proxyOverride: String = ""): OkHttpClient {
        val ov = proxyOverride.trim()
        if (ov.equals("DIRECT", true) || ov.equals("NONE", true)) {
            return directClient
        }
        if (ov.isNotEmpty() && !ov.equals("GLOBAL", true) && !ov.equals("AUTO", true)) {
            val clean = ov.substringAfter("://").substringBefore("/")
            val host = clean.substringBefore(":").trim()
            val port = clean.substringAfter(":", "7890").toIntOrNull() ?: 7890
            if (host.isNotEmpty()) {
                return directClient.newBuilder()
                    .proxy(Proxy(Proxy.Type.HTTP, InetSocketAddress(host, port)))
                    .build()
            }
        }
        if (AppConfig.useProxy && AppConfig.proxyHost.isNotBlank() && AppConfig.proxyPort > 0) {
            return directClient.newBuilder()
                .proxy(Proxy(Proxy.Type.HTTP, InetSocketAddress(AppConfig.proxyHost, AppConfig.proxyPort)))
                .build()
        }
        return directClient
    }
}

data class CachedSegmentFolderInfo(
    val name: String,
    val dir: File,
    val presentCount: Int,
    val totalSegments: Int,
    val missingRanges: String,
    val firstMissingStart: Int,
    val firstMissingEnd: Int,
    val totalBytes: Long,
    val videoKey: String,
    val url: String,
    val baseTitle: String,
    val isVideoMatch: Boolean
)

/**
 * 统一分片缓存管理、同视频 URL 归属匹配、缺失分片区间统计与规范输出命名辅助工具
 */
object SegmentCacheHelper {
    private val VOLATILE_QUERY_PARAMS = setOf(
        "token", "t", "sign", "sig", "expires", "expire", "exp", "auth_key",
        "auth", "key", "e", "st", "ts", "timestamp", "_t", "rand", "nonce",
        "signature", "hdnts", "hmac", "hash"
    )

    fun getTempSegmentsRoot(context: Context): File =
        File(context.cacheDir, "Temp_Segments").apply { mkdirs() }

    fun stripSegmentSuffix(name: String): String {
        val cleaned = name.trim()
            .replace(Regex("(?:_seg\\d+(?:[-~_]\\d+)+|\\s*\\[分片[^\\]]+\\]|\\s*\\[仅分片\\])$", RegexOption.IGNORE_CASE), "")
            .trim()
        return cleaned.ifEmpty { "video" }
    }

    fun sanitizeFileName(name: String): String {
        return name.replace(Regex("[\\\\/*?:\"<>|]"), "_").trim().ifEmpty { "video" }
    }

    fun formatIndexRanges(indices1Based: List<Int>): Pair<List<Pair<Int, Int>>, String> {
        val sorted = indices1Based.filter { it > 0 }.distinct().sorted()
        if (sorted.isEmpty()) return emptyList<Pair<Int, Int>>() to ""
        val intervals = mutableListOf<Pair<Int, Int>>()
        var start = sorted[0]
        var end = sorted[0]
        for (i in 1 until sorted.size) {
            val v = sorted[i]
            if (v == end + 1) {
                end = v
            } else {
                intervals.add(start to end)
                start = v
                end = v
            }
        }
        intervals.add(start to end)
        val text = intervals.joinToString(", ") { (a, b) -> if (a == b) "#$a" else "#$a~#$b" }
        return intervals to text
    }

    fun resolveMergeOutputName(
        rawName: String,
        mergeScope: String,
        segIndices1Based: List<Int> = emptyList(),
        fallbackStart: Int = 0,
        fallbackEnd: Int = 0
    ): String {
        val base = sanitizeFileName(stripSegmentSuffix(rawName))
        if (mergeScope.trim() != "current_only") {
            return base
        }
        val cleanIdx = segIndices1Based.filter { it > 0 }.distinct().sorted()
        val tag = if (cleanIdx.isNotEmpty()) {
            val (intervals, _) = formatIndexRanges(cleanIdx)
            intervals.joinToString("_") { (a, b) -> if (a == b) "$a" else "$a-$b" }
        } else if (fallbackStart > 0) {
            val a = fallbackStart
            val b = fallbackEnd.coerceAtLeast(a)
            if (a == b) "$a" else "$a-$b"
        } else {
            return base
        }
        return "${base}_seg$tag"
    }

    fun computeVideoKey(url: String): String {
        val raw = url.trim()
        if (raw.isEmpty()) return "unknown"
        val canon = try {
            val uri = Uri.parse(raw)
            val kept = uri.queryParameterNames
                .filter { it.lowercase() !in VOLATILE_QUERY_PARAMS }
                .sorted()
                .map { k -> "$k=${uri.getQueryParameter(k).orEmpty()}" }
            val hostPart = "${uri.scheme.orEmpty().lowercase()}://${uri.encodedAuthority.orEmpty().lowercase()}${uri.path.orEmpty()}"
            if (kept.isNotEmpty()) "$hostPart?${kept.joinToString("&")}" else hostPart
        } catch (_: Throwable) {
            raw.substringBefore("#")
        }
        val digest = MessageDigest.getInstance("MD5").digest(canon.toByteArray(Charsets.UTF_8))
        return digest.take(5).joinToString("") { "%02x".format(it) }
    }

    fun resolveVideoSegmentFolder(
        context: Context,
        url: String = "",
        title: String = "",
        explicitFolder: String = ""
    ): File {
        val root = getTempSegmentsRoot(context)
        val cleanExplicit = explicitFolder.trim().substringAfterLast('/').substringAfterLast('\\')
        if (cleanExplicit.isNotEmpty() && cleanExplicit != "." && cleanExplicit != "..") {
            val inRoot = File(root, cleanExplicit)
            if (inRoot.exists() || !cleanExplicit.startsWith("seg_")) {
                return inRoot.apply { mkdirs() }
            }
            val inLegacy = File(context.cacheDir, cleanExplicit)
            if (inLegacy.exists()) return inLegacy
            return inRoot.apply { mkdirs() }
        }

        val vKey = computeVideoKey(url)
        val existingDirs = root.listFiles { f -> f.isDirectory } ?: emptyArray()
        for (d in existingDirs) {
            if (vKey != "unknown" && d.name.startsWith("vid_$vKey")) return d
            val metaFile = File(d, "seg_meta.json")
            if (metaFile.isFile) {
                try {
                    val obj = JSONObject(metaFile.readText())
                    val mk = obj.optString("videoKey", "")
                    val mu = obj.optString("url", "")
                    if ((vKey != "unknown" && mk == vKey) || (url.isNotBlank() && mu == url)) {
                        return d
                    }
                } catch (_: Throwable) {}
            }
        }

        val shortTitle = sanitizeFileName(stripSegmentSuffix(title))
            .replace(Regex("[\\s.]+"), "_")
            .trim('_')
            .take(24)
            .trim('_')
        val folderName = if (shortTitle.isNotEmpty()) "vid_${vKey}_$shortTitle" else "vid_$vKey"
        return File(root, folderName).apply { mkdirs() }
    }

    fun writeSegMeta(dir: File, url: String, baseTitle: String, totalSegments: Int, excludedSegments: List<Int> = emptyList()) {
        try {
            val mf = File(dir, "seg_meta.json")
            val prev = if (mf.isFile) try { JSONObject(mf.readText()) } catch (_: Throwable) { JSONObject() } else JSONObject()
            val prevTotal = prev.optInt("totalSegments", 0)
            val obj = JSONObject().apply {
                put("url", url.ifBlank { prev.optString("url", "") })
                put("videoKey", computeVideoKey(url.ifBlank { prev.optString("url", "") }))
                put("baseTitle", stripSegmentSuffix(baseTitle).ifBlank { prev.optString("baseTitle", "") })
                put("totalSegments", maxOf(prevTotal, totalSegments))
                if (excludedSegments.isNotEmpty()) {
                    put("excludedSegments", org.json.JSONArray(excludedSegments))
                } else if (prev.has("excludedSegments")) {
                    put("excludedSegments", prev.optJSONArray("excludedSegments"))
                }
                put("updatedAt", System.currentTimeMillis())
            }
            mf.writeText(obj.toString())
        } catch (_: Throwable) {}
    }

    fun inspectFolderGaps(dir: File, targetVideoKey: String = ""): CachedSegmentFolderInfo {
        var totalSegs = 0
        var url = ""
        var vKey = ""
        var baseTitle = ""
        val excludedSet = HashSet<Int>()
        val mf = File(dir, "seg_meta.json")
        if (mf.isFile) {
            try {
                val obj = JSONObject(mf.readText())
                totalSegs = obj.optInt("totalSegments", 0)
                url = obj.optString("url", "")
                vKey = obj.optString("videoKey", "")
                baseTitle = obj.optString("baseTitle", "")
                obj.optJSONArray("excludedSegments")?.let { arr ->
                    for (i in 0 until arr.length()) {
                        val v = arr.optInt(i, 0)
                        if (v > 0) excludedSet.add(v)
                    }
                }
            } catch (_: Throwable) {}
        }
        val segFiles = listSortedSegmentFiles(dir)
        val present0 = mutableSetOf<Int>()
        var totalBytes = 0L
        for (f in segFiles) {
            totalBytes += f.length()
            val m = Regex("(\\d+)").findAll(f.name).lastOrNull()
            val idx0 = m?.groupValues?.get(1)?.toIntOrNull()
            if (idx0 != null && idx0 >= 0) present0.add(idx0)
        }
        var missRanges = ""
        var firstStart = 0
        var firstEnd = 0
        if (totalSegs > 0) {
            val missing1 = (1..totalSegs).filter { (it - 1) !in present0 && it !in excludedSet }
            if (missing1.isNotEmpty()) {
                val (intervals, str) = formatIndexRanges(missing1)
                missRanges = str
                if (intervals.isNotEmpty()) {
                    firstStart = intervals[0].first
                    firstEnd = intervals[0].second
                }
            }
        }
        val matched = targetVideoKey.isNotEmpty() && targetVideoKey != "unknown" &&
            (vKey == targetVideoKey || dir.name.startsWith("vid_$targetVideoKey"))
        return CachedSegmentFolderInfo(
            name = dir.name,
            dir = dir,
            presentCount = segFiles.size,
            totalSegments = totalSegs,
            missingRanges = missRanges,
            firstMissingStart = firstStart,
            firstMissingEnd = firstEnd,
            totalBytes = totalBytes,
            videoKey = vKey,
            url = url,
            baseTitle = baseTitle,
            isVideoMatch = matched
        )
    }

    fun listSortedSegmentFiles(dir: File): List<File> {
        val raw = dir.listFiles { f ->
            f.isFile && f.name.startsWith("vseg_") && (f.name.endsWith(".ts") || f.name.endsWith(".m4s")) && !f.name.startsWith("vseg_merged")
        } ?: emptyArray()
        return raw.sortedWith(compareBy({
            Regex("(\\d+)").findAll(it.name).lastOrNull()?.groupValues?.get(1)?.toIntOrNull() ?: 0
        }, { it.name }))
    }

    fun listCachedFolders(context: Context, targetUrl: String = ""): List<CachedSegmentFolderInfo> {
        val targetKey = if (targetUrl.isNotBlank()) computeVideoKey(targetUrl) else ""
        val dirs = mutableListOf<File>()
        getTempSegmentsRoot(context).listFiles { f -> f.isDirectory }?.let { dirs.addAll(it) }
        context.cacheDir.listFiles { f -> f.isDirectory && f.name.startsWith("seg_") }?.let { dirs.addAll(it) }
        return dirs.distinctBy { it.absolutePath }
            .map { inspectFolderGaps(it, targetKey) }
            .sortedWith(compareByDescending<CachedSegmentFolderInfo> { it.isVideoMatch }.thenByDescending { it.dir.lastModified() })
    }

    data class ScannedLocalSegmentCandidate(
        val title: String,
        val pathFile: File,
        val kind: String, // "m3u8" or "dir"
        val segCount: Int,
        val totalBytes: Long,
        val isEncrypted: Boolean,
        val sourceLabel: String,
        val lastModifiedMs: Long
    )

    fun unwrapMediaBytesPublic(raw: ByteArray): ByteArray {
        if (raw.size < 16) return raw
        val pngMagic = byteArrayOf(137.toByte(), 80, 78, 71, 13, 10, 26, 10)
        var isPng = true
        for (i in pngMagic.indices) {
            if (raw[i] != pngMagic[i]) {
                isPng = false
                break
            }
        }
        if (isPng) {
            val buf = ByteBuffer.wrap(raw).order(ByteOrder.BIG_ENDIAN)
            var pos = 8
            while (pos + 8 <= raw.size) {
                val len = buf.getInt(pos)
                val ctype = buf.getInt(pos + 4)
                val x = pos + 8
                if (len < 0 || x + len > raw.size) break
                if (ctype == 1919898980) { // 'roUd'
                    val flags = raw[x].toInt()
                    val payload = raw.copyOfRange(x + 1, x + len)
                    return if ((flags and 1) != 0) {
                        val inflater = Inflater()
                        inflater.setInput(payload)
                        val out = ByteArrayOutputStream(payload.size * 2)
                        val tmp = ByteArray(4096)
                        while (!inflater.finished()) {
                            val n = inflater.inflate(tmp)
                            if (n <= 0) break
                            out.write(tmp, 0, n)
                        }
                        inflater.end()
                        out.toByteArray()
                    } else payload
                }
                pos = x + len + 4
            }
        }
        val isGif = raw[0] == 'G'.code.toByte() && raw[1] == 'I'.code.toByte() && raw[2] == 'F'.code.toByte()
        if (isPng || isGif) {
            val limit = minOf(raw.size - 377, 1024)
            for (offset in 4 until limit) {
                if (raw[offset] == 0x47.toByte() && raw[offset + 188] == 0x47.toByte() && raw[offset + 376] == 0x47.toByte()) {
                    return raw.copyOfRange(offset, raw.size)
                }
            }
        }
        return raw
    }

    private fun looksLikePlainMedia(bytes: ByteArray): Boolean {
        if (bytes.size > 377 && bytes[0] == 0x47.toByte() && bytes[188] == 0x47.toByte() && bytes[376] == 0x47.toByte()) {
            return true
        }
        if (bytes.size >= 8 && bytes[4] == 0x66.toByte() && bytes[5] == 0x74.toByte() && bytes[6] == 0x79.toByte() && bytes[7] == 0x70.toByte()) {
            return true
        }
        return false
    }

    fun decryptAes128Cbc(data: ByteArray, key: ByteArray, iv: ByteArray): ByteArray {
        return try {
            val cipher = Cipher.getInstance("AES/CBC/PKCS5Padding")
            cipher.init(Cipher.DECRYPT_MODE, SecretKeySpec(key, "AES"), IvParameterSpec(iv))
            cipher.doFinal(data)
        } catch (_: Throwable) {
            try {
                val cipher = Cipher.getInstance("AES/CBC/NoPadding")
                cipher.init(Cipher.DECRYPT_MODE, SecretKeySpec(key, "AES"), IvParameterSpec(iv))
                cipher.doFinal(data)
            } catch (_: Throwable) {
                data
            }
        }
    }

    private fun parseHexIv(hex: String): ByteArray {
        val clean = hex.trim().removePrefix("0x").removePrefix("0X").padStart(32, '0').takeLast(32)
        return ByteArray(16) { i -> clean.substring(i * 2, i * 2 + 2).toInt(16).toByte() }
    }

    private fun buildSeqIv(seq: Int): ByteArray {
        val iv = ByteArray(16)
        iv[14] = ((seq shr 8) and 0xFF).toByte()
        iv[15] = (seq and 0xFF).toByte()
        return iv
    }

    private fun resolveLocalReference(refRaw: String, baseDirs: List<File>): File? {
        val ref = refRaw.trim().trim('"', '\'')
        if (ref.isEmpty()) return null
        val noFileScheme = if (ref.startsWith("file://", true)) ref.substring(7) else ref
        val direct = File(noFileScheme)
        if (direct.isFile) return direct
        val cleanRel = noFileScheme.substringBefore('?').substringBefore('#').trimStart('/')
        for (bd in baseDirs) {
            if (!bd.isDirectory) continue
            val c1 = File(bd, cleanRel)
            if (c1.isFile) return c1
            val bname = cleanRel.substringAfterLast('/')
            if (bname.isNotEmpty()) {
                val c2 = File(bd, bname)
                if (c2.isFile) return c2
            }
        }
        val bname = cleanRel.substringAfterLast('/')
        if (bname.isNotEmpty()) {
            for (bd in baseDirs) {
                if (!bd.isDirectory) continue
                bd.listFiles { f -> f.isDirectory }?.take(20)?.forEach { sub ->
                    val hit = File(sub, bname)
                    if (hit.isFile) return hit
                }
            }
        }
        return null
    }

    private fun collectAnySegmentFilesInDir(dir: File): List<File> {
        val vSegs = listSortedSegmentFiles(dir)
        if (vSegs.isNotEmpty()) return vSegs
        val segExts = setOf("ts", "m4s", "mts", "m2ts", "aac")
        val raw = dir.listFiles { f ->
            if (!f.isFile || f.length() <= 64L) return@listFiles false
            val n = f.name.lowercase()
            if (n.startsWith("combined") || n.startsWith("merged")) return@listFiles false
            val ext = f.extension.lowercase()
            if (ext in segExts) return@listFiles true
            ext.isEmpty() && Regex("(?:^|\\D)\\d+$").containsMatchIn(n)
        } ?: emptyArray()
        return raw.sortedWith(compareBy({
            Regex("(\\d+)").findAll(it.name).lastOrNull()?.groupValues?.get(1)?.toIntOrNull() ?: 0
        }, { it.name }))
    }

    /**
     * 合并手机本地 .m3u8 播放列表或本地分片文件夹，并可一键转换为指定格式（MP4/MKV/MOV/TS/FLV/WEBM/AVI/音频等）；
     * 若检测到 AES-128 加密或本地密钥，先完成解密与伪装头剥离，再由 FFmpeg 合并及转换。
     */
    fun mergeLocalDirectoryOrM3u8ToMp4(
        context: Context,
        target: File,
        outputName: String = "",
        transcodeMp4: Boolean = true,
        targetFormat: String = "mp4"
    ): Triple<Boolean, String, File?> {
        if (!target.exists()) return Triple(false, "目标路径不存在: ${target.absolutePath}", null)
        val tmpWork = File(context.cacheDir, "local_merge_${System.currentTimeMillis()}").apply { mkdirs() }
        try {
            val outDir = File(context.getExternalFilesDir(null), "downloads").apply { mkdirs() }
            val fmt = targetFormat.trim().lowercase().trimStart('.').ifBlank { "mp4" }
            val resolvedOutTitle = sanitizeFileName(
                stripSegmentSuffix(
                    outputName.ifBlank {
                        if (target.isFile) target.nameWithoutExtension else target.name
                    }.substringBeforeLast('.').ifBlank { "merged_video" }
                )
            )
            var outFile = File(outDir, "$resolvedOutTitle.$fmt")
            var suffix = 1
            while (outFile.exists()) {
                outFile = File(outDir, "${resolvedOutTitle}_$suffix.$fmt")
                suffix++
            }
            val intermediateMp4 = if (fmt == "mp4") outFile else File(tmpWork, "intermediate_merged.mp4")

            fun finalizeFromIntermediate(segCount: Int, decryptedCount: Int): Triple<Boolean, String, File?> {
                if (fmt != "mp4") {
                    val needReencode = fmt in setOf("webm", "mp3", "m4a", "aac", "flac")
                    val convOk = AndroidMediaMuxer.convertFileFormat(intermediateMp4, fmt, outFile, reencode = needReencode)
                    if (!convOk) {
                        val fallbackOk = AndroidMediaMuxer.convertFileFormat(intermediateMp4, fmt, outFile, reencode = true)
                        if (!fallbackOk) {
                            return Triple(false, "合并已完成但转码为 ${fmt.uppercase()} 失败", null)
                        }
                    }
                }
                val dlUri = AndroidMediaMuxer.exportToPublicDownloads(context, outFile, "")
                val msg = buildString {
                    append("合并成功 (${segCount} 片")
                    if (decryptedCount > 0) append(" · 已AES解密 $decryptedCount 片")
                    if (fmt != "mp4") append(" · 已转为${fmt.uppercase()}")
                    append(")：${outFile.name}")
                    if (dlUri.isNotEmpty()) append(" [已存 Download]")
                }
                return Triple(true, msg, outFile)
            }

            // 若传入目录中包含 .m3u8 文件，优先按其播放列表顺序与加密信息合并
            var m3u8Target: File? = if (target.isFile && target.extension.lowercase() in setOf("m3u8", "m3u")) target else null
            if (target.isDirectory && m3u8Target == null) {
                m3u8Target = target.listFiles { f ->
                    f.isFile && f.extension.lowercase() in setOf("m3u8", "m3u")
                }?.sortedByDescending { it.length() }?.firstOrNull()
            }

            if (m3u8Target != null) {
                val baseDirs = buildList {
                    m3u8Target.parentFile?.let { p ->
                        add(p)
                        val stemDir = File(p, m3u8Target.nameWithoutExtension)
                        if (stemDir.isDirectory) add(stemDir)
                    }
                    if (target.isDirectory && target != m3u8Target.parentFile) add(target)
                }
                val text = String(unwrapMediaBytesPublic(m3u8Target.readBytes()), Charsets.UTF_8)
                var curKeyBytes: ByteArray? = null
                var curKeyIv: ByteArray? = null
                var mediaSeq = 0
                var initMapFile: File? = null
                var decryptedCount = 0
                val readySegs = mutableListOf<File>()
                val discGroups = mutableListOf<Int>()
                var discIdx = 0

                val keyAttrUriRe = Regex("""URI=["']([^"']+)["']""", RegexOption.IGNORE_CASE)
                val keyAttrIvRe = Regex("""IV=(?:0x)?([0-9a-fA-F]+)""", RegexOption.IGNORE_CASE)
                var segIndex = 0
                for (rawLine in text.lines()) {
                    val line = rawLine.trim()
                    if (line.isEmpty()) continue
                    if (line.startsWith("#EXT-X-MEDIA-SEQUENCE:")) {
                        mediaSeq = line.substringAfter(':').trim().toIntOrNull() ?: 0
                        continue
                    }
                    if (line.startsWith("#EXT-X-DISCONTINUITY")) {
                        discIdx++
                        continue
                    }
                    if (line.startsWith("#EXT-X-MAP:")) {
                        val mapUri = keyAttrUriRe.find(line)?.groupValues?.get(1).orEmpty()
                        val resolved = resolveLocalReference(mapUri, baseDirs)
                        if (resolved != null && resolved.isFile) {
                            val mapCopy = File(tmpWork, "vseg_init.bin")
                            mapCopy.writeBytes(unwrapMediaBytesPublic(resolved.readBytes()))
                            initMapFile = mapCopy
                        }
                        continue
                    }
                    if (line.startsWith("#EXT-X-KEY:")) {
                        if (line.contains("METHOD=NONE", true)) {
                            curKeyBytes = null
                            curKeyIv = null
                        } else if (line.contains("AES-128", true)) {
                            val kUri = keyAttrUriRe.find(line)?.groupValues?.get(1).orEmpty()
                            val ivHex = keyAttrIvRe.find(line)?.groupValues?.get(1).orEmpty()
                            curKeyIv = if (ivHex.isNotEmpty()) parseHexIv(ivHex) else null
                            val localKey = resolveLocalReference(kUri, baseDirs)
                            curKeyBytes = when {
                                localKey != null && localKey.length() in 16..64 -> localKey.readBytes().copyOf(16)
                                kUri.startsWith("http", true) -> {
                                    try {
                                        val req = Request.Builder().url(kUri).header("User-Agent", AppConfig.getUserAgentString()).build()
                                        HttpClientProvider.getClient().newCall(req).execute().use { resp ->
                                            if (resp.isSuccessful) resp.body?.bytes()?.takeIf { it.size >= 16 }?.copyOf(16) else null
                                        }
                                    } catch (_: Throwable) { null }
                                }
                                else -> null
                            }
                        }
                        continue
                    }
                    if (line.startsWith("#")) continue

                    val segFile = resolveLocalReference(line, baseDirs)
                    if (segFile != null && segFile.isFile) {
                        var bytes = unwrapMediaBytesPublic(segFile.readBytes())
                        val k = curKeyBytes
                        if (k != null && !looksLikePlainMedia(bytes)) {
                            bytes = decryptAes128Cbc(bytes, k, curKeyIv ?: buildSeqIv(mediaSeq + segIndex))
                            decryptedCount++
                        }
                        val ext = if (segFile.extension.lowercase() == "m4s" || initMapFile != null) "m4s" else "ts"
                        val dst = File(tmpWork, String.format("vseg_%05d.%s", segIndex, ext))
                        dst.writeBytes(bytes)
                        readySegs.add(dst)
                        discGroups.add(discIdx)
                    }
                    segIndex++
                }

                if (readySegs.isNotEmpty()) {
                    val ok = AndroidMediaMuxer.mergeSegmentsToMp4(
                        tmpDir = tmpWork,
                        segFiles = readySegs,
                        initFile = initMapFile,
                        discontinuityGroups = if (discGroups.distinct().size > 1) discGroups else null,
                        outputMp4 = intermediateMp4,
                        transcodeMp4 = transcodeMp4
                    )
                    if (ok) {
                        return finalizeFromIntermediate(readySegs.size, decryptedCount)
                    }
                }
                if (target.isFile) {
                    return Triple(false, "未能从该 .m3u8 找到匹配的本地分片文件 (${m3u8Target.name})", null)
                }
            }

            // 目录直接合并模式（支持扫描目录内 .key 解密）
            val dir = if (target.isDirectory) target else target.parentFile
                ?: return Triple(false, "无效目录", null)
            val rawSegs = collectAnySegmentFilesInDir(dir)
            if (rawSegs.isEmpty()) {
                return Triple(false, "目录中未找到可合并的视频分片文件", null)
            }
            val keyFile = dir.listFiles { f ->
                f.isFile && (f.name.lowercase() in setOf("key", "aes.key", "enc.key", "key.key") ||
                    (f.extension.lowercase() == "key" && f.length() in 16L..32L))
            }?.firstOrNull()
            val keyBytes = keyFile?.readBytes()?.takeIf { it.size >= 16 }?.copyOf(16)
            val initF = File(dir, "vseg_init.bin").takeIf { it.isFile && it.length() > 0 }
            var decryptedCount = 0
            val prepared = mutableListOf<File>()
            rawSegs.forEachIndexed { idx, sf ->
                var b = unwrapMediaBytesPublic(sf.readBytes())
                if (keyBytes != null && !looksLikePlainMedia(b)) {
                    b = decryptAes128Cbc(b, keyBytes, buildSeqIv(idx))
                    decryptedCount++
                }
                val ext = if (sf.extension.lowercase() == "m4s" || initF != null) "m4s" else "ts"
                val dst = File(tmpWork, String.format("vseg_%05d.%s", idx, ext))
                dst.writeBytes(b)
                prepared.add(dst)
            }
            val ok = AndroidMediaMuxer.mergeSegmentsToMp4(
                tmpDir = tmpWork,
                segFiles = prepared,
                initFile = initF,
                discontinuityGroups = null,
                outputMp4 = intermediateMp4,
                transcodeMp4 = transcodeMp4
            )
            if (ok) {
                return finalizeFromIntermediate(prepared.size, decryptedCount)
            }
            return Triple(false, "FFmpeg 合并失败，请检查分片是否完整或密钥是否正确", null)
        } catch (e: Throwable) {
            return Triple(false, "合并异常: ${e.message}", null)
        } finally {
            try { tmpWork.deleteRecursively() } catch (_: Throwable) {}
        }
    }

    fun inspectFolderForCandidates(dir: File, sourceLabel: String, maxDepth: Int = 5): List<ScannedLocalSegmentCandidate> {
        val out = mutableListOf<ScannedLocalSegmentCandidate>()
        val seen = HashSet<String>()
        if (!dir.exists() || !dir.isDirectory) return out
        val dirSegCounts = HashMap<String, MutableList<File>>()
        try {
            dir.walkTopDown().maxDepth(maxDepth).onEnter { sub ->
                val n = sub.name.lowercase()
                n != ".thumbnails" && n != ".git" && !n.startsWith("local_merge_")
            }.forEach { f ->
                if (out.size >= 250) return@forEach
                if (f.isFile) {
                    val ext = f.extension.lowercase()
                    if (ext == "m3u8" || ext == "m3u") {
                        val abs = try { f.canonicalPath } catch (_: Throwable) { f.absolutePath }
                        if (seen.add(abs)) {
                            val txt = try { f.readText() } catch (_: Throwable) { "" }
                            val segCount = txt.lineSequence().count { l -> val s = l.trim(); s.isNotEmpty() && !s.startsWith("#") }
                            val enc = txt.contains("AES-128", ignoreCase = true)
                            out.add(
                                ScannedLocalSegmentCandidate(
                                    title = f.name,
                                    pathFile = f,
                                    kind = "m3u8",
                                    segCount = segCount,
                                    totalBytes = f.length(),
                                    isEncrypted = enc,
                                    sourceLabel = sourceLabel,
                                    lastModifiedMs = f.lastModified()
                                )
                            )
                        }
                    } else if (ext in setOf("ts", "m4s", "mts") || f.name.startsWith("vseg_")) {
                        val p = f.parentFile ?: return@forEach
                        val pAbs = try { p.canonicalPath } catch (_: Throwable) { p.absolutePath }
                        dirSegCounts.getOrPut(pAbs) { mutableListOf() }.add(f)
                    }
                }
            }
        } catch (_: Throwable) {}
        for ((pAbs, files) in dirSegCounts) {
            if (files.size < 2) continue
            val d = File(pAbs)
            val m3u8Exists = d.listFiles { f -> f.isFile && f.extension.lowercase() in setOf("m3u8", "m3u") }?.isNotEmpty() == true
            if (m3u8Exists) continue
            if (!seen.add(pAbs)) continue
            val hasKey = d.listFiles { f ->
                f.isFile && (f.name.lowercase() in setOf("key", "aes.key", "enc.key", "key.key") ||
                    (f.extension.lowercase() == "key" && f.length() in 16L..32L))
            }?.isNotEmpty() == true
            val bytes = files.sumOf { it.length() }
            val title = File(d, "seg_meta.json").takeIf { it.isFile }?.let { mf ->
                try { JSONObject(mf.readText()).optString("baseTitle") } catch (_: Throwable) { "" }
            }?.ifBlank { d.name } ?: d.name
            out.add(
                ScannedLocalSegmentCandidate(
                    title = title,
                    pathFile = d,
                    kind = "dir",
                    segCount = files.size,
                    totalBytes = bytes,
                    isEncrypted = hasKey,
                    sourceLabel = sourceLabel,
                    lastModifiedMs = d.lastModified()
                )
            )
        }
        return out.sortedByDescending { it.lastModifiedMs }
    }

    fun scanPhoneFragmentDirsAndM3u8(context: Context, specificFolderPath: String = ""): List<ScannedLocalSegmentCandidate> {
        val all = mutableListOf<ScannedLocalSegmentCandidate>()
        val seen = HashSet<String>()
        fun pushList(items: List<ScannedLocalSegmentCandidate>) {
            for (it in items) {
                val k = try { it.pathFile.canonicalPath } catch (_: Throwable) { it.pathFile.absolutePath }
                if (seen.add(k)) all.add(it)
            }
        }
        val cleanScope = specificFolderPath.trim()
        if (cleanScope.isNotEmpty()) {
            val dir = File(cleanScope)
            if (dir.exists() && dir.isDirectory) {
                pushList(inspectFolderForCandidates(dir, "指定文件夹:${dir.name}", 6))
            }
            return all.sortedByDescending { it.lastModifiedMs }
        }
        for (customPath in AppConfig.getCustomScanPaths()) {
            val d = File(customPath)
            if (d.exists() && d.isDirectory) {
                pushList(inspectFolderForCandidates(d, "自定义路径:${d.name}", 6))
            }
        }
        pushList(inspectFolderForCandidates(getTempSegmentsRoot(context), "星流分片缓存", 4))
        context.cacheDir.listFiles { f -> f.isDirectory && f.name.startsWith("seg_") }?.forEach {
            pushList(inspectFolderForCandidates(it, "星流临时分片", 3))
        }
        val extRoot = try { android.os.Environment.getExternalStorageDirectory() } catch (_: Throwable) { File("/storage/emulated/0") }
        val dirs = listOf(
            File(extRoot, "Download") to "Download/下载",
            File(extRoot, "Downloads") to "Download/下载",
            File(extRoot, "QQBrowser") to "QQ浏览器",
            File(extRoot, "UCDownloads") to "UC浏览器",
            File(extRoot, "Quark") to "夸克浏览器",
            File(extRoot, "Via") to "Via浏览器",
            File(extRoot, "Alook") to "Alook浏览器",
            File(extRoot, "Browser") to "系统浏览器",
            File(extRoot, "360Browser") to "360浏览器",
            File(extRoot, "sogou") to "搜狗浏览器",
            File(extRoot, "Movies") to "本地影视目录",
            File(extRoot, "Android/data/com.UCMobile") to "UC缓存/下载",
            File(extRoot, "Android/data/com.quark.browser") to "夸克缓存/下载",
            File(extRoot, "Android/data/com.tencent.mtt") to "QQ浏览器缓存",
            File(extRoot, "Android/data/com.android.chrome/files/Download") to "Chrome下载",
            File(extRoot, "Android/data/com.microsoft.emmx/files/Download") to "Edge下载"
        )
        for ((d, lbl) in dirs) {
            if (all.size >= 300) break
            pushList(inspectFolderForCandidates(d, lbl, 5))
        }
        return all.sortedByDescending { it.lastModifiedMs }
    }
}

/**
 * 移植自 PC 端 download_stream.py:refresh_task_credentials
 * 同步 WebView Cookie、源站 Set-Cookie、防盗链头、重解析页面新鲜 CDN Token 与重定向地址
 */
object CredentialRefresher {

    private fun mergeCookies(vararg sources: String?): String {
        val map = linkedMapOf<String, String>()
        for (s in sources) {
            if (s.isNullOrBlank()) continue
            s.split(";").forEach { part ->
                val idx = part.indexOf('=')
                if (idx > 0) {
                    val k = part.substring(0, idx).trim()
                    val v = part.substring(idx + 1).trim()
                    if (k.isNotEmpty() && v.isNotEmpty()) map[k] = v
                }
            }
        }
        return map.entries.joinToString("; ") { "${it.key}=${it.value}" }
    }

    fun refreshTaskCredentials(task: DownloadTask, rotateUa: Boolean = true, force: Boolean = false): Boolean {
        if (!force && !TaskManager.isTokenRefreshEnabled(task)) {
            return false
        }
        var refreshed = false
        val newHeaders = HashMap(task.headers)
        if (rotateUa) {
            newHeaders["User-Agent"] = AppConfig.rotateIdentity()
        } else if (newHeaders["User-Agent"].isNullOrBlank()) {
            newHeaders["User-Agent"] = AppConfig.getUserAgentString()
        }

        val ref = task.pageUrl.ifBlank { newHeaders["Referer"] ?: "" }
        val targetLower = task.url.lowercase()
        when {
            targetLower.contains("bilivideo") || targetLower.contains("hdslb.com") || ref.contains("bilibili.com") -> {
                newHeaders["Referer"] = if (ref.startsWith("http")) ref else "https://www.bilibili.com/"
                newHeaders["Origin"] = "https://www.bilibili.com"
            }
            targetLower.contains("douyin") || targetLower.contains("snssdk.com") -> {
                newHeaders["Referer"] = "https://www.douyin.com/"
            }
            targetLower.contains("kwaicdn") || targetLower.contains("kwai.net") -> {
                newHeaders["Referer"] = "https://www.kuaishou.com/"
            }
            targetLower.contains("xhscdn") -> {
                newHeaders["Referer"] = "https://www.xiaohongshu.com/"
            }
            ref.startsWith("http") -> {
                newHeaders["Referer"] = ref
                try {
                    val u = URL(ref)
                    newHeaders["Origin"] = "${u.protocol}://${u.host}"
                } catch (_: Exception) {}
            }
        }

        // 1. 从内置 WebView CookieManager 同步最新会话 Cookie
        try {
            val cm = CookieManager.getInstance()
            val cPage = if (ref.startsWith("http")) cm.getCookie(ref) else ""
            val cUrl = if (task.url.startsWith("http")) cm.getCookie(task.url) else ""
            val merged = mergeCookies(newHeaders["Cookie"], cPage, cUrl)
            if (merged.isNotBlank() && merged != newHeaders["Cookie"]) {
                newHeaders["Cookie"] = merged
                refreshed = true
            }
        } catch (_: Throwable) {}

        // 2. 若有源页面 URL，重请求源页面拉取最新签名流地址（例如 B站临时签名过期/限流）或新 Set-Cookie
        if (task.pageUrl.startsWith("http")) {
            try {
                val parsed = VideoParser.parseVideoUrl(task.pageUrl, newHeaders)
                if (parsed.success && parsed.url.isNotBlank()) {
                    val wantAudioOnly = task.mediaType == "audio" && parsed.mediaType != "audio"
                    if (!wantAudioOnly) {
                        if (parsed.url != task.url) {
                            task.url = parsed.url
                            refreshed = true
                        }
                        if (parsed.audioUrl.isNotBlank()) {
                            if (parsed.audioUrl != task.audioUrl) refreshed = true
                            task.audioUrl = parsed.audioUrl
                            if (task.mediaType != "m3u8") task.mediaType = "bili_dash"
                        }
                    }
                    parsed.headers.forEach { (k, v) -> if (v.isNotBlank()) newHeaders[k] = v }
                }
            } catch (_: Exception) {}
        }

        // 3. 轻量跟踪资源 URL 重定向刷新临时 CDN Token / Set-Cookie
        if (task.url.startsWith("http")) {
            try {
                val reqB = Request.Builder().url(task.url).get()
                newHeaders.forEach { (k, v) -> if (v.isNotBlank()) reqB.header(k, v) }
                reqB.header("Range", "bytes=0-0")
                HttpClientProvider.getClient().newCall(reqB.build()).execute().use { resp ->
                    val resolved = resp.request.url.toString()
                    if (resolved.startsWith("http") && resolved != task.url && !resolved.contains("error")) {
                        task.url = resolved
                        refreshed = true
                    }
                    val setCookies = resp.headers("Set-Cookie")
                        .mapNotNull { it.substringBefore(";").takeIf { kv -> kv.contains("=") } }
                        .joinToString("; ")
                    if (setCookies.isNotBlank()) {
                        newHeaders["Cookie"] = mergeCookies(newHeaders["Cookie"], setCookies)
                        refreshed = true
                    }
                }
            } catch (_: Exception) {}
        }

        task.headers = newHeaders
        HttpClientProvider.resetConnections()
        return refreshed
    }
}

/**
 * 原生 FFmpeg + 多线程高速下载引擎
 * - 集成 FFmpegKit 真混流封装，彻底解决 B站/M3U8 音画丢失与合并失败
 * - 移植 PC 端主动打破限速 (Active Throttle Breaking)：实时监测 1s 瞬时速率与峰值回落，自动刷新令牌与重建链路
 * - 分片级/分块级断点续传，暂停/刷新令牌/重连不丢失已完成进度
 */
class DownloadRunner(
    private val context: Context,
    private val task: DownloadTask,
    private val onProgress: () -> Unit
) {
    private val cancelled = AtomicBoolean(false)
    private val superseded = AtomicBoolean(false)
    private val tokenBoostRequested = AtomicBoolean(false)
    private var job: Job? = null
    val startedAtMs: Long = System.currentTimeMillis()

    @Volatile
    var isFinishing: Boolean = false
        private set

    fun cancel(supersededByNew: Boolean = false) {
        if (supersededByNew) superseded.set(true)
        cancelled.set(true)
        job?.cancel()
    }

    fun isAlive(): Boolean = (job?.isActive == true) || (!isFinishing && System.currentTimeMillis() - startedAtMs < 3000L)

    fun requestTokenBoost() {
        tokenBoostRequested.set(true)
    }

    fun start(scope: CoroutineScope, onComplete: (DownloadRunner, Boolean, String) -> Unit) {
        job = scope.launch(Dispatchers.IO) {
            var completedSuccess = false
            var completionMsg = ""
            try {
                if (cancelled.get()) {
                    task.status = TaskStatus.PAUSED
                    task.speedText = "已暂停"
                    completionMsg = "任务已暂停"
                    return@launch
                }
                task.status = TaskStatus.DOWNLOADING
                task.errorMsg = ""
                onProgress()

                val lowerUrl = task.url.lowercase().split("?")[0]
                val isBiliLink = task.mediaType == "bili_dash" || lowerUrl.contains("bilivideo") || lowerUrl.contains("hdslb.com")
                val hasRangeFrag = task.url.contains("range=", ignoreCase = true) || task.audioUrl.contains("range=", ignoreCase = true)
                val needsBiliRecovery = isBiliLink && (task.audioUrl.isBlank() || hasRangeFrag) &&
                    !lowerUrl.contains("302") && task.pageUrl.contains("bilibili.com")

                if (needsBiliRecovery) {
                    task.speedText = "正在补齐 B站完整高清音视频轨..."
                    onProgress()
                    CredentialRefresher.refreshTaskCredentials(task, rotateUa = false)
                }

                // 补全 B站 等防盗链必需请求头
                if (isBiliLink || task.pageUrl.contains("bilibili.com")) {
                    if (task.headers["Referer"].isNullOrBlank()) task.headers["Referer"] = "https://www.bilibili.com/"
                    if (task.headers["Origin"].isNullOrBlank()) task.headers["Origin"] = "https://www.bilibili.com"
                }

                val safeName = SegmentCacheHelper.sanitizeFileName(task.title)
                val workRoot = File(context.getExternalFilesDir(null), "downloads")
                val outDir = if (task.subDir.isNotBlank()) File(workRoot, task.subDir) else workRoot
                outDir.mkdirs()

                val isM3u8 = task.mediaType == "m3u8" || lowerUrl.contains(".m3u8") || lowerUrl.contains("/api/hls/")
                var outFile: File = when {
                    isM3u8 -> downloadM3u8(outDir, safeName)
                    task.mediaType == "live_photo" -> downloadLivePhoto(outDir, safeName)
                    task.audioUrl.isNotBlank() -> downloadDashDualTrack(outDir, safeName)
                    else -> downloadSingleFile(outDir, safeName)
                }

                if (cancelled.get()) {
                    completionMsg = "已暂停/取消"
                    return@launch
                }

                if (isM3u8 && task.segmentsOnly) {
                    task.outputPath = ""
                    task.cacheFolderPath = outFile.absolutePath
                    task.progress = 100
                    task.speedText = "分片已就绪"
                    task.status = TaskStatus.COMPLETED
                    task.missingSegmentsSummary = ""
                    completedSuccess = true
                    completionMsg = "仅分片下载完成（未合并 · 目录: ${outFile.name}）"
                    onProgress()
                    return@launch
                }

                val desiredFmt = task.targetFormat.trim().lowercase()
                if (task.mediaType != "live_photo" && task.mediaType != "image" &&
                    desiredFmt.isNotEmpty() && desiredFmt !in setOf("auto", "original") &&
                    outFile.extension.lowercase() != desiredFmt
                ) {
                    task.status = TaskStatus.MUXING
                    task.speedText = "正在转换为 ${desiredFmt.uppercase()}..."
                    onProgress()
                    val convTarget = File(outFile.parentFile, "${outFile.nameWithoutExtension}.$desiredFmt")
                    if (AndroidMediaMuxer.convertFileFormat(outFile, desiredFmt, convTarget)) {
                        if (!task.keepSegments && outFile.absolutePath != convTarget.absolutePath) {
                            outFile.delete()
                        }
                        outFile = convTarget
                    }
                }

                // 可选后处理：弹幕爬取与合并 (save_only / burn / soft)
                val dmMode = task.danmakuMergeMode.trim().lowercase()
                if (dmMode in setOf("save_only", "burn", "soft") && outFile.isFile) {
                    try {
                        task.status = TaskStatus.MUXING
                        task.speedText = "正在爬取弹幕..."
                        onProgress()
                        val dmSrc = task.danmakuSource.ifBlank { task.pageUrl.ifBlank { task.url } }
                        val crawl = DanmakuEngine.crawlAuto(dmSrc, headers = task.headers)
                        if (crawl.items.isNotEmpty()) {
                            val baseDir = outFile.parentFile ?: context.filesDir
                            val baseName = outFile.nameWithoutExtension
                            val xmlOut = File(baseDir, "$baseName.xml")
                            val assOut = File(baseDir, "$baseName.ass")
                            DanmakuEngine.saveXml(crawl.items, xmlOut)
                            val (vw, vh) = DanmakuEngine.probeVideoResolution(outFile)
                            DanmakuEngine.convertToAss(crawl.items, assOut, width = vw, height = vh)
                            if (AppConfig.saveToGallery || AppConfig.customSaveUri.isNotBlank()) {
                                try { AndroidMediaMuxer.exportToPublicDownloads(context, xmlOut, task.subDir) } catch (_: Throwable) {}
                                try { AndroidMediaMuxer.exportToPublicDownloads(context, assOut, task.subDir) } catch (_: Throwable) {}
                            }
                            if (dmMode == "burn" || dmMode == "soft") {
                                task.speedText = "正在合并弹幕..."
                                onProgress()
                                val dmOut = if (dmMode == "soft") File(baseDir, "${baseName}_danmaku.mkv") else File(baseDir, "${baseName}_danmaku.mp4")
                                if (DanmakuEngine.mergeWithVideo(context, outFile, assOut, dmOut, mode = dmMode)) {
                                    outFile = dmOut
                                }
                            }
                        }
                    } catch (_: Throwable) {}
                }

                task.outputPath = outFile.absolutePath
                task.totalBytes = outFile.length()
                task.downloadedBytes = outFile.length()
                task.progress = 100
                task.speedText = "完成"
                task.status = TaskStatus.COMPLETED
                task.missingSegmentsSummary = ""

                // 清理该任务非保留的临时分片目录
                if (!task.keepSegments) {
                    try { File(context.cacheDir, "seg_${task.id}").deleteRecursively() } catch (_: Exception) {}
                }
                try { File(context.cacheDir, "dash_${task.id}").deleteRecursively() } catch (_: Exception) {}
                try { File(outFile.parentFile, ".parts_${outFile.name}").deleteRecursively() } catch (_: Exception) {}

                var exported = ""
                try {
                    if (AppConfig.saveToGallery || AppConfig.customSaveUri.isNotBlank()) {
                        if (task.mediaType == "live_photo" && outFile.extension.lowercase() !in setOf("mp4", "mov")) {
                            exported = AndroidMediaMuxer.exportSingleLivePhotoToGallery(context, outFile, AppConfig.livePhotoProfile)
                        } else {
                            exported = AndroidMediaMuxer.exportToPublicDownloads(context, outFile, task.subDir)
                        }
                    }
                } catch (_: Throwable) {}
                task.exportedUri = exported
                completedSuccess = true
                completionMsg = "下载完成"
                onProgress()
            } catch (e: CancellationException) {
                if (!superseded.get()) {
                    task.status = TaskStatus.PAUSED
                    task.speedText = "已暂停"
                    completionMsg = "任务已暂停"
                    onProgress()
                }
            } catch (e: Throwable) {
                if (!superseded.get()) {
                    if (cancelled.get()) {
                        task.status = TaskStatus.PAUSED
                        task.speedText = "已暂停"
                        completionMsg = "任务已暂停"
                    } else {
                        task.status = TaskStatus.ERROR
                        task.errorMsg = e.message ?: "下载异常"
                        task.speedText = "失败"
                        completionMsg = task.errorMsg
                    }
                    onProgress()
                }
            } finally {
                isFinishing = true
                onComplete(this@DownloadRunner, completedSuccess, completionMsg)
            }
        }
    }

    private fun buildRequest(url: String): Request {
        val builder = Request.Builder().url(url)
        val ua = task.headers["User-Agent"] ?: AppConfig.getUserAgentString()
        builder.header("User-Agent", ua)
        task.headers.forEach { (k, v) ->
            if (v.isNotBlank() && !k.equals("User-Agent", true)) {
                builder.header(k, v)
            }
        }
        return builder.build()
    }

    private fun fetchBytes(url: String, allowRefresh: Boolean = true): ByteArray? {
        var didRefresh = false
        for (retry in 0..3) {
            if (cancelled.get()) return null
            val client = HttpClientProvider.getClient(task.proxyOverride)
            try {
                client.newCall(buildRequest(url)).execute().use { resp ->
                    if (resp.isSuccessful) {
                        val bytes = resp.body?.bytes()
                        if (bytes != null && bytes.isNotEmpty()) return bytes
                    } else if (resp.code in listOf(401, 403, 410, 412, 416) && allowRefresh && !didRefresh) {
                        didRefresh = true
                        if (TaskManager.isTokenRefreshEnabled(task)) {
                            task.speedText = "HTTP ${resp.code} 自动刷新令牌..."
                            onProgress()
                            CredentialRefresher.refreshTaskCredentials(task, rotateUa = true)
                        }
                    }
                }
            } catch (_: Exception) {
                if (retry < 3) Thread.sleep(400)
            }
        }
        return null
    }

    private fun unwrapMediaBytes(raw: ByteArray): ByteArray {
        if (raw.size < 16) return raw
        val pngMagic = byteArrayOf(137.toByte(), 80, 78, 71, 13, 10, 26, 10)
        for (i in pngMagic.indices) {
            if (raw[i] != pngMagic[i]) return raw
        }
        val buf = ByteBuffer.wrap(raw).order(ByteOrder.BIG_ENDIAN)
        var pos = 8
        while (pos + 8 <= raw.size) {
            val len = buf.getInt(pos)
            val ctype = buf.getInt(pos + 4)
            val x = pos + 8
            if (len < 0 || x + len > raw.size) break
            if (ctype == 1919898980) { // 'roUd'
                val flags = raw[x].toInt()
                val payload = raw.copyOfRange(x + 1, x + len)
                return if ((flags and 1) != 0) inflateZlib(payload) else payload
            }
            pos = x + len + 4
        }
        return raw
    }

    private fun inflateZlib(data: ByteArray): ByteArray {
        val inflater = Inflater()
        inflater.setInput(data)
        val out = ByteArrayOutputStream(data.size * 2)
        val tmp = ByteArray(4096)
        while (!inflater.finished()) {
            val n = inflater.inflate(tmp)
            if (n <= 0) break
            out.write(tmp, 0, n)
        }
        inflater.end()
        return out.toByteArray()
    }

    /**
     * 移植 PC 端主动打破限速监控器（Rolling 1s window + 限速/跌落检测）
     */
    private class ThrottleMonitor {
        private var startMs = System.currentTimeMillis()
        private var sampleMs = System.currentTimeMillis()
        private var sampleBytes = 0L
        private var smoothBps = 0.0
        private var peakBps = 0.0
        private var lowSpeedStartMs = 0L
        private var lastRefreshMs = 0L
        private var refreshCount = 0

        fun updateAndCheckBoost(totalBytes: Long, remainingRatio: Double, manualFlag: AtomicBoolean): Pair<Double, Boolean> {
            val now = System.currentTimeMillis()
            val dtSec = (now - sampleMs) / 1000.0
            if (dtSec >= 0.8) {
                val inst = ((totalBytes - sampleBytes).coerceAtLeast(0L)) / dtSec
                smoothBps = if (smoothBps <= 0.0) inst else 0.7 * inst + 0.3 * smoothBps
                if (smoothBps > peakBps) peakBps = smoothBps
                sampleBytes = totalBytes
                sampleMs = now
            }

            if (manualFlag.compareAndSet(true, false)) {
                lastRefreshMs = now
                lowSpeedStartMs = 0L
                refreshCount++
                return smoothBps to true
            }

            val elapsedMs = now - startMs
            if (refreshCount < 8 && elapsedMs >= 9000L && remainingRatio > 0.04 && (now - lastRefreshMs >= 20000L)) {
                val inThrottleZone = smoothBps in (25 * 1024.0)..(620 * 1024.0)
                val speedDropped = (peakBps > 1.2 * 1024 * 1024 && smoothBps < peakBps * 0.25) ||
                    (elapsedMs >= 15000L && inThrottleZone)
                if (inThrottleZone && speedDropped) {
                    if (lowSpeedStartMs == 0L) {
                        lowSpeedStartMs = now
                    } else if (now - lowSpeedStartMs >= 6500L) {
                        lastRefreshMs = now
                        lowSpeedStartMs = 0L
                        refreshCount++
                        return smoothBps to true
                    }
                } else {
                    lowSpeedStartMs = 0L
                }
            }
            return smoothBps to false
        }
    }

    private data class HlsPlaylistParsed(
        val baseUrl: String,
        val segments: List<String>,
        val segmentKeyUrls: List<String> = emptyList(),
        val segmentIvs: List<ByteArray?> = emptyList(),
        val initUrl: String = "",
        val durations: List<Double> = emptyList(),
        val discontinuities: List<Int> = emptyList(),
        val originalIndices: List<Int> = emptyList(),
        val mediaSeqOffset: Int = 0
    )

    private fun parseSegmentPlaylist(playlistUrl: String, m3u8Text: String): HlsPlaylistParsed {
        var curKeyUrl = ""
        var curIv: ByteArray? = null
        var initUrl = ""
        var mediaSeqOffset = 0
        val segments = mutableListOf<String>()
        val segmentKeyUrls = mutableListOf<String>()
        val segmentIvs = mutableListOf<ByteArray?>()
        val durations = mutableListOf<Double>()
        val discontinuities = mutableListOf<Int>()
        val originalIndices = mutableListOf<Int>()
        val querySuffix = if (playlistUrl.contains("?")) playlistUrl.substringAfter("?") else if (task.url.contains("?")) task.url.substringAfter("?") else ""
        var curDur = 0.0
        var curDiscont = 0

        for (rawLine in m3u8Text.lines()) {
            val line = rawLine.trim()
            if (line.isEmpty()) continue
            if (line.startsWith("#EXT-X-MEDIA-SEQUENCE:")) {
                mediaSeqOffset = line.removePrefix("#EXT-X-MEDIA-SEQUENCE:").trim().toIntOrNull() ?: 0
                continue
            }
            if (line.startsWith("#EXT-X-DISCONTINUITY")) {
                if (segments.isNotEmpty()) curDiscont++
                continue
            }
            if (line.startsWith("#EXTINF:")) {
                curDur = line.removePrefix("#EXTINF:").substringBefore(",").trim().toDoubleOrNull() ?: 0.0
                continue
            }
            if (line.startsWith("#EXT-X-MAP")) {
                val uriMatch = Regex("URI=\"([^\"]+)\"").find(line)
                if (uriMatch != null && initUrl.isEmpty()) {
                    initUrl = URL(URL(playlistUrl), uriMatch.groupValues[1]).toString()
                    if (querySuffix.isNotEmpty() && !initUrl.contains("?")) initUrl = "$initUrl?$querySuffix"
                }
                continue
            }
            if (line.startsWith("#EXT-X-KEY")) {
                if (line.contains("METHOD=NONE", ignoreCase = true)) {
                    curKeyUrl = ""
                    curIv = null
                } else if (line.contains("AES-128", ignoreCase = true)) {
                    val uriMatch = Regex("URI=[\"']([^\"']+)[\"']").find(line)
                    curKeyUrl = if (uriMatch != null) {
                        var ku = URL(URL(playlistUrl), uriMatch.groupValues[1]).toString()
                        if (querySuffix.isNotEmpty() && !ku.contains("?")) ku = "$ku?$querySuffix"
                        ku
                    } else ""
                    val ivMatch = Regex("IV=0[xX]([0-9a-fA-F]+)").find(line)
                    curIv = if (ivMatch != null) hexToBytes(ivMatch.groupValues[1]) else null
                }
                continue
            }
            if (line.startsWith("#")) continue
            var segUrl = URL(URL(playlistUrl), line).toString()
            if (querySuffix.isNotEmpty() && !segUrl.contains("?")) {
                segUrl = "$segUrl?$querySuffix"
            }
            originalIndices.add(segments.size)
            segments.add(segUrl)
            segmentKeyUrls.add(curKeyUrl)
            segmentIvs.add(curIv)
            durations.add(curDur)
            discontinuities.add(curDiscont)
            curDur = 0.0
        }
        return HlsPlaylistParsed(playlistUrl, segments, segmentKeyUrls, segmentIvs, initUrl, durations, discontinuities, originalIndices, mediaSeqOffset)
    }

    private fun detectSuspectedAdIndices(parsed: HlsPlaylistParsed): Set<Int> {
        if (parsed.segments.size < 3) return emptySet()
        data class SegMeta(val idx1: Int, val sig: String, val fname: String, val grp: Int, val dur: Double, val url: String)
        val metas = mutableListOf<SegMeta>()
        val grpDurMap = HashMap<Int, Double>()
        val grpCntMap = HashMap<Int, Int>()
        val sigDurMap = HashMap<String, Double>()
        val sigCntMap = HashMap<String, Int>()
        val fnameGroups = HashMap<String, HashSet<Int>>()

        for (i in parsed.segments.indices) {
            val u = parsed.segments[i]
            val grp = parsed.discontinuities.getOrNull(i) ?: 0
            val dur = parsed.durations.getOrNull(i) ?: 0.0
            val kUrl = parsed.segmentKeyUrls.getOrNull(i) ?: ""
            val (host, prefix, fname) = try {
                val pu = URL(u)
                val parts = pu.path.split("/").filter { it.isNotEmpty() }
                val pre = if (parts.size > 1) parts.dropLast(1).take(3).joinToString("/") else ""
                Triple(pu.host.lowercase(), pre, parts.lastOrNull().orEmpty())
            } catch (_: Exception) {
                Triple("", "", "")
            }
            val sig = "$host|$prefix|$kUrl"
            metas.add(SegMeta((parsed.originalIndices.getOrNull(i) ?: i) + 1, sig, fname, grp, dur, u))
            grpDurMap[grp] = (grpDurMap[grp] ?: 0.0) + dur
            grpCntMap[grp] = (grpCntMap[grp] ?: 0) + 1
            sigDurMap[sig] = (sigDurMap[sig] ?: 0.0) + maxOf(dur, 1.0)
            sigCntMap[sig] = (sigCntMap[sig] ?: 0) + 1
            if (fname.isNotEmpty()) fnameGroups.getOrPut(fname) { HashSet() }.add(grp)
        }

        val totalDur = sigDurMap.values.sum()
        val mainSig = sigDurMap.keys.maxWithOrNull(compareBy({ sigDurMap[it] ?: 0.0 }, { sigCntMap[it] ?: 0 })) ?: return emptySet()
        val adRe = Regex("(?:/ad/|/ads/|/advert|/guanggao)", RegexOption.IGNORE_CASE)
        val out = HashSet<Int>()
        for (m in metas) {
            if (adRe.containsMatchIn(m.url)) {
                out.add(m.idx1)
                continue
            }
            if (grpDurMap.size > 1 && m.sig != mainSig) {
                val gDur = grpDurMap[m.grp] ?: 0.0
                val gCnt = grpCntMap[m.grp] ?: 0
                val repeated = m.fname.isNotEmpty() && (fnameGroups[m.fname]?.size ?: 0) >= 2
                if (repeated || (totalDur > 45.0 && gDur < totalDur * 0.28 && gDur <= 45.0) || (metas.size >= 15 && gCnt <= 10 && gDur <= 40.0)) {
                    out.add(m.idx1)
                }
            }
        }
        return out
    }

    private fun filterExcludedSegments(parsed: HlsPlaylistParsed, excluded1Based: Set<Int>): HlsPlaylistParsed {
        if (excluded1Based.isEmpty()) return parsed
        val keepIdx = parsed.segments.indices.filter { i ->
            val idx1 = (parsed.originalIndices.getOrNull(i) ?: i) + 1
            idx1 !in excluded1Based
        }
        if (keepIdx.isEmpty()) return parsed
        return HlsPlaylistParsed(
            baseUrl = parsed.baseUrl,
            segments = keepIdx.map { parsed.segments[it] },
            segmentKeyUrls = keepIdx.map { parsed.segmentKeyUrls.getOrNull(it) ?: "" },
            segmentIvs = keepIdx.map { parsed.segmentIvs.getOrNull(it) },
            initUrl = parsed.initUrl,
            durations = keepIdx.map { parsed.durations.getOrNull(it) ?: 0.0 },
            discontinuities = keepIdx.map { parsed.discontinuities.getOrNull(it) ?: 0 },
            originalIndices = keepIdx.map { parsed.originalIndices.getOrNull(it) ?: it },
            mediaSeqOffset = parsed.mediaSeqOffset
        )
    }

    private fun slicePlaylistRange(parsed: HlsPlaylistParsed, start1Based: Int, end1Based: Int): HlsPlaylistParsed {
        if (parsed.segments.isEmpty() || start1Based <= 0) return parsed
        val sIdx = (start1Based - 1).coerceIn(0, parsed.segments.size - 1)
        val eIdx = (if (end1Based > 0) end1Based - 1 else parsed.segments.size - 1).coerceIn(sIdx, parsed.segments.size - 1)
        return parsed.copy(
            segments = parsed.segments.subList(sIdx, eIdx + 1),
            segmentKeyUrls = if (parsed.segmentKeyUrls.size == parsed.segments.size) parsed.segmentKeyUrls.subList(sIdx, eIdx + 1) else parsed.segmentKeyUrls,
            segmentIvs = if (parsed.segmentIvs.size == parsed.segments.size) parsed.segmentIvs.subList(sIdx, eIdx + 1) else parsed.segmentIvs,
            durations = if (parsed.durations.size == parsed.segments.size) parsed.durations.subList(sIdx, eIdx + 1) else parsed.durations,
            discontinuities = if (parsed.discontinuities.size == parsed.segments.size) parsed.discontinuities.subList(sIdx, eIdx + 1) else parsed.discontinuities,
            originalIndices = if (parsed.originalIndices.size == parsed.segments.size) parsed.originalIndices.subList(sIdx, eIdx + 1) else (sIdx..eIdx).toList()
        )
    }

    private suspend fun downloadPlaylistSegments(
        parsed: HlsPlaylistParsed,
        tmpDir: File,
        prefix: String,
        progressBase: Int,
        progressSpan: Int,
        skipMerge: Boolean = false
    ): File? = coroutineScope {
        val totalCount = parsed.segments.size
        val doneCount = AtomicInteger(0)
        val totalDownloaded = AtomicLong(0)
        val failedIndices1Based = ConcurrentHashMap.newKeySet<Int>()
        val threads = (if (task.threadOverride > 0) task.threadOverride else AppConfig.threadCount).coerceIn(1, 24)
        val semaphore = Semaphore(threads)
        val monitor = ThrottleMonitor()
        val refreshLock = Any()

        val initFile = File(tmpDir, "${prefix}_init.bin")
        val initBytes = if (parsed.initUrl.isNotEmpty()) {
            if (initFile.exists() && initFile.length() > 0) initFile.readBytes()
            else fetchBytes(parsed.initUrl)?.also { initFile.writeBytes(it) }
        } else null

        val keyCache = ConcurrentHashMap<String, ByteArray>()
        parsed.segmentKeyUrls.distinct().filter { it.isNotEmpty() }.forEach { ku ->
            val kb = fetchBytes(ku)
            if (kb == null || kb.size != 16) {
                throw Exception("无法获取有效的 AES-128 解密密钥 (需 16 字节，实际 ${kb?.size ?: 0}): $ku")
            }
            keyCache[ku] = kb
        }

        val jobs = parsed.segments.mapIndexed { idx, segUrl ->
            async {
                semaphore.withPermit {
                    if (cancelled.get()) return@withPermit
                    val mediaSeq = parsed.originalIndices.getOrNull(idx) ?: idx
                    val segFile = File(tmpDir, "${prefix}_%05d.ts".format(mediaSeq))
                    val bytesLen: Long
                    if (segFile.exists() && segFile.length() > 0) {
                        bytesLen = segFile.length()
                    } else {
                        val rawBytes = fetchBytes(segUrl)
                        if (rawBytes == null) {
                            failedIndices1Based.add(mediaSeq + 1)
                            return@withPermit
                        }
                        var bytes = unwrapMediaBytes(rawBytes)
                        val kUrl = parsed.segmentKeyUrls.getOrNull(idx).orEmpty()
                        val kBytes = if (kUrl.isNotEmpty()) keyCache[kUrl] else null
                        if (kBytes != null) {
                            val segIv = parsed.segmentIvs.getOrNull(idx)
                            bytes = decryptAes128(bytes, kBytes, segIv ?: defaultIv(parsed.mediaSeqOffset + mediaSeq))
                        }
                        val tmpSeg = File(tmpDir, "${segFile.name}.tmp")
                        FileOutputStream(tmpSeg).use { it.write(bytes) }
                        if (!tmpSeg.renameTo(segFile)) {
                            tmpSeg.copyTo(segFile, overwrite = true)
                            tmpSeg.delete()
                        }
                        bytesLen = bytes.size.toLong()
                    }

                    val done = doneCount.incrementAndGet()
                    val dlBytes = totalDownloaded.addAndGet(bytesLen)
                    val remRatio = (totalCount - done).toDouble() / totalCount.coerceAtLeast(1)
                    val (bps, needBoost) = synchronized(monitor) {
                        monitor.updateAndCheckBoost(dlBytes, remRatio, tokenBoostRequested)
                    }
                    if (needBoost && !cancelled.get() && TaskManager.isTokenRefreshEnabled(task)) {
                        synchronized(refreshLock) {
                            task.speedText = "智能刷新令牌提速中..."
                            onProgress()
                            CredentialRefresher.refreshTaskCredentials(task, rotateUa = true)
                        }
                    }
                    task.downloadedBytes = dlBytes
                    task.progress = (progressBase + (done * progressSpan.toDouble()) / totalCount).toInt().coerceIn(1, 95)
                    task.speedText = if (!needBoost) formatSpeed(bps.toLong()) else "已刷新令牌提速"
                    onProgress()
                }
            }
        }
        jobs.awaitAll()
        if (cancelled.get()) throw CancellationException()

        if (failedIndices1Based.isNotEmpty()) {
            val sortedMiss = failedIndices1Based.toList().sorted()
            val (_, missRangeStr) = SegmentCacheHelper.formatIndexRanges(sortedMiss)
            task.missingSegmentsSummary = missRangeStr
            task.cacheFolderPath = tmpDir.absolutePath
            throw Exception("部分分片下载失败 (缺失 $missRangeStr，已保留成功分片于目录 ${tmpDir.name})")
        }

        if (skipMerge) {
            return@coroutineScope null
        }

        val extOut = if (initBytes != null) "mp4" else "ts"
        val mergedFile = File(tmpDir, "${prefix}_merged.$extOut")
        val targetFiles: List<File> = if (task.mergeScope == "with_existing" && prefix == "vseg") {
            SegmentCacheHelper.listSortedSegmentFiles(tmpDir)
        } else {
            parsed.segments.indices.map { i ->
                val seq = parsed.originalIndices.getOrNull(i) ?: i
                File(tmpDir, "${prefix}_%05d.ts".format(seq))
            }
        }
        FileOutputStream(mergedFile).use { fos ->
            if (initBytes != null) fos.write(initBytes)
            for (segFile in targetFiles) {
                if (segFile.exists()) {
                    segFile.inputStream().use { it.copyTo(fos) }
                }
            }
        }
        mergedFile
    }

    private suspend fun downloadM3u8(outDir: File, safeName: String): File = coroutineScope {
        val rawM3u8 = fetchBytes(task.url) ?: throw Exception("无法拉取 M3U8 清单 (请下拉刷新令牌或检查网络)")
        var m3u8Text = String(unwrapMediaBytes(rawM3u8), Charsets.UTF_8)
        var baseUrl = task.url
        var audioPlaylistUrl = ""

        if (m3u8Text.contains("#EXT-X-STREAM-INF")) {
            val lines = m3u8Text.lines()
            val audioGroups = mutableMapOf<String, String>()
            for (l in lines) {
                val trimL = l.trim()
                if (trimL.startsWith("#EXT-X-MEDIA") && trimL.contains("TYPE=AUDIO", ignoreCase = true)) {
                    val gid = Regex("GROUP-ID=\"([^\"]+)\"").find(trimL)?.groupValues?.get(1) ?: ""
                    val uri = Regex("URI=\"([^\"]+)\"").find(trimL)?.groupValues?.get(1) ?: ""
                    if (uri.isNotEmpty()) {
                        val absUri = URL(URL(baseUrl), uri).toString()
                        if (!audioGroups.containsKey(gid) || trimL.contains("DEFAULT=YES", ignoreCase = true)) {
                            audioGroups[gid] = absUri
                        }
                    }
                }
            }

            var bestUrl = ""
            var bestBw = -1L
            var bestAudioGroup = ""
            for (i in lines.indices) {
                val l = lines[i].trim()
                if (l.startsWith("#EXT-X-STREAM-INF") && i + 1 < lines.size) {
                    val bw = Regex("BANDWIDTH=(\\d+)").find(l)?.groupValues?.get(1)?.toLongOrNull() ?: 0L
                    val nextLine = lines[i + 1].trim()
                    if (nextLine.isNotEmpty() && !nextLine.startsWith("#") && bw >= bestBw) {
                        bestBw = bw
                        bestUrl = URL(URL(baseUrl), nextLine).toString()
                        bestAudioGroup = Regex("AUDIO=\"([^\"]+)\"").find(l)?.groupValues?.get(1) ?: ""
                    }
                }
            }
            if (bestUrl.isNotEmpty()) {
                baseUrl = bestUrl
                val subBytes = fetchBytes(bestUrl) ?: throw Exception("无法拉取清晰度子清单")
                m3u8Text = String(unwrapMediaBytes(subBytes), Charsets.UTF_8)
                audioPlaylistUrl = audioGroups[bestAudioGroup] ?: audioGroups.values.firstOrNull() ?: ""
            }
        }

        val parsedVideoRaw = parseSegmentPlaylist(baseUrl, m3u8Text)
        if (parsedVideoRaw.segments.isEmpty()) throw Exception("M3U8 中未解析到有效切片")
        val autoAds = if (TaskManager.isAdFilterEnabled(task)) {
            detectSuspectedAdIndices(parsedVideoRaw)
        } else emptySet()
        val allExcluded = task.excludedSegments.toSet() + autoAds
        val parsedVideoFiltered = filterExcludedSegments(parsedVideoRaw, allExcluded)
        val parsedVideo = slicePlaylistRange(parsedVideoFiltered, task.segmentStart, task.segmentEnd)

        var parsedAudio: HlsPlaylistParsed? = null
        if (audioPlaylistUrl.isNotEmpty()) {
            val aRaw = fetchBytes(audioPlaylistUrl)
            if (aRaw != null) {
                val aText = String(unwrapMediaBytes(aRaw), Charsets.UTF_8)
                val pAudioRaw = parseSegmentPlaylist(audioPlaylistUrl, aText)
                if (pAudioRaw.segments.isNotEmpty()) {
                    parsedAudio = slicePlaylistRange(pAudioRaw, task.segmentStart, task.segmentEnd)
                }
            }
        }

        // 统一视频分片缓存目录（同视频多次分片/失败断点/补下共用同一文件夹，并保存清单元数据）
        val resolvedBaseTitle = task.baseTitle.ifBlank { SegmentCacheHelper.stripSegmentSuffix(safeName) }
        val tmpDir = SegmentCacheHelper.resolveVideoSegmentFolder(context, task.url, resolvedBaseTitle, task.targetFolder)
        try { File(tmpDir, "raw.m3u8").writeText(m3u8Text) } catch (_: Throwable) {}
        SegmentCacheHelper.writeSegMeta(tmpDir, task.url, resolvedBaseTitle, parsedVideoRaw.segments.size, allExcluded.toList())
        task.cacheFolderPath = tmpDir.absolutePath
        LocalStreamProxy.registerTaskCacheDir(task.id, tmpDir)

        var completedOk = false
        var keepDueToOtherHistory = false
        try {
            val videoSpan = if (parsedAudio != null) 75 else 95
            val mergedVideo = downloadPlaylistSegments(
                parsed = parsedVideo,
                tmpDir = tmpDir,
                prefix = "vseg",
                progressBase = 0,
                progressSpan = videoSpan,
                skipMerge = task.segmentsOnly
            )
            val mergedAudio = if (parsedAudio != null) {
                downloadPlaylistSegments(
                    parsed = parsedAudio,
                    tmpDir = tmpDir,
                    prefix = "aseg",
                    progressBase = 75,
                    progressSpan = 20,
                    skipMerge = task.segmentsOnly
                )
            } else null

            if (task.segmentsOnly) {
                completedOk = true
                keepDueToOtherHistory = true
                return@coroutineScope tmpDir
            }

            if (mergedVideo == null) {
                throw Exception("未生成可供合并的视频流分片")
            }

            task.status = TaskStatus.MUXING
            task.progress = 96
            task.speedText = if (task.transcodeMp4) "FFmpeg 合成转码 MP4 中..." else "FFmpeg 无损混流封装中..."
            onProgress()

            val curBatch1Based = parsedVideo.originalIndices.map { it + 1 }
            val resolvedOutName = SegmentCacheHelper.resolveMergeOutputName(
                rawName = resolvedBaseTitle,
                mergeScope = task.mergeScope,
                segIndices1Based = curBatch1Based,
                fallbackStart = task.segmentStart,
                fallbackEnd = task.segmentEnd
            )
            val finalMp4 = File(outDir, "$resolvedOutName.mp4")

            val batchSegFiles = parsedVideo.originalIndices.map { File(tmpDir, "vseg_%05d.ts".format(it)) }
            val allSegFiles = SegmentCacheHelper.listSortedSegmentFiles(tmpDir)
            if (task.mergeScope == "current_only") {
                val batchSet = batchSegFiles.map { it.name }.toSet()
                keepDueToOtherHistory = allSegFiles.any { it.name !in batchSet }
            }

            if (mergedAudio != null && AndroidMediaMuxer.muxVideoAndAudio(mergedVideo, mergedAudio, finalMp4)) {
                completedOk = true
                return@coroutineScope finalMp4
            }
            val segFilesToUse = if (task.mergeScope == "with_existing" && allSegFiles.isNotEmpty()) allSegFiles else batchSegFiles
            val initF = File(tmpDir, "vseg_init.bin").takeIf { it.exists() && it.length() > 0 }
            val hasDiscont = task.mergeScope == "current_only" && parsedVideo.discontinuities.distinct().size > 1
            if ((hasDiscont || task.transcodeMp4) && AndroidMediaMuxer.mergeSegmentsToMp4(
                    tmpDir = tmpDir,
                    segFiles = segFilesToUse,
                    initFile = initF,
                    discontinuityGroups = if (task.mergeScope == "current_only") parsedVideo.discontinuities else null,
                    outputMp4 = finalMp4,
                    transcodeMp4 = task.transcodeMp4
                )
            ) {
                completedOk = true
                return@coroutineScope finalMp4
            }
            if ((AppConfig.autoConvertMp4 || task.transcodeMp4) && AndroidMediaMuxer.remuxTsToMp4(mergedVideo, finalMp4)) {
                completedOk = true
                return@coroutineScope finalMp4
            }
            val fallbackExt = mergedVideo.extension.ifBlank { "ts" }
            val fallbackFile = File(outDir, "$resolvedOutName.$fallbackExt")
            mergedVideo.copyTo(fallbackFile, overwrite = true)
            completedOk = true
            return@coroutineScope fallbackFile
        } finally {
            LocalStreamProxy.unregisterTaskCacheDir(task.id)
            if (completedOk && !task.keepSegments && !task.segmentsOnly && !keepDueToOtherHistory) {
                tmpDir.deleteRecursively()
            }
        }
    }

    private suspend fun downloadDashDualTrack(outDir: File, safeName: String): File = coroutineScope {
        val tmpDir = File(context.cacheDir, "dash_${task.id}")
        tmpDir.mkdirs()
        var completedOk = false
        try {
            val videoTmp = File(tmpDir, "video.m4s")
            val audioTmp = File(tmpDir, "audio.m4s")
            val totalDl = AtomicLong(0)
            val monitor = ThrottleMonitor()

            task.speedText = "正在高速并发下载视频轨..."
            onProgress()
            downloadTrackResumable({ task.url }, videoTmp, totalDl, monitor, 0, 68)

            if (cancelled.get()) throw CancellationException()

            task.speedText = "正在下载高品质独立音频轨..."
            onProgress()
            downloadTrackResumable({ task.audioUrl }, audioTmp, totalDl, monitor, 68, 94)

            if (cancelled.get()) throw CancellationException()

            if (AndroidMediaMuxer.isHtmlOrInvalidFile(videoTmp) || AndroidMediaMuxer.isHtmlOrInvalidFile(audioTmp)) {
                // 凭证失效导致返回错误页时，强制刷新源站直链并重下校验
                task.speedText = "检测到音视频流失效，刷新令牌重新拉取..."
                onProgress()
                CredentialRefresher.refreshTaskCredentials(task, rotateUa = true)
                videoTmp.delete()
                audioTmp.delete()
                downloadTrackResumable({ task.url }, videoTmp, totalDl, monitor, 0, 68)
                downloadTrackResumable({ task.audioUrl }, audioTmp, totalDl, monitor, 68, 94)
            }

            task.status = TaskStatus.MUXING
            task.speedText = "FFmpeg 音画无损混流中..."
            task.progress = 96
            onProgress()

            val outMp4 = File(outDir, "$safeName.mp4")
            // 智能流探测：对于泛网站配对双流 (dual_dash)，若视频文件本身已自带原生音轨，优先保留其原生音画避免误被背景音乐替换；
            // 若视频轨无声音 (!vIn.second) 或为 B站标准 DASH，立即调用 FFmpeg 进行双轨无损合并！
            val vIn = AndroidMediaMuxer.probeStreamPresence(videoTmp)
            if (task.mediaType == "dual_dash" && vIn.first && vIn.second) {
                task.speedText = "视频自身已含完整音画，正在封装标准 MP4..."
                onProgress()
                if (!AndroidMediaMuxer.remuxTsToMp4(videoTmp, outMp4)) {
                    videoTmp.copyTo(outMp4, overwrite = true)
                }
            } else {
                val ok = AndroidMediaMuxer.muxVideoAndAudio(videoTmp, audioTmp, outMp4)
                if (!ok || !outMp4.exists() || outMp4.length() < 1024) {
                    throw Exception("FFmpeg 音画双轨合成 MP4 失败（请下拉刷新令牌后重试）")
                }
            }
            completedOk = true
            outMp4
        } finally {
            LocalStreamProxy.unregisterTaskCacheDir(task.id)
            if (completedOk) tmpDir.deleteRecursively()
        }
    }

    private suspend fun downloadLivePhoto(outDir: File, safeName: String): File = coroutineScope {
        val baseName = safeName.removeSuffix(".jpg").removeSuffix(".jpeg").removeSuffix(".mp4").removeSuffix(".webp")
        val profile = AndroidMediaMuxer.resolveLivePhotoProfile(AppConfig.livePhotoProfile)
        val outFileName = AndroidMediaMuxer.formatLivePhotoFilename(task.id, profile)
        val tmpDir = File(context.cacheDir, "live_${task.id}").apply { mkdirs() }
        val coverTmp = File(tmpDir, "cover.img")
        val frameTmp = File(tmpDir, "cover_frame.jpg")
        val totalDl = AtomicLong(0)
        val monitor = ThrottleMonitor()
        try {
            task.speedText = "正在下载实况动态流..."
            onProgress()
            val motionFile = if (task.audioUrl.isNotBlank()) {
                downloadDashDualTrack(tmpDir, "motion")
            } else {
                val mp4Tmp = File(tmpDir, "motion.mp4")
                downloadTrackResumable({ task.url }, mp4Tmp, totalDl, monitor, 0, 72)
                mp4Tmp
            }

            if (cancelled.get()) throw CancellationException()
            var coverToUse: File? = null
            if (profile != "gif") {
                val coverUrl = task.coverUrl.trim()
                if (coverUrl.startsWith("http")) {
                    task.speedText = "正在下载实况无水印封面..."
                    onProgress()
                    try {
                        downloadTrackResumable({ coverUrl }, coverTmp, totalDl, monitor, 72, 88)
                        if (coverTmp.exists() && coverTmp.length() > 128) {
                            coverToUse = coverTmp
                        }
                    } catch (_: Throwable) {}
                }
                // 封面下载失败时，直接用原生 MediaMetadataRetriever 抽取视频首帧作为封面，绝不降级成纯视频文件
                if (coverToUse == null && AndroidMediaMuxer.extractCoverFrameFromVideo(motionFile, frameTmp)) {
                    coverToUse = frameTmp
                }
            }

            task.status = TaskStatus.MUXING
            task.speedText = when (profile) {
                "gif" -> "正在合成通用动态图 (.gif)..."
                "apple" -> "正在封装 iOS Live Photo (.livp)..."
                else -> "正在封装 [$profile] 原生动态实况图..."
            }
            task.progress = 94
            onProgress()

            val outLive = File(outDir, outFileName)
            val durMs = (task.durationSec.toLong() * 1000L).takeIf { it > 0L } ?: 3000L
            val muxOk = if (profile == "gif") {
                AndroidMediaMuxer.muxMotionPhoto(frameTmp, motionFile, outLive, profile = "gif", durationMs = durMs)
            } else if (coverToUse != null) {
                AndroidMediaMuxer.muxMotionPhoto(coverToUse, motionFile, outLive, profile = profile, durationMs = durMs)
            } else {
                false
            }
            if (muxOk) {
                task.outputPath = outLive.absolutePath
                return@coroutineScope outLive
            }
            // 极少数异常回退：保存为动态 GIF（仍为动态图），最后才回退 MP4
            val fallbackGif = File(outDir, "${outLive.nameWithoutExtension.removeSuffix(".MP")}.gif")
            if (AndroidMediaMuxer.muxMotionPhoto(frameTmp, motionFile, fallbackGif, profile = "gif", durationMs = durMs)) {
                task.outputPath = fallbackGif.absolutePath
                return@coroutineScope fallbackGif
            }
            val fallbackMp4 = File(outDir, "$baseName.mp4")
            motionFile.copyTo(fallbackMp4, overwrite = true)
            task.outputPath = fallbackMp4.absolutePath
            fallbackMp4
        } finally {
            tmpDir.deleteRecursively()
        }
    }

    private suspend fun downloadSingleFile(outDir: File, safeName: String): File = coroutineScope {
        var resolvedExt = VideoParser.inferUrlExtension(task.url)
        if (resolvedExt !in VideoParser.ALL_RESOURCE_EXTS) {
            try {
                val client = HttpClientProvider.getClient()
                val reqHead = buildRequest(task.url).newBuilder().head().build()
                client.newCall(reqHead).execute().use { r ->
                    if (r.code < 400) {
                        val ct = r.header("Content-Type") ?: ""
                        val cd = r.header("Content-Disposition") ?: ""
                        val cls = VideoParser.classifyDirectResource(task.url, ct, cd)
                        if (cls != null && cls.ext in VideoParser.ALL_RESOURCE_EXTS) {
                            resolvedExt = cls.ext
                        } else {
                            resolvedExt = VideoParser.inferUrlExtension(task.url, contentType = ct)
                        }
                    }
                }
            } catch (_: Exception) {}
        }
        if (resolvedExt !in VideoParser.ALL_RESOURCE_EXTS) {
            try {
                val client = HttpClientProvider.getClient()
                val reqRange = buildRequest(task.url).newBuilder().header("Range", "bytes=0-0").build()
                client.newCall(reqRange).execute().use { r ->
                    if (r.code == 200 || r.code == 206) {
                        val ct = r.header("Content-Type") ?: ""
                        val cd = r.header("Content-Disposition") ?: ""
                        val cls = VideoParser.classifyDirectResource(task.url, ct, cd)
                        if (cls != null && cls.ext in VideoParser.ALL_RESOURCE_EXTS) {
                            resolvedExt = cls.ext
                        } else {
                            resolvedExt = VideoParser.inferUrlExtension(task.url, contentType = ct)
                        }
                    }
                }
            } catch (_: Exception) {}
        }
        val ext = when {
            resolvedExt in VideoParser.ALL_RESOURCE_EXTS -> resolvedExt
            task.mediaType == "image" -> "jpg"
            task.mediaType == "audio" -> "m4a"
            task.mediaType == "file" -> "bin"
            else -> "mp4"
        }
        val outFile = File(outDir, "$safeName.$ext")
        task.outputPath = outFile.absolutePath
        val totalDl = AtomicLong(0)
        val monitor = ThrottleMonitor()

        downloadTrackResumable({ task.url }, outFile, totalDl, monitor, 0, 98)

        if (ext in listOf("flv", "ts", "mkv", "webm") && AppConfig.autoConvertMp4 && task.mediaType != "file" && task.mediaType != "image") {
            val mp4Out = File(outDir, "$safeName.mp4")
            if (mp4Out.absolutePath != outFile.absolutePath) {
                task.status = TaskStatus.MUXING
                task.speedText = "正在封装标准 MP4..."
                onProgress()
                if (AndroidMediaMuxer.remuxTsToMp4(outFile, mp4Out)) {
                    outFile.delete()
                    return@coroutineScope mp4Out
                }
            }
        }
        outFile
    }

    /**
     * 移植 PC 端多线程 Range 分块 + 单流断点续传 + 自动刷新令牌加速
     */
    private suspend fun downloadTrackResumable(
        urlSupplier: () -> String,
        destFile: File,
        sharedDl: AtomicLong,
        monitor: ThrottleMonitor,
        progStart: Int,
        progSpanStartToEnd: Int
    ) = coroutineScope {
        val threads = (if (task.threadOverride > 0) task.threadOverride else AppConfig.threadCount).coerceIn(1, 24)
        var targetUrl = urlSupplier()
        var totalLen = -1L
        var acceptRanges = false

        // 先探测资源长度与 Range 支持，若遇 401/403/412 自动刷新令牌后再试
        for (probeTry in 0..1) {
            var retryProbe = false
            try {
                val client = HttpClientProvider.getClient()
                val probeReq = buildRequest(targetUrl).newBuilder().header("Range", "bytes=0-0").build()
                client.newCall(probeReq).execute().use { r ->
                    if (r.code == 206 || r.code == 200) {
                        acceptRanges = r.code == 206 || (r.header("Accept-Ranges") ?: "").contains("bytes", ignoreCase = true)
                        val cr = r.header("Content-Range") ?: ""
                        if (cr.contains("/")) {
                            totalLen = cr.substringAfterLast("/").trim().toLongOrNull() ?: -1L
                        }
                        if (totalLen <= 0L && r.code == 200) {
                            totalLen = r.header("Content-Length")?.toLongOrNull() ?: -1L
                        }
                    } else if (r.code in listOf(401, 403, 410, 412) && probeTry == 0) {
                        CredentialRefresher.refreshTaskCredentials(task, rotateUa = true)
                        targetUrl = urlSupplier()
                        retryProbe = true
                    }
                }
            } catch (_: Exception) {
                break
            }
            if (!retryProbe) break
        }

        if (acceptRanges && totalLen >= 2 * 1024 * 1024 && threads > 1) {
            task.totalBytes = maxOf(task.totalBytes, totalLen)
            val partDir = File(destFile.parentFile, ".parts_${destFile.name}")
            partDir.mkdirs()

            val chunkSize = (totalLen / threads).coerceAtLeast(256 * 1024)
            // 校验分块元数据：若暂停期间用户修改了线程数导致分块边界变化，清空旧分块防止拼接错位损坏
            val metaFile = File(partDir, ".meta")
            val metaSig = "$totalLen|$threads|$chunkSize"
            val prevSig = if (metaFile.exists()) runCatching { metaFile.readText().trim() }.getOrDefault("") else ""
            if (prevSig != metaSig) {
                partDir.listFiles()?.forEach { if (it.name.startsWith("p_")) it.delete() }
                runCatching { metaFile.writeText(metaSig) }
            }
            val ranges = mutableListOf<Pair<Long, Long>>()
            var s = 0L
            while (s < totalLen) {
                val e = minOf(s + chunkSize - 1, totalLen - 1)
                ranges.add(s to e)
                s = e + 1
            }

            // 统计已存在的分块续传字节
            var preDone = 0L
            ranges.forEachIndexed { idx, (rs, re) ->
                val pf = File(partDir, "p_$idx")
                if (pf.exists()) {
                    val expected = re - rs + 1
                    val plen = pf.length().coerceIn(0L, expected)
                    if (pf.length() != plen) pf.delete() else preDone += plen
                }
            }
            if (preDone > 0) sharedDl.addAndGet(preDone)

            val sem = Semaphore(threads)
            val refreshLock = Any()
            val jobs = ranges.mapIndexed { idx, (rs, re) ->
                async {
                    sem.withPermit {
                        val partFile = File(partDir, "p_$idx")
                        var curStart = rs + (if (partFile.exists()) partFile.length() else 0L)
                        if (curStart > re) return@withPermit

                        var attempt = 0
                        while (attempt < 5) {
                            if (cancelled.get()) throw CancellationException()
                            var boostedReconnect = false
                            try {
                                val reqUrl = urlSupplier()
                                val req = buildRequest(reqUrl).newBuilder()
                                    .header("Range", "bytes=$curStart-$re")
                                    .build()
                                HttpClientProvider.getClient(task.proxyOverride).newCall(req).execute().use { resp ->
                                    if (resp.code in listOf(401, 403, 410, 412)) {
                                        synchronized(refreshLock) {
                                            task.speedText = "HTTP ${resp.code} 刷新令牌中..."
                                            onProgress()
                                            CredentialRefresher.refreshTaskCredentials(task, rotateUa = true)
                                        }
                                        delay(500)
                                        attempt++
                                        boostedReconnect = true
                                    } else {
                                        if (resp.code == 200 && rs > 0L) {
                                            throw Exception("服务器忽略 Range 返回 HTTP 200，中止分块以避免文件损坏")
                                        }
                                        if (resp.code == 200 && curStart > rs) {
                                            throw Exception("服务器忽略 Range 返回 HTTP 200，避免追加损坏")
                                        }
                                        if (!resp.isSuccessful) throw Exception("Range HTTP ${resp.code}")
                                        val body = resp.body ?: throw Exception("空分块")
                                        val append = curStart > rs
                                        FileOutputStream(partFile, append).use { fos ->
                                            body.byteStream().use { inp ->
                                                val buf = ByteArray(32 * 1024)
                                                while (curStart <= re) {
                                                    if (cancelled.get()) throw CancellationException()
                                                    val maxRead = minOf(buf.size.toLong(), re - curStart + 1L).toInt()
                                                    val n = inp.read(buf, 0, maxRead)
                                                    if (n <= 0) break
                                                    fos.write(buf, 0, n)
                                                    curStart += n
                                                    val cur = sharedDl.addAndGet(n.toLong())
                                                    val remRatio = ((totalLen - cur).coerceAtLeast(0L)).toDouble() / totalLen.coerceAtLeast(1L)
                                                    val (bps, needBoost) = synchronized(monitor) {
                                                        monitor.updateAndCheckBoost(cur, remRatio, tokenBoostRequested)
                                                    }
                                                    task.downloadedBytes = cur
                                                    val span = (progSpanStartToEnd - progStart).coerceAtLeast(1)
                                                    task.progress = (progStart + (cur * span.toDouble() / totalLen.coerceAtLeast(1L))).toInt().coerceIn(progStart, progSpanStartToEnd)
                                                    if (needBoost && TaskManager.isTokenRefreshEnabled(task)) {
                                                        synchronized(refreshLock) {
                                                            task.speedText = "智能刷新令牌提速中..."
                                                            onProgress()
                                                            CredentialRefresher.refreshTaskCredentials(task, rotateUa = true)
                                                        }
                                                        boostedReconnect = true
                                                        break
                                                    }
                                                    task.speedText = "${formatSpeed(bps.toLong())} (${threads}线程)"
                                                    onProgress()
                                                }
                                            }
                                        }
                                    }
                                }
                                if (curStart > re) return@withPermit
                                if (!boostedReconnect) attempt++
                            } catch (ce: CancellationException) {
                                throw ce
                            } catch (e: Exception) {
                                attempt++
                                if (attempt >= 5) throw e
                                delay(500)
                            }
                        }
                    }
                }
            }
            jobs.awaitAll()
            if (cancelled.get()) throw CancellationException()

            FileOutputStream(destFile, false).use { outFos ->
                val buf = ByteArray(64 * 1024)
                for (idx in ranges.indices) {
                    val (rs, re) = ranges[idx]
                    val expectedLen = re - rs + 1L
                    val pf = File(partDir, "p_$idx")
                    if (!pf.exists() || pf.length() != expectedLen) {
                        throw Exception("分块 #$idx 不完整 (${if (pf.exists()) pf.length() else 0}/$expectedLen)")
                    }
                    pf.inputStream().use { inp ->
                        while (true) {
                            val n = inp.read(buf)
                            if (n <= 0) break
                            outFos.write(buf, 0, n)
                        }
                    }
                }
            }
            partDir.deleteRecursively()
            return@coroutineScope
        }

        // 单流支持断点续传 + 自动刷新令牌提速
        var downloadedForFile = if (destFile.exists()) destFile.length() else 0L
        if (downloadedForFile > 0) sharedDl.addAndGet(downloadedForFile)

        var attempt = 0
        var lastErrMsg = "连接中断或鉴权失败"
        var finishedClean = false
        while (attempt < 5) {
            if (cancelled.get()) throw CancellationException()
            val reqUrl = urlSupplier()
            val reqB = buildRequest(reqUrl).newBuilder()
            if (downloadedForFile > 0) reqB.header("Range", "bytes=$downloadedForFile-")

            var needReconnect = false
            var countAsRetry = false
            try {
            HttpClientProvider.getClient(task.proxyOverride).newCall(reqB.build()).execute().use { resp ->
                if (resp.code in listOf(401, 403, 410, 412)) {
                    lastErrMsg = "HTTP ${resp.code}"
                    task.speedText = "HTTP ${resp.code} 自动刷新令牌..."
                    onProgress()
                    CredentialRefresher.refreshTaskCredentials(task, rotateUa = true)
                    needReconnect = true
                    countAsRetry = true
                } else if (resp.code == 416) {
                    finishedClean = true
                    return@coroutineScope
                } else {
                    if (!resp.isSuccessful) throw Exception("HTTP ${resp.code}")

                    val append = resp.code == 206 && downloadedForFile > 0
                    if (!append && downloadedForFile > 0) {
                        sharedDl.addAndGet(-downloadedForFile)
                        downloadedForFile = 0L
                    }
                    val body = resp.body ?: throw Exception("空响应体")
                    val cLen = body.contentLength()
                    val estTotal = if (cLen > 0) downloadedForFile + cLen else totalLen
                    if (estTotal > 0) task.totalBytes = maxOf(task.totalBytes, estTotal)

                    FileOutputStream(destFile, append).use { out ->
                        body.byteStream().use { inp ->
                            val buf = ByteArray(32 * 1024)
                            while (true) {
                                if (cancelled.get()) throw CancellationException()
                                val n = inp.read(buf)
                                if (n <= 0) break
                                out.write(buf, 0, n)
                                downloadedForFile += n
                                val cur = sharedDl.addAndGet(n.toLong())
                                val denom = estTotal.coerceAtLeast(1L)
                                val remRatio = if (estTotal > 0) ((estTotal - downloadedForFile).coerceAtLeast(0L)).toDouble() / denom else 0.5
                                val (bps, needBoost) = monitor.updateAndCheckBoost(cur, remRatio, tokenBoostRequested)
                                task.downloadedBytes = cur
                                if (estTotal > 0) {
                                    val span = (progSpanStartToEnd - progStart).coerceAtLeast(1)
                                    task.progress = (progStart + (downloadedForFile * span.toDouble() / denom)).toInt().coerceIn(progStart, progSpanStartToEnd)
                                }
                                if (needBoost && downloadedForFile < estTotal && TaskManager.isTokenRefreshEnabled(task)) {
                                    task.speedText = "智能刷新令牌提速中..."
                                    onProgress()
                                    CredentialRefresher.refreshTaskCredentials(task, rotateUa = true)
                                    needReconnect = true
                                    break
                                }
                                task.speedText = formatSpeed(bps.toLong())
                                onProgress()
                            }
                        }
                    }
                }
            }
            } catch (ce: CancellationException) {
                throw ce
            } catch (e: Exception) {
                lastErrMsg = e.message ?: e.javaClass.simpleName
                needReconnect = true
                countAsRetry = true
            }
            if (!needReconnect) {
                finishedClean = true
                break
            }
            if (countAsRetry) attempt++
            delay(350)
        }
        if (!finishedClean || !destFile.exists() || destFile.length() == 0L) {
            throw Exception("单流下载未完成 ($lastErrMsg)")
        }
    }

    private fun decryptAes128(data: ByteArray, key: ByteArray, iv: ByteArray): ByteArray {
        val cipher = Cipher.getInstance("AES/CBC/PKCS5Padding")
        cipher.init(Cipher.DECRYPT_MODE, SecretKeySpec(key, "AES"), IvParameterSpec(iv))
        return cipher.doFinal(data)
    }

    private fun defaultIv(seq: Int): ByteArray {
        val iv = ByteArray(16)
        val s = seq.toLong()
        for (i in 0 until 8) {
            iv[15 - i] = ((s shr (i * 8)) and 0xFFL).toByte()
        }
        return iv
    }

    private fun hexToBytes(hex: String): ByteArray {
        val clean = hex.padStart(32, '0').takeLast(32)
        return ByteArray(16) { i -> clean.substring(i * 2, i * 2 + 2).toInt(16).toByte() }
    }

    private fun formatSpeed(bps: Long): String {
        return when {
            bps >= 1024 * 1024 -> String.format("%.2f MB/s", bps / (1024.0 * 1024.0))
            bps >= 1024 -> String.format("%.1f KB/s", bps / 1024.0)
            else -> "$bps B/s"
        }
    }
}
