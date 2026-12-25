package com.starstream.downloader.core

import android.content.ContentValues
import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.media.MediaCodec
import android.media.MediaExtractor
import android.media.MediaFormat
import android.media.MediaMetadataRetriever
import android.media.MediaMuxer
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import androidx.documentfile.provider.DocumentFile
import com.arthenica.ffmpegkit.FFmpegKit
import com.arthenica.ffmpegkit.FFprobeKit
import com.arthenica.ffmpegkit.ReturnCode
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileInputStream
import java.nio.ByteBuffer
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.UUID
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

/**
 * 移植自 PC 端 ffmpeg_engine.py + download_file.py 的移动端 FFmpeg 无损音画混流与封装引擎
 * 优先调用真 FFmpegKit（-map 0:v:0 -map 1:a:0 -c copy +aac 降级 + aac_adtstoasc），
 * 并在合并后校验输出文件是否同时包含画面与声音，彻底消除安卓无画面/无声音或 B站 DASH 混流失败。
 */
object AndroidMediaMuxer {

    private val XMP_NAMESPACE = "http://ns.adobe.com/xap/1.0/\u0000".toByteArray(Charsets.ISO_8859_1)
    private val EXIF_NAMESPACE = "Exif\u0000\u0000".toByteArray(Charsets.ISO_8859_1)

    val LIVE_PHOTO_PROFILES = listOf(
        "auto" to "自动匹配当前手机系统",
        "vivo" to "vivo / iQOO (OriginOS 单文件实况)",
        "oplus" to "OPPO / 一加 / 真我 (ColorOS OLivePhoto)",
        "xiaomi" to "小米 / 红米 / POCO (HyperOS MVIMG)",
        "huawei" to "华为 / 荣耀 (HarmonyOS/MagicOS LIVE_)",
        "samsung" to "三星 Galaxy (One UI SEF)",
        "google" to "通用 Motion Photo (Google 相册)",
        "apple" to "苹果 iPhone (Live Photo .livp)",
        "gif" to "通用动态图 (.gif 任意软件直接动)"
    )

    fun detectDeviceLivePhotoProfile(): String {
        val m = (Build.MANUFACTURER + " " + Build.BRAND).lowercase()
        return when {
            m.contains("vivo") || m.contains("iqoo") -> "vivo"
            m.contains("oppo") || m.contains("oneplus") || m.contains("realme") || m.contains("oplus") -> "oplus"
            m.contains("xiaomi") || m.contains("redmi") || m.contains("poco") -> "xiaomi"
            m.contains("huawei") || m.contains("honor") -> "huawei"
            m.contains("samsung") -> "samsung"
            else -> "google"
        }
    }

    fun resolveLivePhotoProfile(requested: String = AppConfig.livePhotoProfile): String {
        val p = requested.trim().lowercase()
        if (p.isBlank() || p == "auto" || p == "universal") return detectDeviceLivePhotoProfile()
        return when (p) {
            "oppo", "oneplus", "realme" -> "oplus"
            "iqoo" -> "vivo"
            "redmi", "poco" -> "xiaomi"
            "honor" -> "huawei"
            "ios", "livp" -> "apple"
            "pixel", "android" -> "google"
            "vivo", "oplus", "xiaomi", "huawei", "samsung", "google", "apple", "gif" -> p
            else -> detectDeviceLivePhotoProfile()
        }
    }

    fun isVivoDevice(): Boolean = detectDeviceLivePhotoProfile() == "vivo"

    private fun isOplusDevice(): Boolean = detectDeviceLivePhotoProfile() == "oplus"

    fun formatLivePhotoFilename(rawId: String, profile: String): String {
        val prof = resolveLivePhotoProfile(profile)
        val ts = SimpleDateFormat("yyyyMMdd_HHmmss", Locale.US).format(Date())
        val shortId = rawId.replace(Regex("[^A-Za-z0-9]"), "").take(6).ifBlank { "01" }
        return when (prof) {
            "vivo" -> "IMG_${ts}_${shortId}.jpg"
            "oplus" -> "IMG${ts}_${shortId}.jpg"
            "huawei" -> "LIVE_${ts}_${shortId}.jpg"
            "samsung" -> "SAM_${ts}_${shortId}.jpg"
            "apple" -> "IMG_${ts}_${shortId}.livp"
            "gif" -> "ANIM_${ts}_${shortId}.gif"
            else -> "MVIMG_${ts}_${shortId}.jpg"
        }
    }

    private val VIVO_MAGIC = byteArrayOf(
        0x1B, 0x2A, 0x39, 0x48, 0x57, 0x66, 0x75,
        0x84.toByte(), 0x93.toByte(), 0xA2.toByte(), 0xB3.toByte()
    )
    private val VIVO_MARKER = "cameralbum!".toByteArray(Charsets.US_ASCII)
    private val VIVO_EXT_PREFIX = "vivoMediaExtInfovivo".toByteArray(Charsets.US_ASCII)
    private val VIVO_FIXED_ID = "motionphoto" + "0".repeat(17)

    private fun readU32BE(b: ByteArray, off: Int): Long =
        ((b[off].toLong() and 0xFFL) shl 24) or
            ((b[off + 1].toLong() and 0xFFL) shl 16) or
            ((b[off + 2].toLong() and 0xFFL) shl 8) or
            (b[off + 3].toLong() and 0xFFL)

    private fun readU64BE(b: ByteArray, off: Int): Long =
        (readU32BE(b, off) shl 32) or readU32BE(b, off + 4)

    private fun writeU32BE(b: ByteArray, off: Int, v: Long) {
        b[off] = ((v ushr 24) and 0xFFL).toByte()
        b[off + 1] = ((v ushr 16) and 0xFFL).toByte()
        b[off + 2] = ((v ushr 8) and 0xFFL).toByte()
        b[off + 3] = (v and 0xFFL).toByte()
    }

    private fun writeU64BE(b: ByteArray, off: Int, v: Long) {
        writeU32BE(b, off, v ushr 32)
        writeU32BE(b, off + 4, v and 0xFFFFFFFFL)
    }

    private fun readI32BE(b: ByteArray, off: Int): Int = readU32BE(b, off).toInt()

    private class Mp4Box(val type: String, val offset: Int, val size: Int, val headerLen: Int)

    private fun iterMp4Boxes(data: ByteArray, start: Int, end: Int): List<Mp4Box> {
        val out = mutableListOf<Mp4Box>()
        var pos = start
        while (pos + 8 <= end) {
            val size32 = readU32BE(data, pos)
            var valid = true
            for (i in pos + 4 until pos + 8) {
                val c = data[i].toInt() and 0xFF
                if (c < 0x20 || c > 0x7E) { valid = false; break }
            }
            if (!valid) break
            var size = size32
            var hdr = 8
            if (size32 == 1L) {
                if (pos + 16 > end) break
                size = readU64BE(data, pos + 8)
                hdr = 16
            } else if (size32 == 0L) {
                size = (end - pos).toLong()
            }
            if (size < hdr || pos + size > end) break
            out.add(Mp4Box(String(data, pos + 4, 4, Charsets.ISO_8859_1), pos, size.toInt(), hdr))
            pos += size.toInt()
        }
        return out
    }

    private fun walkMp4Boxes(data: ByteArray, offset: Int, size: Int, hdr: Int, containers: Set<String>, acc: MutableList<Mp4Box>) {
        for (b in iterMp4Boxes(data, offset + hdr, offset + size)) {
            acc.add(b)
            if (b.type in containers) walkMp4Boxes(data, b.offset, b.size, b.headerLen, containers, acc)
        }
    }

    private fun getMp4VideoDimsRot(data: ByteArray): Triple<Int, Int, Int> {
        val moov = iterMp4Boxes(data, 0, data.size).firstOrNull { it.type == "moov" } ?: return Triple(0, 0, 0)
        for (tb in iterMp4Boxes(data, moov.offset + 8, moov.offset + moov.size)) {
            if (tb.type != "trak") continue
            val children = mutableListOf<Mp4Box>()
            walkMp4Boxes(data, tb.offset, tb.size, tb.headerLen, setOf("mdia", "minf", "stbl"), children)
            val hdlr = children.firstOrNull { it.type == "hdlr" } ?: continue
            val hbody = hdlr.offset + hdlr.headerLen
            if (hbody + 12 > data.size || String(data, hbody + 8, 4, Charsets.ISO_8859_1) != "vide") continue
            val tkhd = children.firstOrNull { it.type == "tkhd" } ?: return Triple(0, 0, 0)
            val tend = tkhd.offset + tkhd.size
            val w = (readU32BE(data, tend - 8) ushr 16).toInt()
            val h = (readU32BE(data, tend - 4) ushr 16).toInt()
            val m = tend - 8 - 36
            val a = readI32BE(data, m)
            val b2 = readI32BE(data, m + 4)
            val c = readI32BE(data, m + 8)
            val d = readI32BE(data, m + 12)
            val rot = when {
                a == 0 && b2 == 65536 && c == -65536 && d == 0 -> 90
                a == -65536 && b2 == 0 && c == 0 && d == -65536 -> 180
                a == 0 && b2 == -65536 && c == 65536 && d == 0 -> 270
                else -> 0
            }
            return Triple(w, h, rot)
        }
        return Triple(0, 0, 0)
    }

    private fun getJpegDims(jpeg: ByteArray): Pair<Int, Int> {
        var pos = 2
        while (pos + 4 <= jpeg.size) {
            if (jpeg[pos] != 0xFF.toByte()) break
            val mk = jpeg[pos + 1].toInt() and 0xFF
            if (mk == 0xDA || mk == 0xD9) break
            if (mk == 0xFF) { pos++; continue }
            if (mk == 0xD8 || mk == 0x01 || mk in 0xD0..0xD7) { pos += 2; continue }
            val slen = ((jpeg[pos + 2].toInt() and 0xFF) shl 8) or (jpeg[pos + 3].toInt() and 0xFF)
            if (slen < 2 || pos + 2 + slen > jpeg.size) break
            if ((mk == 0xC0 || mk == 0xC1 || mk == 0xC2) && slen >= 7) {
                val h = ((jpeg[pos + 5].toInt() and 0xFF) shl 8) or (jpeg[pos + 6].toInt() and 0xFF)
                val w = ((jpeg[pos + 7].toInt() and 0xFF) shl 8) or (jpeg[pos + 8].toInt() and 0xFF)
                return w to h
            }
            pos += 2 + slen
        }
        return 0 to 0
    }

    private fun insertBoxIntoMoov(mp4: ByteArray, boxType: String, payload: ByteArray): ByteArray {
        val moov = iterMp4Boxes(mp4, 0, mp4.size).firstOrNull { it.type == "moov" } ?: return mp4
        val insertAt = moov.offset + moov.size
        val newBox = ByteArray(8 + payload.size)
        writeU32BE(newBox, 0, (payload.size + 8).toLong())
        System.arraycopy(boxType.toByteArray(Charsets.ISO_8859_1), 0, newBox, 4, 4)
        System.arraycopy(payload, 0, newBox, 8, payload.size)
        val delta = newBox.size
        val buf = mp4.copyOf()
        val children = mutableListOf<Mp4Box>()
        walkMp4Boxes(mp4, moov.offset, moov.size, 8, setOf("trak", "mdia", "minf", "stbl"), children)
        for (b in children) {
            if (b.type != "stco" && b.type != "co64") continue
            val body = b.offset + b.headerLen
            val count = readU32BE(mp4, body + 4).toInt()
            val eStart = body + 8
            if (b.type == "co64") {
                for (i in 0 until count) {
                    val p = eStart + i * 8
                    val v = readU64BE(mp4, p)
                    if (v.toULong() >= insertAt.toULong()) writeU64BE(buf, p, v + delta.toLong())
                }
            } else {
                for (i in 0 until count) {
                    val p = eStart + i * 4
                    val v = readU32BE(mp4, p)
                    if (v >= insertAt) writeU32BE(buf, p, v + delta)
                }
            }
        }
        writeU32BE(buf, moov.offset, (moov.size + delta).toLong())
        val out = ByteArray(buf.size + delta)
        System.arraycopy(buf, 0, out, 0, insertAt)
        System.arraycopy(newBox, 0, out, insertAt, delta)
        System.arraycopy(buf, insertAt, out, insertAt + delta, buf.size - insertAt)
        return out
    }

    private fun buildVivoLpexPayload(jpeg: ByteArray, mp4: ByteArray, ptsUs: Long = 0L): ByteArray {
        val (vw, vh, vrot) = getMp4VideoDimsRot(mp4)
        val (iw, ih) = getJpegDims(jpeg)
        val json = """{"coverFramePts":$ptsUs,"cropRect":[0,0,$vw,$vh],"desc":"OppoMotionVideoExt","matrixCount":0,"originPhotoSize":[$iw,$ih],"photoCropFactor":1.0,"photoCropMatrix":[1.0,0.0,0.0,0.0,1.0,0.0,0.0,0.0,1.0],"photoCropRect":[0,0,$iw,$ih],"photoEisCropFactor":[1.0,1.0],"photoEisMatrix":[1.0,0.0,0.0,0.0,1.0,0.0,0.0,0.0,1.0],"subVideoScaleFactor":0.5,"version":1,"videoOrientation":$vrot,"videoSize":[$vw,$vh]}"""
        return "LivePhotoExtension".toByteArray(Charsets.US_ASCII) + json.toByteArray(Charsets.UTF_8)
    }

    private fun buildVivoConvertFooter(imageTime: Long = 0L): ByteArray {
        val json = """{"com.vivo.gallery.livePhoto.otherPhone.MotionRotationOffset":0,"com.android.camera.imageTime":$imageTime,"com.vivo.gallery.file.convert":10004,"com.vivo.gallery.livePhoto.otherPhone.MotionRotationCheck":1,"com.android.camera.livephoto":"$VIVO_FIXED_ID","version":2200}"""
            .toByteArray(Charsets.UTF_8)
        val idBytes = VIVO_FIXED_ID.toByteArray(Charsets.US_ASCII)
        val tail = ByteArray(idBytes.size + 4 + VIVO_MAGIC.size)
        System.arraycopy(idBytes, 0, tail, 0, idBytes.size)
        tail[idBytes.size] = 0xFF.toByte()
        tail[idBytes.size + 1] = 0xFF.toByte()
        tail[idBytes.size + 2] = 0xFF.toByte()
        tail[idBytes.size + 3] = 0xFF.toByte()
        System.arraycopy(VIVO_MAGIC, 0, tail, idBytes.size + 4, VIVO_MAGIC.size)

        val out = ByteArray(VIVO_EXT_PREFIX.size + json.size + 4 + VIVO_MARKER.size + 4 + tail.size)
        var pos = 0
        System.arraycopy(VIVO_EXT_PREFIX, 0, out, pos, VIVO_EXT_PREFIX.size); pos += VIVO_EXT_PREFIX.size
        System.arraycopy(json, 0, out, pos, json.size); pos += json.size
        writeU32BE(out, pos, json.size.toLong()); pos += 4
        System.arraycopy(VIVO_MARKER, 0, out, pos, VIVO_MARKER.size); pos += VIVO_MARKER.size
        writeU32BE(out, pos, (tail.size + 4).toLong()); pos += 4
        System.arraycopy(tail, 0, out, pos, tail.size)
        return out
    }

    private fun buildVivoSingleXmp(videoPlusFooterLen: Long, ptsUs: Long = 0L): ByteArray {
        val xml = "<x:xmpmeta xmlns:x=\"adobe:ns:meta/\" x:xmptk=\"Adobe XMP Core 5.1.0-jc003\">\n" +
            "  <rdf:RDF xmlns:rdf=\"http://www.w3.org/1999/02/22-rdf-syntax-ns#\">\n" +
            "    <rdf:Description rdf:about=\"\"\n" +
            "        xmlns:Container=\"http://ns.google.com/photos/1.0/container/\"\n" +
            "        xmlns:Item=\"http://ns.google.com/photos/1.0/container/item/\"\n" +
            "        xmlns:GCamera=\"http://ns.google.com/photos/1.0/camera/\"\n" +
            "        xmlns:VCamera=\"http://ns.vivo.com/photos/1.0/camera/\"\n" +
            "      GCamera:MotionPhoto=\"1\"\n" +
            "      GCamera:MotionPhotoVersion=\"1\"\n" +
            "      GCamera:MotionPhotoPresentationTimestampUs=\"$ptsUs\"\n" +
            "      VCamera:VMotionPhotoVersion=\"1\"\n" +
            "      VCamera:VMediaKitVersion=\"1.0.0.9\">\n" +
            "      <Container:Directory>\n" +
            "        <rdf:Seq>\n" +
            "          <rdf:li rdf:parseType=\"Resource\">\n" +
            "            <Container:Item\n" +
            "              Item:Semantic=\"Primary\"\n" +
            "              Item:Mime=\"image/jpeg\"/>\n" +
            "          </rdf:li>\n" +
            "          <rdf:li rdf:parseType=\"Resource\">\n" +
            "            <Container:Item\n" +
            "              Item:Mime=\"video/mp4\"\n" +
            "              Item:Semantic=\"MotionPhoto\"\n" +
            "              Item:Length=\"$videoPlusFooterLen\"\n" +
            "              Item:Padding=\"0\"/>\n" +
            "          </rdf:li>\n" +
            "        </rdf:Seq>\n" +
            "      </Container:Directory>\n" +
            "    </rdf:Description>\n" +
            "  </rdf:RDF>\n" +
            "</x:xmpmeta>"
        return xml.toByteArray(Charsets.UTF_8)
    }

    private fun buildHonorHuaweiTrailer(videoLen: Long, durationMs: Long = 3000L): ByteArray {
        val dur = durationMs.coerceAtLeast(100L)
        val l1 = "v2_f00".padEnd(20, ' ')
        val l2 = "0:$dur".padEnd(20, ' ')
        val l3 = "LIVE_${videoLen.coerceAtLeast(0L) + 20L}".padEnd(20, ' ')
        return (l1 + l2 + l3).toByteArray(Charsets.US_ASCII)
    }

    private fun buildSamsungSefTrailer(videoLen: Int): Pair<ByteArray, ByteArray> {
        val nameBytes = "MotionPhoto_Data".toByteArray(Charsets.US_ASCII)
        fun u16le(os: ByteArrayOutputStream, v: Int) { os.write(v and 0xFF); os.write((v shr 8) and 0xFF) }
        fun u32le(os: ByteArrayOutputStream, v: Int) {
            os.write(v and 0xFF); os.write((v shr 8) and 0xFF)
            os.write((v shr 16) and 0xFF); os.write((v shr 24) and 0xFF)
        }
        val entryHdr = ByteArrayOutputStream(8 + nameBytes.size).apply {
            u16le(this, 0); u16le(this, 0x0A30); u32le(this, nameBytes.size); write(nameBytes)
        }.toByteArray()
        val entrySize = entryHdr.size + videoLen
        val sefh = ByteArrayOutputStream(24).apply {
            write("SEFH".toByteArray(Charsets.US_ASCII))
            u32le(this, 107); u32le(this, 1)
            u16le(this, 0); u16le(this, 0x0A30); u32le(this, entrySize); u32le(this, entrySize)
        }.toByteArray()
        val trailer = ByteArrayOutputStream(sefh.size + 8).apply {
            write(sefh); u32le(this, sefh.size); write("SEFT".toByteArray(Charsets.US_ASCII))
        }.toByteArray()
        return entryHdr to trailer
    }

    fun buildMotionPhotoXmp(
        videoLen: Long,
        timestampUs: Long = 0L,
        profile: String = resolveLivePhotoProfile()
    ): ByteArray {
        val prof = resolveLivePhotoProfile(profile)
        val vLen = videoLen.coerceAtLeast(0L)
        val ts = timestampUs.coerceAtLeast(0L)
        val includeMicro = prof == "google" || prof == "xiaomi"
        val includeOplus = prof == "oplus"
        val includeVivo = prof == "vivo"
        val oplusNs = if (includeOplus) "xmlns:OpCamera=\"http://ns.oplus.com/photos/1.0/camera/\" " else ""
        val oplusAttrs = if (includeOplus) {
            "OpCamera:MotionPhotoOwner=\"oplus\" " +
                "OpCamera:OLivePhotoVersion=\"2\" " +
                "OpCamera:VideoLength=\"$vLen\" " +
                "OpCamera:MotionPhotoPrimaryPresentationTimestampUs=\"$ts\" "
        } else ""
        val vivoNs = if (includeVivo) "xmlns:VCamera=\"http://ns.vivo.com/photos/1.0/camera/\" " else ""
        val vivoAttrs = if (includeVivo) {
            "VCamera:VMotionPhotoVersion=\"1\" " +
                "VCamera:VMotionPhotoSource=\"1\" " +
                "VCamera:VMediaKitVersion=\"1.0.0.5\" "
        } else ""
        val microAttrs = if (includeMicro) {
            "GCamera:MicroVideo=\"1\" " +
                "GCamera:MicroVideoVersion=\"1\" " +
                "GCamera:MicroVideoOffset=\"$vLen\" " +
                "GCamera:MicroVideoPresentationTimestampUs=\"$ts\""
        } else ""
        val xml = "<?xpacket begin=\"\uFEFF\" id=\"W5M0MpCehiHzreSzNTczkc9d\"?>" +
            "<x:xmpmeta xmlns:x=\"adobe:ns:meta/\" x:xmptk=\"Adobe XMP Core 5.1.0-jc003\">" +
            "<rdf:RDF xmlns:rdf=\"http://www.w3.org/1999/02/22-rdf-syntax-ns#\">" +
            "<rdf:Description rdf:about=\"\" " +
            "xmlns:GCamera=\"http://ns.google.com/photos/1.0/camera/\" " +
            oplusNs +
            vivoNs +
            "xmlns:Container=\"http://ns.google.com/photos/1.0/container/\" " +
            "xmlns:Item=\"http://ns.google.com/photos/1.0/container/item/\" " +
            "GCamera:MotionPhoto=\"1\" " +
            "GCamera:MotionPhotoVersion=\"1\" " +
            "GCamera:MotionPhotoPresentationTimestampUs=\"$ts\" " +
            oplusAttrs +
            vivoAttrs +
            microAttrs + ">" +
            "<Container:Directory><rdf:Seq>" +
            "<rdf:li rdf:parseType=\"Resource\"><Container:Item Item:Mime=\"image/jpeg\" Item:Semantic=\"Primary\" Item:Length=\"0\" Item:Padding=\"0\"/></rdf:li>" +
            "<rdf:li rdf:parseType=\"Resource\"><Container:Item Item:Mime=\"video/mp4\" Item:Semantic=\"MotionPhoto\" Item:Length=\"$vLen\" Item:Padding=\"0\"/></rdf:li>" +
            "</rdf:Seq></Container:Directory>" +
            "</rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end=\"w\"?>"
        return xml.toByteArray(Charsets.UTF_8)
    }

    private fun findXmpInsertPos(jpeg: ByteArray): Pair<Int, Boolean> {
        val n = jpeg.size
        var pos = 2
        var hasExif = false
        while (pos + 4 <= n) {
            if (jpeg[pos] != 0xFF.toByte()) break
            val marker = jpeg[pos + 1].toInt() and 0xFF
            if (marker == 0xDA || marker == 0xD9) break
            if (marker == 0xFF) { pos++; continue }
            if (marker == 0xD8 || marker == 0x01 || marker in 0xD0..0xD7) { pos += 2; continue }
            val segLen = ((jpeg[pos + 2].toInt() and 0xFF) shl 8) or (jpeg[pos + 3].toInt() and 0xFF)
            val segEnd = pos + 2 + segLen
            if (segLen < 2 || segEnd > n) break
            if (marker == 0xE0) {
                pos = segEnd
                continue
            }
            if (marker == 0xE1 && segEnd >= pos + 4 + EXIF_NAMESPACE.size) {
                var match = true
                for (k in EXIF_NAMESPACE.indices) {
                    if (jpeg[pos + 4 + k] != EXIF_NAMESPACE[k]) { match = false; break }
                }
                if (match) {
                    hasExif = true
                    pos = segEnd
                    continue
                }
            }
            break
        }
        return pos to hasExif
    }

    private fun stripExistingXmpApp1(jpeg: ByteArray): ByteArray {
        if (jpeg.size < 4 || jpeg[0] != 0xFF.toByte() || jpeg[1] != 0xD8.toByte()) return jpeg
        val out = ByteArrayOutputStream(jpeg.size)
        out.write(jpeg, 0, 2)
        var pos = 2
        val n = jpeg.size
        while (pos + 4 <= n) {
            if (jpeg[pos] != 0xFF.toByte()) {
                out.write(jpeg, pos, n - pos)
                return out.toByteArray()
            }
            val marker = jpeg[pos + 1].toInt() and 0xFF
            if (marker == 0xDA || marker == 0xD9) {
                out.write(jpeg, pos, n - pos)
                return out.toByteArray()
            }
            if (marker == 0xFF) {
                out.write(0xFF)
                pos++
                continue
            }
            if (marker == 0xD8 || marker == 0x01 || marker in 0xD0..0xD7) {
                out.write(jpeg, pos, 2)
                pos += 2
                continue
            }
            val segLen = ((jpeg[pos + 2].toInt() and 0xFF) shl 8) or (jpeg[pos + 3].toInt() and 0xFF)
            val segEnd = pos + 2 + segLen
            if (segLen < 2 || segEnd > n) {
                out.write(jpeg, pos, n - pos)
                return out.toByteArray()
            }
            var isXmp = false
            if (marker == 0xE1 && segEnd >= pos + 4 + XMP_NAMESPACE.size) {
                isXmp = true
                for (k in XMP_NAMESPACE.indices) {
                    if (jpeg[pos + 4 + k] != XMP_NAMESPACE[k]) {
                        isXmp = false
                        break
                    }
                }
            }
            if (!isXmp) out.write(jpeg, pos, segEnd - pos)
            pos = segEnd
        }
        if (pos < n) out.write(jpeg, pos, n - pos)
        return out.toByteArray()
    }

    private fun ensureJpegBytes(imageFile: File): ByteArray? {
        if (!imageFile.exists() || imageFile.length() < 64) return null
        val raw = try { imageFile.readBytes() } catch (_: Throwable) { return null }
        if (raw.size >= 4 && raw[0] == 0xFF.toByte() && raw[1] == 0xD8.toByte() && raw[2] == 0xFF.toByte()) {
            return raw
        }
        return try {
            val bmp = BitmapFactory.decodeFile(imageFile.absolutePath) ?: return null
            val bos = ByteArrayOutputStream()
            bmp.compress(Bitmap.CompressFormat.JPEG, 95, bos)
            bmp.recycle()
            val out = bos.toByteArray()
            if (out.size >= 4 && out[0] == 0xFF.toByte() && out[1] == 0xD8.toByte()) out else null
        } catch (_: Throwable) {
            null
        }
    }

    fun extractCoverFrameFromVideo(videoFile: File, outJpgFile: File): Boolean {
        val retriever = MediaMetadataRetriever()
        return try {
            retriever.setDataSource(videoFile.absolutePath)
            val bmp = retriever.getFrameAtTime(0L, MediaMetadataRetriever.OPTION_CLOSEST_SYNC) ?: return false
            outJpgFile.parentFile?.mkdirs()
            outJpgFile.outputStream().use { os ->
                bmp.compress(Bitmap.CompressFormat.JPEG, 95, os)
            }
            bmp.recycle()
            outJpgFile.exists() && outJpgFile.length() > 128
        } catch (_: Throwable) {
            false
        } finally {
            try { retriever.release() } catch (_: Exception) {}
        }
    }

    private fun buildOplusExifApp1(tagValue: String = "oplus_8388608"): ByteArray {
        val rawVal = "ASCII\u0000\u0000\u0000$tagValue".toByteArray(Charsets.ISO_8859_1)
        val bos = ByteArrayOutputStream(64 + rawVal.size)
        fun u16le(v: Int) { bos.write(v and 0xFF); bos.write((v shr 8) and 0xFF) }
        fun u32le(v: Int) {
            bos.write(v and 0xFF); bos.write((v shr 8) and 0xFF)
            bos.write((v shr 16) and 0xFF); bos.write((v shr 24) and 0xFF)
        }
        bos.write(EXIF_NAMESPACE)
        bos.write('I'.code); bos.write('I'.code); u16le(42); u32le(8)
        u16le(1); u16le(0x8769); u16le(4); u32le(1); u32le(26); u32le(0)
        u16le(1); u16le(0x9286); u16le(7); u32le(rawVal.size); u32le(44); u32le(0)
        bos.write(rawVal)
        val payload = bos.toByteArray()
        val segLen = payload.size + 2
        val out = ByteArrayOutputStream(segLen + 2)
        out.write(0xFF); out.write(0xE1)
        out.write((segLen shr 8) and 0xFF); out.write(segLen and 0xFF)
        out.write(payload)
        return out.toByteArray()
    }

    private fun buildAppleLivp(coverFile: File, videoFile: File, outLivpFile: File): Boolean {
        val tmpMov = File(outLivpFile.parentFile ?: videoFile.parentFile, ".tmp_live_${System.nanoTime()}.mov")
        return try {
            val contentId = UUID.randomUUID().toString().uppercase(Locale.US)
            val rawJpeg = ensureJpegBytes(coverFile) ?: return false
            val cleanJpeg = stripExistingXmpApp1(rawJpeg)
            val xmp = ("<?xpacket begin=\"\uFEFF\" id=\"W5M0MpCehiHzreSzNTczkc9d\"?>" +
                "<x:xmpmeta xmlns:x=\"adobe:ns:meta/\"><rdf:RDF xmlns:rdf=\"http://www.w3.org/1999/02/22-rdf-syntax-ns#\">" +
                "<rdf:Description rdf:about=\"\" xmlns:apple=\"http://ns.apple.com/photos/1.0/\" apple:ContentIdentifier=\"$contentId\"/>" +
                "</rdf:RDF></x:xmpmeta><?xpacket end=\"w\"?>").toByteArray(Charsets.UTF_8)
            val payloadSize = XMP_NAMESPACE.size + xmp.size
            val totalSegLen = payloadSize + 2
            val (insertPos, _) = findXmpInsertPos(cleanJpeg)
            val jpgBos = ByteArrayOutputStream(cleanJpeg.size + totalSegLen + 2)
            jpgBos.write(cleanJpeg, 0, insertPos)
            jpgBos.write(byteArrayOf(0xFF.toByte(), 0xE1.toByte(), ((totalSegLen shr 8) and 0xFF).toByte(), (totalSegLen and 0xFF).toByte()))
            jpgBos.write(XMP_NAMESPACE)
            jpgBos.write(xmp)
            jpgBos.write(cleanJpeg, insertPos, cleanJpeg.size - insertPos)
            val taggedJpeg = jpgBos.toByteArray()

            val movOk = runFfmpeg(
                arrayOf(
                    "-y", "-i", videoFile.absolutePath, "-c", "copy",
                    "-movflags", "+faststart+use_metadata_tags",
                    "-metadata", "com.apple.quicktime.content.identifier=$contentId",
                    "-f", "mov", tmpMov.absolutePath
                )
            ) && tmpMov.exists() && tmpMov.length() > 128
            val srcMov = if (movOk) tmpMov else videoFile

            outLivpFile.parentFile?.mkdirs()
            ZipOutputStream(outLivpFile.outputStream()).use { zos ->
                zos.setLevel(java.util.zip.Deflater.NO_COMPRESSION)
                zos.putNextEntry(ZipEntry("IMG_LIVE.jpg"))
                zos.write(taggedJpeg)
                zos.closeEntry()
                zos.putNextEntry(ZipEntry("IMG_LIVE.mov"))
                FileInputStream(srcMov).use { it.copyTo(zos) }
                zos.closeEntry()
            }
            outLivpFile.exists() && outLivpFile.length() > taggedJpeg.size.toLong()
        } catch (_: Throwable) {
            false
        } finally {
            tmpMov.delete()
        }
    }

    private fun convertMp4ToGif(videoFile: File, outGifFile: File): Boolean {
        return try {
            outGifFile.parentFile?.mkdirs()
            if (outGifFile.exists()) outGifFile.delete()
            val vf = "fps=12,scale='min(720,iw)':-1:flags=lanczos,split[s0][s1];[s0]palettegen=max_colors=128[p];[s1][p]paletteuse=dither=bayer"
            val ok = runFfmpeg(arrayOf("-y", "-i", videoFile.absolutePath, "-vf", vf, "-loop", "0", outGifFile.absolutePath))
            ok && outGifFile.exists() && outGifFile.length() > 256
        } catch (_: Throwable) {
            false
        }
    }

    /**
     * 按目标手机系统 profile 将封面图与 MP4 动态视频合成为对应的单文件动态实况图
     */
    fun muxMotionPhoto(
        coverFile: File,
        videoFile: File,
        outFile: File,
        profile: String = resolveLivePhotoProfile(),
        durationMs: Long = 3000L
    ): Boolean {
        val prof = resolveLivePhotoProfile(profile)
        if (!videoFile.exists() || videoFile.length() < 256) return false
        if (prof == "gif") return convertMp4ToGif(videoFile, outFile)
        if (prof == "apple") return buildAppleLivp(coverFile, videoFile, outFile)
        return try {
            val rawJpeg = ensureJpegBytes(coverFile) ?: return false
            val cleanJpeg = stripExistingXmpApp1(rawJpeg)
            var videoBytes = videoFile.readBytes()
            val vivoFooter = if (prof == "vivo") {
                val headLen = minOf(65536, videoBytes.size)
                val headStr = String(videoBytes, 0, headLen, Charsets.ISO_8859_1)
                if (!headStr.contains("lpex")) {
                    videoBytes = insertBoxIntoMoov(videoBytes, "lpex", buildVivoLpexPayload(cleanJpeg, videoBytes, 0L))
                }
                buildVivoConvertFooter(0L)
            } else null
            val xmp = if (vivoFooter != null) {
                buildVivoSingleXmp((videoBytes.size + vivoFooter.size).toLong(), 0L)
            } else {
                buildMotionPhotoXmp(videoBytes.size.toLong(), profile = prof)
            }
            val payloadSize = XMP_NAMESPACE.size + xmp.size
            val totalSegLen = payloadSize + 2
            if (totalSegLen > 0xFFFF) return false

            val (insertPos, hasExif) = findXmpInsertPos(cleanJpeg)
            val extraExif = if (!hasExif && prof == "oplus") buildOplusExifApp1() else null
            outFile.parentFile?.mkdirs()
            outFile.outputStream().use { os ->
                os.write(cleanJpeg, 0, insertPos) // SOI + APP0(JFIF) + existing APP1(Exif)
                if (extraExif != null) os.write(extraExif)
                os.write(byteArrayOf(0xFF.toByte(), 0xE1.toByte(), ((totalSegLen shr 8) and 0xFF).toByte(), (totalSegLen and 0xFF).toByte()))
                os.write(XMP_NAMESPACE)
                os.write(xmp)
                os.write(cleanJpeg, insertPos, cleanJpeg.size - insertPos)
                when (prof) {
                    "vivo" -> {
                        os.write(videoBytes)
                        if (vivoFooter != null) os.write(vivoFooter)
                    }
                    "huawei" -> {
                        os.write(videoBytes)
                        os.write(buildHonorHuaweiTrailer(videoBytes.size.toLong(), durationMs))
                    }
                    "samsung" -> {
                        val (entryHdr, sefTrailer) = buildSamsungSefTrailer(videoBytes.size)
                        os.write(entryHdr)
                        os.write(videoBytes)
                        os.write(sefTrailer)
                    }
                    else -> os.write(videoBytes)
                }
            }
            outFile.exists() && outFile.length() > videoBytes.size.toLong()
        } catch (_: Throwable) {
            false
        }
    }

    fun isHtmlOrInvalidFile(file: File): Boolean {
        if (!file.exists() || file.length() < 64) return true
        return try {
            val head = ByteArray(256)
            val n = FileInputStream(file).use { it.read(head) }
            val prefix = String(head, 0, n.coerceAtLeast(0), Charsets.UTF_8).trimStart().lowercase()
            prefix.startsWith("<!doctype") || prefix.startsWith("<html") ||
                prefix.startsWith("{\"code\":") || prefix.startsWith("{\"message\":")
        } catch (_: Exception) {
            false
        }
    }

    fun probeStreamPresence(file: File): Pair<Boolean, Boolean> {
        if (!file.exists() || file.length() == 0L) return false to false
        try {
            val infoSession = FFprobeKit.getMediaInformation(file.absolutePath)
            val streams = infoSession?.mediaInformation?.streams
            if (!streams.isNullOrEmpty()) {
                var hasV = false
                var hasA = false
                for (s in streams) {
                    val t = s.type?.lowercase() ?: ""
                    if (t == "video") hasV = true
                    if (t == "audio") hasA = true
                }
                if (hasV || hasA) return hasV to hasA
            }
        } catch (_: Throwable) {}

        val extractor = MediaExtractor()
        return try {
            extractor.setDataSource(file.absolutePath)
            var hasV = false
            var hasA = false
            for (i in 0 until extractor.trackCount) {
                val mime = extractor.getTrackFormat(i).getString(MediaFormat.KEY_MIME) ?: ""
                if (mime.startsWith("video/")) hasV = true
                if (mime.startsWith("audio/")) hasA = true
            }
            hasV to hasA
        } catch (_: Throwable) {
            false to false
        } finally {
            try { extractor.release() } catch (_: Exception) {}
        }
    }

    private fun runFfmpeg(args: Array<String>): Boolean {
        return try {
            val session = FFmpegKit.executeWithArguments(args)
            ReturnCode.isSuccess(session.returnCode)
        } catch (_: Throwable) {
            false
        }
    }

    /**
     * 移植 PC 端 download_file.py:_download_dual_stream 混流策略：
     * 1) 无损直出: -i video -i audio -map 0:v:0 -map 1:a:0 -c:v copy -c:a copy -movflags +faststart
     * 2) 音频转 AAC 兼容混流: -c:v copy -c:a aac -b:a 192k (兼容 Opus/Vorbis/FLAC/E-AC-3 等)
     * 3) 兜底原生 MediaExtractor+MediaMuxer
     */
    fun muxVideoAndAudio(videoFile: File, audioFile: File, outputMp4: File): Boolean {
        if (isHtmlOrInvalidFile(videoFile) || isHtmlOrInvalidFile(audioFile)) return false

        val vIn = probeStreamPresence(videoFile)
        val aIn = probeStreamPresence(audioFile)
        val expectVideo = vIn.first || !vIn.second
        val expectAudio = aIn.second || audioFile.length() > 1024

        // 策略 1: PC 端同款无损 stream copy 混流
        if (outputMp4.exists()) outputMp4.delete()
        val copyCmd = arrayOf(
            "-y",
            "-fflags", "+genpts",
            "-i", videoFile.absolutePath,
            "-i", audioFile.absolutePath,
            "-map", "0:v:0",
            "-map", "1:a:0",
            "-c:v", "copy",
            "-c:a", "copy",
            "-movflags", "+faststart",
            outputMp4.absolutePath
        )
        if (runFfmpeg(copyCmd) && outputMp4.exists() && outputMp4.length() > 1024) {
            val outStreams = probeStreamPresence(outputMp4)
            if ((!expectVideo || outStreams.first) && (!expectAudio || outStreams.second)) {
                return true
            }
        }

        // 策略 2: PC 端同款降级 AAC 高清转码混流
        if (outputMp4.exists()) outputMp4.delete()
        val aacCmd = arrayOf(
            "-y",
            "-fflags", "+genpts",
            "-i", videoFile.absolutePath,
            "-i", audioFile.absolutePath,
            "-map", "0:v:0",
            "-map", "1:a:0",
            "-c:v", "copy",
            "-c:a", "aac",
            "-b:a", "192k",
            "-movflags", "+faststart",
            outputMp4.absolutePath
        )
        if (runFfmpeg(aacCmd) && outputMp4.exists() && outputMp4.length() > 1024) {
            val outStreams = probeStreamPresence(outputMp4)
            if ((!expectVideo || outStreams.first) && (!expectAudio || outStreams.second)) {
                return true
            }
        }

        // 策略 3: 安卓原生硬件级 MediaMuxer 兜底
        return muxVideoAndAudioNative(videoFile, audioFile, outputMp4)
    }

    /**
     * 移植 PC 端 check_auto_convert_mp4:
     * 使用 FFmpeg 将 HLS TS / fMP4 / FLV 等容器无损重封装为带 +faststart 的标准 MP4，
     * 并严格校验输出音画流完整性。
     */
    fun remuxTsToMp4(inputFile: File, outputMp4: File): Boolean {
        if (isHtmlOrInvalidFile(inputFile)) return false
        val inStreams = probeStreamPresence(inputFile)

        // 尝试 1: TS ADTS->ASC +genpts 无损重封装
        if (outputMp4.exists()) outputMp4.delete()
        val tsBsfCmd = arrayOf(
            "-y",
            "-fflags", "+genpts+discardcorrupt",
            "-i", inputFile.absolutePath,
            "-c", "copy",
            "-bsf:a", "aac_adtstoasc",
            "-movflags", "+faststart",
            outputMp4.absolutePath
        )
        if (runFfmpeg(tsBsfCmd) && verifyOutputStreams(outputMp4, inStreams)) return true

        // 尝试 2: 通用无损封装 (针对 fMP4 / FLV / 已有 ASC 头的流)
        if (outputMp4.exists()) outputMp4.delete()
        val plainCmd = arrayOf(
            "-y",
            "-fflags", "+genpts",
            "-i", inputFile.absolutePath,
            "-c", "copy",
            "-movflags", "+faststart",
            outputMp4.absolutePath
        )
        if (runFfmpeg(plainCmd) && verifyOutputStreams(outputMp4, inStreams)) return true

        // 尝试 3: 视频无损 copy + 非标音频转 AAC
        if (inStreams.second) {
            if (outputMp4.exists()) outputMp4.delete()
            val aacFallback = arrayOf(
                "-y",
                "-fflags", "+genpts",
                "-i", inputFile.absolutePath,
                "-c:v", "copy",
                "-c:a", "aac",
                "-b:a", "192k",
                "-movflags", "+faststart",
                outputMp4.absolutePath
            )
            if (runFfmpeg(aacFallback) && verifyOutputStreams(outputMp4, inStreams)) return true
        }

        // 尝试 4: 原生 MediaMuxer 兜底
        return remuxTsToMp4Native(inputFile, outputMp4)
    }

    /**
     * 将有序分片列表（支持多组 DISCONTINUITY 独立重整时间戳、可选 libx264 重编码转码）合并封装为完整 MP4
     */
    fun mergeSegmentsToMp4(
        tmpDir: File,
        segFiles: List<File>,
        initFile: File? = null,
        discontinuityGroups: List<Int>? = null,
        outputMp4: File,
        transcodeMp4: Boolean = false
    ): Boolean {
        val validSegs = segFiles.filter { it.exists() && it.length() > 0 }
        if (validSegs.isEmpty()) return false
        outputMp4.parentFile?.mkdirs()

        // 按 DISCONTINUITY 分组，先各自归零时间戳并打包为标准段文件，再统一 concat，防止多段拼接掉时长或音画飘移
        val hasDiscontinuity = discontinuityGroups != null && discontinuityGroups.distinct().size > 1
        val workPrefix = "mmerge_${System.currentTimeMillis()}"
        val partFiles = mutableListOf<File>()
        try {
            if (initFile != null && initFile.exists() && initFile.length() > 0) {
                // fMP4 带 init 段：按二进制拼接后 remux 或转码
                val combined = File(tmpDir, "${workPrefix}_fmp4_raw.mp4")
                combined.outputStream().use { fos ->
                    initFile.inputStream().use { it.copyTo(fos) }
                    validSegs.forEach { f -> f.inputStream().use { it.copyTo(fos) } }
                }
                if (transcodeMp4) {
                    val tcCmd = arrayOf(
                        "-y", "-fflags", "+genpts+discardcorrupt", "-i", combined.absolutePath,
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", outputMp4.absolutePath
                    )
                    if (runFfmpeg(tcCmd) && outputMp4.exists() && outputMp4.length() > 1024) return true
                }
                return remuxTsToMp4(combined, outputMp4)
            }

            if (hasDiscontinuity && discontinuityGroups != null && discontinuityGroups.size == segFiles.size) {
                val grouped = linkedMapOf<Int, MutableList<File>>()
                for (i in segFiles.indices) {
                    val sf = segFiles[i]
                    if (sf.exists() && sf.length() > 0) {
                        grouped.getOrPut(discontinuityGroups[i]) { mutableListOf() }.add(sf)
                    }
                }
                var gIdx = 0
                for ((_, filesInGroup) in grouped) {
                    if (filesInGroup.isEmpty()) continue
                    val listFile = File(tmpDir, "${workPrefix}_g${gIdx}.txt")
                    listFile.writeText(filesInGroup.joinToString("\n") {
                        "file '${it.absolutePath.replace("'", "'\\''")}'"
                    })
                    val partOut = File(tmpDir, "${workPrefix}_part_${gIdx}.mp4")
                    val partArgs = if (transcodeMp4) {
                        arrayOf(
                            "-y", "-f", "concat", "-safe", "0", "-i", listFile.absolutePath,
                            "-fflags", "+genpts+discardcorrupt", "-avoid_negative_ts", "make_zero",
                            "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
                            "-c:a", "aac", "-b:a", "192k", partOut.absolutePath
                        )
                    } else {
                        arrayOf(
                            "-y", "-f", "concat", "-safe", "0", "-i", listFile.absolutePath,
                            "-fflags", "+genpts+discardcorrupt", "-avoid_negative_ts", "make_zero",
                            "-c", "copy", "-bsf:a", "aac_adtstoasc", partOut.absolutePath
                        )
                    }
                    if (!runFfmpeg(partArgs) || !partOut.exists() || partOut.length() <= 1024) {
                        val fbArgs = arrayOf(
                            "-y", "-f", "concat", "-safe", "0", "-i", listFile.absolutePath,
                            "-fflags", "+genpts+discardcorrupt", "-avoid_negative_ts", "make_zero",
                            "-c", "copy", partOut.absolutePath
                        )
                        runFfmpeg(fbArgs)
                    }
                    listFile.delete()
                    if (partOut.exists() && partOut.length() > 1024) {
                        partFiles.add(partOut)
                    }
                    gIdx++
                }
                if (partFiles.size >= 2) {
                    val masterList = File(tmpDir, "${workPrefix}_master.txt")
                    masterList.writeText(partFiles.joinToString("\n") {
                        "file '${it.absolutePath.replace("'", "'\\''")}'"
                    })
                    if (outputMp4.exists()) outputMp4.delete()
                    val joinCmd = arrayOf(
                        "-y", "-f", "concat", "-safe", "0", "-i", masterList.absolutePath,
                        "-c", "copy", "-movflags", "+faststart", outputMp4.absolutePath
                    )
                    val ok = runFfmpeg(joinCmd) && outputMp4.exists() && outputMp4.length() > 1024
                    masterList.delete()
                    if (ok) return true
                } else if (partFiles.size == 1) {
                    val remuxOk = remuxTsToMp4(partFiles[0], outputMp4)
                    if (remuxOk) return true
                }
            }

            // 单连续流直接 concat 转码或封装
            val listFile = File(tmpDir, "${workPrefix}_all.txt")
            listFile.writeText(validSegs.joinToString("\n") {
                "file '${it.absolutePath.replace("'", "'\\''")}'"
            })
            if (outputMp4.exists()) outputMp4.delete()
            val args = if (transcodeMp4) {
                arrayOf(
                    "-y", "-f", "concat", "-safe", "0", "-i", listFile.absolutePath,
                    "-fflags", "+genpts+discardcorrupt", "-avoid_negative_ts", "make_zero",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", outputMp4.absolutePath
                )
            } else {
                arrayOf(
                    "-y", "-f", "concat", "-safe", "0", "-i", listFile.absolutePath,
                    "-fflags", "+genpts+discardcorrupt", "-avoid_negative_ts", "make_zero",
                    "-c", "copy", "-bsf:a", "aac_adtstoasc", "-movflags", "+faststart", outputMp4.absolutePath
                )
            }
            val ok = runFfmpeg(args) && outputMp4.exists() && outputMp4.length() > 1024
            listFile.delete()
            if (ok) return true

            // 终极兜底：二进制直拼后走 remuxTsToMp4
            val rawBin = File(tmpDir, "${workPrefix}_fallback.ts")
            rawBin.outputStream().use { fos ->
                validSegs.forEach { f -> f.inputStream().use { it.copyTo(fos) } }
            }
            val fbOk = remuxTsToMp4(rawBin, outputMp4)
            rawBin.delete()
            return fbOk
        } catch (_: Exception) {
            return false
        } finally {
            partFiles.forEach { try { it.delete() } catch (_: Exception) {} }
            try { File(tmpDir, "${workPrefix}_fmp4_raw.mp4").delete() } catch (_: Exception) {}
        }
    }

    private fun verifyOutputStreams(outFile: File, inStreams: Pair<Boolean, Boolean>): Boolean {
        if (!outFile.exists() || outFile.length() < 1024) return false
        val outStreams = probeStreamPresence(outFile)
        if (inStreams.first && !outStreams.first) return false
        if (inStreams.second && !outStreams.second) return false
        return outStreams.first || outStreams.second
    }

    private fun muxVideoAndAudioNative(videoFile: File, audioFile: File, outputMp4: File): Boolean {
        var muxer: MediaMuxer? = null
        val vExtractor = MediaExtractor()
        val aExtractor = MediaExtractor()
        return try {
            if (outputMp4.exists()) outputMp4.delete()
            vExtractor.setDataSource(videoFile.absolutePath)
            aExtractor.setDataSource(audioFile.absolutePath)

            val vTrackIdx = findTrackIndex(vExtractor, "video/")
            val aTrackIdx = findTrackIndex(aExtractor, "audio/")
            if (vTrackIdx < 0) return false

            muxer = MediaMuxer(outputMp4.absolutePath, MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4)
            vExtractor.selectTrack(vTrackIdx)
            val muxVideoTrack = muxer.addTrack(vExtractor.getTrackFormat(vTrackIdx))

            var muxAudioTrack = -1
            if (aTrackIdx >= 0) {
                aExtractor.selectTrack(aTrackIdx)
                try {
                    muxAudioTrack = muxer.addTrack(aExtractor.getTrackFormat(aTrackIdx))
                } catch (_: Exception) {
                    muxAudioTrack = -1
                }
            }
            if (muxAudioTrack < 0 && audioFile.length() > 1024) return false

            muxer.start()
            copyTrackSamples(vExtractor, muxer, muxVideoTrack)
            if (muxAudioTrack >= 0) {
                copyTrackSamples(aExtractor, muxer, muxAudioTrack)
            }
            outputMp4.exists() && outputMp4.length() > 1024
        } catch (_: Exception) {
            false
        } finally {
            try { vExtractor.release() } catch (_: Exception) {}
            try { aExtractor.release() } catch (_: Exception) {}
            try { muxer?.stop() } catch (_: Exception) {}
            try { muxer?.release() } catch (_: Exception) {}
        }
    }

    private fun remuxTsToMp4Native(tsFile: File, outputMp4: File): Boolean {
        var muxer: MediaMuxer? = null
        val extractor = MediaExtractor()
        return try {
            if (outputMp4.exists()) outputMp4.delete()
            extractor.setDataSource(tsFile.absolutePath)
            val trackCount = extractor.trackCount
            if (trackCount <= 0) return false

            muxer = MediaMuxer(outputMp4.absolutePath, MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4)
            val trackMap = mutableMapOf<Int, Int>()
            var hadInputAudio = false
            var keptAudioTrack = false
            for (i in 0 until trackCount) {
                val fmt = extractor.getTrackFormat(i)
                val mime = fmt.getString(MediaFormat.KEY_MIME) ?: continue
                if (mime.startsWith("audio/")) hadInputAudio = true
                if (mime.startsWith("video/") || mime.startsWith("audio/")) {
                    try {
                        val added = muxer.addTrack(fmt)
                        extractor.selectTrack(i)
                        trackMap[i] = added
                        if (mime.startsWith("audio/")) keptAudioTrack = true
                    } catch (_: Exception) {}
                }
            }
            if (trackMap.isEmpty()) return false
            if (hadInputAudio && !keptAudioTrack) return false

            muxer.start()
            val buffer = ByteBuffer.allocate(1024 * 1024)
            val bufferInfo = MediaCodec.BufferInfo()
            val lastPtsByTrack = mutableMapOf<Int, Long>()

            while (true) {
                val sampleTrack = extractor.sampleTrackIndex
                if (sampleTrack < 0) break
                val targetTrack = trackMap[sampleTrack]
                if (targetTrack == null) {
                    extractor.advance()
                    continue
                }
                buffer.clear()
                val sampleSize = extractor.readSampleData(buffer, 0)
                if (sampleSize < 0) break

                val prevPts = lastPtsByTrack[sampleTrack] ?: -1L
                var pts = extractor.sampleTime
                if (pts < 0L) pts = if (prevPts >= 0L) prevPts + 1L else 0L
                if (pts <= prevPts) pts = prevPts + 1L
                lastPtsByTrack[sampleTrack] = pts

                bufferInfo.offset = 0
                bufferInfo.size = sampleSize
                bufferInfo.presentationTimeUs = pts
                bufferInfo.flags = extractor.sampleFlags
                try {
                    muxer.writeSampleData(targetTrack, buffer, bufferInfo)
                } catch (_: Exception) {}
                extractor.advance()
            }
            outputMp4.exists() && outputMp4.length() > 1024
        } catch (_: Exception) {
            false
        } finally {
            try { extractor.release() } catch (_: Exception) {}
            try { muxer?.stop() } catch (_: Exception) {}
            try { muxer?.release() } catch (_: Exception) {}
        }
    }

    private fun findTrackIndex(extractor: MediaExtractor, prefix: String): Int {
        for (i in 0 until extractor.trackCount) {
            val mime = extractor.getTrackFormat(i).getString(MediaFormat.KEY_MIME) ?: ""
            if (mime.startsWith(prefix)) return i
        }
        return -1
    }

    private fun copyTrackSamples(extractor: MediaExtractor, muxer: MediaMuxer, dstTrack: Int) {
        val buffer = ByteBuffer.allocate(1024 * 1024)
        val info = MediaCodec.BufferInfo()
        var lastPts = -1L
        while (true) {
            buffer.clear()
            val size = extractor.readSampleData(buffer, 0)
            if (size < 0) break
            var pts = extractor.sampleTime
            if (pts < 0L) pts = if (lastPts >= 0L) lastPts + 1L else 0L
            if (pts <= lastPts) pts = lastPts + 1L
            lastPts = pts
            info.offset = 0
            info.size = size
            info.presentationTimeUs = pts
            info.flags = extractor.sampleFlags
            try {
                muxer.writeSampleData(dstTrack, buffer, info)
            } catch (_: Exception) {}
            extractor.advance()
        }
    }

    fun exportToPublicDownloads(context: Context, sourceFile: File, subFolder: String): String {
        if (!sourceFile.exists()) return ""
        val ext = sourceFile.extension.lowercase()
        val isAudio = ext in listOf("mp3", "m4a", "aac", "flac", "wav", "ogg", "opus", "wma")
        val isVideo = ext in listOf("mp4", "ts", "mkv", "webm", "flv", "mov", "avi", "m4v", "3gp")
        val isImage = ext in listOf("jpg", "jpeg", "png", "webp", "gif", "bmp", "avif", "heic", "heif", "svg", "ico", "tif", "tiff")
        val mime = when (ext) {
            "mp4" -> "video/mp4"
            "mkv" -> "video/x-matroska"
            "webm" -> "video/webm"
            "ts" -> "video/mp2t"
            "m4a", "aac" -> "audio/mp4"
            "mp3" -> "audio/mpeg"
            "flac" -> "audio/flac"
            "wav" -> "audio/wav"
            "ogg", "opus" -> "audio/ogg"
            "jpg", "jpeg", "jfif" -> "image/jpeg"
            "png" -> "image/png"
            "apng" -> "image/apng"
            "webp" -> "image/webp"
            "gif" -> "image/gif"
            "bmp" -> "image/bmp"
            "avif" -> "image/avif"
            "heic", "heif" -> "image/heic"
            "jxl" -> "image/jxl"
            "ico" -> "image/x-icon"
            "tif", "tiff" -> "image/tiff"
            "svg" -> "image/svg+xml"
            "pdf" -> "application/pdf"
            "zip" -> "application/zip"
            "rar" -> "application/vnd.rar"
            "7z" -> "application/x-7z-compressed"
            "tar" -> "application/x-tar"
            "gz" -> "application/gzip"
            "bz2" -> "application/x-bzip2"
            "xz" -> "application/x-xz"
            "doc" -> "application/msword"
            "docx" -> "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            "xls" -> "application/vnd.ms-excel"
            "xlsx" -> "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            "ppt" -> "application/vnd.ms-powerpoint"
            "pptx" -> "application/vnd.openxmlformats-officedocument.presentationml.presentation"
            "txt", "log", "lrc" -> "text/plain"
            "md" -> "text/markdown"
            "json" -> "application/json"
            "xml" -> "application/xml"
            "csv" -> "text/csv"
            "srt" -> "application/x-subrip"
            "vtt" -> "text/vtt"
            "ttf" -> "font/ttf"
            "otf" -> "font/otf"
            "woff" -> "font/woff"
            "woff2" -> "font/woff2"
            "glb" -> "model/gltf-binary"
            "gltf" -> "model/gltf+json"
            "epub" -> "application/epub+zip"
            "apk" -> "application/vnd.android.package-archive"
            else -> when {
                isAudio -> "audio/*"
                isVideo -> "video/*"
                isImage -> "image/*"
                else -> "application/octet-stream"
            }
        }

        val customUriStr = AppConfig.customSaveUri
        if (customUriStr.isNotBlank()) {
            try {
                val treeUri = Uri.parse(customUriStr)
                var targetDir = DocumentFile.fromTreeUri(context, treeUri)
                if (targetDir != null && targetDir.canWrite()) {
                    if (subFolder.isNotBlank()) {
                        val existing = targetDir.findFile(subFolder)
                        targetDir = if (existing != null && existing.isDirectory) existing
                        else targetDir.createDirectory(subFolder) ?: targetDir
                    }
                    targetDir.findFile(sourceFile.name)?.delete()
                    val docFile = targetDir.createFile(mime, sourceFile.name)
                    if (docFile != null) {
                        context.contentResolver.openOutputStream(docFile.uri)?.use { out ->
                            FileInputStream(sourceFile).use { inp -> inp.copyTo(out) }
                        }
                        return docFile.uri.toString()
                    }
                }
            } catch (_: Exception) {}
        }

        return try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                val baseDir = when {
                    isImage -> Environment.DIRECTORY_PICTURES
                    isAudio -> Environment.DIRECTORY_MUSIC
                    isVideo -> Environment.DIRECTORY_MOVIES
                    else -> Environment.DIRECTORY_DOWNLOADS
                }
                val relPath = if (subFolder.isNotBlank()) "$baseDir/StarStream/$subFolder" else "$baseDir/StarStream"
                val values = ContentValues().apply {
                    put(MediaStore.MediaColumns.DISPLAY_NAME, sourceFile.name)
                    put(MediaStore.MediaColumns.MIME_TYPE, mime)
                    put(MediaStore.MediaColumns.RELATIVE_PATH, relPath)
                    put(MediaStore.MediaColumns.IS_PENDING, 1)
                }
                val collection = when {
                    isImage -> MediaStore.Images.Media.EXTERNAL_CONTENT_URI
                    isAudio -> MediaStore.Audio.Media.EXTERNAL_CONTENT_URI
                    isVideo -> MediaStore.Video.Media.EXTERNAL_CONTENT_URI
                    else -> MediaStore.Downloads.EXTERNAL_CONTENT_URI
                }
                val uri = context.contentResolver.insert(collection, values) ?: return ""
                context.contentResolver.openOutputStream(uri)?.use { out ->
                    FileInputStream(sourceFile).use { inp -> inp.copyTo(out) }
                }
                values.clear()
                values.put(MediaStore.MediaColumns.IS_PENDING, 0)
                context.contentResolver.update(uri, values, null, null)
                uri.toString()
            } else {
                val pubDirType = when {
                    isImage -> Environment.DIRECTORY_PICTURES
                    isAudio -> Environment.DIRECTORY_MUSIC
                    isVideo -> Environment.DIRECTORY_MOVIES
                    else -> Environment.DIRECTORY_DOWNLOADS
                }
                val root = Environment.getExternalStoragePublicDirectory(pubDirType)
                val destDir = if (subFolder.isNotBlank()) File(root, "StarStream/$subFolder") else File(root, "StarStream")
                destDir.mkdirs()
                val destFile = File(destDir, sourceFile.name)
                sourceFile.copyTo(destFile, overwrite = true)
                destFile.absolutePath
            }
        } catch (_: Exception) {
            ""
        }
    }

    /**
     * 将封装完成的单个动态实况图文件（绝不额外导出散落的纯 MP4 视频）写入手机系统相册：
     * - Android 实况图 (.jpg / .MP.jpg) -> DCIM/Camera (最大兼容 vivo/OPPO/小米/华为荣耀/三星 相册)
     * - 动图 (.gif) -> Pictures/StarStream
     * - 苹果实况包 (.livp) -> Download/StarStream
     */
    fun exportSingleLivePhotoToGallery(context: Context, liveFile: File, profile: String): String {
        val customUriStr = AppConfig.customSaveUri
        if (customUriStr.isNotBlank()) {
            return exportToPublicDownloads(context, liveFile, "")
        }
        val prof = resolveLivePhotoProfile(profile)
        val ext = liveFile.extension.lowercase()
        val isGif = ext == "gif" || prof == "gif"
        val isLivp = ext == "livp" || prof == "apple"
        if (isLivp) return exportToPublicDownloads(context, liveFile, "")
        return try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                val relDir = if (isGif) "${Environment.DIRECTORY_PICTURES}/StarStream" else "${Environment.DIRECTORY_DCIM}/Camera"
                val mime = if (isGif) "image/gif" else "image/jpeg"
                val imgValues = ContentValues().apply {
                    put(MediaStore.MediaColumns.DISPLAY_NAME, liveFile.name)
                    put(MediaStore.MediaColumns.MIME_TYPE, mime)
                    put(MediaStore.MediaColumns.RELATIVE_PATH, relDir)
                    put(MediaStore.MediaColumns.IS_PENDING, 1)
                }
                val imgUri = context.contentResolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, imgValues) ?: return ""
                context.contentResolver.openOutputStream(imgUri)?.use { out ->
                    FileInputStream(liveFile).use { inp -> inp.copyTo(out) }
                }
                imgValues.clear()
                imgValues.put(MediaStore.MediaColumns.IS_PENDING, 0)
                context.contentResolver.update(imgUri, imgValues, null, null)
                imgUri.toString()
            } else {
                val targetDir = if (isGif) {
                    File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_PICTURES), "StarStream")
                } else {
                    File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DCIM), "Camera")
                }.apply { mkdirs() }
                val dstImg = File(targetDir, liveFile.name)
                liveFile.copyTo(dstImg, overwrite = true)
                dstImg.absolutePath
            }
        } catch (_: Throwable) {
            exportToPublicDownloads(context, liveFile, "")
        }
    }

    fun deleteExportedFile(context: Context, exportedUriOrPath: String) {
        if (exportedUriOrPath.isBlank()) return
        try {
            if (exportedUriOrPath.startsWith("content://")) {
                val uri = Uri.parse(exportedUriOrPath)
                val doc = DocumentFile.fromSingleUri(context, uri)
                if (doc != null && doc.exists() && doc.delete()) return
                context.contentResolver.delete(uri, null, null)
            } else {
                File(exportedUriOrPath).delete()
            }
        } catch (_: Exception) {}
    }

    /**
     * 使用内置 FFmpegKit 进行任意音视频格式转换（支持极速无损转封装与兼容重编码）
     */
    fun convertFileFormat(
        inputFile: File,
        targetFormat: String,
        outputFile: File,
        reencode: Boolean = false,
        onLog: ((String) -> Unit)? = null
    ): Boolean {
        if (!inputFile.exists() || inputFile.length() < 64) return false
        val fmt = targetFormat.trim().lowercase().trimStart('.')
        if (fmt.isBlank() || fmt == "auto" || fmt == "original") {
            inputFile.copyTo(outputFile, overwrite = true)
            return outputFile.exists() && outputFile.length() > 0
        }
        val curExt = inputFile.extension.lowercase()
        if (curExt == fmt && !reencode) {
            if (inputFile.absolutePath != outputFile.absolutePath) {
                inputFile.copyTo(outputFile, overwrite = true)
            }
            return outputFile.exists() && outputFile.length() > 0
        }
        outputFile.parentFile?.mkdirs()
        if (outputFile.exists()) outputFile.delete()

        val cmd: Array<String> = when (fmt) {
            "mp3" -> arrayOf("-y", "-i", inputFile.absolutePath, "-vn", "-c:a", "libmp3lame", "-b:a", "192k", outputFile.absolutePath)
            "m4a", "aac" -> arrayOf("-y", "-i", inputFile.absolutePath, "-vn", "-c:a", "aac", "-b:a", "192k", outputFile.absolutePath)
            "flac" -> arrayOf("-y", "-i", inputFile.absolutePath, "-vn", "-c:a", "flac", outputFile.absolutePath)
            "wav" -> arrayOf("-y", "-i", inputFile.absolutePath, "-vn", outputFile.absolutePath)
            "gif" -> arrayOf("-y", "-i", inputFile.absolutePath, "-vf", "fps=12,scale=480:-1:flags=lanczos", outputFile.absolutePath)
            "mp4", "mkv", "mov", "ts", "flv", "avi", "webm" -> {
                if (!reencode && fmt in setOf("mp4", "mkv", "mov", "ts", "flv")) {
                    val baseArgs = mutableListOf("-y", "-fflags", "+genpts", "-i", inputFile.absolutePath, "-c", "copy")
                    if (fmt == "mp4") baseArgs.addAll(listOf("-movflags", "+faststart"))
                    baseArgs.add(outputFile.absolutePath)
                    baseArgs.toTypedArray()
                } else if (fmt == "webm") {
                    arrayOf("-y", "-i", inputFile.absolutePath, "-c:v", "libvpx", "-b:v", "1.5M", "-c:a", "libvorbis", outputFile.absolutePath)
                } else {
                    val encArgs = mutableListOf("-y", "-i", inputFile.absolutePath, "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-c:a", "aac", "-b:a", "160k")
                    if (fmt == "mp4") encArgs.addAll(listOf("-movflags", "+faststart"))
                    encArgs.add(outputFile.absolutePath)
                    encArgs.toTypedArray()
                }
            }
            else -> arrayOf("-y", "-i", inputFile.absolutePath, outputFile.absolutePath)
        }

        onLog?.invoke("FFmpeg 执行: ${cmd.joinToString(" ")}")
        var ok = runFfmpeg(cmd)
        if ((!ok || !outputFile.exists() || outputFile.length() < 64) && !reencode && fmt in setOf("mp4", "mkv", "mov", "ts", "flv")) {
            onLog?.invoke("无损封装不兼容，自动回退兼容转码 (H.264 + AAC)...")
            if (outputFile.exists()) outputFile.delete()
            val fbArgs = mutableListOf("-y", "-i", inputFile.absolutePath, "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-c:a", "aac", "-b:a", "160k")
            if (fmt == "mp4") fbArgs.addAll(listOf("-movflags", "+faststart"))
            fbArgs.add(outputFile.absolutePath)
            ok = runFfmpeg(fbArgs.toTypedArray())
        }
        return ok && outputFile.exists() && outputFile.length() > 64
    }

    /**
     * 将任意本地视频文件（可选转换格式）直接导出至手机系统相册 (Movies/StarStream)
     */
    fun exportVideoToSystemGallery(
        context: Context,
        sourceFile: File,
        targetFormat: String = "",
        reencode: Boolean = false
    ): Pair<Boolean, String> {
        if (!sourceFile.exists() || sourceFile.length() < 64) return false to "源文件不存在"
        val fmt = targetFormat.trim().lowercase().trimStart('.')
        var fileToExport = sourceFile
        var tempConverted: File? = null
        if (fmt.isNotEmpty() && fmt != "original" && fmt != "auto" && sourceFile.extension.lowercase() != fmt) {
            val tmp = File(context.cacheDir, "export_${System.currentTimeMillis()}_${sourceFile.nameWithoutExtension}.$fmt")
            if (!convertFileFormat(sourceFile, fmt, tmp, reencode = reencode)) {
                tmp.delete()
                return false to "FFmpeg 格式转换失败"
            }
            fileToExport = tmp
            tempConverted = tmp
        }

        val ext = fileToExport.extension.lowercase().ifBlank { "mp4" }
        val isAudio = ext in setOf("mp3", "m4a", "aac", "flac", "wav", "ogg", "opus")
        val mime = when (ext) {
            "mp4" -> "video/mp4"
            "mkv" -> "video/x-matroska"
            "mov" -> "video/quicktime"
            "ts" -> "video/mp2t"
            "flv" -> "video/x-flv"
            "webm" -> "video/webm"
            "avi" -> "video/x-msvideo"
            "mp3" -> "audio/mpeg"
            "m4a" -> "audio/mp4"
            "aac" -> "audio/aac"
            "flac" -> "audio/flac"
            else -> if (isAudio) "audio/*" else "video/mp4"
        }

        return try {
            val savedPath: String
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                val baseDir = if (isAudio) Environment.DIRECTORY_MUSIC else Environment.DIRECTORY_MOVIES
                val values = ContentValues().apply {
                    put(MediaStore.MediaColumns.DISPLAY_NAME, fileToExport.name)
                    put(MediaStore.MediaColumns.MIME_TYPE, mime)
                    put(MediaStore.MediaColumns.RELATIVE_PATH, "$baseDir/StarStream")
                    put(MediaStore.MediaColumns.IS_PENDING, 1)
                }
                val collection = if (isAudio) MediaStore.Audio.Media.EXTERNAL_CONTENT_URI else MediaStore.Video.Media.EXTERNAL_CONTENT_URI
                val uri = context.contentResolver.insert(collection, values)
                    ?: return false to "系统相册 MediaStore 创建条目失败"
                context.contentResolver.openOutputStream(uri)?.use { out ->
                    FileInputStream(fileToExport).use { inp -> inp.copyTo(out) }
                }
                values.clear()
                values.put(MediaStore.MediaColumns.IS_PENDING, 0)
                context.contentResolver.update(uri, values, null, null)
                savedPath = "$baseDir/StarStream/${fileToExport.name}"
            } else {
                val pubDir = Environment.getExternalStoragePublicDirectory(
                    if (isAudio) Environment.DIRECTORY_MUSIC else Environment.DIRECTORY_MOVIES
                )
                val destDir = File(pubDir, "StarStream").apply { mkdirs() }
                val destFile = File(destDir, fileToExport.name)
                fileToExport.copyTo(destFile, overwrite = true)
                android.media.MediaScannerConnection.scanFile(context, arrayOf(destFile.absolutePath), arrayOf(mime), null)
                savedPath = destFile.absolutePath
            }
            true to savedPath
        } catch (e: Exception) {
            false to (e.message ?: "导出相册失败")
        } finally {
            tempConverted?.delete()
        }
    }

    fun renameExportedFile(context: Context, exportedUriOrPath: String, newFileNameWithExt: String): String {
        if (exportedUriOrPath.isBlank()) return ""
        try {
            if (exportedUriOrPath.startsWith("content://")) {
                val uri = Uri.parse(exportedUriOrPath)
                val doc = DocumentFile.fromSingleUri(context, uri)
                if (doc != null && doc.renameTo(newFileNameWithExt)) {
                    return doc.uri.toString()
                }
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                    val cv = ContentValues().apply {
                        put(MediaStore.MediaColumns.DISPLAY_NAME, newFileNameWithExt)
                    }
                    context.contentResolver.update(uri, cv, null, null)
                    return exportedUriOrPath
                }
            } else {
                val oldF = File(exportedUriOrPath)
                if (oldF.exists()) {
                    val newF = File(oldF.parentFile, newFileNameWithExt)
                    if (oldF.renameTo(newF)) return newF.absolutePath
                }
            }
        } catch (_: Exception) {}
        return exportedUriOrPath
    }
}
