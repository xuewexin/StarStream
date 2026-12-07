package com.starstream.downloader.ui

import android.app.Activity
import android.content.Context
import android.text.Editable
import android.text.InputType
import android.text.TextWatcher
import android.view.Gravity
import android.view.ViewGroup
import android.widget.*
import com.starstream.downloader.R
import com.starstream.downloader.core.AndroidMediaMuxer
import com.starstream.downloader.core.AppConfig
import com.starstream.downloader.core.VideoParser
import kotlinx.coroutines.*
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File
import java.net.URL
import java.util.concurrent.TimeUnit

/**
 * 移动端 M3U8 分片抓取 / 区间选择下载 / 本地已缓存分片 FFmpeg 合成转码 MP4 对话框
 * 配置并提交后保留在当前页面，不强制跳转离开浏览/解析界面。
 */
object SegmentPickerDialog {

    private data class SegPreview(
        val totalCount: Int,
        val totalDurationSec: Double,
        val isEncrypted: Boolean,
        val hasInitMap: Boolean,
        val durations: List<Double>
    )

    fun show(
        activity: Activity,
        scope: CoroutineScope,
        initialTitle: String,
        m3u8Url: String,
        headers: Map<String, String>,
        onStartDownload: (editedTitle: String, startIdx: Int, endIdx: Int, transcodeMp4: Boolean, keepSegments: Boolean) -> Unit
    ) {
        val box = ScrollView(activity)
        val inner = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(44, 28, 44, 24)
        }
        box.addView(inner)

        val etTitle = EditText(activity).apply {
            setText(initialTitle)
            hint = "视频保存标题（可修改）"
            setTextColor(activity.getColor(R.color.text_primary))
            setHintTextColor(activity.getColor(R.color.text_muted))
            setBackgroundResource(R.drawable.bg_input)
            setPadding(24, 18, 24, 18)
            textSize = 13.5f
        }
        inner.addView(etTitle, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = 16
        })

        val tvStatus = TextView(activity).apply {
            text = "正在解析 M3U8 分片列表..."
            setTextColor(activity.getColor(R.color.accent_cyan))
            textSize = 12.5f
            setBackgroundResource(R.drawable.bg_card)
            setPadding(24, 18, 24, 18)
        }
        inner.addView(tvStatus, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = 16
        })

        // 快捷区间按钮行
        val presetRow = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        val btnAll = makeChipBtn(activity, "全部分片")
        val btnFirst20 = makeChipBtn(activity, "前 20 片")
        val btnLast20 = makeChipBtn(activity, "后 20 片")
        val btnFirst1 = makeChipBtn(activity, "仅第 1 片")
        listOf(btnAll, btnFirst20, btnLast20, btnFirst1).forEach { b ->
            presetRow.addView(b, LinearLayout.LayoutParams(0, 84, 1f).apply { marginEnd = 8 })
        }
        inner.addView(presetRow, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = 16
        })

        // 起止编号输入行
        val rangeRow = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        val etStart = EditText(activity).apply {
            hint = "起始 (1)"
            inputType = InputType.TYPE_CLASS_NUMBER
            setTextColor(activity.getColor(R.color.text_primary))
            setHintTextColor(activity.getColor(R.color.text_muted))
            setBackgroundResource(R.drawable.bg_input)
            setPadding(20, 14, 20, 14)
            textSize = 13f
            gravity = Gravity.CENTER
        }
        val tvDash = TextView(activity).apply {
            text = " 至 "
            setTextColor(activity.getColor(R.color.text_secondary))
            textSize = 13f
            setPadding(12, 0, 12, 0)
        }
        val etEnd = EditText(activity).apply {
            hint = "结束 (末尾)"
            inputType = InputType.TYPE_CLASS_NUMBER
            setTextColor(activity.getColor(R.color.text_primary))
            setHintTextColor(activity.getColor(R.color.text_muted))
            setBackgroundResource(R.drawable.bg_input)
            setPadding(20, 14, 20, 14)
            textSize = 13f
            gravity = Gravity.CENTER
        }
        rangeRow.addView(etStart, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        rangeRow.addView(tvDash)
        rangeRow.addView(etEnd, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        inner.addView(rangeRow, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = 10
        })

        val tvRangeEstimate = TextView(activity).apply {
            text = "默认下载全部分片（支持指定连续区间并合并封装）"
            setTextColor(activity.getColor(R.color.accent_green))
            textSize = 12f
        }
        inner.addView(tvRangeEstimate, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = 14
        })

        val cbTranscode = CheckBox(activity).apply {
            text = "下载完成后使用 FFmpeg 合成转码为标准 MP4 (libx264/AAC)"
            isChecked = true
            setTextColor(activity.getColor(R.color.text_primary))
            textSize = 12.5f
        }
        val cbKeepSegs = CheckBox(activity).apply {
            text = "保留本地原始 TS/M4S 分片缓存目录（方便二次合成）"
            isChecked = false
            setTextColor(activity.getColor(R.color.text_primary))
            textSize = 12.5f
        }
        inner.addView(cbTranscode)
        inner.addView(cbKeepSegs, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = 14
        })

        val btnCachedMgr = Button(activity).apply {
            text = "管理本地已缓存分片 / 一键合成转码 MP4"
            setBackgroundResource(R.drawable.bg_input)
            setTextColor(activity.getColor(R.color.accent_cyan))
            textSize = 12.5f
        }
        inner.addView(btnCachedMgr, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 96))

        var loadedPreview: SegPreview? = null

        fun updateEstimate() {
            val prev = loadedPreview ?: return
            val s = (etStart.text.toString().toIntOrNull() ?: 1).coerceIn(1, prev.totalCount.coerceAtLeast(1))
            val e = (etEnd.text.toString().toIntOrNull() ?: prev.totalCount).coerceIn(s, prev.totalCount.coerceAtLeast(1))
            val segCount = e - s + 1
            val durSec = if (prev.durations.size == prev.totalCount) {
                prev.durations.subList(s - 1, e).sum()
            } else 0.0
            val m = (durSec / 60).toInt()
            val sec = (durSec % 60).toInt()
            tvRangeEstimate.text = "已选第 $s ~ $e 片（共 $segCount 片，预估时长 ${String.format("%02d:%02d", m, sec)}）"
        }

        val watcher = object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {}
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) {}
            override fun afterTextChanged(s: Editable?) { updateEstimate() }
        }
        etStart.addTextChangedListener(watcher)
        etEnd.addTextChangedListener(watcher)

        btnAll.setOnClickListener {
            val n = loadedPreview?.totalCount ?: 0
            if (n > 0) {
                etStart.setText("1")
                etEnd.setText(n.toString())
            }
        }
        btnFirst20.setOnClickListener {
            val n = loadedPreview?.totalCount ?: 0
            if (n > 0) {
                etStart.setText("1")
                etEnd.setText(minOf(20, n).toString())
            }
        }
        btnLast20.setOnClickListener {
            val n = loadedPreview?.totalCount ?: 0
            if (n > 0) {
                etStart.setText(maxOf(1, n - 19).toString())
                etEnd.setText(n.toString())
            }
        }
        btnFirst1.setOnClickListener {
            if ((loadedPreview?.totalCount ?: 0) > 0) {
                etStart.setText("1")
                etEnd.setText("1")
            }
        }

        btnCachedMgr.setOnClickListener {
            showCachedSegmentsManager(activity, scope)
        }

        val dlg = ThemeManager.dialogBuilder(activity)
            .setTitle("分片下载与本地合成 MP4")
            .setView(box)
            .setPositiveButton("开始分片下载（留在当前页）") { _, _ ->
                val chosenTitle = etTitle.text.toString().trim().ifBlank { initialTitle }
                val total = loadedPreview?.totalCount ?: 0
                val rawS = etStart.text.toString().toIntOrNull() ?: 0
                val rawE = etEnd.text.toString().toIntOrNull() ?: 0
                val useRange = rawS > 0 && (rawE >= rawS || total > 0)
                val finalS = if (useRange) rawS.coerceAtLeast(1) else 0
                val finalE = if (useRange) {
                    (if (rawE >= rawS) rawE else total).coerceAtLeast(finalS)
                } else 0
                onStartDownload(
                    chosenTitle,
                    finalS,
                    finalE,
                    cbTranscode.isChecked,
                    cbKeepSegs.isChecked
                )
            }
            .setNegativeButton("关闭", null)
            .create()
        dlg.show()

        scope.launch(Dispatchers.IO) {
            val prev = parseM3u8Overview(m3u8Url, headers)
            withContext(Dispatchers.Main) {
                if (activity.isFinishing || !dlg.isShowing) return@withContext
                if (prev == null || prev.totalCount == 0) {
                    tvStatus.text = "未能预解析分片列表（可能受防盗链/动态签名限制），仍可直接点「开始分片下载」全量抓取"
                    tvStatus.setTextColor(activity.getColor(R.color.accent_amber))
                } else {
                    loadedPreview = prev
                    val m = (prev.totalDurationSec / 60).toInt()
                    val sec = (prev.totalDurationSec % 60).toInt()
                    val flags = buildList {
                        if (prev.isEncrypted) add("AES-128加密")
                        if (prev.hasInitMap) add("fMP4/Init段")
                    }.joinToString(" · ")
                    tvStatus.text = "解析成功：共 ${prev.totalCount} 个分片 · 总时长 ${String.format("%02d:%02d", m, sec)}" +
                        if (flags.isNotEmpty()) "\n特征：$flags" else ""
                    etStart.setText("1")
                    etEnd.setText(prev.totalCount.toString())
                    updateEstimate()
                }
            }
        }
    }

    fun showCachedSegmentsManager(activity: Activity, scope: CoroutineScope) {
        val cacheRoot = activity.cacheDir
        val segDirs = cacheRoot.listFiles { f -> f.isDirectory && f.name.startsWith("seg_") }
            ?.sortedByDescending { it.lastModified() }
            ?.toMutableList()
            ?: mutableListOf()

        if (segDirs.isEmpty()) {
            ThemeManager.dialogBuilder(activity)
                .setTitle("本地缓存分片目录")
                .setMessage("当前暂无保留的分片缓存目录。\n在分片下载弹窗中勾选「保留本地原始分片缓存目录」后，即可在此随时重新合成转码为完整 MP4。")
                .setPositiveButton("知道了", null)
                .show()
            return
        }

        val labels = segDirs.map { dir ->
            val segs = dir.listFiles { f -> f.isFile && f.name.startsWith("vseg_") && f.name.endsWith(".ts") } ?: emptyArray()
            val totalKb = segs.sumOf { it.length() } / 1024L
            val mb = String.format("%.1f MB", totalKb / 1024.0)
            "${dir.name}（${segs.size} 个分片 · $mb）"
        }.toTypedArray()

        ThemeManager.dialogBuilder(activity)
            .setTitle("选择要合成转码 MP4 的分片缓存")
            .setItems(labels) { _, which ->
                val dir = segDirs[which]
                val etOutName = EditText(activity).apply {
                    setText("merged_${dir.name}")
                    hint = "输出 MP4 文件名"
                    setPadding(36, 24, 36, 24)
                }
                ThemeManager.dialogBuilder(activity)
                    .setTitle("确认合并转码 ${dir.name}")
                    .setView(etOutName)
                    .setPositiveButton("合成转码 MP4") { _, _ ->
                        val rawTitle = etOutName.text.toString().trim().ifBlank { dir.name }
                        val safeName = rawTitle.replace(Regex("[\\\\/*?:\"<>|]"), "_").trim()
                        Toast.makeText(activity, "正在本地 FFmpeg 合成转码 MP4，请稍候...", Toast.LENGTH_SHORT).show()
                        scope.launch(Dispatchers.IO) {
                            val segFiles = dir.listFiles { f -> f.isFile && f.name.startsWith("vseg_") && f.name.endsWith(".ts") }
                                ?.sortedBy { it.name }
                                ?: emptyList()
                            val initF = File(dir, "vseg_init.bin").takeIf { it.exists() && it.length() > 0 }
                            val outDir = File(activity.getExternalFilesDir(null), "downloads").apply { mkdirs() }
                            val outFile = File(outDir, "$safeName.mp4")
                            val ok = AndroidMediaMuxer.mergeSegmentsToMp4(
                                tmpDir = dir,
                                segFiles = segFiles,
                                initFile = initF,
                                discontinuityGroups = null,
                                outputMp4 = outFile,
                                transcodeMp4 = true
                            )
                            val uriStr = if (ok) AndroidMediaMuxer.exportToPublicDownloads(activity, outFile, "") else ""
                            withContext(Dispatchers.Main) {
                                if (!activity.isFinishing) {
                                    Toast.makeText(
                                        activity,
                                        if (ok) "本地分片合成转码成功：${outFile.name}${if (uriStr.isNotEmpty()) " (已导出系统相册/下载)" else ""}" else "合并失败，请检查分片是否完整",
                                        Toast.LENGTH_LONG
                                    ).show()
                                }
                            }
                        }
                    }
                    .setNeutralButton("清理此缓存目录") { _, _ ->
                        dir.deleteRecursively()
                        Toast.makeText(activity, "已清理缓存：${dir.name}", Toast.LENGTH_SHORT).show()
                    }
                    .setNegativeButton("取消", null)
                    .show()
            }
            .setNegativeButton("关闭", null)
            .show()
    }

    private fun makeChipBtn(ctx: Context, label: String): Button {
        return Button(ctx).apply {
            text = label
            textSize = 11f
            setPadding(6, 0, 6, 0)
            setBackgroundResource(R.drawable.bg_input)
            setTextColor(ctx.getColor(R.color.text_secondary))
        }
    }

    private fun parseM3u8Overview(m3u8Url: String, headers: Map<String, String>): SegPreview? {
        return try {
            val client = OkHttpClient.Builder()
                .connectTimeout(10, TimeUnit.SECONDS)
                .readTimeout(15, TimeUnit.SECONDS)
                .followRedirects(true)
                .build()

            fun fetchText(u: String): String? {
                val rb = Request.Builder().url(u)
                headers.forEach { (k, v) -> if (k.isNotBlank() && v.isNotBlank()) rb.header(k, v) }
                if (!headers.containsKey("User-Agent")) rb.header("User-Agent", AppConfig.getUserAgentString())
                client.newCall(rb.build()).execute().use { resp ->
                    if (!resp.isSuccessful) return null
                    return resp.body?.string()
                }
            }

            var targetUrl = m3u8Url
            var text = fetchText(targetUrl) ?: return null
            if (text.contains("#EXT-X-STREAM-INF")) {
                val lines = text.lines()
                var bestBw = -1L
                var bestSub = ""
                for (i in lines.indices) {
                    val l = lines[i].trim()
                    if (l.startsWith("#EXT-X-STREAM-INF") && i + 1 < lines.size) {
                        val bw = Regex("BANDWIDTH=(\\d+)").find(l)?.groupValues?.get(1)?.toLongOrNull() ?: 0L
                        val nxt = lines[i + 1].trim()
                        if (nxt.isNotEmpty() && !nxt.startsWith("#") && bw >= bestBw) {
                            bestBw = bw
                            bestSub = URL(URL(targetUrl), nxt).toString()
                        }
                    }
                }
                if (bestSub.isNotEmpty()) {
                    targetUrl = bestSub
                    text = fetchText(targetUrl) ?: return null
                }
            }

            val durs = mutableListOf<Double>()
            var curDur = 0.0
            var encrypted = false
            var hasInit = false
            for (raw in text.lines()) {
                val l = raw.trim()
                if (l.isEmpty()) continue
                if (l.startsWith("#EXT-X-KEY") && l.contains("AES-128", ignoreCase = true)) encrypted = true
                if (l.startsWith("#EXT-X-MAP")) hasInit = true
                if (l.startsWith("#EXTINF:")) {
                    curDur = l.removePrefix("#EXTINF:").substringBefore(",").trim().toDoubleOrNull() ?: 0.0
                    continue
                }
                if (l.startsWith("#")) continue
                durs.add(curDur)
                curDur = 0.0
            }
            SegPreview(
                totalCount = durs.size,
                totalDurationSec = durs.sum(),
                isEncrypted = encrypted,
                hasInitMap = hasInit,
                durations = durs
            )
        } catch (_: Throwable) {
            null
        }
    }
}
