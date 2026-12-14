# DeskOS

A desk assistant for the Raspberry Pi Zero 2 W with a 480x320 SPI touchscreen, plus an Android companion app.

## Editions
- `pi/deskos_v12.py` – standard edition (no servos)
- `pi/deskos_v12_pro.py` – Pro edition (2-servo pan/tilt gimbal and joystick)

## Features
- Animated expressive eyes, themes, camera, scribble, music and more (17 touch pages)
- Offline voice assistant ("Hello Emo" wake word, tap-to-talk) using Vosk and eSpeak, with Bluetooth speaker or USB headset
- Live tabs: stocks and gold (India estimate), cricket scores, F1 schedule and standings, YouTube/Instagram counters
- Kotlin Android companion app controlling the device over a local HTTP API (port 8765), with collapsible, drag-and-drop settings cards

## Hardware
Raspberry Pi Zero 2 W, 480x320 SPI display with XPT2046 touch, Pi camera, optional 2x SG90 servos, Bluetooth speaker or USB audio adapter.

## Run
```bash
python3 pi/deskos_v12_pro.py          # or deskos_v12.py
chmod +x pi/deskos_voice_setup.sh
./pi/deskos_voice_setup.sh install    # voice assistant (one time)
```

## Android app (APK)
A ready-to-install debug build is in [`android/apk/deskos_V5.5.apk`](android/apk/deskos_V5.5.apk). Download it on your phone, allow "install unknown apps", and install. It is a debug build for personal use, so Android may show a warning. Its built-in token must match `PHONE_TOKEN` on the Pi.

## Building the app
Open `android/DeskOSMusicBridge` in Android Studio and run it, or build with `./gradlew assembleDebug`.

## Security note
Change `PHONE_TOKEN` in the Pi script and `token` in `MainActivity.kt` to your own secret. The API is meant for a trusted home network only.

## Status
Personal project. Live data uses free public endpoints that may change or break.
