package com.starstream.downloader.ui

import android.app.Activity
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.net.Uri
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.*
import com.starstream.downloader.R
import com.starstream.downloader.core.AppConfig
import com.starstream.downloader.core.DownloadTask
import com.starstream.downloader.core.HttpClientProvider
import com.starstream.downloader.core.LocalStreamProxy
import com.starstream.downloader.core.SegmentCacheHelper
import com.starstream.downloader.core.TaskManager
import com.starstream.downloader.core.TaskStatus
import kotlinx.coroutines.*
import okhttp3.Request
import java.io.File
import java.net.URL

/**
 * 移动端综合弹窗集合：
 * 1. 任务详情查看与编辑 (名字、网址、报错、未下载分片、代理、转换格式、令牌刷新开关、补齐分片、去广告删片)
 * 2. M3U8 广告片段识别与手动删除 / 保留全部编辑器
 * 3. 网站默认配置与视频名字+位置偏好记录管理
 * 4. 按周周期弹出的作者 Star 请求与分享弹窗
 */
object TaskDetailAndPrefsDialogs {

    private val FORMAT_OPTIONS = listOf(
        "auto" to "自动 (默认 MP4)",
        "mp4" to "MP4 (标准通用)",
        "mkv" to "MKV (无损封装)",
        "mov" to "MOV",
        "ts" to "TS",
        "flv" to "FLV",
        "mp3" to "MP3 (转音频)",
        "m4a" to "M4A (转音频)",
        "original" to "保持原始格式"
    )

    fun showTaskDetailDialog(
        activity: Activity,
        scope: CoroutineScope,
        task: DownloadTask,
        onUpdated: () -> Unit
    ) {
        val pal = ThemeManager.current()
        val sv = ScrollView(activity)
        val inner = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(36, 24, 36, 20)
        }
        sv.addView(inner)

        fun addLbl(txt: String, color: Int = pal.textSecondary, top: Int = 12) {
            inner.addView(TextView(activity).apply {
                text = txt
                textSize = 12f
                setTextColor(color)
                setPadding(0, top, 0, 4)
            })
        }

        // 状态与报错卡片
        if (task.status == TaskStatus.ERROR || task.errorMsg.isNotBlank()) {
            val errCard = TextView(activity).apply {
                text = "报错详情：${task.errorMsg.ifBlank { "任务执行异常" }}"
                textSize = 12f
                setTextColor(Color.parseColor("#FCA5A5"))
                background = ThemeManager.makeRoundedBg(Color.parseColor("#3B1219"), 8f, Color.parseColor("#EF4444"), 1f, activity)
                setPadding(20, 14, 20, 14)
            }
            inner.addView(errCard, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = 12 })
        }

        addLbl("任务名称（同步重命名文件）：", top = 2)
        val etTitle = EditText(activity).apply {
            setText(task.title)
            setTextColor(pal.textPrimary)
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, activity)
            setPadding(20, 14, 20, 14)
            textSize = 13f
        }
        inner.addView(etTitle)

        addLbl("下载网址 (URL)：")
        val etUrl = EditText(activity).apply {
            setText(task.url)
            setTextColor(pal.textPrimary)
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, activity)
            setPadding(20, 14, 20, 14)
            textSize = 12f
        }
        inner.addView(etUrl)

        if (task.pageUrl.isNotBlank()) {
            addLbl("来源网页：${task.pageUrl}", pal.textMuted)
        }

        addLbl("代理节点设置（留空跟随全局 / 输入 DIRECT 直连 / 或 IP:端口）：")
        val etProxy = EditText(activity).apply {
            setText(task.proxyOverride)
            hint = "例如 DIRECT 或 127.0.0.1:7890"
            setTextColor(pal.textPrimary)
            setHintTextColor(pal.textMuted)
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, activity)
            setPadding(20, 14, 20, 14)
            textSize = 12.5f
        }
        inner.addView(etProxy)

        addLbl("目标转换格式：")
        val spFmt = Spinner(activity).apply {
            adapter = ThemeManager.makeThemedSpinnerAdapter(activity, FORMAT_OPTIONS.map { it.second }, pal)
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, activity)
            val idx = FORMAT_OPTIONS.indexOfFirst { it.first == task.targetFormat.ifBlank { "auto" } }.coerceAtLeast(0)
            setSelection(idx)
        }
        inner.addView(spFmt)

        addLbl("令牌刷新开关（全局当前：${if (AppConfig.autoTokenRefresh) "开启" else "关闭"}）：")
        val tokOpts = listOf("跟随全局设置", "强制开启此任务令牌刷新", "关闭此任务令牌刷新")
        val spTok = Spinner(activity).apply {
            adapter = ThemeManager.makeThemedSpinnerAdapter(activity, tokOpts, pal)
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, activity)
            setSelection(when (task.tokenRefreshEnabled) {
                true -> 1
                false -> 2
                null -> 0
            })
        }
        inner.addView(spTok)

        addLbl("视频去广告开关（全局当前：${if (AppConfig.autoFilterM3u8Ads) "开启" else "关闭"}）：")
        val adsOpts = listOf("跟随全局设置", "开启此任务自动删广告片段", "关闭此任务删广告 (保留全部)")
        val spAds = Spinner(activity).apply {
            adapter = ThemeManager.makeThemedSpinnerAdapter(activity, adsOpts, pal)
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, activity)
            setSelection(when (task.autoFilterAds) {
                true -> 1
                false -> 2
                null -> 0
            })
        }
        inner.addView(spAds)

        val cbKeepSource = CheckBox(activity).apply {
            text = "对已完成文件改格式或删广告重新导出时，保留原源文件"
            isChecked = true
            visibility = if (task.status == TaskStatus.COMPLETED) View.VISIBLE else View.GONE
            setTextColor(pal.textPrimary)
        }
        ThemeManager.styleCheckBox(cbKeepSource)
        inner.addView(cbKeepSource, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = 8 })

        val origExcluded = task.excludedSegments.toList()
        val origAds = task.autoFilterAds
        val origOutExt = if (task.outputPath.isNotBlank()) File(task.outputPath).extension.lowercase() else ""

        // 分片进度与未下载分片详情
        val isM3u8 = task.mediaType == "m3u8" || task.url.contains(".m3u8", true)
        var curExcluded = task.excludedSegments
        var curKeepAll = task.keepAllSegments

        val tvSegInfo = TextView(activity).apply {
            textSize = 12f
            setTextColor(pal.textPrimary)
            background = ThemeManager.makeRoundedBg(pal.bgCard, 8f, pal.border, 1f, activity)
            setPadding(20, 14, 20, 14)
        }
        fun refreshSegText() {
            if (!isM3u8) {
                tvSegInfo.text = "当前进度: ${task.progress}% · 状态: ${task.status.name}" +
                    if (task.outputPath.isNotBlank()) "\n输出: ${task.outputPath}" else ""
                return
            }
            val folder = if (task.cacheFolderPath.isNotBlank() && File(task.cacheFolderPath).exists()) {
                File(task.cacheFolderPath)
            } else {
                SegmentCacheHelper.resolveVideoSegmentFolder(activity, task.url, task.baseTitle.ifBlank { task.title }, task.targetFolder)
            }
            val info = SegmentCacheHelper.inspectFolderGaps(folder)
            val missTxt = info.missingRanges.ifBlank { task.missingSegmentsSummary }.ifBlank { "无明显缺片" }
            val exclTxt = if (curExcluded.isNotEmpty()) "\n已剔除广告/片段: ${curExcluded.size} 片" else ""
            tvSegInfo.text = "分片进度: 已下载 ${info.presentCount}/${if (info.totalSegments > 0) info.totalSegments else "?"} 片\n" +
                "未下载分片: $missTxt$exclTxt\n" +
                "缓存目录: ${folder.name}"
        }
        refreshSegText()
        inner.addView(tvSegInfo, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = 16 })

        if (isM3u8) {
            val segBtns = LinearLayout(activity).apply {
                orientation = LinearLayout.HORIZONTAL
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = 12 }
            }
            segBtns.addView(Button(activity).apply {
                text = "删减广告片段"
                ThemeManager.styleCompactButton(this, pal.bgInput, pal.accent, pal.border, 8f, 12f, 10f, 8f, 36f)
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = 8 }
                setOnClickListener {
                    showM3u8SegmentAdEditorDialog(
                        activity = activity,
                        scope = scope,
                        m3u8Url = etUrl.text.toString().trim().ifBlank { task.url },
                        headers = task.headers,
                        initialExcluded = curExcluded,
                        initialKeepAll = curKeepAll
                    ) { newExcl, keepAll ->
                        curExcluded = newExcl
                        curKeepAll = keepAll
                        refreshSegText()
                    }
                }
            })
            segBtns.addView(Button(activity).apply {
                text = "一键补齐分片"
                ThemeManager.styleCompactButton(this, pal.accent, ThemeManager.contrastOn(pal.accent), pal.accent, 8f, 12f, 10f, 8f, 36f)
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                setOnClickListener {
                    val fmtKey = FORMAT_OPTIONS.getOrNull(spFmt.selectedItemPosition)?.first ?: "auto"
                    val tokVal = when (spTok.selectedItemPosition) { 1 -> true; 2 -> false; else -> null }
                    val adsVal = when (spAds.selectedItemPosition) { 1 -> true; 2 -> false; else -> null }
                    TaskManager.updateTaskDetails(
                        activity, task.id,
                        etTitle.text.toString(), etUrl.text.toString(),
                        etProxy.text.toString(), if (fmtKey == "auto") "" else fmtKey,
                        tokVal, curExcluded, curKeepAll, adsVal
                    )
                    TaskManager.completeMissingSegments(activity, task.id)
                    Toast.makeText(activity, "已启动补齐缺失分片并合并", Toast.LENGTH_SHORT).show()
                    onUpdated()
                }
            })
            inner.addView(segBtns)
        }

        inner.addView(Button(activity).apply {
            text = "爬取现有弹幕 / 合并到此视频"
            ThemeManager.styleCompactButton(this, pal.bgInput, pal.accent, pal.border, 8f, 12f, 12f, 9f, 38f)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = 10 }
            setOnClickListener {
                val it = Intent(activity, ToolboxActivity::class.java).apply {
                    putExtra("initial_tab", 3)
                    putExtra("preset_danmaku_source", task.pageUrl.ifBlank { task.url })
                    if (task.outputPath.isNotBlank() && File(task.outputPath).isFile) {
                        putExtra("preset_video_path", task.outputPath)
                    }
                }
                activity.startActivity(it)
            }
        })

        inner.addView(Button(activity).apply {
            text = "记录为该网站下载偏好 (正确名称 + 视频位置)"
            ThemeManager.styleCompactButton(this, pal.bgInput, pal.accent, pal.border, 8f, 12f, 12f, 9f, 38f)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = 10 }
            setOnClickListener {
                showSiteConfigAndPrefsDialog(
                    activity,
                    initialPageUrl = task.pageUrl.ifBlank { task.url },
                    initialTitle = etTitle.text.toString().trim(),
                    initialVideoUrl = etUrl.text.toString().trim()
                )
            }
        })

        ThemeManager.dialogBuilder(activity)
            .setTitle("任务详情与编辑")
            .setView(sv)
            .setPositiveButton("保存修改") { _, _ ->
                val fmtKey = FORMAT_OPTIONS.getOrNull(spFmt.selectedItemPosition)?.first ?: "auto"
                val newFmt = if (fmtKey == "auto") "" else fmtKey
                val tokVal = when (spTok.selectedItemPosition) { 1 -> true; 2 -> false; else -> null }
                val adsVal = when (spAds.selectedItemPosition) { 1 -> true; 2 -> false; else -> null }
                TaskManager.updateTaskDetails(
                    activity, task.id,
                    etTitle.text.toString(), etUrl.text.toString(),
                    etProxy.text.toString(), newFmt,
                    tokVal, curExcluded, curKeepAll, adsVal
                )
                val fmtChanged = newFmt.isNotBlank() && newFmt != "original" && origOutExt.isNotBlank() && newFmt != origOutExt
                val exclChanged = (curExcluded != origExcluded) || (adsVal != origAds)
                if (task.status == TaskStatus.COMPLETED && (fmtChanged || exclChanged)) {
                    val keepSrc = cbKeepSource.isChecked
                    Toast.makeText(activity, "正在按新设置重新导出文件，请稍候...", Toast.LENGTH_SHORT).show()
                    scope.launch(Dispatchers.IO) {
                        val (statusCode, msg) = TaskManager.reexportCompletedTask(activity, task.id, newFmt, keepSrc, exclChanged)
                        withContext(Dispatchers.Main) {
                            when (statusCode) {
                                "exported" -> Toast.makeText(activity, "已导出新文件: $msg（${if (keepSrc) "已保留原文件" else "已删除源文件"}）", Toast.LENGTH_LONG).show()
                                "redownload" -> Toast.makeText(activity, msg, Toast.LENGTH_LONG).show()
                                else -> Toast.makeText(activity, "重导出提示: $msg", Toast.LENGTH_SHORT).show()
                            }
                            onUpdated()
                        }
                    }
                } else {
                    onUpdated()
                    Toast.makeText(activity, "任务详情修改已保存", Toast.LENGTH_SHORT).show()
                }
            }
            .setNegativeButton("关闭", null)
            .show()
    }

    /**
     * M3U8 广告片段识别与手动删除 / 保留全部弹窗
     */
    fun showM3u8SegmentAdEditorDialog(
        activity: Activity,
        scope: CoroutineScope,
        m3u8Url: String,
        headers: Map<String, String>,
        initialExcluded: List<Int> = emptyList(),
        initialKeepAll: Boolean = false,
        onApplied: (excluded: List<Int>, keepAll: Boolean) -> Unit
    ) {
        val pal = ThemeManager.current()
        val box = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(32, 20, 32, 16)
        }
        val tvStatus = TextView(activity).apply {
            text = "正在扫描 M3U8 清单与疑似插播广告片段..."
            textSize = 12.5f
            setTextColor(pal.accent)
            setPadding(0, 0, 0, 12)
        }
        box.addView(tvStatus)

        val sv = ScrollView(activity)
        val listLayout = LinearLayout(activity).apply { orientation = LinearLayout.VERTICAL }
        sv.addView(listLayout)
        box.addView(sv, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 760))

        data class SegRowItem(
            val idx1: Int,
            val label: String,
            val url: String,
            val dur: Double,
            val keyUrl: String,
            val ivHex: String,
            val mapUrl: String,
            val isAd: Boolean,
            var checked: Boolean
        )
        val segRows = mutableListOf<SegRowItem>()

        fun renderRows() {
            listLayout.removeAllViews()
            for (r in segRows) {
                val itemRow = LinearLayout(activity).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                    setPadding(0, 4, 0, 4)
                }
                val cb = CheckBox(activity).apply {
                    text = r.label
                    textSize = 11.5f
                    isChecked = r.checked
                    setTextColor(if (r.isAd) Color.parseColor("#F59E0B") else pal.textPrimary)
                    layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = 6 }
                    setOnCheckedChangeListener { _, c -> r.checked = c }
                }
                ThemeManager.styleCheckBox(cb)
                val btnPlaySeg = Button(activity).apply {
                    text = "试看"
                    ThemeManager.styleCompactButton(this, pal.bgInput, pal.accent, pal.border, 6f, 11f, 10f, 6f, 32f)
                    layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                    setOnClickListener {
                        val playUrl = LocalStreamProxy.buildSingleSegmentM3u8Url(
                            segUrl = r.url,
                            durSec = r.dur,
                            keyUrl = r.keyUrl,
                            ivHex = r.ivHex,
                            mapUrl = r.mapUrl,
                            headers = headers
                        )
                        activity.startActivity(
                            Intent(activity, PlayerActivity::class.java)
                                .putExtra("play_url", playUrl)
                                .putExtra("title", "分片 #${r.idx1} 试看 (${if (r.isAd) "疑似广告" else "正片"})")
                        )
                    }
                }
                itemRow.addView(cb)
                itemRow.addView(btnPlaySeg)
                listLayout.addView(itemRow)
            }
        }

        val btnBar = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            setPadding(0, 12, 0, 0)
        }
        btnBar.addView(Button(activity).apply {
            text = "全选"
            ThemeManager.styleCompactButton(this, pal.bgInput, pal.textPrimary, pal.border, 8f, 11.5f, 8f, 8f, 36f)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 0.75f).apply { marginEnd = 6 }
            setOnClickListener {
                segRows.forEach { it.checked = true }
                renderRows()
            }
        })
        btnBar.addView(Button(activity).apply {
            text = "全选疑似广告"
            ThemeManager.styleCompactButton(this, pal.bgInput, Color.parseColor("#F59E0B"), pal.border, 8f, 11.5f, 8f, 8f, 36f)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.15f).apply { marginEnd = 6 }
            setOnClickListener {
                segRows.forEach { if (it.isAd) it.checked = true }
                renderRows()
            }
        })
        btnBar.addView(Button(activity).apply {
            text = "全不选"
            ThemeManager.styleCompactButton(this, pal.bgInput, pal.textSecondary, pal.border, 8f, 11.5f, 8f, 8f, 36f)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 0.85f)
            setOnClickListener {
                segRows.forEach { it.checked = false }
                renderRows()
            }
        })
        box.addView(btnBar)

        val dlg = ThemeManager.dialogBuilder(activity)
            .setTitle("M3U8 片段与广告删减")
            .setView(box)
            .setPositiveButton("删除已勾选片段") { _, _ ->
                val sel = segRows.filter { it.checked }.map { it.idx1 }
                onApplied(sel, sel.isEmpty())
            }
            .setNeutralButton("保留全部(不操作)") { _, _ ->
                onApplied(emptyList(), true)
            }
            .setNegativeButton("取消", null)
            .create()
        dlg.show()

        scope.launch(Dispatchers.IO) {
            try {
                fun fetchStr(u: String): String {
                    val rb = Request.Builder().url(u)
                        .header("User-Agent", headers["User-Agent"] ?: AppConfig.getUserAgentString())
                    headers.forEach { (k, v) -> if (v.isNotBlank() && !k.equals("User-Agent", true)) rb.header(k, v) }
                    HttpClientProvider.getClient().newCall(rb.build()).execute().use { resp ->
                        return if (resp.isSuccessful) resp.body?.string().orEmpty() else ""
                    }
                }
                var curUrl = m3u8Url
                var text = fetchStr(curUrl)
                if (text.contains("#EXT-X-STREAM-INF")) {
                    val lines = text.lines()
                    var bestU = ""
                    var bestBw = -1L
                    for (i in lines.indices) {
                        val l = lines[i].trim()
                        if (l.startsWith("#EXT-X-STREAM-INF") && i + 1 < lines.size) {
                            val bw = Regex("BANDWIDTH=(\\d+)").find(l)?.groupValues?.get(1)?.toLongOrNull() ?: 0L
                            val nx = lines[i + 1].trim()
                            if (nx.isNotEmpty() && !nx.startsWith("#") && bw >= bestBw) {
                                bestBw = bw
                                bestU = URL(URL(curUrl), nx).toString()
                            }
                        }
                    }
                    if (bestU.isNotEmpty()) {
                        curUrl = bestU
                        text = fetchStr(curUrl)
                    }
                }
                // 解析分片并按不连续组+路径前缀+密钥识别疑似广告
                var curKey = ""
                var curIv = ""
                var curMap = ""
                var curDur = 0.0
                var curGrp = 0
                data class RawSeg(val idx1: Int, val url: String, val key: String, val iv: String, val mapUrl: String, val grp: Int, val dur: Double, val prefix: String, val fname: String)
                val raws = mutableListOf<RawSeg>()
                val sigDur = HashMap<String, Double>()
                val fnameGrps = HashMap<String, HashSet<Int>>()
                val grpDur = HashMap<Int, Double>()
                for (ln in text.lines()) {
                    val t = ln.trim()
                    if (t.isEmpty()) continue
                    when {
                        t.startsWith("#EXT-X-DISCONTINUITY") -> if (raws.isNotEmpty()) curGrp++
                        t.startsWith("#EXTINF:") -> curDur = t.removePrefix("#EXTINF:").substringBefore(",").trim().toDoubleOrNull() ?: 0.0
                        t.startsWith("#EXT-X-MAP") -> {
                            val mu = Regex("URI=\"([^\"]+)\"").find(t)?.groupValues?.get(1).orEmpty()
                            if (mu.isNotEmpty()) curMap = URL(URL(curUrl), mu).toString()
                        }
                        t.startsWith("#EXT-X-KEY") -> {
                            val ku = Regex("URI=\"([^\"]+)\"").find(t)?.groupValues?.get(1).orEmpty()
                            curKey = if (ku.isNotEmpty()) URL(URL(curUrl), ku).toString() else ""
                            curIv = Regex("IV=([^,\\s]+)").find(t)?.groupValues?.get(1).orEmpty()
                        }
                        !t.startsWith("#") -> {
                            val abs = URL(URL(curUrl), t).toString()
                            val pu = try { URL(abs) } catch (_: Exception) { null }
                            val parts = pu?.path?.split("/")?.filter { it.isNotEmpty() } ?: emptyList()
                            val pre = if (parts.size > 1) parts.dropLast(1).take(3).joinToString("/") else ""
                            val fn = parts.lastOrNull() ?: abs.takeLast(18)
                            val idx1 = raws.size + 1
                            raws.add(RawSeg(idx1, abs, curKey, curIv, curMap, curGrp, curDur, pre, fn))
                            val sig = "${pu?.host}|$pre|$curKey"
                            sigDur[sig] = (sigDur[sig] ?: 0.0) + maxOf(curDur, 1.0)
                            grpDur[curGrp] = (grpDur[curGrp] ?: 0.0) + curDur
                            fnameGrps.getOrPut(fn) { HashSet() }.add(curGrp)
                            curDur = 0.0
                        }
                    }
                }
                val mainSig = sigDur.maxByOrNull { it.value }?.key ?: ""
                val totDur = sigDur.values.sum()
                var adCnt = 0
                val built = raws.map { r ->
                    val pu = try { URL(r.url) } catch (_: Exception) { null }
                    val sig = "${pu?.host}|${r.prefix}|${r.key}"
                    val repeated = (fnameGrps[r.fname]?.size ?: 0) >= 2
                    val gDur = grpDur[r.grp] ?: 0.0
                    val isAd = raws.size >= 3 && grpDur.size > 1 && sig != mainSig &&
                        (repeated || (totDur > 45.0 && gDur < totDur * 0.28 && gDur <= 45.0))
                    if (isAd) adCnt++
                    val preChecked = if (initialExcluded.isNotEmpty()) r.idx1 in initialExcluded else (!initialKeepAll && isAd)
                    val tag = if (isAd) "[疑似广告]" else "[正片]"
                    SegRowItem(r.idx1, "#${r.idx1} $tag (${String.format("%.1fs", r.dur)}) ${r.prefix}/${r.fname}", r.url, r.dur, r.key, r.iv, r.mapUrl, isAd, preChecked)
                }
                withContext(Dispatchers.Main) {
                    segRows.clear()
                    segRows.addAll(built)
                    tvStatus.text = "共 ${built.size} 个片段 · 自动识别 $adCnt 个疑似广告片段（勾选表示删除）"
                    renderRows()
                }
            } catch (e: Exception) {
                withContext(Dispatchers.Main) {
                    tvStatus.text = "解析片段列表失败: ${e.message}"
                }
            }
        }
    }

    /**
     * 网站默认配置与偏好记忆统一管理器（同域名折叠展示、支持编辑既有偏好、含删广告/令牌开关与排除偏好）
     */
    fun showSiteConfigAndPrefsDialog(
        activity: Activity,
        initialPageUrl: String = "",
        initialTitle: String = "",
        initialVideoUrl: String = "",
        initialHtml: String = ""
    ) {
        val pal = ThemeManager.current()
        val sv = ScrollView(activity)
        val root = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(30, 20, 30, 20)
        }
        sv.addView(root)

        var editingPrefId = ""
        val expandedDomains = HashSet<String>().apply {
            val initDom = AppConfig.extractSiteDomain(initialPageUrl)
            if (initDom.isNotEmpty()) add(initDom)
        }

        val tvEditBanner = TextView(activity).apply {
            text = "新增或修改网站规则与偏好（按相同域名统一折叠归类）"
            textSize = 13f
            setTypeface(null, android.graphics.Typeface.BOLD)
            setTextColor(pal.accent)
            setPadding(0, 0, 0, 8)
        }
        root.addView(tvEditBanner)

        val etPage = EditText(activity).apply {
            setText(initialPageUrl)
            hint = "网站域名或参考网页 (如 https://example.com/video/123)"
            setTextColor(pal.textPrimary)
            setHintTextColor(pal.textMuted)
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, activity)
            setPadding(18, 12, 18, 12)
            textSize = 12f
        }
        root.addView(etPage, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = 8 })

        val dlTypes = listOf("auto" to "下载类型：自动识别", "m3u8" to "下载类型：优先 M3U8", "video" to "下载类型：优先 MP4/视频", "audio" to "下载类型：优先音频", "image" to "下载类型：图片/图集", "file" to "下载类型：常规文件")
        val spDlType = Spinner(activity).apply {
            adapter = ThemeManager.makeThemedSpinnerAdapter(activity, dlTypes.map { it.second }, pal)
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, activity)
        }
        root.addView(spDlType, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = 8 })

        val spCfgFmt = Spinner(activity).apply {
            adapter = ThemeManager.makeThemedSpinnerAdapter(activity, FORMAT_OPTIONS.map { "目标格式：${it.second}" }, pal)
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, activity)
        }
        root.addView(spCfgFmt, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = 8 })

        val swOptRow = LinearLayout(activity).apply { orientation = LinearLayout.HORIZONTAL }
        val spSiteAds = Spinner(activity).apply {
            adapter = ThemeManager.makeThemedSpinnerAdapter(activity, listOf("去广告: 开启", "去广告: 关闭"), pal)
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, activity)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = 6 }
        }
        val spSiteTok = Spinner(activity).apply {
            adapter = ThemeManager.makeThemedSpinnerAdapter(activity, listOf("令牌: 跟随全局", "令牌: 开启", "令牌: 关闭"), pal)
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, activity)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        }
        swOptRow.addView(spSiteAds)
        swOptRow.addView(spSiteTok)
        root.addView(swOptRow, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = 8 })

        val etSiteProxy = EditText(activity).apply {
            hint = "站点代理 (留空跟随全局 / DIRECT 直连)"
            setTextColor(pal.textPrimary)
            setHintTextColor(pal.textMuted)
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, activity)
            setPadding(18, 12, 18, 12)
            textSize = 12f
        }
        root.addView(etSiteProxy, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = 8 })

        val prefModes = listOf("prefer" to "偏好动作：优先抓取保留该位置视频与名称", "exclude" to "偏好动作：排除屏蔽 (过滤匹配的资源/广告/关键词)")
        val spPrefMode = Spinner(activity).apply {
            adapter = ThemeManager.makeThemedSpinnerAdapter(activity, prefModes.map { it.second }, pal)
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, activity)
        }
        root.addView(spPrefMode, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = 8 })

        val etPrefTitle = EditText(activity).apply {
            setText(initialTitle)
            hint = "正片正确名称，或需要排除的资源关键词"
            setTextColor(pal.textPrimary)
            setHintTextColor(pal.textMuted)
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, activity)
            setPadding(18, 12, 18, 12)
            textSize = 12f
        }
        val etPrefVideo = EditText(activity).apply {
            setText(initialVideoUrl)
            hint = "视频流地址或路径 (如 https://cdn.example.com/media/...)"
            setTextColor(pal.textPrimary)
            setHintTextColor(pal.textMuted)
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, activity)
            setPadding(18, 12, 18, 12)
            textSize = 12f
        }
        val etPrefTLoc = EditText(activity).apply {
            hint = "标题网页位置 (可选，留空自动探测，如 id:title_box>h1)"
            setTextColor(pal.textPrimary)
            setHintTextColor(pal.textMuted)
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, activity)
            setPadding(18, 12, 18, 12)
            textSize = 11.5f
        }
        val etPrefVLoc = EditText(activity).apply {
            hint = "视频网页位置 (可选，如 tag:video_source 或 path:/media/)"
            setTextColor(pal.textPrimary)
            setHintTextColor(pal.textMuted)
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, activity)
            setPadding(18, 12, 18, 12)
            textSize = 11.5f
        }
        val etPriority = EditText(activity).apply {
            hint = "偏好优先级 (默认 0，数字越大越优先；相同则按最近时间)"
            inputType = android.text.InputType.TYPE_CLASS_NUMBER
            setTextColor(pal.textPrimary)
            setHintTextColor(pal.textMuted)
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, activity)
            setPadding(18, 12, 18, 12)
            textSize = 11.5f
        }
        root.addView(etPrefTitle, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = 8 })
        root.addView(etPrefVideo, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = 8 })
        root.addView(etPrefTLoc, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = 8 })
        root.addView(etPrefVLoc, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = 8 })
        root.addView(etPriority, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = 10 })

        val actBtns = LinearLayout(activity).apply { orientation = LinearLayout.HORIZONTAL }
        val btnSaveCfg = Button(activity).apply {
            text = "保存网站规则(唯一)"
            ThemeManager.styleCompactButton(this, pal.bgInput, pal.textPrimary, pal.border, 8f, 11.5f, 10f, 9f, 38f)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = 6 }
        }
        val btnSavePref = Button(activity).apply {
            text = "添加视频偏好(可多条)"
            ThemeManager.styleCompactButton(this, pal.accent, ThemeManager.contrastOn(pal.accent), pal.accent, 8f, 12f, 10f, 9f, 38f)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.2f)
        }
        actBtns.addView(btnSaveCfg)
        actBtns.addView(btnSavePref)
        root.addView(actBtns)

        val btnCancelEdit = Button(activity).apply {
            text = "取消编辑（切换回新增模式）"
            visibility = View.GONE
            ThemeManager.styleCompactButton(this, pal.bgInput, pal.textSecondary, pal.border, 8f, 11.5f, 10f, 7f, 34f)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = 6 }
        }
        root.addView(btnCancelEdit)

        fun clearEditState() {
            editingPrefId = ""
            btnSavePref.text = "添加视频偏好(可多条)"
            btnCancelEdit.visibility = View.GONE
            etPriority.setText("")
            tvEditBanner.text = "新增或修改网站规则与偏好（同一域名文件夹下：规则唯一 · 偏好可多条）"
        }
        btnCancelEdit.setOnClickListener { clearEditState() }

        val listSaved = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(0, 14, 0, 0)
        }
        fun refreshSavedList() {
            listSaved.removeAllViews()
            val prefs = AppConfig.getSitePreferences()
            val cfgs = AppConfig.getAllSiteConfigs()
            val domains = cfgs.map { it.domain }.toMutableList()
            prefs.forEach { p -> if (p.domain.isNotBlank() && !domains.contains(p.domain)) domains.add(p.domain) }

            if (domains.isEmpty()) {
                listSaved.addView(TextView(activity).apply {
                    text = "暂无已保存的域名规则或偏好记录"
                    textSize = 12f
                    setTextColor(pal.textMuted)
                    setPadding(0, 12, 0, 8)
                })
                return
            }

            listSaved.addView(TextView(activity).apply {
                text = "已保存站点（点击域名卡片折叠/展开旗下偏好 · 点击偏好可修改）："
                textSize = 11.5f
                setTextColor(pal.textSecondary)
                setPadding(0, 6, 0, 8)
            })

            domains.forEach { dom ->
                val cfg = cfgs.find { it.domain.equals(dom, true) }
                val domPrefs = prefs.filter { it.domain.equals(dom, true) }
                val isExp = dom in expandedDomains

                val card = LinearLayout(activity).apply {
                    orientation = LinearLayout.VERTICAL
                    background = ThemeManager.makeRoundedBg(pal.bgCard, 10f, pal.border, 1f, activity)
                    setPadding(18, 12, 18, 12)
                    layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = 10 }
                }

                val hdrRow = LinearLayout(activity).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                }
                val adsStr = if (cfg?.autoFilterAds != false) "删广告:开" else "删广告:关"
                val tokStr = when (cfg?.tokenRefresh) { true -> "令牌:开"; false -> "令牌:关"; null -> "令牌:全局" }
                val tvDom = TextView(activity).apply {
                    text = "${if (isExp) "▼" else "▶"} $dom · 规则:${if (cfg != null) "已配" else "默认"} · 偏好:${domPrefs.size}条\n格式:${cfg?.targetFormat ?: "auto"} · $adsStr · $tokStr"
                    textSize = 12f
                    setTypeface(null, android.graphics.Typeface.BOLD)
                    setTextColor(pal.textPrimary)
                    layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                    setOnClickListener {
                        if (isExp) expandedDomains.remove(dom) else expandedDomains.add(dom)
                        etPage.setText(dom)
                        if (cfg != null) {
                            spDlType.setSelection(dlTypes.indexOfFirst { it.first == cfg.downloadType }.coerceAtLeast(0))
                            spCfgFmt.setSelection(FORMAT_OPTIONS.indexOfFirst { it.first == cfg.targetFormat }.coerceAtLeast(0))
                            spSiteAds.setSelection(if (cfg.autoFilterAds) 0 else 1)
                            spSiteTok.setSelection(when (cfg.tokenRefresh) { true -> 1; false -> 2; null -> 0 })
                            etSiteProxy.setText(cfg.proxy)
                        }
                        refreshSavedList()
                    }
                }
                hdrRow.addView(tvDom)
                hdrRow.addView(TextView(activity).apply {
                    text = "删整站"
                    textSize = 11f
                    setTextColor(Color.parseColor("#F87171"))
                    setPadding(12, 8, 6, 8)
                    setOnClickListener {
                        AppConfig.deleteSiteConfig(dom)
                        domPrefs.forEach { AppConfig.deleteSitePreference(it.id) }
                        clearEditState()
                        refreshSavedList()
                    }
                })
                card.addView(hdrRow)

                if (isExp) {
                    val subBox = LinearLayout(activity).apply {
                        orientation = LinearLayout.VERTICAL
                        setPadding(14, 8, 0, 0)
                    }
                    // 分离区 1：网站规则（每域名唯一）
                    val ruleRow = LinearLayout(activity).apply {
                        orientation = LinearLayout.HORIZONTAL
                        gravity = Gravity.CENTER_VERTICAL
                        background = ThemeManager.makeRoundedBg(pal.bgInput, 7f, pal.border, 1f, activity)
                        setPadding(12, 8, 12, 8)
                        layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = 4 }
                    }
                    if (cfg != null) {
                        val pxStr = cfg.proxy.ifBlank { "全局" }
                        ruleRow.addView(TextView(activity).apply {
                            text = "[网站规则 · 唯一] 类型:${cfg.downloadType} · 格式:${cfg.targetFormat} · $adsStr · $tokStr · 代理:$pxStr"
                            textSize = 11.2f
                            setTextColor(pal.accent)
                            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                        })
                        ruleRow.addView(TextView(activity).apply {
                            text = "载入"
                            textSize = 11f
                            setTextColor(pal.accent)
                            setPadding(10, 6, 10, 6)
                            setOnClickListener {
                                etPage.setText(dom)
                                spDlType.setSelection(dlTypes.indexOfFirst { it.first == cfg.downloadType }.coerceAtLeast(0))
                                spCfgFmt.setSelection(FORMAT_OPTIONS.indexOfFirst { it.first == cfg.targetFormat }.coerceAtLeast(0))
                                spSiteAds.setSelection(if (cfg.autoFilterAds) 0 else 1)
                                spSiteTok.setSelection(when (cfg.tokenRefresh) { true -> 1; false -> 2; null -> 0 })
                                etSiteProxy.setText(cfg.proxy)
                            }
                        })
                        ruleRow.addView(TextView(activity).apply {
                            text = "删规则"
                            textSize = 11f
                            setTextColor(Color.parseColor("#F87171"))
                            setPadding(8, 6, 4, 6)
                            setOnClickListener {
                                AppConfig.deleteSiteConfig(dom)
                                refreshSavedList()
                            }
                        })
                    } else {
                        ruleRow.addView(TextView(activity).apply {
                            text = "[网站规则 · 唯一] 未设置（可在上方选择类型/格式后点“保存网站规则”）"
                            textSize = 11f
                            setTextColor(pal.textMuted)
                            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                        })
                    }
                    subBox.addView(ruleRow)

                    // 分离区 2：视频偏好（同一域名可添加多条，按优先级/时间排序）
                    if (domPrefs.isNotEmpty()) {
                        subBox.addView(TextView(activity).apply {
                            text = "视频偏好列表（${domPrefs.size} 条 · 优先级降序/时间降序）："
                            textSize = 11f
                            setTextColor(pal.textSecondary)
                            setPadding(2, 10, 0, 2)
                        })
                    }
                    domPrefs.forEach { p ->
                        val pRow = LinearLayout(activity).apply {
                            orientation = LinearLayout.HORIZONTAL
                            gravity = Gravity.CENTER_VERTICAL
                            background = ThemeManager.makeRoundedBg(pal.bgPanel, 7f, pal.border, 1f, activity)
                            setPadding(12, 8, 12, 8)
                            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = 6 }
                        }
                        val isExcl = p.prefMode == "exclude"
                        val tag = if (isExcl) "[排除|P${p.priority}]" else "[偏好|P${p.priority}]"
                        val locInfo = buildString {
                            if (p.titleLocator.isNotBlank()) append("标:${p.titleLocator} ")
                            if (p.videoLocator.isNotBlank()) append("流:${p.videoLocator}")
                            if (isEmpty()) append("${p.videoHost}${p.videoPathPrefix}")
                        }.trim()
                        pRow.addView(TextView(activity).apply {
                            text = "$tag ${p.title.ifBlank { p.videoUrl }}\n特征: ${locInfo.ifBlank { "--" }}"
                            textSize = 11.5f
                            setTextColor(if (isExcl) Color.parseColor("#FCA5A5") else pal.textPrimary)
                            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                        })
                        if (!isExcl) {
                            pRow.addView(TextView(activity).apply {
                                text = "置顶"
                                textSize = 11f
                                setTextColor(Color.parseColor("#FBBF24"))
                                setPadding(8, 6, 8, 6)
                                setOnClickListener {
                                    val topPrio = (domPrefs.maxOfOrNull { it.priority } ?: 0) + 10
                                    AppConfig.setSitePreferencePriority(p.id, topPrio)
                                    refreshSavedList()
                                    Toast.makeText(activity, "已将偏好提升为最高优先级 P$topPrio", Toast.LENGTH_SHORT).show()
                                }
                            })
                        }
                        pRow.addView(TextView(activity).apply {
                            text = "修改"
                            textSize = 11f
                            setTextColor(pal.accent)
                            setPadding(8, 6, 8, 6)
                            setOnClickListener {
                                editingPrefId = p.id
                                etPage.setText(p.pageUrl.ifBlank { p.domain })
                                etPrefTitle.setText(p.title)
                                etPrefVideo.setText(p.videoUrl)
                                etPrefTLoc.setText(p.titleLocator)
                                etPrefVLoc.setText(p.videoLocator)
                                etPriority.setText(p.priority.toString())
                                spPrefMode.setSelection(if (p.prefMode == "exclude") 1 else 0)
                                spCfgFmt.setSelection(FORMAT_OPTIONS.indexOfFirst { it.first == p.targetFormat }.coerceAtLeast(0))
                                if (p.autoFilterAds != null) spSiteAds.setSelection(if (p.autoFilterAds) 0 else 1)
                                if (p.tokenRefresh != null) spSiteTok.setSelection(if (p.tokenRefresh) 1 else 2)
                                tvEditBanner.text = "正在修改 [${p.domain}] 已有偏好"
                                btnSavePref.text = "更新此偏好"
                                btnCancelEdit.visibility = View.VISIBLE
                            }
                        })
                        pRow.addView(TextView(activity).apply {
                            text = "删除"
                            textSize = 11f
                            setTextColor(Color.parseColor("#F87171"))
                            setPadding(8, 6, 4, 6)
                            setOnClickListener {
                                AppConfig.deleteSitePreference(p.id)
                                if (editingPrefId == p.id) clearEditState()
                                refreshSavedList()
                            }
                        })
                        subBox.addView(pRow)
                    }
                    card.addView(subBox)
                }
                listSaved.addView(card)
            }
        }

        btnSaveCfg.setOnClickListener {
            val dom = AppConfig.extractSiteDomain(etPage.text.toString())
            if (dom.isEmpty()) {
                Toast.makeText(activity, "请输入有效域名或网页地址", Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            val dt = dlTypes.getOrNull(spDlType.selectedItemPosition)?.first ?: "auto"
            val tf = FORMAT_OPTIONS.getOrNull(spCfgFmt.selectedItemPosition)?.first ?: "auto"
            val adsOn = spSiteAds.selectedItemPosition == 0
            val tokVal = when (spSiteTok.selectedItemPosition) { 1 -> true; 2 -> false; else -> null }
            AppConfig.saveSiteConfig(AppConfig.SiteConfig(dom, dt, tf, etSiteProxy.text.toString().trim(), adsOn, tokVal))
            expandedDomains.add(dom)
            refreshSavedList()
            Toast.makeText(activity, "已保存 $dom 默认配置", Toast.LENGTH_SHORT).show()
        }

        btnSavePref.setOnClickListener {
            val pu = etPage.text.toString().trim()
            val dom = AppConfig.extractSiteDomain(pu)
            val tt = etPrefTitle.text.toString().trim()
            val vu = etPrefVideo.text.toString().trim()
            val tl = etPrefTLoc.text.toString().trim()
            val vl = etPrefVLoc.text.toString().trim()
            val pMode = prefModes.getOrNull(spPrefMode.selectedItemPosition)?.first ?: "prefer"
            if (dom.isEmpty() || (tt.isEmpty() && vu.isEmpty() && tl.isEmpty() && vl.isEmpty())) {
                Toast.makeText(activity, "请填写网站域名/地址，以及名称、视频地址或网页位置之一", Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            val dt = dlTypes.getOrNull(spDlType.selectedItemPosition)?.first ?: "auto"
            val tf = FORMAT_OPTIONS.getOrNull(spCfgFmt.selectedItemPosition)?.first ?: "auto"
            val adsOn = spSiteAds.selectedItemPosition == 0
            val tokVal = when (spSiteTok.selectedItemPosition) { 1 -> true; 2 -> false; else -> null }
            if (AppConfig.getSiteConfig(dom) == null) {
                AppConfig.saveSiteConfig(AppConfig.SiteConfig(dom, dt, tf, etSiteProxy.text.toString().trim(), adsOn, tokVal))
            }
            val fmtClean = if (tf in setOf("auto", "original")) "" else tf
            val prioVal = etPriority.text.toString().trim().toIntOrNull() ?: 0
            if (pMode == "prefer" && pu.startsWith("http") && (tl.isEmpty() || vl.isEmpty())) {
                CoroutineScope(Dispatchers.IO).launch {
                    val htmlBody = initialHtml.ifBlank {
                        try {
                            val cookieStr = try { android.webkit.CookieManager.getInstance().getCookie(pu) ?: "" } catch (_: Throwable) { "" }
                            val reqB = Request.Builder().url(pu)
                                .header("User-Agent", AppConfig.getUserAgentString())
                            if (cookieStr.isNotBlank()) reqB.header("Cookie", cookieStr)
                            HttpClientProvider.getClient().newCall(reqB.build()).execute().use { resp ->
                                if (resp.isSuccessful) resp.body?.string().orEmpty() else ""
                            }
                        } catch (_: Throwable) { "" }
                    }
                    val saved = AppConfig.recordSitePreference(pu, tt, vu, fmtClean, tl, vl, htmlBody, pMode, adsOn, tokVal, editingPrefId, prioVal)
                    withContext(Dispatchers.Main) {
                        if (saved != null) {
                            if (tl.isEmpty() && saved.titleLocator.isNotEmpty()) etPrefTLoc.setText(saved.titleLocator)
                            if (vl.isEmpty() && saved.videoLocator.isNotEmpty()) etPrefVLoc.setText(saved.videoLocator)
                        }
                        expandedDomains.add(dom)
                        clearEditState()
                        refreshSavedList()
                        Toast.makeText(activity, "已保存 $dom 偏好规则", Toast.LENGTH_SHORT).show()
                    }
                }
            } else {
                AppConfig.recordSitePreference(pu, tt, vu, fmtClean, tl, vl, "", pMode, adsOn, tokVal, editingPrefId, prioVal)
                expandedDomains.add(dom)
                clearEditState()
                refreshSavedList()
                Toast.makeText(activity, "已保存 $dom 偏好规则", Toast.LENGTH_SHORT).show()
            }
        }
        refreshSavedList()
        root.addView(listSaved)

        ThemeManager.dialogBuilder(activity)
            .setTitle("网站规则与偏好统一管理")
            .setView(sv)
            .setPositiveButton("完成", null)
            .show()
    }

    /**
     * 自动周期性弹出的 Star 与好友分享弹窗（不展示周期配置与手动触发入口，排版优化）
     */
    fun showStarShareDialogIfNeeded(activity: Activity, force: Boolean = false) {
        val periodMs = 7L * 86_400_000L
        val now = System.currentTimeMillis()
        val curVer = try {
            activity.packageManager.getPackageInfo(activity.packageName, 0).versionName.orEmpty().trim()
        } catch (_: Exception) {
            ""
        }
        val isNewVersion = curVer.isNotBlank() && AppConfig.starPromptLastVersion != curVer
        if (!force && !isNewVersion && (now - AppConfig.starPromptLastShownMs) < periodMs) return

        fun markShown() {
            AppConfig.starPromptLastShownMs = System.currentTimeMillis()
            if (curVer.isNotBlank()) AppConfig.starPromptLastVersion = curVer
        }

        val pal = ThemeManager.current()
        val repoUrl = "https://github.com/xuewexin/StarStream"
        val shareBody = "推荐一款全平台免费开源音视频嗅探与下载器 StarStream Pro（PC + Android + 浏览器扩展）：" +
            "支持 M3U8 去广告合并、FFmpeg 工具箱格式转换、全站视频解析！项目地址：$repoUrl"

        val box = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(ThemeManager.dp(activity, 20f), ThemeManager.dp(activity, 18f), ThemeManager.dp(activity, 20f), ThemeManager.dp(activity, 10f))
        }
        val card = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            background = ThemeManager.makeRoundedBg(pal.bgCard, 12f, pal.border, 1f, activity)
            setPadding(ThemeManager.dp(activity, 16f), ThemeManager.dp(activity, 14f), ThemeManager.dp(activity, 16f), ThemeManager.dp(activity, 14f))
        }
        val hdr = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        val logoWrap = LinearLayout(activity).apply {
            val sz = ThemeManager.dp(activity, 46f)
            layoutParams = LinearLayout.LayoutParams(sz, sz).apply { marginEnd = ThemeManager.dp(activity, 12f) }
            gravity = Gravity.CENTER
            background = ThemeManager.makeRoundedBg(pal.bgInput, 23f, pal.accent, 1.5f, activity)
            clipToOutline = true
            outlineProvider = object : android.view.ViewOutlineProvider() {
                override fun getOutline(view: View, outline: android.graphics.Outline) {
                    outline.setOval(0, 0, view.width, view.height)
                }
            }
        }
        val starIcon = ImageView(activity).apply {
            setImageResource(R.mipmap.ic_launcher)
            scaleType = ImageView.ScaleType.CENTER_CROP
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
        }
        logoWrap.addView(starIcon)
        val titleCol = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        }
        titleCol.addView(TextView(activity).apply {
            text = "觉得好用？给作者点个 ⭐ Star 吧"
            textSize = 15f
            setTypeface(null, android.graphics.Typeface.BOLD)
            setTextColor(pal.textPrimary)
        })
        titleCol.addView(TextView(activity).apply {
            text = "StarStream Pro · 全开源免费无广告"
            textSize = 11.5f
            setTextColor(pal.accent)
            setPadding(0, 4, 0, 0)
        })
        hdr.addView(logoWrap)
        hdr.addView(titleCol)
        card.addView(hdr)

        card.addView(TextView(activity).apply {
            text = "您的每一颗 Star 都是持续更新适配网站与优化体验的最大动力。如果身边朋友也有需求，欢迎分享给他们！"
            textSize = 12.5f
            setTextColor(pal.textSecondary)
            setLineSpacing(5f, 1.18f)
            setPadding(0, ThemeManager.dp(activity, 10f), 0, ThemeManager.dp(activity, 10f))
        })
        card.addView(TextView(activity).apply {
            text = "项目地址：$repoUrl"
            textSize = 11.5f
            setTextColor(pal.accent)
            background = ThemeManager.makeRoundedBg(pal.bgPanel, 8f, pal.border, 1f, activity)
            setPadding(ThemeManager.dp(activity, 10f), ThemeManager.dp(activity, 8f), ThemeManager.dp(activity, 10f), ThemeManager.dp(activity, 8f))
            setTextIsSelectable(true)
        })
        box.addView(card)

        val dlg = ThemeManager.dialogBuilder(activity)
            .setView(box)
            .setPositiveButton("去点 Star") { _, _ ->
                markShown()
                try {
                    activity.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(repoUrl)))
                } catch (_: Exception) {}
            }
            .setNeutralButton("分享好友") { _, _ ->
                markShown()
                val cm = activity.getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager
                cm?.setPrimaryClip(ClipData.newPlainText("StarStream", shareBody))
                val send = Intent(Intent.ACTION_SEND).apply {
                    type = "text/plain"
                    putExtra(Intent.EXTRA_TEXT, shareBody)
                }
                try {
                    activity.startActivity(Intent.createChooser(send, "分享星流下载器给好友"))
                } catch (_: Exception) {
                    Toast.makeText(activity, "已复制分享链接到剪贴板", Toast.LENGTH_SHORT).show()
                }
            }
            .setNegativeButton("下次再说") { _, _ ->
                markShown()
            }
            .setOnCancelListener {
                markShown()
            }
            .create()
        dlg.show()
    }
}
