package com.starstream.downloader.core

import android.content.Context
import kotlinx.coroutines.*
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.CopyOnWriteArrayList

object TaskManager {
    private val tasks = CopyOnWriteArrayList<DownloadTask>()
    private val runners = ConcurrentHashMap<String, DownloadRunner>()
    private val retryingIds = ConcurrentHashMap.newKeySet<String>()
    private val listeners = CopyOnWriteArrayList<() -> Unit>()
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)

    @Volatile
    private var appContext: Context? = null

    @Volatile
    private var initialized = false

    @Volatile
    private var patrolStarted = false

    fun init(context: Context) {
        if (!initialized) {
            synchronized(this) {
                if (!initialized) {
                    appContext = context.applicationContext
                    loadTasksLocked()
                    initialized = true
                }
            }
        }
        startPatrolLoopIfNeeded()
    }

    private fun ensureInit(context: Context?) {
        if (!initialized && context != null) init(context)
    }

    private fun loadTasksLocked() {
        val ctx = appContext ?: return
        val file = File(ctx.filesDir, "tasks_v1.json")
        if (!file.exists()) return
        try {
            val arr = JSONArray(file.readText())
            for (i in 0 until arr.length()) {
                val o = arr.getJSONObject(i)
                val statusStr = o.optString("status", TaskStatus.PAUSED.name)
                var st = try { TaskStatus.valueOf(statusStr) } catch (_: Exception) { TaskStatus.PAUSED }
                val prog = o.optInt("progress", 0)
                var outPath = o.optString("outputPath")
                val hMap = mutableMapOf<String, String>()
                o.optJSONObject("headers")?.let { ho ->
                    val keys = ho.keys()
                    while (keys.hasNext()) {
                        val k = keys.next()
                        hMap[k] = ho.optString(k)
                    }
                }
                val taskObj = DownloadTask(
                    id = o.optString("id"),
                    title = o.optString("title", "未命名任务"),
                    url = o.optString("url"),
                    audioUrl = o.optString("audioUrl"),
                    coverUrl = o.optString("coverUrl"),
                    pageUrl = o.optString("pageUrl"),
                    mediaType = o.optString("mediaType", "video"),
                    resolution = o.optString("resolution"),
                    durationSec = o.optInt("durationSec", 0),
                    subDir = o.optString("subDir"),
                    headers = hMap,
                    status = st,
                    progress = prog,
                    downloadedBytes = o.optLong("downloadedBytes", 0L),
                    totalBytes = o.optLong("totalBytes", 0L),
                    speedText = o.optString("speedText"),
                    outputPath = outPath,
                    exportedUri = o.optString("exportedUri"),
                    errorMsg = o.optString("errorMsg"),
                    threadOverride = o.optInt("threadOverride", 0),
                    segmentStart = o.optInt("segmentStart", 0),
                    segmentEnd = o.optInt("segmentEnd", 0),
                    transcodeMp4 = o.optBoolean("transcodeMp4", false),
                    keepSegments = o.optBoolean("keepSegments", false),
                    baseTitle = o.optString("baseTitle", ""),
                    segmentsOnly = o.optBoolean("segmentsOnly", false),
                    mergeScope = o.optString("mergeScope", "with_existing").ifBlank { "with_existing" },
                    targetFolder = o.optString("targetFolder", ""),
                    cacheFolderPath = o.optString("cacheFolderPath", ""),
                    missingSegmentsSummary = o.optString("missingSegmentsSummary", ""),
                    targetFormat = o.optString("targetFormat", ""),
                    proxyOverride = o.optString("proxyOverride", ""),
                    tokenRefreshEnabled = if (o.isNull("tokenRefreshEnabled")) null else o.optBoolean("tokenRefreshEnabled"),
                    excludedSegments = buildList {
                        o.optJSONArray("excludedSegments")?.let { ex ->
                            for (j in 0 until ex.length()) add(ex.optInt(j))
                        }
                    },
                    keepAllSegments = o.optBoolean("keepAllSegments", false),
                    autoFilterAds = if (!o.has("autoFilterAds") || o.isNull("autoFilterAds")) null else o.optBoolean("autoFilterAds")
                )

                // 启动自愈核查：若历史任务已达 98%+ 或本地已存在有效输出文件，直接标为已完成
                if (st in listOf(TaskStatus.DOWNLOADING, TaskStatus.WAITING, TaskStatus.MUXING, TaskStatus.PAUSED)) {
                    val found = if (!taskObj.segmentsOnly && (prog >= 98 || outPath.isNotBlank())) findValidCompletedFile(ctx, taskObj) else null
                    if (found != null) {
                        taskObj.status = TaskStatus.COMPLETED
                        taskObj.progress = 100
                        taskObj.outputPath = found.absolutePath
                        taskObj.totalBytes = found.length()
                        taskObj.downloadedBytes = found.length()
                        taskObj.speedText = "完成"
                        cleanupTempDirs(ctx, taskObj.id)
                    } else if (st in listOf(TaskStatus.DOWNLOADING, TaskStatus.WAITING, TaskStatus.MUXING)) {
                        taskObj.status = TaskStatus.PAUSED
                        taskObj.speedText = "已暂停"
                    }
                }
                tasks.add(taskObj)
            }
        } catch (_: Exception) {}
    }

    private fun startPatrolLoopIfNeeded() {
        if (patrolStarted) return
        patrolStarted = true
        scope.launch(Dispatchers.IO) {
            delay(2000)
            while (true) {
                try {
                    val ctx = appContext
                    if (ctx != null) runPatrol(ctx, forceCleanup = true)
                } catch (_: Throwable) {}
                delay(4000)
            }
        }
    }

    private fun isValidOutputFile(f: File): Boolean {
        if (!f.exists() || !f.isFile || f.length() < 64L) return false
        return !AndroidMediaMuxer.isHtmlOrInvalidFile(f)
    }

    private fun findValidCompletedFile(ctx: Context, task: DownloadTask): File? {
        if (task.segmentsOnly) return null
        if (task.outputPath.isNotBlank()) {
            val f = File(task.outputPath)
            if (isValidOutputFile(f)) return f
        }
        val workRoot = File(ctx.getExternalFilesDir(null), "downloads")
        val outDir = if (task.subDir.isNotBlank()) File(workRoot, task.subDir) else workRoot
        if (!outDir.exists()) return null
        val safeName = task.title.replace(Regex("[\\\\/*?:\"<>|]"), "_").trim()
        if (safeName.isBlank()) return null
        val base = safeName.substringBeforeLast('.').ifBlank { safeName }
        val exts = listOf(
            "mp4", "mkv", "ts", "flv", "mov", "webm",
            "m4a", "mp3", "aac", "flac", "wav", "ogg", "opus",
            "jpg", "jpeg", "png", "webp", "gif", "bmp", "avif", "heic", "svg",
            "pdf", "zip", "rar", "7z", "apk", "txt", "json", "csv", "doc", "docx", "xls", "xlsx"
        )
        for (ext in exts) {
            val cand = File(outDir, "$base.$ext")
            if (isValidOutputFile(cand)) return cand
        }
        val exact = File(outDir, safeName)
        if (isValidOutputFile(exact)) return exact
        return null
    }

    data class PatrolReport(val fixed: Int, val cleaned: Int, val kicked: Int)

    /**
     * 队列巡检与状态自愈系统：
     * 1. 清理已经退出的僵尸 Runner，防止占用并发槽位；
     * 2. 核查进度 >= 98% 或本地已有完整文件却卡在等待中/下载中的任务并转正为 COMPLETED；
     * 3. 清理已完成或孤儿任务的临时分片目录 (seg_*, dash_*, .parts_*)；
     * 4. 若队列存在空闲并发槽位，自动拉起 waiting 任务。
     */
    @Synchronized
    fun runPatrol(context: Context, forceCleanup: Boolean = true): PatrolReport {
        ensureInit(context)
        val ctx = context.applicationContext
        var fixed = 0
        var cleaned = 0
        var kicked = 0
        var changed = false

        // 1. 清理意外退出的死亡 Runner（保留刚启动 6s 内或正在收尾的 Runner，避免抢跑重入）
        val patrolNowMs = System.currentTimeMillis()
        val deadIds = runners.entries
            .filter { !it.value.isAlive() && !it.value.isFinishing && (patrolNowMs - it.value.startedAtMs > 6000L) }
            .map { it.key }
        for (id in deadIds) {
            runners.remove(id)
            val t = tasks.find { it.id == id }
            if (t != null && t.status in listOf(TaskStatus.DOWNLOADING, TaskStatus.WAITING, TaskStatus.MUXING)) {
                val found = findValidCompletedFile(ctx, t)
                if (found != null) {
                    promoteTaskCompleted(ctx, t, found)
                    fixed++
                } else if (t.status in listOf(TaskStatus.DOWNLOADING, TaskStatus.MUXING)) {
                    t.status = TaskStatus.ERROR
                    t.speedText = "异常中断"
                    if (t.errorMsg.isBlank()) t.errorMsg = "下载线程意外退出，请手动重试"
                }
                changed = true
            }
        }

        // 2. 核查卡在 WAITING / DOWNLOADING / MUXING 的已完成或掉线任务
        for (t in tasks) {
            if (t.status == TaskStatus.COMPLETED) {
                if (forceCleanup) cleaned += cleanupTempDirs(ctx, t.id)
                continue
            }
            if (runners.containsKey(t.id) || retryingIds.contains(t.id)) continue

            val looksDone = t.progress >= 98 ||
                (t.totalBytes > 4096L && t.downloadedBytes >= (t.totalBytes * 0.99).toLong()) ||
                t.outputPath.isNotBlank()
            if (t.status in listOf(TaskStatus.WAITING, TaskStatus.DOWNLOADING, TaskStatus.MUXING) && looksDone) {
                val found = findValidCompletedFile(ctx, t)
                if (found != null) {
                    promoteTaskCompleted(ctx, t, found)
                    fixed++
                    cleaned += cleanupTempDirs(ctx, t.id)
                    changed = true
                    continue
                }
            }

            // 孤立的 DOWNLOADING/MUXING 状态归位为 PAUSED，不再静默重回 WAITING 引发重复下载
            if (t.status in listOf(TaskStatus.DOWNLOADING, TaskStatus.MUXING) && !runners.containsKey(t.id)) {
                t.status = TaskStatus.PAUSED
                t.speedText = "已中断"
                kicked++
                changed = true
            }
        }

        // 3. 清理已完成或失效孤儿分片目录
        if (forceCleanup) {
            val nowMs = System.currentTimeMillis()
            ctx.cacheDir.listFiles()?.forEach { f ->
                if (f.isDirectory && (f.name.startsWith("seg_") || f.name.startsWith("dash_"))) {
                    val tid = f.name.substringAfter('_')
                    val owner = tasks.find { it.id == tid }
                    if ((owner == null && nowMs - f.lastModified() > 45_000L) || owner?.status == TaskStatus.COMPLETED) {
                        if (f.deleteRecursively()) cleaned++
                    }
                }
            }
            val dlRoot = File(ctx.getExternalFilesDir(null), "downloads")
            if (dlRoot.exists()) {
                dlRoot.walkTopDown().maxDepth(3).filter { it.isDirectory && it.name.startsWith(".parts_") }.toList().forEach { pf ->
                    val targetName = pf.name.removePrefix(".parts_")
                    val parentOut = File(pf.parentFile, targetName)
                    if (isValidOutputFile(parentOut) || (nowMs - pf.lastModified() > 120_000L && runners.isEmpty())) {
                        if (pf.deleteRecursively()) cleaned++
                    }
                }
            }
        }

        if (changed) notifyChanged()
        schedulePendingTasks(ctx)
        return PatrolReport(fixed, cleaned, kicked)
    }

    private fun promoteTaskCompleted(ctx: Context, task: DownloadTask, outFile: File) {
        task.status = TaskStatus.COMPLETED
        task.progress = 100
        task.outputPath = outFile.absolutePath
        task.totalBytes = outFile.length()
        task.downloadedBytes = outFile.length()
        task.speedText = "完成"
        if (task.exportedUri.isBlank() && (AppConfig.saveToGallery || AppConfig.customSaveUri.isNotBlank())) {
            try {
                task.exportedUri = AndroidMediaMuxer.exportToPublicDownloads(ctx, outFile, task.subDir)
            } catch (_: Throwable) {}
        }
        cleanupTempDirs(ctx, task.id)
    }

    private fun serializeTasks(snapshot: List<DownloadTask>): JSONArray {
        val arr = JSONArray()
        snapshot.forEach { t ->
            arr.put(JSONObject().apply {
                put("id", t.id)
                put("title", t.title)
                put("url", t.url)
                put("audioUrl", t.audioUrl)
                put("coverUrl", t.coverUrl)
                put("pageUrl", t.pageUrl)
                put("mediaType", t.mediaType)
                put("resolution", t.resolution)
                put("durationSec", t.durationSec)
                put("subDir", t.subDir)
                put("headers", JSONObject(t.headers as Map<*, *>))
                put("status", t.status.name)
                put("progress", t.progress)
                put("downloadedBytes", t.downloadedBytes)
                put("totalBytes", t.totalBytes)
                put("speedText", t.speedText)
                put("outputPath", t.outputPath)
                put("exportedUri", t.exportedUri)
                put("errorMsg", t.errorMsg)
                put("threadOverride", t.threadOverride)
                put("segmentStart", t.segmentStart)
                put("segmentEnd", t.segmentEnd)
                put("transcodeMp4", t.transcodeMp4)
                put("keepSegments", t.keepSegments)
                put("baseTitle", t.baseTitle)
                put("segmentsOnly", t.segmentsOnly)
                put("mergeScope", t.mergeScope)
                put("targetFolder", t.targetFolder)
                put("cacheFolderPath", t.cacheFolderPath)
                put("missingSegmentsSummary", t.missingSegmentsSummary)
                put("targetFormat", t.targetFormat)
                put("proxyOverride", t.proxyOverride)
                if (t.tokenRefreshEnabled == null) put("tokenRefreshEnabled", JSONObject.NULL)
                else put("tokenRefreshEnabled", t.tokenRefreshEnabled)
                put("excludedSegments", JSONArray(t.excludedSegments))
                put("keepAllSegments", t.keepAllSegments)
                if (t.autoFilterAds == null) put("autoFilterAds", org.json.JSONObject.NULL) else put("autoFilterAds", t.autoFilterAds)
            })
        }
        return arr
    }

    fun exportTasksArray(context: Context): JSONArray {
        ensureInit(context)
        return serializeTasks(tasks.take(200))
    }

    fun importTasksArray(context: Context, arr: JSONArray): Int {
        ensureInit(context)
        var added = 0
        val existingIds = tasks.map { it.id }.toMutableSet()
        for (i in 0 until arr.length()) {
            val o = arr.optJSONObject(i) ?: continue
            val id = o.optString("id").ifBlank { UUID.randomUUID().toString().take(8) }
            if (existingIds.contains(id)) continue
            val statusStr = o.optString("status", TaskStatus.PAUSED.name)
            var st = try { TaskStatus.valueOf(statusStr) } catch (_: Exception) { TaskStatus.PAUSED }
            if (st == TaskStatus.DOWNLOADING || st == TaskStatus.WAITING || st == TaskStatus.MUXING) {
                st = TaskStatus.PAUSED
            }
            val hMap = mutableMapOf<String, String>()
            o.optJSONObject("headers")?.let { ho ->
                val keys = ho.keys()
                while (keys.hasNext()) {
                    val k = keys.next()
                    hMap[k] = ho.optString(k)
                }
            }
            tasks.add(
                DownloadTask(
                    id = id,
                    title = o.optString("title", "未命名任务"),
                    url = o.optString("url"),
                    audioUrl = o.optString("audioUrl"),
                    coverUrl = o.optString("coverUrl"),
                    pageUrl = o.optString("pageUrl"),
                    mediaType = o.optString("mediaType", "video"),
                    resolution = o.optString("resolution"),
                    durationSec = o.optInt("durationSec", 0),
                    subDir = o.optString("subDir"),
                    headers = hMap,
                    status = st,
                    progress = o.optInt("progress", 0),
                    downloadedBytes = o.optLong("downloadedBytes", 0L),
                    totalBytes = o.optLong("totalBytes", 0L),
                    speedText = o.optString("speedText"),
                    outputPath = o.optString("outputPath"),
                    exportedUri = o.optString("exportedUri"),
                    errorMsg = o.optString("errorMsg"),
                    threadOverride = o.optInt("threadOverride", 0),
                    segmentStart = o.optInt("segmentStart", 0),
                    segmentEnd = o.optInt("segmentEnd", 0),
                    transcodeMp4 = o.optBoolean("transcodeMp4", false),
                    keepSegments = o.optBoolean("keepSegments", false),
                    baseTitle = o.optString("baseTitle", ""),
                    segmentsOnly = o.optBoolean("segmentsOnly", false),
                    mergeScope = o.optString("mergeScope", "with_existing").ifBlank { "with_existing" },
                    targetFolder = o.optString("targetFolder", ""),
                    cacheFolderPath = o.optString("cacheFolderPath", ""),
                    missingSegmentsSummary = o.optString("missingSegmentsSummary", ""),
                    targetFormat = o.optString("targetFormat", ""),
                    proxyOverride = o.optString("proxyOverride", ""),
                    tokenRefreshEnabled = if (o.isNull("tokenRefreshEnabled")) null else o.optBoolean("tokenRefreshEnabled"),
                    excludedSegments = buildList {
                        o.optJSONArray("excludedSegments")?.let { ex ->
                            for (j in 0 until ex.length()) add(ex.optInt(j))
                        }
                    },
                    keepAllSegments = o.optBoolean("keepAllSegments", false),
                    autoFilterAds = if (!o.has("autoFilterAds") || o.isNull("autoFilterAds")) null else o.optBoolean("autoFilterAds")
                )
            )
            existingIds.add(id)
            added++
        }
        if (added > 0) notifyChanged(persist = true)
        return added
    }

    private val saveLock = Any()
    private val saveSeq = java.util.concurrent.atomic.AtomicLong(0L)
    @Volatile private var lastWrittenSeq = 0L

    private fun saveTasksAsync() {
        val ctx = appContext ?: return
        val (seq, jsonStr) = synchronized(this) {
            val s = saveSeq.incrementAndGet()
            val arr = serializeTasks(tasks.take(200))
            s to arr.toString()
        }
        scope.launch(Dispatchers.IO) {
            synchronized(saveLock) {
                if (seq < lastWrittenSeq) return@launch
                try {
                    val target = File(ctx.filesDir, "tasks_v1.json")
                    val tmp = File(ctx.filesDir, "tasks_v1.json.tmp")
                    tmp.writeText(jsonStr)
                    if (!tmp.renameTo(target)) {
                        target.writeText(jsonStr)
                        tmp.delete()
                    }
                    lastWrittenSeq = seq
                } catch (_: Exception) {}
            }
        }
    }

    fun addListener(cb: () -> Unit) {
        if (!listeners.contains(cb)) listeners.add(cb)
    }

    fun removeListener(cb: () -> Unit) {
        listeners.remove(cb)
    }

    private fun notifyChanged(persist: Boolean = true) {
        if (persist) saveTasksAsync()
        scope.launch {
            listeners.forEach { it() }
        }
    }

    fun getAllTasks(): List<DownloadTask> = tasks.toList()

    fun isTokenRefreshEnabled(task: DownloadTask): Boolean {
        return task.tokenRefreshEnabled ?: AppConfig.autoTokenRefresh
    }

    fun isAdFilterEnabled(task: DownloadTask): Boolean {
        if (task.keepAllSegments) return false
        return task.autoFilterAds ?: AppConfig.autoFilterM3u8Ads
    }

    @Synchronized
    fun addTask(context: Context, task: DownloadTask, autoStart: Boolean = true): DownloadTask {
        ensureInit(context)
        val siteCfg = AppConfig.getSiteConfig(task.pageUrl.ifBlank { task.url })
        if (siteCfg != null) {
            if (task.targetFormat.isBlank() && siteCfg.targetFormat !in setOf("", "auto")) {
                task.targetFormat = siteCfg.targetFormat
            }
            if (task.proxyOverride.isBlank() && siteCfg.proxy.isNotBlank()) {
                task.proxyOverride = siteCfg.proxy
            }
            if (task.tokenRefreshEnabled == null && siteCfg.tokenRefresh != null) {
                task.tokenRefreshEnabled = siteCfg.tokenRefresh
            }
            if (task.autoFilterAds == null) {
                task.autoFilterAds = siteCfg.autoFilterAds
            }
        }
        val activeDup = tasks.find {
            it.url == task.url &&
                it.audioUrl == task.audioUrl &&
                it.segmentStart == task.segmentStart &&
                it.segmentEnd == task.segmentEnd &&
                it.segmentsOnly == task.segmentsOnly &&
                it.status in listOf(TaskStatus.WAITING, TaskStatus.DOWNLOADING, TaskStatus.MUXING)
        }
        if (activeDup != null) return activeDup
        tasks.add(0, task)
        notifyChanged()
        if (autoStart) startTask(context, task.id)
        return task
    }

    fun addFromSniffed(
        context: Context,
        m: SniffedMedia,
        subDir: String = "",
        segmentStart: Int = 0,
        segmentEnd: Int = 0,
        transcodeMp4: Boolean = false,
        keepSegments: Boolean = false,
        segmentsOnly: Boolean = false,
        mergeScope: String = "with_existing",
        targetFolder: String = "",
        baseTitle: String = ""
    ): DownloadTask {
        val cleanBase = SegmentCacheHelper.stripSegmentSuffix(baseTitle.ifBlank { m.title })
        val finalTitle = if (segmentsOnly) {
            if (segmentStart > 0 && segmentEnd >= segmentStart) "$cleanBase [仅分片${segmentStart}-${segmentEnd}]"
            else "$cleanBase [仅分片]"
        } else {
            SegmentCacheHelper.resolveMergeOutputName(
                rawName = cleanBase,
                mergeScope = mergeScope,
                fallbackStart = segmentStart,
                fallbackEnd = segmentEnd
            )
        }
        val t = DownloadTask(
            id = UUID.randomUUID().toString().take(8),
            title = finalTitle,
            url = m.url,
            audioUrl = m.audioUrl,
            pageUrl = m.pageUrl,
            mediaType = if (m.audioUrl.isNotBlank()) (if (m.mediaType == "bili_dash") "bili_dash" else "dual_dash") else m.mediaType,
            resolution = m.resolution,
            durationSec = m.durationSec,
            subDir = subDir,
            headers = HashMap(m.headers),
            segmentStart = segmentStart,
            segmentEnd = segmentEnd,
            transcodeMp4 = transcodeMp4,
            keepSegments = segmentsOnly || keepSegments,
            baseTitle = cleanBase,
            segmentsOnly = segmentsOnly,
            mergeScope = mergeScope,
            targetFolder = targetFolder
        )
        return addTask(context, t, autoStart = true)
    }

    @Synchronized
    fun schedulePendingTasks(context: Context) {
        ensureInit(context)
        val ctx = context.applicationContext
        val limit = AppConfig.maxConcurrentTasks
        for (t in tasks) {
            if (runners.size >= limit) break
            if (t.status == TaskStatus.WAITING && !runners.containsKey(t.id) && !retryingIds.contains(t.id)) {
                if (t.progress >= 98 || t.outputPath.isNotBlank()) {
                    val found = findValidCompletedFile(ctx, t)
                    if (found != null) {
                        promoteTaskCompleted(ctx, t, found)
                        continue
                    }
                }
                launchRunner(ctx, t)
            }
        }
    }

    @Synchronized
    fun batchUpdateTasks(context: Context, taskIds: Collection<String>, threadOverride: Int?, restartActive: Boolean): Int {
        ensureInit(context)
        val ctx = context.applicationContext
        var cnt = 0
        val toRestart = mutableListOf<String>()
        for (t in tasks) {
            if (t.id !in taskIds) continue
            if (threadOverride != null) {
                t.threadOverride = threadOverride
            }
            cnt++
            if (restartActive && t.status in listOf(TaskStatus.DOWNLOADING, TaskStatus.WAITING, TaskStatus.PAUSED, TaskStatus.ERROR)) {
                toRestart.add(t.id)
            }
        }
        notifyChanged()
        if (restartActive) {
            toRestart.forEach { id ->
                retryingIds.remove(id)
                runners.remove(id)?.cancel(supersededByNew = true)
                val obj = tasks.find { it.id == id }
                if (obj != null && obj.status != TaskStatus.COMPLETED) {
                    obj.status = TaskStatus.WAITING
                }
            }
            schedulePendingTasks(ctx)
        }
        return cnt
    }

    @Synchronized
    private fun launchRunner(appCtx: Context, task: DownloadTask) {
        if (runners.containsKey(task.id)) return
        task.status = TaskStatus.DOWNLOADING
        task.errorMsg = ""
        val runner = DownloadRunner(appCtx, task) {
            notifyChanged(persist = false)
        }
        runners[task.id] = runner
        notifyChanged(persist = false)
        runner.start(scope) { finishedRunner, _, _ ->
            synchronized(this@TaskManager) {
                if (runners[task.id] === finishedRunner) {
                    runners.remove(task.id)
                }
                notifyChanged(persist = true)
                schedulePendingTasks(appCtx)
            }
        }
    }

    @Synchronized
    fun startTask(context: Context, taskId: String) {
        ensureInit(context)
        val task = tasks.find { it.id == taskId } ?: return
        if (task.status == TaskStatus.DOWNLOADING || task.status == TaskStatus.MUXING || runners.containsKey(taskId) || retryingIds.contains(taskId)) return
        runners.remove(taskId)?.cancel(supersededByNew = true)

        val appCtx = context.applicationContext
        if (runners.size >= AppConfig.maxConcurrentTasks) {
            task.status = TaskStatus.WAITING
            task.speedText = "排队等待 (上限 ${AppConfig.maxConcurrentTasks})"
            notifyChanged()
            return
        }
        launchRunner(appCtx, task)
    }

    @Synchronized
    fun pauseTask(taskId: String, context: Context? = null) {
        ensureInit(context)
        retryingIds.remove(taskId)
        runners.remove(taskId)?.cancel(supersededByNew = false)
        tasks.find { it.id == taskId }?.let {
            if (it.status == TaskStatus.DOWNLOADING || it.status == TaskStatus.WAITING || it.status == TaskStatus.MUXING) {
                it.status = TaskStatus.PAUSED
                it.speedText = "已暂停"
                notifyChanged()
            }
        }
        if (context != null) schedulePendingTasks(context)
    }

    /**
     * 重新尝试下载（清除旧失败/残缺缓存，自动刷新源站令牌并重新入队下载）
     */
    @Synchronized
    fun retryTask(context: Context, taskId: String) {
        ensureInit(context)
        val task = tasks.find { it.id == taskId } ?: return
        if (!retryingIds.add(taskId)) return
        runners.remove(taskId)?.cancel(supersededByNew = true)
        cleanupTempDirs(context.applicationContext, taskId)
        task.status = TaskStatus.WAITING
        task.progress = 0
        task.downloadedBytes = 0L
        task.errorMsg = ""
        task.speedText = "正在刷新令牌并重试..."
        notifyChanged()

        val appCtx = context.applicationContext
        scope.launch(Dispatchers.IO) {
            try {
                if (isTokenRefreshEnabled(task)) {
                    CredentialRefresher.refreshTaskCredentials(task, rotateUa = true)
                }
            } finally {
                synchronized(this@TaskManager) {
                    val stillActive = retryingIds.remove(taskId)
                    if (stillActive && task.status == TaskStatus.WAITING && !runners.containsKey(taskId)) {
                        if (runners.size >= AppConfig.maxConcurrentTasks) {
                            task.speedText = "排队等待 (上限 ${AppConfig.maxConcurrentTasks})"
                            notifyChanged()
                        } else {
                            launchRunner(appCtx, task)
                        }
                    }
                }
            }
        }
    }

    /**
     * 下载列表重命名（同步重命名任务标题与本地/已导出文件）
     */
    @Synchronized
    fun renameTask(context: Context, taskId: String, newTitle: String): Boolean {
        ensureInit(context)
        val cleanTitle = newTitle.trim()
        if (cleanTitle.isEmpty()) return false
        val task = tasks.find { it.id == taskId } ?: return false
        task.title = cleanTitle

        val safeBase = cleanTitle.replace(Regex("[\\\\/*?:\"<>|]"), "_").trim()
        if (safeBase.isNotEmpty() && task.outputPath.isNotBlank()) {
            val oldFile = File(task.outputPath)
            if (oldFile.exists()) {
                val ext = oldFile.extension.ifBlank { "mp4" }
                val newNameWithExt = "$safeBase.$ext"
                val newFile = File(oldFile.parentFile, newNameWithExt)
                if (oldFile.renameTo(newFile)) {
                    task.outputPath = newFile.absolutePath
                }
                if (task.exportedUri.isNotBlank()) {
                    task.exportedUri = AndroidMediaMuxer.renameExportedFile(context, task.exportedUri, newNameWithExt)
                }
            }
        }
        notifyChanged()
        return true
    }

    /**
     * 刷新全部未完成/队列/失败任务的下载令牌，并对正在下载的任务触发主动重建链路提速
     */
    suspend fun refreshAllTaskTokens(context: Context): Int = withContext(Dispatchers.IO) {
        ensureInit(context)
        val targets = tasks.filter { it.status != TaskStatus.COMPLETED && it.url.startsWith("http") && isTokenRefreshEnabled(it) }
        var count = 0
        for (t in targets) {
            try {
                CredentialRefresher.refreshTaskCredentials(t, rotateUa = true)
                runners[t.id]?.requestTokenBoost()
                if (t.status == TaskStatus.ERROR) {
                    t.errorMsg = ""
                    t.speedText = "令牌已刷新，点击重试可继续"
                } else if (t.status == TaskStatus.PAUSED || t.status == TaskStatus.WAITING) {
                    t.speedText = "令牌已刷新"
                }
                count++
            } catch (_: Exception) {}
        }
        notifyChanged()
        runPatrol(context, forceCleanup = true)
        count
    }

    fun boostTaskToken(context: Context, taskId: String, onDone: (Boolean) -> Unit) {
        ensureInit(context)
        val task = tasks.find { it.id == taskId } ?: return
        scope.launch(Dispatchers.IO) {
            val ok = CredentialRefresher.refreshTaskCredentials(task, rotateUa = true, force = true)
            runners[taskId]?.requestTokenBoost()
            notifyChanged()
            withContext(Dispatchers.Main) {
                if (task.status == TaskStatus.PAUSED || task.status == TaskStatus.ERROR) {
                    startTask(context, taskId)
                }
                onDone(ok)
            }
        }
    }

    @Synchronized
    fun updateTaskDetails(
        context: Context,
        taskId: String,
        newTitle: String,
        newUrl: String,
        newProxy: String,
        newTargetFormat: String,
        newTokenRefresh: Boolean?,
        excludedSegments: List<Int>,
        keepAllSegments: Boolean,
        newAutoFilterAds: Boolean? = null
    ) {
        ensureInit(context)
        val task = tasks.find { it.id == taskId } ?: return
        if (newTitle.isNotBlank() && newTitle.trim() != task.title) {
            renameTask(context, taskId, newTitle.trim())
        }
        if (newUrl.isNotBlank()) task.url = newUrl.trim()
        task.proxyOverride = newProxy.trim()
        task.targetFormat = newTargetFormat.trim().lowercase()
        task.tokenRefreshEnabled = newTokenRefresh
        task.autoFilterAds = newAutoFilterAds
        task.excludedSegments = excludedSegments.filter { it > 0 }.distinct().sorted()
        task.keepAllSegments = keepAllSegments
        notifyChanged()
    }

    /**
     * 对已完成任务在修改格式或删减广告片段后，重新导出一份新文件（支持保留或删除原源文件）。
     * 返回 Pair(status, message):
     *   status = "exported" -> 已导出完成
     *   status = "redownload" -> 缓存分片已清理且需要按新规则重新下载导出
     *   status = "failed" -> 失败
     */
    fun reexportCompletedTask(
        context: Context,
        taskId: String,
        newTargetFormat: String,
        keepSource: Boolean,
        exclusionsChanged: Boolean
    ): Pair<String, String> {
        ensureInit(context)
        val ctx = context.applicationContext
        val task = tasks.find { it.id == taskId } ?: return "failed" to "未找到对应任务"
        val oldOut = task.outputPath.trim()
        val oldFile = if (oldOut.isNotBlank()) File(oldOut) else null
        val fmt = newTargetFormat.trim().lowercase().trimStart('.')
        val safeBase = SegmentCacheHelper.sanitizeFileName(task.baseTitle.ifBlank { SegmentCacheHelper.stripSegmentSuffix(task.title) })
        val outDir = oldFile?.parentFile?.takeIf { it.exists() }
            ?: File(android.os.Environment.getExternalStoragePublicDirectory(android.os.Environment.DIRECTORY_MOVIES), "StarStream").apply { mkdirs() }

        val folder = if (task.cacheFolderPath.isNotBlank() && File(task.cacheFolderPath).exists()) {
            File(task.cacheFolderPath)
        } else {
            SegmentCacheHelper.resolveVideoSegmentFolder(ctx, task.url, safeBase, task.targetFolder)
        }
        val gaps = SegmentCacheHelper.inspectFolderGaps(folder)
        val hasCache = folder.exists() && gaps.presentCount > 0

        if (exclusionsChanged && hasCache) {
            val excl = task.excludedSegments.toMutableSet()
            val hasZero = folder.listFiles()?.any { it.name.contains("segment_00000") || it.name.contains("vseg_00000") } == true
            val segFiles = folder.listFiles()
                ?.filter { f ->
                    val low = f.name.lowercase()
                    f.isFile && (low.endsWith(".ts") || low.endsWith(".m4s")) && !low.startsWith("combined") && !low.startsWith("vseg_merged") && !low.startsWith("_") && f.length() > 0
                }
                ?.mapNotNull { f ->
                    val num = Regex("\\d+").findAll(f.name).lastOrNull()?.value?.toIntOrNull() ?: return@mapNotNull null
                    val idx1 = if (hasZero || f.name.contains("segment_00000") || f.name.contains("vseg_00000")) num + 1 else num
                    if (idx1 in excl) null else (idx1 to f)
                }
                ?.sortedBy { it.first }
                ?.map { it.second }
                ?: emptyList()
            if (segFiles.isNotEmpty()) {
                val tsFile = File(ctx.cacheDir, "reexport_${System.currentTimeMillis()}.mp4")
                val tmpMux = AndroidMediaMuxer.mergeSegmentsToMp4(
                    tmpDir = folder,
                    segFiles = segFiles,
                    outputMp4 = tsFile,
                    transcodeMp4 = task.transcodeMp4
                )
                if (tmpMux && tsFile.exists() && tsFile.length() > 64) {
                    val finalExt = if (fmt.isNotBlank() && fmt !in setOf("auto", "original")) fmt else "mp4"
                    var finalFile = File(outDir, "${safeBase}_去广告_${System.currentTimeMillis() % 10000}.$finalExt")
                    var seq = 1
                    while (finalFile.exists() || (oldFile != null && finalFile.absolutePath == oldFile.absolutePath)) {
                        finalFile = File(outDir, "${safeBase}_去广告_${System.currentTimeMillis() % 10000}_$seq.$finalExt")
                        seq++
                    }
                    val convOk = if (finalExt == "mp4") {
                        tsFile.copyTo(finalFile, overwrite = true)
                        finalFile.exists() && finalFile.length() > 64
                    } else {
                        AndroidMediaMuxer.convertFileFormat(tsFile, finalExt, finalFile, reencode = false)
                    }
                    tsFile.delete()
                    if (convOk && finalFile.exists() && finalFile.length() > 64) {
                        if (AppConfig.saveToGallery) {
                            AndroidMediaMuxer.exportVideoToSystemGallery(ctx, finalFile, "")
                        }
                        if (!keepSource && oldFile != null && oldFile.exists() && oldFile.absolutePath != finalFile.absolutePath) {
                            oldFile.delete()
                        }
                        synchronized(this) {
                            task.outputPath = finalFile.absolutePath
                            task.totalBytes = finalFile.length()
                            task.downloadedBytes = finalFile.length()
                            notifyChanged()
                        }
                        return "exported" to finalFile.name
                    }
                }
                tsFile.delete()
            }
        }

        if (exclusionsChanged && (task.mediaType == "m3u8" || task.url.contains(".m3u8", true))) {
            if (!keepSource && oldFile != null && oldFile.exists()) oldFile.delete()
            retryTask(ctx, taskId)
            return "redownload" to "本地分片已清理，已按新广告删片规则重新下载导出"
        }

        if (oldFile != null && oldFile.exists() && fmt.isNotBlank() && fmt !in setOf("auto", "original")) {
            var destFile = File(outDir, "${safeBase}_export_${System.currentTimeMillis() % 10000}.$fmt")
            var seq = 1
            while (destFile.exists() || destFile.absolutePath == oldFile.absolutePath) {
                destFile = File(outDir, "${safeBase}_export_${System.currentTimeMillis() % 10000}_$seq.$fmt")
                seq++
            }
            val ok = AndroidMediaMuxer.convertFileFormat(oldFile, fmt, destFile, reencode = false)
                || AndroidMediaMuxer.convertFileFormat(oldFile, fmt, destFile, reencode = true)
            if (ok && destFile.exists() && destFile.length() > 64) {
                if (fmt in setOf("mp4", "mkv", "mov") && AppConfig.saveToGallery) {
                    AndroidMediaMuxer.exportVideoToSystemGallery(ctx, destFile, "")
                }
                if (!keepSource && oldFile.absolutePath != destFile.absolutePath) {
                    oldFile.delete()
                }
                synchronized(this) {
                    task.outputPath = destFile.absolutePath
                    task.totalBytes = destFile.length()
                    task.downloadedBytes = destFile.length()
                    notifyChanged()
                }
                return "exported" to destFile.name
            }
            return "failed" to "格式转换失败，请检查文件编码"
        }

        return "failed" to "未找到可供重新导出的源文件"
    }

    @Synchronized
    fun completeMissingSegments(context: Context, taskId: String) {
        ensureInit(context)
        val task = tasks.find { it.id == taskId } ?: return
        runners.remove(taskId)?.cancel(supersededByNew = true)
        task.segmentsOnly = false
        task.mergeScope = "with_existing"
        task.errorMsg = ""
        task.status = TaskStatus.WAITING
        task.speedText = "准备补齐缺失分片..."
        notifyChanged()
        schedulePendingTasks(context.applicationContext)
    }

    data class CacheScanReport(
        val appCacheBytes: Long,
        val appCacheFiles: Int,
        val redundantSegDirs: Int,
        val redundantSegBytes: Long,
        val totalSegDirs: Int,
        val totalSegBytes: Long
    )

    fun scanAppCacheAndSegments(context: Context): CacheScanReport {
        val ctx = context.applicationContext
        var appBytes = 0L
        var appFiles = 0
        var redSegDirs = 0
        var redSegBytes = 0L
        var totSegDirs = 0
        var totSegBytes = 0L

        val activeTaskIds = tasks.filter { it.status in listOf(TaskStatus.DOWNLOADING, TaskStatus.WAITING, TaskStatus.MUXING, TaskStatus.PAUSED) }
            .map { it.id }.toSet()

        ctx.cacheDir.listFiles()?.forEach { f ->
            if (f.name == "Temp_Segments" && f.isDirectory) {
                f.listFiles()?.forEach { sub ->
                    if (sub.isDirectory) {
                        val sz = sub.walkTopDown().filter { it.isFile }.sumOf { it.length() }
                        totSegDirs++
                        totSegBytes += sz
                        val info = SegmentCacheHelper.inspectFolderGaps(sub)
                        val isUsedByActive = tasks.any {
                            it.status != TaskStatus.COMPLETED &&
                                (it.cacheFolderPath == sub.absolutePath ||
                                    (info.videoKey.isNotEmpty() && SegmentCacheHelper.computeVideoKey(it.url) == info.videoKey))
                        }
                        if (!isUsedByActive) {
                            redSegDirs++
                            redSegBytes += sz
                        }
                    }
                }
            } else if (f.isDirectory && (f.name.startsWith("seg_") || f.name.startsWith("dash_"))) {
                val sz = f.walkTopDown().filter { it.isFile }.sumOf { it.length() }
                totSegDirs++
                totSegBytes += sz
                val tid = f.name.substringAfter('_')
                if (tid !in activeTaskIds) {
                    redSegDirs++
                    redSegBytes += sz
                }
            } else {
                f.walkTopDown().filter { it.isFile }.forEach { leaf ->
                    appFiles++
                    appBytes += leaf.length()
                }
            }
        }
        return CacheScanReport(appBytes, appFiles, redSegDirs, redSegBytes, totSegDirs, totSegBytes)
    }

    data class CacheCleanResult(val deletedFiles: Int, val deletedDirs: Int, val freedBytes: Long)

    fun cleanAppCacheAndSegments(
        context: Context,
        cleanAppCache: Boolean,
        cleanRedundantSegments: Boolean,
        cleanAllSegments: Boolean = false
    ): CacheCleanResult {
        val ctx = context.applicationContext
        var delFiles = 0
        var delDirs = 0
        var freed = 0L
        val activeTaskIds = tasks.filter { it.status in listOf(TaskStatus.DOWNLOADING, TaskStatus.WAITING, TaskStatus.MUXING, TaskStatus.PAUSED) }
            .map { it.id }.toSet()

        ctx.cacheDir.listFiles()?.forEach { f ->
            if (f.name == "Temp_Segments" && f.isDirectory) {
                if (cleanAllSegments || cleanRedundantSegments) {
                    f.listFiles()?.forEach { sub ->
                        if (sub.isDirectory) {
                            val info = SegmentCacheHelper.inspectFolderGaps(sub)
                            val isUsedByActive = tasks.any {
                                it.status != TaskStatus.COMPLETED &&
                                    (it.cacheFolderPath == sub.absolutePath ||
                                        (info.videoKey.isNotEmpty() && SegmentCacheHelper.computeVideoKey(it.url) == info.videoKey))
                            }
                            if (cleanAllSegments || !isUsedByActive) {
                                val sz = sub.walkTopDown().filter { it.isFile }.sumOf { it.length() }
                                if (sub.deleteRecursively()) {
                                    delDirs++
                                    freed += sz
                                }
                            }
                        }
                    }
                }
            } else if (f.isDirectory && (f.name.startsWith("seg_") || f.name.startsWith("dash_"))) {
                val tid = f.name.substringAfter('_')
                if (cleanAllSegments || (cleanRedundantSegments && tid !in activeTaskIds)) {
                    val sz = f.walkTopDown().filter { it.isFile }.sumOf { it.length() }
                    if (f.deleteRecursively()) {
                        delDirs++
                        freed += sz
                    }
                }
            } else if (cleanAppCache) {
                val sz = f.walkTopDown().filter { it.isFile }.sumOf { it.length() }
                val cnt = f.walkTopDown().filter { it.isFile }.count()
                if (f.deleteRecursively()) {
                    delFiles += cnt
                    freed += sz
                }
            }
        }
        return CacheCleanResult(delFiles, delDirs, freed)
    }

    @Synchronized
    fun deleteTask(taskId: String, deleteFile: Boolean = false, context: Context? = null) {
        ensureInit(context)
        retryingIds.remove(taskId)
        runners.remove(taskId)?.cancel(supersededByNew = true)
        val task = tasks.find { it.id == taskId } ?: return
        val ctx = context?.applicationContext ?: appContext
        if (deleteFile) {
            if (task.outputPath.isNotBlank()) {
                try { File(task.outputPath).delete() } catch (_: Exception) {}
            }
            if (task.exportedUri.isNotBlank() && ctx != null) {
                AndroidMediaMuxer.deleteExportedFile(ctx, task.exportedUri)
            }
        }
        if (ctx != null) cleanupTempDirs(ctx, taskId)
        tasks.remove(task)
        notifyChanged()
        if (ctx != null) schedulePendingTasks(ctx)
    }

    private fun cleanupTempDirs(appCtx: Context, taskId: String): Int {
        var count = 0
        try {
            val seg = File(appCtx.cacheDir, "seg_$taskId")
            if (seg.exists() && seg.deleteRecursively()) count++
        } catch (_: Exception) {}
        try {
            val dash = File(appCtx.cacheDir, "dash_$taskId")
            if (dash.exists() && dash.deleteRecursively()) count++
        } catch (_: Exception) {}
        return count
    }
}
