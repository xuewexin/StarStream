package com.starstream.downloader.ui

import android.app.Activity
import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RectF
import android.graphics.drawable.BitmapDrawable
import android.graphics.drawable.ColorDrawable
import android.graphics.drawable.Drawable
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.StateListDrawable
import android.util.TypedValue
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.CheckBox
import android.widget.EditText
import android.widget.ImageButton
import android.widget.ImageView
import android.widget.ProgressBar
import android.widget.SeekBar
import android.widget.Switch
import android.widget.TextView
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.widget.SwitchCompat
import androidx.core.view.WindowCompat
import androidx.core.widget.ImageViewCompat
import com.google.android.material.bottomsheet.BottomSheetDialog
import com.google.android.material.navigation.NavigationView
import com.starstream.downloader.R
import com.starstream.downloader.core.AppConfig
import java.io.File

data class ThemePalette(
    val key: String,
    val label: String,
    val isLight: Boolean,
    val bgMain: Int,
    val bgPanel: Int,
    val bgCard: Int,
    val bgInput: Int,
    val border: Int,
    val accent: Int,
    val textPrimary: Int,
    val textSecondary: Int,
    val textMuted: Int
)

object ThemeManager {

    val PRESETS = listOf(
        ThemePalette(
            key = "editorial",
            label = "海鸥极简 · 米白森绿 (同款UI)",
            isLight = true,
            bgMain = Color.parseColor("#F5F3EE"),
            bgPanel = Color.parseColor("#FAF9F5"),
            bgCard = Color.parseColor("#FFFFFF"),
            bgInput = Color.parseColor("#EAE7DF"),
            border = Color.parseColor("#E2DFD7"),
            accent = Color.parseColor("#28594B"),
            textPrimary = Color.parseColor("#1E2421"),
            textSecondary = Color.parseColor("#4F5753"),
            textMuted = Color.parseColor("#7B827E")
        ),
        ThemePalette(
            key = "obsidian",
            label = "深海曜石 (默认深色)",
            isLight = false,
            bgMain = Color.parseColor("#0E131D"),
            bgPanel = Color.parseColor("#151C2B"),
            bgCard = Color.parseColor("#1C2538"),
            bgInput = Color.parseColor("#253149"),
            border = Color.parseColor("#324260"),
            accent = Color.parseColor("#3B82F6"),
            textPrimary = Color.parseColor("#F1F5F9"),
            textSecondary = Color.parseColor("#CBD5E1"),
            textMuted = Color.parseColor("#8DA0BA")
        ),
        ThemePalette(
            key = "ocean",
            label = "星空青蓝 (深邃护眼)",
            isLight = false,
            bgMain = Color.parseColor("#0A1424"),
            bgPanel = Color.parseColor("#101E36"),
            bgCard = Color.parseColor("#172947"),
            bgInput = Color.parseColor("#20375E"),
            border = Color.parseColor("#2D4A7C"),
            accent = Color.parseColor("#38BDF8"),
            textPrimary = Color.parseColor("#EFF6FF"),
            textSecondary = Color.parseColor("#C7DBF5"),
            textMuted = Color.parseColor("#85A3CA")
        ),
        ThemePalette(
            key = "nebula",
            label = "星云暮紫 (静谧冷紫)",
            isLight = false,
            bgMain = Color.parseColor("#111220"),
            bgPanel = Color.parseColor("#181A2E"),
            bgCard = Color.parseColor("#21243E"),
            bgInput = Color.parseColor("#2C3052"),
            border = Color.parseColor("#3D4270"),
            accent = Color.parseColor("#A78BFA"),
            textPrimary = Color.parseColor("#F3F4FA"),
            textSecondary = Color.parseColor("#D8DBF2"),
            textMuted = Color.parseColor("#9B9FCA")
        ),
        ThemePalette(
            key = "sage",
            label = "青黛松烟 (森绿护眼)",
            isLight = false,
            bgMain = Color.parseColor("#0B1512"),
            bgPanel = Color.parseColor("#11201B"),
            bgCard = Color.parseColor("#172B24"),
            bgInput = Color.parseColor("#203A31"),
            border = Color.parseColor("#2C5044"),
            accent = Color.parseColor("#10B981"),
            textPrimary = Color.parseColor("#ECFDF5"),
            textSecondary = Color.parseColor("#BCE8D2"),
            textMuted = Color.parseColor("#7BB59D")
        ),
        ThemePalette(
            key = "daylight",
            label = "晨雾浅瓷 (护眼浅色)",
            isLight = true,
            bgMain = Color.parseColor("#EDF2F8"),
            bgPanel = Color.parseColor("#F7F9FC"),
            bgCard = Color.parseColor("#FFFFFF"),
            bgInput = Color.parseColor("#E3EAF3"),
            border = Color.parseColor("#CBD6E4"),
            accent = Color.parseColor("#2563EB"),
            textPrimary = Color.parseColor("#1E293B"),
            textSecondary = Color.parseColor("#475569"),
            textMuted = Color.parseColor("#64748B")
        )
    )

    fun current(): ThemePalette {
        val key = AppConfig.themeKey
        if (key == "graphite") return PRESETS[0]
        return PRESETS.find { it.key == key } ?: PRESETS[0]
    }

    private val roleCache = java.util.WeakHashMap<View, String>()

    private fun resolveRole(context: Context, view: View): String {
        roleCache[view]?.let { return it }
        val role = when (view) {
            is Button -> {
                val txt = view.text?.toString()?.trim().orEmpty()
                if (view.id == com.starstream.downloader.R.id.btn_task_del || txt == "删除" || txt == "清空") {
                    "danger_btn"
                } else {
                    val cs = view.background?.constantState
                    val primaryDrawCs = context.getDrawable(com.starstream.downloader.R.drawable.bg_btn_primary)?.constantState
                    val pillCs = context.getDrawable(com.starstream.downloader.R.drawable.bg_pill_series)?.constantState
                    if ((cs != null && (cs == primaryDrawCs || cs == pillCs)) || view.id in primaryButtonIds) {
                        "primary_btn"
                    } else {
                        "secondary_btn"
                    }
                }
            }
            is EditText -> {
                val bg = view.background
                if (bg !is ColorDrawable || bg.color != Color.TRANSPARENT) "input" else "transparent_edit"
            }
            else -> {
                val bg = view.background
                if (bg is ColorDrawable) {
                    when (bg.color) {
                        Color.parseColor("#1B1E26") -> "panel"
                        Color.parseColor("#121418") -> "main_bg"
                        Color.parseColor("#303646") -> "divider"
                        else -> if (view.id == com.starstream.downloader.R.id.layout_selection_bar) "panel" else "none"
                    }
                } else {
                    val cs = bg?.constantState
                    when (cs) {
                        context.getDrawable(com.starstream.downloader.R.drawable.bg_card)?.constantState -> "card"
                        context.getDrawable(com.starstream.downloader.R.drawable.bg_input)?.constantState -> "input"
                        context.getDrawable(com.starstream.downloader.R.drawable.bg_btn_primary)?.constantState,
                        context.getDrawable(com.starstream.downloader.R.drawable.bg_pill_series)?.constantState -> "pill_accent"
                        else -> when (view.id) {
                            com.starstream.downloader.R.id.btn_sniffed_sheet,
                            com.starstream.downloader.R.id.btn_series_crawl -> "pill_accent"
                            com.starstream.downloader.R.id.drawer_tabs_panel,
                            com.starstream.downloader.R.id.drawer_bookmarks_panel -> "panel"
                            else -> "none"
                        }
                    }
                }
            }
        }
        roleCache[view] = role
        return role
    }

    private val primaryButtonIds = setOf(
        com.starstream.downloader.R.id.btn_task_action,
        com.starstream.downloader.R.id.btn_save_settings,
        com.starstream.downloader.R.id.btn_home_search,
        com.starstream.downloader.R.id.btn_new_tab,
        com.starstream.downloader.R.id.btn_add_ext,
        com.starstream.downloader.R.id.btn_parse,
        com.starstream.downloader.R.id.btn_download_single,
        com.starstream.downloader.R.id.btn_download_series
    )

    fun hasCustomBackground(): Boolean {
        val p = AppConfig.customBgPath
        return p.isNotBlank() && File(p).exists()
    }

    fun dp(context: Context, value: Float): Int {
        return TypedValue.applyDimension(
            TypedValue.COMPLEX_UNIT_DIP,
            value,
            context.resources.displayMetrics
        ).toInt()
    }

    fun makeRoundedBg(fillColor: Int, radiusDp: Float, strokeColor: Int = 0, strokeDp: Float = 1f, context: Context): GradientDrawable {
        return GradientDrawable().apply {
            shape = GradientDrawable.RECTANGLE
            cornerRadius = dp(context, radiusDp).toFloat()
            setColor(fillColor)
            if (strokeColor != 0 && strokeDp > 0f) {
                setStroke(dp(context, strokeDp).coerceAtLeast(1), strokeColor)
            }
        }
    }

    fun styleCompactButton(
        btn: Button,
        fillColor: Int,
        textColor: Int,
        strokeColor: Int = 0,
        radiusDp: Float = 8f,
        textSizeSp: Float = 12f,
        hPadDp: Float = 12f,
        vPadDp: Float = 8f,
        minHeightDp: Float = 36f
    ): Button {
        val ctx = btn.context
        btn.isAllCaps = false
        btn.includeFontPadding = false
        btn.minWidth = 0
        btn.minimumWidth = 0
        btn.minHeight = dp(ctx, minHeightDp)
        btn.minimumHeight = dp(ctx, minHeightDp)
        btn.textSize = textSizeSp
        btn.setTextColor(textColor)
        btn.background = makeRoundedBg(fillColor, radiusDp, strokeColor, if (strokeColor != 0) 1f else 0f, ctx)
        btn.setPadding(dp(ctx, hPadDp), dp(ctx, vPadDp), dp(ctx, hPadDp), dp(ctx, vPadDp))
        btn.gravity = android.view.Gravity.CENTER
        return btn
    }

    fun makeThemedSpinnerAdapter(
        ctx: Context,
        items: List<String>,
        p: ThemePalette = current()
    ): android.widget.ArrayAdapter<String> {
        return object : android.widget.ArrayAdapter<String>(ctx, android.R.layout.simple_spinner_dropdown_item, items) {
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

    private fun withAlpha(color: Int, alpha01: Float): Int {
        val a = (alpha01.coerceIn(0f, 1f) * 255).toInt()
        return Color.argb(a, Color.red(color), Color.green(color), Color.blue(color))
    }

    private fun buildBackgroundDrawable(context: Context, p: ThemePalette): Drawable {
        val bgPath = AppConfig.customBgPath
        if (bgPath.isNotBlank()) {
            val f = File(bgPath)
            if (f.exists()) {
                try {
                    val dm = context.resources.displayMetrics
                    val opts = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                    BitmapFactory.decodeFile(f.absolutePath, opts)
                    var sample = 1
                    while (opts.outWidth / sample > dm.widthPixels * 2 && opts.outHeight / sample > dm.heightPixels * 2) {
                        sample *= 2
                    }
                    val loadOpts = BitmapFactory.Options().apply { inSampleSize = sample }
                    val rawBmp = BitmapFactory.decodeFile(f.absolutePath, loadOpts)
                    if (rawBmp != null) {
                        val w = dm.widthPixels.coerceAtLeast(360)
                        val h = dm.heightPixels.coerceAtLeast(640)
                        val outBmp = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
                        val canvas = Canvas(outBmp)
                        val scale = maxOf(w.toFloat() / rawBmp.width, h.toFloat() / rawBmp.height)
                        val drawW = rawBmp.width * scale
                        val drawH = rawBmp.height * scale
                        val left = (w - drawW) / 2f
                        val top = (h - drawH) / 2f
                        val paint = Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG)
                        canvas.drawBitmap(rawBmp, null, android.graphics.RectF(left, top, left + drawW, top + drawH), paint)
                        if (!rawBmp.isRecycled) rawBmp.recycle()

                        val dimAlpha = AppConfig.bgDimPercent / 100f
                        val overlayColor = withAlpha(p.bgMain, dimAlpha)
                        canvas.drawColor(overlayColor)
                        return BitmapDrawable(context.resources, outBmp)
                    }
                } catch (_: Throwable) {}
            }
        }
        return ColorDrawable(p.bgMain)
    }

    fun applyTheme(activity: Activity, rootView: View? = null, navView: NavigationView? = null) {
        val p = current()
        try {
            activity.window.statusBarColor = p.bgPanel
            activity.window.navigationBarColor = p.bgPanel
            val wic = WindowCompat.getInsetsController(activity.window, activity.window.decorView)
            wic.isAppearanceLightStatusBars = p.isLight
            wic.isAppearanceLightNavigationBars = p.isLight
        } catch (_: Throwable) {}

        val hasBgImg = hasCustomBackground()
        val windowBg = buildBackgroundDrawable(activity, p)
        activity.window.setBackgroundDrawable(windowBg)

        if (rootView != null) {
            if (hasBgImg) {
                rootView.setBackgroundColor(Color.TRANSPARENT)
            } else {
                rootView.setBackgroundColor(p.bgMain)
            }
            applyThemeToViewTree(activity, rootView, p, hasBgImg)
            // 兜底：确保 DrawerLayout / CoordinatorLayout / ScrollView 外层容器在自定义壁纸模式下不遮挡 windowBackground
            if (hasBgImg) {
                var parentView = rootView.getParent()
                while (parentView is View) {
                    if (parentView is androidx.drawerlayout.widget.DrawerLayout ||
                        parentView.id == R.id.drawer_layout ||
                        parentView.id == R.id.browser_drawer_layout
                    ) {
                        parentView.setBackgroundColor(Color.TRANSPARENT)
                    }
                    parentView = parentView.getParent()
                }
            }
        }

        if (navView != null) {
            navView.setBackgroundColor(p.bgPanel)
            navView.itemTextColor = ColorStateList.valueOf(p.textPrimary)
            navView.itemIconTintList = ColorStateList.valueOf(p.accent)
            if (navView.headerCount > 0) {
                val hdr = navView.getHeaderView(0)
                hdr.setBackgroundColor(p.bgCard)
                applyThemeToViewTree(activity, hdr, p, false)
            }
        }
    }

    private fun colorLum(c: Int): Double =
        0.299 * Color.red(c) + 0.587 * Color.green(c) + 0.114 * Color.blue(c)

    fun contrastOn(bgColor: Int): Int =
        if (colorLum(bgColor) > 160.0) Color.parseColor("#0F172A") else Color.WHITE

    private fun readableOnSurface(cur: Int, p: ThemePalette): Int? {
        val lum = colorLum(cur)
        // 统一将 XML 默认蓝/青/紫/粉以及浅色预设强调色映射为当前主题主强调色，避免深色或浅色主题下出现割裂配色
        when (cur) {
            Color.parseColor("#38BDF8"),
            Color.parseColor("#00B4D8"),
            Color.parseColor("#2196F3"),
            Color.parseColor("#5C6BC0"),
            Color.parseColor("#AB47BC"),
            Color.parseColor("#EC407A"),
            Color.parseColor("#28594B"),
            Color.parseColor("#2563EB") -> return p.accent
        }
        if (p.isLight) {
            return when (cur) {
                Color.parseColor("#00E676"), Color.parseColor("#4ADE80") -> Color.parseColor("#15803D")
                Color.parseColor("#FFB300"), Color.parseColor("#FBBF24") -> Color.parseColor("#B45309")
                Color.parseColor("#A78BFA") -> Color.parseColor("#6D28D9")
                Color.parseColor("#7A8494"), Color.parseColor("#94A3B8") -> p.textMuted
                Color.parseColor("#A1A1AA"), Color.parseColor("#CBD5E1"),
                Color.parseColor("#E2E8F0"), Color.parseColor("#F1F5F9") -> p.textSecondary
                else -> if (lum > 165.0) p.textPrimary else null
            }
        }
        return if (lum < 85.0) p.textPrimary else null
    }

    fun buildCheckBoxDrawable(context: Context, p: ThemePalette): StateListDrawable {
        val boxPx = dp(context, 20f).coerceAtLeast(36)
        val strokePx = dp(context, 1.6f).toFloat().coerceAtLeast(2f)
        val radiusPx = dp(context, 5.5f).toFloat()

        fun makeBoxDrawable(checked: Boolean): Drawable = object : Drawable() {
            private val fillPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.FILL }
            private val strokePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                style = Paint.Style.STROKE
                strokeWidth = strokePx
            }
            private val tickPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                style = Paint.Style.STROKE
                strokeWidth = (boxPx * 0.12f).coerceAtLeast(3f)
                strokeCap = Paint.Cap.ROUND
                strokeJoin = Paint.Join.ROUND
                color = contrastOn(p.accent)
            }
            private val rect = RectF()
            private val path = Path()

            override fun getIntrinsicWidth() = boxPx
            override fun getIntrinsicHeight() = boxPx

            override fun draw(canvas: Canvas) {
                val b = bounds
                val pad = strokePx * 0.6f
                rect.set(b.left + pad, b.top + pad, b.right - pad, b.bottom - pad)
                if (checked) {
                    fillPaint.color = p.accent
                    canvas.drawRoundRect(rect, radiusPx, radiusPx, fillPaint)
                    val w = rect.width()
                    val h = rect.height()
                    path.reset()
                    path.moveTo(rect.left + w * 0.24f, rect.top + h * 0.52f)
                    path.lineTo(rect.left + w * 0.44f, rect.top + h * 0.72f)
                    path.lineTo(rect.left + w * 0.77f, rect.top + h * 0.31f)
                    canvas.drawPath(path, tickPaint)
                } else {
                    fillPaint.color = withAlpha(p.bgInput, 0.55f)
                    canvas.drawRoundRect(rect, radiusPx, radiusPx, fillPaint)
                    strokePaint.color = p.border
                    canvas.drawRoundRect(rect, radiusPx, radiusPx, strokePaint)
                }
            }

            override fun setAlpha(alpha: Int) {
                fillPaint.alpha = alpha
                strokePaint.alpha = alpha
                tickPaint.alpha = alpha
            }

            override fun setColorFilter(cf: android.graphics.ColorFilter?) {
                fillPaint.colorFilter = cf
                strokePaint.colorFilter = cf
                tickPaint.colorFilter = cf
            }

            @Deprecated("Deprecated in Java")
            override fun getOpacity() = android.graphics.PixelFormat.TRANSLUCENT
        }

        return StateListDrawable().apply {
            addState(intArrayOf(android.R.attr.state_checked), makeBoxDrawable(true))
            addState(intArrayOf(), makeBoxDrawable(false))
        }
    }

    fun styleCheckBox(cb: CheckBox, p: ThemePalette = current()) {
        cb.buttonTintList = null
        cb.background = null
        cb.buttonDrawable = buildCheckBoxDrawable(cb.context, p)
        cb.minWidth = 0
        cb.minHeight = 0
        val padStart = dp(cb.context, 8f)
        val padV = dp(cb.context, 4f)
        cb.setPaddingRelative(padStart, padV, cb.paddingEnd, padV)
        cb.setTextColor(p.textPrimary)
    }

    private val primaryChromeIconIds = setOf(
        R.id.btn_open_drawer,
        R.id.btn_exit_browser,
        R.id.btn_back,
        R.id.btn_forward,
        R.id.btn_home,
        R.id.btn_refresh,
        R.id.btn_settings_back
    )

    private val secondaryChromeIconIds = setOf(
        R.id.btn_toolbar_more,
        R.id.btn_browser_menu,
        R.id.btn_task_more,
        R.id.iv_bookmarks_chevron,
        R.id.iv_history_chevron
    )

    fun applyThemeToViewTree(context: Context, view: View, p: ThemePalette = current(), hasCustomBg: Boolean = hasCustomBackground()) {
        if (view is NavigationView) {
            return
        }

        val cardFill = if (hasCustomBg) withAlpha(p.bgCard, 0.88f) else p.bgCard
        val panelFill = if (hasCustomBg) withAlpha(p.bgPanel, 0.92f) else p.bgPanel
        val inputFill = if (hasCustomBg) withAlpha(p.bgInput, 0.92f) else p.bgInput
        val role = resolveRole(context, view)

        when (view) {
            is com.google.android.material.floatingactionbutton.FloatingActionButton -> {
                view.backgroundTintList = ColorStateList.valueOf(p.accent)
                view.imageTintList = ColorStateList.valueOf(contrastOn(p.accent))
            }
            is Button -> {
                view.backgroundTintList = null
                try { view.stateListAnimator = null } catch (_: Throwable) {}
                when (role) {
                    "primary_btn" -> {
                        view.background = makeRoundedBg(p.accent, 8f, 0, 0f, context)
                        view.setTextColor(contrastOn(p.accent))
                    }
                    "danger_btn" -> {
                        val fill = if (p.isLight) Color.parseColor("#FEF2F2") else Color.parseColor("#2B161B")
                        val bdr = if (p.isLight) Color.parseColor("#FECACA") else Color.parseColor("#5C242B")
                        val fg = if (p.isLight) Color.parseColor("#DC2626") else Color.parseColor("#F87171")
                        view.background = makeRoundedBg(fill, 8f, bdr, 1f, context)
                        view.setTextColor(fg)
                    }
                    else -> {
                        view.background = makeRoundedBg(inputFill, 8f, p.border, 1f, context)
                        val curColor = view.currentTextColor
                        val isDanger = curColor == Color.parseColor("#FF5252") || curColor == Color.parseColor("#EF4444") || view.text.toString().contains("删")
                        val isCyanAccent = curColor == Color.parseColor("#00B4D8") || curColor == Color.parseColor("#38BDF8")
                        view.setTextColor(when {
                            isDanger -> Color.parseColor("#DC2626")
                            isCyanAccent && p.isLight -> p.accent
                            else -> p.textPrimary
                        })
                    }
                }
            }
            is SwitchCompat -> {
                val thumbStates = ColorStateList(
                    arrayOf(intArrayOf(android.R.attr.state_checked), intArrayOf()),
                    intArrayOf(p.accent, if (p.isLight) Color.parseColor("#9CA3AF") else p.textMuted)
                )
                val trackStates = ColorStateList(
                    arrayOf(intArrayOf(android.R.attr.state_checked), intArrayOf()),
                    intArrayOf(withAlpha(p.accent, 0.35f), p.border)
                )
                view.thumbTintList = thumbStates
                view.trackTintList = trackStates
                view.setTextColor(p.textPrimary)
            }
            is Switch -> {
                val thumbStates = ColorStateList(
                    arrayOf(intArrayOf(android.R.attr.state_checked), intArrayOf()),
                    intArrayOf(p.accent, if (p.isLight) Color.parseColor("#9CA3AF") else p.textMuted)
                )
                val trackStates = ColorStateList(
                    arrayOf(intArrayOf(android.R.attr.state_checked), intArrayOf()),
                    intArrayOf(withAlpha(p.accent, 0.35f), p.border)
                )
                view.thumbTintList = thumbStates
                view.trackTintList = trackStates
                view.setTextColor(p.textPrimary)
            }
            is SeekBar -> {
                view.progressTintList = ColorStateList.valueOf(p.accent)
                view.thumbTintList = ColorStateList.valueOf(p.accent)
                view.progressBackgroundTintList = ColorStateList.valueOf(p.border)
            }
            is EditText -> {
                if (role == "input") {
                    view.background = makeRoundedBg(inputFill, 8f, p.border, 1f, context)
                }
                view.setTextColor(p.textPrimary)
                view.setHintTextColor(p.textMuted)
            }
            is CheckBox -> {
                styleCheckBox(view, p)
            }
            is TextView -> {
                if (role != "primary_btn") {
                    val cur = view.currentTextColor
                    if (p.isLight && (view.background == null || role == "input" || role == "card" || role == "panel")) {
                        readableOnSurface(cur, p)?.let { view.setTextColor(it) }
                    } else if (!p.isLight) {
                        readableOnSurface(cur, p)?.let { view.setTextColor(it) }
                    } else if (colorLum(cur) > 175.0 && cur != Color.WHITE) {
                        view.setTextColor(p.textPrimary)
                    }
                }
                if (role == "input") {
                    view.background = makeRoundedBg(inputFill, 8f, p.border, 1f, context)
                }
            }
            is ImageButton -> {
                if (role == "input") {
                    view.background = makeRoundedBg(inputFill, 8f, p.border, 1f, context)
                }
                when (view.id) {
                    in primaryChromeIconIds -> ImageViewCompat.setImageTintList(view, ColorStateList.valueOf(p.textPrimary))
                    in secondaryChromeIconIds -> ImageViewCompat.setImageTintList(view, ColorStateList.valueOf(p.textSecondary))
                }
            }
            is ImageView -> {
                when (view.id) {
                    in primaryChromeIconIds -> ImageViewCompat.setImageTintList(view, ColorStateList.valueOf(p.textPrimary))
                    in secondaryChromeIconIds -> ImageViewCompat.setImageTintList(view, ColorStateList.valueOf(p.textSecondary))
                    else -> {
                        val tintCol = ImageViewCompat.getImageTintList(view)?.defaultColor
                        val isKnownAccent = tintCol != null && (
                            tintCol == Color.parseColor("#00B4D8") ||
                            tintCol == Color.parseColor("#38BDF8") ||
                            tintCol == Color.parseColor("#2196F3") ||
                            tintCol == Color.parseColor("#5C6BC0") ||
                            tintCol == Color.parseColor("#AB47BC") ||
                            tintCol == Color.parseColor("#28594B") ||
                            tintCol == Color.parseColor("#3B82F6") ||
                            tintCol == Color.parseColor("#A78BFA") ||
                            PRESETS.any { it.accent == tintCol }
                        )
                        if (isKnownAccent) {
                            ImageViewCompat.setImageTintList(view, ColorStateList.valueOf(p.accent))
                        }
                    }
                }
            }
            is ProgressBar -> {
                try {
                    view.progressTintList = ColorStateList.valueOf(p.accent)
                    view.indeterminateTintList = ColorStateList.valueOf(p.accent)
                    view.progressBackgroundTintList = ColorStateList.valueOf(p.border)
                } catch (_: Throwable) {}
            }
        }

        if (view is ViewGroup) {
            when (role) {
                "panel" -> view.setBackgroundColor(panelFill)
                "main_bg" -> view.setBackgroundColor(if (hasCustomBg) Color.TRANSPARENT else p.bgMain)
                "divider" -> view.setBackgroundColor(p.border)
                "card" -> view.background = makeRoundedBg(cardFill, 12f, p.border, 1f, context)
                "input" -> view.background = makeRoundedBg(inputFill, 8f, p.border, 1f, context)
                "pill_accent" -> {
                    view.background = makeRoundedBg(p.accent, 14f, 0, 0f, context)
                    val fg = contrastOn(p.accent)
                    for (j in 0 until view.childCount) {
                        when (val c = view.getChildAt(j)) {
                            is TextView -> c.setTextColor(fg)
                            is ImageView -> ImageViewCompat.setImageTintList(c, ColorStateList.valueOf(fg))
                        }
                    }
                    return
                }
            }

            for (i in 0 until view.childCount) {
                applyThemeToViewTree(context, view.getChildAt(i), p, hasCustomBg)
            }
        }
    }

    /**
     * 统一构建并美化匹配当前主题配色的圆角弹窗
     */
    fun dialogBuilder(context: Context): ThemedDialogBuilder {
        return ThemedDialogBuilder(context)
    }

    fun styleAlertDialog(dialog: AlertDialog, context: Context) {
        val p = current()
        dialog.window?.setBackgroundDrawable(makeRoundedBg(p.bgPanel, 16f, p.border, 1.2f, context))

        val decor = dialog.window?.decorView
        if (decor != null) {
            applyThemeToDialogTree(context, decor, p)
        }

        // 美化底部 Positive / Negative / Neutral 按钮
        val posBtn = dialog.getButton(AlertDialog.BUTTON_POSITIVE)
        val negBtn = dialog.getButton(AlertDialog.BUTTON_NEGATIVE)
        val neuBtn = dialog.getButton(AlertDialog.BUTTON_NEUTRAL)

        posBtn?.let { b ->
            b.backgroundTintList = null
            try { b.stateListAnimator = null } catch (_: Throwable) {}
            b.isAllCaps = false
            b.includeFontPadding = false
            b.minWidth = 0
            b.minimumWidth = 0
            b.textSize = 12.5f
            b.setTextColor(contrastOn(p.accent))
            b.background = makeRoundedBg(p.accent, 8f, 0, 0f, context)
            val padH = dp(context, 14f)
            val padV = dp(context, 8f)
            b.setPadding(padH, padV, padH, padV)
        }
        negBtn?.let { b ->
            b.backgroundTintList = null
            try { b.stateListAnimator = null } catch (_: Throwable) {}
            b.isAllCaps = false
            b.includeFontPadding = false
            b.minWidth = 0
            b.minimumWidth = 0
            b.textSize = 12.5f
            val isDanger = b.text.toString().contains("连带删除") || b.text.toString().contains("彻底")
            b.setTextColor(if (isDanger) Color.parseColor("#EF4444") else p.textPrimary)
            b.background = makeRoundedBg(p.bgInput, 8f, p.border, 1f, context)
            val padH = dp(context, 12f)
            val padV = dp(context, 8f)
            b.setPadding(padH, padV, padH, padV)
        }
        neuBtn?.let { b ->
            b.backgroundTintList = null
            try { b.stateListAnimator = null } catch (_: Throwable) {}
            b.isAllCaps = false
            b.includeFontPadding = false
            b.minWidth = 0
            b.minimumWidth = 0
            b.textSize = 12.5f
            b.setTextColor(p.textSecondary)
            b.background = makeRoundedBg(Color.TRANSPARENT, 8f, 0, 0f, context)
            val padH = dp(context, 10f)
            val padV = dp(context, 8f)
            b.setPadding(padH, padV, padH, padV)
        }
    }

    fun styleBottomSheet(sheet: BottomSheetDialog, context: Context) {
        val p = current()
        sheet.setOnShowListener {
            val container = sheet.findViewById<View>(com.google.android.material.R.id.design_bottom_sheet)
            if (container != null) {
                val gd = GradientDrawable().apply {
                    shape = GradientDrawable.RECTANGLE
                    val r = dp(context, 18f).toFloat()
                    cornerRadii = floatArrayOf(r, r, r, r, 0f, 0f, 0f, 0f)
                    setColor(p.bgPanel)
                    setStroke(dp(context, 1f).coerceAtLeast(1), p.border)
                }
                container.background = gd
                applyThemeToViewTree(context, container, p, false)
            }
        }
    }

    private fun applyThemeToDialogTree(context: Context, view: View, p: ThemePalette) {
        when (view) {
            is Button -> {
                if (view.id == android.R.id.button1 || view.id == android.R.id.button2 || view.id == android.R.id.button3) {
                    return // 底部标准 DialogButton 单独美化
                }
                view.backgroundTintList = null
                try { view.stateListAnimator = null } catch (_: Throwable) {}
                view.background = makeRoundedBg(p.bgInput, 8f, p.border, 1f, context)
                readableOnSurface(view.currentTextColor, p)?.let { view.setTextColor(it) }
                    ?: view.setTextColor(p.textPrimary)
                return
            }
            is EditText -> {
                view.background = makeRoundedBg(p.bgInput, 8f, p.border, 1f, context)
                view.setTextColor(p.textPrimary)
                view.setHintTextColor(p.textMuted)
                val pad = dp(context, 10f)
                view.setPadding(pad, pad, pad, pad)
            }
            is CheckBox -> {
                styleCheckBox(view, p)
            }
            is TextView -> {
                val role = resolveRole(context, view)
                if (role == "card") {
                    view.background = makeRoundedBg(p.bgCard, 12f, p.border, 1f, context)
                } else if (role == "input") {
                    view.background = makeRoundedBg(p.bgInput, 8f, p.border, 1f, context)
                }
                val idName = try {
                    if (view.id != View.NO_ID) context.resources.getResourceEntryName(view.id) else ""
                } catch (_: Exception) { "" }
                when {
                    idName.contains("alertTitle") -> view.setTextColor(p.textPrimary)
                    idName == "message" -> view.setTextColor(p.textSecondary)
                    else -> {
                        readableOnSurface(view.currentTextColor, p)?.let { view.setTextColor(it) }
                    }
                }
            }
            is ImageView -> {
                // 保持功能矢量图标强调色
            }
        }
        if (view is ViewGroup) {
            val role = resolveRole(context, view)
            when (role) {
                "panel" -> view.setBackgroundColor(p.bgPanel)
                "main_bg" -> view.setBackgroundColor(p.bgMain)
                "card" -> view.background = makeRoundedBg(p.bgCard, 12f, p.border, 1f, context)
                "input" -> view.background = makeRoundedBg(p.bgInput, 8f, p.border, 1f, context)
            }
            for (i in 0 until view.childCount) {
                applyThemeToDialogTree(context, view.getChildAt(i), p)
            }
        }
    }
}

class ThemedDialogBuilder(private val ctx: Context) : AlertDialog.Builder(ctx) {
    override fun create(): AlertDialog {
        val dlg = super.create()
        dlg.setOnShowListener {
            ThemeManager.styleAlertDialog(dlg, ctx)
        }
        return dlg
    }

    override fun show(): AlertDialog {
        val dlg = create()
        dlg.show()
        return dlg
    }
}
