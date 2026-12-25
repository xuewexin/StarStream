package com.starstream.downloader.ui

import android.Manifest
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.media.MediaMetadataRetriever
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.MediaStore
import android.text.Editable
import android.text.TextWatcher
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.*
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import com.starstream.downloader.R
import com.starstream.downloader.core.AndroidMediaMuxer
import com.starstream.downloader.core.AppConfig
import com.starstream.downloader.core.DanmakuEngine
import com.starstream.downloader.core.SegmentCacheHelper
import com.starstream.downloader.core.TaskManager
import kotlinx.coroutines.*
import java.io.File
import java.io.FileOutputStream
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * 手机端多媒体超级工具箱：
 * 1. 视频/音频全格式转换 (支持手机本地任意媒体文件)
 * 2. 全机视频文件扫描 & 转换格式并导出到手机系统相册
 * 3. 应用缓存清理与多余分片目录扫描删除
 */
class ToolboxActivity : AppCompatActivity() {

    data class ScannedVideoItem(
        val title: String,
        val path: String,
        val contentUri: String,
        val sizeBytes: Long,
        val durationMs: Long,
        val ext: String,
        val sourceLabel: String,
        val lastModifiedMs: Long = 0L,
        var selected: Boolean = false
    )

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private lateinit var rootContainer: LinearLayout
    private lateinit var tabConvertBtn: TextView
    private lateinit var tabScanBtn: TextView
    private lateinit var tabCleanBtn: TextView
    private lateinit var tabDanmakuBtn: TextView
    private lateinit var panelConvert: View
    private lateinit var panelScan: View
    private lateinit var panelClean: View
    private lateinit var panelDanmaku: View

    // Tab 4: 弹幕爬取与合并
    private lateinit var etDmSource: EditText
    private lateinit var tvDmVideo: TextView
    private lateinit var spDmMode: Spinner
    private lateinit var cbDmExportGallery: CheckBox
    private lateinit var tvDmLog: TextView
    private var pickedDmVideoUri: Uri? = null
    private var pickedDmVideoFile: File? = null
    private var pickedDmVideoName: String = ""

    // Tab 1: 格式转换
    private lateinit var tvSelectedInput: TextView
    private lateinit var etConvertOutName: EditText
    private lateinit var spConvertFormat: Spinner
    private lateinit var cbReencode: CheckBox
    private lateinit var cbExportGalleryAfterConvert: CheckBox
    private lateinit var btnStartConvert: Button
    private lateinit var pbConvert: ProgressBar
    private lateinit var tvConvertLog: TextView
    private var pickedFileForConvert: File? = null
    private var pickedUriForConvert: Uri? = null
    private var pickedDisplayName: String = ""

    // Tab 2: 全机视频扫描与相册导出（与 Tab 3 共享自定义路径 & 文件夹范围筛选组件）
    private lateinit var etScanSearch: EditText
    private lateinit var tvScanSummary: TextView
    private lateinit var spScanExportFmt: Spinner
    private lateinit var scanListContainer: LinearLayout
    private var btnSortScan: Button? = null
    private var scanSortMode = 0 // 0=最新, 1=最早, 2=名称, 3=体积
    private val allScannedVideos = mutableListOf<ScannedVideoItem>()
    private var activePathInputForDialog: EditText? = null
    private var selectedScanScopePath: String = "" // "" = 全机+自定义路径；非空 = 仅扫描该指定目录
    private val scopeButtons = mutableListOf<Button>()

    // Tab 3: 缓存与多余分片清理
    private lateinit var tvCacheSummary: TextView
    private lateinit var cbCleanAppCache: CheckBox
    private lateinit var cbCleanRedundantSegs: CheckBox
    private lateinit var cbCleanAllSegs: CheckBox
    private var cleanLocalListContainer: LinearLayout? = null
    private var tvCleanLocalHeader: TextView? = null

    private val formats = listOf("mp4", "mkv", "mov", "ts", "flv", "webm", "avi", "gif", "mp3", "m4a", "aac", "flac")
    private val mergeConvertFormats = listOf("mp4", "mkv", "mov", "ts", "flv", "webm", "avi", "mp3", "m4a")
    private val exportFormats = listOf("original" to "保持原格式直接导出", "mp4" to "转为标准 MP4 并导出相册", "mkv" to "转为 MKV", "mov" to "转为 MOV")

    private val pickMediaLauncher = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) {
            pickedUriForConvert = uri
            pickedFileForConvert = null
            pickedDisplayName = queryDisplayName(uri) ?: "selected_media_${System.currentTimeMillis()}"
            tvSelectedInput.text = "已选文件：$pickedDisplayName"
            if (::etConvertOutName.isInitialized) {
                etConvertOutName.setText(pickedDisplayName.substringBeforeLast('.').ifBlank { pickedDisplayName })
            }
        }
    }

    private val pickDmVideoLauncher = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) {
            pickedDmVideoUri = uri
            pickedDmVideoFile = null
            pickedDmVideoName = queryDisplayName(uri) ?: "video_${System.currentTimeMillis()}.mp4"
            if (::tvDmVideo.isInitialized) tvDmVideo.text = "已选视频：$pickedDmVideoName"
        }
    }

    private val pickDmSubLauncher = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) {
            val name = queryDisplayName(uri) ?: "danmaku.xml"
            val tmp = File(cacheDir, "picked_dm_$name")
            try {
                contentResolver.openInputStream(uri)?.use { inp -> tmp.outputStream().use { inp.copyTo(it) } }
                if (::etDmSource.isInitialized) etDmSource.setText(tmp.absolutePath)
            } catch (_: Throwable) {}
        }
    }

    private val pickScanDirLauncher = registerForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri ->
        if (uri != null) {
            val resolved = resolveTreeUriToFilePath(uri)
            if (resolved.isNotBlank()) {
                activePathInputForDialog?.setText(resolved)
            } else {
                Toast.makeText(this, "无法直接转换该 SAF 目录路径，请手动输入 /storage/emulated/0/... 路径", Toast.LENGTH_LONG).show()
            }
        }
    }

    private fun resolveTreeUriToFilePath(uri: Uri): String {
        val docId = try {
            android.provider.DocumentsContract.getTreeDocumentId(uri)
        } catch (_: Throwable) { "" }
        if (docId.startsWith("raw:")) return docId.removePrefix("raw:")
        val extRoot = try { android.os.Environment.getExternalStorageDirectory().absolutePath } catch (_: Throwable) { "/storage/emulated/0" }
        if (docId.startsWith("primary:")) {
            val rel = docId.removePrefix("primary:").trimStart('/')
            return if (rel.isEmpty()) extRoot else "$extRoot/$rel"
        }
        if (docId.contains(':')) {
            val vol = docId.substringBefore(':')
            val rel = docId.substringAfter(':').trimStart('/')
            val sdDir = File("/storage/$vol")
            if (sdDir.exists()) return if (rel.isEmpty()) sdDir.absolutePath else "${sdDir.absolutePath}/$rel"
        }
        return ""
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        AppConfig.init(this)
        TaskManager.init(this)
        buildUi()
        val initTab = intent.getIntExtra("initial_tab", 0)
        switchTab(initTab)
        refreshCacheScan()
    }

    override fun onDestroy() {
        scope.cancel()
        super.onDestroy()
    }

    private fun buildUi() {
        val pal = ThemeManager.current()
        rootContainer = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(pal.bgMain)
        }
        setContentView(rootContainer)
        ViewCompat.setOnApplyWindowInsetsListener(rootContainer) { v, insets ->
            val sys = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
            v.setPadding(sys.left, sys.top, sys.right, sys.bottom)
            insets
        }

        // Top Bar
        val topBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setBackgroundColor(pal.bgPanel)
            setPadding(20, 18, 24, 18)
        }
        val btnBack = ImageButton(this).apply {
            setImageResource(R.drawable.ic_back)
            setColorFilter(pal.textPrimary)
            setBackgroundColor(android.graphics.Color.TRANSPARENT)
            setPadding(12, 12, 12, 12)
            setOnClickListener { finish() }
        }
        topBar.addView(btnBack, LinearLayout.LayoutParams(96, 96))
        topBar.addView(TextView(this).apply {
            text = "手机端多媒体工具箱"
            textSize = 17f
            setTypeface(null, android.graphics.Typeface.BOLD)
            setTextColor(pal.textPrimary)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = 12 }
        })
        rootContainer.addView(topBar)

        // Tabs Row
        val tabRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            setBackgroundColor(pal.bgPanel)
            setPadding(16, 6, 16, 14)
        }
        fun makeTab(label: String): TextView = TextView(this).apply {
            text = label
            textSize = 13f
            gravity = Gravity.CENTER
            setPadding(12, 18, 12, 18)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply {
                marginStart = 6
                marginEnd = 6
            }
        }
        tabConvertBtn = makeTab("格式转换")
        tabScanBtn = makeTab("扫全机")
        tabCleanBtn = makeTab("缓存/分片")
        tabDanmakuBtn = makeTab("弹幕合并")
        tabConvertBtn.setOnClickListener { switchTab(0) }
        tabScanBtn.setOnClickListener { switchTab(1) }
        tabCleanBtn.setOnClickListener { switchTab(2) }
        tabDanmakuBtn.setOnClickListener { switchTab(3) }
        tabRow.addView(tabConvertBtn)
        tabRow.addView(tabScanBtn)
        tabRow.addView(tabCleanBtn)
        tabRow.addView(tabDanmakuBtn)
        rootContainer.addView(tabRow)

        val contentFrame = FrameLayout(this).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f)
        }
        panelConvert = buildConvertPanel(pal)
        panelScan = buildScanPanel(pal)
        panelClean = buildCleanPanel(pal)
        panelDanmaku = buildDanmakuPanel(pal)
        contentFrame.addView(panelConvert)
        contentFrame.addView(panelScan)
        contentFrame.addView(panelClean)
        contentFrame.addView(panelDanmaku)
        rootContainer.addView(contentFrame)
        ThemeManager.applyTheme(this, rootContainer)
        // 保留顶部栏和面板在自定义壁纸模式下的通透层次
        if (ThemeManager.hasCustomBackground()) {
            topBar.setBackgroundColor(android.graphics.Color.argb(235, android.graphics.Color.red(pal.bgPanel), android.graphics.Color.green(pal.bgPanel), android.graphics.Color.blue(pal.bgPanel)))
            tabRow.setBackgroundColor(android.graphics.Color.argb(235, android.graphics.Color.red(pal.bgPanel), android.graphics.Color.green(pal.bgPanel), android.graphics.Color.blue(pal.bgPanel)))
        }
    }

    private fun switchTab(idx: Int) {
        val pal = ThemeManager.current()
        panelConvert.visibility = if (idx == 0) View.VISIBLE else View.GONE
        panelScan.visibility = if (idx == 1) View.VISIBLE else View.GONE
        panelClean.visibility = if (idx == 2) View.VISIBLE else View.GONE
        panelDanmaku.visibility = if (idx == 3) View.VISIBLE else View.GONE

        listOf(tabConvertBtn, tabScanBtn, tabCleanBtn, tabDanmakuBtn).forEachIndexed { i, tv ->
            val active = i == idx
            tv.background = ThemeManager.makeRoundedBg(
                if (active) pal.accent else pal.bgInput,
                10f,
                if (active) pal.accent else pal.border,
                1f,
                this
            )
            tv.setTextColor(if (active) ThemeManager.contrastOn(pal.accent) else pal.textSecondary)
            tv.setTypeface(null, if (active) android.graphics.Typeface.BOLD else android.graphics.Typeface.NORMAL)
        }
        if (idx == 1 && allScannedVideos.isEmpty()) {
            scanPhoneVideosWithPermission()
        } else if (idx == 2) {
            refreshCacheScan()
        }
    }

    private fun buildConvertPanel(pal: ThemePalette): View {
        val sv = ScrollView(this)
        val col = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(28, 24, 28, 32)
        }
        sv.addView(col)

        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = ThemeManager.makeRoundedBg(pal.bgCard, 12f, pal.border, 1f, this@ToolboxActivity)
            setPadding(28, 24, 28, 24)
        }
        card.addView(TextView(this).apply {
            text = "内置 FFmpeg 音视频格式转换 (支持手机全盘媒体)"
            textSize = 14.5f
            setTypeface(null, android.graphics.Typeface.BOLD)
            setTextColor(pal.accent)
        })
        tvSelectedInput = TextView(this).apply {
            text = "尚未选择输入文件（可从系统文件管理器或扫描列表中选取）"
            textSize = 12.5f
            setTextColor(pal.textSecondary)
            setPadding(0, 16, 0, 16)
        }
        card.addView(tvSelectedInput)

        val pickRow = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        val btnPickSystem = Button(this).apply {
            text = "选择手机文件..."
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, this@ToolboxActivity)
            setTextColor(pal.textPrimary)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = 10 }
            setOnClickListener { pickMediaLauncher.launch(arrayOf("video/*", "audio/*", "*/*")) }
        }
        val btnPickFromScan = Button(this).apply {
            text = "从已扫描视频中选"
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, this@ToolboxActivity)
            setTextColor(pal.accent)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            setOnClickListener { switchTab(1) }
        }
        pickRow.addView(btnPickSystem)
        pickRow.addView(btnPickFromScan)
        card.addView(pickRow)

        card.addView(TextView(this).apply {
            text = "输出文件名（可同时重命名，不含扩展名）："
            textSize = 12.5f
            setTextColor(pal.textPrimary)
            setPadding(0, 18, 0, 8)
        })
        etConvertOutName = EditText(this).apply {
            hint = "留空则默认沿用原文件名"
            setTextColor(pal.textPrimary)
            setHintTextColor(pal.textMuted)
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, this@ToolboxActivity)
            setPadding(20, 14, 20, 14)
            textSize = 12.5f
        }
        card.addView(etConvertOutName)

        card.addView(TextView(this).apply {
            text = "目标输出格式："
            textSize = 12.5f
            setTextColor(pal.textPrimary)
            setPadding(0, 16, 0, 8)
        })
        spConvertFormat = Spinner(this).apply {
            adapter = ThemeManager.makeThemedSpinnerAdapter(this@ToolboxActivity, formats.map { it.uppercase() }, pal)
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, this@ToolboxActivity)
        }
        card.addView(spConvertFormat)

        cbReencode = CheckBox(this).apply {
            text = "启用 H.264 + AAC 兼容重编码（部分容器不兼容无损封装时勾选）"
            setTextColor(pal.textPrimary)
            isChecked = false
        }
        ThemeManager.styleCheckBox(cbReencode)
        card.addView(cbReencode)

        cbExportGalleryAfterConvert = CheckBox(this).apply {
            text = "转换完成后自动导出到系统相册 (Movies/StarStream)"
            setTextColor(pal.textPrimary)
            isChecked = true
        }
        ThemeManager.styleCheckBox(cbExportGalleryAfterConvert)
        card.addView(cbExportGalleryAfterConvert)

        btnStartConvert = Button(this).apply {
            text = "开始转换格式"
            background = ThemeManager.makeRoundedBg(pal.accent, 10f, pal.accent, 1f, this@ToolboxActivity)
            setTextColor(ThemeManager.contrastOn(pal.accent))
            setTypeface(null, android.graphics.Typeface.BOLD)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = 20 }
            setOnClickListener { runConvertTask() }
        }
        card.addView(btnStartConvert)

        pbConvert = ProgressBar(this).apply {
            visibility = View.GONE
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                gravity = Gravity.CENTER_HORIZONTAL
                topMargin = 16
            }
        }
        card.addView(pbConvert)

        tvConvertLog = TextView(this).apply {
            text = ""
            textSize = 11.5f
            setTextColor(pal.textSecondary)
            setPadding(0, 14, 0, 0)
        }
        card.addView(tvConvertLog)
        col.addView(card)
        return sv
    }

    private fun runConvertTask() {
        val targetFmt = formats.getOrNull(spConvertFormat.selectedItemPosition) ?: "mp4"
        val reencode = cbReencode.isChecked
        val exportGal = cbExportGalleryAfterConvert.isChecked
        if (pickedFileForConvert == null && pickedUriForConvert == null) {
            Toast.makeText(this, "请先选择需要转换的视频或音频文件", Toast.LENGTH_SHORT).show()
            return
        }
        btnStartConvert.isEnabled = false
        pbConvert.visibility = View.VISIBLE
        tvConvertLog.text = "正在准备源文件并启动 FFmpeg 引擎..."

        scope.launch(Dispatchers.IO) {
            var tmpInput: File? = null
            try {
                val srcFile = if (pickedFileForConvert != null && pickedFileForConvert!!.exists()) {
                    pickedFileForConvert!!
                } else {
                    val uri = pickedUriForConvert!!
                    val ext = pickedDisplayName.substringAfterLast('.', "mp4").ifBlank { "mp4" }
                    val f = File(cacheDir, "tb_in_${System.currentTimeMillis()}.$ext")
                    contentResolver.openInputStream(uri)?.use { inp ->
                        FileOutputStream(f).use { fos -> inp.copyTo(fos) }
                    }
                    tmpInput = f
                    f
                }
                val origStem = (pickedDisplayName.ifBlank { srcFile.name }).substringBeforeLast('.').ifBlank { "converted" }
                val typedName = withContext(Dispatchers.Main) { etConvertOutName.text.toString().trim() }
                val customStem = SegmentCacheHelper.sanitizeFileName(
                    typedName.substringBeforeLast('.').ifBlank { origStem }
                )
                val outDir = File(getExternalFilesDir(null), "downloads/Converted").apply { mkdirs() }
                var outFile = File(outDir, "$customStem.$targetFmt")
                var dupIdx = 1
                while (outFile.exists() && outFile.canonicalPath != srcFile.canonicalPath) {
                    outFile = File(outDir, "${customStem}_$dupIdx.$targetFmt")
                    dupIdx++
                }

                val ok = AndroidMediaMuxer.convertFileFormat(srcFile, targetFmt, outFile, reencode = reencode) { line ->
                    scope.launch(Dispatchers.Main) { tvConvertLog.text = line }
                }
                if (!ok) {
                    withContext(Dispatchers.Main) {
                        pbConvert.visibility = View.GONE
                        btnStartConvert.isEnabled = true
                        tvConvertLog.text = "转换失败，请尝试勾选「兼容重编码」后重试。"
                    }
                    return@launch
                }

                var galInfo = ""
                if (exportGal) {
                    val (exOk, exPath) = AndroidMediaMuxer.exportVideoToSystemGallery(this@ToolboxActivity, outFile, targetFormat = "")
                    galInfo = if (exOk) "\n已同步导出到系统相册: $exPath" else "\n导出相册提示: $exPath"
                }
                withContext(Dispatchers.Main) {
                    pbConvert.visibility = View.GONE
                    btnStartConvert.isEnabled = true
                    tvConvertLog.text = "转换成功！\n输出位置: ${outFile.absolutePath}$galInfo"
                    Toast.makeText(this@ToolboxActivity, "格式转换完成！", Toast.LENGTH_SHORT).show()
                }
            } catch (e: Exception) {
                withContext(Dispatchers.Main) {
                    pbConvert.visibility = View.GONE
                    btnStartConvert.isEnabled = true
                    tvConvertLog.text = "转换异常: ${e.message}"
                }
            } finally {
                tmpInput?.delete()
            }
        }
    }

    private fun buildScanPanel(pal: ThemePalette): View {
        val col = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(24, 16, 24, 20)
        }

        val topRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        etScanSearch = EditText(this).apply {
            hint = "搜索文件名/格式(mkv/flv/ts)/来源..."
            setTextColor(pal.textPrimary)
            setHintTextColor(pal.textMuted)
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, this@ToolboxActivity)
            setPadding(20, 14, 20, 14)
            textSize = 12.5f
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = 8 }
            addTextChangedListener(object : TextWatcher {
                override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {}
                override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) { renderScannedList() }
                override fun afterTextChanged(s: Editable?) {}
            })
        }
        val btnRescan = Button(this).apply {
            text = "全局扫描"
            ThemeManager.styleCompactButton(this, pal.bgInput, pal.accent, pal.border, 8f, 11.5f, 12f, 9f, 38f)
            setOnClickListener { scanPhoneVideosWithPermission() }
        }
        topRow.addView(etScanSearch)
        topRow.addView(btnRescan)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            val btnPerm = Button(this).apply {
                text = if (android.os.Environment.isExternalStorageManager()) "已全盘" else "全盘权限"
                ThemeManager.styleCompactButton(this, pal.bgInput, pal.textPrimary, pal.border, 8f, 11.5f, 12f, 9f, 38f)
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { marginStart = 6 }
                setOnClickListener {
                    if (android.os.Environment.isExternalStorageManager()) {
                        Toast.makeText(this@ToolboxActivity, "已具备全部文件访问权限，可直接全局扫描所有浏览器下载与缓存目录", Toast.LENGTH_SHORT).show()
                        scanPhoneVideosWithPermission()
                    } else {
                        try {
                            startActivity(Intent(android.provider.Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION, Uri.parse("package:$packageName")))
                        } catch (_: Throwable) {
                            try {
                                startActivity(Intent(android.provider.Settings.ACTION_MANAGE_ALL_FILES_ACCESS_PERMISSION))
                            } catch (_: Throwable) {}
                        }
                    }
                }
            }
            topRow.addView(btnPerm)
        }
        col.addView(topRow)

        // 复用组件：扫描范围 / 自定义路径管理栏（与缓存清理/分片扫描页共用同一套组件与路径库）
        col.addView(createSharedScanScopeBar(pal))

        tvScanSummary = TextView(this).apply {
            text = "点击「全局扫描」或选择「指定文件夹」查找全格式视频、缓存及自定义目录媒体"
            textSize = 11.5f
            setTextColor(pal.textSecondary)
            setPadding(0, 8, 0, 8)
        }
        col.addView(tvScanSummary)

        val actBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, 0, 0, 8)
        }
        val actBtnLp = { tail: Boolean ->
            LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply {
                if (!tail) marginEnd = 6
            }
        }
        actBar.addView(Button(this).apply {
            text = "全选"
            ThemeManager.styleCompactButton(this, pal.bgInput, pal.textPrimary, pal.border, 8f, 11.5f, 6f, 8f, 36f)
            layoutParams = actBtnLp(false)
            setOnClickListener {
                allScannedVideos.forEach { it.selected = true }
                renderScannedList()
            }
        })
        actBar.addView(Button(this).apply {
            text = "全不选"
            ThemeManager.styleCompactButton(this, pal.bgInput, pal.textSecondary, pal.border, 8f, 11.5f, 6f, 8f, 36f)
            layoutParams = actBtnLp(false)
            setOnClickListener {
                allScannedVideos.forEach { it.selected = false }
                renderScannedList()
            }
        })
        val sortLabels = arrayOf("时间↓(最新)", "时间↑(最早)", "名称(A-Z)", "体积(大→小)")
        btnSortScan = Button(this).apply {
            text = "排序:最新"
            ThemeManager.styleCompactButton(this, pal.bgInput, pal.textPrimary, pal.border, 8f, 11.5f, 6f, 8f, 36f)
            layoutParams = actBtnLp(false)
            setOnClickListener {
                ThemeManager.dialogBuilder(this@ToolboxActivity)
                    .setTitle("选择视频排序方式")
                    .setSingleChoiceItems(sortLabels, scanSortMode) { dlg, which ->
                        scanSortMode = which
                        text = when (which) {
                            1 -> "排序:最早"
                            2 -> "排序:名称"
                            3 -> "排序:体积"
                            else -> "排序:最新"
                        }
                        renderScannedList()
                        dlg.dismiss()
                    }
                    .setNegativeButton("取消", null)
                    .show()
            }
        }
        actBar.addView(btnSortScan)
        actBar.addView(Button(this).apply {
            text = "按路径扫"
            ThemeManager.styleCompactButton(this, pal.bgInput, pal.accent, pal.border, 8f, 11.5f, 6f, 8f, 36f)
            layoutParams = actBtnLp(true)
            setOnClickListener { showPathScannerDialog("") }
        })
        col.addView(actBar)

        spScanExportFmt = Spinner(this).apply {
            adapter = ThemeManager.makeThemedSpinnerAdapter(this@ToolboxActivity, exportFormats.map { it.second }, pal)
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, this@ToolboxActivity)
            minimumHeight = ThemeManager.dp(this@ToolboxActivity, 36f)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = 8 }
        }
        col.addView(spScanExportFmt)

        val sv = ScrollView(this).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f)
        }
        scanListContainer = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
        }
        sv.addView(scanListContainer)
        col.addView(sv)

        val btnExport = Button(this).apply {
            text = "转换并导出选中视频到手机相册"
            background = ThemeManager.makeRoundedBg(pal.accent, 10f, pal.accent, 1f, this@ToolboxActivity)
            setTextColor(ThemeManager.contrastOn(pal.accent))
            setTypeface(null, android.graphics.Typeface.BOLD)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = 10 }
            setOnClickListener { exportSelectedToGallery() }
        }
        col.addView(btnExport)
        return col
    }

    private fun scanPhoneVideosWithPermission() {
        val perm = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            Manifest.permission.READ_MEDIA_VIDEO
        } else {
            Manifest.permission.READ_EXTERNAL_STORAGE
        }
        if (ContextCompat.checkSelfPermission(this, perm) != PackageManager.PERMISSION_GRANTED) {
            ActivityCompat.requestPermissions(this, arrayOf(perm), 2001)
        }
        performVideoScan()
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == 2001) {
            performVideoScan()
        }
    }

    private fun performVideoScan() {
        tvScanSummary.text = "正在全局扫描手机全格式视频、应用缓存及浏览器下载目录..."
        scope.launch(Dispatchers.IO) {
            val found = mutableListOf<ScannedVideoItem>()
            val seenPaths = HashSet<String>()
            val videoExts = setOf(
                "mp4", "mkv", "ts", "m2ts", "mts", "flv", "f4v", "mov", "webm",
                "avi", "m4v", "3gp", "3g2", "wmv", "asf", "rmvb", "rm", "mpg",
                "mpeg", "vob", "m4s", "ogv", "divx", "mxf", "dat", "trp", "tp"
            )

            fun addFileIfMatch(f: File, label: String, isSegCache: Boolean = false) {
                if (found.size >= 1000 || !f.isFile) return
                val ext = f.extension.lowercase()
                if (ext !in videoExts) return
                val sz = f.length()
                // 过滤损坏空包；在分片临时目录里保留合并文件与较大独立视频缓存(>512KB)或标准容器(>16KB)
                val minBytes = if (isSegCache && (ext == "ts" || ext == "m4s") && !f.name.startsWith("combined", true)) {
                    512L * 1024L
                } else {
                    16L * 1024L
                }
                if (sz < minBytes) return
                val abs = try { f.canonicalPath } catch (_: Throwable) { f.absolutePath }
                if (!seenPaths.add(abs)) return
                found.add(
                    ScannedVideoItem(
                        title = f.name,
                        path = abs,
                        contentUri = "",
                        sizeBytes = sz,
                        durationMs = 0L,
                        ext = ext,
                        sourceLabel = label,
                        lastModifiedMs = f.lastModified()
                    )
                )
            }

            fun walkDirBounded(dir: File, label: String, maxDepth: Int = 6, isSegCache: Boolean = false) {
                if (!dir.exists() || !dir.isDirectory || found.size >= 1000) return
                try {
                    dir.walkTopDown()
                        .maxDepth(maxDepth)
                        .onEnter { sub ->
                            val n = sub.name.lowercase()
                            n != ".thumbnails" && n != ".git"
                        }
                        .forEach { f ->
                            if (found.size >= 1000) return@forEach
                            val segHint = isSegCache || f.parentFile?.name?.startsWith("vid_", true) == true || f.absolutePath.contains("Temp_Segments", true)
                            addFileIfMatch(f, label, segHint)
                        }
                } catch (_: Throwable) {}
            }

            if (selectedScanScopePath.isNotBlank()) {
                val scopeDir = File(selectedScanScopePath)
                walkDirBounded(scopeDir, "指定文件夹:${scopeDir.name}", 7, scopeDir.name.contains("cache", true))
            } else {
                // 0. 优先扫描用户自行添加的自定义扫描路径
                for (customPath in AppConfig.getCustomScanPaths()) {
                    val d = File(customPath)
                    if (d.exists() && d.isDirectory) {
                        walkDirBounded(d, "自定义路径:${d.name}", 6, customPath.contains("cache", true))
                    }
                }

                // 1. 扫描星流内部下载目录、filesDir 及内置缓存目录 (cacheDir / externalCacheDir)
                getExternalFilesDir(null)?.let { walkDirBounded(it, "星流内置目录", 6, false) }
                walkDirBounded(filesDir, "星流应用目录", 5, false)
                walkDirBounded(cacheDir, "星流视频缓存", 6, true)
                externalCacheDir?.let { walkDirBounded(it, "星流外部缓存", 6, true) }

                // 2. 直接扫描常见浏览器下载/缓存目录及公共下载/影视目录 (涵盖 Chrome/Edge/QQ/UC/夸克/Via/微信/QQ 等)
                val extRoot = try { android.os.Environment.getExternalStorageDirectory() } catch (_: Throwable) { File("/storage/emulated/0") }
                val scanTargets = listOf(
                    File(extRoot, "Download") to "Download/浏览器下载",
                    File(extRoot, "Downloads") to "Download/浏览器下载",
                    File(extRoot, "Movies") to "本地影视目录",
                    File(extRoot, "DCIM") to "相册/相机目录",
                    File(extRoot, "Video") to "本地视频目录",
                    File(extRoot, "QQBrowser") to "QQ浏览器",
                    File(extRoot, "UCDownloads") to "UC浏览器",
                    File(extRoot, "Quark") to "夸克浏览器",
                    File(extRoot, "Via") to "Via浏览器",
                    File(extRoot, "Alook") to "Alook浏览器",
                    File(extRoot, "Browser") to "系统浏览器",
                    File(extRoot, "360Browser") to "360浏览器",
                    File(extRoot, "sogou") to "搜狗浏览器",
                    File(extRoot, "BaiduNetdisk") to "百度网盘",
                    File(extRoot, "Android/media/com.tencent.mm") to "微信视频缓存",
                    File(extRoot, "Android/media/com.tencent.mobileqq") to "QQ视频缓存",
                    File(extRoot, "Android/data/com.android.chrome/files/Download") to "Chrome下载",
                    File(extRoot, "Android/data/com.microsoft.emmx/files/Download") to "Edge下载",
                    File(extRoot, "Android/data/com.UCMobile") to "UC缓存/下载",
                    File(extRoot, "Android/data/com.quark.browser") to "夸克缓存/下载",
                    File(extRoot, "Android/data/com.tencent.mtt") to "QQ浏览器缓存"
                )
                for ((dir, label) in scanTargets) {
                    if (found.size >= 1000) break
                    val isCacheTarget = label.contains("缓存")
                    walkDirBounded(dir, label, 6, isCacheTarget)
                }

                // 3. 扫描手机媒体库 MediaStore.Video（系统索引视频）
                try {
                    val proj = arrayOf(
                        MediaStore.Video.Media._ID,
                        MediaStore.Video.Media.DISPLAY_NAME,
                        MediaStore.Video.Media.SIZE,
                        MediaStore.Video.Media.DURATION,
                        MediaStore.Video.Media.DATA,
                        MediaStore.Video.Media.DATE_MODIFIED
                    )
                    contentResolver.query(
                        MediaStore.Video.Media.EXTERNAL_CONTENT_URI,
                        proj,
                        null,
                        null,
                        "${MediaStore.Video.Media.DATE_MODIFIED} DESC"
                    )?.use { c ->
                        val idCol = c.getColumnIndexOrThrow(MediaStore.Video.Media._ID)
                        val nameCol = c.getColumnIndexOrThrow(MediaStore.Video.Media.DISPLAY_NAME)
                        val szCol = c.getColumnIndexOrThrow(MediaStore.Video.Media.SIZE)
                        val durCol = c.getColumnIndexOrThrow(MediaStore.Video.Media.DURATION)
                        val dataCol = c.getColumnIndex(MediaStore.Video.Media.DATA)
                        val modCol = c.getColumnIndex(MediaStore.Video.Media.DATE_MODIFIED)
                        while (c.moveToNext() && found.size < 1000) {
                            val id = c.getLong(idCol)
                            val name = c.getString(nameCol) ?: "video_$id.mp4"
                            val sz = c.getLong(szCol)
                            if (sz < 16L * 1024L) continue
                            val dur = c.getLong(durCol)
                            val rawPath = if (dataCol >= 0) c.getString(dataCol) ?: "" else ""
                            val modMs = if (modCol >= 0) c.getLong(modCol) * 1000L else File(rawPath).takeIf { rawPath.isNotEmpty() }?.lastModified() ?: 0L
                            val canonical = if (rawPath.isNotEmpty()) try { File(rawPath).canonicalPath } catch (_: Throwable) { rawPath } else ""
                            if (canonical.isNotEmpty() && !seenPaths.add(canonical)) continue
                            val cUri = Uri.withAppendedPath(MediaStore.Video.Media.EXTERNAL_CONTENT_URI, id.toString()).toString()
                            found.add(
                                ScannedVideoItem(
                                    title = name,
                                    path = rawPath,
                                    contentUri = cUri,
                                    sizeBytes = sz,
                                    durationMs = dur,
                                    ext = name.substringAfterLast('.', "mp4").lowercase(),
                                    sourceLabel = if (rawPath.contains("/Movies/StarStream", true)) "相册(StarStream)" else "系统媒体库",
                                    lastModifiedMs = modMs
                                )
                            )
                        }
                    }
                } catch (_: Throwable) {}

                // 4. 扫描 MediaStore.Files 全格式文件索引（捕获 FLV/TS/RMVB/MKV/WEBM/AVI/M4S/WMV 等未被系统当成标准相册的视频与浏览器下载）
                try {
                    val filesUri = MediaStore.Files.getContentUri("external")
                    val proj = arrayOf(
                        MediaStore.Files.FileColumns._ID,
                        MediaStore.Files.FileColumns.DISPLAY_NAME,
                        MediaStore.Files.FileColumns.SIZE,
                        MediaStore.Files.FileColumns.MIME_TYPE,
                        MediaStore.Files.FileColumns.DATA,
                        MediaStore.Files.FileColumns.DATE_MODIFIED
                    )
                    contentResolver.query(
                        filesUri,
                        proj,
                        "${MediaStore.Files.FileColumns.SIZE} > ?",
                        arrayOf((16 * 1024).toString()),
                        "${MediaStore.Files.FileColumns.DATE_MODIFIED} DESC"
                    )?.use { c ->
                        val idCol = c.getColumnIndexOrThrow(MediaStore.Files.FileColumns._ID)
                        val nameCol = c.getColumnIndex(MediaStore.Files.FileColumns.DISPLAY_NAME)
                        val szCol = c.getColumnIndexOrThrow(MediaStore.Files.FileColumns.SIZE)
                        val mimeCol = c.getColumnIndex(MediaStore.Files.FileColumns.MIME_TYPE)
                        val dataCol = c.getColumnIndex(MediaStore.Files.FileColumns.DATA)
                        val modCol = c.getColumnIndex(MediaStore.Files.FileColumns.DATE_MODIFIED)
                        var inspected = 0
                        while (c.moveToNext() && found.size < 1000 && inspected < 4500) {
                            inspected++
                            val rawPath = if (dataCol >= 0) c.getString(dataCol) ?: "" else ""
                            val disp = if (nameCol >= 0) c.getString(nameCol) ?: "" else ""
                            val name = disp.ifBlank { File(rawPath).name }
                            val ext = name.substringAfterLast('.', "").lowercase()
                            val mime = if (mimeCol >= 0) (c.getString(mimeCol) ?: "").lowercase() else ""
                            if (!mime.startsWith("video/") && ext !in videoExts) continue
                            val canonical = if (rawPath.isNotEmpty()) try { File(rawPath).canonicalPath } catch (_: Throwable) { rawPath } else ""
                            if (canonical.isNotEmpty() && !seenPaths.add(canonical)) continue
                            val id = c.getLong(idCol)
                            val sz = c.getLong(szCol)
                            val modMs = if (modCol >= 0) c.getLong(modCol) * 1000L else File(rawPath).takeIf { rawPath.isNotEmpty() }?.lastModified() ?: 0L
                            val srcLabel = when {
                                rawPath.contains("cache", true) -> "手机缓存目录"
                                rawPath.contains("Download", true) || rawPath.contains("Browser", true) || rawPath.contains("Quark", true) || rawPath.contains("UC", true) -> "浏览器/下载目录"
                                else -> "全盘文件索引"
                            }
                            val cUri = Uri.withAppendedPath(filesUri, id.toString()).toString()
                            found.add(
                                ScannedVideoItem(
                                    title = name.ifBlank { "video_$id.${ext.ifBlank { "mp4" }}" },
                                    path = rawPath,
                                    contentUri = cUri,
                                    sizeBytes = sz,
                                    durationMs = 0L,
                                    ext = ext.ifBlank { mime.substringAfter("/", "mp4") },
                                    sourceLabel = srcLabel,
                                    lastModifiedMs = modMs
                                )
                            )
                        }
                    }
                } catch (_: Throwable) {}
            }

            found.sortByDescending { it.lastModifiedMs }

            withContext(Dispatchers.Main) {
                allScannedVideos.clear()
                allScannedVideos.addAll(found)
                val extCount = found.map { it.ext.uppercase() }.distinct().size
                val scopeDesc = if (selectedScanScopePath.isNotBlank()) "指定目录 (${File(selectedScanScopePath).name})" else "全局 + 自定义路径"
                tvScanSummary.text = "[$scopeDesc] 共扫描到 ${found.size} 个视频文件（$extCount 种格式）"
                renderScannedList()
            }
        }
    }

    private fun renderScannedList() {
        val pal = ThemeManager.current()
        scanListContainer.removeAllViews()
        val kw = etScanSearch.text.toString().trim().lowercase()
        val filtered = if (kw.isEmpty()) allScannedVideos else allScannedVideos.filter {
            it.title.lowercase().contains(kw) || it.path.lowercase().contains(kw) ||
                it.ext.lowercase().contains(kw) || it.sourceLabel.lowercase().contains(kw)
        }
        val shown = when (scanSortMode) {
            1 -> filtered.sortedWith(compareBy<ScannedVideoItem> { if (it.lastModifiedMs > 0L) it.lastModifiedMs else Long.MAX_VALUE }.thenBy { it.title.lowercase() })
            2 -> filtered.sortedBy { it.title.lowercase() }
            3 -> filtered.sortedByDescending { it.sizeBytes }
            else -> filtered.sortedWith(compareByDescending<ScannedVideoItem> { it.lastModifiedMs }.thenByDescending { it.sizeBytes })
        }
        if (shown.isEmpty()) {
            scanListContainer.addView(TextView(this).apply {
                text = "暂无匹配的视频文件"
                setTextColor(pal.textMuted)
                setPadding(16, 36, 16, 36)
                gravity = Gravity.CENTER
            })
            return
        }
        val timeFmt = SimpleDateFormat("MM-dd HH:mm", Locale.getDefault())
        for (item in shown.take(300)) {
            val row = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                background = ThemeManager.makeRoundedBg(pal.bgCard, 10f, pal.border, 1f, this@ToolboxActivity)
                setPadding(16, 12, 14, 12)
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = 10 }
            }
            val cb = CheckBox(this).apply {
                isChecked = item.selected
                setOnCheckedChangeListener { _, checked -> item.selected = checked }
            }
            ThemeManager.styleCheckBox(cb)
            row.addView(cb)

            val info = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = 8; marginEnd = 8 }
            }
            info.addView(TextView(this).apply {
                text = item.title
                textSize = 12.5f
                setTypeface(null, android.graphics.Typeface.BOLD)
                setTextColor(pal.textPrimary)
                maxLines = 2
            })
            val mb = String.format("%.2f MB", item.sizeBytes / (1024.0 * 1024.0))
            val durStr = if (item.durationMs > 0) " · ${formatDurationLabel(item.durationMs)}" else ""
            val tStr = if (item.lastModifiedMs > 0L) " · ${timeFmt.format(Date(item.lastModifiedMs))}" else ""
            info.addView(TextView(this).apply {
                text = "${item.sourceLabel} · ${item.ext.uppercase()} · $mb$durStr$tStr"
                textSize = 11f
                setTextColor(pal.textSecondary)
            })
            row.addView(info)

            val btnCol = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
            }
            val btnW = ThemeManager.dp(this, 50f)
            val btnProps = Button(this).apply {
                text = "属性"
                ThemeManager.styleCompactButton(this, pal.bgInput, pal.textPrimary, pal.border, 7f, 11f, 6f, 7f, 34f)
                layoutParams = LinearLayout.LayoutParams(btnW, ViewGroup.LayoutParams.WRAP_CONTENT).apply { marginEnd = 4 }
                setOnClickListener { showVideoPropertiesDialog(item) }
            }
            val btnPreview = Button(this).apply {
                text = "预览"
                ThemeManager.styleCompactButton(this, pal.bgInput, pal.textPrimary, pal.border, 7f, 11f, 6f, 7f, 34f)
                layoutParams = LinearLayout.LayoutParams(btnW, ViewGroup.LayoutParams.WRAP_CONTENT).apply { marginEnd = 4 }
                setOnClickListener { previewScannedVideo(item) }
            }
            val btnToConv = Button(this).apply {
                text = "转换"
                ThemeManager.styleCompactButton(this, pal.bgInput, pal.accent, pal.border, 7f, 11f, 6f, 7f, 34f)
                layoutParams = LinearLayout.LayoutParams(btnW, ViewGroup.LayoutParams.WRAP_CONTENT)
                setOnClickListener { openItemInConverter(item) }
            }
            btnCol.addView(btnProps)
            btnCol.addView(btnPreview)
            btnCol.addView(btnToConv)
            row.addView(btnCol)
            scanListContainer.addView(row)
        }
    }

    private fun formatDurationLabel(ms: Long): String {
        if (ms <= 0L) return "未知"
        val tot = ms / 1000L
        val h = tot / 3600L
        val m = (tot % 3600L) / 60L
        val s = tot % 60L
        return if (h > 0) String.format("%d:%02d:%02d", h, m, s) else String.format("%02d:%02d", m, s)
    }

    private fun showVideoPropertiesDialog(item: ScannedVideoItem) {
        val pal = ThemeManager.current()
        val timeFmt = SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.getDefault())
        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(36, 22, 36, 16)
        }
        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = ThemeManager.makeRoundedBg(pal.bgCard, 10f, pal.border, 1f, this@ToolboxActivity)
            setPadding(24, 18, 24, 18)
        }
        val locText = item.path.ifBlank { item.contentUri }
        val sizeMb = String.format("%.2f MB", item.sizeBytes / (1024.0 * 1024.0))
        val modStr = if (item.lastModifiedMs > 0L) timeFmt.format(Date(item.lastModifiedMs)) else "未知"
        val tvProps = TextView(this).apply {
            text = "文件名称：${item.title}\n" +
                "文件格式：${item.ext.uppercase()}\n" +
                "文件大小：$sizeMb (${item.sizeBytes} 字节)\n" +
                "下载/修改时间：$modStr\n" +
                "视频时长：${if (item.durationMs > 0L) formatDurationLabel(item.durationMs) else "正在读取媒体信息..."}\n" +
                "来源分类：${item.sourceLabel}\n" +
                "文件位置：$locText"
            textSize = 12.5f
            setTextColor(pal.textPrimary)
            setLineSpacing(6f, 1f)
            setTextIsSelectable(true)
        }
        card.addView(tvProps)
        box.addView(card)

        val actRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = 14 }
        }
        actRow.addView(Button(this).apply {
            text = "复制路径"
            ThemeManager.styleCompactButton(this, pal.bgInput, pal.textPrimary, pal.border, 8f, 11.5f, 8f, 8f, 36f)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = 6 }
            setOnClickListener {
                val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                cm.setPrimaryClip(ClipData.newPlainText("path", locText))
                Toast.makeText(this@ToolboxActivity, "已复制文件位置", Toast.LENGTH_SHORT).show()
            }
        })
        val parentDir = item.path.takeIf { it.isNotBlank() }?.let { File(it).parentFile?.absolutePath }.orEmpty()
        if (parentDir.isNotBlank()) {
            actRow.addView(Button(this).apply {
                text = "扫所在目录分片"
                ThemeManager.styleCompactButton(this, pal.bgInput, pal.accent, pal.border, 8f, 11.5f, 8f, 8f, 36f)
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.3f)
                setOnClickListener { showPathScannerDialog(parentDir) }
            })
        }
        box.addView(actRow)

        scope.launch(Dispatchers.IO) {
            var durMs = item.durationMs
            var resText = ""
            val mmr = MediaMetadataRetriever()
            try {
                if (item.path.isNotBlank() && File(item.path).exists()) {
                    mmr.setDataSource(item.path)
                } else if (item.contentUri.isNotBlank()) {
                    mmr.setDataSource(this@ToolboxActivity, Uri.parse(item.contentUri))
                }
                if (durMs <= 0L) {
                    durMs = mmr.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)?.toLongOrNull() ?: 0L
                }
                val w = mmr.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_WIDTH).orEmpty()
                val h = mmr.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_HEIGHT).orEmpty()
                if (w.isNotBlank() && h.isNotBlank()) resText = "${w}x${h}"
            } catch (_: Throwable) {
            } finally {
                try { mmr.release() } catch (_: Throwable) {}
            }
            withContext(Dispatchers.Main) {
                val resLine = if (resText.isNotEmpty()) "\n分辨率：$resText" else ""
                tvProps.text = "文件名称：${item.title}\n" +
                    "文件格式：${item.ext.uppercase()}\n" +
                    "文件大小：$sizeMb (${item.sizeBytes} 字节)\n" +
                    "下载/修改时间：$modStr\n" +
                    "视频时长：${formatDurationLabel(durMs)}$resLine\n" +
                    "来源分类：${item.sourceLabel}\n" +
                    "文件位置：$locText"
            }
        }

        ThemeManager.dialogBuilder(this)
            .setTitle("视频详细属性")
            .setView(box)
            .setPositiveButton("预览播放") { _, _ -> previewScannedVideo(item) }
            .setNeutralButton("格式转换") { _, _ -> openItemInConverter(item) }
            .setNegativeButton("关闭", null)
            .show()
    }

    private fun openItemInConverter(item: ScannedVideoItem) {
        if (item.path.isNotBlank() && File(item.path).exists()) {
            pickedFileForConvert = File(item.path)
            pickedUriForConvert = null
        } else if (item.contentUri.isNotBlank()) {
            pickedUriForConvert = Uri.parse(item.contentUri)
            pickedFileForConvert = null
        }
        pickedDisplayName = item.title
        tvSelectedInput.text = "已选文件：${item.title}"
        if (::etConvertOutName.isInitialized) {
            etConvertOutName.setText(item.title.substringBeforeLast('.').ifBlank { item.title })
        }
        switchTab(0)
    }

    private fun refreshAllScopeButtonsText() {
        val count = AppConfig.getCustomScanPaths().size
        val lbl = if (selectedScanScopePath.isBlank()) {
            "扫描范围: 全机+自定义($count)"
        } else {
            "仅目录: ${File(selectedScanScopePath).name}"
        }
        scopeButtons.forEach { it.text = lbl }
    }

    /**
     * 缓存组件与全局扫片共用的「指定文件夹范围 + 自定义扫描路径管理」控制栏
     */
    private fun createSharedScanScopeBar(pal: ThemePalette): LinearLayout {
        val row = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, 8, 0, 4)
        }
        val btnScope = Button(this).apply {
            ThemeManager.styleCompactButton(this, pal.bgInput, pal.textPrimary, pal.border, 8f, 11.2f, 8f, 8f, 34f)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.3f).apply { marginEnd = 6 }
            setOnClickListener { showScanScopeAndPathsDialog() }
        }
        scopeButtons.add(btnScope)
        val btnAdd = Button(this).apply {
            text = "+ 添加扫描路径"
            ThemeManager.styleCompactButton(this, pal.bgInput, pal.accent, pal.border, 8f, 11.2f, 8f, 8f, 34f)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            setOnClickListener { showAddScanPathDialog() }
        }
        row.addView(btnScope)
        row.addView(btnAdd)
        refreshAllScopeButtonsText()
        return row
    }

    private fun showAddScanPathDialog(onAdded: (() -> Unit)? = null) {
        val pal = ThemeManager.current()
        val extRoot = try { android.os.Environment.getExternalStorageDirectory().absolutePath } catch (_: Throwable) { "/storage/emulated/0" }
        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(32, 20, 32, 10)
        }
        val etPath = EditText(this).apply {
            setText("$extRoot/Download")
            hint = "输入或选择手机目录路径 (如 $extRoot/Quark)"
            setTextColor(pal.textPrimary)
            setHintTextColor(pal.textMuted)
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, this@ToolboxActivity)
            setPadding(18, 12, 18, 12)
            textSize = 12f
        }
        activePathInputForDialog = etPath
        box.addView(etPath, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = 8 })
        box.addView(Button(this).apply {
            text = "从系统文件夹中选择..."
            ThemeManager.styleCompactButton(this, pal.bgInput, pal.accent, pal.border, 8f, 11.5f, 10f, 8f, 36f)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = 8 }
            setOnClickListener { pickScanDirLauncher.launch(null) }
        })
        val cbSetScopeNow = CheckBox(this).apply {
            text = "添加后立即仅在该指定文件夹下扫描（全局扫描/缓存共用）"
            isChecked = false
            textSize = 12f
        }
        ThemeManager.styleCheckBox(cbSetScopeNow, pal)
        box.addView(cbSetScopeNow)

        ThemeManager.dialogBuilder(this)
            .setTitle("添加自定义扫描路径")
            .setView(box)
            .setPositiveButton("添加并刷新") { _, _ ->
                val raw = etPath.text.toString().trim()
                val dir = File(raw)
                if (raw.isBlank() || !dir.exists() || !dir.isDirectory) {
                    Toast.makeText(this, "目录不存在或无权访问：$raw", Toast.LENGTH_SHORT).show()
                    return@setPositiveButton
                }
                AppConfig.addCustomScanPath(dir.absolutePath)
                if (cbSetScopeNow.isChecked) {
                    selectedScanScopePath = dir.absolutePath
                }
                refreshAllScopeButtonsText()
                performVideoScan()
                refreshCacheScan()
                onAdded?.invoke()
                Toast.makeText(this, "已添加扫描路径：${dir.absolutePath}", Toast.LENGTH_SHORT).show()
            }
            .setNegativeButton("取消", null)
            .setOnDismissListener { activePathInputForDialog = null }
            .show()
    }

    private fun showScanScopeAndPathsDialog() {
        val pal = ThemeManager.current()
        val sv = ScrollView(this)
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(30, 18, 30, 18)
        }
        sv.addView(root)
        val tvCur = TextView(this).apply {
            text = if (selectedScanScopePath.isBlank()) "当前扫描范围：全机默认路径 + 所有自定义路径"
            else "当前已限定仅扫描目录：\n$selectedScanScopePath"
            textSize = 12f
            setTextColor(pal.accent)
            setPadding(0, 0, 0, 10)
        }
        root.addView(tvCur)

        val listBox = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        root.addView(listBox)

        fun renderScopeList(dlgRef: androidx.appcompat.app.AlertDialog?) {
            listBox.removeAllViews()
            listBox.addView(Button(this).apply {
                text = if (selectedScanScopePath.isBlank()) "✓ 全机视频 + 全部自定义路径（当前）" else "切换为：全机视频 + 全部自定义路径"
                ThemeManager.styleCompactButton(this, pal.bgCard, if (selectedScanScopePath.isBlank()) pal.accent else pal.textPrimary, pal.border, 8f, 12f, 10f, 9f, 38f)
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = 8 }
                setOnClickListener {
                    selectedScanScopePath = ""
                    refreshAllScopeButtonsText()
                    performVideoScan()
                    refreshCacheScan()
                    dlgRef?.dismiss()
                }
            })

            val extRoot = try { android.os.Environment.getExternalStorageDirectory().absolutePath } catch (_: Throwable) { "/storage/emulated/0" }
            val builtIn = listOf(
                SegmentCacheHelper.getTempSegmentsRoot(this).absolutePath to "星流分片缓存目录",
                "$extRoot/Download" to "系统 Download 目录",
                "$extRoot/QQBrowser" to "QQ 浏览器目录",
                "$extRoot/UCDownloads" to "UC 浏览器下载",
                "$extRoot/Quark" to "夸克目录"
            )
            val customPaths = AppConfig.getCustomScanPaths()
            listBox.addView(TextView(this).apply {
                text = "自定义扫描路径（${customPaths.size} 个 · 点“设为范围”可指定文件夹下扫描）："
                textSize = 11.5f
                setTextColor(pal.textSecondary)
                setPadding(0, 6, 0, 6)
            })
            if (customPaths.isEmpty()) {
                listBox.addView(TextView(this).apply {
                    text = "暂无自定义路径，点下方「新增扫描路径」即可添加"
                    textSize = 11.5f
                    setTextColor(pal.textMuted)
                    setPadding(0, 4, 0, 8)
                })
            }
            for (cp in customPaths) {
                val r = LinearLayout(this).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                    background = ThemeManager.makeRoundedBg(pal.bgPanel, 8f, pal.border, 1f, this@ToolboxActivity)
                    setPadding(12, 8, 10, 8)
                    layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = 6 }
                }
                val isSel = selectedScanScopePath == cp
                r.addView(TextView(this).apply {
                    text = "${if (isSel) "✓ " else ""}$cp"
                    textSize = 11.5f
                    setTextColor(if (isSel) pal.accent else pal.textPrimary)
                    layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = 6 }
                })
                r.addView(Button(this).apply {
                    text = "设为范围"
                    ThemeManager.styleCompactButton(this, pal.bgInput, pal.accent, pal.border, 6f, 10.5f, 8f, 6f, 32f)
                    layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { marginEnd = 4 }
                    setOnClickListener {
                        selectedScanScopePath = cp
                        refreshAllScopeButtonsText()
                        performVideoScan()
                        refreshCacheScan()
                        dlgRef?.dismiss()
                    }
                })
                r.addView(Button(this).apply {
                    text = "删"
                    ThemeManager.styleCompactButton(this, pal.bgInput, Color.parseColor("#F87171"), pal.border, 6f, 10.5f, 8f, 6f, 32f)
                    setOnClickListener {
                        AppConfig.removeCustomScanPath(cp)
                        if (selectedScanScopePath == cp) selectedScanScopePath = ""
                        refreshAllScopeButtonsText()
                        renderScopeList(dlgRef)
                    }
                })
                listBox.addView(r)
            }

            listBox.addView(TextView(this).apply {
                text = "常用内置目录快速指定："
                textSize = 11.5f
                setTextColor(pal.textSecondary)
                setPadding(0, 8, 0, 6)
            })
            for ((bp, bLbl) in builtIn) {
                listBox.addView(Button(this).apply {
                    val isSel = selectedScanScopePath == bp
                    text = "${if (isSel) "✓ " else ""}仅扫 $bLbl ($bp)"
                    ThemeManager.styleCompactButton(this, pal.bgInput, if (isSel) pal.accent else pal.textSecondary, pal.border, 7f, 11f, 8f, 7f, 34f)
                    layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = 6 }
                    setOnClickListener {
                        selectedScanScopePath = bp
                        refreshAllScopeButtonsText()
                        performVideoScan()
                        refreshCacheScan()
                        dlgRef?.dismiss()
                    }
                })
            }
        }

        val dlg = ThemeManager.dialogBuilder(this)
            .setTitle("扫描范围与自定义路径（全机/缓存共用）")
            .setView(sv)
            .setNeutralButton("新增扫描路径") { _, _ -> showAddScanPathDialog() }
            .setPositiveButton("关闭", null)
            .create()
        renderScopeList(dlg)
        dlg.show()
    }

    /**
     * 复用合并配置弹窗：支持重命名输出文件名 + 设置合并后的目标格式一键转换 + 加密分片先解密再合并
     */
    private fun promptMergeFragmentDialog(
        titleHint: String,
        targetFile: File,
        isEncrypted: Boolean,
        onDone: (Boolean, String, File?) -> Unit
    ) {
        val pal = ThemeManager.current()
        val defaultOutName = SegmentCacheHelper.sanitizeFileName(
            SegmentCacheHelper.stripSegmentSuffix(titleHint.substringBeforeLast('.').ifBlank { targetFile.nameWithoutExtension })
        )
        val panel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(34, 20, 34, 10)
        }
        panel.addView(TextView(this).apply {
            text = if (isEncrypted) "检测到 AES-128 加密或密钥：将先自动解密再合并并转为所选格式" else "合并分片并按选定格式一键封装输出"
            textSize = 12f
            setTextColor(if (isEncrypted) Color.parseColor("#FBBF24") else pal.textSecondary)
            setPadding(0, 0, 0, 10)
        })
        panel.addView(TextView(this).apply {
            text = "输出文件名（可重命名，不含后缀）："
            textSize = 12f
            setTextColor(pal.textPrimary)
            setPadding(0, 0, 0, 6)
        })
        val etOutName = EditText(this).apply {
            setText(defaultOutName)
            hint = "输入合并后的文件名"
            setTextColor(pal.textPrimary)
            setHintTextColor(pal.textMuted)
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, this@ToolboxActivity)
            setPadding(20, 14, 20, 14)
            textSize = 12.5f
        }
        panel.addView(etOutName, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = 10 })

        panel.addView(TextView(this).apply {
            text = "合并后目标格式（一键转换）："
            textSize = 12f
            setTextColor(pal.textPrimary)
            setPadding(0, 0, 0, 6)
        })
        val spFmt = Spinner(this).apply {
            adapter = ThemeManager.makeThemedSpinnerAdapter(this@ToolboxActivity, mergeConvertFormats.map { it.uppercase() }, pal)
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, this@ToolboxActivity)
        }
        panel.addView(spFmt, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = 10 })

        val cbTranscode = CheckBox(this).apply {
            text = "启用 H.264/AAC 兼容转码封装（防破损花屏）"
            isChecked = true
            textSize = 12f
        }
        ThemeManager.styleCheckBox(cbTranscode, pal)
        panel.addView(cbTranscode)

        ThemeManager.dialogBuilder(this)
            .setTitle("分片合并设置（格式转换与重命名）")
            .setView(panel)
            .setPositiveButton("开始合并并转换") { _, _ ->
                val rawName = etOutName.text.toString().trim().ifBlank { defaultOutName }
                val fmt = mergeConvertFormats.getOrNull(spFmt.selectedItemPosition) ?: "mp4"
                Toast.makeText(this, "正在处理合并并输出 ${fmt.uppercase()}...", Toast.LENGTH_SHORT).show()
                scope.launch(Dispatchers.IO) {
                    val (ok, msg, outF) = SegmentCacheHelper.mergeLocalDirectoryOrM3u8ToMp4(
                        context = this@ToolboxActivity,
                        target = targetFile,
                        outputName = rawName,
                        transcodeMp4 = cbTranscode.isChecked,
                        targetFormat = fmt
                    )
                    withContext(Dispatchers.Main) {
                        Toast.makeText(this@ToolboxActivity, msg, Toast.LENGTH_LONG).show()
                        if (ok && outF != null) {
                            allScannedVideos.add(0, ScannedVideoItem(outF.name, outF.absolutePath, "", outF.length(), 0L, fmt, "合并转换输出", outF.lastModified()))
                            renderScannedList()
                        }
                        onDone(ok, msg, outF)
                    }
                }
            }
            .setNegativeButton("取消", null)
            .show()
    }

    private fun showPathScannerDialog(initialPath: String = "") {
        val pal = ThemeManager.current()
        val extRoot = try { android.os.Environment.getExternalStorageDirectory().absolutePath } catch (_: Throwable) { "/storage/emulated/0" }
        val sv = ScrollView(this)
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(30, 20, 30, 20)
        }
        sv.addView(root)

        val etDir = EditText(this).apply {
            setText(initialPath.ifBlank { "$extRoot/Download" })
            hint = "输入手机目录路径 (如 $extRoot/Download)"
            setTextColor(pal.textPrimary)
            setHintTextColor(pal.textMuted)
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, this@ToolboxActivity)
            setPadding(18, 12, 18, 12)
            textSize = 12f
        }
        activePathInputForDialog = etDir
        root.addView(etDir, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = 8 })

        val presetRow = HorizontalScrollView(this).apply { isHorizontalScrollBarEnabled = false }
        val presetIn = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        val presets = listOf(
            "Download" to "$extRoot/Download",
            "星流缓存" to SegmentCacheHelper.getTempSegmentsRoot(this).absolutePath,
            "QQ浏览器" to "$extRoot/QQBrowser",
            "UC下载" to "$extRoot/UCDownloads",
            "夸克" to "$extRoot/Quark",
            "Movies" to "$extRoot/Movies"
        )
        for ((lbl, pPath) in presets) {
            presetIn.addView(Button(this).apply {
                text = lbl
                ThemeManager.styleCompactButton(this, pal.bgInput, pal.textSecondary, pal.border, 7f, 11f, 8f, 6f, 32f)
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { marginEnd = 6 }
                setOnClickListener { etDir.setText(pPath) }
            })
        }
        presetRow.addView(presetIn)
        root.addView(presetRow, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = 8 })

        val btnRow = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        val btnPick = Button(this).apply {
            text = "系统目录选择器"
            ThemeManager.styleCompactButton(this, pal.bgInput, pal.textPrimary, pal.border, 8f, 11.5f, 8f, 9f, 36f)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = 6 }
            setOnClickListener { pickScanDirLauncher.launch(null) }
        }
        val btnGo = Button(this).apply {
            text = "扫描该路径(含分片/M3U8)"
            ThemeManager.styleCompactButton(this, pal.accent, ThemeManager.contrastOn(pal.accent), pal.accent, 8f, 11.5f, 8f, 9f, 36f)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.3f)
        }
        btnRow.addView(btnPick)
        btnRow.addView(btnGo)
        root.addView(btnRow)

        val tvStatus = TextView(this).apply {
            text = "选择或输入目录后点击扫描；若目录含本地 .m3u8 或加密/明文分片，可一键先解密再合并为 MP4。"
            textSize = 11.5f
            setTextColor(pal.textSecondary)
            setPadding(0, 10, 0, 8)
        }
        root.addView(tvStatus)

        val resBox = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        root.addView(resBox)

        fun runDirScan() {
            val dirPath = etDir.text.toString().trim()
            val dir = File(dirPath)
            if (!dir.exists() || !dir.isDirectory) {
                tvStatus.text = "路径不存在或不是文件夹：$dirPath"
                return
            }
            tvStatus.text = "正在扫描 $dirPath ..."
            resBox.removeAllViews()
            scope.launch(Dispatchers.IO) {
                val cands = SegmentCacheHelper.inspectFolderForCandidates(dir, "指定路径", 6)
                val videoExts = setOf("mp4", "mkv", "ts", "m4s", "flv", "mov", "webm", "avi", "m4v", "3gp", "wmv", "rmvb")
                val vids = mutableListOf<ScannedVideoItem>()
                try {
                    dir.walkTopDown().maxDepth(5).forEach { f ->
                        if (f.isFile && f.extension.lowercase() in videoExts && f.length() >= 16 * 1024 && vids.size < 120) {
                            vids.add(
                                ScannedVideoItem(
                                    title = f.name,
                                    path = f.absolutePath,
                                    contentUri = "",
                                    sizeBytes = f.length(),
                                    durationMs = 0L,
                                    ext = f.extension.lowercase(),
                                    sourceLabel = "路径扫描:${dir.name}",
                                    lastModifiedMs = f.lastModified()
                                )
                            )
                        }
                    }
                } catch (_: Throwable) {}

                withContext(Dispatchers.Main) {
                    resBox.removeAllViews()
                    tvStatus.text = "扫描完成：发现 ${cands.size} 组 M3U8/分片集，${vids.size} 个媒体文件"
                    cands.forEach { c ->
                        val card = LinearLayout(this@ToolboxActivity).apply {
                            orientation = LinearLayout.HORIZONTAL
                            gravity = Gravity.CENTER_VERTICAL
                            background = ThemeManager.makeRoundedBg(pal.bgCard, 8f, pal.border, 1f, this@ToolboxActivity)
                            setPadding(14, 10, 14, 10)
                            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = 8 }
                        }
                        val encTag = if (c.isEncrypted) "[AES-128加密]" else "[分片/M3U8]"
                        val mb = String.format("%.2f MB", c.totalBytes / (1024.0 * 1024.0))
                        card.addView(TextView(this@ToolboxActivity).apply {
                            text = "$encTag ${c.title}\n${c.segCount} 片 · $mb\n${c.pathFile.absolutePath}"
                            textSize = 11f
                            setTextColor(if (c.isEncrypted) Color.parseColor("#FBBF24") else pal.textPrimary)
                            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = 8 }
                        })
                        card.addView(Button(this@ToolboxActivity).apply {
                            text = if (c.isEncrypted) "解密合并/转格式" else "合并/转格式"
                            ThemeManager.styleCompactButton(this, pal.accent, ThemeManager.contrastOn(pal.accent), pal.accent, 7f, 11f, 8f, 7f, 34f)
                            setOnClickListener {
                                promptMergeFragmentDialog(c.title, c.pathFile, c.isEncrypted) { _, msg, _ ->
                                    tvStatus.text = msg
                                }
                            }
                        })
                        resBox.addView(card)
                    }
                    vids.forEach { v ->
                        val card = LinearLayout(this@ToolboxActivity).apply {
                            orientation = LinearLayout.HORIZONTAL
                            gravity = Gravity.CENTER_VERTICAL
                            background = ThemeManager.makeRoundedBg(pal.bgPanel, 8f, pal.border, 1f, this@ToolboxActivity)
                            setPadding(14, 10, 14, 10)
                            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = 6 }
                        }
                        val mb = String.format("%.2f MB", v.sizeBytes / (1024.0 * 1024.0))
                        card.addView(TextView(this@ToolboxActivity).apply {
                            text = "${v.title}\n${v.ext.uppercase()} · $mb"
                            textSize = 11.5f
                            setTextColor(pal.textPrimary)
                            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = 6 }
                        })
                        card.addView(Button(this@ToolboxActivity).apply {
                            text = "属性"
                            ThemeManager.styleCompactButton(this, pal.bgInput, pal.textPrimary, pal.border, 7f, 11f, 8f, 7f, 34f)
                            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { marginEnd = 4 }
                            setOnClickListener { showVideoPropertiesDialog(v) }
                        })
                        card.addView(Button(this@ToolboxActivity).apply {
                            text = "预览"
                            ThemeManager.styleCompactButton(this, pal.bgInput, pal.accent, pal.border, 7f, 11f, 8f, 7f, 34f)
                            setOnClickListener { previewScannedVideo(v) }
                        })
                        resBox.addView(card)
                    }
                }
            }
        }

        btnGo.setOnClickListener { runDirScan() }
        if (initialPath.isNotBlank()) runDirScan()

        ThemeManager.dialogBuilder(this)
            .setTitle("按文件地址扫描视频与加密分片")
            .setView(sv)
            .setNeutralButton("设为常驻并按此目录扫描") { _, _ ->
                val dp = etDir.text.toString().trim()
                val d = File(dp)
                activePathInputForDialog = null
                if (d.exists() && d.isDirectory) {
                    AppConfig.addCustomScanPath(d.absolutePath)
                    selectedScanScopePath = d.absolutePath
                    refreshAllScopeButtonsText()
                    performVideoScan()
                    refreshCacheScan()
                    Toast.makeText(this, "已保存路径并限定扫描：${d.absolutePath}", Toast.LENGTH_SHORT).show()
                }
            }
            .setPositiveButton("完成") { _, _ -> activePathInputForDialog = null }
            .setOnDismissListener { activePathInputForDialog = null }
            .show()
    }

    private fun previewScannedVideo(item: ScannedVideoItem) {
        val playTarget = when {
            item.contentUri.isNotBlank() -> item.contentUri
            item.path.isNotBlank() && File(item.path).exists() -> Uri.fromFile(File(item.path)).toString()
            else -> ""
        }
        if (playTarget.isBlank()) {
            Toast.makeText(this, "无法定位该视频文件位置", Toast.LENGTH_SHORT).show()
            return
        }
        try {
            val intent = Intent(this, PlayerActivity::class.java)
                .putExtra("play_url", playTarget)
                .putExtra("title", item.title)
            startActivity(intent)
        } catch (e: Throwable) {
            Toast.makeText(this, "启动预览失败: ${e.message}", Toast.LENGTH_SHORT).show()
        }
    }

    private fun exportSelectedToGallery() {
        val selected = allScannedVideos.filter { it.selected }
        if (selected.isEmpty()) {
            Toast.makeText(this, "请先勾选要导出到相册的视频文件", Toast.LENGTH_SHORT).show()
            return
        }
        val targetFmt = exportFormats.getOrNull(spScanExportFmt.selectedItemPosition)?.first ?: "original"
        tvScanSummary.text = "正在导出 ${selected.size} 个视频到系统相册..."

        scope.launch(Dispatchers.IO) {
            var okCount = 0
            var failCount = 0
            for (item in selected) {
                var tmpCopy: File? = null
                try {
                    val srcFile = if (item.path.isNotBlank() && File(item.path).exists()) {
                        File(item.path)
                    } else if (item.contentUri.isNotBlank()) {
                        val f = File(cacheDir, "scan_exp_${System.currentTimeMillis()}.${item.ext.ifBlank { "mp4" }}")
                        contentResolver.openInputStream(Uri.parse(item.contentUri))?.use { inp ->
                            FileOutputStream(f).use { fos -> inp.copyTo(fos) }
                        }
                        tmpCopy = f
                        f
                    } else null
                    if (srcFile == null || !srcFile.exists()) {
                        failCount++
                        continue
                    }
                    val (ok, _) = AndroidMediaMuxer.exportVideoToSystemGallery(
                        this@ToolboxActivity, srcFile, targetFormat = targetFmt
                    )
                    if (ok) okCount++ else failCount++
                } catch (_: Exception) {
                    failCount++
                } finally {
                    tmpCopy?.delete()
                }
            }
            withContext(Dispatchers.Main) {
                tvScanSummary.text = "相册导出完成：成功 $okCount 个，失败 $failCount 个 (位置: Movies/StarStream)"
                Toast.makeText(this@ToolboxActivity, "已成功导出 $okCount 个视频到相册", Toast.LENGTH_LONG).show()
            }
        }
    }

    private fun buildDanmakuPanel(pal: ThemePalette): View {
        val sv = ScrollView(this)
        val col = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(28, 24, 28, 32)
        }
        sv.addView(col)

        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = ThemeManager.makeRoundedBg(pal.bgCard, 12f, pal.border, 1f, this@ToolboxActivity)
            setPadding(28, 24, 28, 24)
        }
        card.addView(TextView(this).apply {
            text = "爬取视频现有弹幕 & 合并到视频"
            textSize = 15f
            setTypeface(null, android.graphics.Typeface.BOLD)
            setTextColor(pal.textPrimary)
        })
        card.addView(TextView(this).apply {
            text = "原生支持 B站 (BV/av/ep/ss/CID)、AcFun、DPlayer JSON 与本地 XML/ASS 字幕文件，可使用内置 FFmpeg 硬压烧录 MP4 或无损封装 MKV。"
            textSize = 11.5f
            setTextColor(pal.textMuted)
            setPadding(0, 6, 0, 14)
        })

        val presetDmSrc = intent.getStringExtra("preset_danmaku_source").orEmpty()
        val presetVidPath = intent.getStringExtra("preset_video_path").orEmpty()
        if (presetVidPath.isNotBlank() && File(presetVidPath).isFile) {
            pickedDmVideoFile = File(presetVidPath)
            pickedDmVideoName = File(presetVidPath).name
        }

        etDmSource = EditText(this).apply {
            hint = "输入 B站/AcFun 链接、BV号、CID 或选择本地 XML/ASS"
            setText(presetDmSrc)
            setTextColor(pal.textPrimary)
            setHintTextColor(pal.textMuted)
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, this@ToolboxActivity)
            setPadding(20, 16, 20, 16)
            textSize = 12.5f
        }
        card.addView(etDmSource)

        val rowPickSub = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = 10 }
        }
        rowPickSub.addView(Button(this).apply {
            text = "选择本地 XML/ASS"
            ThemeManager.styleCompactButton(this, pal.bgInput, pal.textPrimary, pal.border, 8f, 12f, 10f, 8f, 38f)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = 8 }
            setOnClickListener { pickDmSubLauncher.launch(arrayOf("*/*")) }
        })
        rowPickSub.addView(Button(this).apply {
            text = "仅爬取导出 ASS+XML"
            ThemeManager.styleCompactButton(this, pal.bgInput, pal.accent, pal.border, 8f, 12f, 10f, 8f, 38f)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            setOnClickListener { runDanmakuCrawlOnly() }
        })
        card.addView(rowPickSub)

        tvDmVideo = TextView(this).apply {
            text = if (pickedDmVideoName.isNotBlank()) "已选视频：$pickedDmVideoName" else "未选择要合并的本地视频文件"
            textSize = 12.5f
            setTextColor(pal.textSecondary)
            setPadding(0, 16, 0, 8)
        }
        card.addView(tvDmVideo)

        card.addView(Button(this).apply {
            text = "选择手机里的视频文件"
            ThemeManager.styleCompactButton(this, pal.bgInput, pal.textPrimary, pal.border, 8f, 12.5f, 14f, 10f, 40f)
            setOnClickListener { pickDmVideoLauncher.launch(arrayOf("video/*")) }
        })

        card.addView(TextView(this).apply {
            text = "合并模式："
            textSize = 12f
            setTextColor(pal.textSecondary)
            setPadding(0, 14, 0, 6)
        })
        spDmMode = Spinner(this).apply {
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, this@ToolboxActivity)
            adapter = ThemeManager.makeThemedSpinnerAdapter(
                this@ToolboxActivity,
                listOf("硬压烧录 MP4 (所有手机/相册播放器直接可见)", "无损封装 MKV (极速无需重编码，支持开关弹幕轨)"),
                pal
            )
        }
        card.addView(spDmMode)

        cbDmExportGallery = CheckBox(this).apply {
            text = "合并完成后同时导出到手机系统相册"
            isChecked = true
            ThemeManager.styleCheckBox(this, pal)
        }
        card.addView(cbDmExportGallery)

        card.addView(Button(this).apply {
            text = "一键爬取弹幕并合并到视频"
            ThemeManager.styleCompactButton(this, pal.accent, ThemeManager.contrastOn(pal.accent), pal.accent, 8f, 13.5f, 14f, 12f, 44f)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = 14 }
            setOnClickListener { runDanmakuMerge() }
        })

        tvDmLog = TextView(this).apply {
            text = "等待操作..."
            textSize = 11.5f
            setTextColor(pal.textMuted)
            setPadding(0, 14, 0, 0)
        }
        card.addView(tvDmLog)
        col.addView(card)
        return sv
    }

    private fun runDanmakuCrawlOnly() {
        val src = etDmSource.text.toString().trim()
        if (src.isEmpty()) {
            Toast.makeText(this, "请先输入视频链接、BV号或选择本地 XML", Toast.LENGTH_SHORT).show()
            return
        }
        tvDmLog.text = "正在爬取现有弹幕..."
        scope.launch(Dispatchers.IO) {
            try {
                val res = DanmakuEngine.crawlAuto(src)
                if (res.items.isEmpty()) error("未获取到弹幕数据")
                val safe = res.title.replace(Regex("[\\\\/*?:\"<>|]"), "_").ifBlank { "danmaku" }
                val outDir = File(cacheDir, "danmaku_out").apply { mkdirs() }
                val xmlF = DanmakuEngine.saveXml(res.items, File(outDir, "$safe.xml"))
                val assF = DanmakuEngine.convertToAss(res.items, File(outDir, "$safe.ass"))
                val expXml = AndroidMediaMuxer.exportToPublicDownloads(this@ToolboxActivity, xmlF, "Danmaku")
                val expAss = AndroidMediaMuxer.exportToPublicDownloads(this@ToolboxActivity, assF, "Danmaku")
                withContext(Dispatchers.Main) {
                    tvDmLog.text = "成功爬取 ${res.items.size} 条弹幕！\nASS: ${expAss.ifBlank { assF.absolutePath }}\nXML: ${expXml.ifBlank { xmlF.absolutePath }}"
                    Toast.makeText(this@ToolboxActivity, "弹幕已导出至 Downloads/StarStream/Danmaku", Toast.LENGTH_LONG).show()
                }
            } catch (t: Throwable) {
                withContext(Dispatchers.Main) {
                    tvDmLog.text = "爬取失败：${t.message}"
                }
            }
        }
    }

    private fun runDanmakuMerge() {
        val src = etDmSource.text.toString().trim()
        if (src.isEmpty()) {
            Toast.makeText(this, "请先提供弹幕来源", Toast.LENGTH_SHORT).show()
            return
        }
        if (pickedDmVideoFile == null && pickedDmVideoUri == null) {
            Toast.makeText(this, "请先选择要合并的视频文件", Toast.LENGTH_SHORT).show()
            return
        }
        val mode = if (spDmMode.selectedItemPosition == 1) "soft" else "burn"
        val exportGal = cbDmExportGallery.isChecked
        tvDmLog.text = "正在爬取弹幕并调用 FFmpeg 合并渲染，请稍候..."

        scope.launch(Dispatchers.IO) {
            var tmpInput: File? = null
            try {
                val vidFile = pickedDmVideoFile ?: run {
                    val uri = pickedDmVideoUri!!
                    val ext = pickedDmVideoName.substringAfterLast('.', "mp4")
                    val f = File(cacheDir, "dm_src_${System.currentTimeMillis()}.$ext")
                    contentResolver.openInputStream(uri)?.use { inp -> f.outputStream().use { inp.copyTo(it) } }
                    tmpInput = f
                    f
                }
                val workDir = File(cacheDir, "danmaku_work").apply { mkdirs() }
                val dmFile = if (File(src).isFile && src.endsWith(".ass", true)) {
                    File(src)
                } else {
                    val crawl = DanmakuEngine.crawlAuto(src)
                    if (crawl.items.isEmpty()) error("未爬取到弹幕数据")
                    DanmakuEngine.saveXml(crawl.items, File(workDir, "${vidFile.nameWithoutExtension}.xml"))
                    val (vw, vh) = DanmakuEngine.probeVideoResolution(vidFile)
                    DanmakuEngine.convertToAss(crawl.items, File(workDir, "${vidFile.nameWithoutExtension}.ass"), vw, vh)
                }
                val outExt = if (mode == "soft") "mkv" else "mp4"
                val outFile = File(workDir, "${vidFile.nameWithoutExtension}_danmaku.$outExt")
                val ok = DanmakuEngine.mergeWithVideo(this@ToolboxActivity, vidFile, dmFile, outFile, mode = mode)
                if (!ok) error("FFmpeg 弹幕合并失败")

                val pubUri = if (exportGal && outExt == "mp4") {
                    AndroidMediaMuxer.exportVideoToSystemGallery(this@ToolboxActivity, outFile, "original").second
                } else {
                    AndroidMediaMuxer.exportToPublicDownloads(this@ToolboxActivity, outFile, "Danmaku")
                }
                withContext(Dispatchers.Main) {
                    tvDmLog.text = "合并完成！\n输出位置：${pubUri.ifBlank { outFile.absolutePath }}"
                    Toast.makeText(this@ToolboxActivity, "弹幕已成功合并到视频", Toast.LENGTH_LONG).show()
                }
            } catch (t: Throwable) {
                withContext(Dispatchers.Main) {
                    tvDmLog.text = "合并失败：${t.message}"
                }
            } finally {
                tmpInput?.delete()
            }
        }
    }

    private fun buildCleanPanel(pal: ThemePalette): View {
        val sv = ScrollView(this)
        val col = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(28, 24, 28, 32)
        }
        sv.addView(col)

        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = ThemeManager.makeRoundedBg(pal.bgCard, 12f, pal.border, 1f, this@ToolboxActivity)
            setPadding(28, 24, 28, 24)
        }
        card.addView(TextView(this).apply {
            text = "手机端缓存与多余分片清理中心"
            textSize = 15f
            setTypeface(null, android.graphics.Typeface.BOLD)
            setTextColor(pal.accent)
        })
        tvCacheSummary = TextView(this).apply {
            text = "正在扫描缓存与临时分片占用..."
            textSize = 13f
            setTextColor(pal.textPrimary)
            setPadding(0, 18, 0, 18)
        }
        card.addView(tvCacheSummary)

        cbCleanAppCache = CheckBox(this).apply {
            text = "清理应用内部缓存、预览缓冲与临时转换文件"
            setTextColor(pal.textPrimary)
            isChecked = true
        }
        cbCleanRedundantSegs = CheckBox(this).apply {
            text = "删除已完成 / 孤立的多余分片目录（保留正在下载任务的分片）"
            setTextColor(pal.textPrimary)
            isChecked = true
        }
        cbCleanAllSegs = CheckBox(this).apply {
            text = "强制清空所有缓存分片目录（含暂停未合并分片）"
            setTextColor(pal.textSecondary)
            isChecked = false
        }
        ThemeManager.styleCheckBox(cbCleanAppCache)
        ThemeManager.styleCheckBox(cbCleanRedundantSegs)
        ThemeManager.styleCheckBox(cbCleanAllSegs)
        card.addView(cbCleanAppCache)
        card.addView(cbCleanRedundantSegs)
        card.addView(cbCleanAllSegs)

        val btnRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = 20 }
        }
        btnRow.addView(Button(this).apply {
            text = "重新扫描"
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, this@ToolboxActivity)
            setTextColor(pal.textPrimary)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = 10 }
            setOnClickListener { refreshCacheScan() }
        })
        btnRow.addView(Button(this).apply {
            text = "立即清理选中项"
            background = ThemeManager.makeRoundedBg(pal.accent, 8f, pal.accent, 1f, this@ToolboxActivity)
            setTextColor(ThemeManager.contrastOn(pal.accent))
            setTypeface(null, android.graphics.Typeface.BOLD)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.4f)
            setOnClickListener { executeClean() }
        })
        card.addView(btnRow)

        card.addView(Button(this).apply {
            text = "打开星流本地分片管理 (合成 MP4 / 逐目录删除)"
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, this@ToolboxActivity)
            setTextColor(pal.accent)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = 14 }
            setOnClickListener { SegmentPickerDialog.showCachedSegmentsManager(this@ToolboxActivity, scope) }
        })

        card.addView(Button(this).apply {
            text = "指定目录扫描浏览器/外部缓存分片及 M3U8"
            background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, this@ToolboxActivity)
            setTextColor(pal.textPrimary)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = 8 }
            setOnClickListener { showPathScannerDialog("") }
        })

        // 复用同一自定义扫描路径与指定文件夹组件
        card.addView(createSharedScanScopeBar(pal))

        col.addView(card)

        val localCard = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = ThemeManager.makeRoundedBg(pal.bgCard, 12f, pal.border, 1f, this@ToolboxActivity)
            setPadding(24, 20, 24, 20)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = 14 }
        }
        tvCleanLocalHeader = TextView(this).apply {
            text = "全机本地 M3U8 与分片文件列表（支持 AES-128 解密合并 MP4）"
            textSize = 13.5f
            setTypeface(null, android.graphics.Typeface.BOLD)
            setTextColor(pal.textPrimary)
            setPadding(0, 0, 0, 10)
        }
        localCard.addView(tvCleanLocalHeader)
        cleanLocalListContainer = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        localCard.addView(cleanLocalListContainer)
        col.addView(localCard)
        return sv
    }

    private fun refreshCacheScan() {
        val pal = ThemeManager.current()
        scope.launch(Dispatchers.IO) {
            val r = TaskManager.scanAppCacheAndSegments(this@ToolboxActivity)
            val cands = SegmentCacheHelper.scanPhoneFragmentDirsAndM3u8(this@ToolboxActivity, selectedScanScopePath)
            val appMb = String.format("%.2f MB", r.appCacheBytes / (1024.0 * 1024.0))
            val redMb = String.format("%.2f MB", r.redundantSegBytes / (1024.0 * 1024.0))
            val totMb = String.format("%.2f MB", r.totalSegBytes / (1024.0 * 1024.0))
            withContext(Dispatchers.Main) {
                val scopeTag = if (selectedScanScopePath.isBlank()) "全机+自定义" else File(selectedScanScopePath).name
                tvCacheSummary.text =
                    "应用内部缓存：${r.appCacheFiles} 个文件 ($appMb)\n" +
                    "多余/孤立分片目录：${r.redundantSegDirs} 个目录 ($redMb)\n" +
                    "全部分片目录合计：${r.totalSegDirs} 个目录 ($totMb)\n" +
                    "[$scopeTag] 扫描到 M3U8/分片集：${cands.size} 处"

                val box = cleanLocalListContainer ?: return@withContext
                box.removeAllViews()
                tvCleanLocalHeader?.text = "本地 M3U8 与分片 ($scopeTag · ${cands.size} 处 · 支持转格式/重命名)"
                if (cands.isEmpty()) {
                    box.addView(TextView(this@ToolboxActivity).apply {
                        text = "未在常见下载/浏览器/缓存目录发现可合并的 .m3u8 或分片文件"
                        textSize = 12f
                        setTextColor(pal.textMuted)
                        setPadding(4, 8, 4, 8)
                    })
                    return@withContext
                }
                for (c in cands.take(60)) {
                    val row = LinearLayout(this@ToolboxActivity).apply {
                        orientation = LinearLayout.HORIZONTAL
                        gravity = Gravity.CENTER_VERTICAL
                        background = ThemeManager.makeRoundedBg(pal.bgPanel, 8f, pal.border, 1f, this@ToolboxActivity)
                        setPadding(14, 10, 12, 10)
                        layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = 8 }
                    }
                    val badge = when {
                        c.isEncrypted -> "[AES-128加密]"
                        c.kind == "m3u8" -> "[本地M3U8]"
                        else -> "[分片目录]"
                    }
                    val mb = String.format("%.2f MB", c.totalBytes / (1024.0 * 1024.0))
                    row.addView(TextView(this@ToolboxActivity).apply {
                        text = "$badge ${c.title}\n${c.sourceLabel} · ${c.segCount} 片 · $mb\n${c.pathFile.absolutePath}"
                        textSize = 11f
                        setTextColor(if (c.isEncrypted) Color.parseColor("#FBBF24") else pal.textPrimary)
                        layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = 6 }
                    })
                    row.addView(Button(this@ToolboxActivity).apply {
                        text = if (c.isEncrypted) "解密合并" else "合并转换"
                        ThemeManager.styleCompactButton(this, pal.accent, ThemeManager.contrastOn(pal.accent), pal.accent, 7f, 11f, 8f, 7f, 34f)
                        layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { marginEnd = 4 }
                        setOnClickListener {
                            promptMergeFragmentDialog(c.title, c.pathFile, c.isEncrypted) { ok, _, _ ->
                                if (ok) refreshCacheScan()
                            }
                        }
                    })
                    row.addView(Button(this@ToolboxActivity).apply {
                        text = "删除"
                        ThemeManager.styleCompactButton(this, pal.bgInput, Color.parseColor("#F87171"), pal.border, 7f, 11f, 8f, 7f, 34f)
                        setOnClickListener {
                            ThemeManager.dialogBuilder(this@ToolboxActivity)
                                .setTitle("确认删除分片/M3U8")
                                .setMessage("确定删除 ${c.pathFile.absolutePath} 吗？")
                                .setPositiveButton("删除") { _, _ ->
                                    scope.launch(Dispatchers.IO) {
                                        if (c.pathFile.isDirectory) c.pathFile.deleteRecursively() else c.pathFile.delete()
                                        withContext(Dispatchers.Main) { refreshCacheScan() }
                                    }
                                }
                                .setNegativeButton("取消", null)
                                .show()
                        }
                    })
                    box.addView(row)
                }
            }
        }
    }

    private fun executeClean() {
        val cApp = cbCleanAppCache.isChecked
        val cRed = cbCleanRedundantSegs.isChecked
        val cAll = cbCleanAllSegs.isChecked
        if (!cApp && !cRed && !cAll) {
            Toast.makeText(this, "请至少勾选一项要清理的内容", Toast.LENGTH_SHORT).show()
            return
        }
        scope.launch(Dispatchers.IO) {
            val res = TaskManager.cleanAppCacheAndSegments(this@ToolboxActivity, cApp, cRed, cAll)
            val freedMb = String.format("%.2f MB", res.freedBytes / (1024.0 * 1024.0))
            withContext(Dispatchers.Main) {
                Toast.makeText(
                    this@ToolboxActivity,
                    "清理完成：删除 ${res.deletedFiles} 个缓存文件、${res.deletedDirs} 个分片目录，释放 $freedMb",
                    Toast.LENGTH_LONG
                ).show()
                refreshCacheScan()
            }
        }
    }

    private fun queryDisplayName(uri: Uri): String? {
        return try {
            contentResolver.query(uri, arrayOf(MediaStore.MediaColumns.DISPLAY_NAME), null, null, null)?.use { c ->
                if (c.moveToFirst()) c.getString(0) else null
            }
        } catch (_: Exception) {
            null
        }
    }
}
