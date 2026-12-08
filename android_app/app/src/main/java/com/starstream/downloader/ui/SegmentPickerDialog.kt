package com.starstream.downloader.ui

import android.app.Activity
import android.content.Context
import android.graphics.Color
import android.text.Editable
import android.text.InputType
import android.text.TextWatcher
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.*
import com.starstream.downloader.core.AndroidMediaMuxer
import com.starstream.downloader.core.AppConfig
import com.starstream.downloader.core.CachedSegmentFolderInfo
import com.starstream.downloader.core.HttpClientProvider
import com.starstream.downloader.core.SegmentCacheHelper
import kotlinx.coroutines.*
import okhttp3.Request
import java.io.File
import java.net.URL
import java.util.concurrent.TimeUnit

data class SegmentPickConfig(
    val baseTitle: String,
    val resolvedTitle: String,
    val startIdx: Int,
    val endIdx: Int,
    val transcodeMp4: Boolean,
    val keepSegments: Boolean,
    val segmentsOnly: Boolean,
    val mergeScope: String,
    val targetFolder: String
)

/**
 * 移动端 M3U8 分片抓取 / 区间选择下载 / 仅分片补全 / 两种合并范围 / 本地已缓存分片 FFmpeg 合成 MP4 对话框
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
        candidateTitles: List<String> = emptyList(),
        onStartDownload: (SegmentPickConfig) -> Unit
    ) {
        val curP = ThemeManager.current()
        val amberColor = if (curP.isLight) Color.parseColor("#B45309") else Color.parseColor("#FBBF24")
        val greenColor = if (curP.isLight) Color.parseColor("#15803D") else Color.parseColor("#4ADE80")
        val cleanInitial = SegmentCacheHelper.stripSegmentSuffix(initialTitle)
        val box = ScrollView(activity)
        val inner = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(40, 24, 40, 20)
        }
        box.addView(inner)

        // 1. 抓取到的备选名称选择器（如有多个备选名称）
        val titleCands = buildList {
            if (cleanInitial.isNotBlank()) add(cleanInitial)
            candidateTitles.forEach { raw ->
                val c = SegmentCacheHelper.stripSegmentSuffix(raw)
                if (c.isNotBlank() && !contains(c)) add(c)
            }
        }
        val etTitle = EditText(activity).apply {
            setText(cleanInitial)
            hint = "基础视频名称（可修改）"
            setTextColor(curP.textPrimary)
            setHintTextColor(curP.textMuted)
            background = ThemeManager.makeRoundedBg(curP.bgInput, 8f, curP.border, 1f, activity)
            setPadding(24, 16, 24, 16)
            textSize = 13.5f
        }

        if (titleCands.size > 1) {
            val tvCandLbl = TextView(activity).apply {
                text = "备选抓取名称："
                setTextColor(curP.textSecondary)
                textSize = 12f
            }
            inner.addView(tvCandLbl, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = 6
            })
            val candLabels = titleCands.mapIndexed { idx, s -> if (idx == 0) "★ 默认推荐: $s" else "备选 $idx: $s" }
            val spinnerTitles = Spinner(activity).apply {
                adapter = makeThemedSpinnerAdapter(activity, candLabels, curP)
                background = ThemeManager.makeRoundedBg(curP.bgInput, 8f, curP.border, 1f, activity)
                var initSkipped = false
                onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
                    override fun onItemSelected(parent: AdapterView<*>?, view: View?, pos: Int, id: Long) {
                        if (!initSkipped) {
                            initSkipped = true
                            return
                        }
                        titleCands.getOrNull(pos)?.let { etTitle.setText(it) }
                    }
                    override fun onNothingSelected(parent: AdapterView<*>?) {}
                }
            }
            inner.addView(spinnerTitles, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = 12
            })
        }

        inner.addView(etTitle, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = 12
        })

        // 2. 状态概览卡片
        val tvStatus = TextView(activity).apply {
            text = "正在解析 M3U8 分片列表..."
            setTextColor(curP.accent)
            textSize = 12.5f
            background = ThemeManager.makeRoundedBg(curP.bgCard, 8f, curP.border, 1f, activity)
            setPadding(24, 16, 24, 16)
        }
        inner.addView(tvStatus, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = 12
        })

        // 3. 本地缓存目录匹配与缺失区间自动定位提示
        val cachedFolders = SegmentCacheHelper.listCachedFolders(activity, m3u8Url)
        val tvFolderLbl = TextView(activity).apply {
            text = "分片缓存目录（与同视频完整下载/补全共用）："
            setTextColor(curP.textSecondary)
            textSize = 12f
        }
        inner.addView(tvFolderLbl, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = 6
        })

        val folderOptions = mutableListOf<CachedSegmentFolderInfo?>()
        folderOptions.add(null)
        folderOptions.addAll(cachedFolders)
        val folderLabels = folderOptions.map { f ->
            if (f == null) {
                "自动对齐本视频统一分片目录（默认）"
            } else {
                val matchTag = if (f.isVideoMatch) "★ 同视频 · " else ""
                val missTag = if (f.missingRanges.isNotEmpty()) " · 缺 ${f.missingRanges}" else ""
                "$matchTag${f.name} (${f.presentCount}片$missTag)"
            }
        }
        val spinnerFolder = Spinner(activity).apply {
            adapter = makeThemedSpinnerAdapter(activity, folderLabels, curP)
            background = ThemeManager.makeRoundedBg(curP.bgInput, 8f, curP.border, 1f, activity)
        }
        inner.addView(spinnerFolder, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = 8
        })

        val tvMissingBanner = TextView(activity).apply {
            visibility = View.GONE
            setTextColor(amberColor)
            textSize = 12f
            background = ThemeManager.makeRoundedBg(curP.bgCard, 8f, amberColor, 1f, activity)
            setPadding(22, 14, 22, 14)
        }
        inner.addView(tvMissingBanner, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = 12
        })

        // 4. 快捷区间按钮行
        val presetRow = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        val btnAll = makeChipBtn(activity, "全部分片")
        val btnFirst50 = makeChipBtn(activity, "前 50 片")
        val btnLast50 = makeChipBtn(activity, "后 50 片")
        val btnFirst1 = makeChipBtn(activity, "仅第 1 片")
        listOf(btnAll, btnFirst50, btnLast50, btnFirst1).forEach { b ->
            presetRow.addView(b, LinearLayout.LayoutParams(0, 82, 1f).apply { marginEnd = 8 })
        }
        inner.addView(presetRow, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = 12
        })

        // 5. 起止编号输入行
        val rangeRow = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        val etStart = EditText(activity).apply {
            hint = "起始 (1)"
            inputType = InputType.TYPE_CLASS_NUMBER
            setTextColor(curP.textPrimary)
            setHintTextColor(curP.textMuted)
            background = ThemeManager.makeRoundedBg(curP.bgInput, 8f, curP.border, 1f, activity)
            setPadding(20, 14, 20, 14)
            textSize = 13f
            gravity = Gravity.CENTER
        }
        val tvDash = TextView(activity).apply {
            text = " 至 "
            setTextColor(curP.textSecondary)
            textSize = 13f
            setPadding(12, 0, 12, 0)
        }
        val etEnd = EditText(activity).apply {
            hint = "结束 (末尾)"
            inputType = InputType.TYPE_CLASS_NUMBER
            setTextColor(curP.textPrimary)
            setHintTextColor(curP.textMuted)
            background = ThemeManager.makeRoundedBg(curP.bgInput, 8f, curP.border, 1f, activity)
            setPadding(20, 14, 20, 14)
            textSize = 13f
            gravity = Gravity.CENTER
        }
        rangeRow.addView(etStart, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        rangeRow.addView(tvDash)
        rangeRow.addView(etEnd, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        inner.addView(rangeRow, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = 8
        })

        val tvRangeEstimate = TextView(activity).apply {
            text = "默认下载全部分片（支持指定区间/仅分片/补全合并）"
            setTextColor(greenColor)
            textSize = 12f
        }
        inner.addView(tvRangeEstimate, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = 12
        })

        // 6. 处理模式与合并范围选择
        val tvModeLbl = TextView(activity).apply {
            text = "处理模式："
            setTextColor(curP.textSecondary)
            textSize = 12f
        }
        inner.addView(tvModeLbl, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = 6
        })
        val modeItems = listOf(
            "无损封装 MP4 (极速原画)",
            "标准转码 MP4 (FFmpeg H.264 + AAC)",
            "仅下载分片（不合并，保留供补全）"
        )
        val spinnerMode = Spinner(activity).apply {
            adapter = makeThemedSpinnerAdapter(activity, modeItems, curP)
            background = ThemeManager.makeRoundedBg(curP.bgInput, 8f, curP.border, 1f, activity)
        }
        inner.addView(spinnerMode, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = 10
        })

        val scopeContainer = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
        }
        val tvScopeLbl = TextView(activity).apply {
            text = "合并范围与命名："
            setTextColor(curP.textSecondary)
            textSize = 12f
        }
        scopeContainer.addView(tvScopeLbl, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = 6
        })
        val scopeItems = listOf(
            "加上此前同视频已下载分片一起合并（完整视频名）",
            "仅将本次下载的分片单独合并（附加分片区间后缀）"
        )
        val spinnerScope = Spinner(activity).apply {
            adapter = makeThemedSpinnerAdapter(activity, scopeItems, curP)
            background = ThemeManager.makeRoundedBg(curP.bgInput, 8f, curP.border, 1f, activity)
        }
        scopeContainer.addView(spinnerScope, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = 10
        })
        inner.addView(scopeContainer)

        val tvNamePreview = TextView(activity).apply {
            setTextColor(curP.accent)
            textSize = 12f
        }
        inner.addView(tvNamePreview, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = 10
        })

        val cbKeepSegs = CheckBox(activity).apply {
            text = "保留本地分片缓存目录 (Temp_Segments)"
            isChecked = false
            textSize = 12.5f
        }
        ThemeManager.styleCheckBox(cbKeepSegs, curP)
        inner.addView(cbKeepSegs, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            bottomMargin = 14
        })

        val btnCachedMgr = Button(activity).apply {
            text = "管理本地已缓存分片 / 一键合并转码 MP4"
            background = ThemeManager.makeRoundedBg(curP.bgInput, 8f, curP.border, 1f, activity)
            setTextColor(curP.accent)
            textSize = 12.5f
        }
        inner.addView(btnCachedMgr, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 94))

        var loadedPreview: SegPreview? = null
        var firstMissStart = 0
        var firstMissEnd = 0

        fun updateNamePreview() {
            val base = SegmentCacheHelper.stripSegmentSuffix(etTitle.text.toString().ifBlank { cleanInitial })
            val modePos = spinnerMode.selectedItemPosition
            val segOnly = modePos == 2
            val scopePos = spinnerScope.selectedItemPosition
            val mergeScope = if (scopePos == 1) "current_only" else "with_existing"
            val total = loadedPreview?.totalCount ?: 0
            val rawS = etStart.text.toString().toIntOrNull() ?: 1
            val rawE = etEnd.text.toString().toIntOrNull() ?: total.coerceAtLeast(rawS)
            val s = rawS.coerceAtLeast(1)
            val e = rawE.coerceAtLeast(s)
            tvNamePreview.text = when {
                segOnly -> "缓存视频名：${SegmentCacheHelper.sanitizeFileName(base)}（仅下载分片，不合并 MP4）"
                mergeScope == "current_only" -> {
                    val outName = SegmentCacheHelper.resolveMergeOutputName(base, "current_only", fallbackStart = s, fallbackEnd = e)
                    "合并本次输出：$outName.mp4"
                }
                else -> "完整合并输出：${SegmentCacheHelper.sanitizeFileName(base)}.mp4"
            }
        }

        fun updateEstimate() {
            val prev = loadedPreview
            if (prev != null && prev.totalCount > 0) {
                val s = (etStart.text.toString().toIntOrNull() ?: 1).coerceIn(1, prev.totalCount)
                val e = (etEnd.text.toString().toIntOrNull() ?: prev.totalCount).coerceIn(s, prev.totalCount)
                val segCount = e - s + 1
                val durSec = if (prev.durations.size == prev.totalCount) {
                    prev.durations.subList(s - 1, e).sum()
                } else 0.0
                val m = (durSec / 60).toInt()
                val sec = (durSec % 60).toInt()
                tvRangeEstimate.text = "已选第 $s ~ $e 片（共 $segCount 片，预估时长 ${String.format("%02d:%02d", m, sec)}）"
            }
            updateNamePreview()
        }

        val watcher = object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {}
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) {}
            override fun afterTextChanged(s: Editable?) { updateEstimate() }
        }
        etTitle.addTextChangedListener(watcher)
        etStart.addTextChangedListener(watcher)
        etEnd.addTextChangedListener(watcher)

        spinnerMode.onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
            override fun onItemSelected(parent: AdapterView<*>?, view: View?, pos: Int, id: Long) {
                val segOnly = pos == 2
                scopeContainer.visibility = if (segOnly) View.GONE else View.VISIBLE
                if (segOnly) cbKeepSegs.isChecked = true
                updateNamePreview()
            }
            override fun onNothingSelected(parent: AdapterView<*>?) {}
        }
        spinnerScope.onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
            override fun onItemSelected(parent: AdapterView<*>?, view: View?, pos: Int, id: Long) {
                updateNamePreview()
            }
            override fun onNothingSelected(parent: AdapterView<*>?) {}
        }

        spinnerFolder.onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
            override fun onItemSelected(parent: AdapterView<*>?, view: View?, pos: Int, id: Long) {
                val info = folderOptions.getOrNull(pos)
                if (info != null && info.missingRanges.isNotEmpty()) {
                    firstMissStart = info.firstMissingStart
                    firstMissEnd = info.firstMissingEnd
                    tvMissingBanner.text = "⚠️ 该目录缺失分片: ${info.missingRanges}" +
                        if (firstMissStart > 0) " （点此自动填入首段缺失区间）" else ""
                    tvMissingBanner.visibility = View.VISIBLE
                } else {
                    firstMissStart = 0
                    firstMissEnd = 0
                    tvMissingBanner.visibility = View.GONE
                }
            }
            override fun onNothingSelected(parent: AdapterView<*>?) {}
        }

        // 若本地已有匹配当前视频的缓存目录，自动选中并展示缺失提示
        val matchedPos = folderOptions.indexOfFirst { it?.isVideoMatch == true }
        if (matchedPos > 0) {
            spinnerFolder.setSelection(matchedPos)
        }

        tvMissingBanner.setOnClickListener {
            if (firstMissStart > 0 && firstMissEnd >= firstMissStart) {
                val maxTot = (loadedPreview?.totalCount ?: firstMissEnd).coerceAtLeast(firstMissEnd)
                etStart.setText(firstMissStart.toString())
                etEnd.setText(minOf(firstMissEnd, maxTot).toString())
                updateEstimate()
                Toast.makeText(activity, "已自动填入缺失区间 #$firstMissStart ~ #$firstMissEnd", Toast.LENGTH_SHORT).show()
            }
        }

        btnAll.setOnClickListener {
            val n = loadedPreview?.totalCount ?: 0
            if (n > 0) {
                etStart.setText("1")
                etEnd.setText(n.toString())
            }
        }
        btnFirst50.setOnClickListener {
            val n = loadedPreview?.totalCount ?: 0
            if (n > 0) {
                etStart.setText("1")
                etEnd.setText(minOf(50, n).toString())
            }
        }
        btnLast50.setOnClickListener {
            val n = loadedPreview?.totalCount ?: 0
            if (n > 0) {
                etStart.setText(maxOf(1, n - 49).toString())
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

        updateNamePreview()

        val dlg = ThemeManager.dialogBuilder(activity)
            .setTitle("分片下载与合并设置")
            .setView(box)
            .setPositiveButton("开始执行（留在当前页）") { _, _ ->
                val baseTitle = SegmentCacheHelper.stripSegmentSuffix(etTitle.text.toString().ifBlank { cleanInitial })
                val total = loadedPreview?.totalCount ?: 0
                val rawS = etStart.text.toString().toIntOrNull() ?: 0
                val rawE = etEnd.text.toString().toIntOrNull() ?: 0
                val useRange = rawS > 0 && (rawE >= rawS || total > 0)
                val finalS = if (useRange) rawS.coerceAtLeast(1) else 0
                val finalE = if (useRange) {
                    (if (rawE >= rawS) rawE else total).coerceAtLeast(finalS)
                } else 0

                val modePos = spinnerMode.selectedItemPosition
                val segmentsOnly = modePos == 2
                val transcodeMp4 = modePos == 1
                val mergeScope = if (!segmentsOnly && spinnerScope.selectedItemPosition == 1) "current_only" else "with_existing"
                val chosenFolder = folderOptions.getOrNull(spinnerFolder.selectedItemPosition)?.name.orEmpty()
                val resolvedTitle = if (segmentsOnly) {
                    if (finalS > 0 && finalE >= finalS) "$baseTitle [仅分片${finalS}-${finalE}]"
                    else "$baseTitle [仅分片]"
                } else {
                    SegmentCacheHelper.resolveMergeOutputName(
                        rawName = baseTitle,
                        mergeScope = mergeScope,
                        fallbackStart = finalS.coerceAtLeast(1),
                        fallbackEnd = finalE.coerceAtLeast(finalS.coerceAtLeast(1))
                    )
                }
                onStartDownload(
                    SegmentPickConfig(
                        baseTitle = baseTitle,
                        resolvedTitle = resolvedTitle,
                        startIdx = finalS,
                        endIdx = finalE,
                        transcodeMp4 = transcodeMp4,
                        keepSegments = segmentsOnly || cbKeepSegs.isChecked,
                        segmentsOnly = segmentsOnly,
                        mergeScope = mergeScope,
                        targetFolder = chosenFolder
                    )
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
                    tvStatus.text = "未能预解析分片列表（可能受防盗链/动态签名限制），仍可直接点「开始执行」全量抓取"
                    tvStatus.setTextColor(amberColor)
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

    fun showCachedSegmentsManager(activity: Activity, scope: CoroutineScope, preselectFolder: String = "") {
        val segInfos = SegmentCacheHelper.listCachedFolders(activity)

        if (segInfos.isEmpty()) {
            ThemeManager.dialogBuilder(activity)
                .setTitle("本地缓存分片目录")
                .setMessage("当前暂无保留的分片缓存目录。\n在分片下载中选择「仅下载分片」或勾选「保留本地分片缓存目录」后，即可在此随时合成为完整 MP4。")
                .setPositiveButton("知道了", null)
                .show()
            return
        }

        fun openFolderMergeDialog(info: CachedSegmentFolderInfo) {
            val curP = ThemeManager.current()
            val amberColor = if (curP.isLight) Color.parseColor("#B45309") else Color.parseColor("#FBBF24")
            val dir = info.dir
            val defaultOutName = SegmentCacheHelper.sanitizeFileName(
                info.baseTitle.ifBlank { info.name.removePrefix("vid_").substringAfter('_', info.name) }
            )
            val panel = LinearLayout(activity).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(40, 24, 40, 12)
            }
            val tvMeta = TextView(activity).apply {
                val mb = String.format("%.1f MB", info.totalBytes / (1024.0 * 1024.0))
                val missLine = if (info.missingRanges.isNotEmpty()) "\n⚠️ 缺失分片：${info.missingRanges}（建议先去补全再完整合成）" else ""
                text = "缓存目录：${info.name}\n已有分片：${info.presentCount} 个 · 体积：$mb$missLine"
                setTextColor(if (info.missingRanges.isNotEmpty()) amberColor else curP.textSecondary)
                textSize = 12.5f
            }
            panel.addView(tvMeta, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = 14
            })
            val etOutName = EditText(activity).apply {
                setText(defaultOutName)
                hint = "输出完整 MP4 文件名"
                setTextColor(curP.textPrimary)
                setHintTextColor(curP.textMuted)
                background = ThemeManager.makeRoundedBg(curP.bgInput, 8f, curP.border, 1f, activity)
                setPadding(24, 18, 24, 18)
                textSize = 13.5f
            }
            panel.addView(etOutName, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = 12
            })
            val cbTranscode = CheckBox(activity).apply {
                text = "启用标准 H.264/AAC 转码兼容封装（关闭则极速无损合并）"
                isChecked = true
                textSize = 12.5f
            }
            ThemeManager.styleCheckBox(cbTranscode, curP)
            panel.addView(cbTranscode)

            ThemeManager.dialogBuilder(activity)
                .setTitle("本地分片合成 MP4")
                .setView(panel)
                .setPositiveButton("一键合成完整 MP4") { _, _ ->
                    val rawTitle = etOutName.text.toString().trim().ifBlank { defaultOutName }
                    val safeName = SegmentCacheHelper.sanitizeFileName(SegmentCacheHelper.stripSegmentSuffix(rawTitle))
                    Toast.makeText(activity, "正在本地 FFmpeg 合成 MP4，请稍候...", Toast.LENGTH_SHORT).show()
                    scope.launch(Dispatchers.IO) {
                        val segFiles = SegmentCacheHelper.listSortedSegmentFiles(dir)
                        val initF = File(dir, "vseg_init.bin").takeIf { it.exists() && it.length() > 0 }
                        val outDir = File(activity.getExternalFilesDir(null), "downloads").apply { mkdirs() }
                        val outFile = File(outDir, "$safeName.mp4")
                        val ok = AndroidMediaMuxer.mergeSegmentsToMp4(
                            tmpDir = dir,
                            segFiles = segFiles,
                            initFile = initF,
                            discontinuityGroups = null,
                            outputMp4 = outFile,
                            transcodeMp4 = cbTranscode.isChecked
                        )
                        val uriStr = if (ok) AndroidMediaMuxer.exportToPublicDownloads(activity, outFile, "") else ""
                        withContext(Dispatchers.Main) {
                            if (!activity.isFinishing) {
                                Toast.makeText(
                                    activity,
                                    if (ok) "本地分片合成成功：${outFile.name}${if (uriStr.isNotEmpty()) " (已导出系统下载)" else ""}" else "合并失败，请检查分片是否完整",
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

        if (preselectFolder.isNotBlank()) {
            val target = segInfos.find { it.name == preselectFolder }
            if (target != null) {
                openFolderMergeDialog(target)
                return
            }
        }

        val labels = segInfos.map { info ->
            val mb = String.format("%.1f MB", info.totalBytes / (1024.0 * 1024.0))
            val miss = if (info.missingRanges.isNotEmpty()) " · 缺 ${info.missingRanges}" else ""
            "${info.name}（${info.presentCount} 片 · $mb$miss）"
        }.toTypedArray()

        ThemeManager.dialogBuilder(activity)
            .setTitle("选择要合成 MP4 的分片缓存目录")
            .setItems(labels) { _, which ->
                openFolderMergeDialog(segInfos[which])
            }
            .setNegativeButton("关闭", null)
            .show()
    }

    private fun makeThemedSpinnerAdapter(
        ctx: Context,
        items: List<String>,
        p: ThemePalette
    ): ArrayAdapter<String> {
        return object : ArrayAdapter<String>(ctx, android.R.layout.simple_spinner_dropdown_item, items) {
            override fun getView(position: Int, convertView: View?, parent: ViewGroup): View {
                val tv = super.getView(position, convertView, parent) as TextView
                tv.setTextColor(p.textPrimary)
                tv.textSize = 12.5f
                tv.setPadding(24, 18, 24, 18)
                tv.maxLines = 1
                tv.ellipsize = android.text.TextUtils.TruncateAt.END
                return tv
            }

            override fun getDropDownView(position: Int, convertView: View?, parent: ViewGroup): View {
                val tv = super.getDropDownView(position, convertView, parent) as TextView
                tv.setTextColor(p.textPrimary)
                tv.setBackgroundColor(p.bgCard)
                tv.textSize = 13f
                tv.setPadding(28, 22, 28, 22)
                return tv
            }
        }
    }

    private fun makeChipBtn(ctx: Context, label: String): Button {
        val curP = ThemeManager.current()
        return Button(ctx).apply {
            text = label
            textSize = 11f
            setPadding(6, 0, 6, 0)
            background = ThemeManager.makeRoundedBg(curP.bgInput, 8f, curP.border, 1f, ctx)
            setTextColor(curP.textSecondary)
        }
    }

    private fun parseM3u8Overview(m3u8Url: String, headers: Map<String, String>): SegPreview? {
        return try {
            val client = HttpClientProvider.getClient().newBuilder()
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
