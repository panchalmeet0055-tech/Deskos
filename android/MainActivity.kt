package com.example.deskosmusicbridge

import android.Manifest
import android.app.Activity
import android.app.TimePickerDialog
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.provider.OpenableColumns
import android.provider.Settings
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageDecoder
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.content.res.ColorStateList
import android.content.res.Configuration
import android.view.HapticFeedbackConstants
import android.view.MotionEvent
import android.view.View
import android.view.ViewConfiguration
import android.view.WindowInsetsController
import android.text.Editable
import android.text.InputType
import android.text.TextWatcher
import android.widget.Button
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.Switch
import android.widget.TextView
import android.view.Gravity
import android.graphics.Typeface
import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Path
import android.text.InputFilter
import android.view.ViewGroup
import android.transition.AutoTransition
import android.transition.TransitionManager

import org.json.JSONArray
import org.json.JSONObject

import java.io.ByteArrayOutputStream
import java.net.HttpURLConnection
import java.net.URL
import java.util.Calendar
import java.util.concurrent.Executors
import kotlin.math.abs

class MainActivity : Activity() {

    private lateinit var ipInput: EditText
    private lateinit var connectionText: TextView
    private lateinit var musicText: TextView
    private lateinit var statusText: TextView
    private lateinit var notificationText: TextView
    private lateinit var artistText: TextView
    private lateinit var sourceText: TextView
    private lateinit var photoText: TextView
    private lateinit var reminderText: EditText
    private lateinit var reminderMinutes: EditText
    private lateinit var reminderStatus: TextView

    // The same orange palettes as DeskOS. The choice is saved in the app;
    // the very first start follows the phone's light or dark mode.
    private val dark by lazy {
        if (prefs.contains("app_theme")) {
            prefs.getString("app_theme", "dark") == "dark"
        } else {
            resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK ==
                    Configuration.UI_MODE_NIGHT_YES
        }
    }

    private fun pick(light: String, night: String) =
        Color.parseColor(if (dark) night else light)

    private val bgTop by lazy { pick("#FFFCF8", "#26201E") }
    private val bgBottom by lazy { pick("#FFEEE0", "#161313") }
    private val cardColor by lazy { pick("#FFFFFF", "#302927") }
    private val fieldColor by lazy { pick("#F8E4D4", "#4C423D") }
    private val textColor by lazy { pick("#544036", "#FCF6F0") }
    private val mutedColor by lazy { pick("#9C8272", "#BEAEA2") }

    private val pink by lazy { pick("#FF6A00", "#FF8C00") }
    private val pinkSoft by lazy { pick("#FFE3D0", "#523416") }
    private val lavender by lazy { pick("#7A3E20", "#FFC080") }
    private val lavenderSoft by lazy { pick("#F3E0D4", "#46382E") }
    private val mint by lazy { pick("#EE861A", "#FFAA34") }
    private val mintSoft by lazy { pick("#FFEED2", "#4E3C1A") }
    private val blue by lazy { pick("#C65418", "#FF7838") }
    private val blueSoft by lazy { pick("#FDE0CE", "#522E20") }
    private val peach by lazy { pick("#A06446", "#E8C4AA") }
    private val peachSoft by lazy { pick("#F7E8DE", "#40342E") }

    private lateinit var saverStatusText: TextView
    private lateinit var saverList: LinearLayout
    private lateinit var saverSwitch: Switch
    private lateinit var timeoutInput: EditText
    private lateinit var intervalInput: EditText

    // the four bottom tabs
    private lateinit var pageHolder: FrameLayout
    private val tabPages = mutableListOf<View>()
    private val tabLabels = mutableListOf<TextView>()
    private var currentTab = 0

    // Tab order is folded away until you open it
    private lateinit var orderBody: LinearLayout
    private lateinit var saverBody: LinearLayout
    private lateinit var pageButtons: LinearLayout
    private lateinit var rotateStatus: TextView
    private lateinit var voiceSwitch: Switch
    private lateinit var voiceStatus: TextView
    private var voiceUpdating = false
    private lateinit var stocksInput: EditText
    private lateinit var dutyInput: EditText
    private lateinit var ytChannelInput: EditText
    private lateinit var ytKeyInput: EditText
    private lateinit var igInput: EditText
    private lateinit var liveStatus: TextView
    private var shownPage = -1

    // tabs switched off for the Pi menu (they are hidden, never deleted)
    private lateinit var hideBody: LinearLayout
    private lateinit var hideList: LinearLayout
    private lateinit var hideStatus: TextView
    private val hiddenTabs = mutableSetOf<Int>()
    private var hiddenChanged = false

    // Control tab (camera and joystick)
    private lateinit var previewImage: ImageView
    private lateinit var previewInfo: TextView
    private lateinit var cameraButton: Button
    private lateinit var followButton: Button
    private lateinit var mirrorButton: Button
    private lateinit var joyInfo: TextView
    private lateinit var driverWarning: TextView
    private lateinit var calibrateStatus: TextView
    private var camOn = false
    private var followOn = false
    private var mirrorOn = false

    @Volatile private var pollBusy = false
    @Volatile private var joyBusy = false

    // DeskOS tab
    private val defaultPageNames = listOf(
        "Home", "Performance", "Music", "Lyrics", "Control", "Emo",
        "Timer", "Camera", "Joystick", "Gallery", "Notifications", "Games",
        "Glass Music", "Scribble", "Stocks", "Sports", "Social"
    )
    private var pageNames: List<String> = defaultPageNames
    private var tabOrder = mutableListOf(0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16)
    private var orderChanged = false
    private var faceCount = 130
    private var faceNames: List<String> = emptyList()
    private var currentFace = 1

    private lateinit var faceTitle: TextView
    private lateinit var faceNameText: TextView
    private lateinit var faceInput: EditText
    private lateinit var faceStatus: TextView
    private lateinit var themeStatus: TextView
    private lateinit var themeGrid: LinearLayout
    private lateinit var eyeGrid: LinearLayout
    private lateinit var eyeStatus: TextView
    private lateinit var orderList: LinearLayout
    private lateinit var orderStatus: TextView

    // one upload or request at a time, away from the screen thread
    private val network = Executors.newSingleThreadExecutor()

    // joystick and camera buttons get their own lane so the live picture never makes them wait
    private val commandLane = Executors.newSingleThreadExecutor()

    // must match PHONE_TOKEN in the Pi code
    private val token = "CHANGE-ME"

    private val pickImagesRequest = 2001
    private val maxFileBytes = 10 * 1024 * 1024

    private val handler = Handler(Looper.getMainLooper())

    private val prefs by lazy {
        getSharedPreferences("deskos", MODE_PRIVATE)
    }

    // DeskOS (no servos) or DeskOS Pro (with the servo gimbal), chosen on first start
    private val isPro by lazy { prefs.getString("edition", "") == "pro" }
    private val appName by lazy { if (isPro) "DeskOS Pro" else "DeskOS" }
    private val unavailablePages by lazy { if (isPro) emptySet<Int>() else setOf(8) }
    private var ready = false
    private lateinit var editionNote: TextView
    private lateinit var invertButton: Button
    private var invertOn = false

    private val refreshRunnable = object : Runnable {
        override fun run() {
            if (ready) refreshStatus()
            handler.postDelayed(this, 1000)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        if (prefs.getString("edition", "").isNullOrEmpty()) {
            showEditionPicker()
            return
        }

        createInterface()
        ready = true

        // Request Android 17 local network permission.
        requestLocalNetworkPermission()

        refreshStatus()

        loadScreensaver()
    }

    private fun createInterface() {

        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            // keeps content clear of the status and navigation bars
            fitsSystemWindows = true
            background = GradientDrawable(
                GradientDrawable.Orientation.TOP_BOTTOM,
                intArrayOf(bgTop, bgBottom)
            )
        }

        pageHolder = FrameLayout(this)

        tabPages.add(scrolling(buildMainTab()))
        tabPages.add(scrolling(buildDeskosTab()))
        tabPages.add(scrolling(buildControlTab()))
        tabPages.add(scrolling(buildScribbleTab()))
        tabPages.add(scrolling(buildGuideTab()))

        for (page in tabPages) {
            pageHolder.addView(
                page,
                FrameLayout.LayoutParams(
                    FrameLayout.LayoutParams.MATCH_PARENT,
                    FrameLayout.LayoutParams.MATCH_PARENT
                )
            )
        }

        root.addView(
            pageHolder,
            LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f
            )
        )

        root.addView(
            createTabBar(),
            LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            )
        )

        setContentView(root)
        styleSystemBars()
        selectTab(prefs.getInt("tab", 0).coerceIn(0, tabPages.size - 1))
    }

    private fun scrolling(content: LinearLayout): ScrollView {
        return ScrollView(this).apply {
            isFillViewport = true
            clipToPadding = false
            addView(content)
        }
    }

    private fun pageContent(): LinearLayout {
        return LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), dp(18), dp(16), dp(24))
        }
    }

    private fun createHeader(content: LinearLayout, title: String, subtitle: String) {
        val header = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(22), dp(20), dp(16), dp(20))
            background = GradientDrawable(
                GradientDrawable.Orientation.TL_BR,
                intArrayOf(pinkSoft, lavenderSoft, blueSoft)
            ).apply { cornerRadius = dp(28).toFloat() }
        }

        val texts = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        texts.addView(createText(title, 30f, textColor, true))
        texts.addView(createText(subtitle, 14f, mutedColor))

        header.addView(
            texts,
            LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        )

        // one tap switches the whole app between the DeskOS dark and light colours
        val chip = createText(
            if (dark) "Light" else "Dark", 13f, pink, true
        ).apply {
            gravity = Gravity.CENTER
            setPadding(dp(16), dp(10), dp(16), dp(10))
            background = rounded(cardColor, 20)
            setOnClickListener { toggleAppTheme() }
        }

        header.addView(
            chip,
            LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            )
        )

        content.addView(header, spaced(0))

        content.addView(
            createText(
                "Tap a card title to open or close it. Touch and hold a title, then drag to move the card.",
                11f, mutedColor
            ).apply { setPadding(dp(8), 0, dp(8), 0) },
            spaced(8)
        )
    }

    private fun toggleAppTheme() {
        prefs.edit()
            .putString("app_theme", if (dark) "light" else "dark")
            .putInt("tab", currentTab)
            .apply()

        recreate()
    }

    // =========================================
    // BOTTOM BAR WITH FIVE TABS
    // =========================================

    private fun createTabBar(): LinearLayout {

        val bar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            setPadding(dp(10), dp(8), dp(10), dp(8))
            background = GradientDrawable().apply {
                setColor(cardColor)
                cornerRadii = floatArrayOf(
                    dp(24).toFloat(), dp(24).toFloat(),
                    dp(24).toFloat(), dp(24).toFloat(),
                    0f, 0f, 0f, 0f
                )
            }
        }

        val names = listOf("Main", "DeskOS", "Control", "Scribble", "Guide")

        for ((index, name) in names.withIndex()) {

            val label = createText(name, 13f, mutedColor, true).apply {
                gravity = Gravity.CENTER
                setPadding(dp(2), dp(12), dp(2), dp(12))
                setOnClickListener { selectTab(index) }
            }

            tabLabels.add(label)

            bar.addView(
                label,
                LinearLayout.LayoutParams(
                    0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f
                ).apply {
                    marginStart = dp(2)
                    marginEnd = dp(2)
                }
            )
        }

        return bar
    }

    private fun selectTab(index: Int) {

        for ((position, page) in tabPages.withIndex()) {
            page.visibility = if (position == index) View.VISIBLE else View.GONE
        }

        for ((position, label) in tabLabels.withIndex()) {
            val active = position == index

            label.setTextColor(if (active) pink else mutedColor)
            label.background =
                if (active) rounded(pinkSoft, 20) else rounded(cardColor, 20)
        }

        currentTab = index
        prefs.edit().putInt("tab", index).apply()

        if (index == 1) {
            loadDeskosConfig()
        }

        if (index == 2) {
            startControlPolling()
        } else {
            stopControlPolling()
        }
    }

    // =========================================
    // TAB 1: MAIN FUNCTIONS
    // =========================================

    private fun buildMainTab(): LinearLayout {

        val content = pageContent()

        createHeader(content, appName, "Music, reminders, photos and screensaver")

        // Now playing
        val music = createCard(content, "NOW PLAYING", pink, pinkSoft, true)

        musicText = createText("Waiting for music...", 20f, textColor, true)
        artistText = createText("", 15f, lavender)
        sourceText = createText("", 12f, mutedColor)
        statusText = createText("Waiting...", 12f, mutedColor).apply {
            setPadding(0, dp(10), 0, 0)
        }

        music.addView(musicText)
        music.addView(artistText)
        music.addView(sourceText)
        music.addView(statusText)

        // Raspberry Pi
        val pi = createCard(content, "RASPBERRY PI", blue, blueSoft)

        ipInput = createInput(prefs.getString("pi_ip", "192.168.1.13") ?: "").apply {
            hint = "192.168.1.13"
        }
        pi.addView(ipInput, spaced(10))

        pi.addView(createButton("Save IP address", blue, blueSoft) {
            val ip = ipInput.text.toString().trim()

            if (ip.isNotEmpty()) {
                prefs.edit()
                    .putString("pi_ip", ip)
                    .apply()

                connectionText.text = "Pi IP saved: $ip"
            } else {
                connectionText.text = "Please enter a valid IP address."
            }
        }, spaced(8))

        connectionText = createText("", 13f, mutedColor).apply {
            setPadding(0, dp(12), 0, 0)
        }
        pi.addView(connectionText)

        // Notification access
        val access = createCard(content, "NOTIFICATION ACCESS", mint, mintSoft)

        notificationText = createText("", 13f, textColor, true).apply {
            setPadding(dp(14), dp(7), dp(14), dp(7))
        }

        access.addView(
            notificationText,
            LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = dp(10) }
        )

        access.addView(createButton("Open notification settings", mint, mintSoft) {
            startActivity(
                Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS)
            )
        }, spaced(10))

        // Notifications forwarded to the DeskOS Notifications tab
        val checkedStates = arrayOf(intArrayOf(android.R.attr.state_checked), intArrayOf())

        val forward = Switch(this).apply {
            text = "Show phone notifications on DeskOS"
            textSize = 15f
            setTextColor(textColor)
            isChecked = prefs.getBoolean("forward_notifications", true)
            thumbTintList = ColorStateList(checkedStates, intArrayOf(mint, mutedColor))
            trackTintList = ColorStateList(checkedStates, intArrayOf(mint, mutedColor))
            setOnCheckedChangeListener { _, value ->
                prefs.edit().putBoolean("forward_notifications", value).apply()
            }
        }
        access.addView(forward, spaced(14))

        createReminderSection(content)

        // Photos sent from the DeskOS gallery
        val photos = createCard(content, "PHOTOS FROM DESKOS", blue, blueSoft)
        photoText = createText("No photos received yet", 14f, textColor)
        photos.addView(photoText)
        photos.addView(
            createText("Saved in Pictures/DeskOS on this phone.", 12f, mutedColor),
            spaced(6)
        )

        photos.addView(createButton("Clear photo history", peach, peachSoft) {
            prefs.edit()
                .remove("photos_received")
                .remove("last_photo")
                .apply()

            photoText.text = "No photos received yet"
        }, spaced(10))

        photos.addView(
            createText("This only clears the list above. The pictures stay in Pictures/DeskOS.", 11f, mutedColor),
            spaced(6)
        )

        // Screensaver
        createScreensaverSection(content)

        applyCardOrder(content, "main")

        return content
    }

    // =========================================
    // TAB 2: DESKOS (UI, WATCH FACE, TAB ORDER)
    // =========================================

    private fun buildDeskosTab(): LinearLayout {

        val content = pageContent()

        createHeader(content, appName, "Watch face, screen colours and tab order")

        // ---- watch face ----
        val face = createCard(content, "WATCH FACE", pink, pinkSoft, true)

        faceTitle = createText("Face 1 of 130", 22f, textColor, true)
        faceNameText = createText("", 14f, lavender)
        face.addView(faceTitle)
        face.addView(faceNameText)

        face.addView(
            createText("Type a number from 1 to 130, or use the arrows.", 12f, mutedColor),
            spaced(8)
        )

        val row = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }

        faceInput = createNumberInput("1").apply { gravity = Gravity.CENTER }

        faceInput.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, st: Int, c: Int, a: Int) {}
            override fun onTextChanged(s: CharSequence?, st: Int, b: Int, c: Int) {}
            override fun afterTextChanged(s: Editable?) {
                showFaceLabels(typedFace())
            }
        })

        row.addView(
            smallButton("<", pink, pinkSoft) { stepFace(-1) },
            LinearLayout.LayoutParams(dp(64), LinearLayout.LayoutParams.WRAP_CONTENT)
        )
        row.addView(
            faceInput,
            LinearLayout.LayoutParams(
                0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f
            ).apply {
                marginStart = dp(8)
                marginEnd = dp(8)
            }
        )
        row.addView(
            smallButton(">", pink, pinkSoft) { stepFace(1) },
            LinearLayout.LayoutParams(dp(64), LinearLayout.LayoutParams.WRAP_CONTENT)
        )

        face.addView(row, spaced(10))

        face.addView(createButton("Show this face on DeskOS", mint, mintSoft) {
            sendFace(typedFace())
        }, spaced(10))

        faceStatus = createText("", 13f, mutedColor).apply {
            setPadding(0, dp(10), 0, 0)
        }
        face.addView(faceStatus)

        // ---- colours ----
        val look = createCard(content, "LOOK", lavender, lavenderSoft)

        look.addView(
            createText("Pick the colours of the Pi screen. Each button shows the theme's own colours. (The Dark / Light chip at the top changes this app.)", 13f, mutedColor)
        )

        themeGrid = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        look.addView(themeGrid, spaced(10))

        themeStatus = createText("", 13f, mutedColor).apply {
            setPadding(0, dp(10), 0, 0)
        }
        look.addView(themeStatus)

        // ---- eye colour ----
        val eyes = createCard(content, "EMO EYE COLOUR", pink, pinkSoft)

        eyes.addView(
            createText("Colour of the Emo eyes and the game eyes. Match theme uses the eye colour of the chosen theme.", 13f, mutedColor)
        )

        eyeGrid = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        eyes.addView(eyeGrid, spaced(10))

        eyeStatus = createText("", 13f, mutedColor).apply {
            setPadding(0, dp(10), 0, 0)
        }
        eyes.addView(eyeStatus)

        val turn = createCard(content, "SCREEN DIRECTION", blue, blueSoft)

        turn.addView(
            createText("Turn the Pi screen upside down (for a different stand).", 13f, mutedColor)
        )

        val rotateRow = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }

        rotateRow.addView(
            createButton("Normal", mint, mintSoft) { sendRotation(0) },
            LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
                .apply { marginEnd = dp(6) }
        )
        rotateRow.addView(
            createButton("Upside down", blue, blueSoft) { sendRotation(180) },
            LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
                .apply { marginStart = dp(6) }
        )
        turn.addView(rotateRow, spaced(10))

        rotateStatus = createText("", 13f, mutedColor).apply {
            setPadding(0, dp(10), 0, 0)
        }
        turn.addView(rotateStatus)

        // ---- voice assistant ----
        val voice = createCard(content, "VOICE (HELLO EMO)", mint, mintSoft)

        voice.addView(
            createText(
                "Say Hello Emo, or tap the mic on the Emo page, then ask for the " +
                        "weather, a tab, the time, or how you are. It needs the Bluetooth " +
                        "speaker and the voice setup on the Pi (see the Guide).",
                13f, mutedColor
            )
        )

        val voiceStates = arrayOf(intArrayOf(android.R.attr.state_checked), intArrayOf())

        voiceSwitch = Switch(this).apply {
            text = "Voice assistant on"
            textSize = 15f
            setTextColor(textColor)
            thumbTintList = ColorStateList(voiceStates, intArrayOf(mint, mutedColor))
            trackTintList = ColorStateList(voiceStates, intArrayOf(mint, mutedColor))

            setOnCheckedChangeListener { _, on ->
                if (!voiceUpdating) sendVoice(JSONObject().put("enabled", on))
            }
        }
        voice.addView(voiceSwitch, spaced(12))

        voice.addView(createButton("Talk now", mint, mintSoft) {
            sendVoice(JSONObject().put("talk", true))
        }, spaced(10))

        voice.addView(createButton("Refresh status", blue, blueSoft) {
            loadDeskosConfig()
        }, spaced(8))

        voiceStatus = createText("Open this tab with DeskOS connected to see the status.", 13f, mutedColor).apply {
            setPadding(0, dp(10), 0, 0)
        }
        voice.addView(voiceStatus)

        // ---- stocks watchlist ----
        val stocks = createCard(content, "STOCKS WATCHLIST", mint, mintSoft)

        stocks.addView(
            createText(
                "Symbols shown on the Stocks tab, separated by commas (up to 8). " +
                        "Gold, silver, Nifty and Sensex are GC=F, SI=F, ^NSEI, ^BSESN. " +
                        "Indian shares end in .NS (RELIANCE.NS). Leave it empty for the default list.",
                13f, mutedColor
            )
        )

        stocksInput = createInput("").apply {
            hint = "GC=F, SI=F, ^NSEI, ^BSESN, RELIANCE.NS"
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS
        }
        stocks.addView(stocksInput, spaced(10))

        stocks.addView(
            createText(
                "Gold price for India: the world price plus import duty and 3% GST. " +
                        "The duty was 15% from May 2026. Change it here if the government changes it.",
                13f, mutedColor
            ),
            spaced(14)
        )

        dutyInput = createNumberInput("15")
        stocks.addView(dutyInput, spaced(6))

        stocks.addView(createButton("Save watchlist and duty", mint, mintSoft) {
            val symbols = JSONArray()

            for (part in stocksInput.text.toString().split(",", " ", "\n")) {
                if (part.trim().isNotEmpty()) symbols.put(part.trim().uppercase())
            }

            val body = JSONObject().put("stocks", symbols)
            val duty = dutyInput.text.toString().toDoubleOrNull()

            if (duty != null) body.put("gold_duty", duty)

            sendLive(body)
        }, spaced(10))

        // ---- social counters ----
        val social = createCard(content, "SOCIAL COUNTER", lavender, lavenderSoft)

        social.addView(
            createText(
                "YouTube needs a free API key (see the Guide). Instagram needs only your " +
                        "username, but Instagram often blocks this, so it may not show.",
                13f, mutedColor
            )
        )

        ytChannelInput = createInput("").apply { hint = "YouTube channel, like @mychannel" }
        social.addView(ytChannelInput, spaced(10))

        ytKeyInput = createInput("").apply {
            hint = "YouTube API key"
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
        }
        social.addView(ytKeyInput, spaced(8))

        igInput = createInput("").apply { hint = "Instagram username" }
        social.addView(igInput, spaced(8))

        social.addView(createButton("Save and refresh", lavender, lavenderSoft) {
            val body = JSONObject()
                .put("yt_channel", ytChannelInput.text.toString().trim())
                .put("ig_user", igInput.text.toString().trim())

            val key = ytKeyInput.text.toString().trim()
            if (key.isNotEmpty()) body.put("yt_key", key)

            sendLive(body)
            ytKeyInput.setText("")
        }, spaced(10))

        liveStatus = createText("", 13f, mutedColor).apply { setPadding(0, dp(10), 0, 0) }
        social.addView(liveStatus)

        // ---- show or hide tabs (closed until you tap it) ----
        val hide = createCard(content, "SHOW OR HIDE TABS", mint, mintSoft)

        hideBody = hide

        hideBody.addView(
            createText(
                "Switch a tab off to take it out of the Pi menu and the arrows, " +
                        "so DeskOS stays simple. Nothing is deleted: switch it on " +
                        "again any time. Home always stays.",
                13f, mutedColor
            ),
            spaced(10)
        )

        hideList = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        hideBody.addView(hideList, spaced(8))

        hideBody.addView(createButton("Apply to DeskOS", mint, mintSoft) {
            sendHidden()
        }, spaced(12))

        hideStatus = createText("", 13f, mutedColor).apply {
            setPadding(0, dp(10), 0, 0)
        }
        hideBody.addView(hideStatus)

        renderHideList()

        // ---- open a tab on the Pi (closed until you tap it) ----
        val show = createCard(content, "OPEN A TAB", peach, peachSoft)

        pageButtons = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
        }
        show.addView(pageButtons, spaced(2))

        renderPageButtons()

        // ---- tab order (closed until you tap it) ----
        val order = createCard(content, "TAB ORDER", blue, blueSoft)

        orderBody = order

        orderBody.addView(
            createText(
                "Touch and hold a tab, then drag it up or down. The top tab is the " +
                        "one DeskOS opens at start, and the arrows on the Pi screen " +
                        "follow this order. Press Apply when you are done.",
                13f, mutedColor
            ),
            spaced(10)
        )

        orderList = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
        }
        orderBody.addView(orderList, spaced(10))

        orderBody.addView(createButton("Apply to DeskOS", mint, mintSoft) {
            sendOrder()
        }, spaced(12))

        orderBody.addView(createButton("Reset to default order", peach, peachSoft) {
            tabOrder = (0 until defaultPageNames.size).toMutableList()
            orderChanged = true
            renderOrder()
            orderStatus.text = "Default order ready. Press Apply."
        }, spaced(8))

        orderBody.addView(createButton("Reload from DeskOS", blue, blueSoft) {
            orderChanged = false
            loadDeskosConfig()
        }, spaced(8))

        orderStatus = createText("", 13f, mutedColor).apply {
            setPadding(0, dp(10), 0, 0)
        }
        orderBody.addView(orderStatus)

        renderOrder()
        showFaceLabels(1)

        applyCardOrder(content, "deskos")

        return content
    }

    private fun smallButton(
        label: String,
        color: Int,
        soft: Int,
        action: () -> Unit
    ): Button {
        return createButton(label, color, soft, action).apply {
            minHeight = dp(44)
            minWidth = dp(48)
            textSize = 16f
            setPadding(dp(8), dp(4), dp(8), dp(4))
        }
    }

    private fun renderHideList() {

        tabOrder.removeAll { it in unavailablePages }
        hideList.removeAllViews()

        val states = arrayOf(intArrayOf(android.R.attr.state_checked), intArrayOf())

        for (id in tabOrder) {

            val name = pageNames.getOrElse(id) { "Tab $id" }

            val toggle = Switch(this).apply {
                text = if (id == 0) "$name (always on)" else name
                textSize = 15f
                setTextColor(textColor)
                setPadding(dp(14), dp(10), dp(14), dp(10))
                background = rounded(fieldColor, 18)
                thumbTintList = ColorStateList(states, intArrayOf(mint, mutedColor))
                trackTintList = ColorStateList(states, intArrayOf(mint, mutedColor))
                isChecked = id !in hiddenTabs
                isEnabled = id != 0

                setOnCheckedChangeListener { _, on ->
                    if (on) hiddenTabs.remove(id) else hiddenTabs.add(id)

                    hiddenChanged = true
                    hideStatus.text = "Changed. Press Apply to send it to DeskOS."
                }
            }

            hideList.addView(toggle, spaced(6))
        }
    }

    private fun sendHidden() {

        hideStatus.text = "Sending..."

        val list = JSONArray()

        for (id in hiddenTabs) {
            list.put(id)
        }

        commandLane.execute {
            try {
                request(
                    "/deskos/hidden",
                    JSONObject().put("hidden", list).toString().toByteArray(Charsets.UTF_8)
                )

                runOnUiThread {
                    hiddenChanged = false
                    hideStatus.text = "Sent. Hidden tabs: ${hiddenTabs.size}"
                    renderPageButtons()
                }

            } catch (e: Exception) {
                runOnUiThread { hideStatus.text = "Error: ${e.message}" }
            }
        }
    }

    private fun renderPageButtons() {

        tabOrder.removeAll { it in unavailablePages }
        pageButtons.removeAllViews()

        var row: LinearLayout? = null

        for ((position, id) in tabOrder.filter { it !in hiddenTabs }.withIndex()) {

            if (position % 2 == 0) {
                row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
                pageButtons.addView(row, spaced(8))
            }

            val active = id == shownPage

            val button = createButton(
                pageNames.getOrElse(id) { "Tab $id" },
                if (active) pink else textColor,
                if (active) pinkSoft else fieldColor
            ) { sendPage(id) }

            row?.addView(
                button,
                LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
                    .apply {
                        marginStart = dp(4)
                        marginEnd = dp(4)
                    }
            )
        }
    }

    private fun sendPage(id: Int) {

        commandLane.execute {
            try {
                request(
                    "/deskos/page",
                    JSONObject().put("page", id).toString().toByteArray(Charsets.UTF_8)
                )

                runOnUiThread {
                    shownPage = id
                    renderPageButtons()
                }

            } catch (e: Exception) {
                runOnUiThread { orderStatus.text = "Error: ${e.message}" }
            }
        }
    }

    private fun sendLive(body: JSONObject) {

        liveStatus.text = "Sending..."

        commandLane.execute {
            try {
                request("/deskos/live", body.toString().toByteArray(Charsets.UTF_8))

                runOnUiThread {
                    liveStatus.text = "Saved. Open the tab on DeskOS to see the numbers."
                    handler.postDelayed({ loadDeskosConfig() }, 1500)
                }

            } catch (e: Exception) {
                runOnUiThread { liveStatus.text = "Error: ${e.message}" }
            }
        }
    }

    private fun sendVoice(body: JSONObject) {

        voiceStatus.text = "Sending..."

        commandLane.execute {
            try {
                request("/deskos/voice", body.toString().toByteArray(Charsets.UTF_8))

                runOnUiThread {
                    voiceStatus.text = "Sent."
                    handler.postDelayed({ loadDeskosConfig() }, 1500)
                }

            } catch (e: Exception) {
                runOnUiThread { voiceStatus.text = "Error: ${e.message}" }
            }
        }
    }

    private fun sendRotation(degrees: Int) {

        rotateStatus.text = "Sending..."

        commandLane.execute {
            try {
                request(
                    "/deskos/rotate",
                    JSONObject().put("rotation", degrees).toString().toByteArray(Charsets.UTF_8)
                )

                runOnUiThread {
                    rotateStatus.text =
                        if (degrees == 180) "DeskOS screen is upside down" else "DeskOS screen is normal"
                }

            } catch (e: Exception) {
                runOnUiThread { rotateStatus.text = "Error: ${e.message}" }
            }
        }
    }

    private fun typedFace(): Int {
        val number = faceInput.text.toString().toIntOrNull() ?: currentFace
        return number.coerceIn(1, faceCount)
    }

    private fun showFaceLabels(number: Int) {
        faceTitle.text = "Face $number of $faceCount"

        faceNameText.text =
            if (number - 1 in faceNames.indices) faceNames[number - 1]
            else "Connect to DeskOS to see the name"
    }

    private fun stepFace(step: Int) {
        val next = ((typedFace() - 1 + step + faceCount) % faceCount) + 1
        faceInput.setText(next.toString())
        sendFace(next)
    }

    private fun sendFace(number: Int) {

        faceStatus.text = "Sending..."

        network.execute {
            try {
                request(
                    "/deskos/face",
                    JSONObject().put("face", number).toString().toByteArray(Charsets.UTF_8)
                )

                runOnUiThread {
                    currentFace = number
                    faceStatus.text = "Face $number is now on DeskOS"
                }

            } catch (e: Exception) {
                runOnUiThread { faceStatus.text = "Error: ${e.message}" }
            }
        }
    }

    private fun renderThemes(info: JSONObject) {

        val list = info.optJSONArray("themes") ?: return
        val current = info.optString("theme", "dark")

        themeGrid.removeAllViews()

        var row: LinearLayout? = null

        for (index in 0 until list.length()) {

            val item = list.getJSONObject(index)

            if (index % 2 == 0) {
                row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
                themeGrid.addView(row, spaced(8))
            }

            val id = item.optString("id")
            val label = (if (id == current) "✓ " else "") + item.optString("name")

            val button = createButton(
                label,
                Color.parseColor(item.optString("accent", "#FF8C00")),
                Color.parseColor(item.optString("bg", "#202020"))
            ) { sendTheme(id) }

            row?.addView(
                button,
                LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
                    .apply {
                        marginStart = dp(4)
                        marginEnd = dp(4)
                    }
            )
        }
    }

    private fun renderEyes(info: JSONObject) {

        val list = info.optJSONArray("eyes") ?: return
        val current = info.optString("eye", "theme")

        eyeGrid.removeAllViews()

        var row: LinearLayout? = null

        for (index in 0 until list.length()) {

            val item = list.getJSONObject(index)

            if (index % 2 == 0) {
                row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
                eyeGrid.addView(row, spaced(8))
            }

            val id = item.optString("id")
            val label = (if (id == current) "✓ " else "● ") + item.optString("name")

            // dark button so every eye colour, even white, can be seen
            val button = createButton(
                label,
                Color.parseColor(item.optString("color", "#FFFFFF")),
                Color.parseColor("#1E1E22")
            ) { sendEye(id) }

            row?.addView(
                button,
                LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
                    .apply {
                        marginStart = dp(4)
                        marginEnd = dp(4)
                    }
            )
        }
    }

    private fun sendEye(id: String) {

        eyeStatus.text = "Sending..."

        commandLane.execute {
            try {
                request(
                    "/deskos/eye",
                    JSONObject().put("eye", id).toString().toByteArray(Charsets.UTF_8)
                )

                runOnUiThread { eyeStatus.text = "Eye colour sent"; loadDeskosConfig() }

            } catch (e: Exception) {
                runOnUiThread { eyeStatus.text = "Error: ${e.message}" }
            }
        }
    }

    private fun sendTheme(name: String) {

        themeStatus.text = "Sending..."

        network.execute {
            try {
                request(
                    "/deskos/theme",
                    JSONObject().put("theme", name).toString().toByteArray(Charsets.UTF_8)
                )

                runOnUiThread { themeStatus.text = "Theme sent"; loadDeskosConfig() }

            } catch (e: Exception) {
                runOnUiThread { themeStatus.text = "Error: ${e.message}" }
            }
        }
    }

    private fun renderOrder() {

        tabOrder.removeAll { it in unavailablePages }
        orderList.removeAllViews()

        for ((position, id) in tabOrder.withIndex()) {

            val name = pageNames.getOrElse(id) { "Tab $id" }

            val row = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                background = rounded(fieldColor, 18)
                setPadding(dp(16), dp(14), dp(16), dp(14))
            }

            val label = createText(
                "${position + 1}.  $name" + if (position == 0) "   (opens first)" else "",
                15f,
                textColor,
                position == 0
            )

            row.addView(
                label,
                LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
            )

            row.addView(createText("=", 20f, mutedColor, true))

            makeDraggable(row, orderList) { from, to -> dropTab(from, to) }

            orderList.addView(row, spaced(6))
        }
    }

    private fun dropTab(from: Int, to: Int) {

        if (from == to || from !in tabOrder.indices || to !in tabOrder.indices) {
            return
        }

        val moved = tabOrder.removeAt(from)
        tabOrder.add(to, moved)

        orderChanged = true
        renderOrder()
        orderStatus.text = "Changed. Press Apply to send it to DeskOS."
    }

    // Touch and hold a row, then drag it up or down. Letting go drops it.
    private fun makeDraggable(
        row: View,
        container: LinearLayout,
        onDrop: (Int, Int) -> Unit
    ) {
        var startY = 0f
        var dragging = false
        var from = 0
        var target = 0
        val slop = ViewConfiguration.get(this).scaledTouchSlop

        val begin = Runnable {
            dragging = true
            from = container.indexOfChild(row)
            target = from
            row.parent?.requestDisallowInterceptTouchEvent(true)
            row.performHapticFeedback(HapticFeedbackConstants.LONG_PRESS)
            row.elevation = dp(10).toFloat()
            row.alpha = 0.9f
        }

        row.setOnTouchListener { _, event ->
            when (event.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    startY = event.rawY
                    dragging = false
                    handler.postDelayed(begin, 350)
                    true
                }

                MotionEvent.ACTION_MOVE -> {
                    if (!dragging) {
                        if (abs(event.rawY - startY) > slop) {
                            handler.removeCallbacks(begin)
                        }
                    } else {
                        val shift = event.rawY - startY
                        row.translationY = shift

                        val centre = row.top + row.height / 2f + shift
                        var best = from
                        var bestGap = Float.MAX_VALUE

                        for (i in 0 until container.childCount) {
                            val child = container.getChildAt(i)
                            val gap = abs(child.top + child.height / 2f - centre)

                            if (gap < bestGap) {
                                bestGap = gap
                                best = i
                            }
                        }

                        target = best

                        val step =
                            if (container.childCount > 1)
                                (container.getChildAt(1).top - container.getChildAt(0).top).toFloat()
                            else row.height.toFloat()

                        for (i in 0 until container.childCount) {
                            if (i == from) continue

                            val move = when {
                                from < target && i in (from + 1)..target -> -step
                                from > target && i in target until from -> step
                                else -> 0f
                            }

                            container.getChildAt(i).animate().translationY(move)
                                .setDuration(100).start()
                        }
                    }
                    true
                }

                MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                    handler.removeCallbacks(begin)

                    val wasDragging = dragging
                    dragging = false

                    for (i in 0 until container.childCount) {
                        container.getChildAt(i).apply {
                            animate().cancel()
                            translationY = 0f
                            alpha = 1f
                            elevation = 0f
                        }
                    }

                    if (wasDragging && event.actionMasked == MotionEvent.ACTION_UP &&
                        target != from
                    ) {
                        onDrop(from, target)
                    }
                    true
                }

                else -> true
            }
        }
    }

    private fun sendOrder() {

        orderStatus.text = "Sending..."

        val list = JSONArray()

        for (id in tabOrder) {
            list.put(id)
        }

        network.execute {
            try {
                request(
                    "/deskos/order",
                    JSONObject().put("order", list).toString().toByteArray(Charsets.UTF_8)
                )

                runOnUiThread {
                    orderChanged = false
                    orderStatus.text = "Tab order sent to DeskOS"
                }

            } catch (e: Exception) {
                runOnUiThread { orderStatus.text = "Error: ${e.message}" }
            }
        }
    }

    // Must start on the main thread: the request itself runs on the network thread
    private fun loadDeskosConfig() {

        network.execute {
            try {
                val info = JSONObject(request("/deskos/config", null))
                runOnUiThread { applyDeskosConfig(info) }

            } catch (e: Exception) {
                runOnUiThread {
                    faceStatus.text = "Cannot reach DeskOS: ${e.message}"
                }
            }
        }
    }

    private fun applyDeskosConfig(info: JSONObject) {

        faceCount = info.optInt("face_count", 130)
        currentFace = info.optInt("face", 1)

        val names = info.optJSONArray("face_names")

        if (names != null) {
            faceNames = List(names.length()) { names.optString(it) }
        }

        val pages = info.optJSONArray("pages")

        if (pages != null) {
            val loaded = MutableList(pages.length()) { "Tab $it" }

            for (index in 0 until pages.length()) {
                val item = pages.getJSONObject(index)
                val id = item.optInt("id", index)

                if (id in loaded.indices) {
                    loaded[id] = item.optString("name", "Tab $id")
                }
            }

            pageNames = loaded
        }

        // never replace an order that is being edited
        val saved = info.optJSONArray("order")

        if (saved != null && !orderChanged) {
            tabOrder = MutableList(saved.length()) { saved.optInt(it) }
        }

        if (!faceInput.hasFocus()) {
            faceInput.setText(currentFace.toString())
        }

        showFaceLabels(typedFace())
        renderOrder()

        themeStatus.text = "DeskOS theme: ${info.optString("theme", "dark")}"
        renderThemes(info)
        renderEyes(info)

        val hid = info.optJSONArray("hidden")

        if (hid != null && !hiddenChanged) {
            hiddenTabs.clear()

            for (index in 0 until hid.length()) {
                if (hid.optInt(index) !in unavailablePages) {
                    hiddenTabs.add(hid.optInt(index))
                }
            }

            hideStatus.text = "Hidden tabs: ${hiddenTabs.size}"
        }

        renderHideList()

        rotateStatus.text =
            if (info.optInt("rotation", 0) == 180) "DeskOS screen is upside down"
            else "DeskOS screen is normal"

        val liveInfo = info.optJSONObject("live")

        if (liveInfo != null && ::stocksInput.isInitialized) {
            val list = liveInfo.optJSONArray("stocks")

            if (list != null && !stocksInput.hasFocus()) {
                stocksInput.setText(List(list.length()) { list.optString(it) }.joinToString(", "))
            }

            if (!dutyInput.hasFocus() && liveInfo.has("gold_duty")) {
                dutyInput.setText(liveInfo.optDouble("gold_duty", 15.0).toString().removeSuffix(".0"))
            }

            if (!ytChannelInput.hasFocus()) ytChannelInput.setText(liveInfo.optString("yt_channel"))
            if (!igInput.hasFocus()) igInput.setText(liveInfo.optString("ig_user"))

            ytKeyInput.hint =
                if (liveInfo.optBoolean("yt_key_set")) "API key saved (type a new one to replace)"
                else "YouTube API key"
        }

        val voiceInfo = info.optJSONObject("voice")

        if (voiceInfo != null) {
            voiceUpdating = true
            voiceSwitch.isChecked = voiceInfo.optBoolean("enabled", false)
            voiceUpdating = false

            val heard = voiceInfo.optString("heard")
            val said = voiceInfo.optString("reply")

            voiceStatus.text = "Status: ${voiceInfo.optString("state")} - ${voiceInfo.optString("message")}" +
                    (if (heard.isNotEmpty()) "\nHeard: $heard" else "") +
                    (if (said.isNotEmpty()) "\nSaid: $said" else "")
        } else {
            voiceStatus.text = "This DeskOS is an older version without voice."
        }

        shownPage = info.optInt("page", -1)
        renderPageButtons()

        val piEdition = info.optString("edition", "")

        if (::editionNote.isInitialized) {
            editionNote.text = when {
                piEdition.isEmpty() -> "This DeskOS is an older version without the Pro / standard setting."
                (piEdition == "pro") == isPro ->
                    "Your DeskOS is the ${if (isPro) "Pro" else "standard"} version, same as this app."
                else ->
                    "Warning: the DeskOS on your Pi is the ${piEdition} version but this app is set to " +
                            "${if (isPro) "DeskOS Pro" else "DeskOS"}. Change the version below."
            }
        }

        if (!orderChanged) {
            orderStatus.text = "Order loaded from DeskOS"
        }
    }

    // =========================================
    // TAB 3: CONTROL (CAMERA AND JOYSTICK)
    // =========================================

    private val controlRunnable = object : Runnable {
        override fun run() {
            pollControl()
            handler.postDelayed(this, 800)
        }
    }

    private fun startControlPolling() {
        handler.removeCallbacks(controlRunnable)
        handler.post(controlRunnable)
    }

    private fun stopControlPolling() {
        handler.removeCallbacks(controlRunnable)
    }

    private fun twoButtons(first: Button, second: Button): LinearLayout {
        return LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL

            addView(
                first,
                LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
                    .apply { marginEnd = dp(6) }
            )
            addView(
                second,
                LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
                    .apply { marginStart = dp(6) }
            )
        }
    }

    private fun buildControlTab(): LinearLayout {

        val content = pageContent()

        createHeader(content, "Control", if (isPro) "Camera, follow mode and joystick" else "Camera and hand games")

        // ---- live camera ----
        val cam = createCard(content, "LIVE CAMERA", pink, pinkSoft, true)

        previewImage = ImageView(this).apply {
            scaleType = ImageView.ScaleType.FIT_CENTER
            background = rounded(fieldColor, 18)
        }

        cam.addView(
            previewImage,
            LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, dp(220)
            ).apply { topMargin = dp(4) }
        )

        previewInfo = createText("Connecting...", 13f, mutedColor).apply {
            setPadding(0, dp(8), 0, 0)
        }
        cam.addView(previewInfo)

        cameraButton = createButton("Camera", pink, pinkSoft) {
            sendCamera(JSONObject().put("camera", !camOn))
        }
        followButton = createButton("Follow", mint, mintSoft) {
            sendCamera(JSONObject().put("follow", !followOn))
        }
        mirrorButton = createButton("Mirror", blue, blueSoft) {
            sendCamera(JSONObject().put("mirror", !mirrorOn))
        }
        invertButton = createButton("Invert", blue, blueSoft) {
            sendCamera(JSONObject().put("invert", !invertOn))
        }

        cam.addView(twoButtons(cameraButton, followButton), spaced(12))
        cam.addView(twoButtons(mirrorButton, invertButton), spaced(10))

        cam.addView(
            createButton("Take photo", lavender, lavenderSoft) {
                sendCamera(JSONObject().put("capture", true))
            },
            spaced(10)
        )

        cam.addView(
            createText(
                "Mirror flips the picture left to right. Invert turns it upside down " +
                        "(for a camera mounted the other way up).",
                12f, mutedColor
            ),
            spaced(10)
        )

        driverWarning = createText("", 12f, peach, true).apply {
            setPadding(0, dp(12), 0, 0)
            visibility = View.GONE
        }
        cam.addView(driverWarning)

        // ---- joystick (DeskOS Pro only) ----
        joyInfo = createText("Pan -   Tilt -", 15f, textColor, true).apply {
            gravity = Gravity.CENTER
            setPadding(0, dp(12), 0, dp(4))
        }

        // without servos the card goes into a holder that is never shown
        val joyHolder = if (isPro) content else LinearLayout(this)

        val joy = createCard(joyHolder, "JOYSTICK", mint, mintSoft)

        joy.addView(
            createText(
                "Each tap turns the camera 5 degrees. Hold a button to keep turning. " +
                        "Using it switches Follow off.",
                13f, mutedColor
            )
        )

        joy.addView(joyInfo)

        fun joyRow(left: View?, middle: View?, right: View?): LinearLayout {
            return LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL

                for (view in listOf(left, middle, right)) {
                    addView(
                        view ?: View(this@MainActivity),
                        LinearLayout.LayoutParams(0, dp(70), 1f).apply {
                            marginStart = dp(4)
                            marginEnd = dp(4)
                            topMargin = dp(4)
                            bottomMargin = dp(4)
                        }
                    )
                }
            }
        }

        joy.addView(joyRow(null, joyButton("▲", "up"), null))
        joy.addView(
            joyRow(
                joyButton("◀", "left"),
                createButton("Centre", pink, pinkSoft) { sendJoy("centre") },
                joyButton("▶", "right")
            )
        )
        joy.addView(joyRow(null, joyButton("▼", "down"), null))

        // ---- hand games ----
        val games = createCard(content, "HAND GAMES", blue, blueSoft)

        games.addView(
            createText(
                "If Emo misreads your hand, hold your open palm in the middle of the " +
                        "camera picture (turn the camera on first) and press the button. " +
                        "DeskOS learns your skin colour from it.",
                13f, mutedColor
            )
        )

        games.addView(createButton("Learn my hand colour", blue, blueSoft) {
            calibrateStatus.text = "Sending..."

            commandLane.execute {
                try {
                    request("/games/calibrate", "{}".toByteArray(Charsets.UTF_8))
                    runOnUiThread { calibrateStatus.text = "Done. Check the message on DeskOS." }
                } catch (e: Exception) {
                    runOnUiThread { calibrateStatus.text = "Error: ${e.message}" }
                }
            }
        }, spaced(12))

        calibrateStatus = createText("", 13f, mutedColor).apply {
            setPadding(0, dp(10), 0, 0)
        }
        games.addView(calibrateStatus)

        applyCardOrder(content, "control")

        return content
    }

    // An arrow that sends one step when touched and keeps going while held
    private fun joyButton(label: String, move: String): Button {

        val button = createButton(label, pink, pinkSoft) {}

        button.textSize = 24f

        val repeat = object : Runnable {
            override fun run() {
                sendJoy(move)
                handler.postDelayed(this, 350)
            }
        }

        button.setOnTouchListener { view, event ->
            when (event.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    view.isPressed = true
                    sendJoy(move)
                    handler.postDelayed(repeat, 700)
                }

                MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                    view.isPressed = false
                    handler.removeCallbacks(repeat)
                }
            }
            true
        }

        return button
    }

    private fun sendJoy(move: String) {

        if (joyBusy) {
            return
        }

        joyBusy = true

        commandLane.execute {
            try {
                request(
                    "/joystick",
                    JSONObject().put("move", move).toString().toByteArray(Charsets.UTF_8)
                )
            } catch (e: Exception) {
                runOnUiThread { joyInfo.text = "Error: ${e.message}" }
            } finally {
                joyBusy = false
            }
        }
    }

    private fun sendCamera(data: JSONObject) {

        commandLane.execute {
            try {
                request("/camera/control", data.toString().toByteArray(Charsets.UTF_8))
                handler.postDelayed({ pollControl() }, 700)
            } catch (e: Exception) {
                runOnUiThread { previewInfo.text = "Error: ${e.message}" }
            }
        }
    }

    private fun pollControl() {

        if (pollBusy) {
            return
        }

        pollBusy = true

        network.execute {
            try {
                val status = JSONObject(request("/camera/status", null))
                var picture: Bitmap? = null

                if (status.optBoolean("camera")) {
                    try {
                        val bytes = requestBytes("/camera/preview.jpg", null)
                        picture = BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
                    } catch (e: Exception) {
                        // the picture is optional: keep the status
                    }
                }

                runOnUiThread { showControl(status, picture) }

            } catch (e: Exception) {
                runOnUiThread {
                    previewInfo.text = "Cannot reach DeskOS: ${e.message}"
                }
            } finally {
                pollBusy = false
            }
        }
    }

    private fun showControl(status: JSONObject, picture: Bitmap?) {

        camOn = status.optBoolean("camera")
        followOn = status.optBoolean("follow")
        mirrorOn = status.optBoolean("mirror")
        invertOn = status.optBoolean("invert", status.optBoolean("vflip"))

        cameraButton.text = if (camOn) "Camera: ON" else "Camera: OFF"
        followButton.text = if (followOn) "Follow: ON" else "Follow: OFF"
        mirrorButton.text = if (mirrorOn) "Mirror: ON" else "Mirror: OFF"
        invertButton.text = if (invertOn) "Invert: ON" else "Invert: OFF"

        if (picture != null) {
            previewImage.setImageBitmap(picture)
        } else if (!camOn) {
            previewImage.setImageDrawable(null)
        }

        previewInfo.text =
            if (!camOn) "Camera is off. Press Camera to turn it on."
            else "Status: ${status.optString("status", "-")}"

        joyInfo.text = "Pan ${status.optDouble("pan", 0.0)}°     Tilt ${status.optDouble("tilt", 0.0)}°"

        val servos = status.optBoolean("servos", false)
        val steady = status.optBoolean("steady", true)

        if (!isPro) {
            driverWarning.visibility = View.GONE
        } else if (servos && !steady) {
            driverWarning.text =
                "Servo signal is not steady (software timing), which can make the " +
                        "camera twitch or jump. On the Pi run: sudo systemctl enable " +
                        "--now pigpiod   and restart DeskOS."
            driverWarning.visibility = View.VISIBLE
        } else if (!servos) {
            driverWarning.text = "Servos not found on the Pi."
            driverWarning.visibility = View.VISIBLE
        } else {
            driverWarning.visibility = View.GONE
        }
    }

    // =========================================
    // START SCREEN: DeskOS or DeskOS Pro
    // =========================================

    private fun showEditionPicker() {

        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_VERTICAL
            fitsSystemWindows = true
            setPadding(dp(20), dp(28), dp(20), dp(28))
            background = GradientDrawable(
                GradientDrawable.Orientation.TOP_BOTTOM,
                intArrayOf(bgTop, bgBottom)
            )
        }

        root.addView(createText("Welcome", 14f, mutedColor, true))
        root.addView(createText("Choose your DeskOS", 30f, textColor, true), spaced(4))
        root.addView(
            createText(
                "Pick the version you built. You can change it later in the Guide tab.",
                14f, mutedColor
            ),
            spaced(6)
        )

        fun option(title: String, description: String, color: Int, soft: Int, value: String) {

            val card = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(dp(22), dp(20), dp(22), dp(22))
                background = rounded(cardColor, 28)
                setOnClickListener {
                    prefs.edit().putString("edition", value).putInt("tab", 0).apply()
                    recreate()
                }
            }

            card.addView(
                createText(title, 26f, color, true).apply {
                    setPadding(dp(14), dp(6), dp(14), dp(6))
                    background = rounded(soft, 18)
                },
                LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                )
            )

            card.addView(createText(description, 14f, textColor), spaced(12))
            card.addView(createText("Tap to choose", 13f, color, true), spaced(12))

            root.addView(card, spaced(18))
        }

        option(
            "DeskOS",
            "For the version WITHOUT servos. Watch faces, themes, music, lyrics, " +
                    "camera with mirror and invert, hand games, scribble, timers, " +
                    "gallery and notifications.",
            mint, mintSoft, "standard"
        )

        option(
            "DeskOS Pro",
            "For the version WITH the 2-servo camera gimbal. Everything in DeskOS " +
                    "plus the joystick and camera following control.",
            pink, pinkSoft, "pro"
        )

        setContentView(ScrollView(this).apply {
            isFillViewport = true
            addView(root)
        })

        styleSystemBars()
    }

    // =========================================
    // TAB 4: SCRIBBLE (draw, quote, pixel art)
    // =========================================

    private lateinit var drawView: DrawView
    private lateinit var pixelView: PixelView
    private lateinit var scribbleStatus: TextView
    private lateinit var quoteInput: EditText
    private lateinit var authorInput: EditText
    private lateinit var quotePreview: TextView
    private lateinit var quoteSizeButton: Button
    private lateinit var quoteBoldButton: Button
    private lateinit var gridSizeButton: Button
    private lateinit var gridLinesButton: Button
    private val scribbleSections = mutableListOf<View>()
    private val scribbleModeButtons = mutableListOf<Button>()
    private var scribbleMode = 0
    private var quoteFg = Color.parseColor("#FFFFFF")
    private var quoteBg = Color.parseColor("#101014")
    private var quoteSize = "auto"
    private var quoteBold = true
    private var gridChoice = 1
    private var gridLines = true

    private val gridSizes = listOf(
        Pair(8, 8), Pair(16, 16), Pair(24, 14), Pair(32, 18)
    )

    private val penColours = intArrayOf(
        Color.parseColor("#FFFFFF"), Color.parseColor("#FF3050"),
        Color.parseColor("#FF9020"), Color.parseColor("#FFE040"),
        Color.parseColor("#40E070"), Color.parseColor("#20D0E0"),
        Color.parseColor("#3080FF"), Color.parseColor("#9060FF"),
        Color.parseColor("#FF60C0"), Color.parseColor("#8B5A2B"),
        Color.parseColor("#808080"), Color.parseColor("#101014")
    )

    private val backgroundColours = intArrayOf(
        Color.parseColor("#101014"), Color.parseColor("#101030"),
        Color.parseColor("#301018"), Color.parseColor("#103020"),
        Color.parseColor("#FFFFFF"), Color.parseColor("#FFF4E0")
    )

    // pixel art: colour 0 is the background
    private val pixelColours = intArrayOf(
        Color.parseColor("#101014"), Color.parseColor("#FFFFFF"),
        Color.parseColor("#FF3050"), Color.parseColor("#FF9020"),
        Color.parseColor("#FFE040"), Color.parseColor("#40E070"),
        Color.parseColor("#20D0E0"), Color.parseColor("#3080FF"),
        Color.parseColor("#9060FF"), Color.parseColor("#FF60C0"),
        Color.parseColor("#8B5A2B"), Color.parseColor("#808080")
    )

    private fun hexColour(color: Int): String =
        String.format("#%06X", color and 0xFFFFFF)

    class Stroke(val colour: Int, val width: Float, val points: MutableList<FloatArray>)

    // A row of round colour buttons. The chosen one has a ring.
    private inner class PaletteBar(
        context: Context,
        private val colours: IntArray,
        private var selected: Int,
        private val onPick: (Int) -> Unit
    ) : LinearLayout(context) {

        init {
            orientation = LinearLayout.VERTICAL
            render()
        }

        private fun render() {

            removeAllViews()

            var row: LinearLayout? = null

            for ((index, colour) in colours.withIndex()) {

                if (index % 6 == 0) {
                    row = LinearLayout(context).apply { orientation = LinearLayout.HORIZONTAL }
                    addView(
                        row,
                        LinearLayout.LayoutParams(
                            LinearLayout.LayoutParams.MATCH_PARENT,
                            LinearLayout.LayoutParams.WRAP_CONTENT
                        )
                    )
                }

                val chosen = index == selected

                val dot = View(context).apply {
                    background = GradientDrawable().apply {
                        shape = GradientDrawable.OVAL
                        setColor(colour)
                        setStroke(
                            if (chosen) dp(4) else dp(1),
                            if (chosen) textColor else mutedColor
                        )
                    }
                    setOnClickListener {
                        selected = index
                        render()
                        onPick(index)
                    }
                }

                row?.addView(
                    dot,
                    LinearLayout.LayoutParams(dp(40), dp(40)).apply {
                        setMargins(dp(5), dp(5), dp(5), dp(5))
                    }
                )
            }
        }
    }

    // The drawing area. Same shape as the Pi screen picture (456 x 252).
    private inner class DrawView(context: Context) : View(context) {

        val strokes = mutableListOf<Stroke>()
        var penColour = Color.parseColor("#FFFFFF")
        var penWidth = 0.012f
        var backgroundColour = Color.parseColor("#101014")
            set(value) {
                field = value
                invalidate()
            }

        private var current: Stroke? = null

        private val line = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE
            strokeCap = Paint.Cap.ROUND
            strokeJoin = Paint.Join.ROUND
        }

        private val dotPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.FILL
        }

        override fun onMeasure(widthSpec: Int, heightSpec: Int) {
            val width = MeasureSpec.getSize(widthSpec)
            setMeasuredDimension(width, (width * 252f / 456f).toInt())
        }

        override fun onDraw(canvas: Canvas) {

            canvas.drawColor(backgroundColour)

            val w = width.toFloat()
            val h = height.toFloat()

            for (stroke in strokes) {

                line.color = stroke.colour
                line.strokeWidth = stroke.width * w
                dotPaint.color = stroke.colour

                if (stroke.points.size == 1) {
                    canvas.drawCircle(
                        stroke.points[0][0] * w,
                        stroke.points[0][1] * h,
                        stroke.width * w / 2f,
                        dotPaint
                    )
                } else {
                    val path = Path()
                    path.moveTo(stroke.points[0][0] * w, stroke.points[0][1] * h)

                    for (i in 1 until stroke.points.size) {
                        path.lineTo(stroke.points[i][0] * w, stroke.points[i][1] * h)
                    }

                    canvas.drawPath(path, line)
                }
            }
        }

        private fun point(x: Float, y: Float): FloatArray {
            val w = width.toFloat().coerceAtLeast(1f)
            val h = height.toFloat().coerceAtLeast(1f)
            return floatArrayOf((x / w).coerceIn(0f, 1f), (y / h).coerceIn(0f, 1f))
        }

        override fun onTouchEvent(event: MotionEvent): Boolean {

            when (event.actionMasked) {

                MotionEvent.ACTION_DOWN -> {
                    parent?.requestDisallowInterceptTouchEvent(true)

                    val stroke = Stroke(penColour, penWidth, mutableListOf())
                    stroke.points.add(point(event.x, event.y))
                    strokes.add(stroke)
                    current = stroke
                    invalidate()
                }

                MotionEvent.ACTION_MOVE -> {
                    val stroke = current ?: return true

                    for (i in 0 until event.historySize) {
                        stroke.points.add(
                            point(event.getHistoricalX(i), event.getHistoricalY(i))
                        )
                    }

                    stroke.points.add(point(event.x, event.y))
                    invalidate()
                }

                MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                    current = null
                    parent?.requestDisallowInterceptTouchEvent(false)
                }
            }

            return true
        }

        fun undo() {
            if (strokes.isNotEmpty()) {
                strokes.removeAt(strokes.size - 1)
                invalidate()
            }
        }

        fun clearAll() {
            strokes.clear()
            invalidate()
        }
    }

    // The pixel grid: tap or drag to paint squares.
    private inner class PixelView(context: Context) : View(context) {

        var cols = 16
        var rows = 16
        var cells = IntArray(16 * 16)
        var selectedColour = 1
        var showLines = true

        private val paint = Paint().apply { style = Paint.Style.FILL }
        private val linePaint = Paint().apply {
            style = Paint.Style.STROKE
            strokeWidth = 1f
            color = Color.parseColor("#55808080")
        }

        fun resizeGrid(newCols: Int, newRows: Int) {
            cols = newCols
            rows = newRows
            cells = IntArray(cols * rows)
            requestLayout()
            invalidate()
        }

        fun fillAll(index: Int) {
            cells.fill(index)
            invalidate()
        }

        override fun onMeasure(widthSpec: Int, heightSpec: Int) {
            val width = MeasureSpec.getSize(widthSpec)
            setMeasuredDimension(width, (width.toFloat() * rows / cols).toInt())
        }

        override fun onDraw(canvas: Canvas) {

            val cw = width.toFloat() / cols
            val ch = height.toFloat() / rows

            for (row in 0 until rows) {
                for (col in 0 until cols) {
                    paint.color = pixelColours[cells[row * cols + col]]
                    canvas.drawRect(col * cw, row * ch, (col + 1) * cw, (row + 1) * ch, paint)
                }
            }

            if (showLines) {
                for (col in 0..cols) {
                    canvas.drawLine(col * cw, 0f, col * cw, height.toFloat(), linePaint)
                }

                for (row in 0..rows) {
                    canvas.drawLine(0f, row * ch, width.toFloat(), row * ch, linePaint)
                }
            }
        }

        private fun paintAt(x: Float, y: Float) {

            val col = (x / (width.toFloat() / cols)).toInt()
            val row = (y / (height.toFloat() / rows)).toInt()

            if (col in 0 until cols && row in 0 until rows) {
                val index = row * cols + col

                if (cells[index] != selectedColour) {
                    cells[index] = selectedColour
                    invalidate()
                }
            }
        }

        override fun onTouchEvent(event: MotionEvent): Boolean {

            when (event.actionMasked) {

                MotionEvent.ACTION_DOWN -> {
                    parent?.requestDisallowInterceptTouchEvent(true)
                    paintAt(event.x, event.y)
                }

                MotionEvent.ACTION_MOVE -> {
                    for (i in 0 until event.historySize) {
                        paintAt(event.getHistoricalX(i), event.getHistoricalY(i))
                    }

                    paintAt(event.x, event.y)
                }

                MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                    parent?.requestDisallowInterceptTouchEvent(false)
                }
            }

            return true
        }
    }

    private fun buildScribbleTab(): LinearLayout {

        val content = pageContent()

        createHeader(content, "Scribble", "Draw, type a quote or make pixel art for $appName")

        // ---- what to make ----
        val modes = createCard(content, "WHAT TO MAKE", pink, pinkSoft, true)

        val modeRow = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }

        for ((index, name) in listOf("Draw", "Quote", "Pixel art").withIndex()) {

            val button = createButton(name, pink, pinkSoft) { showScribbleMode(index) }
            button.textSize = 13f
            scribbleModeButtons.add(button)

            modeRow.addView(
                button,
                LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
                    .apply {
                        marginStart = dp(3)
                        marginEnd = dp(3)
                    }
            )
        }

        modes.addView(modeRow)

        // ---- draw ----
        val draw = createCard(content, "DRAW", pink, pinkSoft, true)
        scribbleSections.add(outerOf(draw))

        drawView = DrawView(this)

        draw.addView(
            drawView,
            LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            )
        )

        draw.addView(createText("Pen colour", 12f, mutedColor, true), spaced(12))
        draw.addView(
            PaletteBar(this, penColours, 0) { drawView.penColour = penColours[it] },
            spaced(2)
        )

        val widths = floatArrayOf(0.006f, 0.012f, 0.024f)
        val widthNames = listOf("Thin", "Medium", "Thick")
        val widthRow = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }

        for ((index, name) in widthNames.withIndex()) {

            val button = createButton(name, textColor, fieldColor) {
                drawView.penWidth = widths[index]
            }
            button.textSize = 13f

            widthRow.addView(
                button,
                LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
                    .apply {
                        marginStart = dp(3)
                        marginEnd = dp(3)
                    }
            )
        }

        draw.addView(createText("Pen size", 12f, mutedColor, true), spaced(10))
        draw.addView(widthRow, spaced(4))

        draw.addView(createText("Background", 12f, mutedColor, true), spaced(12))
        draw.addView(
            PaletteBar(this, backgroundColours, 0) {
                drawView.backgroundColour = backgroundColours[it]
            },
            spaced(2)
        )

        draw.addView(
            twoButtons(
                createButton("Undo", blue, blueSoft) { drawView.undo() },
                createButton("Clear drawing", peach, peachSoft) { drawView.clearAll() }
            ),
            spaced(12)
        )

        // ---- quote ----
        val quote = createCard(content, "QUOTE", lavender, lavenderSoft, true)
        scribbleSections.add(outerOf(quote))

        quoteInput = createInput("").apply {
            setSingleLine(false)
            inputType = InputType.TYPE_CLASS_TEXT or
                    InputType.TYPE_TEXT_FLAG_MULTI_LINE or
                    InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
            minLines = 3
            maxLines = 6
            gravity = Gravity.TOP
            hint = "Type your quote (up to 280 letters)"
            filters = arrayOf(InputFilter.LengthFilter(280))
        }

        authorInput = createInput("").apply {
            hint = "Author (optional)"
            filters = arrayOf(InputFilter.LengthFilter(60))
        }

        val refresh = object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, st: Int, c: Int, a: Int) {}
            override fun onTextChanged(s: CharSequence?, st: Int, b: Int, c: Int) {}
            override fun afterTextChanged(s: Editable?) { updateQuotePreview() }
        }

        quoteInput.addTextChangedListener(refresh)
        authorInput.addTextChangedListener(refresh)

        quote.addView(quoteInput, spaced(4))
        quote.addView(authorInput, spaced(8))

        quote.addView(createText("Text colour", 12f, mutedColor, true), spaced(12))
        quote.addView(
            PaletteBar(this, penColours, 0) {
                quoteFg = penColours[it]
                updateQuotePreview()
            },
            spaced(2)
        )

        quote.addView(createText("Background", 12f, mutedColor, true), spaced(10))
        quote.addView(
            PaletteBar(this, backgroundColours, 0) {
                quoteBg = backgroundColours[it]
                updateQuotePreview()
            },
            spaced(2)
        )

        quoteSizeButton = createButton("Size: Auto", blue, blueSoft) {
            val choices = listOf("auto", "small", "medium", "large")
            quoteSize = choices[(choices.indexOf(quoteSize) + 1) % choices.size]
            updateQuotePreview()
        }

        quoteBoldButton = createButton("Bold: ON", blue, blueSoft) {
            quoteBold = !quoteBold
            updateQuotePreview()
        }

        quote.addView(twoButtons(quoteSizeButton, quoteBoldButton), spaced(12))

        quote.addView(createText("Preview (the Pi fits the text to its screen)", 12f, mutedColor, true), spaced(12))

        quotePreview = TextView(this).apply {
            gravity = Gravity.CENTER
            setPadding(dp(18), dp(24), dp(18), dp(24))
            minHeight = dp(150)
        }

        quote.addView(quotePreview, spaced(6))

        // ---- pixel art ----
        val pixels = createCard(content, "PIXEL ART", mint, mintSoft, true)
        scribbleSections.add(outerOf(pixels))

        pixelView = PixelView(this)

        pixels.addView(
            pixelView,
            LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            )
        )

        pixels.addView(createText("Colour (the first one is the background)", 12f, mutedColor, true), spaced(12))
        pixels.addView(
            PaletteBar(this, pixelColours, 1) { pixelView.selectedColour = it },
            spaced(2)
        )

        gridSizeButton = createButton("Grid: 16 x 16", blue, blueSoft) {
            gridChoice = (gridChoice + 1) % gridSizes.size
            val size = gridSizes[gridChoice]
            pixelView.resizeGrid(size.first, size.second)
            gridSizeButton.text = "Grid: ${size.first} x ${size.second}"
        }

        gridLinesButton = createButton("Grid lines: ON", blue, blueSoft) {
            gridLines = !gridLines
            pixelView.showLines = gridLines
            pixelView.invalidate()
            gridLinesButton.text = if (gridLines) "Grid lines: ON" else "Grid lines: OFF"
        }

        pixels.addView(twoButtons(gridSizeButton, gridLinesButton), spaced(12))

        pixels.addView(
            twoButtons(
                createButton("Fill with colour", lavender, lavenderSoft) {
                    pixelView.fillAll(pixelView.selectedColour)
                },
                createButton("Clear", peach, peachSoft) { pixelView.fillAll(0) }
            ),
            spaced(10)
        )

        pixels.addView(
            createText("Changing the grid size starts a new picture.", 12f, mutedColor),
            spaced(8)
        )

        // ---- send ----
        val send = createCard(content, "SHOW ON DESKOS", pink, pinkSoft, true)

        send.addView(
            createText(
                "The Scribble tab on the Pi shows only what you send from here.",
                13f, mutedColor
            )
        )

        send.addView(
            twoButtons(
                createButton("Show on DeskOS", pink, pinkSoft) { sendScribble() },
                createButton("Clear DeskOS", peach, peachSoft) { clearScribble() }
            ),
            spaced(12)
        )

        scribbleStatus = createText("", 13f, mutedColor).apply {
            setPadding(0, dp(10), 0, 0)
        }
        send.addView(scribbleStatus)

        updateQuotePreview()
        showScribbleMode(prefs.getInt("scribble_mode", 0).coerceIn(0, 2))

        applyCardOrder(content, "scribble")

        return content
    }

    private fun showScribbleMode(mode: Int) {

        scribbleMode = mode
        prefs.edit().putInt("scribble_mode", mode).apply()

        for ((index, section) in scribbleSections.withIndex()) {
            section.visibility = if (index == mode) View.VISIBLE else View.GONE

            if (index == mode) {
                (section.tag as? Fold)?.let { setFold(it, true, false) }
            }
        }

        for ((index, button) in scribbleModeButtons.withIndex()) {
            val active = index == mode

            button.setTextColor(if (active) pink else textColor)
            button.background = RippleDrawable(
                ColorStateList.valueOf((pink and 0x00FFFFFF) or 0x33000000),
                rounded(if (active) pinkSoft else fieldColor, 24),
                null
            )
        }
    }

    private fun updateQuotePreview() {

        val text = quoteInput.text.toString().trim()
        val author = authorInput.text.toString().trim()

        quotePreview.setBackgroundColor(quoteBg)
        quotePreview.setTextColor(quoteFg)
        quotePreview.setTypeface(if (quoteBold) Typeface.DEFAULT_BOLD else Typeface.DEFAULT)

        quotePreview.textSize = when (quoteSize) {
            "small" -> 14f
            "medium" -> 19f
            "large" -> 26f
            else -> 20f
        }

        quotePreview.text =
            if (text.isEmpty()) "Your quote appears here"
            else if (author.isEmpty()) text
            else "$text\n\n— $author"

        quoteSizeButton.text = "Size: " + quoteSize.replaceFirstChar { it.uppercase() }
        quoteBoldButton.text = if (quoteBold) "Bold: ON" else "Bold: OFF"
    }

    private fun scribbleJson(): JSONObject? {

        return when (scribbleMode) {

            0 -> {
                val all = drawView.strokes

                if (all.isEmpty()) {
                    scribbleStatus.text = "Draw something first."
                    return null
                }

                if (all.size > 300) {
                    scribbleStatus.text = "Too many lines (the limit is 300). Press Undo or Clear."
                    return null
                }

                // keep the picture small: at most 400 points per line and about 5500 in all
                val total = all.sumOf { it.points.size }
                val thin = if (total > 5500) total / 5500 + 1 else 1
                val list = JSONArray()

                for (stroke in all) {

                    val count = stroke.points.size
                    val step = maxOf(thin, (count + 399) / 400)
                    val picked = mutableListOf<Int>()
                    var i = 0

                    while (i < count) {
                        picked.add(i)
                        i += step
                    }

                    if (picked.last() != count - 1) {
                        picked.add(count - 1)
                    }

                    val points = JSONArray()

                    for (index in picked) {
                        val p = stroke.points[index]
                        points.put(
                            JSONArray()
                                .put(Math.round(p[0] * 10000.0) / 10000.0)
                                .put(Math.round(p[1] * 10000.0) / 10000.0)
                        )
                    }

                    list.put(
                        JSONObject()
                            .put("c", hexColour(stroke.colour))
                            .put("w", stroke.width.toDouble())
                            .put("p", points)
                    )
                }

                JSONObject()
                    .put("type", "draw")
                    .put("bg", hexColour(drawView.backgroundColour))
                    .put("strokes", list)
            }

            1 -> {
                val text = quoteInput.text.toString().trim()

                if (text.isEmpty()) {
                    scribbleStatus.text = "Type a quote first."
                    return null
                }

                JSONObject()
                    .put("type", "quote")
                    .put("text", text)
                    .put("author", authorInput.text.toString().trim())
                    .put("fg", hexColour(quoteFg))
                    .put("bg", hexColour(quoteBg))
                    .put("size", quoteSize)
                    .put("bold", quoteBold)
            }

            else -> {
                val digits = "0123456789abcdefghijklmnopqrstuvwxyz"
                val grid = StringBuilder()

                for (cell in pixelView.cells) {
                    grid.append(digits[cell])
                }

                val palette = JSONArray()

                for (colour in pixelColours) {
                    palette.put(hexColour(colour))
                }

                JSONObject()
                    .put("type", "pixels")
                    .put("w", pixelView.cols)
                    .put("h", pixelView.rows)
                    .put("palette", palette)
                    .put("grid", grid.toString())
                    .put("lines", pixelView.showLines)
            }
        }
    }

    private fun sendScribble() {

        val data = scribbleJson() ?: return

        data.put("show", true)
        scribbleStatus.text = "Sending..."

        commandLane.execute {
            try {
                request("/deskos/scribble", data.toString().toByteArray(Charsets.UTF_8))
                runOnUiThread { scribbleStatus.text = "Sent. It is on the DeskOS Scribble tab." }

            } catch (e: Exception) {
                runOnUiThread { scribbleStatus.text = "Error: ${e.message}" }
            }
        }
    }

    private fun clearScribble() {

        scribbleStatus.text = "Sending..."

        commandLane.execute {
            try {
                request(
                    "/deskos/scribble",
                    JSONObject().put("type", "clear").put("show", false)
                        .toString().toByteArray(Charsets.UTF_8)
                )
                runOnUiThread { scribbleStatus.text = "DeskOS Scribble cleared." }

            } catch (e: Exception) {
                runOnUiThread { scribbleStatus.text = "Error: ${e.message}" }
            }
        }
    }

    // =========================================
    // TAB 5: GUIDE
    // =========================================

    private fun buildGuideTab(): LinearLayout {

        val content = pageContent()

        val joyGuide = if (isPro) "Joystick: each tap turns the camera 5 degrees. Hold a button to keep turning. Using it switches Follow off, so press Follow to track you again." else ""
        val servoGuide = if (isPro) "Camera twitches or turns far away for a moment: on the Pi run sudo systemctl enable --now pigpiod and restart DeskOS. The Control tab shows a warning when the servo signal is not steady." else ""

        createHeader(content, "Guide", "How to use $appName, the app and the games")

        val version = createCard(content, "YOUR VERSION", blue, blueSoft, false, "guide")

        version.addView(createText("You are using $appName.", 16f, textColor, true))

        version.addView(
            createText(
                if (isPro) "DeskOS Pro is for the version with the servo gimbal: it has the joystick and camera following control."
                else "DeskOS is for the version without servos: the joystick is not shown.",
                13f, mutedColor
            ),
            spaced(6)
        )

        editionNote = createText("Open the DeskOS tab to check it matches your Pi.", 12f, peach, true)
        version.addView(editionNote, spaced(8))

        version.addView(
            createButton("Change version", blue, blueSoft) {
                prefs.edit().remove("edition").putInt("tab", 0).apply()
                recreate()
            },
            spaced(12)
        )

        guideCard(
            content, "GETTING STARTED", peach, peachSoft,
            """
            1. Put your phone and the Raspberry Pi on the same Wi-Fi.

            2. On the Main tab, type the Pi IP address (DeskOS shows it after Wi-Fi setup) and press Save.

            3. Open notification settings and turn on access for this app.

            4. Play a song in any music app (Spotify, YouTube Music, Apple Music and others). It appears on the Pi Music tab.

            5. If the Pi says Cannot reach, check the IP address and that DeskOS is running.
            """
        )

        val layoutCard = guideCard(
            content, "OPEN, CLOSE AND MOVE CARDS", mint, mintSoft,
            """
            Every card on every tab has a title bar. Tap it to open the card, tap it again to close it. In this Guide, opening one card closes the other.

            To move a card, touch and hold its title bar until the phone vibrates, then drag it up or down and let go. For example, put Screensaver above Photos from DeskOS, or Show or hide tabs below Tab order. The page scrolls by itself when you drag near the top or bottom edge. Each tab remembers its own order, and which cards are open.

            Reset puts every card back where it started and closes them again.
            """
        )

        layoutCard.addView(createButton("Reset card order and folding", peach, peachSoft) {
            val edit = prefs.edit()

            for (name in prefs.all.keys) {
                if (name.startsWith("layout_") || name.startsWith("fold_")) edit.remove(name)
            }

            edit.putInt("tab", 4).apply()
            recreate()
        }, spaced(12))

        guideCard(
            content, "MAIN TAB", pink, pinkSoft,
            """
            Now playing: shows what your phone is playing and sends it to the Pi.

            Reminders: write a message and the minutes, then Send. It rings on the Pi and appears in Notifications.

            Photos: in the DeskOS Gallery press Send to phone. Photos are saved in Pictures/DeskOS. Clear photo history resets the received count (the pictures stay).

            Screensaver: tap Screensaver to open it. Add up to 15 pictures or GIFs, hold and drag to reorder. Tap the Pi screen to close the screensaver.
            """
        )

        guideCard(
            content, "DESKOS TAB", lavender, lavenderSoft,
            """
            Watch face: type a number from 1 to 130 (for example 95), or press the arrows. Faces 1-70 are the original styles; 71-130 are new clock art, weather and air-quality faces that use live weather for the Pi's location. The face appears on the Pi Home tab straight away.

            Look: pick one of 14 colour themes for the Pi screen (Orange, Cyan Black, Red Black, White Black, Black White, Ocean, Forest, Violet, Gold, Sakura, Mint, Sunset, Sky). Tapping the clock on the Pi also goes to the next theme.

            Eye colour: choose the Emo eye colour on its own (red, white, cyan, orange, green, purple, pink, yellow, blue) or match the theme.

            Tab order: tap Tab order to open it. Touch and hold a tab, drag it up or down, then press Apply. The top tab is where DeskOS starts, and the arrows on the Pi screen follow your order.

            Show or hide tabs: tap it, switch off the tabs you do not want on the Pi, then Apply. They are only hidden, never deleted. Home always stays.

            Glass Music: a second music tab with the cover colours as background, soft lyrics and a Lyrics / Controls switch. The plain Music tab is still there.

            Screen: turn the Pi screen upside down or back to normal. The touch turns with it.

            Open a tab: tap Open a tab on DeskOS, then a name, and the Pi jumps to that tab.

            App colours: tap the Dark / Light chip at the top of any page. The app uses the same orange colours as DeskOS.
            """
        )

        guideCard(
            content, "CONTROL TAB", pink, pinkSoft,
            """
            Live camera: a small live picture from the Pi camera (about one picture a second).

            Camera, Follow, Mirror, Invert: turn the camera on or off, turn automatic following on or off, flip the picture left to right (Mirror) or upside down (Invert). Take photo saves a picture on the Pi.

            $joyGuide

            Learn my hand colour: for the games. Hold your open palm in the middle of the picture and press it.
            """
        )

        guideCard(
            content, "SCRIBBLE TAB", lavender, lavenderSoft,
            """
            The Scribble tab on the Pi only shows what you send from this app.

            Draw: pick a colour, a pen size and a background, then draw with your finger. Undo removes the last line.

            Quote: type a quote (and an author if you like), choose the text and background colours and the size, and check the preview.

            Pixel art: choose a grid size, pick a colour and tap or drag on the squares to paint. Grid lines is for the picture on the Pi too.

            Press Show on DeskOS to send it. The Pi opens its Scribble tab. Clear DeskOS empties it. The last scribble is kept when the Pi restarts.
            """
        )

        guideCard(
            content, "STOCKS, SPORTS AND SOCIAL TABS", blue, blueSoft,
            """
            These three tabs read free data from the internet, only while you have the tab open.

            Stocks: gold per 10 grams in rupees for India (the world gold price and the dollar rate, plus import duty and 3% GST, shown for 24K and 22K), plus a watchlist you can change in the DeskOS tab. A jeweller can still charge more for making charges and local rates. Tap the screen to refresh.

            Sports: Cricket shows live and recent matches. F1 Next shows the next Grand Prix, a countdown, the session times in your time zone and the last winner. F1 Table shows who leads the championship and the full finishing order of the last race. Live positions during a race are not free (the free service only has past races), so there is no lap-by-lap view.

            Social: YouTube subscribers need a free API key: in Google Cloud Console create a project, turn on YouTube Data API v3, then create an API key. Type the channel (like @mychannel) and the key in the DeskOS tab. Instagram follower counts are not offered officially, so that tile may say it was blocked.

            These services are free but not guaranteed. If one changes or blocks DeskOS, the tab shows a message instead of old numbers.
            """
        )

        guideCard(
            content, "VOICE HELP (HELLO EMO)", mint, mintSoft,
            """
            Set up once, on the Pi (in a terminal, in the folder with the DeskOS files):
            1. ./deskos_voice_setup.sh install
            2. ./deskos_voice_setup.sh pair   (put the speaker in pairing mode first)
            3. ./deskos_voice_setup.sh test   (it speaks, then listens for Hello Emo)
            Then switch Voice assistant on in the DeskOS tab of this app.

            To talk: say Hello Emo, wait for the beep, then speak. Or tap the small mic button at the top left of the Emo page, or press Talk now in the app.

            Things you can say:
            - Go home / music tab / games / stocks / sports / next tab
            - What is the weather? / tomorrow's weather / is the air clean?
            - Gold rate / Sensex / cricket score / next F1 race / who is leading F1 / who won the last race
            - How many subscribers? / Instagram followers
            - What time is it? / what is the date?
            - How are you? / Ask me how I am doing
            - Change the theme / new watch face
            - Tell me a joke / stop listening

            The speaker's microphone only works in its phone-call mode, so the sound is thinner while voice is on. If the status says the microphone did not start, your speaker may not support it: use a small USB microphone instead.

            If Hello Emo is not noticed: run ./deskos_voice_setup.sh hear, say it a few times, and see what words appear. Add those words to voice_names in ~/.config/deskos/settings.json.
            """
        )

        guideCard(
            content, "GAMES TAB (ON THE PI)", mint, mintSoft,
            """
            Open the Games tab on the Pi and tap a game. Games use the camera, so DeskOS turns it on and stops following you while you play.

            ROCK PAPER SCISSORS
            Emo counts Rock, Paper, Scissors, Shoot. Show your sign on Shoot:
            - fist = rock
            - open hand = paper
            - two fingers in a V = scissors
            If you win, Emo cries. If Emo wins, Emo is happy or excited. A draw makes Emo surprised. Hold a fist for one second or tap START for the next round. No camera? Tap the rock, paper or scissors button.

            DODGE THE BULLET
            Make a finger gun: point your index finger (thumb up or tucked) at the camera and Emo gets scared and shakes. Keep the gun steady for a moment and Emo is shot at. A small bullet flies to Emo. Sometimes Emo dodges, sometimes it gets hit and goes dizzy. The FIRE button works too.

            TIC TAC TOE
            Touch the board. You are X and Emo is O. Emo wins sometimes, but not always.
            """
        )

        guideCard(
            content, "GOOD HAND DETECTION", blue, blueSoft,
            """
            - Use bright, even light and a plain background.
            - Hold your hand 30 to 60 cm from the camera, below your face.
            - A pink box on the small camera picture shows the hand Emo sees.
            - Keep your arm coming from the bottom of the picture, and your face out of the hand's way.
            - If signs are still missed, use Learn my hand colour on the Control tab.
            - The hand sign is judged by skin colour, so very dark or very bright light, or a wooden wall, can confuse it.
            - Hand detection has not been tested on every setup. If it struggles, use the touch buttons on screen.
            """
        )

        guideCard(
            content, "PROBLEMS", peach, peachSoft,
            """
            Nothing changes on the Pi: check the IP address on the Main tab and that both devices are on the same Wi-Fi.

            Face or tab order does not change: press Reload from DeskOS and try again.

            $servoGuide
            Control tab says Cannot reach DeskOS: check the IP address on the Main tab.

            No music on the Pi: turn on notification access and play a song again. Any music app that shows a player in the phone's notification shade works, including Apple Music.
            """
        )

        applyCardOrder(content, "guide")

        return content
    }

    private fun guideCard(
        content: LinearLayout,
        title: String,
        color: Int,
        soft: Int,
        body: String
    ): LinearLayout {
        // only one guide card is open at a time
        val card = createCard(content, title, color, soft, false, "guide")

        card.addView(createText(body.trimIndent().trim(), 14f, textColor).apply {
            setPadding(0, dp(2), 0, 0)
            setLineSpacing(0f, 1.1f)
        })

        return card
    }

    private fun styleSystemBars() {
        window.statusBarColor = bgTop
        window.navigationBarColor = bgBottom

        // dark status bar icons in light mode, light icons in dark mode
        if (Build.VERSION.SDK_INT >= 30) {
            val mask = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS or
                    WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS

            window.insetsController?.setSystemBarsAppearance(
                if (dark) 0 else mask,
                mask
            )
        } else {
            window.decorView.systemUiVisibility =
                if (dark) 0 else View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR
        }
    }

    // =========================================
    // STYLE HELPERS
    // =========================================

    private fun dp(value: Int): Int =
        (value * resources.displayMetrics.density).toInt()

    private fun rounded(color: Int, radius: Int): GradientDrawable {
        return GradientDrawable().apply {
            setColor(color)
            cornerRadius = dp(radius).toFloat()
        }
    }

    private fun spaced(top: Int): LinearLayout.LayoutParams {
        return LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT,
            LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { topMargin = dp(top) }
    }

    private fun createText(
        value: String,
        size: Float,
        color: Int,
        bold: Boolean = false
    ): TextView {
        return TextView(this).apply {
            text = value
            textSize = size
            setTextColor(color)
            if (bold) setTypeface(Typeface.DEFAULT_BOLD)
        }
    }

    // One open-or-closed card. Tapping the title bar folds it; touching and
    // holding the title bar lets you drag the whole card to a new place.
    private class Fold(
        val key: String,
        val outer: LinearLayout,
        val body: LinearLayout,
        val arrow: TextView,
        val group: String?
    )

    private val foldGroups = mutableMapOf<String, MutableList<Fold>>()

    private fun outerOf(body: View): LinearLayout = body.parent as LinearLayout

    private fun setFold(fold: Fold, open: Boolean, animate: Boolean = true) {

        if (animate) {
            (fold.outer.parent as? ViewGroup)?.let {
                TransitionManager.beginDelayedTransition(
                    it, AutoTransition().apply { duration = 180 }
                )
            }
        }

        fold.body.visibility = if (open) View.VISIBLE else View.GONE
        fold.arrow.text = if (open) "▲" else "▼"

        if (fold.group == null) {
            prefs.edit().putBoolean("fold_" + fold.key, open).apply()
        } else if (open) {
            for (other in foldGroups[fold.group].orEmpty()) {
                if (other !== fold && other.body.visibility == View.VISIBLE) {
                    other.body.visibility = View.GONE
                    other.arrow.text = "▼"
                }
            }
        }
    }

    // Returns the inside of the card: put the card's content there.
    private fun createCard(
        parent: LinearLayout,
        title: String,
        color: Int,
        soft: Int,
        open: Boolean = false,
        group: String? = null
    ): LinearLayout {

        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(18), dp(8), dp(18), dp(8))
            background = rounded(cardColor, 24)
        }

        val head = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            minimumHeight = dp(48)
        }

        val label = createText(title, 11f, color, true).apply {
            letterSpacing = 0.08f
            setPadding(dp(12), dp(5), dp(12), dp(5))
            background = rounded(soft, 14)
        }

        val arrow = createText("▼", 12f, mutedColor, true).apply {
            setPadding(dp(14), dp(10), dp(4), dp(10))
        }

        head.addView(
            label,
            LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            )
        )
        head.addView(View(this), LinearLayout.LayoutParams(0, 1, 1f))
        head.addView(arrow)

        card.addView(
            head,
            LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            )
        )

        val body = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(0, dp(2), 0, dp(10))
        }

        card.addView(
            body,
            LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            )
        )

        val fold = Fold(title, card, body, arrow, group)
        card.tag = fold

        if (group != null) {
            foldGroups.getOrPut(group) { mutableListOf() }.add(fold)
        }

        val startOpen =
            if (group == null) prefs.getBoolean("fold_$title", open) else open

        body.visibility = if (startOpen) View.VISIBLE else View.GONE
        arrow.text = if (startOpen) "▲" else "▼"

        makeCardDraggable(head, card) {
            setFold(fold, body.visibility != View.VISIBLE)
        }

        parent.addView(card, spaced(14))

        return body
    }

    // Puts the cards of a tab back in the order the person chose last time.
    private fun applyCardOrder(content: LinearLayout, tab: String) {

        content.tag = tab

        val saved = prefs.getString("layout_$tab", null) ?: return

        val keys = try {
            JSONArray(saved)
        } catch (e: Exception) {
            return
        }

        val cards = (0 until content.childCount)
            .map { content.getChildAt(it) }
            .filter { it.tag is Fold }

        if (cards.isEmpty()) return

        val byKey = cards.associateBy { (it.tag as Fold).key }
        val ordered = mutableListOf<View>()

        for (i in 0 until keys.length()) {
            val card = byKey[keys.optString(i)]
            if (card != null && card !in ordered) ordered.add(card)
        }

        for (card in cards) {
            if (card !in ordered) ordered.add(card)
        }

        val first = content.indexOfChild(cards[0])

        for (card in cards) content.removeView(card)

        for ((i, card) in ordered.withIndex()) {
            content.addView(card, first + i, card.layoutParams)
        }
    }

    private fun saveCardOrder(content: LinearLayout) {

        val tab = content.tag as? String ?: return
        val keys = JSONArray()

        for (i in 0 until content.childCount) {
            val fold = content.getChildAt(i).tag as? Fold
            if (fold != null) keys.put(fold.key)
        }

        prefs.edit().putString("layout_$tab", keys.toString()).apply()
    }

    // Tap = open or close. Touch and hold, then drag = move the card.
    private fun makeCardDraggable(handle: View, card: View, onTap: () -> Unit) {

        var downY = 0f
        var lastY = 0f
        var dragging = false
        var moved = false
        var fromPos = 0
        var toPos = 0
        var startScroll = 0
        var scroller: ScrollView? = null
        val slop = ViewConfiguration.get(this).scaledTouchSlop

        // the cards that are showing, from top to bottom
        fun shown(): List<View> {
            val box = card.parent as? LinearLayout ?: return emptyList()

            return (0 until box.childCount)
                .map { box.getChildAt(it) }
                .filter { it.tag is Fold && it.visibility != View.GONE }
        }

        fun follow() {
            val list = shown()
            if (list.isEmpty()) return

            val scrolled = (scroller?.scrollY ?: 0) - startScroll
            val shift = lastY - downY + scrolled

            card.translationY = shift

            val centre = card.top + card.height / 2f + shift
            var above = 0

            for ((i, other) in list.withIndex()) {
                if (i != fromPos && other.top + other.height / 2f < centre) above++
            }

            toPos = above

            val gap = (card.layoutParams as? ViewGroup.MarginLayoutParams)?.topMargin ?: 0
            val step = (card.height + gap).toFloat()

            for ((i, other) in list.withIndex()) {
                if (i == fromPos) continue

                val offset = when {
                    fromPos < toPos && i in (fromPos + 1)..toPos -> -step
                    fromPos > toPos && i in toPos until fromPos -> step
                    else -> 0f
                }

                if (other.translationY != offset) {
                    other.animate().translationY(offset).setDuration(120).start()
                }
            }
        }

        val autoScroll = object : Runnable {
            override fun run() {
                if (!dragging) return

                val view = scroller
                if (view != null) {
                    val where = IntArray(2)
                    view.getLocationOnScreen(where)

                    val edge = dp(90)
                    val speed = dp(10)

                    val change = when {
                        lastY < where[1] + edge -> -speed
                        lastY > where[1] + view.height - edge -> speed
                        else -> 0
                    }

                    if (change != 0) {
                        view.scrollBy(0, change)
                        follow()
                    }
                }

                handler.postDelayed(this, 16)
            }
        }

        val begin = Runnable {
            dragging = true
            fromPos = shown().indexOf(card)
            toPos = fromPos
            startScroll = scroller?.scrollY ?: 0

            card.parent?.requestDisallowInterceptTouchEvent(true)
            card.performHapticFeedback(HapticFeedbackConstants.LONG_PRESS)
            card.elevation = dp(12).toFloat()
            card.alpha = 0.92f

            handler.post(autoScroll)
        }

        fun settle() {
            for (other in shown()) {
                other.animate().cancel()
                other.translationY = 0f
            }

            card.translationY = 0f
            card.alpha = 1f
            card.elevation = 0f
        }

        handle.setOnTouchListener { _, event ->
            when (event.actionMasked) {

                MotionEvent.ACTION_DOWN -> {
                    downY = event.rawY
                    lastY = downY
                    dragging = false
                    moved = false

                    var up = card.parent
                    while (up != null && up !is ScrollView) up = up.parent
                    scroller = up as? ScrollView

                    handler.postDelayed(begin, 380)
                    true
                }

                MotionEvent.ACTION_MOVE -> {
                    lastY = event.rawY

                    if (!dragging) {
                        if (abs(event.rawY - downY) > slop) {
                            moved = true
                            handler.removeCallbacks(begin)
                        }
                    } else {
                        follow()
                    }
                    true
                }

                MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                    handler.removeCallbacks(begin)
                    handler.removeCallbacks(autoScroll)

                    val wasDragging = dragging
                    dragging = false

                    if (wasDragging) {
                        val box = card.parent as? LinearLayout
                        val list = shown()
                        val drop = event.actionMasked == MotionEvent.ACTION_UP &&
                                box != null && toPos != fromPos && toPos in list.indices

                        val reference = if (drop) list[toPos] else null

                        settle()

                        if (drop && box != null && reference != null) {
                            val params = card.layoutParams

                            box.removeView(card)

                            val at = box.indexOfChild(reference)
                            box.addView(card, if (toPos > fromPos) at + 1 else at, params)

                            saveCardOrder(box)
                        }
                    } else if (event.actionMasked == MotionEvent.ACTION_UP && !moved) {
                        onTap()
                    }
                    true
                }

                else -> true
            }
        }
    }

    private fun createButton(
        label: String,
        color: Int,
        soft: Int,
        action: () -> Unit
    ): Button {
        return Button(this).apply {
            text = label
            textSize = 14f
            isAllCaps = false
            setTextColor(color)
            setTypeface(Typeface.DEFAULT_BOLD)
            stateListAnimator = null
            minHeight = dp(48)
            setPadding(dp(16), dp(8), dp(16), dp(8))
            background = RippleDrawable(
                ColorStateList.valueOf((color and 0x00FFFFFF) or 0x33000000),
                rounded(soft, 24),
                null
            )
            setOnClickListener { action() }
        }
    }

    private fun createInput(value: String): EditText {
        return EditText(this).apply {
            setText(value)
            textSize = 16f
            setSingleLine(true)
            setTextColor(textColor)
            setHintTextColor(mutedColor)
            background = rounded(fieldColor, 16)
            setPadding(dp(16), dp(12), dp(16), dp(12))
        }
    }


    // =========================================
    // SCREENSAVER
    // =========================================

    private fun createScreensaverSection(content: LinearLayout) {

        val saverCard = createCard(content, "SCREENSAVER (MAX 15)", lavender, lavenderSoft)

        // the whole card folds, so everything stays tidy until you open it
        saverBody = saverCard

        val saver = saverBody

        saverStatusText = createText("Not loaded yet", 13f, mutedColor)
        saver.addView(saverStatusText)

        saver.addView(createButton("＋ Add pictures or GIFs", lavender, lavenderSoft) {
            pickImages()
        }, spaced(12))

        saver.addView(
            createText("Touch and hold a picture, then drag it to change the order.", 12f, mutedColor),
            spaced(10)
        )

        saverList = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
        }
        saver.addView(saverList, spaced(4))

        val checked = arrayOf(intArrayOf(android.R.attr.state_checked), intArrayOf())

        saverSwitch = Switch(this).apply {
            text = "Start automatically when idle"
            textSize = 15f
            setTextColor(textColor)
            isChecked = true
            thumbTintList = ColorStateList(checked, intArrayOf(lavender, mutedColor))
            trackTintList = ColorStateList(checked, intArrayOf(lavender, mutedColor))
        }
        saver.addView(saverSwitch, spaced(14))

        saver.addView(createText("Start after (seconds, 10 to 3600)", 12f, mutedColor), spaced(14))
        timeoutInput = createNumberInput("60")
        saver.addView(timeoutInput, spaced(6))

        saver.addView(createText("Seconds per picture (3 to 600)", 12f, mutedColor), spaced(12))
        intervalInput = createNumberInput("10")
        saver.addView(intervalInput, spaced(6))

        saver.addView(createButton("Save settings", mint, mintSoft) {
            val settings = JSONObject()
                .put("enabled", saverSwitch.isChecked)
                .put("timeout", timeoutInput.text.toString().toIntOrNull() ?: 60)
                .put("interval", intervalInput.text.toString().toIntOrNull() ?: 10)

            sendCommand("/screensaver/settings", settings, "Settings saved")
        }, spaced(14))

        saver.addView(createButton("▶ Show screensaver now", pink, pinkSoft) {
            sendCommand("/screensaver/show", JSONObject(), "Screensaver started")
        }, spaced(8))

        saver.addView(createButton("Reload list from Pi", blue, blueSoft) {
            loadScreensaver()
        }, spaced(8))

        saver.addView(createButton("Remove all", peach, peachSoft) {
            sendCommand("/screensaver/clear", JSONObject(), "All removed")
        }, spaced(8))
    }

    private fun createReminderSection(content: LinearLayout) {

        val card = createCard(content, "REMINDER FOR DESKOS", peach, peachSoft)

        reminderText = createInput("").apply {
            hint = "What should I remind you about?"
        }
        card.addView(reminderText, spaced(10))

        card.addView(createText("Remind me in (minutes)", 12f, mutedColor), spaced(12))
        reminderMinutes = createNumberInput("10")
        card.addView(reminderMinutes, spaced(6))

        card.addView(createButton("Pick a clock time", blue, blueSoft) {
            val now = Calendar.getInstance()

            TimePickerDialog(this, { _, hour, minute ->
                val target = Calendar.getInstance().apply {
                    set(Calendar.HOUR_OF_DAY, hour)
                    set(Calendar.MINUTE, minute)
                    set(Calendar.SECOND, 0)
                    if (timeInMillis <= System.currentTimeMillis()) {
                        add(Calendar.DAY_OF_YEAR, 1)
                    }
                }

                val minutes =
                    ((target.timeInMillis - System.currentTimeMillis()) / 60000L + 1)

                reminderMinutes.setText(minutes.toString())
                reminderStatus.text = "Set for %02d:%02d".format(hour, minute)

            }, now.get(Calendar.HOUR_OF_DAY), now.get(Calendar.MINUTE), true).show()
        }, spaced(10))

        card.addView(createButton("Send reminder to DeskOS", peach, peachSoft) {
            sendReminder()
        }, spaced(8))

        reminderStatus = createText("", 13f, mutedColor).apply {
            setPadding(0, dp(10), 0, 0)
        }
        card.addView(reminderStatus)
    }

    private fun sendReminder() {

        val text = reminderText.text.toString().trim()
            .ifEmpty { "Reminder" }

        val minutes = (reminderMinutes.text.toString().toIntOrNull() ?: 10)
            .coerceIn(1, 43200)

        reminderStatus.text = "Sending..."

        network.execute {
            try {
                val json = JSONObject()
                    .put("text", text)
                    .put("after", minutes * 60)

                request("/reminder", json.toString().toByteArray(Charsets.UTF_8))

                runOnUiThread {
                    reminderStatus.text = "Reminder sent: in $minutes min"
                    reminderText.setText("")
                }

            } catch (e: Exception) {
                runOnUiThread {
                    reminderStatus.text = "Error: ${e.message}"
                }
            }
        }
    }

    private fun createNumberInput(value: String): EditText {
        return createInput(value).apply {
            inputType = InputType.TYPE_CLASS_NUMBER
        }
    }


    private fun pickImages() {
        val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE)
            type = "image/*"
            putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true)
        }

        startActivityForResult(intent, pickImagesRequest)
    }

    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)

        if (requestCode != pickImagesRequest || resultCode != RESULT_OK || data == null) {
            return
        }

        val uris = mutableListOf<Uri>()
        val clip = data.clipData

        if (clip != null) {
            for (index in 0 until clip.itemCount) {
                uris.add(clip.getItemAt(index).uri)
            }
        } else {
            data.data?.let { uris.add(it) }
        }

        uploadImages(uris)
    }

    private fun uploadImages(uris: List<Uri>) {

        saverStatusText.text = "Uploading..."

        network.execute {

            var added = 0
            var problem = ""

            for ((index, uri) in uris.withIndex()) {

                showSaverStatus("Uploading ${index + 1} of ${uris.size}...")

                try {
                    val name = fileName(uri)

                    val bytes =
                        if (contentResolver.getType(uri) == "image/gif") readGif(uri)
                        else readPicture(uri)

                    request(
                        "/screensaver/upload",
                        bytes,
                        "application/octet-stream",
                        name
                    )

                    added++

                } catch (e: Exception) {
                    problem = e.message ?: e.javaClass.simpleName
                }
            }

            val message =
                if (problem.isEmpty()) "Added $added"
                else "Added $added of ${uris.size}. Problem: $problem"

            fetchList(message)
        }
    }

    // GIFs are sent unchanged so that they stay animated
    private fun readGif(uri: Uri): ByteArray {

        val input = contentResolver.openInputStream(uri)
            ?: throw Exception("Cannot open file")

        input.use {
            val output = ByteArrayOutputStream()
            val buffer = ByteArray(64 * 1024)

            while (true) {
                val count = it.read(buffer)
                if (count < 0) break

                output.write(buffer, 0, count)

                if (output.size() > maxFileBytes) {
                    throw Exception("GIF is over 10 MB")
                }
            }

            return output.toByteArray()
        }
    }

    // Photos are shrunk first: the Pi screen is only 480 x 320
    private fun readPicture(uri: Uri): ByteArray {

        val longest = 960

        val bitmap: Bitmap =
            if (Build.VERSION.SDK_INT >= 28) {

                val source = ImageDecoder.createSource(contentResolver, uri)

                ImageDecoder.decodeBitmap(source) { decoder, info, _ ->
                    decoder.allocator = ImageDecoder.ALLOCATOR_SOFTWARE

                    val width = info.size.width
                    val height = info.size.height
                    val scale = longest.toFloat() / maxOf(width, height)

                    if (scale < 1f) {
                        decoder.setTargetSize(
                            maxOf(1, (width * scale).toInt()),
                            maxOf(1, (height * scale).toInt())
                        )
                    }
                }

            } else {

                val bounds = BitmapFactory.Options().apply {
                    inJustDecodeBounds = true
                }

                contentResolver.openInputStream(uri)?.use {
                    BitmapFactory.decodeStream(it, null, bounds)
                }

                var sample = 1

                while (maxOf(bounds.outWidth, bounds.outHeight) / sample > longest) {
                    sample *= 2
                }

                val options = BitmapFactory.Options().apply {
                    inSampleSize = sample
                }

                contentResolver.openInputStream(uri)?.use {
                    BitmapFactory.decodeStream(it, null, options)
                } ?: throw Exception("Cannot read picture")
            }

        val output = ByteArrayOutputStream()
        bitmap.compress(Bitmap.CompressFormat.JPEG, 85, output)

        return output.toByteArray()
    }

    private fun fileName(uri: Uri): String {

        contentResolver.query(
            uri,
            arrayOf(OpenableColumns.DISPLAY_NAME),
            null,
            null,
            null
        )?.use { cursor ->
            if (cursor.moveToFirst()) {
                return cursor.getString(0) ?: "Picture"
            }
        }

        return "Picture"
    }

    // Must be called on the network thread
    private fun request(
        path: String,
        body: ByteArray?,
        contentType: String = "application/json",
        name: String? = null
    ): String = String(requestBytes(path, body, contentType, name), Charsets.UTF_8)

    private fun requestBytes(
        path: String,
        body: ByteArray?,
        contentType: String = "application/json",
        name: String? = null
    ): ByteArray {

        val ip = prefs.getString("pi_ip", "192.168.1.13")
        val connection = URL("http://$ip:8765$path").openConnection() as HttpURLConnection

        try {
            connection.connectTimeout = 5000
            connection.readTimeout = 20000
            connection.setRequestProperty("X-DeskOS-Token", token)

            if (name != null) {
                connection.setRequestProperty(
                    "X-File-Name",
                    Uri.encode(name.take(80))
                )
            }

            if (body != null) {
                connection.requestMethod = "POST"
                connection.doOutput = true
                connection.setRequestProperty("Content-Type", contentType)
                connection.setFixedLengthStreamingMode(body.size)
                connection.outputStream.use { it.write(body) }
            }

            val code = connection.responseCode

            val stream =
                if (code in 200..299) connection.inputStream
                else connection.errorStream

            val bytes = stream?.use { it.readBytes() } ?: ByteArray(0)

            if (code !in 200..299) {
                val message = try {
                    JSONObject(String(bytes, Charsets.UTF_8)).optString("message", "HTTP $code")
                } catch (e: Exception) {
                    "HTTP $code"
                }

                throw Exception(message)
            }

            return bytes

        } finally {
            connection.disconnect()
        }
    }

    private fun sendCommand(path: String, data: JSONObject, success: String) {

        saverStatusText.text = "Sending..."

        network.execute {
            try {
                request(path, data.toString().toByteArray(Charsets.UTF_8))
                fetchList(success)

            } catch (e: Exception) {
                showSaverStatus("Error: ${e.message}")
            }
        }
    }

    private fun loadScreensaver() {
        network.execute { fetchList("List loaded") }
    }

    // Must be called on the network thread
    private fun fetchList(message: String) {
        try {
            val info = JSONObject(request("/screensaver", null))
            runOnUiThread { showList(info, message) }

        } catch (e: Exception) {
            showSaverStatus("$message. Cannot reach Pi: ${e.message}")
        }
    }

    private fun showSaverStatus(message: String) {
        runOnUiThread { saverStatusText.text = message }
    }

    private fun showList(info: JSONObject, message: String) {

        val items = info.getJSONArray("items")

        saverStatusText.text =
            "$message (${items.length()} of ${info.optInt("limit", 15)} on Pi)"

        saverSwitch.isChecked = info.optBoolean("enabled", true)

        // do not overwrite a number while it is being typed
        if (!timeoutInput.hasFocus()) {
            timeoutInput.setText(info.optInt("timeout", 60).toString())
        }

        if (!intervalInput.hasFocus()) {
            intervalInput.setText(info.optInt("interval", 10).toString())
        }

        saverList.removeAllViews()

        val ids = mutableListOf<String>()

        for (index in 0 until items.length()) {
            ids.add(items.getJSONObject(index).getString("id"))
        }

        for (index in 0 until items.length()) {
            val item = items.getJSONObject(index)
            val id = item.getString("id")
            val name = item.optString("name", "Picture")

            val row = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                background = rounded(fieldColor, 18)
                setPadding(dp(14), dp(8), dp(8), dp(8))
            }

            makeDraggable(row, saverList) { from, to ->
                if (from in ids.indices && to in ids.indices) {
                    val moved = ids.removeAt(from)
                    ids.add(to, moved)

                    val list = JSONArray()
                    for (value in ids) list.put(value)

                    sendCommand(
                        "/screensaver/order",
                        JSONObject().put("ids", list),
                        "Order saved"
                    )
                }
            }

            val label = createText("=   ${index + 1}.  $name", 14f, textColor).apply {
                setSingleLine(true)
                ellipsize = android.text.TextUtils.TruncateAt.MIDDLE
            }

            row.addView(
                label,
                LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
            )

            row.addView(
                createButton("Remove", pink, pinkSoft) {
                    sendCommand(
                        "/screensaver/delete",
                        JSONObject().put("id", id),
                        "Removed"
                    )
                },
                LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply { marginStart = dp(8) }
            )

            saverList.addView(row, spaced(8))
        }
    }

    override fun onDestroy() {
        stopControlPolling()
        network.shutdown()
        commandLane.shutdown()
        super.onDestroy()
    }


    private fun requestLocalNetworkPermission() {

        if (Build.VERSION.SDK_INT >= 37) {

            val permission = "android.permission.ACCESS_LOCAL_NETWORK"

            if (checkSelfPermission(permission) !=
                PackageManager.PERMISSION_GRANTED) {

                requestPermissions(
                    arrayOf(permission),
                    1001
                )
            } else {
                connectionText.text =
                    "Local network permission: Granted"
            }

        } else {
            connectionText.text =
                "Local network permission not required on this Android version."
        }
    }

    override fun onRequestPermissionsResult(
        requestCode: Int,
        permissions: Array<out String>,
        grantResults: IntArray
    ) {
        super.onRequestPermissionsResult(
            requestCode,
            permissions,
            grantResults
        )

        if (requestCode == 1001) {

            if (grantResults.isNotEmpty() &&
                grantResults[0] == PackageManager.PERMISSION_GRANTED) {

                connectionText.text =
                    "Local network permission: Granted"

                loadScreensaver()

            } else {

                connectionText.text =
                    "Local network permission denied. DeskOS connection may fail."
            }
        }
    }

    private fun refreshStatus() {

        val ip = prefs.getString("pi_ip", "192.168.1.13")

        val detectedApp =
            prefs.getString("detected_app", "None")

        val title =
            prefs.getString("song_title", "No song detected")

        val artist =
            prefs.getString("song_artist", "Unknown artist")

        val sendStatus =
            prefs.getString("send_status", "Waiting for music...")

        // Check notification access
        val enabledListeners =
            Settings.Secure.getString(
                contentResolver,
                "enabled_notification_listeners"
            ) ?: ""

        val notificationEnabled =
            enabledListeners.contains(packageName)

        notificationText.text =
            if (notificationEnabled) "✓ Enabled" else "Not enabled"

        notificationText.setTextColor(if (notificationEnabled) mint else peach)
        notificationText.background =
            rounded(if (notificationEnabled) mintSoft else peachSoft, 18)

        val photoCount = prefs.getInt("photos_received", 0)
        photoText.text =
            if (photoCount == 0) "No photos received yet"
            else "$photoCount photo(s) received\nLast: ${prefs.getString("last_photo", "")}"

        // Update music information
        musicText.text = title
        artistText.text = artist
        sourceText.text = "Source: $detectedApp"


        // Update sending status
        statusText.text = sendStatus

        // Update IP and permission status
        val localNetworkGranted =
            if (Build.VERSION.SDK_INT >= 37) {
                checkSelfPermission(
                    "android.permission.ACCESS_LOCAL_NETWORK"
                ) == PackageManager.PERMISSION_GRANTED
            } else {
                true
            }

        connectionText.text = """
            Raspberry Pi: $ip
            Port: 8765
            Local network permission: ${
            if (localNetworkGranted) "Granted" else "Not granted"
        }
        """.trimIndent()
    }

    override fun onResume() {
        super.onResume()

        if (!ready) return

        handler.removeCallbacks(refreshRunnable)
        handler.post(refreshRunnable)

        if (currentTab == 2) {
            startControlPolling()
        }
    }

    override fun onPause() {
        super.onPause()

        if (!ready) return

        handler.removeCallbacks(refreshRunnable)
        stopControlPolling()
    }
}