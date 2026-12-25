package com.starstream.downloader.ui

import android.annotation.SuppressLint
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.view.View
import android.view.ViewGroup
import android.webkit.CookieManager
import android.webkit.JavascriptInterface
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.*
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.starstream.downloader.R
import com.starstream.downloader.browser.SnifferScripts
import com.starstream.downloader.core.*
import kotlinx.coroutines.*
import java.io.File
import java.util.UUID

class ParserActivity : AppCompatActivity() {

    private lateinit var rootContainer: ViewGroup
    private lateinit var etInput: EditText
    private lateinit var tvStatus: TextView
    private lateinit var btnBrowserFallback: Button
    private lateinit var cardSingle: View
    private lateinit var layoutSingleActions: LinearLayout
    private lateinit var dividerSeries: View
    private lateinit var etResTitle: EditText
    private lateinit var spinnerTitleCands: Spinner
    private lateinit var tvResMeta: TextView
    private lateinit var cardSeries: View
    private lateinit var tvSeriesTitle: TextView
    private lateinit var rvSeries: RecyclerView
    private lateinit var btnDownloadSeries: Button
    private lateinit var btnDownloadSegments: Button
    private var extraVideoRow: LinearLayout? = null
    private var danmakuRow: LinearLayout? = null
    private var livePhotoRow: LinearLayout? = null

    private var currentResult: ParseResult? = null
    private var lastParsedUrl: String = ""
    private var silentWebView: WebView? = null
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_parser)

        val root = findViewById<ViewGroup>(R.id.root_parser_container)
        rootContainer = root
        ThemeManager.applyTheme(this, root)
        ViewCompat.setOnApplyWindowInsetsListener(root) { v, windowInsets ->
            val insets = windowInsets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
            v.setPadding(insets.left, insets.top, insets.right, insets.bottom)
            windowInsets
        }

        findViewById<View>(R.id.btn_parser_back).setOnClickListener { finish() }

        etInput = findViewById(R.id.et_parse_input)
        tvStatus = findViewById(R.id.tv_parse_status)
        btnBrowserFallback = findViewById(R.id.btn_open_browser_fallback)
        cardSingle = findViewById(R.id.card_single_result)
        layoutSingleActions = findViewById(R.id.layout_single_actions)
        dividerSeries = findViewById(R.id.divider_series_section)
        dividerSeries.setBackgroundColor(ThemeManager.current().border)
        etResTitle = findViewById(R.id.et_res_title)
        spinnerTitleCands = findViewById(R.id.spinner_res_title_cands)
        tvResMeta = findViewById(R.id.tv_res_meta)
        cardSeries = findViewById(R.id.card_series_result)
        tvSeriesTitle = findViewById(R.id.tv_series_title)
        rvSeries = findViewById(R.id.rv_series_episodes)
        btnDownloadSeries = findViewById(R.id.btn_download_series)
        btnDownloadSegments = findViewById(R.id.btn_download_segments)

        rvSeries.layoutManager = LinearLayoutManager(this)

        findViewById<Button>(R.id.btn_paste).setOnClickListener {
            val cb = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            val txt = cb.primaryClip?.getItemAt(0)?.text?.toString() ?: ""
            etInput.setText(txt)
        }

        findViewById<Button>(R.id.btn_parse).setOnClickListener { startParse() }

        btnBrowserFallback.setOnClickListener {
            val u = lastParsedUrl.ifBlank { etInput.text.toString().trim() }
            if (u.startsWith("http")) {
                startActivity(Intent(this, BrowserActivity::class.java).putExtra("open_url", u))
                finish()
            }
        }

        val resMetaIdx = (tvResMeta.parent as? ViewGroup)?.indexOfChild(tvResMeta) ?: -1
        if (tvResMeta.parent is LinearLayout && resMetaIdx >= 0) {
            val parentLin = tvResMeta.parent as LinearLayout
            val palLp = ThemeManager.current()
            val lpRow = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = android.view.Gravity.CENTER_VERTICAL
                visibility = View.GONE
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = (6 * resources.displayMetrics.density).toInt() }
            }
            val detected = AndroidMediaMuxer.detectDeviceLivePhotoProfile()
            val lbl = TextView(this).apply {
                text = "实况格式:"
                textSize = 11.5f
                setTextColor(palLp.textSecondary)
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { marginEnd = (8 * resources.displayMetrics.density).toInt() }
            }
            val options = AndroidMediaMuxer.LIVE_PHOTO_PROFILES.map { (k, v) ->
                if (k == "auto") k to "自动匹配本机 ($detected)" else k to v
            }
            val spinner = Spinner(this).apply {
                setBackgroundResource(R.drawable.bg_input)
                layoutParams = LinearLayout.LayoutParams(0, (36 * resources.displayMetrics.density).toInt(), 1f)
                adapter = object : ArrayAdapter<String>(
                    this@ParserActivity,
                    android.R.layout.simple_spinner_dropdown_item,
                    options.map { it.second }
                ) {
                    override fun getView(position: Int, convertView: View?, parent: ViewGroup): View {
                        val v = super.getView(position, convertView, parent)
                        (v as? TextView)?.apply {
                            setTextColor(palLp.textPrimary)
                            textSize = 12f
                            maxLines = 1
                        }
                        return v
                    }
                    override fun getDropDownView(position: Int, convertView: View?, parent: ViewGroup): View {
                        val v = super.getDropDownView(position, convertView, parent)
                        v.setBackgroundColor(palLp.bgCard)
                        (v as? TextView)?.apply {
                            setTextColor(palLp.textPrimary)
                            textSize = 12.5f
                        }
                        return v
                    }
                }
                val curIdx = options.indexOfFirst { it.first == AppConfig.livePhotoProfile }.coerceAtLeast(0)
                setSelection(curIdx)
                onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
                    override fun onItemSelected(parent: AdapterView<*>?, view: View?, position: Int, id: Long) {
                        AppConfig.livePhotoProfile = options.getOrNull(position)?.first ?: "auto"
                    }
                    override fun onNothingSelected(parent: AdapterView<*>?) {}
                }
            }
            lpRow.addView(lbl)
            lpRow.addView(spinner)
            parentLin.addView(lpRow, resMetaIdx + 1)
            livePhotoRow = lpRow
        }

        findViewById<Button>(R.id.btn_download_single).setOnClickListener {
            val r = currentResult ?: return@setOnClickListener
            val chosenTitle = etResTitle.text.toString().trim().ifBlank { r.title.ifBlank { "video" } }
            val task = DownloadTask(
                id = UUID.randomUUID().toString().take(8),
                title = chosenTitle,
                url = r.url,
                audioUrl = r.audioUrl,
                coverUrl = r.coverUrl,
                pageUrl = lastParsedUrl,
                mediaType = r.mediaType,
                resolution = r.resolution,
                durationSec = r.durationSec,
                headers = HashMap(r.headers),
                targetFormat = if (r.mediaType == "live_photo") "jpg" else r.format
            )
            TaskManager.addTask(this, task, autoStart = true)
            Toast.makeText(this, "已加入后台下载队列（停留在当前页面）: ${task.title}", Toast.LENGTH_SHORT).show()
        }

        // 在单资源操作区块中添加「删减 M3U8 广告片段」与「记住网站偏好」按钮（多资源/合集列表模式会自动折叠隐藏）
        layoutSingleActions.let { csLayout ->
            val extraRow = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = 16 }
            }
            extraVideoRow = extraRow
            val pal = ThemeManager.current()
            val btnAdFilter = Button(this).apply {
                text = "删减广告片段"
                ThemeManager.styleCompactButton(this, pal.bgInput, pal.accent, pal.border, 8f, 12f, 10f, 9f, 38f)
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = 10 }
                setOnClickListener {
                    val r = currentResult ?: return@setOnClickListener
                    if (r.mediaType != "m3u8" && !r.url.contains(".m3u8", true)) {
                        Toast.makeText(this@ParserActivity, "当前为直链文件，无 M3U8 片段", Toast.LENGTH_SHORT).show()
                        return@setOnClickListener
                    }
                    TaskDetailAndPrefsDialogs.showM3u8SegmentAdEditorDialog(
                        this@ParserActivity, scope, r.url, r.headers
                    ) { excl, keepAll ->
                        val chosenTitle = etResTitle.text.toString().trim().ifBlank { r.title.ifBlank { "video" } }
                        val task = DownloadTask(
                            id = UUID.randomUUID().toString().take(8),
                            title = chosenTitle,
                            url = r.url,
                            audioUrl = r.audioUrl,
                            pageUrl = lastParsedUrl,
                            mediaType = "m3u8",
                            resolution = r.resolution,
                            durationSec = r.durationSec,
                            headers = HashMap(r.headers),
                            excludedSegments = excl,
                            keepAllSegments = keepAll
                        )
                        TaskManager.addTask(this@ParserActivity, task, autoStart = true)
                        Toast.makeText(this@ParserActivity, "已按删片配置启动下载: ${task.title}", Toast.LENGTH_SHORT).show()
                    }
                }
            }
            val btnPref = Button(this).apply {
                text = "记住网站偏好"
                ThemeManager.styleCompactButton(this, pal.bgInput, pal.accent, pal.border, 8f, 12f, 10f, 9f, 38f)
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                setOnClickListener {
                    val r = currentResult
                    TaskDetailAndPrefsDialogs.showSiteConfigAndPrefsDialog(
                        this@ParserActivity,
                        initialPageUrl = lastParsedUrl.ifBlank { etInput.text.toString().trim() },
                        initialTitle = etResTitle.text.toString().trim(),
                        initialVideoUrl = r?.url.orEmpty()
                    )
                }
            }
            extraRow.addView(btnAdFilter)
            extraRow.addView(btnPref)
            csLayout.addView(extraRow)

            val dmRow = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = 10 }
            }
            danmakuRow = dmRow
            dmRow.addView(Button(this).apply {
                text = "单独爬弹幕"
                ThemeManager.styleCompactButton(this, pal.bgInput, pal.accent, pal.border, 8f, 12f, 10f, 9f, 38f)
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = 10 }
                setOnClickListener {
                    val src = lastParsedUrl.ifBlank { currentResult?.url.orEmpty() }
                    if (src.isBlank()) {
                        Toast.makeText(this@ParserActivity, "请先输入或解析视频链接", Toast.LENGTH_SHORT).show()
                        return@setOnClickListener
                    }
                    tvStatus.text = "正在爬取现有弹幕并生成 ASS+XML..."
                    val titleInput = etResTitle.text.toString().trim().ifBlank { "danmaku" }
                    scope.launch(Dispatchers.IO) {
                        try {
                            val res = com.starstream.downloader.core.DanmakuEngine.crawlAuto(src, headers = currentResult?.headers ?: emptyMap())
                            if (res.items.isEmpty()) error("未获取到弹幕数据")
                            val safe = res.title.replace(Regex("[\\\\/*?:\"<>|]"), "_").ifBlank { titleInput }
                            val dir = File(cacheDir, "danmaku_out").apply { mkdirs() }
                            val xmlF = com.starstream.downloader.core.DanmakuEngine.saveXml(res.items, File(dir, "$safe.xml"))
                            val assF = com.starstream.downloader.core.DanmakuEngine.convertToAss(res.items, File(dir, "$safe.ass"))
                            com.starstream.downloader.core.AndroidMediaMuxer.exportToPublicDownloads(this@ParserActivity, xmlF, "Danmaku")
                            com.starstream.downloader.core.AndroidMediaMuxer.exportToPublicDownloads(this@ParserActivity, assF, "Danmaku")
                            withContext(Dispatchers.Main) {
                                tvStatus.text = "已爬取 ${res.items.size} 条弹幕 (ASS+XML)"
                                Toast.makeText(this@ParserActivity, "成功保存 ${res.items.size} 条弹幕至 Downloads/StarStream/Danmaku", Toast.LENGTH_LONG).show()
                            }
                        } catch (t: Throwable) {
                            withContext(Dispatchers.Main) {
                                Toast.makeText(this@ParserActivity, "弹幕爬取失败: ${t.message}", Toast.LENGTH_SHORT).show()
                            }
                        }
                    }
                }
            })
            dmRow.addView(Button(this).apply {
                text = "视频+原生弹幕"
                ThemeManager.styleCompactButton(this, pal.accent, ThemeManager.contrastOn(pal.accent), pal.accent, 8f, 12f, 10f, 9f, 38f)
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                setOnClickListener {
                    val r = currentResult ?: return@setOnClickListener
                    val chosenTitle = etResTitle.text.toString().trim().ifBlank { r.title.ifBlank { "video" } }
                    val task = DownloadTask(
                        id = UUID.randomUUID().toString().take(8),
                        title = chosenTitle,
                        url = r.url,
                        audioUrl = r.audioUrl,
                        pageUrl = lastParsedUrl,
                        mediaType = r.mediaType,
                        resolution = r.resolution,
                        durationSec = r.durationSec,
                        headers = HashMap(r.headers),
                        targetFormat = r.format,
                        danmakuMergeMode = "save_only",
                        danmakuSource = lastParsedUrl.ifBlank { r.url }
                    )
                    TaskManager.addTask(this@ParserActivity, task, autoStart = true)
                    Toast.makeText(this@ParserActivity, "已启动视频+原生弹幕(XML+ASS)同步下载: ${task.title}", Toast.LENGTH_SHORT).show()
                }
            })
            csLayout.addView(dmRow)
        }

        btnDownloadSegments.setOnClickListener {
            val r = currentResult ?: return@setOnClickListener
            val chosenTitle = etResTitle.text.toString().trim().ifBlank { r.title.ifBlank { "video" } }
            val cands = (listOf(chosenTitle) + r.titleCandidates).distinct()
            SegmentPickerDialog.show(
                activity = this,
                scope = scope,
                initialTitle = chosenTitle,
                m3u8Url = r.url,
                headers = r.headers,
                candidateTitles = cands
            ) { cfg ->
                etResTitle.setText(cfg.baseTitle)
                val task = DownloadTask(
                    id = UUID.randomUUID().toString().take(8),
                    title = cfg.resolvedTitle,
                    url = r.url,
                    audioUrl = r.audioUrl,
                    pageUrl = lastParsedUrl,
                    mediaType = "m3u8",
                    resolution = r.resolution,
                    durationSec = r.durationSec,
                    headers = HashMap(r.headers),
                    segmentStart = cfg.startIdx,
                    segmentEnd = cfg.endIdx,
                    transcodeMp4 = cfg.transcodeMp4,
                    keepSegments = cfg.keepSegments,
                    baseTitle = cfg.baseTitle,
                    segmentsOnly = cfg.segmentsOnly,
                    mergeScope = cfg.mergeScope,
                    targetFolder = cfg.targetFolder
                )
                TaskManager.addTask(this, task, autoStart = true)
                val msg = if (cfg.segmentsOnly) "已开始仅分片下载（不合并，停留在当前页）: ${task.title}"
                else "已开始分片区间下载（停留在当前页面）: ${task.title}"
                Toast.makeText(this, msg, Toast.LENGTH_SHORT).show()
            }
        }

        findViewById<Button>(R.id.btn_ser_all).setOnClickListener {
            val eps = currentResult?.series?.episodes ?: return@setOnClickListener
            eps.forEach { it.selected = true }
            rvSeries.adapter?.notifyDataSetChanged()
            updateSeriesBtnCount()
        }

        findViewById<Button>(R.id.btn_ser_none).setOnClickListener {
            val eps = currentResult?.series?.episodes ?: return@setOnClickListener
            eps.forEach { it.selected = false }
            rvSeries.adapter?.notifyDataSetChanged()
            updateSeriesBtnCount()
        }

        val openParserRange = { autoDlAfter: Boolean ->
            val s = currentResult?.series
            val eps = s?.episodes
            if (s != null && !eps.isNullOrEmpty()) {
                val palD = ThemeManager.current()
                val row = LinearLayout(this).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = android.view.Gravity.CENTER_VERTICAL
                    setPadding(36, 20, 36, 12)
                }
                val etStart = EditText(this).apply {
                    hint = "起始集"
                    setText("1")
                    inputType = android.text.InputType.TYPE_CLASS_NUMBER
                    gravity = android.view.Gravity.CENTER
                    setTextColor(palD.textPrimary)
                    setHintTextColor(palD.textMuted)
                    background = ThemeManager.makeRoundedBg(palD.bgInput, 8f, palD.border, 1f, this@ParserActivity)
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
                    setText(eps.size.toString())
                    inputType = android.text.InputType.TYPE_CLASS_NUMBER
                    gravity = android.view.Gravity.CENTER
                    setTextColor(palD.textPrimary)
                    setHintTextColor(palD.textMuted)
                    background = ThemeManager.makeRoundedBg(palD.bgInput, 8f, palD.border, 1f, this@ParserActivity)
                    setPadding(16, 14, 16, 14)
                    layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                }
                row.addView(etStart)
                row.addView(tvDash)
                row.addView(etEnd)
                ThemeManager.dialogBuilder(this)
                    .setTitle(if (autoDlAfter) "区间下载 (共 ${eps.size} 集)" else "区间选择 (共 ${eps.size} 集)")
                    .setView(row)
                    .setPositiveButton(if (autoDlAfter) "立即区间下载" else "确定选中") { _, _ ->
                        val n = eps.size
                        val sNum = (etStart.text.toString().toIntOrNull() ?: 1).coerceIn(1, n)
                        val eNum = (etEnd.text.toString().toIntOrNull() ?: n).coerceIn(sNum, n)
                        eps.forEachIndexed { idx, ep -> ep.selected = (idx + 1) in sNum..eNum }
                        rvSeries.adapter?.notifyDataSetChanged()
                        updateSeriesBtnCount()
                        if (autoDlAfter) {
                            val chosen = eps.filter { it.selected }
                            if (chosen.isNotEmpty()) {
                                val resolvedTitle = etResTitle.text.toString().trim().ifBlank { s.seriesTitle }
                                VideoParser.submitSeriesDownloads(this, chosen, resolvedTitle, true, true, currentResult?.headers ?: emptyMap()) { msg ->
                                    Toast.makeText(this, msg, Toast.LENGTH_SHORT).show()
                                }
                            }
                        }
                    }
                    .setNegativeButton("取消", null)
                    .show()
            }
        }
        findViewById<Button>(R.id.btn_ser_range)?.setOnClickListener { openParserRange(false) }
        findViewById<Button>(R.id.btn_ser_range_dl)?.setOnClickListener { openParserRange(true) }

        btnDownloadSeries.setOnClickListener {
            val s = currentResult?.series ?: return@setOnClickListener
            val chosen = s.episodes.filter { it.selected }
            if (chosen.isEmpty()) return@setOnClickListener
            val resolvedTitle = etResTitle.text.toString().trim().ifBlank { s.seriesTitle }
            VideoParser.submitSeriesDownloads(this, chosen, resolvedTitle, true, true, currentResult?.headers ?: emptyMap()) { msg ->
                Toast.makeText(this, msg, Toast.LENGTH_SHORT).show()
            }
        }

        val initialUrl = intent?.getStringExtra("initial_url") ?: ""
        if (initialUrl.isNotBlank()) {
            etInput.setText(initialUrl)
            startParse()
        }
    }

    override fun onResume() {
        super.onResume()
        if (::rootContainer.isInitialized) {
            ThemeManager.applyTheme(this, rootContainer)
        }
    }

    override fun onDestroy() {
        destroySilentWebView()
        scope.cancel()
        super.onDestroy()
    }

    private fun destroySilentWebView() {
        silentWebView?.let { wv ->
            try {
                wv.stopLoading()
                wv.removeJavascriptInterface("StarStreamBridge")
                (wv.parent as? ViewGroup)?.removeView(wv)
                wv.destroy()
            } catch (_: Throwable) {}
        }
        silentWebView = null
    }

    private fun startParse() {
        val raw = etInput.text.toString().trim()
        if (raw.isEmpty()) {
            Toast.makeText(this, "请先粘贴分享链接或视频地址", Toast.LENGTH_SHORT).show()
            return
        }
        val mUrl = Regex("https?://[^\\s<>\"'\\]\\）】]+").find(raw)
        val extracted = mUrl?.value ?: raw
        lastParsedUrl = if (extracted.startsWith("http")) extracted else ""

        destroySilentWebView()
        tvStatus.visibility = View.VISIBLE
        tvStatus.text = "正在同步会话 Cookie 并深度解析网页、音视频双流与同系列选集..."
        btnBrowserFallback.visibility = View.GONE
        cardSingle.visibility = View.GONE
        cardSeries.visibility = View.GONE

        val extraHeaders = mutableMapOf<String, String>()
        if (lastParsedUrl.startsWith("http")) {
            try {
                val c = CookieManager.getInstance().getCookie(lastParsedUrl) ?: ""
                if (c.isNotBlank()) extraHeaders["Cookie"] = c
            } catch (_: Throwable) {}
            extraHeaders["User-Agent"] = AppConfig.getUserAgentString()
        }

        scope.launch {
            var res = withContext(Dispatchers.IO) { VideoParser.parseVideoUrl(raw, extraHeaders) }
            if (!res.success && lastParsedUrl.startsWith("http") &&
                (res.error.contains("NEED_WEBVIEW") || res.error.contains("JS") || lastParsedUrl.contains("douyin.com") || lastParsedUrl.contains("xiaohongshu.com"))
            ) {
                tvStatus.text = "检测到目标页启用了动态 JS 验证，正在后台调用内置浏览器内核自动执行提取..."
                val wvRes = extractViaSilentWebView(lastParsedUrl, res.title)
                if (wvRes != null && wvRes.success) {
                    res = wvRes.copy(series = wvRes.series ?: res.series)
                }
            }

            currentResult = res
            if (!res.success && res.series == null) {
                val cleanErr = res.error.removePrefix("NEED_WEBVIEW:")
                tvStatus.text = "解析提示: $cleanErr，可点击下方按钮在内置浏览器中打开并播放自动捕获。"
                if (lastParsedUrl.startsWith("http")) {
                    btnBrowserFallback.visibility = View.VISIBLE
                }
                return@launch
            }
            tvStatus.text = if (res.success) "解析成功" else "已识别合集列表（可配合内置浏览器嗅探）"
            if (!res.success && lastParsedUrl.startsWith("http")) {
                btnBrowserFallback.visibility = View.VISIBLE
            }
            val series = res.series
            val hasSeries = series != null && series.episodes.size > 1
            if (hasSeries || res.url.isNotBlank()) {
                cardSingle.visibility = View.VISIBLE
                val lp = cardSingle.layoutParams as? LinearLayout.LayoutParams
                if (lp != null) {
                    lp.height = if (hasSeries) 0 else ViewGroup.LayoutParams.WRAP_CONTENT
                    lp.weight = if (hasSeries) 1f else 0f
                    cardSingle.layoutParams = lp
                }

                val defaultTitle = res.title.ifBlank {
                    series?.seriesTitle?.ifBlank { null } ?: res.titleCandidates.firstOrNull() ?: "提取资源"
                }
                etResTitle.setText(defaultTitle)
                val cands = mutableListOf<String>()
                if (defaultTitle.isNotBlank()) cands.add(defaultTitle)
                res.titleCandidates.forEach { c -> if (c.isNotBlank() && !cands.contains(c)) cands.add(c) }
                if (cands.size > 1) {
                    val labels = cands.mapIndexed { idx, c -> if (idx == 0) "★ 默认推荐: $c" else "备选 $idx: $c" }
                    spinnerTitleCands.adapter = ArrayAdapter(this@ParserActivity, android.R.layout.simple_spinner_dropdown_item, labels)
                    var initSkipped = false
                    spinnerTitleCands.onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
                        override fun onItemSelected(parent: AdapterView<*>?, view: View?, pos: Int, id: Long) {
                            if (!initSkipped) {
                                initSkipped = true
                                return
                            }
                            cands.getOrNull(pos)?.let { etResTitle.setText(it) }
                        }
                        override fun onNothingSelected(parent: AdapterView<*>?) {}
                    }
                    spinnerTitleCands.visibility = View.VISIBLE
                } else {
                    spinnerTitleCands.visibility = View.GONE
                }
                val audioTag = if (res.audioUrl.isNotBlank()) " · FFmpeg 音画双流混流" else ""
                val metaLbl = if (res.mediaType.isNotBlank()) res.mediaType.uppercase() else "COLLECTION"
                val resLbl = res.resolution.ifBlank {
                    if (hasSeries) "共 ${series!!.total} 项" else "高清"
                }
                tvResMeta.text = "$metaLbl · $resLbl$audioTag"

                val hasLivePhoto = res.mediaType == "live_photo" || (series?.episodes?.any { it.mediaType == "live_photo" } == true)
                livePhotoRow?.visibility = if (hasLivePhoto) View.VISIBLE else View.GONE

                if (hasSeries && series != null) {
                    // 合并模式：隐藏上方单资源按钮组，仅保留底部合集/图集工具栏与一键下载选中资源按钮
                    layoutSingleActions.visibility = View.GONE
                    dividerSeries.visibility = View.VISIBLE
                    cardSeries.visibility = View.VISIBLE
                    val isGallery = series.seriesType in listOf("gallery", "resource_list")
                    tvSeriesTitle.text = if (isGallery) "${series.seriesTitle} (共 ${series.total} 项资源)" else "${series.seriesTitle} (共 ${series.total} 集)"
                    rvSeries.adapter = SeriesAdapter(series.episodes) { updateSeriesBtnCount() }
                    updateSeriesBtnCount()
                } else {
                    layoutSingleActions.visibility = View.VISIBLE
                    dividerSeries.visibility = View.GONE
                    cardSeries.visibility = View.GONE
                    val isM3u8Res = res.mediaType == "m3u8" || res.url.lowercase().contains(".m3u8")
                    btnDownloadSegments.visibility = if (isM3u8Res) View.VISIBLE else View.GONE
                    val isVideoLike = res.mediaType !in setOf("image", "live_photo", "file", "audio")
                    extraVideoRow?.visibility = if (isVideoLike) View.VISIBLE else View.GONE
                    danmakuRow?.visibility = if (isVideoLike) View.VISIBLE else View.GONE
                    val btnSingle = findViewById<Button>(R.id.btn_download_single)
                    btnSingle.text = when {
                        res.mediaType == "live_photo" -> "下载动态实况图到相册"
                        res.mediaType == "image" && res.format.lowercase() in setOf("gif", "apng") -> "下载动图到手机 / 相册"
                        res.mediaType == "image" -> "下载图片到手机 / 相册"
                        res.mediaType == "file" -> "下载文件到手机"
                        res.mediaType == "audio" -> "下载音频到手机"
                        else -> "立即下载到手机"
                    }
                }
            }
        }
    }

    /**
     * 后台静默调用真实 Chromium WebView 执行页面 JS（突破抖音/小红书等动态 JS 校验，无需手动跳转）
     */
    @SuppressLint("SetJavaScriptEnabled")
    private suspend fun extractViaSilentWebView(targetUrl: String, fallbackTitle: String): ParseResult? {
        val deferred = CompletableDeferred<ParseResult?>()
        var foundVideoUrl = ""
        var foundAudioUrl = ""
        var foundMediaType = "video"
        var foundTitle = fallbackTitle
        val foundTitleCandidates = mutableListOf<String>()

        val ua = if (targetUrl.contains("douyin.com") || targetUrl.contains("iesdouyin.com")) {
            "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
        } else {
            AppConfig.getUserAgentString()
        }

        val wv = try {
            WebView(this).apply {
                visibility = View.INVISIBLE
                settings.javaScriptEnabled = true
                settings.domStorageEnabled = true
                settings.mediaPlaybackRequiresUserGesture = false
                settings.mixedContentMode = WebSettings.MIXED_CONTENT_ALWAYS_ALLOW
                settings.userAgentString = ua
            }
        } catch (_: Throwable) {
            return null
        }

        fun handleHit(url: String, hintType: String, pageTitle: String) {
            val clean = url.lowercase().substringBefore("#")
            val path = clean.substringBefore("?")
            if (Regex("\\.(jpg|jpeg|png|webp|avif|gif|svg|ico|css|js|json|woff2?|ttf|vtt|srt|ass)(\\?|#|$)").containsMatchIn(path)) return
            if (path.endsWith("init.mp4") || path.endsWith("init.m4s") || clean.contains("bvc_preview") || clean.contains("sprite")) return

            val isAud = hintType == "audio" || Regex("\\.(mp3|m4a|aac|flac|wav|ogg|opus)(\\?|#|$)|302\\d{2}\\.m4s|mime(?:_type)?=audio|/ies-music/|douyinstatic\\.com.*\\.(?:mp3|m4a)").containsMatchIn(clean)
            val isM3u8 = Regex("\\.(m3u8|mpd)(\\?|#|$)|/api/hls/").containsMatchIn(clean)
            val isVid = !isAud && (isM3u8 || Regex("\\.(mp4|m4s|flv|webm|mkv|mov)(\\?|#|$)|douyinvod\\.com|iesdouyin\\.com|bytevcloudvod\\.com|bilivideo\\.(com|cn)|hdslb\\.com|kwaicdn\\.com|xhscdn\\.com|googlevideo\\.com/videoplayback").containsMatchIn(clean))

            if (!isAud && !isVid) return
            if (pageTitle.isNotBlank() && foundTitle.isBlank()) foundTitle = pageTitle
            if (isAud) {
                if (foundAudioUrl.isBlank()) foundAudioUrl = url
            } else {
                if (foundVideoUrl.isBlank()) {
                    foundVideoUrl = url
                    foundMediaType = when {
                        isM3u8 -> "m3u8"
                        clean.contains("bilivideo") || clean.contains("hdslb.com") -> "bili_dash"
                        else -> "video"
                    }
                }
            }
            if (foundVideoUrl.isNotBlank() && !deferred.isCompleted) {
                val cookie = try { CookieManager.getInstance().getCookie(targetUrl) ?: "" } catch (_: Throwable) { "" }
                val hdrs = mutableMapOf("Referer" to targetUrl, "User-Agent" to ua)
                if (cookie.isNotBlank()) hdrs["Cookie"] = cookie
                if (foundAudioUrl.isNotBlank() && foundMediaType != "m3u8" && foundMediaType != "bili_dash") {
                    foundMediaType = "dual_dash"
                }
                deferred.complete(
                    ParseResult(
                        success = true,
                        title = foundTitle.ifBlank { "网页提取视频" },
                        url = foundVideoUrl,
                        audioUrl = foundAudioUrl,
                        mediaType = foundMediaType,
                        resolution = "高清",
                        headers = hdrs,
                        titleCandidates = foundTitleCandidates.toList()
                    )
                )
            }
        }

        wv.addJavascriptInterface(object {
            @JavascriptInterface
            fun onMediaFound(url: String, mediaType: String, title: String, pageUrl: String, durationSec: Int, resolution: String) {
                handleHit(url, mediaType, title)
            }

            @JavascriptInterface
            fun onTitleCandidatesFound(candidatesJson: String, pageUrl: String) {
                try {
                    val arr = org.json.JSONArray(candidatesJson)
                    for (i in 0 until arr.length()) {
                        val s = arr.optString(i).trim()
                        if (s.isNotEmpty() && !foundTitleCandidates.contains(s)) {
                            foundTitleCandidates.add(s)
                        }
                    }
                    if (foundTitle.isBlank() && foundTitleCandidates.isNotEmpty()) {
                        foundTitle = foundTitleCandidates[0]
                    }
                } catch (_: Throwable) {}
            }

            @JavascriptInterface
            fun onResourcesFound(resourcesJson: String, pageTitle: String, pageUrl: String) {
                if (deferred.isCompleted || foundVideoUrl.isNotBlank()) return
                try {
                    val arr = org.json.JSONArray(resourcesJson)
                    if (arr.length() == 0) return
                    val cookie = try { CookieManager.getInstance().getCookie(targetUrl) ?: "" } catch (_: Throwable) { "" }
                    val hdrs = mutableMapOf("Referer" to (pageUrl.ifBlank { targetUrl }), "User-Agent" to ua)
                    if (cookie.isNotBlank()) hdrs["Cookie"] = cookie
                    val cleanTitle = pageTitle.trim().ifBlank { foundTitle.ifBlank { "网页图集资源" } }.take(80)
                    val eps = mutableListOf<SeriesEpisode>()
                    for (i in 0 until arr.length()) {
                        val o = arr.optJSONObject(i) ?: continue
                        val rawU = o.optString("url", "").trim()
                        val u = VideoParser.cleanResourceWatermarkUrl(rawU)
                        val mt = o.optString("mediaType", "image").ifBlank { "image" }
                        if (!u.startsWith("http")) continue
                        val uLow = u.lowercase()
                        if (mt == "image" && (uLow.contains("watermark=1") || uLow.contains("tplv-dy-water") || uLow.contains("_wlteh_"))) continue
                        val ext = VideoParser.inferUrlExtension(u, defaultExt = if (mt == "image") "jpg" else "bin")
                        eps.add(
                            SeriesEpisode(
                                index = eps.size + 1,
                                title = o.optString("title", "").ifBlank { String.format("%s_%02d", cleanTitle, eps.size + 1) },
                                pageUrl = u,
                                mediaType = mt,
                                directUrl = u,
                                format = ext
                            )
                        )
                    }
                    if (eps.isEmpty()) return
                    val first = eps[0]
                    val imgCnt = eps.count { it.mediaType == "image" }
                    val resLbl = if (imgCnt > 1 && imgCnt == eps.size) "图文共 ${imgCnt} 张" else if (eps.size > 1) "共 ${eps.size} 项资源" else "原图"
                    val seriesObj = if (eps.size > 1) SeriesInfo(cleanTitle, if (imgCnt == eps.size) "gallery" else "resource_list", eps.size, 0, first.directUrl, eps) else null
                    deferred.complete(
                        ParseResult(
                            success = true,
                            title = cleanTitle,
                            url = first.directUrl,
                            mediaType = first.mediaType,
                            resolution = resLbl,
                            coverUrl = if (first.mediaType == "image") first.directUrl else "",
                            format = first.format,
                            headers = hdrs,
                            series = seriesObj,
                            titleCandidates = foundTitleCandidates.toList()
                        )
                    )
                } catch (_: Throwable) {}
            }
        }, "StarStreamBridge")

        wv.webViewClient = object : WebViewClient() {
            override fun onPageFinished(view: WebView?, url: String?) {
                val t = view?.title?.trim() ?: ""
                if (t.isNotBlank()) foundTitle = t
                view?.evaluateJavascript(SnifferScripts.buildInjectSnifferJs(AppConfig.getSniffExtensions()), null)
                view?.postDelayed({
                    if (!deferred.isCompleted && foundVideoUrl.isBlank()) {
                        val domResJs = """
                            (function(){
                              try {
                                if (typeof StarStreamBridge === 'undefined' || !StarStreamBridge.onResourcesFound) return;
                                var out = [], seen = {};
                                var skipRe = /(?:favicon|logo|icon|avatar|emoji|spacer|blank\.gif|1x1|badge|sprite|\.svg(?:$|\?))/i;
                                function push(u, mt, tl){
                                  if (!u || typeof u !== 'string' || !/^https?:\/\//i.test(u) || seen[u]) return;
                                  if (mt === 'image' && (skipRe.test(u) || /(?:tplv-dy-water|watermark=1|_wlteh_|\/watermark\/)/i.test(u))) return;
                                  seen[u] = 1;
                                  out.push({url: u, mediaType: mt || 'image', title: tl || ''});
                                }
                                function bestSrcset(ss){
                                  if (!ss) return '';
                                  var parts = String(ss).split(','), best = '', bs = -1;
                                  for (var k=0; k<parts.length; k++){
                                    var t = parts[k].trim().split(/\s+/);
                                    if (!t[0] || t[0].indexOf('data:') === 0) continue;
                                    var sc = 1;
                                    if (t[1]) {
                                      var mw = t[1].match(/^(\d+)w$/i), mx = t[1].match(/^([\d.]+)x$/i);
                                      if (mw) sc = parseFloat(mw[1]); else if (mx) sc = parseFloat(mx[1]) * 1000;
                                    }
                                    if (sc >= bs) { bs = sc; best = t[0]; }
                                  }
                                  return best;
                                }
                                var metas = document.querySelectorAll('meta[property="og:image"], meta[name="twitter:image"]');
                                for (var i=0; i<metas.length; i++){ push(metas[i].content, 'image', ''); }
                                var picSrcs = document.querySelectorAll('picture source[srcset], img[srcset]');
                                for (var i=0; i<picSrcs.length && out.length<80; i++){ push(bestSrcset(picSrcs[i].getAttribute('srcset')), 'image', ''); }
                                var imgs = document.querySelectorAll('img');
                                for (var i=0; i<imgs.length && out.length<90; i++){
                                  var im = imgs[i];
                                  var src = im.getAttribute('data-gif') || im.getAttribute('data-webp') || im.getAttribute('data-zoom-image') || im.getAttribute('data-full') || im.currentSrc || im.getAttribute('data-original') || im.getAttribute('data-src') || im.src || '';
                                  var w = im.naturalWidth || parseInt(im.getAttribute('width')||'0',10) || 0;
                                  var h = im.naturalHeight || parseInt(im.getAttribute('height')||'0',10) || 0;
                                  if ((w > 0 && w < 80) || (h > 0 && h < 80)) continue;
                                  push(src, 'image', im.alt || '');
                                }
                                var auds = document.querySelectorAll('audio[src], audio source[src]');
                                for (var i=0; i<auds.length && out.length<100; i++){ push(auds[i].src || auds[i].getAttribute('src'), 'audio', ''); }
                                var links = document.querySelectorAll('a[href], embed[src], object[data]');
                                var fileRe = /\.(?:pdf|zip|rar|7z|tar|gz|bz2|xz|iso|apk|exe|msi|dmg|docx?|xlsx?|pptx?|txt|md|csv|json|xml|epub|srt|ass|vtt|lrc|ttf|otf|woff2?|svg|gif|apng|webp|avif|mp3|flac|m4a|wav|ogg|opus|wma)(?:$|\?)/i;
                                var audExtRe = /\.(?:mp3|flac|m4a|wav|ogg|opus|wma)(?:$|\?)/i;
                                var imgExtRe = /\.(?:svg|gif|apng|webp|avif|jpe?g|png)(?:$|\?)/i;
                                for (var i=0; i<links.length && out.length<110; i++){
                                  var hr = links[i].href || links[i].src || links[i].data || '';
                                  if (fileRe.test(hr)) push(hr, audExtRe.test(hr) ? 'audio' : (imgExtRe.test(hr) ? 'image' : 'file'), (links[i].innerText||'').trim());
                                }
                                if (out.length > 0) {
                                  StarStreamBridge.onResourcesFound(JSON.stringify(out), document.title || '', location.href);
                                }
                              } catch(e){}
                            })();
                        """.trimIndent()
                        try { view.evaluateJavascript(domResJs, null) } catch (_: Throwable) {}
                    }
                }, 1800L)
            }

            override fun shouldInterceptRequest(view: WebView?, request: WebResourceRequest?): WebResourceResponse? {
                val u = request?.url?.toString()
                if (!u.isNullOrBlank()) handleHit(u, "", foundTitle)
                return super.shouldInterceptRequest(view, request)
            }
        }

        silentWebView = wv
        rootContainer.addView(wv, ViewGroup.LayoutParams(1, 1))
        wv.loadUrl(targetUrl)

        val res = withTimeoutOrNull(7500L) { deferred.await() }
        // 若先抓到视频但音频晚 400ms 才到达，稍等片刻让音频也合入
        if (res != null && res.audioUrl.isBlank() && res.mediaType != "m3u8") {
            delay(500L)
            if (foundAudioUrl.isNotBlank()) {
                val updated = res.copy(
                    audioUrl = foundAudioUrl,
                    mediaType = if (res.mediaType == "bili_dash") "bili_dash" else "dual_dash"
                )
                destroySilentWebView()
                return updated
            }
        }
        destroySilentWebView()
        return res
    }

    private fun updateSeriesBtnCount() {
        val cnt = currentResult?.series?.episodes?.count { it.selected } ?: 0
        val isGallery = currentResult?.series?.seriesType in listOf("gallery", "resource_list")
        btnDownloadSeries.text = if (isGallery) "一键下载选中资源 ($cnt 项)" else "一键爬取选中剧集 ($cnt 集)"
        btnDownloadSeries.isEnabled = cnt > 0
    }
}
