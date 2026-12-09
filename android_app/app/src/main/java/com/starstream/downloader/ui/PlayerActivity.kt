package com.starstream.downloader.ui

import android.content.Intent
import android.graphics.Color
import android.media.MediaPlayer
import android.media.audiofx.LoudnessEnhancer
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.ImageButton
import android.widget.LinearLayout
import android.widget.MediaController
import android.widget.ProgressBar
import android.widget.SeekBar
import android.widget.TextView
import android.widget.Toast
import android.widget.VideoView
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import com.starstream.downloader.R
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * 极速边下边看内置播放器：通过 LocalStreamProxy 边下载边缓冲起播，支持一键调用外部软件在线预览
 */
class PlayerActivity : AppCompatActivity() {

    private lateinit var videoView: VideoView
    private lateinit var progressBar: ProgressBar
    private var playUrl: String = ""
    private var videoTitle: String = ""
    private var loudnessEnhancer: LoudnessEnhancer? = null
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        playUrl = intent?.getStringExtra("play_url") ?: ""
        videoTitle = intent?.getStringExtra("title") ?: "边下边看"
        if (playUrl.isBlank()) {
            finish()
            return
        }

        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Color.BLACK)
        }
        ViewCompat.setOnApplyWindowInsetsListener(root) { v, wi ->
            val insets = wi.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
            v.setPadding(insets.left, insets.top, insets.right, insets.bottom)
            wi
        }

        // 顶部栏：返回 + 标题 + 调用外部软件播放
        val topBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setBackgroundColor(ContextCompat.getColor(this@PlayerActivity, R.color.bg_panel))
            setPadding(16, 16, 24, 16)
        }
        topBar.addView(ImageButton(this).apply {
            setImageResource(R.drawable.ic_back)
            setColorFilter(Color.WHITE)
            background = null
            setPadding(16, 16, 16, 16)
            setOnClickListener { finish() }
        })
        topBar.addView(TextView(this).apply {
            text = videoTitle
            setTextColor(Color.WHITE)
            textSize = 15f
            maxLines = 1
            ellipsize = android.text.TextUtils.TruncateAt.END
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        })
        topBar.addView(TextView(this).apply {
            text = "外部播放器打开"
            setTextColor(ContextCompat.getColor(this@PlayerActivity, R.color.accent_cyan))
            textSize = 12.5f
            setBackgroundResource(R.drawable.bg_input)
            setPadding(24, 12, 24, 12)
            setOnClickListener { openInExternalPlayer() }
        })
        root.addView(topBar)

        val videoBox = android.widget.FrameLayout(this).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f)
        }
        videoView = VideoView(this).apply {
            layoutParams = android.widget.FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT,
                Gravity.CENTER
            )
        }
        progressBar = ProgressBar(this).apply {
            layoutParams = android.widget.FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT,
                ViewGroup.LayoutParams.WRAP_CONTENT,
                Gravity.CENTER
            )
        }
        videoBox.addView(videoView)
        videoBox.addView(progressBar)
        root.addView(videoBox)

        // 倍速(最高16x)与音量控制条(最高800倍)
        var currentMediaPlayer: MediaPlayer? = null
        var currentSpeed = 1.0f
        var currentVolume = 1.0f
        var currentBoostMult = 1.0f
        var isMuted = false

        fun applyPlayerParams(mp: MediaPlayer?) {
            if (mp == null) return
            try {
                val vol = if (isMuted) 0f else currentVolume
                mp.setVolume(vol, vol)
                if (loudnessEnhancer != null) {
                    val gainMb = if (isMuted || currentBoostMult <= 1f) 0 else (2000.0 * kotlin.math.log10(currentBoostMult.toDouble())).toInt()
                    loudnessEnhancer?.setTargetGain(gainMb)
                    loudnessEnhancer?.enabled = !isMuted && currentBoostMult > 1f
                }
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
                    try {
                        val params = mp.playbackParams
                        params.speed = currentSpeed
                        mp.playbackParams = params
                    } catch (_: IllegalArgumentException) {
                        val safeFallback = currentSpeed.coerceAtMost(8.0f)
                        try {
                            val params = mp.playbackParams
                            params.speed = safeFallback
                            mp.playbackParams = params
                            Toast.makeText(this, "当前设备硬件解码最高支持 ${safeFallback}x 倍速", Toast.LENGTH_SHORT).show()
                        } catch (_: Throwable) {}
                    }
                }
            } catch (_: Throwable) {}
        }

        val controlPanel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Color.parseColor("#141720"))
            setPadding(24, 14, 24, 20)
        }

        val speedScroll = android.widget.HorizontalScrollView(this).apply { isHorizontalScrollBarEnabled = false }
        val speedRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        speedRow.addView(TextView(this).apply {
            text = "倍速"
            setTextColor(Color.parseColor("#94A3B8"))
            textSize = 12f
            setPadding(0, 0, 14, 0)
        })
        val speedRates = listOf(0.5f, 1.0f, 1.5f, 2.0f, 4.0f, 8.0f, 12.0f, 16.0f)
        val speedButtons = mutableListOf<TextView>()
        fun refreshSpeedButtons() {
            speedButtons.forEachIndexed { idx, tv ->
                val active = kotlin.math.abs(speedRates[idx] - currentSpeed) < 0.02f
                tv.setTextColor(if (active) Color.parseColor("#60A5FA") else Color.parseColor("#CBD5E1"))
                tv.setBackgroundColor(if (active) Color.parseColor("#1E3A8A") else Color.parseColor("#232734"))
            }
        }
        speedRates.forEach { r ->
            val btn = TextView(this).apply {
                text = if (r == 1.0f) "1x" else "${r}x".replace(".0x", "x")
                textSize = 11.5f
                setPadding(16, 8, 16, 8)
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    marginEnd = 8
                }
                setOnClickListener {
                    currentSpeed = r
                    refreshSpeedButtons()
                    applyPlayerParams(currentMediaPlayer)
                }
            }
            speedButtons.add(btn)
            speedRow.addView(btn)
        }
        refreshSpeedButtons()
        speedScroll.addView(speedRow)
        controlPanel.addView(speedScroll)

        val volRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, 12, 0, 0)
        }
        val volLabel = TextView(this).apply {
            text = "100%"
            setTextColor(Color.parseColor("#E2E8F0"))
            textSize = 12f
            minWidth = 96
        }
        val muteBtn = TextView(this).apply {
            text = "🔊 音量"
            setTextColor(Color.parseColor("#CBD5E1"))
            textSize = 12f
            setBackgroundColor(Color.parseColor("#232734"))
            setPadding(16, 8, 16, 8)
            setOnClickListener {
                isMuted = !isMuted
                text = if (isMuted) "🔇 静音" else "🔊 音量"
                applyPlayerParams(currentMediaPlayer)
            }
        }
        val volSeek = SeekBar(this).apply {
            max = 100
            progress = 100
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply {
                marginStart = 14
                marginEnd = 10
            }
            setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
                override fun onProgressChanged(sb: SeekBar?, p: Int, fromUser: Boolean) {
                    currentVolume = (p / 100f).coerceIn(0f, 1f)
                    if (p > 0 && isMuted) {
                        isMuted = false
                        muteBtn.text = "🔊 音量"
                    }
                    volLabel.text = if (currentBoostMult > 1f) "${currentBoostMult.toInt()}倍" else "$p%"
                    applyPlayerParams(currentMediaPlayer)
                }
                override fun onStartTrackingTouch(sb: SeekBar?) {}
                override fun onStopTrackingTouch(sb: SeekBar?) {}
            })
        }
        volRow.addView(muteBtn)
        volRow.addView(volSeek)
        volRow.addView(volLabel)
        controlPanel.addView(volRow)

        val boostScroll = android.widget.HorizontalScrollView(this).apply {
            isHorizontalScrollBarEnabled = false
            setPadding(0, 10, 0, 0)
        }
        val boostRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        boostRow.addView(TextView(this).apply {
            text = "放大"
            setTextColor(Color.parseColor("#94A3B8"))
            textSize = 12f
            setPadding(0, 0, 14, 0)
        })
        listOf(1f, 3f, 8f, 20f, 100f, 400f, 800f).forEach { mult ->
            boostRow.addView(TextView(this).apply {
                text = "${mult.toInt()}倍"
                textSize = 11.5f
                setTextColor(Color.parseColor("#38BDF8"))
                setBackgroundColor(Color.parseColor("#232734"))
                setPadding(16, 8, 16, 8)
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    marginEnd = 8
                }
                setOnClickListener {
                    currentBoostMult = mult
                    currentVolume = 1.0f
                    isMuted = false
                    muteBtn.text = "🔊 音量"
                    volSeek.progress = 100
                    volLabel.text = if (mult > 1f) "${mult.toInt()}倍" else "100%"
                    applyPlayerParams(currentMediaPlayer)
                }
            })
        }
        boostScroll.addView(boostRow)
        controlPanel.addView(boostScroll)
        root.addView(controlPanel)

        setContentView(root)

        val mc = MediaController(this)
        mc.setAnchorView(videoView)
        videoView.setMediaController(mc)

        videoView.setOnPreparedListener { mp ->
            progressBar.visibility = View.GONE
            currentMediaPlayer = mp
            try {
                loudnessEnhancer?.release()
                loudnessEnhancer = LoudnessEnhancer(mp.audioSessionId)
            } catch (_: Throwable) {}
            applyPlayerParams(mp)
            mp.start()
        }
        videoView.setOnErrorListener { _, _, _ ->
            progressBar.visibility = View.GONE
            Toast.makeText(this, "当前编码建议使用外部播放器（如 VLC / MX Player）在线播放", Toast.LENGTH_LONG).show()
            true
        }

        scope.launch {
            val resolved = withContext(Dispatchers.IO) { playUrl }
            videoView.setVideoURI(Uri.parse(resolved))
            videoView.requestFocus()
        }
    }

    private fun openInExternalPlayer() {
        try {
            val intent = Intent(Intent.ACTION_VIEW).apply {
                setDataAndType(Uri.parse(playUrl), "video/*")
            }
            startActivity(Intent.createChooser(intent, "选择外部播放器在线播放"))
        } catch (_: Throwable) {
            Toast.makeText(this, "未找到可用的外部视频播放器", Toast.LENGTH_SHORT).show()
        }
    }

    override fun onDestroy() {
        scope.cancel()
        try {
            loudnessEnhancer?.release()
            loudnessEnhancer = null
        } catch (_: Throwable) {}
        try {
            videoView.stopPlayback()
        } catch (_: Throwable) {}
        super.onDestroy()
    }
}
