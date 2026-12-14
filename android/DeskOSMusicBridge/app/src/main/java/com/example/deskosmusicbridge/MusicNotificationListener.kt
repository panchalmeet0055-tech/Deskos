package com.example.deskosmusicbridge

import android.content.ComponentName
import android.content.ContentValues
import android.graphics.Bitmap
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import android.service.notification.StatusBarNotification
import android.app.Notification
import android.media.MediaMetadata
import android.media.session.MediaSessionManager
import android.media.session.MediaController
import android.media.session.PlaybackState
import android.os.Handler
import android.os.Looper
import android.service.notification.NotificationListenerService
import android.util.Base64
import android.util.Log

import org.json.JSONObject

import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileOutputStream
import java.io.InputStream
import java.net.HttpURLConnection
import java.net.ServerSocket
import java.net.URL
import java.net.URLDecoder
import java.util.concurrent.Executors

class MusicNotificationListener : NotificationListenerService() {

    private val handler = Handler(Looper.getMainLooper())
    private val executor = Executors.newSingleThreadExecutor()

    // Any player that publishes a media session works (Spotify, YouTube Music,
    // Apple Music, Amazon Music, Deezer, JioSaavn, a browser...). These names are
    // only used to show a nice label.
    private val knownPlayers = mapOf(
        "com.spotify.music" to "Spotify",
        "com.google.android.apps.youtube.music" to "YouTube Music",
        "com.apple.android.music" to "Apple Music",
        "com.amazon.mp3" to "Amazon Music",
        "com.deezer.android" to "Deezer",
        "com.jio.media.jiobeats" to "JioSaavn",
        "com.gaana" to "Gaana",
        "com.soundcloud.android" to "SoundCloud",
        "com.aspiro.tidal" to "Tidal",
        "in.startv.hotstar" to "JioHotstar"
    )

    private fun playerName(pkg: String): String {
        knownPlayers[pkg]?.let { return it }

        return try {
            packageManager.getApplicationLabel(
                packageManager.getApplicationInfo(pkg, 0)
            ).toString()
        } catch (e: Exception) {
            pkg
        }
    }

    private val token = "deskos-home-secret"

    private var commandServer: ServerSocket? = null
    private var serverThread: Thread? = null

    private val pollTask = object : Runnable {
        override fun run() {
            checkMusic()
            handler.postDelayed(this, 2000)
        }
    }

    override fun onListenerConnected() {
        super.onListenerConnected()

        Log.d("DeskOS", "Notification listener connected")

        saveStatus("Notification listener connected")

        startCommandServer()

        handler.post(pollTask)
    }

    override fun onListenerDisconnected() {
        handler.removeCallbacks(pollTask)
        stopCommandServer()

        saveStatus("Notification listener disconnected")

        super.onListenerDisconnected()
    }

    override fun onDestroy() {
        handler.removeCallbacks(pollTask)
        stopCommandServer()

        executor.shutdown()

        super.onDestroy()
    }

    private fun saveStatus(message: String) {
        getSharedPreferences("deskos", MODE_PRIVATE)
            .edit()
            .putString("send_status", message)
            .apply()
    }

    private fun getMusicController(): MediaController? {

        return try {

            val manager = getSystemService(
                MediaSessionManager::class.java
            )

            val component = ComponentName(
                this,
                MusicNotificationListener::class.java
            )

            val sessions = manager.getActiveSessions(component)

            // not this app; then whatever is playing now; then a known player;
            // then any player that has a song loaded
            val others = sessions.filter { it.packageName != packageName }

            others.firstOrNull {
                it.playbackState?.state == PlaybackState.STATE_PLAYING
            }
                ?: others.firstOrNull { knownPlayers.containsKey(it.packageName) }
                ?: others.firstOrNull { it.metadata != null }

        } catch (e: Exception) {

            Log.e("DeskOS", "Controller error", e)

            null
        }
    }

    // =========================================
    // MUSIC COMMAND SERVER
    // =========================================

    private fun startCommandServer() {

        if (serverThread?.isAlive == true) return

        serverThread = Thread {

            try {

                commandServer = ServerSocket(8766)

                Log.d("DeskOS", "Command server started on 8766")

                while (!Thread.currentThread().isInterrupted) {

                    val client = commandServer?.accept() ?: break

                    Thread {

                        try {

                            client.use { socket ->

                                socket.soTimeout = 15000

                                val input = socket.getInputStream()

                                val requestLine = readLine(input)
                                    ?: return@use

                                val path = requestLine.split(" ")
                                    .getOrNull(1) ?: "/"

                                val headers = mutableMapOf<String, String>()

                                while (true) {

                                    val line = readLine(input) ?: break

                                    if (line.isEmpty()) break

                                    val separator = line.indexOf(":")

                                    if (separator > 0) {

                                        headers[
                                            line.substring(0, separator).trim()
                                                .lowercase()
                                        ] = line.substring(separator + 1).trim()
                                    }
                                }

                                val contentLength =
                                    headers["content-length"]?.toIntOrNull() ?: 0

                                val response = try {

                                    if (headers["x-deskos-token"] != token) {

                                        JSONObject().put(
                                            "error",
                                            "Unauthorized"
                                        )

                                    } else if (contentLength < 0 ||
                                        contentLength > 20 * 1024 * 1024
                                    ) {

                                        JSONObject()
                                            .put("success", false)
                                            .put("error", "Too large")

                                    } else {

                                        val body = ByteArray(contentLength)

                                        var read = 0

                                        while (read < contentLength) {

                                            val count = input.read(
                                                body,
                                                read,
                                                contentLength - read
                                            )

                                            if (count <= 0) break

                                            read += count
                                        }

                                        if (path == "/photo") {

                                            val name = URLDecoder.decode(
                                                headers["x-file-name"]
                                                    ?: "deskos.jpg",
                                                "UTF-8"
                                            )

                                            val saved = savePhoto(
                                                name,
                                                body.copyOf(read)
                                            )

                                            JSONObject()
                                                .put("success", saved)
                                                .put("command", "photo")

                                        } else {

                                            val json = JSONObject(
                                                String(body, 0, read, Charsets.UTF_8)
                                            )

                                            val command = json.optString("command")

                                            val success = executeCommand(command)

                                            JSONObject()
                                                .put("success", success)
                                                .put("command", command)
                                        }
                                    }

                                } catch (e: Exception) {

                                    Log.e("DeskOS", "Command error", e)

                                    JSONObject()
                                        .put("success", false)
                                        .put("error", e.message ?: "Unknown error")
                                }

                                val responseBytes =
                                    response.toString().toByteArray(Charsets.UTF_8)

                                val output = socket.getOutputStream()

                                output.write(
                                    (
                                            "HTTP/1.1 200 OK\r\n" +
                                                    "Content-Type: application/json\r\n" +
                                                    "Content-Length: ${responseBytes.size}\r\n" +
                                                    "Connection: close\r\n\r\n"
                                            ).toByteArray()
                                )

                                output.write(responseBytes)
                                output.flush()
                            }

                        } catch (e: Exception) {

                            Log.e("DeskOS", "Client error", e)
                        }

                    }.start()
                }

            } catch (e: Exception) {

                Log.e("DeskOS", "Command server error", e)

            }

        }.apply {
            name = "DeskOSCommandServer"
            isDaemon = true
            start()
        }
    }

    private fun stopCommandServer() {

        try {
            commandServer?.close()
        } catch (_: Exception) {
        }

        commandServer = null

        serverThread?.interrupt()
        serverThread = null
    }

    // Reads one header line from raw bytes (so photo bytes stay intact)
    private fun readLine(input: InputStream): String? {

        val line = ByteArrayOutputStream()

        while (true) {

            val value = input.read()

            if (value < 0) {
                return if (line.size() == 0) null
                else line.toString("UTF-8").trimEnd('\r')
            }

            if (value == '\n'.code) {
                return line.toString("UTF-8").trimEnd('\r')
            }

            line.write(value)

            if (line.size() > 16 * 1024) return null
        }
    }

    // =========================================
    // PHOTO SENT FROM DESKOS
    // =========================================

    private fun savePhoto(name: String, bytes: ByteArray): Boolean {

        if (bytes.isEmpty()) return false

        val safeName = name.replace(Regex("[^A-Za-z0-9._-]"), "_")
            .ifBlank { "deskos.jpg" }

        return try {

            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {

                val values = ContentValues().apply {
                    put(MediaStore.Images.Media.DISPLAY_NAME, safeName)
                    put(MediaStore.Images.Media.MIME_TYPE, "image/jpeg")
                    put(
                        MediaStore.Images.Media.RELATIVE_PATH,
                        Environment.DIRECTORY_PICTURES + "/DeskOS"
                    )
                    put(MediaStore.Images.Media.IS_PENDING, 1)
                }

                val uri = contentResolver.insert(
                    MediaStore.Images.Media.EXTERNAL_CONTENT_URI,
                    values
                ) ?: return false

                contentResolver.openOutputStream(uri)?.use {
                    it.write(bytes)
                } ?: return false

                values.clear()
                values.put(MediaStore.Images.Media.IS_PENDING, 0)
                contentResolver.update(uri, values, null, null)

            } else {

                val folder = File(
                    Environment.getExternalStoragePublicDirectory(
                        Environment.DIRECTORY_PICTURES
                    ),
                    "DeskOS"
                )

                folder.mkdirs()

                val file = File(folder, safeName)

                FileOutputStream(file).use { it.write(bytes) }

                sendBroadcast(
                    android.content.Intent(
                        android.content.Intent.ACTION_MEDIA_SCANNER_SCAN_FILE,
                        android.net.Uri.fromFile(file)
                    )
                )
            }

            val count = getSharedPreferences("deskos", MODE_PRIVATE)
                .getInt("photos_received", 0) + 1

            getSharedPreferences("deskos", MODE_PRIVATE)
                .edit()
                .putInt("photos_received", count)
                .putString("last_photo", safeName)
                .apply()

            Log.d("DeskOS", "Photo saved: $safeName")

            true

        } catch (e: Exception) {

            Log.e("DeskOS", "Photo save error", e)

            false
        }
    }

    // =========================================
    // FORWARD PHONE NOTIFICATIONS TO DESKOS
    // =========================================

    override fun onNotificationPosted(sbn: StatusBarNotification?) {

        super.onNotificationPosted(sbn)

        try {

            if (sbn == null) return

            val prefs = getSharedPreferences("deskos", MODE_PRIVATE)

            if (!prefs.getBoolean("forward_notifications", true)) return

            if (sbn.packageName == packageName) return

            val notification = sbn.notification ?: return

            // skip music players, downloads and other ongoing things
            if (sbn.isOngoing) return

            if (notification.flags and Notification.FLAG_GROUP_SUMMARY != 0) return

            if (notification.category == Notification.CATEGORY_TRANSPORT) return

            val extras = notification.extras ?: return

            val title = extras.getCharSequence(Notification.EXTRA_TITLE)
                ?.toString() ?: ""

            val text = (
                    extras.getCharSequence(Notification.EXTRA_BIG_TEXT)
                        ?: extras.getCharSequence(Notification.EXTRA_TEXT)
                    )?.toString() ?: ""

            if (title.isBlank() && text.isBlank()) return

            val appName = try {
                packageManager.getApplicationLabel(
                    packageManager.getApplicationInfo(sbn.packageName, 0)
                ).toString()
            } catch (_: Exception) {
                sbn.packageName
            }

            val json = JSONObject().apply {
                put("key", sbn.key)
                put("app", appName)
                put("title", title)
                put("text", text)
            }

            postJson("/notification", json)

        } catch (e: Exception) {

            Log.e("DeskOS", "Notification forward error", e)
        }
    }

    private fun postJson(path: String, json: JSONObject) {

        executor.execute {

            var connection: HttpURLConnection? = null

            try {

                val ip = getSharedPreferences("deskos", MODE_PRIVATE)
                    .getString("pi_ip", "") ?: ""

                if (ip.isBlank()) return@execute

                connection = URL("http://$ip:8765$path")
                    .openConnection() as HttpURLConnection

                connection.requestMethod = "POST"
                connection.connectTimeout = 4000
                connection.readTimeout = 4000
                connection.doOutput = true
                connection.setRequestProperty("Content-Type", "application/json")
                connection.setRequestProperty("X-DeskOS-Token", token)

                connection.outputStream.use {
                    it.write(json.toString().toByteArray(Charsets.UTF_8))
                }

                connection.responseCode

            } catch (e: Exception) {

                Log.e("DeskOS", "POST $path failed", e)

            } finally {

                connection?.disconnect()
            }
        }
    }

    // =========================================
    // EXECUTE PHONE MUSIC COMMANDS
    // =========================================

    private fun executeCommand(command: String): Boolean {

        if (command == "refresh") {

            handler.post {
                checkMusic()
            }

            return true
        }

        val controller = getMusicController() ?: return false

        val controls = controller.transportControls

        when (command) {

            "play_pause" -> {

                val state = controller.playbackState?.state

                if (
                    state == PlaybackState.STATE_PLAYING ||
                    state == PlaybackState.STATE_BUFFERING
                ) {
                    controls.pause()
                } else {
                    controls.play()
                }
            }

            "next" -> {
                controls.skipToNext()
            }

            "previous" -> {
                controls.skipToPrevious()
            }

            else -> return false
        }

        Log.d("DeskOS", "Executed command: $command")

        return true
    }

    // =========================================
    // MUSIC DETECTION
    // =========================================

    private fun checkMusic() {

        try {

            val controller = getMusicController()

            if (controller == null) {

                getSharedPreferences("deskos", MODE_PRIVATE)
                    .edit()
                    .putString("detected_app", "No music session")
                    .putString("song_title", "Play a song in any music app")
                    .putString("song_artist", "")
                    .putString("send_status", "Waiting for music session")
                    .apply()

                return
            }

            val metadata = controller.metadata

            if (metadata == null) {

                saveStatus("Music detected, waiting for metadata")

                return
            }

            val packageName = controller.packageName

            val appName = playerName(packageName)

            val title =
                metadata.getString(MediaMetadata.METADATA_KEY_TITLE)
                    ?: metadata.getString(MediaMetadata.METADATA_KEY_DISPLAY_TITLE)
                    ?: "Unknown"

            val artist =
                metadata.getString(MediaMetadata.METADATA_KEY_ARTIST)
                    ?: metadata.getString(MediaMetadata.METADATA_KEY_DISPLAY_SUBTITLE)
                    ?: "Unknown"

            val album =
                metadata.getString(MediaMetadata.METADATA_KEY_ALBUM) ?: ""

            val playback = controller.playbackState

            val state = playback?.state

            val status = when (state) {

                PlaybackState.STATE_PLAYING -> "playing"

                PlaybackState.STATE_PAUSED -> "paused"

                PlaybackState.STATE_BUFFERING -> "buffering"

                else -> "paused"
            }

            val position =
                (playback?.position ?: 0L) / 1000.0

            val duration =
                metadata.getLong(MediaMetadata.METADATA_KEY_DURATION) / 1000.0

            val artwork: Bitmap? =
                metadata.getBitmap(MediaMetadata.METADATA_KEY_ALBUM_ART)
                    ?: metadata.getBitmap(MediaMetadata.METADATA_KEY_ART)

            var artworkBase64 = ""

            if (artwork != null) {

                val output = ByteArrayOutputStream()

                artwork.compress(
                    Bitmap.CompressFormat.JPEG,
                    65,
                    output
                )

                artworkBase64 = Base64.encodeToString(
                    output.toByteArray(),
                    Base64.NO_WRAP
                )
            }

            getSharedPreferences("deskos", MODE_PRIVATE)
                .edit()
                .putString("detected_app", appName)
                .putString("song_title", title)
                .putString("song_artist", artist)
                .apply()

            val json = JSONObject().apply {

                put("title", title)
                put("artist", artist)
                put("album", album)
                put("status", status)
                put("position", position)
                put("duration", duration)
                put("artwork", artworkBase64)
            }

            sendToPi(json)

        } catch (e: SecurityException) {

            Log.e("DeskOS", "Notification permission problem", e)

            saveStatus("ERROR: Notification access not enabled")

        } catch (e: Exception) {

            Log.e("DeskOS", "Music detection error", e)

            saveStatus(
                "CONNECTION ERROR: ${e.javaClass.simpleName} - ${e.message}"
            )
        }
    }

    // =========================================
    // SEND MUSIC INFORMATION TO PI
    // =========================================

    private fun sendToPi(json: JSONObject) {

        executor.execute {

            var connection: HttpURLConnection? = null

            try {

                val prefs = getSharedPreferences("deskos", MODE_PRIVATE)

                val ip = prefs.getString("pi_ip", "") ?: ""

                if (ip.isBlank()) {

                    saveStatus("ERROR: Raspberry Pi IP not saved")

                    return@execute
                }

                val url = URL("http://$ip:8765/music")

                connection = url.openConnection() as HttpURLConnection

                connection.requestMethod = "POST"
                connection.connectTimeout = 5000
                connection.readTimeout = 5000
                connection.doOutput = true

                connection.setRequestProperty(
                    "Content-Type",
                    "application/json"
                )

                connection.setRequestProperty(
                    "X-DeskOS-Token",
                    token
                )

                connection.outputStream.use {

                    it.write(
                        json.toString().toByteArray(Charsets.UTF_8)
                    )
                }

                val response = connection.responseCode

                Log.d("DeskOS", "Pi response: $response")

                if (response in 200..299) {

                    saveStatus("SUCCESS: Pi received music data")

                } else {

                    saveStatus("ERROR: Pi returned HTTP $response")
                }

            } catch (e: Exception) {

                Log.e("DeskOS", "Sending to Pi failed", e)

                saveStatus("CONNECTION ERROR: ${e.message}")

            } finally {

                connection?.disconnect()
            }
        }
    }
}