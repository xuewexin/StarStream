package com.starstream.downloader.ui

import android.content.ContentValues
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.provider.MediaStore
import android.view.View
import android.widget.*
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.documentfile.provider.DocumentFile
import com.starstream.downloader.R
import com.starstream.downloader.core.AppConfig
import com.starstream.downloader.core.TaskManager
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream

class SettingsActivity : AppCompatActivity() {

    private lateinit var rootSettingsView: View
    private lateinit var tvCustomBgStatus: TextView
    private lateinit var tvThemeName: TextView

    private val uaOptions = listOf(
        "native_android" to "本机默认(过CF)",
        "chrome_pc" to "Chrome 桌面",
        "chrome_mobile" to "Chrome 手机",
        "edge_pc" to "Edge 桌面",
        "safari_ios" to "Safari iOS",
        "firefox_pc" to "Firefox 桌面"
    )

    private val engineOptions = listOf(
        "baidu" to "百度",
        "google" to "Google",
        "bing" to "Bing",
        "duckduckgo" to "DuckDuckGo",
        "yandex" to "Yandex"
    )

    private lateinit var tvStoragePath: TextView

    private val pickBgImageLauncher = registerForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        if (uri != null) {
            try {
                val outFile = File(filesDir, "custom_bg.jpg")
                contentResolver.openInputStream(uri)?.use { inp ->
                    FileOutputStream(outFile).use { fos ->
                        inp.copyTo(fos)
                    }
                }
                if (outFile.exists() && outFile.length() > 0) {
                    AppConfig.customBgPath = outFile.absolutePath
                    if (::tvCustomBgStatus.isInitialized) {
                        tvCustomBgStatus.text = "已应用自定义背景图"
                    }
                    if (::rootSettingsView.isInitialized) {
                        ThemeManager.applyTheme(this, rootSettingsView)
                    }
                    Toast.makeText(this, "自定义背景图片已生效", Toast.LENGTH_SHORT).show()
                }
            } catch (e: Exception) {
                Toast.makeText(this, "读取图片失败: ${e.message}", Toast.LENGTH_SHORT).show()
            }
        }
    }

    private val pickFolderLauncher = registerForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri ->
        if (uri != null) {
            try {
                contentResolver.takePersistableUriPermission(
                    uri,
                    Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION
                )
            } catch (_: Exception) {}
            val doc = DocumentFile.fromTreeUri(this, uri)
            val label = doc?.name?.takeIf { it.isNotBlank() } ?: uri.lastPathSegment ?: "已选自定义目录"
            AppConfig.customSaveUri = uri.toString()
            AppConfig.customSaveLabel = label
            tvStoragePath.text = "自定义目录：$label"
            Toast.makeText(this, "已选定存储目录：$label", Toast.LENGTH_SHORT).show()
        }
    }

    private val pickBackupFileLauncher = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) {
            try {
                val raw = contentResolver.openInputStream(uri)?.bufferedReader()?.use { it.readText() } ?: ""
                val root = JSONObject(raw)
                root.optJSONObject("prefs")?.let { AppConfig.importAllPrefsJson(it) }
                val restoredTasks = root.optJSONArray("tasks")?.let { TaskManager.importTasksArray(this, it) } ?: 0
                Toast.makeText(this, "恢复成功！已导入配置与 $restoredTasks 条任务记录", Toast.LENGTH_LONG).show()
                recreate()
            } catch (e: Exception) {
                Toast.makeText(this, "读取备份文件失败: ${e.message}", Toast.LENGTH_LONG).show()
            }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        AppConfig.init(this)
        setContentView(R.layout.activity_settings)

        val root = findViewById<View>(R.id.root_settings_container)
        rootSettingsView = root
        ViewCompat.setOnApplyWindowInsetsListener(root) { v, windowInsets ->
            val insets = windowInsets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
            v.setPadding(insets.left, insets.top, insets.right, insets.bottom)
            windowInsets
        }

        findViewById<View>(R.id.btn_settings_back).setOnClickListener { finish() }

        tvThemeName = findViewById(R.id.tv_setting_theme)
        tvCustomBgStatus = findViewById(R.id.tv_custom_bg_status)
        val tvBgDimLabel = findViewById<TextView>(R.id.tv_bg_dim_label)
        val sbBgDim = findViewById<SeekBar>(R.id.sb_bg_dim)

        fun refreshThemeTexts() {
            val curTheme = ThemeManager.current()
            tvThemeName.text = curTheme.label
            tvCustomBgStatus.text = if (ThemeManager.hasCustomBackground()) "已启用自定义壁纸" else "未设置 (跟随纯色主题)"
            tvBgDimLabel.text = "背景遮罩浓度: ${AppConfig.bgDimPercent}% (保证文字清晰可读)"
            sbBgDim.progress = (AppConfig.bgDimPercent - 15).coerceIn(0, 75)
        }
        refreshThemeTexts()

        findViewById<View>(R.id.row_pick_theme).setOnClickListener {
            val names = ThemeManager.PRESETS.map { it.label }.toTypedArray()
            val cur = ThemeManager.PRESETS.indexOfFirst { it.key == AppConfig.themeKey }.coerceAtLeast(0)
            ThemeManager.dialogBuilder(this)
                .setTitle("选择软件背景配色方案")
                .setSingleChoiceItems(names, cur) { dlg, w ->
                    AppConfig.themeKey = ThemeManager.PRESETS[w].key
                    refreshThemeTexts()
                    ThemeManager.applyTheme(this, rootSettingsView)
                    dlg.dismiss()
                }
                .setNegativeButton("取消", null)
                .show()
        }

        findViewById<View>(R.id.row_pick_bg).setOnClickListener {
            pickBgImageLauncher.launch("image/*")
        }

        findViewById<View>(R.id.btn_reset_bg).setOnClickListener {
            AppConfig.customBgPath = ""
            try { File(filesDir, "custom_bg.jpg").delete() } catch (_: Exception) {}
            refreshThemeTexts()
            ThemeManager.applyTheme(this, rootSettingsView)
            Toast.makeText(this, "已清除自定义背景图", Toast.LENGTH_SHORT).show()
        }

        sbBgDim.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(seekBar: SeekBar?, progress: Int, fromUser: Boolean) {
                val pct = (progress + 15).coerceIn(15, 90)
                tvBgDimLabel.text = "背景遮罩浓度: $pct% (保证文字清晰可读)"
                if (fromUser) {
                    AppConfig.bgDimPercent = pct
                }
            }
            override fun onStartTrackingTouch(seekBar: SeekBar?) {}
            override fun onStopTrackingTouch(seekBar: SeekBar?) {
                ThemeManager.applyTheme(this@SettingsActivity, rootSettingsView)
            }
        })

        val tvUa = findViewById<TextView>(R.id.tv_setting_ua)
        val tvEngine = findViewById<TextView>(R.id.tv_setting_engine)
        val swAdBlock = findViewById<Switch>(R.id.sw_ad_block)

        val etAddExt = findViewById<EditText>(R.id.et_add_ext)
        val btnAddExt = findViewById<Button>(R.id.btn_add_ext)
        val btnResetExts = findViewById<View>(R.id.btn_reset_exts)
        val extChipsGrid = findViewById<LinearLayout>(R.id.ext_chips_grid)

        fun renderExtensionChips() {
            extChipsGrid.removeAllViews()
            val pal = ThemeManager.current()
            val exts = AppConfig.getSniffExtensions()
            if (exts.isEmpty()) {
                extChipsGrid.addView(TextView(this).apply {
                    text = "当前列表为空，请添加至少一个扩展名"
                    setTextColor(pal.textMuted)
                    textSize = 12f
                })
                return
            }
            val perRow = 5
            exts.chunked(perRow).forEach { chunk ->
                val row = LinearLayout(this).apply {
                    orientation = LinearLayout.HORIZONTAL
                    layoutParams = LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.WRAP_CONTENT,
                        LinearLayout.LayoutParams.WRAP_CONTENT
                    ).apply { bottomMargin = 10 }
                }
                chunk.forEach { ext ->
                    val chip = TextView(this).apply {
                        text = "${ext.uppercase()}  ×"
                        textSize = 11.5f
                        setTextColor(pal.textPrimary)
                        background = ThemeManager.makeRoundedBg(pal.bgInput, 8f, pal.border, 1f, this@SettingsActivity)
                        setPadding(22, 10, 22, 10)
                        layoutParams = LinearLayout.LayoutParams(
                            LinearLayout.LayoutParams.WRAP_CONTENT,
                            LinearLayout.LayoutParams.WRAP_CONTENT
                        ).apply { marginEnd = 10 }
                        setOnClickListener {
                            AppConfig.removeSniffExtension(ext)
                            renderExtensionChips()
                            Toast.makeText(this@SettingsActivity, "已移除 .$ext", Toast.LENGTH_SHORT).show()
                        }
                    }
                    row.addView(chip)
                }
                extChipsGrid.addView(row)
            }
        }
        renderExtensionChips()

        btnAddExt.setOnClickListener {
            val raw = etAddExt.text.toString().trim()
            if (raw.isEmpty()) {
                Toast.makeText(this, "请输入扩展名，例如 mp4 或 rmvb, dmg", Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            val added = AppConfig.addSniffExtensions(raw)
            if (added > 0) {
                etAddExt.setText("")
                renderExtensionChips()
                Toast.makeText(this, "已添加 $added 个爬取文件类型", Toast.LENGTH_SHORT).show()
            } else {
                Toast.makeText(this, "扩展名已在列表中或格式无效（仅支持字母数字）", Toast.LENGTH_SHORT).show()
            }
        }

        btnResetExts.setOnClickListener {
            AppConfig.resetSniffExtensions()
            renderExtensionChips()
            Toast.makeText(this, "已恢复默认爬取扩展名列表", Toast.LENGTH_SHORT).show()
        }

        val swAutoMp4 = findViewById<Switch>(R.id.sw_auto_mp4)
        val swGallery = findViewById<Switch>(R.id.sw_save_gallery)
        val swTokenRefresh = findViewById<Switch>(R.id.sw_auto_token_refresh)
        val swFilterAds = findViewById<Switch>(R.id.sw_auto_filter_ads)
        findViewById<Button>(R.id.btn_open_site_prefs).setOnClickListener {
            TaskDetailAndPrefsDialogs.showSiteConfigAndPrefsDialog(this)
        }
        tvStoragePath = findViewById(R.id.tv_storage_path)
        val tvConcurrent = findViewById<TextView>(R.id.tv_concurrent_label)
        val sbConcurrent = findViewById<SeekBar>(R.id.sb_concurrent)
        val tvThreads = findViewById<TextView>(R.id.tv_threads_label)
        val sbThreads = findViewById<SeekBar>(R.id.sb_threads)
        val swProxy = findViewById<Switch>(R.id.sw_use_proxy)
        val etHost = findViewById<EditText>(R.id.et_proxy_host)
        val etPort = findViewById<EditText>(R.id.et_proxy_port)

        var selectedUa = AppConfig.uaProfile
        var selectedEngine = AppConfig.searchEngine
        tvUa.text = AppConfig.getUaLabel()
        tvEngine.text = AppConfig.getSearchEngineLabel()
        tvStoragePath.text = if (AppConfig.customSaveUri.isNotBlank()) {
            "自定义目录：${AppConfig.customSaveLabel.ifBlank { "已选目录" }}"
        } else {
            "默认 (相册 Movies / 系统 Downloads)"
        }

        findViewById<View>(R.id.row_pick_ua).setOnClickListener {
            val names = uaOptions.map { it.second }.toTypedArray()
            val cur = uaOptions.indexOfFirst { it.first == selectedUa }.coerceAtLeast(0)
            ThemeManager.dialogBuilder(this)
                .setTitle("默认内置浏览器内核")
                .setSingleChoiceItems(names, cur) { dlg, w ->
                    selectedUa = uaOptions[w].first
                    tvUa.text = uaOptions[w].second
                    dlg.dismiss()
                }
                .setNegativeButton("取消", null)
                .show()
        }

        findViewById<View>(R.id.row_pick_engine).setOnClickListener {
            val names = engineOptions.map { it.second }.toTypedArray()
            val cur = engineOptions.indexOfFirst { it.first == selectedEngine }.coerceAtLeast(0)
            ThemeManager.dialogBuilder(this)
                .setTitle("默认搜索引擎")
                .setSingleChoiceItems(names, cur) { dlg, w ->
                    selectedEngine = engineOptions[w].first
                    tvEngine.text = engineOptions[w].second
                    dlg.dismiss()
                }
                .setNegativeButton("取消", null)
                .show()
        }

        findViewById<View>(R.id.row_pick_storage).setOnClickListener {
            pickFolderLauncher.launch(null)
        }
        findViewById<View>(R.id.btn_reset_storage).setOnClickListener {
            AppConfig.customSaveUri = ""
            AppConfig.customSaveLabel = ""
            tvStoragePath.text = "默认 (相册 Movies / 系统 Downloads)"
            Toast.makeText(this, "已恢复默认存储位置", Toast.LENGTH_SHORT).show()
        }

        swAdBlock.isChecked = AppConfig.adBlockEnabled
        swAutoMp4.isChecked = AppConfig.autoConvertMp4
        swGallery.isChecked = AppConfig.saveToGallery
        swTokenRefresh.isChecked = AppConfig.autoTokenRefresh
        swFilterAds.isChecked = AppConfig.autoFilterM3u8Ads

        sbConcurrent.progress = (AppConfig.maxConcurrentTasks - 1).coerceIn(0, 5)
        tvConcurrent.text = "同时下载任务数上限: ${AppConfig.maxConcurrentTasks}"
        sbConcurrent.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(seekBar: SeekBar?, progress: Int, fromUser: Boolean) {
                tvConcurrent.text = "同时下载任务数上限: ${progress + 1}"
            }
            override fun onStartTrackingTouch(seekBar: SeekBar?) {}
            override fun onStopTrackingTouch(seekBar: SeekBar?) {}
        })

        sbThreads.progress = (AppConfig.threadCount - 2).coerceIn(0, 22)
        tvThreads.text = "多线程下载并发线程数 (HLS/直链): ${AppConfig.threadCount}"
        sbThreads.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(seekBar: SeekBar?, progress: Int, fromUser: Boolean) {
                tvThreads.text = "多线程下载并发线程数 (HLS/直链): ${progress + 2}"
            }
            override fun onStartTrackingTouch(seekBar: SeekBar?) {}
            override fun onStopTrackingTouch(seekBar: SeekBar?) {}
        })

        swProxy.isChecked = AppConfig.useProxy
        etHost.setText(AppConfig.proxyHost)
        etPort.setText(AppConfig.proxyPort.toString())
        val etLanUpdateHost = findViewById<EditText>(R.id.et_lan_update_host)
        etLanUpdateHost.setText(AppConfig.lanUpdateHost)
        val swAutoCheckUpdate = findViewById<Switch>(R.id.sw_auto_check_update)
        swAutoCheckUpdate.isChecked = AppConfig.autoCheckUpdate

        findViewById<Button>(R.id.btn_save_settings).setOnClickListener {
            AppConfig.uaProfile = selectedUa
            AppConfig.searchEngine = selectedEngine
            AppConfig.adBlockEnabled = swAdBlock.isChecked
            AppConfig.autoConvertMp4 = swAutoMp4.isChecked
            AppConfig.saveToGallery = swGallery.isChecked
            AppConfig.autoTokenRefresh = swTokenRefresh.isChecked
            AppConfig.autoFilterM3u8Ads = swFilterAds.isChecked
            AppConfig.maxConcurrentTasks = sbConcurrent.progress + 1
            AppConfig.threadCount = sbThreads.progress + 2
            AppConfig.useProxy = swProxy.isChecked
            AppConfig.proxyHost = etHost.text.toString().trim()
            AppConfig.proxyPort = etPort.text.toString().toIntOrNull() ?: 7890
            AppConfig.lanUpdateHost = etLanUpdateHost.text.toString().trim().trimEnd('/')
            AppConfig.autoCheckUpdate = swAutoCheckUpdate.isChecked
            Toast.makeText(this, "全部设置已保存并立即生效", Toast.LENGTH_SHORT).show()
            finish()
        }

        findViewById<Button>(R.id.btn_backup_data).setOnClickListener {
            exportBackupToDownloads()
        }
        findViewById<Button>(R.id.btn_restore_data).setOnClickListener {
            pickBackupFileLauncher.launch(arrayOf("application/json", "*/*"))
        }

        val tvFooter = findViewById<TextView>(R.id.tv_settings_footer)
        val curVer = try {
            packageManager.getPackageInfo(packageName, 0).versionName ?: "3.3.4"
        } catch (_: Exception) { "3.3.4" }
        tvFooter.text = "星流媒体嗅探与下载器 (StarStream Pro) Android v$curVer\n作者: xuewexin · github.com/xuewexin/StarStream\n内置 FFmpeg 无损混流 · 全站音画合一 · 自定义嗅探扩展名"

        findViewById<Button>(R.id.btn_replay_guide).setOnClickListener {
            OnboardingDialog.showIfNeeded(this, force = true)
        }

        ThemeManager.applyTheme(this, rootSettingsView)
    }

    private fun exportBackupToDownloads() {
        try {
            val payload = JSONObject().apply {
                put("version", 1)
                put("exportedAt", System.currentTimeMillis())
                put("prefs", AppConfig.exportAllPrefsJson())
                put("tasks", TaskManager.exportTasksArray(this@SettingsActivity))
            }.toString(2)
            val fileName = "StarStream_Backup.json"
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                val cv = ContentValues().apply {
                    put(MediaStore.Downloads.DISPLAY_NAME, fileName)
                    put(MediaStore.Downloads.MIME_TYPE, "application/json")
                    put(MediaStore.Downloads.RELATIVE_PATH, "${Environment.DIRECTORY_DOWNLOADS}/StarStream")
                }
                val uri = contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, cv)
                    ?: throw IllegalStateException("无法创建公共下载目录文件")
                contentResolver.openOutputStream(uri)?.use { it.write(payload.toByteArray(Charsets.UTF_8)) }
                Toast.makeText(this, "备份已保存至 Download/StarStream/$fileName", Toast.LENGTH_LONG).show()
            } else {
                val dir = File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS), "StarStream")
                dir.mkdirs()
                val out = File(dir, fileName)
                out.writeText(payload, Charsets.UTF_8)
                Toast.makeText(this, "备份已保存至: ${out.absolutePath}", Toast.LENGTH_LONG).show()
            }
        } catch (e: Exception) {
            Toast.makeText(this, "备份失败: ${e.message}", Toast.LENGTH_LONG).show()
        }
    }

    override fun onResume() {
        super.onResume()
        if (::rootSettingsView.isInitialized) {
            ThemeManager.applyTheme(this, rootSettingsView)
        }
    }
}
