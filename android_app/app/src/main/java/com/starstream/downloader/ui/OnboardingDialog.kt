package com.starstream.downloader.ui

import android.app.Activity
import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.PorterDuff
import android.graphics.PorterDuffXfermode
import android.graphics.RectF
import android.graphics.drawable.GradientDrawable
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.ArrayAdapter
import android.widget.Button
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.annotation.DrawableRes
import androidx.appcompat.app.AlertDialog
import androidx.core.content.ContextCompat
import com.starstream.downloader.R
import com.starstream.downloader.core.AppConfig

/**
 * 新手引导弹窗与带矢量图标的菜单辅助类 (全矢量图标, 零 Emoji)
 */
object OnboardingDialog {

    private data class GuideStep(
        @DrawableRes val iconRes: Int,
        val tintRes: Int,
        val title: String,
        val subtitle: String,
        val body: String
    )

    private data class SpotlightTarget(
        val viewId: Int,
        val title: String,
        val body: String
    )

    fun showIfNeeded(context: Context, force: Boolean = false) {
        if (!force && AppConfig.hasSeenSpotlightGuide && AppConfig.hasSeenGuide) return
        val act = context as? Activity
        if (act != null && act.findViewById<View>(R.id.btn_toolbar_browser) != null) {
            act.window?.decorView?.post {
                if (!act.isFinishing && !act.isDestroyed) {
                    showSpotlightOverlay(act)
                }
            }
            return
        }
        if (!force && AppConfig.hasSeenGuide) return

        val steps = listOf(
            GuideStep(
                iconRes = R.drawable.ic_browser,
                tintRes = R.color.accent_cyan,
                title = "多内核内置浏览器与下拉刷新",
                subtitle = "步骤 1 / 4 · 极简启动页 & 多浏览内核",
                body = "点击主界面右上角「浏览器」进入纯净启动页，可自由切换搜索引\n" +
                    "擎与内置浏览器内核 (Chrome 桌面/手机、Edge、Safari、Firefox)。\n" +
                    "网页与下载列表均支持下拉刷新，左右滑分别管理多标签与收藏夹。"
            ),
            GuideStep(
                iconRes = R.drawable.ic_download,
                tintRes = R.color.accent_blue,
                title = "多类型文件全网嗅探与详情查看",
                subtitle = "步骤 2 / 4 · 视频 · 音频 · 文档与安装包",
                body = "浏览网页或播放视频时，右上角下载徽标会实时累计捕获结果，\n" +
                    "支持 M3U8/MPD/MP4 等视频流、MP3/M4A/FLAC 音频以及 PDF/\n" +
                    "ZIP/APK 等常规文件。\n\n" +
                    "点击任意嗅探条目可查看完整详情：时长、类型格式、分辨率与文件\n" +
                    "大小，再决定直接下载或深度解析。"
            ),
            GuideStep(
                iconRes = R.drawable.ic_bolt,
                tintRes = R.color.accent_purple,
                title = "同系列合集连爬 & 音画双流混流",
                subtitle = "步骤 3 / 4 · 一键批量解析",
                body = "在浏览器底部点击「同系列」或「深解析」，可自动识别 B站多P\n" +
                    "合集与泛影视选集列表，勾选举集即可批量下载；支持安卓原生硬\n" +
                    "件 MediaMuxer 音视频无损封装输出标准 MP4。"
            ),
            GuideStep(
                iconRes = R.drawable.ic_settings,
                tintRes = R.color.accent_green,
                title = "完全可自定义的设置中心",
                subtitle = "步骤 4 / 4 · 自由掌控偏好",
                body = "在侧边栏「下载与偏好设置」中可随时调整：\n" +
                    "· 默认搜索引擎与内置浏览器内核 UA\n" +
                    "· 广告拦截开关与嗅探文件类型过滤 (视频 / 音频 / 文档压缩包)\n" +
                    "· HLS 并发线程数、HTTP 代理与导出相册/Downloads 目录"
            )
        )

        var currentStep = 0

        val pal = ThemeManager.current()
        val card = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            background = ThemeManager.makeRoundedBg(pal.bgPanel, 16f, pal.border, 1f, context)
            setPadding(56, 52, 56, 44)
        }

        val iconCircle = LinearLayout(context).apply {
            gravity = Gravity.CENTER
            background = GradientDrawable().apply {
                shape = GradientDrawable.OVAL
                setColor(pal.bgInput)
                setStroke(2, pal.border)
            }
            layoutParams = LinearLayout.LayoutParams(148, 148).apply {
                gravity = Gravity.CENTER_HORIZONTAL
                bottomMargin = 28
            }
        }
        val ivIcon = ImageView(context).apply {
            layoutParams = LinearLayout.LayoutParams(76, 76)
        }
        iconCircle.addView(ivIcon)
        card.addView(iconCircle)

        val tvSubtitle = TextView(context).apply {
            textSize = 12f
            gravity = Gravity.CENTER
            setTextColor(pal.accent)
        }
        card.addView(tvSubtitle)

        val tvTitle = TextView(context).apply {
            textSize = 18f
            gravity = Gravity.CENTER
            setTypeface(null, android.graphics.Typeface.BOLD)
            setTextColor(pal.textPrimary)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin = 10
                bottomMargin = 20
            }
        }
        card.addView(tvTitle)

        val tvBody = TextView(context).apply {
            textSize = 13f
            setLineSpacing(6f, 1.15f)
            setTextColor(pal.textSecondary)
            background = ThemeManager.makeRoundedBg(pal.bgCard, 12f, pal.border, 1f, context)
            setPadding(34, 30, 34, 30)
            minLines = 6
        }
        card.addView(tvBody)

        val dotsRow = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin = 28
                bottomMargin = 24
            }
        }
        val dots = steps.map {
            View(context).apply {
                layoutParams = LinearLayout.LayoutParams(18, 18).apply { marginEnd = 14 }
            }
        }
        dots.forEach { dotsRow.addView(it) }
        card.addView(dotsRow)

        val btnRow = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        val btnSkip = Button(context).apply {
            text = "跳过"
            ThemeManager.styleCompactButton(this, pal.bgInput, pal.textPrimary, pal.border, 8f, 12.5f, 14f, 10f, 40f)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = 16 }
        }
        val btnNext = Button(context).apply {
            ThemeManager.styleCompactButton(this, pal.accent, ThemeManager.contrastOn(pal.accent), 0, 8f, 13f, 16f, 10f, 40f)
            setTypeface(null, android.graphics.Typeface.BOLD)
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.6f)
        }
        btnRow.addView(btnSkip)
        btnRow.addView(btnNext)
        card.addView(btnRow)

        val dialog = ThemeManager.dialogBuilder(context)
            .setView(card)
            .setCancelable(force)
            .create()

        fun renderStep() {
            val s = steps[currentStep]
            ivIcon.setImageResource(s.iconRes)
            ivIcon.setColorFilter(ContextCompat.getColor(context, s.tintRes))
            tvSubtitle.text = s.subtitle
            tvTitle.text = s.title
            tvBody.text = s.body

            dots.forEachIndexed { idx, v ->
                val active = idx == currentStep
                v.background = GradientDrawable().apply {
                    shape = GradientDrawable.OVAL
                    setColor(
                        ContextCompat.getColor(
                            context,
                            if (active) R.color.accent_cyan else R.color.border_subtle
                        )
                    )
                }
            }

            btnSkip.text = if (currentStep == 0) "跳过引导" else "上一步"
            btnNext.text = if (currentStep == steps.lastIndex) "立即体验" else "下一步"
        }

        btnSkip.setOnClickListener {
            if (currentStep == 0) {
                AppConfig.hasSeenGuide = true
                dialog.dismiss()
            } else {
                currentStep--
                renderStep()
            }
        }

        btnNext.setOnClickListener {
            if (currentStep < steps.lastIndex) {
                currentStep++
                renderStep()
            } else {
                AppConfig.hasSeenGuide = true
                dialog.dismiss()
            }
        }

        renderStep()
        dialog.show()
    }

    private fun showSpotlightOverlay(activity: Activity) {
        val decor = activity.window?.decorView as? ViewGroup ?: return
        val existing = decor.findViewWithTag<View>("starstream_spotlight_overlay")
        if (existing != null) decor.removeView(existing)

        val steps = listOf(
            SpotlightTarget(
                R.id.btn_toolbar_browser,
                "1. 内置嗅探浏览器",
                "点击此处进入内置多内核浏览器，支持访问网页播放视频时自动嗅探 M3U8/MP4/音频/图片，并自动置顶你记录的网站偏好。"
            ),
            SpotlightTarget(
                R.id.btn_toolbar_parser,
                "2. 全网视频 / 同系列解析",
                "粘贴网页或分享链接即可提取直链、抓取多集选集并支持编辑删减 M3U8 广告片段。"
            ),
            SpotlightTarget(
                R.id.btn_toolbar_select,
                "3. 多选批量管理",
                "开启多选后点选任务卡片，操作任意一项即可批量暂停、继续、改参数或删除。"
            ),
            SpotlightTarget(
                R.id.btn_toolbar_more,
                "4. 工具箱与功能菜单",
                "内置手机端多媒体工具箱（格式转换、全机视频扫描导出相册、清理缓存与多余分片）、巡检清理及全部暂停/继续。"
            ),
            SpotlightTarget(
                R.id.btn_open_drawer,
                "5. 侧边栏导航与网站偏好",
                "从左侧滑出菜单可快速进入多媒体工具箱、网站默认配置与偏好记忆、设置中心、主题壁纸与分享支持。"
            ),
            SpotlightTarget(
                R.id.tab_all,
                "6. 队列分类与下拉刷新",
                "在此切换「全部 / 队列中 / 已完成」视图，列表区域下拉即可刷新全部未关闭令牌刷新任务的凭证。"
            ),
            SpotlightTarget(
                R.id.fab_add_download,
                "7. 新建直链 / 解析任务",
                "点击右下角 + 按钮，随时粘贴直链下载或跳转深度解析。"
            ),
            SpotlightTarget(
                R.id.rv_downloads,
                "8. 任务详情、补齐分片与去广告",
                "点击任务右侧「更多 -> 任务详情与编辑」可查看网址、报错、未下载分片，并直接改名/改代理/改格式/关令牌刷新或补齐缺失分片。"
            )
        )

        val pal = ThemeManager.current()
        val overlay = object : FrameLayout(activity) {
            private val scrimPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                color = Color.argb(190, 6, 10, 20)
            }
            private val clearPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                xfermode = PorterDuffXfermode(PorterDuff.Mode.CLEAR)
            }
            private val ringPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                style = Paint.Style.STROKE
                strokeWidth = 6f
                color = pal.accent
            }
            var holeRect: RectF = RectF()
            var isCircle: Boolean = false

            init {
                tag = "starstream_spotlight_overlay"
                setLayerType(LAYER_TYPE_SOFTWARE, null)
                setWillNotDraw(false)
                isClickable = true
                isFocusable = true
            }

            override fun onDraw(canvas: Canvas) {
                super.onDraw(canvas)
                canvas.drawRect(0f, 0f, width.toFloat(), height.toFloat(), scrimPaint)
                if (!holeRect.isEmpty) {
                    if (isCircle) {
                        val r = maxOf(holeRect.width(), holeRect.height()) / 2f + 10f
                        canvas.drawCircle(holeRect.centerX(), holeRect.centerY(), r, clearPaint)
                        canvas.drawCircle(holeRect.centerX(), holeRect.centerY(), r, ringPaint)
                    } else {
                        canvas.drawRoundRect(holeRect, 24f, 24f, clearPaint)
                        canvas.drawRoundRect(holeRect, 24f, 24f, ringPaint)
                    }
                }
            }
        }

        val card = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            background = ThemeManager.makeRoundedBg(pal.bgPanel, 14f, pal.accent, 2f, activity)
            setPadding(36, 30, 36, 26)
        }
        val tvBadge = TextView(activity).apply {
            textSize = 11.5f
            setTextColor(pal.accent)
            setTypeface(null, android.graphics.Typeface.BOLD)
        }
        val tvTitle = TextView(activity).apply {
            textSize = 16f
            setTextColor(pal.textPrimary)
            setTypeface(null, android.graphics.Typeface.BOLD)
            setPadding(0, 8, 0, 10)
        }
        val tvBody = TextView(activity).apply {
            textSize = 13f
            setTextColor(pal.textSecondary)
            setLineSpacing(6f, 1.15f)
        }
        val btnRow = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, 22, 0, 0)
        }
        val btnSkip = Button(activity).apply {
            text = "跳过"
            ThemeManager.styleCompactButton(this, pal.bgInput, pal.textSecondary, pal.border, 8f, 12f, 12f, 8f, 38f)
        }
        val btnPrev = Button(activity).apply {
            text = "上一步"
            ThemeManager.styleCompactButton(this, pal.bgInput, pal.textPrimary, pal.border, 8f, 12f, 12f, 8f, 38f)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { marginEnd = 10 }
        }
        val btnNext = Button(activity).apply {
            text = "下一步"
            setTypeface(null, android.graphics.Typeface.BOLD)
            ThemeManager.styleCompactButton(this, pal.accent, ThemeManager.contrastOn(pal.accent), pal.accent, 8f, 12.5f, 14f, 8f, 38f)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        btnRow.addView(btnSkip, LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        btnRow.addView(View(activity), LinearLayout.LayoutParams(0, 1, 1f))
        btnRow.addView(btnPrev)
        btnRow.addView(btnNext)

        card.addView(tvBadge)
        card.addView(tvTitle)
        card.addView(tvBody)
        card.addView(btnRow)

        val cardLp = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            marginStart = 44
            marginEnd = 44
        }
        overlay.addView(card, cardLp)

        var stepIdx = 0
        fun finishGuide() {
            AppConfig.hasSeenGuide = true
            AppConfig.hasSeenSpotlightGuide = true
            decor.removeView(overlay)
        }

        fun renderSpotlightStep() {
            val st = steps[stepIdx]
            tvBadge.text = "按键引导 ${stepIdx + 1} / ${steps.size}"
            tvTitle.text = st.title
            tvBody.text = st.body
            btnPrev.visibility = if (stepIdx > 0) View.VISIBLE else View.GONE
            btnNext.text = if (stepIdx == steps.lastIndex) "完成教程" else "下一步"

            val target = activity.findViewById<View>(st.viewId)
            val loc = IntArray(2)
            val ovLoc = IntArray(2)
            overlay.getLocationOnScreen(ovLoc)
            if (target != null && target.width > 0 && target.height > 0) {
                target.getLocationOnScreen(loc)
                val left = (loc[0] - ovLoc[0]).toFloat() - 10f
                val top = (loc[1] - ovLoc[1]).toFloat() - 10f
                val w = target.width.toFloat() + 20f
                val h = (if (st.viewId == R.id.rv_downloads && target.height > 320) 260f else target.height.toFloat()) + 20f
                overlay.holeRect = RectF(left, top, left + w, top + h)
                overlay.isCircle = maxOf(w, h) < 180f
            } else {
                overlay.holeRect = RectF(overlay.width / 2f - 100f, 120f, overlay.width / 2f + 100f, 220f)
                overlay.isCircle = false
            }

            // 根据高亮框位置自动把提示卡片置于上方或下方
            val lp = card.layoutParams as FrameLayout.LayoutParams
            val holeCenterY = overlay.holeRect.centerY()
            if (holeCenterY < overlay.height * 0.48f) {
                lp.gravity = Gravity.TOP
                lp.topMargin = (overlay.holeRect.bottom + 36f).toInt().coerceAtMost((overlay.height - 520).coerceAtLeast(180))
                lp.bottomMargin = 0
            } else {
                lp.gravity = Gravity.BOTTOM
                lp.bottomMargin = (overlay.height - overlay.holeRect.top + 36f).toInt().coerceAtLeast(120)
                lp.topMargin = 0
            }
            card.layoutParams = lp
            overlay.invalidate()
        }

        btnSkip.setOnClickListener { finishGuide() }
        btnPrev.setOnClickListener {
            if (stepIdx > 0) {
                stepIdx--
                renderSpotlightStep()
            }
        }
        btnNext.setOnClickListener {
            if (stepIdx < steps.lastIndex) {
                stepIdx++
                renderSpotlightStep()
            } else {
                finishGuide()
            }
        }

        decor.addView(overlay, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        overlay.post { renderSpotlightStep() }
    }
}

data class IconMenuItem(
    @DrawableRes val iconRes: Int,
    val title: String,
    val subtitle: String = ""
)

fun showIconMenuDialog(
    context: Context,
    title: String,
    items: List<IconMenuItem>,
    onSelect: (Int) -> Unit
) {
    val pal = ThemeManager.current()
    val adapter = object : ArrayAdapter<IconMenuItem>(context, 0, items) {
        override fun getView(position: Int, convertView: View?, parent: ViewGroup): View {
            val row = (convertView as? LinearLayout) ?: LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                setPadding(44, 28, 44, 28)
            }
            row.removeAllViews()
            val item = items[position]

            val iv = ImageView(context).apply {
                setImageResource(item.iconRes)
                setColorFilter(pal.accent)
                layoutParams = LinearLayout.LayoutParams(50, 50).apply { marginEnd = 30 }
            }
            row.addView(iv)

            val col = LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
            col.addView(TextView(context).apply {
                text = item.title
                textSize = 14.5f
                setTextColor(pal.textPrimary)
            })
            if (item.subtitle.isNotBlank()) {
                col.addView(TextView(context).apply {
                    text = item.subtitle
                    textSize = 11.5f
                    setTextColor(pal.textMuted)
                })
            }
            row.addView(col)
            return row
        }
    }

    ThemeManager.dialogBuilder(context)
        .setTitle(title)
        .setAdapter(adapter) { _, which -> onSelect(which) }
        .setNegativeButton("取消", null)
        .show()
}
