#!/usr/bin/env bash
# DeskOS voice setup (all parts are free).
#   ./deskos_voice_setup.sh install   download and install the voice parts (needs internet, ~150 MB)
#   ./deskos_voice_setup.sh pair      find and pair your Bluetooth speaker
#   ./deskos_voice_setup.sh test      check the speaker, microphone and the wake word
#   ./deskos_voice_setup.sh hear      show what the microphone hears (to tune "Hello Groot")
set -u

HOME_DIR="$HOME/deskos-voice"
SETTINGS="$HOME/.config/deskos/settings.json"
HERE="$(cd "$(dirname "$0")" && pwd)"

find_script() {
  for name in deskos_v12_pro.py deskos_v12.py deskos_v11_pro.py deskos_v11.py; do
    if [ -f "$HERE/$name" ]; then echo "$HERE/$name"; return; fi
  done
  echo ""
}

case "${1:-}" in
install)
  echo "== 1/4 System packages"
  sudo apt-get update
  sudo apt-get install -y bluez pulseaudio-utils alsa-utils espeak-ng unzip wget python3-pip \
    pipewire pipewire-pulse wireplumber libspa-0.2-bluetooth
  sudo usermod -aG bluetooth "$USER" || true
  sudo systemctl enable --now bluetooth || true
  sudo loginctl enable-linger "$USER" || true
  systemctl --user enable --now pipewire pipewire-pulse wireplumber 2>/dev/null || true

  echo "== 2/4 Vosk (offline listening)"
  pip3 install --break-system-packages vosk || pip3 install vosk

  mkdir -p "$HOME_DIR"
  cd "$HOME_DIR" || exit 1

  echo "== 3/4 Speech model (about 40 MB)"
  if [ ! -d vosk-model ]; then
    wget -O model.zip https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip &&
      unzip -q model.zip && mv vosk-model-small-en-us-0.15 vosk-model && rm model.zip ||
      echo "!! Could not download the speech model. Check the internet and run install again."
  fi

  echo "== 4/4 Piper voice (nicer voice; eSpeak is the backup if this fails)"
  ARCH="$(uname -m)"
  case "$ARCH" in
    aarch64) PIPER_FILE=piper_linux_aarch64.tar.gz ;;
    armv7l|armv6l) PIPER_FILE=piper_linux_armv7l.tar.gz ;;
    *) PIPER_FILE="" ;;
  esac
  if [ -n "$PIPER_FILE" ] && [ ! -x piper/piper ]; then
    wget -O piper.tar.gz "https://github.com/rhasspy/piper/releases/download/2023.11.14-2/$PIPER_FILE" &&
      tar -xzf piper.tar.gz && rm piper.tar.gz ||
      echo "!! Piper download failed. DeskOS will use eSpeak instead (robotic voice)."
  fi
  mkdir -p voices
  if [ ! -f voices/en_US-lessac-low.onnx ]; then
    BASE=https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/low
    wget -O voices/en_US-lessac-low.onnx "$BASE/en_US-lessac-low.onnx" &&
      wget -O voices/en_US-lessac-low.onnx.json "$BASE/en_US-lessac-low.onnx.json" ||
      echo "!! Piper voice download failed. DeskOS will use eSpeak instead."
  fi

  echo
  echo "Done. Next: ./deskos_voice_setup.sh pair   then   ./deskos_voice_setup.sh test"
  echo "(Log out and in, or reboot once, so the Bluetooth and audio services start for your user.)"
  ;;

pair)
  echo "Put the speaker in pairing mode now (usually hold its Bluetooth button)."
  read -r -p "Press Enter when it is blinking..." _
  echo "Searching for 15 seconds..."
  bluetoothctl --timeout 15 scan on >/dev/null 2>&1
  echo
  bluetoothctl devices
  echo
  read -r -p "Type the address of your speaker (like AA:BB:CC:DD:EE:FF): " MAC
  MAC="$(echo "$MAC" | tr 'a-f' 'A-F')"
  echo "Pairing $MAC ..."
  (
    echo "power on"; echo "agent on"; echo "default-agent"; sleep 1
    echo "pair $MAC"; sleep 8
    echo "trust $MAC"; sleep 2
    echo "connect $MAC"; sleep 8
    echo "quit"
  ) | bluetoothctl
  mkdir -p "$(dirname "$SETTINGS")"
  python3 - "$SETTINGS" "$MAC" <<'PY'
import json, sys, os
path, mac = sys.argv[1], sys.argv[2]
data = {}
try:
    with open(path) as f:
        data = json.load(f)
except Exception:
    pass
data["voice_mac"] = mac
with open(path, "w") as f:
    json.dump(data, f)
print("Saved speaker", mac, "for DeskOS.")
PY
  echo "Now run: ./deskos_voice_setup.sh test"
  ;;

test|hear)
  SCRIPT="$(find_script)"
  if [ -z "$SCRIPT" ]; then echo "Put this file next to deskos_v12_pro.py (or deskos_v12.py)."; exit 1; fi
  if [ "$1" = "test" ]; then FLAG=--voice-test; else FLAG=--voice-hear; fi
  python3 "$SCRIPT" "$FLAG"
  ;;

*)
  echo "Use: $0 install | pair | test | hear"
  ;;
esac
