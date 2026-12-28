package org.poruto.streamfinder

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import androidx.core.app.NotificationCompat
import java.io.File

/**
 * Runs the Flask app and TorrServer as one foreground service so playback keeps going
 * with the screen off, like the Termux install's runit services.
 */
class ServerService : Service() {

    companion object {
        private const val TAG = "SFServer"
    }

    private var torrserverProcess: Process? = null
    private var wakeLock: PowerManager.WakeLock? = null
    private var flaskThread: Thread? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val channel = getString(R.string.notification_channel)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val manager = getSystemService(NotificationManager::class.java)
            if (manager.getNotificationChannel(channel) == null) {
                manager.createNotificationChannel(
                    NotificationChannel(channel, channel, NotificationManager.IMPORTANCE_LOW)
                )
            }
        }
        val notification = NotificationCompat.Builder(this, channel)
            .setContentTitle(getString(R.string.notification_title))
            .setContentText(getString(R.string.notification_text))
            .setSmallIcon(android.R.drawable.presence_video_online)
            .setOngoing(true)
            .build()
        startForeground(
            1,
            notification,
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q)
                ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC else 0
        )

        if (flaskThread == null) {
            val pm = getSystemService(Context.POWER_SERVICE) as PowerManager
            wakeLock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "streamfinder:server")
            wakeLock!!.acquire(12 * 60 * 60 * 1000L)

            unpackAssets()
            // What an import left behind when the app was closed in the middle of it.
            File(filesDir, "app/cache").listFiles()?.filter { ".tmp" in it.name }?.forEach { it.delete() }

            val baseDir = File(filesDir, "app")
            System.setProperty("streamfinder.base", baseDir.absolutePath)

            // Shipped as a native library: Android 10+ (SELinux) refuses to execute files
            // from the app's data folder; nativeLibraryDir is the one place it allows.
            val tsData = File(filesDir, "torrserver-data")
            tsData.mkdirs()
            torrserverProcess = ProcessBuilder(
                File(applicationInfo.nativeLibraryDir, "libtorrserver.so").absolutePath,
                "-p", "8090", "-d", tsData.absolutePath, "-k"
            ).directory(baseDir)
                .redirectErrorStream(true)
                // To a file: nobody reads the pipe, and a full one would block TorrServer.
                .redirectOutput(File(filesDir, "torrserver.log"))
                .start()

            flaskThread = Thread({ startFlask(baseDir) }, "flask-server")
            flaskThread!!.isDaemon = false
            flaskThread!!.start()
        }
        return START_STICKY
    }

    private fun startFlask(baseDir: File) {
        try {
            // Chaquopy's embedded interpreter API (verified against the 15.0.1 dex):
            // Python.getInstance() -> getModule(name) -> PyObject.callAttr(name, args...).
            val loader = ServerService::class.java.classLoader
            // Print which dex files the loader actually holds — the runtime CNFE here
            // contradicted the APK contents, so inspect rather than guess.
            try {
                val plField = Class.forName("dalvik.system.BaseDexClassLoader")
                    .getDeclaredField("pathList")
                plField.isAccessible = true
                val pathList = plField.get(loader)
                for (f in pathList.javaClass.getDeclaredFields()) {
                    f.isAccessible = true
                    val v = f.get(pathList)
                    android.util.Log.i(
                        TAG,
                        "pathList.${f.name} = " +
                            (v?.toString() ?: "null").take(200)
                    )
                }
                val deField = pathList.javaClass.getDeclaredField("dexElements")
                deField.isAccessible = true
                val els = deField.get(pathList) as Array<*>
                android.util.Log.i(TAG, "dexElements count=${els.size}")
                els.forEachIndexed { i, e ->
                    val elem = e ?: return@forEachIndexed
                    for (f in elem.javaClass.getDeclaredFields()) {
                        f.isAccessible = true
                        android.util.Log.i(
                            TAG,
                            "elem[$i].${f.name} = " +
                                (f.get(elem)?.toString() ?: "null").take(200)
                        )
                    }
                }
                // Probe one class per dex to map what the loader can actually see.
                for (n in listOf(
                    "com.chaquo.python.PyException",
                    "org.poruto.streamfinder.R\$string",
                    "org.poruto.streamfinder.BuildConfig"
                )) {
                    try {
                        android.util.Log.i(TAG, "probe $n -> ${Class.forName(n, false, loader).name}")
                    } catch (t: Throwable) {
                        android.util.Log.w(TAG, "probe $n FAILED: ${t.message}")
                    }
                }
            } catch (t: Throwable) {
                android.util.Log.w(TAG, "dex introspection failed", t)
            }

            val cls = Class.forName("com.chaquo.python.Python", false, loader)
            // Without PyApplication the platform must be started explicitly.
            val platCls =
                Class.forName("com.chaquo.python.android.AndroidPlatform", false, loader)
            val platform = platCls.getConstructor(Context::class.java).newInstance(this)
            val platformIface = Class.forName("com.chaquo.python.Python\$Platform", false, loader)
            cls.getMethod("start", platformIface).invoke(null, platform)
            val python = cls.getMethod("getInstance").invoke(null)
            android.util.Log.i(TAG, "interpreter: ${python.javaClass.name}")

            // Overload-safe lookup: prefer the String-first overload when several exist.
            fun meth(obj: Any, name: String): java.lang.reflect.Method {
                val candidates = obj.javaClass.methods.filter { it.name == name }
                return candidates.firstOrNull {
                    it.parameterTypes.firstOrNull() == String::class.java
                } ?: candidates.first()
            }
            // Python None surfaces as Java null here, so everything downstream is nullable.
            fun mod(name: String): Any? {
                val result = cls.getMethod("getModule", String::class.java).invoke(python, name)
                android.util.Log.i(TAG, "module '$name' -> ${result?.javaClass?.name}")
                return result
            }
            fun pget(obj: Any?, name: String): Any? {
                val o = obj ?: return null
                val result = meth(o, "get").invoke(o, name)
                android.util.Log.i(TAG, "get $name -> ${result?.javaClass?.name}")
                return result
            }
            fun pcall(obj: Any?, name: String, vararg args: Any): Any? {
                val o = obj ?: return null
                val result = meth(o, "callAttr").invoke(o, name, args)
                android.util.Log.i(TAG, "call $name(${args.joinToString()}) done")
                return result
            }

            val path = baseDir.absolutePath.replace("\\", "/")

            try {
                pcall(mod("os"), "chdir", path)
                // Make the unpacked tree importable: app.py lives directly in files/app.
                val sysPath = pget(mod("sys"), "path")
                pcall(sysPath, "append", path)

                val appMod = mod("app")
                val cfg = mod("streamfinder.config")
                val host = pget(cfg, "HOST")?.toString() ?: "127.0.0.1"
                val port = (pget(cfg, "PORT")?.toString() ?: "5000").toInt()
                val debug = (pget(cfg, "DEBUG")?.toString() ?: "false").toBoolean()
                android.util.Log.i(TAG, "config: host=$host port=$port debug=$debug")

                val kwargCls = Class.forName("com.chaquo.python.Kwarg", false, loader)
                val kwargCtor = kwargCls.getConstructor(String::class.java, Object::class.java)

                val flaskApp = pget(appMod, "app")
                android.util.Log.i(TAG, "flaskApp=${flaskApp?.javaClass?.name ?: "NULL"}")

                // Blocks serving forever — fine, this runs on its own thread.
                pcall(flaskApp, "run", host, port,
                    kwargCtor.newInstance("threaded", true),
                    kwargCtor.newInstance("debug", debug))
                android.util.Log.i(TAG, "flask.run returned (server stopped?)")
                while (true) Thread.sleep(1000)
                
            } catch (e: Throwable) {
                android.util.Log.e(TAG, "startFlask failed at step", e)
                e.printStackTrace()
            }
        } catch (e: Throwable) {
            android.util.Log.e(TAG, "startFlask failed", e)
            e.printStackTrace()
        }
    }

    private fun unpackAssets() {
        val marker = File(filesDir, "app/.version")
        // Compare content, not just existence: an interrupted write could leave a
        // truncated marker that matches nothing but also never triggers a re-extract.
        val version = BuildConfig.VERSION_NAME
        if (marker.exists() && marker.readText().trim() == version) return
        val out = File(filesDir, "app")
        // An update replaces the code but keeps cache/: watch history, ratings, subtitles.
        out.listFiles()?.filter { it.name != "cache" }?.forEach { deleteRecursive(it) }
        out.mkdirs()
        copyAssets("", out)
        // The env file ships as sf.env (asset merger drops dotfiles); config wants .env.
        val stagedEnv = File(out, "sf.env")
        if (stagedEnv.exists()) stagedEnv.renameTo(File(out, ".env"))
        marker.writeText(version)
    }

    private fun deleteRecursive(f: File) {
        if (!f.exists()) return
        if (f.isDirectory) f.listFiles()?.forEach { deleteRecursive(it) }
        f.delete()
    }

    /**
     * Copies one assets folder into [target]. AssetManager.list() returns bare names
     * (no trailing slash) and an EMPTY array for files, so only non-empty listings
     * count as folders here.
     */
    private fun copyAssets(assetPath: String, target: File) {
        for (name in assets.list(assetPath) ?: emptyArray()) {
            val child = if (assetPath.isEmpty()) name else "$assetPath/$name"
            val grandChildren = assets.list(child)
            if (grandChildren != null && grandChildren.isNotEmpty()) {
                File(target, name).mkdirs()
                copyAssets(child, File(target, name))
            } else {
                val file = File(target, name)
                file.parentFile?.mkdirs()
                assets.open(child).use { input ->
                    file.outputStream().use { output -> input.copyTo(output) }
                }
            }
        }
    }

    override fun onDestroy() {
        super.onDestroy()
        torrserverProcess?.destroy()
        if (wakeLock != null && wakeLock!!.isHeld) wakeLock!!.release()
    }
}