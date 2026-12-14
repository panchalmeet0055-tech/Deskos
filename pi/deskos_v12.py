#!/usr/bin/env python3
"""DeskOS V12: desk OS for Raspberry Pi Zero 2 W (set DESKOS_EDITION to "PRO" for the servo gimbal version or "STANDARD" for the version without servos). Wi-Fi setup, 130 watch faces with live weather and air quality, camera with mirror and invert, hand-sign games, a Scribble page driven by the phone app, a phone app with camera and tab control, and a free offline voice assistant (say Hello Emo, or tap the mic on the Emo page) that works through a Bluetooth speaker."""

import pygame
import calendar
import psutil
import requests
import subprocess
import threading
import queue
import time
import math
import random
import io
import os
import base64
import json
import socket
import sys
import glob
import re
import unicodedata
import cairo
import gi
import platform

gi.require_foreign("cairo")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")

from gi.repository import Pango, PangoCairo
from collections import OrderedDict
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import unquote

try:
    from evdev import InputDevice, ecodes
except ImportError:
    InputDevice = None
    ecodes = None

try:
    from PIL import Image, ImageOps
except ImportError:
    Image = None
    ImageOps = None

# Camera, servo and detection libraries are optional: DeskOS still starts
# without them and shows what is missing on the Camera page.
try:
    import cv2
    import numpy as np
except ImportError:
    cv2 = None
    np = None

try:
    from picamera2 import Picamera2
except Exception:
    Picamera2 = None

try:
    from libcamera import Transform
except Exception:
    Transform = None

try:
    from gpiozero import AngularServo
except Exception:
    AngularServo = None


# =========================================================
# SETTINGS
# =========================================================

WIDTH = 480
HEIGHT = 320
FPS = 20

TOUCH_DEVICE = "/dev/input/event2"

PHONE_PORT = 8765
PHONE_COMMAND_PORT = 8766
PHONE_TOKEN = "CHANGE-ME"

CONFIG_DIR = os.path.expanduser("~/.config/deskos")
THEME_FILE = os.path.join(CONFIG_DIR, "theme.json")

SCREENSAVER_DIR = os.path.join(CONFIG_DIR, "screensaver")
SCREENSAVER_FILE = os.path.join(CONFIG_DIR, "screensaver.json")
SCREENSAVER_LIMIT = 15
SCREENSAVER_MAX_BYTES = 10 * 1024 * 1024
SCREENSAVER_MAX_PIXELS = 16_000_000
GIF_MAX_FRAMES = 60

TOUCH_DEBOUNCE = 0.25
NAV_TOUCH_Y = 264

# Which version of DeskOS this file is:
#   "PRO"      = with the 2-servo camera gimbal (joystick page, servo control)
#   "STANDARD" = without servos (the joystick page and servo control are removed)
DESKOS_EDITION = "STANDARD"
IS_PRO = DESKOS_EDITION == "PRO"
EDITION_TITLE = "DeskOS Pro" if IS_PRO else "DeskOS"

PAGES = [
    "HOME",
    "SYSTEM",
    "MUSIC",
    "LYRICS",
    "CONTROL",
    "EMO",
    "TIMER",
    "CAMERA",
    "JOYSTICK",
    "GALLERY",
    "NOTIFY",
    "GAMES",
    "GLASS",
    "SCRIBBLE",
    "STOCKS",
    "SPORTS",
    "SOCIAL"
]

PAGE_NAMES = [
    "Home", "Performance", "Music", "Lyrics", "Control",
    "Emo", "Timer", "Camera", "Joystick", "Gallery", "Notifications",
    "Games", "Glass Music", "Scribble", "Stocks", "Sports", "Social"
]

(P_HOME, P_SYSTEM, P_MUSIC, P_LYRICS, P_CONTROL,
 P_EMO, P_TIMER, P_CAMERA, P_JOY, P_GALLERY, P_NOTIFY,
 P_GAMES, P_GLASS, P_SCRIBBLE, P_STOCKS, P_SPORTS, P_SOCIAL) = range(17)

# Pages that need the servo gimbal; they do not exist in the STANDARD version
PRO_ONLY_PAGES = {P_JOY}


def page_available(page):
    return IS_PRO or page not in PRO_ONLY_PAGES

# The order the arrows and the app step through the pages. The phone app
# can change it; every page always appears exactly once.
PAGE_ORDER = list(range(len(PAGES)))


# =========================================================
# THEMES
# =========================================================

# Every pastel has a soft tile colour (X_SOFT) and a stronger
# colour (X) for icons, rings and bars.
THEMES = {
    "light": {
        "BG_TOP": (255, 252, 248),
        "BG_BOTTOM": (255, 238, 224),
        "CARD": (255, 255, 255),
        "TRACK": (248, 228, 212),
        "TEXT": (84, 64, 54),
        "MUTED": (156, 130, 114),
        "FAINT": (222, 200, 186),

        "PINK": (255, 106, 0),
        "PINK_SOFT": (255, 227, 208),
        "LAVENDER": (122, 62, 32),
        "LAVENDER_SOFT": (243, 224, 212),
        "MINT": (238, 134, 26),
        "MINT_SOFT": (255, 238, 210),
        "BLUE": (198, 84, 24),
        "BLUE_SOFT": (253, 224, 206),
        "PEACH": (160, 100, 70),
        "PEACH_SOFT": (247, 232, 222),
        "YELLOW": (255, 170, 56),
        "YELLOW_SOFT": (255, 242, 214)
    },

    "dark": {
        "BG_TOP": (38, 32, 30),
        "BG_BOTTOM": (22, 19, 19),
        "CARD": (48, 41, 39),
        "TRACK": (76, 66, 61),
        "TEXT": (252, 246, 240),
        "MUTED": (190, 174, 162),
        "FAINT": (116, 104, 96),

        "PINK": (255, 140, 0),
        "PINK_SOFT": (82, 52, 22),
        "LAVENDER": (255, 192, 128),
        "LAVENDER_SOFT": (70, 56, 46),
        "MINT": (255, 170, 52),
        "MINT_SOFT": (78, 60, 26),
        "BLUE": (255, 120, 56),
        "BLUE_SOFT": (82, 46, 32),
        "PEACH": (232, 196, 170),
        "PEACH_SOFT": (64, 52, 46),
        "YELLOW": (255, 214, 110),
        "YELLOW_SOFT": (76, 62, 30)
    }
}

theme_mode = "dark"
eye_choice = "theme"          # "theme" = use the eye colour of the UI theme


def _mix(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def make_theme(base, top, bottom, card, text, accents, eye):
    """A full palette from a few colours. accents = six colours."""
    dark = base == "dark"
    a1, a2, a3, a4, a5, a6 = accents

    def soft(colour):
        return _mix(card, colour, 0.30 if dark else 0.22)

    return {
        "BASE": base, "EYE": eye,
        "BG_TOP": top, "BG_BOTTOM": bottom, "CARD": card,
        "TRACK": _mix(card, text, 0.14), "TEXT": text,
        "MUTED": _mix(text, card, 0.38 if dark else 0.45),
        "FAINT": _mix(card, text, 0.32),
        "PINK": a1, "PINK_SOFT": soft(a1),
        "LAVENDER": a2, "LAVENDER_SOFT": soft(a2),
        "MINT": a3, "MINT_SOFT": soft(a3),
        "BLUE": a4, "BLUE_SOFT": soft(a4),
        "PEACH": a5, "PEACH_SOFT": soft(a5),
        "YELLOW": a6, "YELLOW_SOFT": soft(a6)
    }


THEMES["dark"]["BASE"] = "dark"
THEMES["dark"]["EYE"] = (255, 124, 0)
THEMES["light"]["BASE"] = "light"
THEMES["light"]["EYE"] = THEMES["light"]["LAVENDER"]

THEMES["cyan"] = make_theme(
    "dark", (8, 14, 18), (0, 0, 0), (18, 28, 34), (232, 251, 255),
    [(0, 229, 255), (120, 240, 255), (0, 200, 190), (64, 170, 255), (150, 225, 235), (180, 255, 245)],
    (0, 229, 255))
THEMES["crimson"] = make_theme(
    "dark", (22, 6, 8), (4, 0, 0), (36, 14, 16), (255, 236, 236),
    [(255, 48, 64), (255, 130, 130), (255, 92, 60), (235, 60, 110), (255, 160, 140), (255, 190, 90)],
    (255, 36, 48))
THEMES["mono"] = make_theme(
    "dark", (16, 16, 16), (0, 0, 0), (30, 30, 30), (255, 255, 255),
    [(255, 255, 255), (214, 214, 214), (190, 190, 190), (235, 235, 235), (160, 160, 160), (245, 245, 245)],
    (255, 255, 255))
THEMES["paper"] = make_theme(
    "light", (250, 250, 250), (232, 232, 234), (255, 255, 255), (24, 24, 26),
    [(28, 28, 32), (80, 80, 88), (52, 52, 60), (100, 100, 110), (70, 70, 76), (120, 120, 128)],
    (24, 24, 28))
THEMES["ocean"] = make_theme(
    "dark", (8, 20, 40), (2, 8, 20), (16, 34, 60), (232, 243, 255),
    [(70, 160, 255), (140, 200, 255), (40, 200, 220), (100, 130, 255), (160, 210, 240), (120, 230, 255)],
    (70, 160, 255))
THEMES["forest"] = make_theme(
    "dark", (8, 26, 18), (2, 12, 8), (16, 40, 28), (232, 255, 240),
    [(60, 224, 124), (150, 240, 180), (110, 220, 90), (60, 190, 170), (190, 235, 160), (220, 240, 100)],
    (70, 240, 130))
THEMES["violet"] = make_theme(
    "dark", (24, 10, 40), (8, 2, 20), (40, 22, 64), (246, 236, 255),
    [(190, 100, 255), (220, 170, 255), (255, 100, 220), (120, 120, 255), (235, 190, 255), (255, 170, 240)],
    (200, 110, 255))
THEMES["gold"] = make_theme(
    "dark", (22, 18, 8), (4, 3, 0), (36, 30, 14), (255, 246, 220),
    [(255, 200, 50), (255, 225, 140), (255, 170, 40), (230, 190, 90), (255, 215, 170), (255, 240, 120)],
    (255, 200, 40))
THEMES["sakura"] = make_theme(
    "light", (253, 241, 244), (235, 240, 253), (255, 255, 255), (62, 52, 74),
    [(184, 69, 111), (110, 87, 173), (47, 125, 92), (60, 108, 173), (176, 90, 48), (200, 150, 40)],
    (222, 90, 140))
THEMES["mint"] = make_theme(
    "light", (238, 252, 246), (222, 244, 238), (255, 255, 255), (30, 60, 52),
    [(24, 150, 110), (20, 110, 130), (60, 160, 60), (40, 120, 190), (190, 110, 60), (190, 150, 30)],
    (24, 160, 120))
THEMES["sunset"] = make_theme(
    "light", (255, 244, 238), (255, 222, 206), (255, 255, 255), (80, 40, 40),
    [(225, 64, 70), (150, 50, 90), (230, 120, 30), (190, 70, 110), (170, 90, 60), (220, 150, 30)],
    (230, 70, 70))
THEMES["sky"] = make_theme(
    "light", (240, 248, 255), (222, 238, 252), (255, 255, 255), (30, 50, 80),
    [(30, 120, 230), (70, 90, 190), (20, 150, 180), (60, 130, 200), (120, 100, 170), (200, 140, 30)],
    (30, 120, 230))

THEME_ORDER = ["dark", "light", "cyan", "crimson", "mono", "paper", "ocean",
               "forest", "violet", "gold", "sakura", "mint", "sunset", "sky"]
THEME_NAMES = {
    "dark": "Orange Dark", "light": "Orange Light", "cyan": "Cyan Black",
    "crimson": "Red Black", "mono": "White Black", "paper": "Black White",
    "ocean": "Ocean Blue", "forest": "Forest Green", "violet": "Violet Neon",
    "gold": "Black Gold", "sakura": "Sakura Pink", "mint": "Mint Light",
    "sunset": "Sunset Red", "sky": "Sky Blue"
}

EYE_OPTIONS = [
    ("theme", "Match theme", None),
    ("red", "Red", (255, 36, 48)),
    ("white", "White", (255, 255, 255)),
    ("cyan", "Cyan", (0, 229, 255)),
    ("orange", "Orange", (255, 124, 0)),
    ("green", "Green", (70, 240, 130)),
    ("purple", "Purple", (200, 110, 255)),
    ("pink", "Pink", (255, 120, 180)),
    ("yellow", "Yellow", (255, 214, 60)),
    ("blue", "Blue", (70, 150, 255))
]


def theme_is_dark():
    return THEMES[theme_mode].get("BASE", "dark") == "dark"


def apply_theme():
    for key, value in THEMES[theme_mode].items():
        globals()[key] = value


def load_theme():
    global theme_mode, eye_choice

    try:
        with open(THEME_FILE, "r") as f:
            saved = json.load(f)

        if saved.get("theme") in THEMES:
            theme_mode = saved["theme"]

        if saved.get("eye") in [item[0] for item in EYE_OPTIONS]:
            eye_choice = saved["eye"]

    except Exception:
        theme_mode = "dark"

    apply_theme()


def save_theme():
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)

        with open(THEME_FILE, "w") as f:
            json.dump({"theme": theme_mode, "eye": eye_choice}, f)

    except Exception as error:
        print("Theme save error:", error)


def set_theme(name):
    global theme_mode

    if name in THEMES:
        theme_mode = name
        apply_theme()
        save_theme()
        print("Theme changed:", theme_mode)


def toggle_theme():
    """Tap on the clock: next colour theme."""
    position = THEME_ORDER.index(theme_mode) if theme_mode in THEME_ORDER else 0
    set_theme(THEME_ORDER[(position + 1) % len(THEME_ORDER)])


def set_eye(name):
    global eye_choice

    if name in [item[0] for item in EYE_OPTIONS]:
        eye_choice = name
        save_theme()


# =========================================================
# GLOBAL STATE
# =========================================================

current_page = 0
running = True
cleaning_up = False

screen = None
clock = None
touch_device = None
touch_raw = None

english_render_font = None
english_bold_font = None
mono_render_font = None
mono_bold_font = None

touch_queue = queue.Queue()

# things the phone app asks for (tab order, watch face, theme); they are
# carried out on the main thread so that drawing is never interrupted
ui_requests = queue.Queue()
last_touch = 0

phone_ip = None
phone_command_status = "Waiting for phone"
phone_command_lock = threading.Lock()

music_lock = threading.Lock()

music_data = {
    "title": "No music playing",
    "artist": "Connect your phone",
    "album": "",
    "status": "stopped",
    "position": 0,
    "duration": 0,
    "artwork": None,
    "updated": 0
}

album_surface = None
album_surface_bytes = None

lyrics_by_language = {
    "en": [],
    "hi": []
}

lyrics_title = ""
lyrics_last_attempt = 0
lyrics_loading = False

weather_data = {
    "temperature": "--",
    "description": "Loading weather",
    "humidity": "--",
    "code": 2
}

# Where the weather and air quality are read for (change to your city).
WEATHER_LAT = 19.0760
WEATHER_LON = 72.8777

pi_lock = threading.Lock()

pi_info = {
    "model": "Raspberry Pi",
    "cpu_name": "Unknown processor",
    "cpu_usage": 0,
    "cpu_temp": "--",
    "ram_used": 0,
    "ram_total": 0,
    "ram_percent": 0,
    "storage_used": 0,
    "storage_total": 0,
    "storage_percent": 0,
    "cpu_frequency": "--",
    "uptime": "--",
    "ip": "Offline",
    "architecture": platform.machine(),
    "last_update": 0
}

power_menu_open = False
power_message = ""

emo_mode = "NORMAL"
emo_blink_start = 0
emo_next_blink = time.time() + 3
emo_next_look = time.time() + 2
emo_look = [0, 0]
emo_target = (0, 0)


# =========================================================
# FONTS
# =========================================================

# A font is just (pixel size, bold)
font_small = (11, False)
font_label = (11, True)
font_medium = (13, False)
font_medium_bold = (13, True)
font_large = (17, True)
font_title = (21, True)
font_value = (26, True)
font_huge = (34, True)
font_clock = (70, True)

FONT_CACHE = {}


def find_font(candidates):
    for family in candidates:
        try:
            result = subprocess.check_output(
                ["fc-match", "-f", "%{family}|%{file}", family],
                text=True,
                timeout=3
            ).strip()

            names, _, path = result.partition("|")
            wanted = family.split(":")[0].lower()

            if wanted in names.lower() and os.path.exists(path):
                return path

        except Exception:
            pass

    return None


def init_fonts():
    global english_render_font, english_bold_font
    global mono_render_font, mono_bold_font

    # Nunito / Quicksand give a softer, rounder look if installed
    english_render_font = find_font([
        "Nunito",
        "Quicksand",
        "Noto Sans",
        "DejaVu Sans"
    ])

    if not english_render_font:
        english_render_font = pygame.font.match_font("dejavusans")

    english_bold_font = find_font([
        "Nunito:bold",
        "Quicksand:bold",
        "Noto Sans:bold",
        "DejaVu Sans:bold"
    ]) or english_render_font

    mono_render_font = find_font([
        "DejaVu Sans Mono",
        "Liberation Mono",
        "Noto Sans Mono"
    ]) or pygame.font.match_font("dejavusansmono") or english_render_font

    mono_bold_font = find_font([
        "DejaVu Sans Mono:bold",
        "Liberation Mono:bold",
        "Noto Sans Mono:bold"
    ]) or mono_render_font

    FONT_CACHE.clear()


def get_font(font):
    if font not in FONT_CACHE:
        size, bold = font[0], font[1]

        if len(font) > 2 and font[2] == "mono":
            path = mono_bold_font if bold else mono_render_font
        else:
            path = english_bold_font if bold else english_render_font

        FONT_CACHE[font] = pygame.font.Font(path, size)

    return FONT_CACHE[font]


# =========================================================
# TEXT RENDERING
# =========================================================

TEXT_CACHE = OrderedDict()
TEXT_CACHE_LIMIT = 300

FIT_CACHE = OrderedDict()
FIT_CACHE_LIMIT = 200

HINDI_PANGO_FONT = "Noto Sans Devanagari"


def has_devanagari(value):
    return any(
        0x0900 <= ord(character) <= 0x097F
        or 0xA8E0 <= ord(character) <= 0xA8FF
        for character in value
    )


def render_hindi(value, font, color):
    size, bold = font[0], font[1]

    description = Pango.FontDescription(HINDI_PANGO_FONT)
    description.set_absolute_size(size * Pango.SCALE)

    if bold:
        description.set_weight(Pango.Weight.BOLD)

    def make_layout(context):
        layout = PangoCairo.create_layout(context)
        layout.set_font_description(description)
        layout.set_single_paragraph_mode(True)
        layout.set_auto_dir(True)
        layout.set_text(value, -1)
        return layout

    measure = cairo.ImageSurface(cairo.FORMAT_ARGB32, 2, 2)
    width, height = make_layout(cairo.Context(measure)).get_pixel_size()

    surface = cairo.ImageSurface(
        cairo.FORMAT_ARGB32,
        max(1, width + 8),
        max(1, height + 8)
    )

    context = cairo.Context(surface)
    context.set_source_rgb(
        color[0] / 255.0,
        color[1] / 255.0,
        color[2] / 255.0
    )

    layout = make_layout(context)
    context.move_to(4, 4)
    PangoCairo.show_layout(context, layout)
    surface.flush()

    return pygame.image.frombuffer(
        bytes(surface.get_data()),
        (surface.get_width(), surface.get_height()),
        "BGRA"
    ).copy()


def render_text(value, font, color):
    value = unicodedata.normalize("NFC", str(value))

    if not value:
        return pygame.Surface((1, 1), pygame.SRCALPHA)

    key = (value, font, tuple(color))

    if key in TEXT_CACHE:
        TEXT_CACHE.move_to_end(key)
        return TEXT_CACHE[key]

    image = None

    if has_devanagari(value):
        try:
            image = render_hindi(value, font, color)
        except Exception as error:
            print("Pango rendering error:", error)

    if image is None:
        image = get_font(font).render(value, True, color)

    TEXT_CACHE[key] = image

    if len(TEXT_CACHE) > TEXT_CACHE_LIMIT:
        TEXT_CACHE.popitem(last=False)

    return image


# =========================================================
# DRAWING HELPERS
# =========================================================

SHAPE_CACHE = OrderedDict()
SHAPE_CACHE_LIMIT = 220


def cached_shape(key, builder):
    if key in SHAPE_CACHE:
        SHAPE_CACHE.move_to_end(key)
        return SHAPE_CACHE[key]

    image = builder()
    SHAPE_CACHE[key] = image

    if len(SHAPE_CACHE) > SHAPE_CACHE_LIMIT:
        SHAPE_CACHE.popitem(last=False)

    return image


def draw_text(value, x, y, color=None, font=None):
    screen.blit(
        render_text(value, font or font_medium, color or TEXT),
        (int(x), int(y))
    )


def centered_text(value, x, y, color=None, font=None):
    image = render_text(value, font or font_medium, color or TEXT)
    screen.blit(image, image.get_rect(center=(int(x), int(y))))


def right_text(value, right, y, color=None, font=None):
    image = render_text(value, font or font_medium, color or TEXT)
    screen.blit(image, (int(right - image.get_width()), int(y)))


def fit_text(value, font, max_width):
    value = unicodedata.normalize("NFC", str(value or ""))
    key = (value, font, max_width)

    if key in FIT_CACHE:
        return FIT_CACHE[key]

    def width(text):
        if has_devanagari(text):
            return render_text(text, font, TEXT).get_width()

        return get_font(font).size(text)[0]

    result = value

    if width(result) > max_width:
        while value and width(value.rstrip() + "...") > max_width:
            value = value[:-1]

        result = value.rstrip() + "..."

    FIT_CACHE[key] = result

    if len(FIT_CACHE) > FIT_CACHE_LIMIT:
        FIT_CACHE.popitem(last=False)

    return result


def card(rect, color=None, radius=20):
    """Smooth rounded tile: drawn 3x larger once, scaled down, cached."""
    rect = pygame.Rect(rect)
    color = color or CARD

    def build():
        big = pygame.Surface(
            (rect.width * 3, rect.height * 3),
            pygame.SRCALPHA
        )
        big.fill((*color, 0))
        pygame.draw.rect(
            big,
            color,
            big.get_rect(),
            border_radius=radius * 3
        )
        return pygame.transform.smoothscale(big, rect.size)

    key = ("card", rect.width, rect.height, color, radius)
    screen.blit(cached_shape(key, build), rect.topleft)


def dot(x, y, radius, color):
    card((x - radius, y - radius, radius * 2, radius * 2), color, radius)


def bar(x, y, width, value, color, height=7):
    try:
        value = max(0, min(100, float(value or 0)))
    except Exception:
        value = 0

    card((x, y, width, height), TRACK, height // 2)

    if value > 0:
        filled = max(height, int(width * value / 100))
        card((x, y, filled, height), color, height // 2)


def ring(x, y, radius, value, color, background, thickness=9):
    try:
        value = int(round(max(0, min(100, float(value or 0)))))
    except Exception:
        value = 0

    def build():
        scale = 3
        size = radius * 2 * scale
        big = pygame.Surface((size, size), pygame.SRCALPHA)
        big.fill((*background, 0))
        center = size // 2
        middle = (radius - thickness / 2) * scale
        brush = int(thickness * scale / 2)

        def stroke(percent, stroke_color):
            steps = int(percent * 2.4)

            for step in range(steps + 1):
                angle = -math.pi / 2 + (step / 240) * 2 * math.pi
                point = (
                    int(center + math.cos(angle) * middle),
                    int(center + math.sin(angle) * middle)
                )
                pygame.draw.circle(big, stroke_color, point, brush)

        stroke(100, TRACK)

        if value > 0:
            stroke(value, color)

        return pygame.transform.smoothscale(big, (radius * 2, radius * 2))

    key = ("ring", radius, value, color, background, TRACK, thickness)
    screen.blit(cached_shape(key, build), (x - radius, y - radius))


def draw_background():
    def build():
        surface = pygame.Surface((WIDTH, HEIGHT))

        for y in range(HEIGHT):
            mix = y / (HEIGHT - 1)
            color = tuple(
                int(a + (b - a) * mix)
                for a, b in zip(BG_TOP, BG_BOTTOM)
            )
            pygame.draw.line(surface, color, (0, y), (WIDTH, y))

        return surface

    screen.blit(cached_shape(("background", theme_mode), build), (0, 0))


def draw_header(title, chip=None, chip_color=None, chip_soft=None):
    draw_text(title, 18, 9, TEXT, font_title)

    if chip:
        width = render_text(chip, font_label, TEXT).get_width() + 24
        card((464 - width, 11, width, 24), chip_soft or CARD, 12)
        centered_text(
            chip,
            464 - width / 2,
            23,
            chip_color or MUTED,
            font_label
        )


def draw_weather_icon(x, y, code):
    cloud = BLUE
    sun = YELLOW

    if code in (0, 1):
        dot(x, y, 12, sun)
        return

    if code == 2:
        dot(x + 7, y - 7, 9, sun)

    dot(x - 8, y + 3, 8, cloud)
    dot(x + 2, y - 2, 11, cloud)
    dot(x + 11, y + 4, 7, cloud)
    card((x - 14, y + 3, 30, 9), cloud, 4)

    if code >= 51:
        for offset in (-8, 1, 10):
            pygame.draw.line(
                screen,
                cloud,
                (x + offset, y + 15),
                (x + offset - 3, y + 20),
                2
            )


# =========================================================
# WEATHER
# =========================================================

WEATHER_WORDS = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Cloudy",
    45: "Fog", 48: "Fog", 51: "Light drizzle", 53: "Drizzle",
    55: "Heavy drizzle", 61: "Light rain", 63: "Rain", 65: "Heavy rain",
    71: "Light snow", 73: "Snow", 75: "Heavy snow", 80: "Rain showers",
    81: "Rain showers", 82: "Heavy showers", 95: "Thunderstorm",
    96: "Thunderstorm", 99: "Thunderstorm"
}

WEEKDAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]


def _minutes(text):
    try:
        return int(text[11:13]) * 60 + int(text[14:16])
    except Exception:
        return None


def _wx_category(code):
    try:
        code = int(code)
    except Exception:
        return "pcloud"
    if code in (0, 1):
        return "clear"
    if code == 2:
        return "pcloud"
    if code == 3:
        return "cloud"
    if code in (45, 48):
        return "fog"
    if 51 <= code <= 67 or 80 <= code <= 82:
        return "rain"
    if 71 <= code <= 77 or code in (85, 86):
        return "snow"
    if code >= 95:
        return "storm"
    return "pcloud"


def read_weather_once():
    """One weather read plus one air-quality read. Each part is optional."""
    global weather_data
    new = dict(weather_data)

    try:
        url = (
            "https://api.open-meteo.com/v1/forecast"
            f"?latitude={WEATHER_LAT}&longitude={WEATHER_LON}"
            "&current=temperature_2m,relative_humidity_2m,weather_code,"
            "apparent_temperature,wind_speed_10m,wind_direction_10m,"
            "surface_pressure"
            "&hourly=temperature_2m,weather_code,precipitation_probability"
            "&daily=weather_code,temperature_2m_max,temperature_2m_min,"
            "sunrise,sunset,uv_index_max,precipitation_probability_max"
            "&timezone=auto&forecast_days=6"
        )
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        data = response.json()
        current = data.get("current", {})
        code = current.get("weather_code", 0)

        new["temperature"] = str(current.get("temperature_2m", "--"))
        new["description"] = WEATHER_WORDS.get(code, "Weather available")
        new["humidity"] = str(current.get("relative_humidity_2m", "--"))
        new["code"] = code
        new["feels"] = current.get("apparent_temperature")
        new["wind"] = current.get("wind_speed_10m")
        new["wdir"] = current.get("wind_direction_10m")
        new["pressure"] = current.get("surface_pressure")

        daily = data.get("daily", {})

        def first(name):
            values = daily.get(name) or []
            return values[0] if values else None

        new["hi"] = first("temperature_2m_max")
        new["lo"] = first("temperature_2m_min")
        new["uv"] = first("uv_index_max")
        new["rise"] = _minutes(first("sunrise") or "")
        new["set"] = _minutes(first("sunset") or "")

        days = []
        dates = daily.get("time") or []
        for i, day in enumerate(dates[:5]):
            try:
                label = WEEKDAYS[datetime.strptime(day, "%Y-%m-%d").weekday()]
            except Exception:
                label = "--"
            days.append({
                "label": label,
                "cat": _wx_category((daily.get("weather_code") or [2] * 6)[i]),
                "hi": (daily.get("temperature_2m_max") or [None] * 6)[i],
                "lo": (daily.get("temperature_2m_min") or [None] * 6)[i],
            })
        new["days"] = days

        hourly = data.get("hourly", {})
        times = hourly.get("time") or []
        now_text = str(current.get("time", ""))[:13]
        start = 0
        for i, stamp in enumerate(times):
            if stamp[:13] >= now_text:
                start = i
                break

        rise = new["rise"] if new["rise"] is not None else 390
        sset = new["set"] if new["set"] is not None else 1095
        hours = []
        probs = hourly.get("precipitation_probability") or []
        for i in range(start, min(start + 12, len(times))):
            hour = int(times[i][11:13])
            label = f"{hour % 12 or 12}{'AM' if hour < 12 else 'PM'}"
            hours.append({
                "label": label,
                "temp": (hourly.get("temperature_2m") or [None] * len(times))[i],
                "cat": _wx_category((hourly.get("weather_code") or [2] * len(times))[i]),
                "prob": probs[i] if i < len(probs) else None,
                "night": not (rise <= hour * 60 < sset),
            })
        new["hours"] = hours
        new["rain"] = hours[0]["prob"] if hours else first("precipitation_probability_max")
    except Exception as error:
        print("Weather error:", error)

    try:
        url = (
            "https://air-quality-api.open-meteo.com/v1/air-quality"
            f"?latitude={WEATHER_LAT}&longitude={WEATHER_LON}"
            "&current=us_aqi,pm2_5,pm10,ozone,nitrogen_dioxide,"
            "sulphur_dioxide,carbon_monoxide"
        )
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        current = response.json().get("current", {})
        new["aqi"] = current.get("us_aqi")
        new["pm25"] = current.get("pm2_5")
        new["pm10"] = current.get("pm10")
        new["o3"] = current.get("ozone")
        new["no2"] = current.get("nitrogen_dioxide")
        new["so2"] = current.get("sulphur_dioxide")
        new["co"] = current.get("carbon_monoxide")
    except Exception as error:
        print("Air quality error:", error)

    weather_data = new


def update_weather():
    while running:
        read_weather_once()
        time.sleep(900)


# =========================================================
# HOME PAGE: 130 WATCH FACES
# =========================================================

# Faces 1-70: 10 styles x 7 colour sets. Faces 71-130: 60 extra faces
# (clock art, weather and air-quality faces).
# Tap the small clock icon (top right) for the next face.
# Tap the "n/130" under it for the previous face.
# Tap anywhere else on the face to switch light / dark.

FACE_STYLES = [
    "Digital", "Pixel Art", "Minecraft", "Cyberdeck", "Analog",
    "Minimal", "LCD", "Terminal", "Flip", "Sun Arc"
]

FACE_PALETTES = [
    ("Cotton", (222, 112, 150), (142, 118, 204)),
    ("Mint", (70, 170, 130), (90, 150, 210)),
    ("Ocean", (60, 140, 215), (50, 195, 205)),
    ("Peach", (232, 130, 90), (236, 176, 76)),
    ("Neon", (0, 215, 255), (255, 70, 200)),
    ("Matrix", (60, 220, 100), (170, 255, 180)),
    ("Sunset", (255, 110, 70), (176, 96, 224))
]

OLD_FACE_COUNT = len(FACE_STYLES) * len(FACE_PALETTES)
FACE_COUNT = OLD_FACE_COUNT + 60

FX, FY, FW, FH = 12, 8, 456, 252
FACE_CX = 240
FACE_CY = 134
FACE_BUTTON = (446, 30)

face_toast_until = 0
FACE_COLOUR_CACHE = {}


def mix(a, b, amount):
    return tuple(int(a[i] + (b[i] - a[i]) * amount) for i in range(3))


def shade(colour, factor):
    return tuple(max(0, min(255, int(v * factor))) for v in colour)


def face_name(index):
    if index >= OLD_FACE_COUNT:
        return FACE2_NAMES[index - OLD_FACE_COUNT]

    return (
        FACE_STYLES[index % 10]
        + " - "
        + FACE_PALETTES[(index // 10) % 7][0]
    )


def face_colours(index):
    palette = (index // 10) % 7
    key = (palette, theme_mode)

    if key in FACE_COLOUR_CACHE:
        return FACE_COLOUR_CACHE[key]

    a, b = FACE_PALETTES[palette][1], FACE_PALETTES[palette][2]
    dark = theme_is_dark()

    if dark:
        black = (10, 10, 16)
        text = (244, 240, 250)
        top = mix(a, black, 0.87)
        bottom = mix(b, black, 0.91)
        panel = mix(top, (255, 255, 255), 0.08)
    else:
        text = (52, 44, 66)
        top = mix(a, (255, 255, 255), 0.90)
        bottom = mix(b, (255, 255, 255), 0.88)
        a = shade(a, 0.82)
        b = shade(b, 0.82)
        panel = (255, 255, 255)

    colours = {
        "top": top,
        "bottom": bottom,
        "panel": panel,
        "text": text,
        "muted": mix(text, top, 0.45),
        "a": a,
        "b": b,
        "dark": dark
    }

    FACE_COLOUR_CACHE[key] = colours
    return colours


def gradient_surface(width, height, top, bottom):
    surface = pygame.Surface((width, height), pygame.SRCALPHA)

    for y in range(height):
        colour = mix(top, bottom, y / max(1, height - 1))
        pygame.draw.line(surface, colour, (0, y), (width, y))

    return surface


def round_corners(surface, radius=28):
    mask = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
    mask.fill((0, 0, 0, 0))
    pygame.draw.rect(
        mask,
        (255, 255, 255, 255),
        mask.get_rect(),
        border_radius=radius
    )
    surface.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    return surface


# ---------------------------------------------------------
# Pixel fonts and sprites
# ---------------------------------------------------------

PIXEL_DIGITS = {
    "0": ["01110", "10001", "10011", "10101", "11001", "10001", "01110"],
    "1": ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
    "2": ["01110", "10001", "00001", "00010", "00100", "01000", "11111"],
    "3": ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
    "4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
    "5": ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
    "6": ["00110", "01000", "10000", "11110", "10001", "10001", "01110"],
    "7": ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
    "8": ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
    "9": ["01110", "10001", "10001", "01111", "00001", "00010", "01100"],
    ":": ["0", "0", "1", "0", "1", "0", "0"]
}

SPRITE_SUN = [
    "0011100", "0111110", "1111111", "1111111", "1111111", "0111110",
    "0011100"
]

SPRITE_MOON = [
    "0011100", "0111000", "1110000", "1110000", "1110000", "0111000",
    "0011100"
]

SPRITE_HEART = [
    "0110110", "1111111", "1111111", "0111110", "0011100", "0001000"
]


def pixel_text_width(text, px, gap):
    total = 0

    for character in text:
        total += len(PIXEL_DIGITS[character][0]) * px

    return total + gap * (len(text) - 1)


def draw_pixel_text(text, x, y, px, gap, painter):
    for character in text:
        rows = PIXEL_DIGITS[character]

        for row_number, row in enumerate(rows):
            for column, bit in enumerate(row):
                if bit == "1":
                    painter(x + column * px, y + row_number * px, px)

        x += len(rows[0]) * px + gap


def draw_sprite(rows, x, y, px, colour):
    for row_number, row in enumerate(rows):
        for column, bit in enumerate(row):
            if bit == "1":
                pygame.draw.rect(
                    screen,
                    colour,
                    (x + column * px, y + row_number * px, px, px)
                )


def flat_painter(colour):
    def paint(x, y, size):
        pygame.draw.rect(screen, colour, (x, y, size, size))

    return paint


def block_painter(colour):
    """A block with light top-left and dark bottom-right edges."""
    light = mix(colour, (255, 255, 255), 0.55)
    dark = shade(colour, 0.55)

    def paint(x, y, size):
        edge = max(2, size // 5)
        pygame.draw.rect(screen, dark, (x, y, size, size))
        pygame.draw.rect(
            screen, colour, (x, y, size - edge, size - edge)
        )
        pygame.draw.rect(screen, light, (x, y, size - edge, edge))
        pygame.draw.rect(screen, light, (x, y, edge, size - edge))

    return paint


# ---------------------------------------------------------
# Seven segment digits
# ---------------------------------------------------------

SEGMENTS = {
    "0": "abcdef", "1": "bc", "2": "abdeg", "3": "abcdg", "4": "bcfg",
    "5": "acdfg", "6": "acdefg", "7": "abc", "8": "abcdefg", "9": "abcdfg"
}


def draw_segment_digit(character, x, y, w, h, t, on, off):
    inset = t * 0.6 + 1
    x1 = x + w
    ym = y + h / 2
    y2 = y + h

    def horizontal(yy):
        left, right = x + inset, x1 - inset
        return [
            (left - t / 2, yy), (left, yy - t / 2),
            (right, yy - t / 2), (right + t / 2, yy),
            (right, yy + t / 2), (left, yy + t / 2)
        ]

    def vertical(xx, top, bottom):
        top, bottom = top + inset, bottom - inset
        return [
            (xx, top - t / 2), (xx + t / 2, top), (xx + t / 2, bottom),
            (xx, bottom + t / 2), (xx - t / 2, bottom), (xx - t / 2, top)
        ]

    shapes = {
        "a": horizontal(y), "g": horizontal(ym), "d": horizontal(y2),
        "f": vertical(x, y, ym), "b": vertical(x1, y, ym),
        "e": vertical(x, ym, y2), "c": vertical(x1, ym, y2)
    }

    lit = SEGMENTS.get(character, "")

    for name, points in shapes.items():
        pygame.draw.polygon(screen, on if name in lit else off, points)


# ---------------------------------------------------------
# Backgrounds (drawn once, then cached)
# ---------------------------------------------------------

def build_face_background(style, palette, c):
    surface = gradient_surface(FW, FH, c["top"], c["bottom"])
    a, b = c["a"], c["b"]

    if style == 0:      # Digital: soft circles
        pygame.draw.circle(surface, mix(c["top"], a, 0.10), (70, 200), 90)
        pygame.draw.circle(surface, mix(c["bottom"], b, 0.12), (410, 50), 70)

    elif style == 1:    # Pixel art: dithered board and frame
        for row in range(0, FH, 12):
            for column in range(0, FW, 12):
                if (row // 12 + column // 12) % 2:
                    pygame.draw.rect(
                        surface,
                        mix(c["top"], a, 0.07),
                        (column, row, 12, 12)
                    )

        pygame.draw.rect(surface, a, (4, 4, FW - 8, FH - 8), 4)

    elif style == 2:    # Minecraft: sky, clouds, grass and dirt
        draw_minecraft_background(surface, c)

    elif style == 3:    # Cyberdeck: grid, brackets, scanlines
        draw_cyber_background(surface, c)

    elif style == 4:    # Analog: dial with ticks and numbers
        draw_dial_background(surface, c, numbers=True)

    elif style == 5:    # Minimal: only twelve dots
        for hour in range(12):
            angle = math.radians(hour * 30)
            x = FACE_CX - FX + math.sin(angle) * 112
            y = FACE_CY - FY - math.cos(angle) * 112
            pygame.draw.circle(
                surface,
                a if hour % 3 == 0 else c["muted"],
                (int(x), int(y)),
                5 if hour % 3 == 0 else 3
            )

    elif style == 6:    # LCD: dark or light panel
        panel = mix(c["top"], (0, 0, 0), 0.55 if c["dark"] else 0.0)

        if not c["dark"]:
            panel = mix(c["top"], a, 0.18)

        surface = gradient_surface(FW, FH, panel, mix(panel, b, 0.10))
        pygame.draw.rect(surface, mix(panel, a, 0.35), (8, 8, FW - 16, FH - 16), 2, border_radius=20)

    elif style == 7:    # Terminal: window bar
        base = (14, 16, 20) if c["dark"] else (246, 246, 242)
        surface = gradient_surface(FW, FH, base, base)
        bar_colour = mix(base, c["text"], 0.12)
        pygame.draw.rect(surface, bar_colour, (0, 0, FW, 30))

        for number, dot_colour in enumerate(
            ((240, 100, 100), (240, 200, 90), (110, 210, 120))
        ):
            pygame.draw.circle(surface, dot_colour, (20 + number * 20, 15), 6)

        surface.blit(
            render_text("deskos@pi: ~", (13, False, "mono"), c["muted"]),
            (90, 7)
        )

    elif style == 8:    # Flip: two cards
        for left in (24, 232):
            pygame.draw.rect(
                surface, c["panel"], (left, 28, 200, 152), border_radius=22
            )
            pygame.draw.line(
                surface, mix(c["panel"], c["text"], 0.25),
                (left, 104), (left + 200, 104), 3
            )

            for rivet in (left + 10, left + 190):
                pygame.draw.circle(
                    surface, mix(c["panel"], c["text"], 0.30), (rivet, 104), 4
                )

    elif style == 9:    # Sun arc: horizon line
        horizon = 196 - FY
        pygame.draw.line(
            surface, mix(c["top"], c["text"], 0.25),
            (20, horizon), (FW - 20, horizon), 2
        )

    return round_corners(surface)


def draw_minecraft_background(surface, c):
    rng = random.Random(7)
    dark = c["dark"]

    if dark:
        sky_top, sky_bottom = (12, 16, 40), (34, 44, 84)
    else:
        sky_top, sky_bottom = (120, 196, 240), (206, 236, 250)

    sky = gradient_surface(FW, FH, sky_top, sky_bottom)
    surface.blit(sky, (0, 0))

    if dark:
        for _ in range(26):
            x, y = rng.randrange(8, FW - 8), rng.randrange(8, 150)
            pygame.draw.rect(surface, (230, 230, 245), (x, y, 3, 3))

        pygame.draw.rect(surface, (226, 226, 238), (40, 26, 34, 34))
        pygame.draw.rect(surface, (196, 196, 212), (58, 38, 12, 12))

    else:
        pygame.draw.rect(surface, (255, 226, 80), (40, 26, 34, 34))
        pygame.draw.rect(surface, (255, 244, 170), (46, 32, 22, 22))

        for cloud_x, cloud_y in ((280, 22), (150, 60), (370, 70)):
            for dx, dy, cw in ((0, 8, 54), (10, 0, 34), (22, 16, 40)):
                pygame.draw.rect(
                    surface, (250, 252, 255), (cloud_x + dx, cloud_y + dy, cw, 10)
                )

    grass_top = 196 - FY
    tile = 24

    for row in range(grass_top, FH, tile):
        for column in range(0, FW, tile):
            if row == grass_top:
                base = (92, 168, 58)
            else:
                base = (134, 96, 62)

            if dark:
                base = shade(base, 0.55)

            pygame.draw.rect(surface, base, (column, row, tile, tile))

            for _ in range(6):
                px = column + rng.randrange(0, tile - 4, 4)
                py = row + rng.randrange(0, tile - 4, 4)
                factor = rng.choice((0.82, 0.9, 1.1, 1.18))
                pygame.draw.rect(
                    surface, shade(base, factor), (px, py, 4, 4)
                )

            pygame.draw.rect(
                surface, shade(base, 0.7), (column, row, tile, tile), 1
            )


def draw_cyber_background(surface, c):
    a, b = c["a"], c["b"]

    if c["dark"]:
        surface.blit(
            gradient_surface(FW, FH, (6, 10, 20), (18, 10, 32)), (0, 0)
        )
    else:
        surface.blit(
            gradient_surface(FW, FH, (230, 238, 248), (242, 232, 248)), (0, 0)
        )

    grid = mix(c["top"], a, 0.16)

    for x in range(0, FW, 24):
        pygame.draw.line(surface, grid, (x, 0), (x, FH))

    for y in range(0, FH, 24):
        pygame.draw.line(surface, grid, (0, y), (FW, y))

    for y in range(0, FH, 4):
        pygame.draw.line(
            surface,
            mix(c["top"], (0, 0, 0), 0.10),
            (0, y),
            (FW, y)
        )

    # corner brackets
    for x, y, dx, dy in (
        (10, 10, 1, 1), (FW - 10, 10, -1, 1),
        (10, FH - 10, 1, -1), (FW - 10, FH - 10, -1, -1)
    ):
        pygame.draw.line(surface, a, (x, y), (x + 34 * dx, y), 3)
        pygame.draw.line(surface, a, (x, y), (x, y + 34 * dy), 3)

    pygame.draw.line(surface, b, (60, 40), (FW - 70, 40), 1)


def draw_dial_background(surface, c, numbers):
    cx, cy = FACE_CX - FX, FACE_CY - FY
    radius = 112

    if numbers:
        pygame.draw.circle(surface, c["panel"], (cx, cy), radius + 6)
        pygame.draw.circle(surface, c["a"], (cx, cy), radius + 6, 4)

    for tick in range(60):
        angle = math.radians(tick * 6)
        big = tick % 5 == 0
        inner = radius - (16 if big else 8)
        outer = radius - 2

        pygame.draw.line(
            surface,
            c["text"] if big else c["muted"],
            (cx + math.sin(angle) * inner, cy - math.cos(angle) * inner),
            (cx + math.sin(angle) * outer, cy - math.cos(angle) * outer),
            3 if big else 1
        )

    if numbers:
        for hour in (12, 3, 6, 9):
            angle = math.radians((hour % 12) * 30)
            image = render_text(str(hour), font_large, c["text"])
            surface.blit(
                image,
                image.get_rect(
                    center=(
                        int(cx + math.sin(angle) * 82),
                        int(cy - math.cos(angle) * 82)
                    )
                )
            )


def face_background(style, palette, c):
    key = ("face", style, palette, theme_mode)
    return cached_shape(
        key, lambda: build_face_background(style, palette, c)
    )


# ---------------------------------------------------------
# Shared drawing bits
# ---------------------------------------------------------

def weather_line():
    return f"{weather_data['temperature']}°  {weather_data['description']}"


def hand(angle_degrees, length, width, colour, tail=0):
    angle = math.radians(angle_degrees)
    sin, cos = math.sin(angle), math.cos(angle)

    pygame.draw.line(
        screen,
        colour,
        (FACE_CX - sin * tail, FACE_CY + cos * tail),
        (FACE_CX + sin * length, FACE_CY - cos * length),
        width
    )

    dot(
        int(FACE_CX + sin * length), int(FACE_CY - cos * length),
        max(1, width // 2), colour
    )


def clock_angles(now):
    seconds = now.second + now.microsecond / 1_000_000
    minute = (now.minute + seconds / 60) * 6
    hour = ((now.hour % 12) + now.minute / 60) * 30
    return hour, minute, seconds * 6


# ---------------------------------------------------------
# Face styles
# ---------------------------------------------------------

def face_digital(now, c):
    centered_text(now.strftime("%H:%M"), FACE_CX, 106, c["text"], (104, True))
    bar(110, 170, 260, now.second / 60 * 100, c["a"], 8)
    centered_text(now.strftime("%A, %d %B"), FACE_CX, 204, c["b"], font_large)
    centered_text(weather_line(), FACE_CX, 234, c["muted"], font_medium)


def face_pixel(now, c):
    text = now.strftime("%H:%M")
    px = 11
    width = pixel_text_width(text, px, px)
    x = (WIDTH - width) // 2

    shadow = shade(c["top"], 0.6 if c["dark"] else 0.78)
    draw_pixel_text(text, x + 4, 62, px, px, flat_painter(shadow))

    # digits in one colour, the colon in the other
    cursor = x

    for character in text:
        colour = c["b"] if character == ":" else c["a"]
        draw_pixel_text(character, cursor, 58, px, px, flat_painter(colour))
        cursor += pixel_text_width(character, px, 0) + px

    draw_sprite(SPRITE_MOON if c["dark"] else SPRITE_SUN, 34, 32, 5, c["b"])

    filled = now.second // 5 + 1

    for block in range(12):
        pygame.draw.rect(
            screen,
            c["a"] if block < filled else mix(c["top"], c["a"], 0.18),
            (96 + block * 24, 160, 16, 16)
        )

    centered_text(now.strftime("%a %d %b").upper(), FACE_CX, 204, c["text"], font_large)
    centered_text(weather_line(), FACE_CX, 234, c["muted"], font_medium)


def face_minecraft(now, c):
    text = now.strftime("%H:%M")
    px = 11
    width = pixel_text_width(text, px, px)
    x = (WIDTH - width) // 2

    stone = (214, 214, 220)
    draw_pixel_text(text, x + 4, 46, px, px, flat_painter((40, 40, 48)))
    draw_pixel_text(text, x, 42, px, px, block_painter(stone))

    filled = now.second // 6 + 1

    for heart in range(10):
        colour = (230, 50, 60) if heart < filled else (70, 60, 70)
        draw_sprite(SPRITE_HEART, 48 + heart * 38, 150, 4, colour)

    for text_value, y, size in (
        (now.strftime("%A %d %B"), 226, font_medium_bold),
        (weather_line(), 246, font_small)
    ):
        centered_text(text_value, FACE_CX + 2, y + 2, (30, 24, 20), size)
        centered_text(text_value, FACE_CX, y, (255, 255, 255), size)


def face_cyber(now, c):
    mono_big = (76, True, "mono")
    mono = (14, False, "mono")
    mono_bold = (14, True, "mono")
    text = now.strftime("%H:%M") if int(time.time() * 2) % 2 == 0 else now.strftime("%H %M")

    centered_text(text, FACE_CX + 3, 124, shade(c["b"], 0.8), mono_big)
    centered_text(text, FACE_CX, 121, c["a"], mono_big)

    draw_text("DESKOS//CYBERDECK", 36, 48, c["b"], mono_bold)
    draw_text(f"SEC {now.second:02d}   0x{int(time.time()) % 65536:04X}", 36, 66, c["muted"], mono)

    pi = get_pi_stats()

    for number, (label, value, colour) in enumerate((
        ("CPU", pi["cpu_usage"], c["a"]),
        ("RAM", pi["ram_percent"], c["b"])
    )):
        y = 172 + number * 22
        draw_text(label, 36, y - 2, c["text"], mono_bold)
        bar(76, y + 2, 120, value, colour, 8)

    right_text(now.strftime("%a %d %b").upper(), 444, 172, c["text"], mono_bold)
    right_text(weather_line().upper(), 444, 194, c["muted"], mono)
    right_text("SYS ONLINE" + ("_" if int(time.time()) % 2 else " "), 444, 220, c["a"], mono_bold)


def face_analog(now, c):
    hour, minute, second = clock_angles(now)

    hand(hour, 56, 8, c["text"])
    hand(minute, 86, 5, c["text"])
    hand(second, 98, 2, c["b"], tail=18)
    dot(FACE_CX, FACE_CY, 7, c["a"])

    centered_text(f"{weather_data['temperature']}°", 66, 112, c["a"], font_value)
    centered_text(
        fit_text(weather_data["description"], font_small, 100),
        66, 142, c["muted"], font_small
    )
    centered_text(now.strftime("%d"), 410, 112, c["a"], font_huge)
    centered_text(now.strftime("%a"), 410, 142, c["muted"], font_medium_bold)


def face_minimal(now, c):
    hour, minute, second = clock_angles(now)

    hand(hour, 50, 6, c["text"])
    hand(minute, 82, 4, c["text"])
    hand(second, 100, 1, c["a"])
    dot(FACE_CX, FACE_CY, 6, c["a"])
    dot(FACE_CX, FACE_CY, 2, c["top"])

    centered_text(now.strftime("%H:%M"), 76, 112, c["text"], font_value)
    centered_text(now.strftime("%A"), 76, 142, c["muted"], font_medium)
    centered_text(now.strftime("%d %b"), 412, 112, c["text"], font_value)
    centered_text(fit_text(weather_line(), font_small, 96), 412, 142, c["muted"], font_small)


def face_lcd(now, c):
    on = c["a"]
    background = mix(c["top"], (0, 0, 0), 0.55) if c["dark"] else mix(c["top"], c["a"], 0.18)
    off = mix(background, on, 0.12)

    text = now.strftime("%H%M")
    w, h, t = 56, 104, 11
    x = 84

    for number, character in enumerate(text):
        draw_segment_digit(character, x, 34, w, h, t, on, off)
        x += w + 24

        if number == 1:
            for y in (68, 108):
                pygame.draw.rect(screen, on if now.second % 2 == 0 else off, (x - 10, y, 10, 10))

            x += 18

    small_x = FACE_CX - 38

    for character in now.strftime("%S"):
        draw_segment_digit(character, small_x, 160, 22, 38, 5, c["b"], mix(background, c["b"], 0.12))
        small_x += 38

    centered_text(now.strftime("%a %d %b").upper(), FACE_CX, 222, c["text"], font_medium_bold)
    centered_text(weather_line(), FACE_CX, 242, c["muted"], font_small)


def face_terminal(now, c):
    mono = (15, False, "mono")
    prompt = c["a"]
    pi = get_pi_stats()

    lines = [
        ("$ date", None),
        (now.strftime("%a %d %b %Y"), c["text"]),
        ("$ uptime", None),
        ("up " + str(pi["uptime"]), c["text"]),
        ("$ weather", None),
        (weather_line(), c["text"])
    ]

    for number, (value, colour) in enumerate(lines):
        draw_text(
            fit_text(value, mono, 230),
            28, 46 + number * 24,
            prompt if colour is None else colour,
            mono
        )

    draw_text("$ _" if int(time.time() * 2) % 2 == 0 else "$", 28, 46 + 6 * 24, prompt, mono)

    centered_text(now.strftime("%H:%M"), 360, 120, c["a"], (64, True, "mono"))
    centered_text(now.strftime(":%S"), 360, 168, c["b"], (26, True, "mono"))


def face_flip(now, c):
    for left, text in ((24, now.strftime("%H")), (232, now.strftime("%M"))):
        centered_text(text, left + FX + 100, 106, c["text"], (118, True))

    bar(130, 196, 220, now.second / 60 * 100, c["a"], 8)
    centered_text(now.strftime("%A, %d %B"), FACE_CX, 224, c["b"], font_medium_bold)
    centered_text(weather_line(), FACE_CX, 244, c["muted"], font_small)


def face_sun_arc(now, c):
    cx, cy, radius = FACE_CX, 196, 150
    hours = now.hour + now.minute / 60
    fraction = (hours - 6) / 12

    for step in range(31):
        angle = math.pi * step / 30
        x = cx - radius * math.cos(angle)
        y = cy - radius * math.sin(angle)
        passed = 0 <= fraction <= 1 and step / 30 <= fraction

        dot(
            int(x), int(y), 3,
            c["a"] if passed else mix(c["top"], c["text"], 0.25)
        )

    if 0 <= fraction <= 1:
        x = cx - radius * math.cos(math.pi * fraction)
        y = cy - radius * math.sin(math.pi * fraction)
        dot(int(x), int(y), 13, YELLOW)
        dot(int(x), int(y), 8, mix(YELLOW, (255, 255, 255), 0.5))
    else:
        dot(FACE_CX, 52, 12, c["text"])
        dot(FACE_CX + 6, 48, 10, c["top"])

    centered_text(now.strftime("%H:%M"), FACE_CX, 142, c["text"], (74, True))
    centered_text("6:00", cx - radius, 210, c["muted"], font_small)
    centered_text("18:00", cx + radius, 210, c["muted"], font_small)
    centered_text(now.strftime("%a %d %b"), 130, 238, c["b"], font_medium_bold)
    centered_text(weather_line(), 350, 238, c["muted"], font_small)


FACE_DRAWERS = [
    face_digital, face_pixel, face_minecraft, face_cyber, face_analog,
    face_minimal, face_lcd, face_terminal, face_flip, face_sun_arc
]


# =========================================================
# V9.5 EXTRA WATCH FACES (60 more: numbers 71 to 130)
# =========================================================
# Drawn at 2x on an off-screen canvas, then scaled down, so edges are smooth.
# Redrawn once a second (faces that show seconds) or once a minute.
# They use the live weather and air-quality data from update_weather().

import random as _random

FACE2_SS = 2
FACE2_CACHE = {"key": None, "image": None}
FACES2 = []          # (name, function, redraw_every_second)


def face2(name, per_second=False):
    def register(function):
        FACES2.append((name, function, per_second))
        return function
    return register


class FCanvas:
    """Tiny drawing kit. Everything is placed on a 480 x 320 grid."""

    def __init__(self, background):
        self.w = FW * FACE2_SS
        self.h = FH * FACE2_SS
        self.surf = pygame.Surface((self.w, self.h))
        self.surf.fill(background)
        self.u = self.h / 320.0
        self.ox = (self.w - 480 * self.u) / 2

    def P(self, x, y):
        return (int(self.ox + x * self.u), int(y * self.u))

    def n(self, v):
        return max(1, int(v * self.u))

    def line(self, pts, col, w=1):
        points = [self.P(pts[i], pts[i + 1]) for i in range(0, len(pts) - 1, 2)]
        if len(points) == 2:
            pygame.draw.line(self.surf, col, points[0], points[1], self.n(w))
        elif len(points) > 2:
            pygame.draw.lines(self.surf, col, False, points, self.n(w))

    def ell(self, box, fill=None, out=None, w=1):
        x0, y0, x1, y1 = box
        p0, p1 = self.P(x0, y0), self.P(x1, y1)
        rect = pygame.Rect(p0[0], p0[1], max(2, p1[0] - p0[0]), max(2, p1[1] - p0[1]))
        round_shape = abs((x1 - x0) - (y1 - y0)) < 0.5
        if fill is not None:
            if round_shape:
                pygame.draw.circle(self.surf, fill, (rect.x + rect.width // 2, rect.y + rect.height // 2), rect.width // 2)
            else:
                pygame.draw.ellipse(self.surf, fill, rect)
        if out is not None and round_shape:
            pygame.draw.circle(self.surf, out, (rect.x + rect.width // 2, rect.y + rect.height // 2), rect.width // 2, self.n(w))

    def rect(self, box, fill=None, out=None, w=1, r=0):
        x0, y0, x1, y1 = box
        p0, p1 = self.P(x0, y0), self.P(x1, y1)
        rect = pygame.Rect(p0[0], p0[1], max(2, p1[0] - p0[0]), max(2, p1[1] - p0[1]))
        rad = int(r * self.u)
        if fill is not None:
            pygame.draw.rect(self.surf, fill, rect, 0, rad)
        if out is not None:
            pygame.draw.rect(self.surf, out, rect, self.n(w), rad)

    def arc(self, box, a0, a1, col, w=1):
        """Thick arc: angles in degrees, 0 = 3 o'clock, clockwise."""
        x0, y0, x1, y1 = box
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        ro = (x1 - x0) / 2
        ri = max(0.0, ro - w)
        if a1 - a0 < 0.5:
            return
        steps = max(2, int((a1 - a0) / 3))
        outer, inner = [], []
        for i in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * i / steps)
            outer.append(self.P(cx + ro * math.cos(a), cy + ro * math.sin(a)))
            inner.append(self.P(cx + ri * math.cos(a), cy + ri * math.sin(a)))
        pygame.draw.polygon(self.surf, col, outer + inner[::-1])

    def poly(self, pts, fill):
        pygame.draw.polygon(self.surf, fill, [self.P(x, y) for x, y in pts])

    def text(self, xy, value, font, col, anchor="mm"):
        size, bold = font[0], font[1]
        spec = (max(6, int(size * self.u)), bold) + tuple(font[2:])
        lines = str(value).split("\n")
        for i, part in enumerate(lines):
            image = render_text(part, spec, col)
            px, py = self.P(xy[0], xy[1] + i * size * 1.2)
            if anchor[0] == "l":
                px_ = px
            elif anchor[0] == "r":
                px_ = px - image.get_width()
            else:
                px_ = px - image.get_width() // 2
            self.surf.blit(image, (px_, py - image.get_height() // 2))

    def glow(self, amount=1.0):
        small = pygame.transform.smoothscale(self.surf, (self.w // 8, self.h // 8))
        big = pygame.transform.smoothscale(small, (self.w, self.h))
        self.surf.blit(big, (0, 0), special_flags=pygame.BLEND_RGB_ADD)

    def vgrad(self, fn):
        """Full-width vertical gradient; fn(t) gives the colour for t = 0..1."""
        for y in range(self.h):
            pygame.draw.line(self.surf, fn(y / float(self.h)), (0, y), (self.w, y))

    def finish(self):
        return pygame.transform.smoothscale(self.surf, (FW, FH))


def pop(size, bold=True):
    return (size, bold)


def mono(size):
    return (size, True, "mono")


def pol(cx, cy, r, deg):
    a = math.radians(deg - 90)
    return cx + r * math.cos(a), cy + r * math.sin(a)


# ---------------- weather helpers ----------------

def wx_cat(code):
    try:
        code = int(code)
    except Exception:
        return "pcloud"
    if code in (0, 1):
        return "clear"
    if code == 2:
        return "pcloud"
    if code == 3:
        return "cloud"
    if code in (45, 48):
        return "fog"
    if 51 <= code <= 67 or 80 <= code <= 82:
        return "rain"
    if 71 <= code <= 77 or code in (85, 86):
        return "snow"
    if code >= 95:
        return "storm"
    return "pcloud"


def tv(value, suffix="", digits=0):
    if value is None:
        return "--" + suffix
    return f"{value:.{digits}f}{suffix}"


def aqi_colour(a):
    if a is None:
        return (130, 130, 140)
    if a <= 50:
        return (0, 200, 90)
    if a <= 100:
        return (240, 200, 0)
    if a <= 150:
        return (255, 140, 0)
    if a <= 200:
        return (240, 60, 50)
    if a <= 300:
        return (170, 60, 200)
    return (150, 30, 60)


def aqi_name(a):
    if a is None:
        return "No data"
    for limit, label in ((50, "Good"), (100, "Moderate"), (150, "Unhealthy (some)"),
                         (200, "Unhealthy"), (300, "Very unhealthy")):
        if a <= limit:
            return label
    return "Hazardous"


def aqi_advice(a):
    if a is None:
        return "Waiting for air data"
    if a <= 50:
        return "Air is clean - enjoy outside"
    if a <= 100:
        return "Sensitive people go easy"
    if a <= 150:
        return "Limit long outdoor effort"
    if a <= 200:
        return "Wear a mask outside"
    return "Stay indoors if you can"


def compass_name(deg):
    if deg is None:
        return "--"
    names = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
    return names[int((deg + 22.5) // 45) % 8]


def hhmm_to_min(text):
    try:
        return int(text[11:13]) * 60 + int(text[14:16])
    except Exception:
        return None


def wx_get(now):
    d = weather_data

    def f(key):
        try:
            return float(d.get(key))
        except Exception:
            return None

    w = {
        "temp": f("temperature"), "hum": f("humidity"), "feels": f("feels"),
        "wind": f("wind"), "wdir": f("wdir"), "press": f("pressure"),
        "uv": f("uv"), "aqi": f("aqi"), "pm25": f("pm25"), "pm10": f("pm10"),
        "o3": f("o3"), "no2": f("no2"), "so2": f("so2"), "co": f("co"),
        "hi": f("hi"), "lo": f("lo"), "rain": f("rain"),
        "rise": d.get("rise"), "set": d.get("set"),
        "hours": d.get("hours") or [], "days": d.get("days") or [],
        "desc": str(d.get("description", "")), "cat": wx_cat(d.get("code", 2)),
    }
    w["T"] = tv(w["temp"], "°")
    w["TC"] = tv(w["temp"], "°C")
    w["AQ"] = tv(w["aqi"])
    w["AQN"] = aqi_name(w["aqi"])
    w["AQC"] = aqi_colour(w["aqi"])
    w["HUMs"] = tv(w["hum"], "%")
    w["WINDs"] = tv(w["wind"], " km/h")
    w["UVs"] = tv(w["uv"])
    minutes = now.hour * 60 + now.minute
    rise = w["rise"] if w["rise"] is not None else 6 * 60 + 30
    sset = w["set"] if w["set"] is not None else 18 * 60 + 15
    w["rise_m"], w["set_m"] = rise, sset
    w["night"] = not (rise <= minutes < sset)
    return w


def moon_phase(now):
    """0 = new moon, 0.5 = full moon (simple calculation)."""
    days = (now - datetime(2000, 1, 6, 18, 14)).total_seconds() / 86400.0
    return (days % 29.530588853) / 29.530588853


# ---------------- icons ----------------

def i_sun(c, x, y, r, col=(255, 196, 40), rays=True):
    if rays:
        for k in range(12):
            c.line([*pol(x, y, r * 1.3, k * 30), *pol(x, y, r * 1.75, k * 30)], col, max(2, r / 7))
    c.ell([x - r, y - r, x + r, y + r], fill=col)


def i_cloud(c, x, y, s, col=(235, 240, 248)):
    c.ell([x - 1.0 * s, y - .2 * s, x - .2 * s, y + .5 * s], fill=col)
    c.ell([x - .6 * s, y - .7 * s, x + .4 * s, y + .3 * s], fill=col)
    c.ell([x, y - .45 * s, x + .9 * s, y + .45 * s], fill=col)
    c.rect([x - .65 * s, y, x + .55 * s, y + .5 * s], fill=col)
    c.ell([x + .3 * s, y - .1 * s, x + 1.1 * s, y + .5 * s], fill=col)


def i_rain(c, x, y, s, col=(90, 170, 255), n=4):
    for k in range(n):
        c.line([x - .6 * s + k * .4 * s, y + .65 * s, x - .72 * s + k * .4 * s, y + 1.0 * s], col, max(2, s / 9))


def i_pcloud(c, x, y, s):
    i_sun(c, x - .35 * s, y - .45 * s, .45 * s, rays=False)
    i_cloud(c, x, y, s)


def i_moon(c, x, y, r, bg, col=(245, 240, 210)):
    c.ell([x - r, y - r, x + r, y + r], fill=col)
    c.ell([x - r + r * .55, y - r - r * .1, x + r + r * .55, y + r - r * .1], fill=bg)


def i_bolt(c, x, y, s, col=(255, 220, 40)):
    c.poly([(x + .2 * s, y - s), (x - .5 * s, y + .15 * s), (x - .05 * s, y + .15 * s),
            (x - .3 * s, y + s), (x + .5 * s, y - .2 * s), (x + .05 * s, y - .2 * s)], col)


def i_flake(c, x, y, r, col=(255, 255, 255)):
    for k in range(3):
        c.line([*pol(x, y, r, k * 60), *pol(x, y, r, k * 60 + 180)], col, 2)


def i_weather(c, cat, x, y, s, night=False, bg=(0, 0, 0)):
    """Small icon for a weather category, s = rough half size."""
    if cat == "clear":
        if night:
            i_moon(c, x, y, s * .8, bg)
        else:
            i_sun(c, x, y, s * .7, rays=s > 14)
    elif cat == "pcloud":
        i_pcloud(c, x + 3, y + 3, s)
    elif cat == "cloud":
        i_cloud(c, x, y, s, (190, 200, 220))
    elif cat == "fog":
        for k in range(3):
            c.line([x - s, y - s * .5 + k * s * .5, x + s, y - s * .5 + k * s * .5], (190, 195, 205), max(2, s / 6))
    elif cat == "rain":
        i_cloud(c, x, y - s * .2, s, (190, 200, 220))
        i_rain(c, x, y - s * .2, s)
    elif cat == "snow":
        i_cloud(c, x, y - s * .2, s, (190, 200, 220))
        i_flake(c, x - s * .3, y + s * .8, s * .25)
        i_flake(c, x + s * .4, y + s * .8, s * .25)
    else:
        i_cloud(c, x, y - s * .3, s, (110, 115, 140))
        i_bolt(c, x, y + s * .4, s * .6)


def date_short(now):
    return now.strftime("%a %d %b").upper()


def hh12(now):
    return now.hour % 12 or 12


def tm(now):
    return f"{hh12(now)}:{now.minute:02d}"


def tms(now):
    return f"{hh12(now)}:{now.minute:02d}:{now.second:02d}"


def hand_set(c, now, cx, cy, rh, rm, rs, col, scol, wh=5, wm=3.5):
    ha = (now.hour % 12 + now.minute / 60) * 30
    ma = (now.minute + now.second / 60) * 6
    sa = now.second * 6
    c.line([cx, cy, *pol(cx, cy, rh, ha)], col, wh)
    c.line([cx, cy, *pol(cx, cy, rm, ma)], col, wm)
    c.line([*pol(cx, cy, -14, sa), *pol(cx, cy, rs, sa)], scol, 1.5)
    c.ell([cx - 5, cy - 5, cx + 5, cy + 5], fill=scol)


# =========================================================
# THE 60 FACES
# =========================================================

# ---- 71-90: clock-style faces ----

@face2("Binary Dots", True)
def fx_binary(c, now, w):
    on, off = (0, 230, 255), (24, 34, 58)
    digits = [now.hour // 10, now.hour % 10, now.minute // 10, now.minute % 10, now.second // 10, now.second % 10]
    bits = [2, 4, 3, 4, 3, 4]
    xs = [70, 125, 200, 255, 330, 385]
    for dg, x, nb in zip(digits, xs, bits):
        for j, rv in enumerate([8, 4, 2, 1]):
            if rv >= (1 << nb):
                continue
            y = 80 + j * 42
            c.ell([x - 14, y - 14, x + 14, y + 14], fill=on if dg & rv else off)
    c.text((240, 35), "BINARY TIME", mono(14), (90, 120, 170))
    c.text((240, 296), tms(now), mono(13), (90, 120, 170))
    c.glow()


@face2("Word Clock")
def fx_words(c, now, w):
    grid = ["ITLISASTIME", "ACQUARTERDC", "TWENTYFIVEX", "HALFBTENFTO", "PASTERUNINE",
            "ONESIXTHREE", "FOURFIVETWO", "EIGHTELEVEN", "SEVENTWELVE", "TENSEOCLOCK"]
    hours = {1: (5, 0, 2), 2: (6, 8, 10), 3: (5, 6, 10), 4: (6, 0, 3), 5: (6, 4, 7), 6: (5, 3, 5),
             7: (8, 0, 4), 8: (7, 0, 4), 9: (4, 7, 10), 10: (9, 0, 2), 11: (7, 5, 10), 12: (8, 5, 10)}
    lit = {(0, 0), (0, 1), (0, 3), (0, 4)}

    def word(row, a, b):
        for i in range(a, b + 1):
            lit.add((row, i))

    step = now.minute // 5
    hour = now.hour % 12 or 12
    if step >= 7:
        hour = hour % 12 + 1
    if step == 0:
        word(9, 5, 10)
    if step in (1, 11):
        word(2, 6, 9)
    if step in (2, 10):
        word(3, 5, 7)
    if step in (3, 9):
        word(1, 2, 8)
    if step in (4, 8):
        word(2, 0, 5)
    if step in (5, 7):
        word(2, 0, 5)
        word(2, 6, 9)
    if step == 6:
        word(3, 0, 3)
    if 1 <= step <= 6:
        word(4, 0, 3)
    if step >= 7:
        word(3, 9, 10)
    word(*hours[hour])
    for r, row in enumerate(grid):
        for i, ch in enumerate(row):
            c.text((44 + i * 36.5, 28 + r * 28), ch, pop(17), (255, 190, 60) if (r, i) in lit else (52, 52, 58))
    c.glow()


@face2("Radar Sweep", True)
def fx_radar(c, now, w):
    c.surf.fill((2, 12, 6))
    cx, cy, R = 240, 160, 140
    for r in (35, 70, 105, 140):
        c.ell([cx - r, cy - r, cx + r, cy + r], out=(20, 110, 50), w=1)
    c.line([cx - R, cy, cx + R, cy], (20, 90, 45))
    c.line([cx, cy - R, cx, cy + R], (20, 90, 45))
    sa = now.second * 6
    for k in range(30):
        a = sa - k * 2 - 90
        c.arc([cx - R, cy - R, cx + R, cy + R], a - 2, a + 1, (0, int(210 * (1 - k / 30)), int(60 * (1 - k / 30))), R)
    c.line([cx, cy, *pol(cx, cy, R, sa)], (120, 255, 150), 2)
    for a, r, t in ((((now.hour % 12) + now.minute / 60) * 30, 70, str(hh12(now))), (now.minute * 6, 115, f"{now.minute:02d}")):
        x, y = pol(cx, cy, r, a)
        c.ell([x - 8, y - 8, x + 8, y + 8], fill=(150, 255, 170))
        c.text((x, y - 18), t, mono(13), (150, 255, 170))
    c.text((52, 30), tm(now), mono(26), (90, 230, 130))
    c.text((52, 56), w["TC"], mono(11), (40, 140, 70))
    c.text((430, 300), date_short(now), mono(14), (90, 230, 130))
    c.glow()


@face2("Orbit System", True)
def fx_orbit(c, now, w):
    c.surf.fill((6, 6, 20))
    cx, cy = 240, 160
    rnd = _random.Random(2)
    for _ in range(70):
        x, y = rnd.randint(0, 480), rnd.randint(0, 320)
        c.ell([x, y, x + 1.6, y + 1.6], fill=(200, 200, 255))
    for r in (50, 90, 130):
        c.ell([cx - r, cy - r, cx + r, cy + r], out=(50, 50, 100), w=1)
    c.ell([cx - 24, cy - 24, cx + 24, cy + 24], fill=(255, 190, 40))
    c.ell([cx - 34, cy - 34, cx + 34, cy + 34], out=(255, 150, 30), w=1)
    for r, a, sz, col, t in ((50, ((now.hour % 12) + now.minute / 60) * 30, 11, (90, 170, 255), str(hh12(now))),
                             (90, now.minute * 6, 14, (255, 110, 110), f"{now.minute:02d}"),
                             (130, now.second * 6, 11, (150, 255, 160), f"{now.second:02d}")):
        x, y = pol(cx, cy, r, a)
        c.ell([x - sz, y - sz, x + sz, y + sz], fill=col)
        c.text((x, y), t, pop(9), (10, 10, 30))
    c.text((240, 306), date_short(now), pop(11, False), (150, 150, 200))
    c.glow()


@face2("Liquid Fill")
def fx_liquid(c, now, w):
    c.surf.fill((10, 22, 40))
    cx, cy, R = 240, 160, 125
    frac = (now.hour * 60 + now.minute) / 1440.0
    top = cy + R - 2 * R * frac
    for layer, col, ph in ((0, (30, 120, 200), 0), (1, (50, 170, 230), 1.5)):
        x = cx - R + 1
        while x < cx + R:
            half = math.sqrt(max(0, R * R - (x - cx) ** 2))
            surface = top + 5 * math.sin(x / 22 + ph) + layer * 4
            y0 = max(surface, cy - half)
            if y0 < cy + half:
                c.line([x, y0, x, cy + half], col, 1.4)
            x += 1.0
    c.ell([cx - R, cy - R, cx + R, cy + R], out=(120, 200, 255), w=3)
    c.text((cx, cy - 10), tm(now), pop(54), (255, 255, 255))
    c.text((cx, cy + 38), f"{int(frac * 100)}% OF DAY", pop(12, False), (220, 240, 255))


@face2("Vinyl Record")
def fx_vinyl(c, now, w):
    c.surf.fill((30, 22, 18))
    cx, cy, R = 220, 160, 140
    c.ell([cx - R, cy - R, cx + R, cy + R], fill=(14, 14, 16))
    for r in range(60, R, 7):
        c.ell([cx - r, cy - r, cx + r, cy + r], out=(30, 30, 34), w=1)
    c.arc([cx - 110, cy - 110, cx + 110, cy + 110], 200, 250, (70, 70, 80), 3)
    c.ell([cx - 52, cy - 52, cx + 52, cy + 52], fill=(230, 90, 60))
    c.text((cx, cy - 8), tm(now), pop(24), (255, 240, 220))
    c.text((cx, cy + 16), "SIDE A", pop(9), (255, 220, 200))
    c.line([440, 40, 400, 50, 350, 150], (190, 190, 200), 5)
    c.rect([338, 148, 362, 172], fill=(150, 150, 160), r=3)
    c.ell([425, 25, 455, 55], fill=(110, 110, 120))
    c.text((440, 290), now.strftime("%a").upper(), pop(14), (200, 170, 150))


@face2("Activity Rings", True)
def fx_rings(c, now, w):
    c.surf.fill((0, 0, 0))
    cx, cy = 240, 160
    for r, pct, col in ((140, ((now.hour % 12) + now.minute / 60) / 12, (250, 40, 80)),
                        (112, now.minute / 60, (150, 255, 60)),
                        (84, now.second / 60, (40, 220, 230))):
        c.ell([cx - r, cy - r, cx + r, cy + r], out=tuple(v // 5 for v in col), w=20)
        c.arc([cx - r, cy - r, cx + r, cy + r], -90, -90 + 360 * max(0.01, pct), col, 20)
    c.text((cx, cy - 6), tm(now), pop(36), (255, 255, 255))
    c.text((cx, cy + 30), now.strftime("%a %d").upper(), pop(12, False), (160, 160, 160))


@face2("Neon Sign")
def fx_neon(c, now, w):
    c.surf.fill((26, 18, 20))
    for y in range(0, 320, 16):
        c.line([0, y, 480, y], (40, 28, 30), 1)
        for x in range((y // 16 % 2) * 24, 480, 48):
            c.line([x, y, x, y + 16], (40, 28, 30), 1)
    c.rect([40, 70, 440, 250], out=(255, 40, 150), w=5, r=30)
    c.text((240, 150), tm(now), pop(78), (255, 90, 190))
    c.text((240, 222), now.strftime("%A").lower() + " " + w["T"], pop(18, False), (70, 230, 255))
    c.glow()


@face2("Nixie Tubes", True)
def fx_nixie(c, now, w):
    c.surf.fill((24, 16, 10))
    for x, d in zip([60, 150, 255, 345], f"{hh12(now):02d}{now.minute:02d}"):
        c.rect([x - 35, 60, x + 35, 250], fill=(40, 22, 12), out=(110, 70, 40), w=2, r=30)
        for k in range(8):
            c.line([x - 24 + k * 6, 90, x - 24 + k * 6, 230], (70, 40, 22), 1)
        c.text((x, 155), d, pop(96), (255, 140, 40))
    on = now.second % 2 == 0
    for y in (130, 180):
        c.ell([234, y - 5, 244, y + 5], fill=(255, 130, 40) if on else (70, 40, 22))
    c.text((410, 160), f"{now.second:02d}", mono(34), (255, 120, 30))
    c.text((240, 295), "NIXIE  -  " + date_short(now), mono(12), (140, 90, 50))
    c.glow()


@face2("Speedometer", True)
def fx_speedo(c, now, w):
    c.surf.fill((12, 12, 14))
    cx, cy, R = 240, 190, 150
    c.arc([cx - R, cy - R, cx + R, cy + R], 150, 390, (50, 50, 56), 12)
    c.arc([cx - R, cy - R, cx + R, cy + R], 150, 150 + 240 * max(0.01, now.second / 60), (255, 70, 50), 12)
    for k in range(13):
        a = -120 + k * 20
        c.line([*pol(cx, cy, R - 16, a), *pol(cx, cy, R - 30, a)], (200, 200, 200), 2)
    a = -120 + 240 * now.second / 60
    c.line([*pol(cx, cy, R - 70, a), *pol(cx, cy, R - 24, a)], (255, 120, 40), 4)
    c.ell([cx - 10, cy - 10, cx + 10, cy + 10], fill=(60, 60, 66))
    c.text((cx, cy - 60), tm(now), mono(44), (240, 240, 240))
    c.text((cx, cy - 24), date_short(now), pop(11, False), (150, 150, 160))
    c.text((60, 40), "SEC", pop(12), (255, 100, 70))
    c.text((60, 62), f"{now.second:02d}", mono(26), (255, 255, 255))


@face2("Moon Phase")
def fx_moon(c, now, w):
    c.surf.fill((8, 10, 28))
    rnd = _random.Random(5)
    for _ in range(90):
        x, y = rnd.randint(0, 480), rnd.randint(0, 320)
        s = rnd.choice([1.2, 1.8, 2.4])
        c.ell([x, y, x + s, y + s], fill=(230, 230, 255))
    p = moon_phase(now)
    cx, cy, R = 350, 100, 52
    c.ell([cx - R, cy - R, cx + R, cy + R], fill=(34, 36, 56))
    phi = 2 * math.pi * p
    y = -R
    while y <= R:
        half = math.sqrt(max(0, R * R - y * y))
        xt = half * math.cos(phi)
        if p < .5:
            a, b = xt, half
        else:
            a, b = -half, -xt
        if b > a:
            c.line([cx + a, cy + y, cx + b, cy + y], (240, 236, 210), 1.6)
        y += 1.0
    names = ["New Moon", "Waxing Crescent", "First Quarter", "Waxing Gibbous", "Full Moon",
             "Waning Gibbous", "Last Quarter", "Waning Crescent"]
    c.text((150, 160), tm(now), pop(60), (240, 236, 220))
    c.text((150, 215), now.strftime("%A, %d %B"), pop(14, False), (170, 170, 210))
    c.text((350, 190), names[int(p * 8 + .5) % 8], pop(11, False), (170, 170, 210))
    c.glow()


@face2("Rainbow Arcs")
def fx_rainbow(c, now, w):
    c.surf.fill((250, 246, 238))
    cx, cy = 240, 250
    cols = [(240, 70, 70), (250, 150, 50), (250, 210, 60), (90, 190, 100), (70, 150, 230), (150, 100, 210)]
    frac = (now.hour * 60 + now.minute) / 1440.0
    for i, col in enumerate(cols):
        r = 210 - i * 20
        c.arc([cx - r, cy - r, cx + r, cy + r], 180, 360, tuple(int(v * .2 + 204) for v in col), 14)
        c.arc([cx - r, cy - r, cx + r, cy + r], 180, 180 + 180 * frac, col, 14)
    c.text((cx, 225), tm(now), pop(58), (60, 60, 70))
    c.text((cx, 285), date_short(now), pop(12, False), (130, 130, 140))


@face2("Matrix Rain", True)
def fx_matrix(c, now, w):
    c.surf.fill((0, 6, 2))
    rnd = _random.Random(8)
    chars = "01234567890"
    for x in range(8, 480, 18):
        n = rnd.randint(6, 14)
        y0 = rnd.randint(-60, 200) + (now.second * 6) % 120
        for k in range(n):
            col = (180, 255, 190) if k == n - 1 else (0, int(60 + 160 * k / n), 30)
            c.text((x, (y0 + k * 17) % 340 - 10), rnd.choice(chars), mono(14), col)
    c.rect([80, 105, 400, 215], fill=(0, 10, 4), out=(0, 200, 70), w=2, r=8)
    c.text((240, 160), tms(now), mono(54), (90, 255, 130))
    c.glow()


@face2("Roman Classic", True)
def fx_roman(c, now, w):
    c.surf.fill((30, 26, 22))
    cx, cy, R = 240, 160, 150
    c.ell([cx - R, cy - R, cx + R, cy + R], fill=(244, 236, 216), out=(190, 150, 70), w=6)
    for k, t in enumerate("XII I II III IV V VI VII VIII IX X XI".split()):
        x, y = pol(cx, cy, R - 26, k * 30)
        c.text((x, y), t, pop(15), (50, 40, 30))
    for k in range(60):
        c.line([*pol(cx, cy, R - 8, k * 6), *pol(cx, cy, R - 12 if k % 5 else R - 14, k * 6)], (120, 100, 70), 1)
    hand_set(c, now, cx, cy, 70, 105, 118, (160, 110, 30), (180, 40, 40), 6, 4)
    c.text((cx, cy + 55), "ROMA", pop(10), (120, 100, 70))


@face2("Giant Hour")
def fx_giant(c, now, w):
    c.surf.fill((255, 87, 51))
    c.text((190, 150), f"{hh12(now)}", pop(190), (255, 244, 230))
    c.text((395, 100), f"{now.minute:02d}", pop(60), (40, 20, 20))
    c.text((395, 160), "PM" if now.hour >= 12 else "AM", pop(30, False), (40, 20, 20))
    c.text((395, 215), now.strftime("%a").upper(), pop(18), (255, 244, 230))
    c.text((395, 242), now.strftime("%d %b").upper(), pop(14, False), (255, 244, 230))


@face2("Heartbeat ECG")
def fx_ecg(c, now, w):
    c.surf.fill((4, 10, 14))
    for x in range(0, 480, 24):
        c.line([x, 0, x, 320], (10, 30, 36))
    for y in range(0, 320, 24):
        c.line([0, y, 480, y], (10, 30, 36))
    pts = []
    x = 0
    while x < 480:
        pts += [x, 200, x + 30, 200, x + 38, 185, x + 46, 200, x + 60, 200, x + 66, 214, x + 74, 120,
                x + 84, 236, x + 92, 200, x + 120, 200, x + 135, 188, x + 150, 200]
        x += 150
    c.line(pts, (60, 255, 140), 2)
    c.glow()
    c.text((130, 70), tm(now), mono(60), (230, 255, 240))
    c.ell([352, 56, 370, 74], fill=(255, 70, 90))
    c.ell([366, 56, 384, 74], fill=(255, 70, 90))
    c.poly([(353, 68), (383, 68), (368, 90)], (255, 70, 90))
    c.text((415, 70), w["T"], pop(26), (255, 70, 90))
    c.text((415, 100), "TEMP", pop(10, False), (255, 120, 130))
    c.text((130, 280), date_short(now), mono(13), (60, 160, 110))


@face2("Sundial")
def fx_sundial(c, now, w):
    c.surf.fill((70, 52, 34))
    cx, cy, R = 240, 165, 118
    c.ell([cx - R, cy - R + 10, cx + R, cy + R + 10], fill=(224, 200, 150), out=(110, 80, 40), w=5)
    for h in range(7, 18):
        a = (h - 12) * 15
        x, y = pol(cx, cy + 60, R - 18, a)
        c.line([cx, cy + 60, x, y], (130, 100, 60), 1)
        c.text((x, y - 4), str(h), pop(12), (80, 50, 25))
    hour = now.hour + now.minute / 60
    a = max(-95, min(95, (hour - 12) * 15))
    x, y = pol(cx, cy + 60, R - 30, a)
    c.poly([(cx - 5, cy + 60), (cx + 5, cy + 60), (x, y)], (60, 40, 20))
    c.text((cx, 36), tm(now), pop(30), (240, 215, 170))
    c.text((cx, 305), "Tempus Fugit", pop(12), (200, 170, 120))


@face2("Calendar Card")
def fx_calendar(c, now, w):
    c.surf.fill((226, 230, 236))
    c.rect([90, 24, 390, 300], fill=(255, 255, 255), out=(200, 204, 212), w=2, r=18)
    c.rect([90, 24, 390, 92], fill=(220, 50, 60), r=18)
    c.rect([90, 70, 390, 92], fill=(220, 50, 60))
    for x in (140, 340):
        c.ell([x - 7, 14, x + 7, 28], fill=(60, 60, 70))
    c.text((240, 58), now.strftime("%B %Y").upper(), pop(20), (255, 255, 255))
    c.text((240, 170), str(now.day), pop(100), (40, 40, 50))
    c.text((240, 246), now.strftime("%A"), pop(20, False), (110, 110, 120))
    c.text((240, 276), tm(now), mono(22), (220, 50, 60))


@face2("Space HUD", True)
def fx_hud(c, now, w):
    c.surf.fill((4, 8, 16))
    col = (60, 200, 255)
    for x0, y0, dx, dy in ((14, 14, 1, 1), (466, 14, -1, 1), (14, 306, 1, -1), (466, 306, -1, -1)):
        c.line([x0, y0 + dy * 40, x0, y0, x0 + dx * 40, y0], col, 3)
    c.text((240, 130), tms(now), mono(58), (210, 245, 255))
    c.text((240, 185), f"DAY {now.timetuple().tm_yday} OF {366 if now.year % 4 == 0 else 365}", mono(12), (60, 150, 200))
    c.text((240, 50), date_short(now), mono(12), col)
    sod = (now.hour * 3600 + now.minute * 60 + now.second) / 86400.0
    wk = (now.weekday() + sod) / 7.0
    mo = (now.day - 1 + sod) / 30.0
    yr = (now.timetuple().tm_yday - 1) / 365.0
    for i, (n, v) in enumerate((("DAY", sod), ("WEEK", wk), ("MONTH", mo), ("YEAR", yr))):
        x = 70 + i * 90
        c.text((x + 20, 240), n, mono(11), (60, 150, 200))
        c.rect([x, 252, x + 80, 262], out=col, w=1)
        c.rect([x + 2, 254, x + 2 + 76 * min(1, v), 260], fill=col)
    c.glow()


@face2("Ocean Waves")
def fx_ocean(c, now, w):
    c.vgrad(lambda t: (int(255 - 30 * min(1, t * 1.9)), int(120 + 40 * min(1, t * 1.9)), int(100 + 60 * min(1, t * 1.9))))
    c.ell([190, 70, 290, 170], fill=(255, 235, 170))
    for i, col in enumerate([(40, 120, 170), (30, 95, 150), (20, 70, 125), (12, 48, 95)]):
        pts = [(x, 185 + i * 34 + 7 * math.sin(x / 28 + i * 1.4)) for x in range(-100, 581, 6)]
        c.poly(pts + [(580, 320), (-100, 320)], col)
    c.text((240, 40), tm(now), pop(46), (255, 255, 255))
    c.text((240, 296), date_short(now), pop(12), (190, 225, 245))


# ---- 91-130: weather and air-quality faces ----

@face2("Split Card")
def fx_split(c, now, w):
    c.surf.fill((16, 18, 26))
    c.rect([250, 20, 462, 300], fill=(30, 36, 52), r=18)
    c.text((130, 150), tm(now), pop(52), (255, 255, 255))
    c.text((130, 205), date_short(now), pop(13, False), (150, 160, 190))
    i_weather(c, w["cat"], 355, 90, 40, w["night"], (30, 36, 52))
    c.text((356, 170), w["TC"], pop(40), (255, 255, 255))
    c.text((356, 208), w["desc"][:22], pop(12, False), (170, 180, 210))
    c.rect([270, 235, 442, 275], fill=w["AQC"], r=10)
    c.text((356, 255), f"AQI {w['AQ']} - {w['AQN']}", pop(14), (20, 20, 20))


@face2("Sky Window")
def fx_sky(c, now, w):
    night = w["night"]
    c.vgrad(lambda t: (int(10 + 20 * t), int(14 + 30 * t), int(40 + 50 * t)) if night else (int(90 + 120 * t), int(160 + 60 * t), int(240 + 10 * t)))
    if night:
        i_moon(c, 390, 70, 34, (20, 28, 60))
    else:
        i_sun(c, 390, 70, 34)
    i_cloud(c, 110, 230, 70, (150, 156, 176) if night else (255, 255, 255))
    i_cloud(c, 380, 250, 55, (130, 136, 156) if night else (245, 248, 255))
    c.text((200, 100), tm(now), pop(66), (255, 255, 255))
    c.text((200, 160), f"{w['T']} - {w['desc']} - AQI {w['AQ']}", pop(15, False), (255, 255, 255))


@face2("AQI Ring")
def fx_aqiring(c, now, w):
    c.surf.fill((12, 12, 16))
    cx, cy, R = 240, 160, 135
    c.arc([cx - R, cy - R, cx + R, cy + R], 135, 405, (40, 40, 48), 18)
    for i, col in enumerate([(0, 200, 90), (240, 200, 0), (255, 140, 0), (240, 60, 50), (170, 60, 200)]):
        c.arc([cx - R, cy - R, cx + R, cy + R], 135 + i * 54, 135 + i * 54 + 50, col, 18)
    a = w["aqi"] if w["aqi"] is not None else 0
    x, y = pol(cx, cy, R - 9, 135 + 90 + 270 * min(a, 300) / 300)
    c.ell([x - 11, y - 11, x + 11, y + 11], fill=(255, 255, 255), out=(0, 0, 0), w=3)
    c.text((cx, cy - 30), tm(now), pop(46), (255, 255, 255))
    c.text((cx, cy + 14), f"AQI {w['AQ']}", pop(24), w["AQC"])
    c.text((cx, cy + 42), w["AQN"], pop(12, False), (170, 170, 180))


@face2("Forecast Strip")
def fx_strip(c, now, w):
    c.surf.fill((18, 24, 40))
    c.text((240, 70), tm(now), pop(72), (255, 255, 255))
    c.text((240, 128), f"{w['TC']}  -  {w['desc']}  -  AQI {w['AQ']}", pop(14, False), (170, 190, 230))
    hours = w["hours"][:5]
    for i in range(5):
        x = 58 + i * 91
        c.rect([x - 40, 170, x + 40, 300], fill=(28, 38, 62), r=12)
        if i < len(hours):
            h = hours[i]
            c.text((x, 188), h["label"], pop(11), (150, 170, 210))
            i_weather(c, h["cat"], x, 232, 17, h.get("night", False), (28, 38, 62))
            c.text((x, 282), tv(h["temp"], "°"), pop(15), (255, 255, 255))
        else:
            c.text((x, 235), "--", pop(15), (150, 170, 210))


@face2("Thermometer")
def fx_thermo(c, now, w):
    c.surf.fill((244, 240, 232))
    c.rect([70, 30, 100, 240], fill=(215, 210, 200), r=15)
    c.ell([52, 215, 118, 281], fill=(235, 70, 60))
    t = w["temp"] if w["temp"] is not None else 20
    top = 230 - max(0, min(1, (t + 5) / 50)) * 190
    c.rect([78, top, 92, 230], fill=(235, 70, 60))
    for k in range(8):
        c.line([108, 50 + k * 25, 122, 50 + k * 25], (120, 110, 100), 2)
    c.text((140, 52), "40", pop(10), (120, 110, 100))
    c.text((140, 152), "20", pop(10), (120, 110, 100))
    c.text((300, 120), tm(now), pop(60), (40, 36, 34))
    c.text((300, 180), f"{w['TC']} - feels {tv(w['feels'], '°')}", pop(16, False), (110, 100, 90))
    c.text((300, 225), f"AQI {w['AQ']}", pop(18), w["AQC"])
    c.text((300, 255), f"Hi {tv(w['hi'], '°')}  Lo {tv(w['lo'], '°')}", pop(13, False), (110, 100, 90))


@face2("Analog Complications", True)
def fx_compl(c, now, w):
    c.surf.fill((20, 22, 28))
    cx, cy, R = 240, 160, 150
    c.ell([cx - R, cy - R, cx + R, cy + R], fill=(32, 36, 46), out=(90, 96, 110), w=3)
    for k in range(12):
        c.line([*pol(cx, cy, R - 6, k * 30), *pol(cx, cy, R - 16, k * 30)], (220, 220, 230), 3)
    for x, y, t, u, col in ((cx, cy - 62, w["T"], "TEMP", (255, 170, 60)), (cx + 68, cy, w["AQ"], "AQI", w["AQC"]),
                            (cx, cy + 62, w["HUMs"], "HUM", (90, 180, 255)), (cx - 68, cy, tv(w["wind"]), "WIND", (150, 230, 150))):
        c.ell([x - 27, y - 27, x + 27, y + 27], fill=(20, 22, 28), out=col, w=2)
        c.text((x, y - 3), t, pop(13), (255, 255, 255))
        c.text((x, y + 14), u, pop(7), col)
    hand_set(c, now, cx, cy, 70, 100, 118, (240, 240, 250), (255, 90, 60))


@face2("Rainy Window")
def fx_rainy(c, now, w):
    c.surf.fill((22, 32, 48))
    rnd = _random.Random(4)
    for _ in range(90):
        x, y, l = rnd.randint(0, 480), rnd.randint(0, 320), rnd.randint(10, 30)
        c.line([x, y, x - 3, y + l], (90, 130, 180), 1)
    for _ in range(14):
        x, y, r = rnd.randint(10, 470), rnd.randint(10, 310), rnd.randint(3, 7)
        c.ell([x - r, y - r, x + r, y + r], out=(150, 190, 230), w=1)
    i_cloud(c, 110, 70, 44, (120, 135, 160))
    c.text((300, 120), tm(now), pop(62), (240, 246, 255))
    c.text((300, 175), f"{w['desc']} - {w['T']}", pop(16, False), (160, 190, 230))
    c.text((300, 205), f"Rain chance {tv(w['rain'], '%')}", pop(13, False), (110, 150, 200))


@face2("Snow Globe")
def fx_snow(c, now, w):
    c.surf.fill((20, 26, 50))
    cx, cy, R = 240, 150, 128
    c.ell([cx - R, cy - R, cx + R, cy + R], fill=(120, 160, 220), out=(220, 235, 255), w=4)
    rnd = _random.Random(9)
    for _ in range(60):
        a, r = rnd.random() * 360, rnd.random() * R * .9
        x, y = pol(cx, cy, r, a)
        c.ell([x - 2, y - 2, x + 2, y + 2], fill=(255, 255, 255))
    c.poly([(cx - R * .8, cy + 80), (cx, cy + 40), (cx + R * .8, cy + 80), (cx + 90, cy + 110), (cx - 90, cy + 110)], (240, 246, 255))
    c.text((cx, cy - 25), tm(now), pop(48), (255, 255, 255))
    c.rect([cx - 70, cy + 2, cx + 70, cy + 24], fill=(120, 160, 220), r=8)
    c.text((cx, cy + 13), f"{w['TC']} - {w['desc'][:14]}", pop(13), (255, 255, 255))
    c.rect([cx - 80, 285, cx + 80, 312], fill=(90, 60, 40), r=8)
    c.text((cx, 298), date_short(now), pop(11), (240, 220, 190))


@face2("Sun Arc")
def fx_sunarc(c, now, w):
    c.vgrad(lambda t: (255, int(215 - 70 * t), int(150 - 40 * t)))
    cx, cy, R = 240, 250, 190
    c.arc([cx - R, cy - R, cx + R, cy + R], 180, 360, (255, 255, 255), 3)
    minutes = now.hour * 60 + now.minute
    frac = max(0, min(1, (minutes - w["rise_m"]) / max(1, w["set_m"] - w["rise_m"])))
    a = math.radians(180 + 180 * frac)
    i_sun(c, cx + R * math.cos(a), cy + R * math.sin(a), 17)
    c.line([30, 250, 450, 250], (120, 70, 40), 2)
    c.text((60, 270), f"{w['rise_m'] // 60:02d}:{w['rise_m'] % 60:02d}\nSUNRISE", pop(10), (120, 70, 40))
    c.text((420, 270), f"{w['set_m'] // 60:02d}:{w['set_m'] % 60:02d}\nSUNSET", pop(10), (120, 70, 40))
    c.text((240, 180), tm(now), pop(58), (90, 40, 20))
    c.text((240, 226), f"{w['T']} - AQI {w['AQ']}", pop(15, False), (120, 70, 40))


@face2("Traffic Light AQI")
def fx_traffic(c, now, w):
    c.surf.fill((20, 20, 24))
    c.rect([40, 20, 150, 300], fill=(36, 36, 42), r=30)
    a = w["aqi"] if w["aqi"] is not None else 75
    active = 2 if a <= 50 else 1 if a <= 100 else 0
    for k, col in enumerate(((240, 60, 50), (240, 200, 0), (0, 200, 90))):
        y = 80 + k * 70
        c.ell([68, y - 26, 122, y + 28], fill=col if k == active else tuple(v // 6 for v in col))
    c.glow()
    c.text((300, 100), tm(now), pop(62), (255, 255, 255))
    c.text((300, 160), f"AQI {w['AQ']} - {w['AQN']}", pop(18), w["AQC"])
    c.text((300, 198), aqi_advice(w["aqi"]), pop(12, False), (150, 150, 160))
    c.text((300, 262), f"{w['TC']} - {w['HUMs']} humidity", pop(14), (200, 200, 210))


@face2("Pollutant Bars")
def fx_pollutants(c, now, w):
    c.surf.fill((14, 18, 22))
    c.text((110, 50), tm(now), pop(46), (255, 255, 255))
    c.text((110, 92), f"AQI {w['AQ']}", pop(20), w["AQC"])
    c.text((110, 118), f"{w['T']} {w['desc'][:12]}", pop(12, False), (150, 160, 170))
    for n, (name, v, mx) in enumerate((("PM2.5", w["pm25"], 120), ("PM10", w["pm10"], 200), ("O3", w["o3"], 150),
                                      ("NO2", w["no2"], 100), ("SO2", w["so2"], 80), ("CO", w["co"], 10000))):
        y = 45 + n * 42
        c.text((240, y), name, pop(12), (170, 180, 190), "lm")
        c.rect([300, y - 8, 455, y + 8], fill=(34, 40, 46), r=8)
        if v is not None:
            share = max(0.02, min(1, v / mx))
            c.rect([300, y - 8, 300 + 155 * share, y + 8], fill=aqi_colour(40 + share * 140), r=8)


@face2("Wind Compass")
def fx_compass(c, now, w):
    c.surf.fill((16, 28, 34))
    cx, cy, R = 140, 160, 110
    c.ell([cx - R, cy - R, cx + R, cy + R], out=(90, 150, 160), w=3)
    for k in range(36):
        c.line([*pol(cx, cy, R, k * 10), *pol(cx, cy, R - (10 if k % 9 == 0 else 5), k * 10)], (150, 200, 210), 2)
    for t, a in (("N", 0), ("E", 90), ("S", 180), ("W", 270)):
        x, y = pol(cx, cy, R - 24, a)
        c.text((x, y), t, pop(15), (255, 255, 255))
    d = w["wdir"] if w["wdir"] is not None else 0
    x, y = pol(cx, cy, 70, d)
    x2, y2 = pol(cx, cy, -50, d)
    c.line([x2, y2, x, y], (255, 150, 60), 5)
    c.ell([x - 7, y - 7, x + 7, y + 7], fill=(255, 150, 60))
    c.text((350, 100), tm(now), pop(56), (255, 255, 255))
    c.text((350, 158), f"{compass_name(w['wdir'])} {w['WINDs']}", pop(20), (255, 170, 80))
    c.text((350, 192), "wind direction", pop(13, False), (140, 190, 200))
    c.text((350, 235), f"{w['T']} - AQI {w['AQ']}", pop(14, False), (180, 210, 220))


@face2("Humidity Drop")
def fx_drop(c, now, w):
    c.surf.fill((236, 246, 252))
    cx, cy, R = 130, 165, 78
    oy = cy + 32
    hum = (w["hum"] if w["hum"] is not None else 50) / 100.0
    level = oy + R - 2 * R * hum
    tear = [(cx, cy - 115)] + [(cx + R * math.cos(math.radians(a)), oy + R * math.sin(math.radians(a))) for a in range(-35, 216, 5)]
    c.poly(tear, (205, 228, 245))
    y = level
    while y < oy + R:
        if y < oy:
            half = (y - (cy - 115)) / (oy - (cy - 115)) * R * .86
        else:
            half = math.sqrt(max(0, R * R - (y - oy) ** 2))
        c.line([cx - half, y, cx + half, y], (60, 150, 230), 1.4)
        y += 1.0
    c.line([p for pt in tear + [tear[0]] for p in pt], (60, 150, 230), 3)
    c.text((cx, cy + 68), w["HUMs"], pop(30), (255, 255, 255))
    c.text((330, 100), tm(now), pop(58), (30, 50, 70))
    c.text((330, 158), "Humidity", pop(15, False), (90, 120, 150))
    c.text((330, 196), f"{w['T']} - AQI {w['AQ']}", pop(16), (30, 50, 70))


@face2("UV Meter")
def fx_uv(c, now, w):
    c.surf.fill((255, 248, 225))
    c.text((240, 52), tm(now), pop(54), (60, 40, 10))
    for x in range(40, 441, 3):
        t = (x - 40) / 400.0
        c.line([x, 130, x, 160], (int(80 + 170 * min(1, t * 2)), int(200 - 130 * max(0, t - .4)), int(60 - 30 * t)), 3)
    uv = w["uv"] if w["uv"] is not None else 0
    x = 40 + 400 * min(uv, 11) / 11.0
    c.poly([(x - 9, 115), (x + 9, 115), (x, 135)], (60, 40, 10))
    c.text((x, 98), f"UV {w['UVs']}", pop(15), (60, 40, 10))
    for i, t in enumerate(["Low", "Mod", "High", "V.High", "Extreme"]):
        c.text((80 + i * 80, 178), t, pop(10, False), (120, 90, 40))
    tip = "Low - safe outside" if uv < 3 else "Moderate - cover up" if uv < 6 else "High UV - wear sunscreen" if uv < 8 else "Very high - avoid midday sun"
    c.text((240, 235), tip, pop(17), (200, 80, 20))
    c.text((240, 270), f"{w['T']} - AQI {w['AQ']}", pop(14, False), (120, 90, 40))


@face2("Terminal Weather", True)
def fx_terminal(c, now, w):
    c.surf.fill((12, 14, 18))
    c.rect([20, 20, 460, 300], fill=(20, 24, 30), out=(60, 70, 80), w=2, r=10)
    c.rect([20, 20, 460, 46], fill=(40, 46, 56), r=10)
    for i, col in enumerate(((255, 95, 86), (255, 189, 46), (39, 201, 63))):
        c.ell([36 + i * 20, 28, 48 + i * 20, 40], fill=col)
    bar = "#" * min(6, int((w["aqi"] or 0) / 50) + 1) + "-" * (6 - min(6, int((w["aqi"] or 0) / 50) + 1))
    lines = (("$ deskos --now", (120, 255, 150)), (f"time    {tms(now)}", (230, 230, 230)),
             (f"date    {now.strftime('%a %d %b')}", (230, 230, 230)), (f"temp    {w['TC']}  {w['desc'][:16].lower()}", (255, 190, 90)),
             (f"humid   {w['HUMs']}  wind {w['WINDs']}", (110, 190, 255)), (f"aqi     {w['AQ']}  [{bar}] {w['AQN'].lower()}", (240, 200, 0)),
             (f"uv      {w['UVs']}", (255, 140, 60)), ("$ _" if now.second % 2 else "$", (120, 255, 150)))
    for j, (t, col) in enumerate(lines):
        c.text((40, 66 + j * 28), t, mono(16), col, "lm")


@face2("Pixel Weather")
def fx_pixelw(c, now, w):
    c.surf.fill((110, 190, 255) if not w["night"] else (20, 26, 60))
    px = 12

    def blk(x, y, ww, hh, col):
        c.rect([x * px, y * px, (x + ww) * px, (y + hh) * px], fill=col)

    sun_col = (255, 220, 60) if not w["night"] else (240, 240, 210)
    blk(28, 3, 6, 6, sun_col)
    blk(26, 5, 10, 2, sun_col)
    blk(29, 2, 4, 8, sun_col)
    for x, y in ((3, 12), (20, 15)):
        blk(x, y, 10, 2, (255, 255, 255))
        blk(x + 2, y - 1, 6, 1, (255, 255, 255))
        blk(x + 1, y + 2, 8, 1, (235, 240, 250))
    blk(-10, 21, 60, 6, (90, 180, 90))
    blk(-10, 24, 60, 3, (130, 90, 50))
    ink = (30, 40, 90) if not w["night"] else (230, 235, 255)
    c.text((150, 60), tm(now), mono(56), ink)
    c.text((150, 110), f"{w['TC']}  AQI {w['AQ']}", mono(18), ink)


@face2("LCD Weather")
def fx_lcd(c, now, w):
    c.surf.fill((150, 170, 120))
    ink = (30, 40, 25)
    c.rect([14, 14, 466, 306], out=ink, w=3)
    c.text((240, 95), tm(now), mono(84), ink)
    c.line([20, 160, 460, 160], ink, 2)
    i_weather(c, w["cat"], 70, 225, 22, w["night"], (150, 170, 120))
    c.text((150, 215), w["TC"], mono(34), ink, "lm")
    c.text((150, 250), f"HUM {w['HUMs']}", mono(15), ink, "lm")
    c.text((340, 215), f"AQI {w['AQ']}", mono(30), ink)
    c.text((340, 250), w["AQN"].upper(), mono(15), ink)
    c.text((240, 290), date_short(now), mono(12), ink)


@face2("Dashboard Tiles")
def fx_tiles(c, now, w):
    c.surf.fill((14, 16, 22))
    tiles = (("TIME", tm(now), (255, 255, 255), (36, 44, 66)), ("TEMP", w["TC"], (255, 190, 80), (54, 40, 24)),
             ("AQI", w["AQ"], w["AQC"], (44, 44, 20)), ("HUMIDITY", w["HUMs"], (110, 190, 255), (22, 40, 60)),
             ("WIND", w["WINDs"], (140, 230, 170), (22, 52, 40)), ("UV", w["UVs"], (255, 130, 70), (58, 32, 22)))
    for n, (lab, v, col, bg) in enumerate(tiles):
        x, y = 14 + (n % 3) * 155, 14 + (n // 3) * 150
        c.rect([x, y, x + 148, y + 142], fill=bg, r=16)
        c.text((x + 74, y + 30), lab, pop(11), col)
        c.text((x + 74, y + 84), v, pop(26 if len(v) < 6 else 20), (255, 255, 255))


@face2("Giant Temperature")
def fx_gianttemp(c, now, w):
    c.surf.fill((255, 140, 50))
    value = "--" if w["temp"] is None else f"{w['temp']:.0f}"
    c.text((220, 160), value, pop(200 if len(value) < 3 else 150), (255, 255, 255))
    c.text((385, 95), "°C", pop(44), (255, 240, 220))
    i_weather(c, w["cat"], 410, 230, 22, w["night"], (255, 140, 50))
    c.text((60, 36), f"{tm(now)}  {now.strftime('%a').upper()}", pop(18), (255, 240, 220), "lm")
    c.text((60, 298), f"AQI {w['AQ']} - Humid {w['HUMs']}", pop(14, False), (255, 240, 220), "lm")


@face2("Cloud Parade")
def fx_cloudp(c, now, w):
    c.surf.fill((120, 176, 235))
    i_cloud(c, 90, 70, 50, (255, 255, 255))
    i_cloud(c, 400, 60, 40, (240, 246, 255))
    i_cloud(c, 60, 270, 45, (235, 242, 252))
    i_cloud(c, 240, 160, 150, (255, 255, 255))
    c.text((235, 150), tm(now), pop(52), (60, 90, 140))
    c.text((235, 196), f"{w['T']}  AQI {w['AQ']}", pop(15, False), (90, 120, 170))
    c.text((420, 280), w["desc"][:14], pop(14), (255, 255, 255))


@face2("Storm Bolt")
def fx_storm(c, now, w):
    c.surf.fill((16, 16, 28))
    i_cloud(c, 110, 80, 70, (60, 64, 86))
    i_cloud(c, 330, 60, 50, (50, 54, 74))
    i_bolt(c, 120, 150, 60)
    c.glow()
    rnd = _random.Random(3)
    for _ in range(40):
        x, y = rnd.randint(200, 480), rnd.randint(120, 320)
        c.line([x, y, x - 5, y + 16], (90, 120, 170), 1)
    c.text((330, 170), tm(now), pop(54), (255, 255, 255))
    c.text((330, 222), f"{w['desc'][:18]} - {w['T']}", pop(14, False), (255, 220, 60))
    c.text((330, 250), f"AQI {w['AQ']}", pop(11, False), (150, 160, 190))


@face2("Sunny Day")
def fx_sunny(c, now, w):
    c.surf.fill((100, 190, 250))
    i_sun(c, 240, 160, 96, (255, 205, 50))
    c.ell([160, 80, 320, 240], fill=(255, 215, 80))
    c.text((240, 150), tm(now), pop(46), (150, 70, 0))
    c.text((240, 196), f"{w['T']} {w['desc'][:12]}", pop(15, False), (150, 70, 0))
    c.text((60, 296), f"AQI {w['AQ']}", pop(13), (255, 255, 255))
    c.text((420, 296), f"UV {w['UVs']}", pop(13), (255, 255, 255))


@face2("Moonlit Night")
def fx_night(c, now, w):
    c.surf.fill((8, 10, 30))
    rnd = _random.Random(7)
    for _ in range(80):
        x, y = rnd.randint(0, 480), rnd.randint(0, 320)
        c.ell([x, y, x + 2.4, y + 2.4], fill=(230, 230, 255))
    i_moon(c, 380, 90, 48, (8, 10, 30))
    c.glow()
    c.text((150, 130), tm(now), pop(64), (230, 235, 255))
    c.text((150, 190), f"{w['desc'][:14]} - {w['T']}", pop(15, False), (150, 160, 210))
    c.text((150, 222), f"AQI {w['AQ']} - {w['AQN']}", pop(13, False), (110, 120, 170))


@face2("Haze Fog")
def fx_haze(c, now, w):
    c.vgrad(lambda t: (int(200 - 60 * t), int(196 - 60 * t), int(190 - 60 * t)))
    c.text((240, 120), tm(now), pop(76), (250, 248, 244))
    c.text((240, 190), f"{w['AQN'].upper()} - AQI {w['AQ']}", pop(20), (110, 40, 30))
    c.text((240, 226), aqi_advice(w["aqi"]), pop(14, False), (90, 80, 76))
    c.text((240, 280), f"{w['T']} - humidity {w['HUMs']}", pop(13, False), (250, 248, 244))


@face2("Air Mood Face")
def fx_mood(c, now, w):
    c.surf.fill((250, 240, 200))
    cx, cy, R = 130, 160, 100
    c.ell([cx - R, cy - R, cx + R, cy + R], fill=(255, 200, 60), out=(200, 140, 20), w=4)
    for dx in (-35, 35):
        c.ell([cx + dx - 9, cy - 35, cx + dx + 9, cy - 5], fill=(60, 40, 10))
    a = w["aqi"] if w["aqi"] is not None else 75
    if a <= 50:
        pts = [(cx + dx, cy + 35 + 18 * math.sin(math.pi * (dx + 40) / 80)) for dx in range(-40, 41, 4)]
        c.line([p for pt in pts for p in pt], (60, 40, 10), 6)
        msg = "Fresh air today"
    elif a <= 100:
        c.line([cx - 35, cy + 45, cx + 35, cy + 45], (60, 40, 10), 6)
        msg = "Meh air today"
    else:
        pts = [(cx + dx, cy + 62 - 18 * math.sin(math.pi * (dx + 40) / 80)) for dx in range(-40, 41, 4)]
        c.line([p for pt in pts for p in pt], (60, 40, 10), 6)
        msg = "Bad air today"
    c.text((340, 90), tm(now), pop(56), (70, 50, 10))
    c.text((340, 150), msg, pop(18), (140, 90, 10))
    c.text((340, 182), f"AQI {w['AQ']} - {w['TC']}", pop(15, False), (140, 90, 10))
    c.rect([260, 215, 420, 245], fill=w["AQC"], r=14)
    c.text((340, 230), w["AQN"].upper(), pop(13), (30, 30, 30))


@face2("Mask Alert")
def fx_mask(c, now, w):
    a = w["aqi"] if w["aqi"] is not None else 0
    bad = a > 150
    c.surf.fill((50, 12, 14) if bad else (14, 30, 24))
    c.rect([-100, 0, 580, 70], fill=(220, 50, 40) if bad else (30, 140, 90))
    c.text((240, 35), f"{'AIR ALERT' if bad else 'AIR OK'}  AQI {w['AQ']}", pop(24), (255, 255, 255))
    c.rect([40, 110, 160, 200], fill=(245, 245, 245), r=40)
    c.line([40, 150, 10, 140], (245, 245, 245), 4)
    c.line([160, 150, 190, 140], (245, 245, 245), 4)
    for k in range(3):
        c.line([60, 135 + k * 14, 140, 135 + k * 14], (190, 190, 200), 2)
    c.text((320, 140), tm(now), pop(56), (255, 255, 255))
    c.text((320, 198), aqi_advice(w["aqi"]), pop(15), (255, 190, 170) if bad else (170, 235, 200))
    c.text((240, 280), f"{w['TC']} - PM2.5 {tv(w['pm25'])}", pop(13, False), (220, 150, 140) if bad else (140, 200, 170))


@face2("Rain Radar Map")
def fx_radar_map(c, now, w):
    c.surf.fill((20, 34, 32))
    for k in range(0, 480, 40):
        c.line([k, 0, k, 320], (34, 56, 52))
    for k in range(0, 320, 40):
        c.line([0, k, 480, k], (34, 56, 52))
    c.line([0, 240, 200, 200, 330, 260, 480, 210], (60, 90, 86), 3)
    p = w["rain"] if w["rain"] is not None else 0
    for x, y, r, col in ((120, 110, 60, (60, 140, 255)), (110, 100, 34, (60, 220, 120)), (330, 150, 50, (60, 140, 255)),
                         (340, 150, 22, (250, 230, 60)), (350, 155, 10, (250, 60, 60))):
        if p >= 30 or col == (60, 140, 255) and p >= 10:
            c.ell([x - r, y - r, x + r, y + r], fill=col)
    c.ell([236, 156, 244, 164], fill=(255, 255, 255))
    c.text((240, 146), "YOU", pop(8), (255, 255, 255))
    c.rect([20, 226, 230, 300], fill=(12, 22, 20), r=10)
    c.text((125, 254), tm(now), pop(34), (255, 255, 255))
    c.text((125, 284), f"Rain chance {tv(w['rain'], '%')}", pop(11, False), (110, 190, 255))


@face2("Temperature Graph")
def fx_tgraph(c, now, w):
    c.surf.fill((18, 22, 34))
    c.text((30, 40), tm(now), pop(40), (255, 255, 255), "lm")
    c.text((450, 40), f"{w['T']} - AQI {w['AQ']}", pop(16), (255, 190, 100), "rm")
    hours = w["hours"]
    series = [h["temp"] for h in hours[:12] if h.get("temp") is not None]
    if len(series) >= 2:
        lo, hi = min(series), max(series)
        span = max(4, hi - lo)
        step = 400.0 / (len(series) - 1)
        pts = []
        for i, v in enumerate(series):
            pts += [40 + i * step, 270 - (v - lo) / span * 150]
        c.poly([(40, 290)] + [(pts[k], pts[k + 1]) for k in range(0, len(pts), 2)] + [(40 + 400, 290)], (40, 60, 100))
        c.line(pts, (255, 190, 100), 3)
        c.line([40, 100, 40, 290], (255, 255, 255), 1)
        c.ell([34, pts[1] - 6, 46, pts[1] + 6], fill=(255, 255, 255))
        for i in range(0, len(series), 3):
            c.text((40 + i * step, 303), hours[i]["label"], pop(9, False), (130, 140, 170))
            c.text((40 + i * step, 262 - (series[i] - lo) / span * 150 - 16), f"{series[i]:.0f}°", pop(10), (255, 210, 150))
    else:
        c.text((240, 190), "Waiting for forecast", pop(15, False), (130, 140, 170))


@face2("Rain Chance Bars")
def fx_rainbars(c, now, w):
    c.surf.fill((14, 24, 40))
    c.text((240, 50), tm(now), pop(50), (255, 255, 255))
    c.text((240, 92), "Chance of rain", pop(13, False), (120, 160, 220))
    hours = w["hours"][:6]
    for i in range(6):
        x = 60 + i * 72
        c.rect([x - 20, 150, x + 20, 290], fill=(26, 40, 66), r=8)
        if i < len(hours) and hours[i].get("prob") is not None:
            v = hours[i]["prob"]
            hgt = max(3, 140 * v / 100.0)
            c.rect([x - 20, 290 - hgt, x + 20, 290], fill=(70, 150, 255), r=8)
            c.text((x, 290 - hgt - 12), f"{v:.0f}%", pop(11), (255, 255, 255))
            c.text((x, 306), hours[i]["label"], pop(10, False), (130, 150, 190))


@face2("Barometer")
def fx_baro(c, now, w):
    c.surf.fill((40, 30, 22))
    cx, cy, R = 190, 165, 130
    c.ell([cx - R, cy - R, cx + R, cy + R], fill=(240, 230, 205), out=(170, 130, 60), w=8)
    for i, t in enumerate(["STORM", "RAIN", "CHANGE", "FAIR", "DRY"]):
        x, y = pol(cx, cy, R - 34, -80 + i * 40)
        c.text((x, y), t, pop(9), (80, 60, 30))
    for k in range(41):
        c.line([*pol(cx, cy, R - 10, -100 + k * 5), *pol(cx, cy, R - 16, -100 + k * 5)], (80, 60, 30), 1)
    p = w["press"] if w["press"] is not None else 1013
    a = -100 + 200 * max(0, min(1, (p - 980) / 60.0))
    c.line([cx, cy, *pol(cx, cy, R - 30, a)], (160, 40, 30), 4)
    c.ell([cx - 8, cy - 8, cx + 8, cy + 8], fill=(170, 130, 60))
    c.text((cx, cy + 55), tv(w["press"], " hPa"), pop(13), (80, 60, 30))
    c.text((385, 100), tm(now), pop(46), (240, 230, 205))
    c.text((385, 150), w["TC"], pop(24), (255, 190, 100))
    c.text((385, 190), f"AQI {w['AQ']}", pop(17), w["AQC"])


@face2("Postcard")
def fx_postcard(c, now, w):
    c.surf.fill((120, 100, 80))
    c.rect([20, 24, 460, 296], fill=(248, 240, 222), r=6)
    c.line([240, 50, 240, 270], (190, 170, 140), 2)
    c.rect([380, 40, 440, 100], out=(190, 60, 50), w=3)
    i_weather(c, w["cat"], 410, 70, 14, w["night"], (248, 240, 222))
    c.text((410, 115), date_short(now), pop(8), (160, 60, 50))
    c.text((130, 80), "Greetings from", pop(14), (90, 70, 50))
    c.text((130, 125), tm(now), pop(52), (160, 60, 50))
    c.text((130, 180), w["desc"][:18].lower(), pop(14), (90, 70, 50))
    c.text((330, 170), f"{w['T']}\nAQI {w['AQ']} {w['AQN'][:10].lower()}\nwind {w['WINDs']}", pop(14, False), (90, 70, 50))
    for k in range(4):
        c.line([270, 215 + k * 18, 430, 215 + k * 18], (190, 170, 140), 1)


@face2("Newspaper")
def fx_news(c, now, w):
    c.surf.fill((232, 226, 210))
    ink = (30, 28, 24)
    c.text((240, 36), "THE DESK TIMES", pop(26), ink)
    c.line([20, 62, 460, 62], ink, 3)
    c.line([20, 68, 460, 68], ink, 1)
    c.text((30, 95), f"{tm(now)} - {w['desc'][:16]}", pop(18), ink, "lm")
    c.text((30, 125), f"{w['T']} now, air is {w['AQN'].lower()}", pop(12), (70, 66, 60), "lm")
    for k in range(7):
        c.line([30, 150 + k * 18, 210, 150 + k * 18], (120, 116, 106), 2)
        c.line([250, 150 + k * 18, 450, 150 + k * 18], (120, 116, 106), 2)
    c.rect([250, 76, 450, 140], out=ink, w=2)
    c.text((350, 95), f"HIGH {tv(w['hi'])} - LOW {tv(w['lo'])}", mono(13), ink)
    c.text((350, 120), f"AQI {w['AQ']} - UV {w['UVs']}", mono(13), ink)


@face2("Departure Board")
def fx_board(c, now, w):
    c.surf.fill((8, 10, 14))
    c.text((30, 30), "DEPARTURES", mono(15), (255, 200, 60), "lm")
    c.text((450, 30), tm(now), mono(24), (255, 200, 60), "rm")
    c.line([20, 52, 460, 52], (255, 200, 60), 2)
    a = w["aqi"] if w["aqi"] is not None else 0
    uv = w["uv"] if w["uv"] is not None else 0
    rows = (("TEMP", f"{w['TC']} {w['desc'][:8].upper()}", "ON TIME"), ("AQI", f"{w['AQ']} {w['AQN'][:9].upper()}", "ON TIME" if a <= 100 else "DELAYED"),
            ("HUMID", w["HUMs"], "ON TIME"), ("WIND", f"{w['WINDs'].upper()} {compass_name(w['wdir'])}", "ON TIME"),
            ("UV", f"{w['UVs']}", "ON TIME" if uv < 6 else "CHECK"), ("RAIN", tv(w["rain"], "%"), "ON TIME" if (w["rain"] or 0) < 50 else "DELAYED"))
    for j, (a_, b_, s_) in enumerate(rows):
        y = 84 + j * 38
        c.rect([20, y - 15, 460, y + 15], fill=(18, 22, 30))
        c.text((34, y), a_, mono(15), (255, 255, 255), "lm")
        c.text((140, y), b_, mono(15), (255, 200, 60), "lm")
        c.text((446, y), s_, mono(14), (90, 230, 130) if s_ == "ON TIME" else (255, 120, 80), "rm")


@face2("Neon AQI")
def fx_neonaqi(c, now, w):
    c.surf.fill((8, 6, 14))
    c.text((240, 60), tm(now), pop(38), (255, 255, 255))
    c.rect([90, 100, 390, 260], out=w["AQC"], w=6, r=26)
    c.text((240, 165), f"AQI {w['AQ']}", pop(64), w["AQC"])
    c.text((240, 230), w["AQN"].upper(), pop(18), (255, 120, 200))
    c.text((240, 290), w["TC"], pop(16), (120, 230, 255))
    c.glow()


@face2("Windmill", True)
def fx_windmill(c, now, w):
    c.surf.fill((150, 210, 250))
    c.rect([-100, 260, 580, 320], fill=(110, 190, 100))
    c.poly([(110, 260), (150, 260), (142, 140), (118, 140)], (250, 245, 235))
    cx, cy = 130, 135
    speed = (w["wind"] if w["wind"] is not None else 8) * 3.0
    spin = (now.second * speed) % 360
    for k in range(4):
        a = k * 90 + spin
        x, y = pol(cx, cy, 95, a)
        xa, ya = pol(cx, cy, 95, a + 12)
        c.poly([(cx, cy), (x, y), (xa, ya)], (255, 255, 255))
    c.ell([cx - 8, cy - 8, cx + 8, cy + 8], fill=(200, 60, 50))
    c.text((340, 100), tm(now), pop(56), (30, 70, 110))
    c.text((340, 158), f"Wind {w['WINDs']}", pop(18), (30, 70, 110))
    c.text((340, 194), f"{w['T']} - AQI {w['AQ']}", pop(15, False), (30, 70, 110))


@face2("Umbrella")
def fx_umbrella(c, now, w):
    c.surf.fill((34, 40, 70))
    cx, cy = 130, 150
    c.poly([(cx - 90, cy), (cx - 60, cy - 60), (cx, cy - 80), (cx + 60, cy - 60), (cx + 90, cy)], (255, 100, 120))
    for dx in (-60, -20, 20, 60):
        c.ell([cx + dx - 30, cy - 14, cx + dx + 30, cy + 16], fill=(34, 40, 70))
    c.rect([cx - 60, cy - 14, cx + 60, cy + 4], fill=(255, 100, 120))
    c.line([cx, cy, cx, cy + 80], (220, 220, 230), 5)
    c.arc([cx - 18, cy + 60, cx + 18, cy + 100], 0, 180, (220, 220, 230), 5)
    i_rain(c, cx, cy + 10, 70)
    p = w["rain"] if w["rain"] is not None else 0
    c.text((340, 90), tm(now), pop(54), (255, 255, 255))
    c.text((340, 150), "Take an umbrella" if p >= 50 else "No umbrella needed", pop(16), (255, 140, 160))
    c.rect([260, 185, 420, 205], fill=(54, 60, 96), r=10)
    c.rect([260, 185, 260 + max(4, 160 * p / 100.0), 205], fill=(90, 160, 255), r=10)
    c.text((340, 230), f"{tv(w['rain'], '%')} rain chance", pop(13, False), (180, 190, 230))


@face2("Five-Day Forecast")
def fx_fiveday(c, now, w):
    c.surf.fill((236, 242, 250))
    c.text((30, 40), tm(now), pop(40), (30, 50, 80), "lm")
    c.text((450, 40), f"{w['T']} - AQI {w['AQ']}", pop(15), (90, 110, 150), "rm")
    days = w["days"][:5]
    for i in range(5):
        x = 48 + i * 96
        c.rect([x - 42, 80, x + 42, 300], fill=(255, 255, 255), r=16)
        if i < len(days):
            d = days[i]
            c.text((x, 102), d["label"], pop(13), (90, 110, 150))
            i_weather(c, d["cat"], x, 160, 22, False, (255, 255, 255))
            c.text((x, 228), tv(d["hi"], "°"), pop(20), (30, 50, 80))
            c.text((x, 262), tv(d["lo"], "°"), pop(15, False), (130, 150, 190))
        else:
            c.text((x, 190), "--", pop(15), (130, 150, 190))


@face2("Purifier Pulse", True)
def fx_purifier(c, now, w):
    c.surf.fill((6, 22, 30))
    cx, cy = 240, 160
    base = 140 - (now.second % 3) * 4
    for r, a in ((base, 30), (base - 30, 50), (base - 60, 80)):
        c.ell([cx - r, cy - r, cx + r, cy + r], out=(0, int(120 + a), int(150 + a)), w=3)
    c.ell([cx - 58, cy - 58, cx + 58, cy + 58], fill=(8, 40, 52), out=(0, 230, 220), w=3)
    c.glow()
    c.text((cx, cy - 8), tv(w["pm25"]), pop(40), (255, 255, 255))
    c.text((cx, cy + 26), "PM2.5 ug/m3", pop(9), (120, 220, 230))
    c.text((60, 40), tm(now), pop(30), (255, 255, 255), "lm")
    c.text((420, 40), w["TC"], pop(20), (120, 220, 230), "rm")
    c.text((60, 290), w["AQN"], pop(12, False), (120, 220, 230), "lm")
    c.text((420, 290), f"AQI {w['AQ']}", pop(14), w["AQC"], "rm")


@face2("Glass Morphism")
def fx_glass(c, now, w):
    c.vgrad(lambda t: (int(120 + 110 * t), int(80 + 20 * t), int(220 - 60 * t)))
    c.ell([40, 200, 200, 360], fill=(255, 150, 100))
    c.ell([320, -30, 470, 120], fill=(90, 200, 255))
    panel = pygame.Surface((int(380 * c.u), int(220 * c.u)), pygame.SRCALPHA)
    pygame.draw.rect(panel, (255, 255, 255, 70), panel.get_rect(), 0, int(30 * c.u))
    pygame.draw.rect(panel, (255, 255, 255, 190), panel.get_rect(), max(2, int(2 * c.u)), int(30 * c.u))
    c.surf.blit(panel, c.P(50, 50))
    c.text((240, 120), tm(now), pop(64), (255, 255, 255))
    c.text((240, 180), f"{w['T']} - {w['desc'][:18]}", pop(16, False), (255, 255, 255))
    c.text((240, 225), f"AQI {w['AQ']}  -  Humidity {w['HUMs']}  -  Wind {tv(w['wind'])}", pop(12, False), (235, 235, 255))


@face2("Weather Rings", True)
def fx_wrings(c, now, w):
    c.surf.fill((0, 0, 0))
    cx, cy = 240, 160
    t = w["temp"] if w["temp"] is not None else 0
    a = w["aqi"] if w["aqi"] is not None else 0
    h = w["hum"] if w["hum"] is not None else 0
    for r, pct, col in ((140, max(0, min(1, t / 45.0)), (255, 170, 60)), (112, max(0, min(1, a / 300.0)), w["AQC"]),
                        (84, max(0, min(1, h / 100.0)), (90, 180, 255))):
        c.ell([cx - r, cy - r, cx + r, cy + r], out=tuple(v // 5 for v in col), w=20)
        c.arc([cx - r, cy - r, cx + r, cy + r], -90, -90 + 360 * max(0.01, pct), col, 20)
    c.text((cx, cy - 8), tm(now), pop(34), (255, 255, 255))
    c.text((cx, cy + 24), f"{w['T']} - {w['AQ']} - {w['HUMs']}", pop(11, False), (170, 170, 170))


FACE2_COUNT = len(FACES2)
FACE2_NAMES = [name for name, _, _ in FACES2]


def draw_extra_face(index, now):
    """Draw extra face number `index` (0 to 59) onto the screen."""
    name, function, per_second = FACES2[index]
    stamp = now.second if per_second else -1
    key = (index, now.minute, now.hour, stamp, now.day, id(weather_data))

    if FACE2_CACHE["key"] != key:
        canvas = FCanvas((0, 0, 0))
        try:
            function(canvas, now, wx_get(now))
        except Exception as error:
            print("Face error:", name, error)
        FACE2_CACHE["image"] = canvas.finish()
        FACE2_CACHE["key"] = key

    screen.blit(FACE2_CACHE["image"], (FX, FY))


def draw_face_button(c):
    x, y = FACE_BUTTON
    centered_text(
        f"{face_index + 1}/{FACE_COUNT}", x, y - 8, c["muted"], font_small
    )


def draw_home():
    now = datetime.now()
    style = face_index % 10
    palette = (face_index // 10) % 7
    c = face_colours(face_index)

    if face_index >= OLD_FACE_COUNT:
        draw_extra_face(face_index - OLD_FACE_COUNT, now)
        c = dict(c)
        c["muted"] = (150, 150, 160)
    else:
        screen.blit(face_background(style, palette, c), (FX, FY))
        FACE_DRAWERS[style](now, c)

    draw_face_button(c)

    if time.time() < face_toast_until:
        name = face_name(face_index)
        width = render_text(name, font_medium_bold, TEXT).get_width() + 28
        card((FACE_CX - width // 2, 12, width, 26), CARD, 13)
        centered_text(name, FACE_CX, 25, TEXT, font_medium_bold)


def change_face(step):
    global face_index, face_toast_until

    face_index = (face_index + step) % FACE_COUNT
    face_toast_until = time.time() + 2.0
    app_settings["face"] = face_index
    save_app_settings()


face_index = 0


# =========================================================
# PI SYSTEM MONITOR
# =========================================================

def read_pi_model():
    for path in [
        "/sys/firmware/devicetree/base/model",
        "/proc/device-tree/model"
    ]:
        try:
            with open(path, "r") as f:
                model = f.read().replace("\x00", "").strip()

            if model:
                return model

        except Exception:
            pass

    return "Raspberry Pi"


def read_pi_cpu_name():
    try:
        with open("/proc/cpuinfo", "r") as f:
            content = f.read()

        for line in content.splitlines():
            if line.lower().startswith("model name"):
                return line.split(":", 1)[1].strip()

            if line.lower().startswith("hardware"):
                return line.split(":", 1)[1].strip()

    except Exception:
        pass

    return "ARM Processor"


def read_pi_temperature():
    paths = glob.glob("/sys/class/thermal/thermal_zone*/temp")

    for path in paths:
        try:
            with open(path, "r") as f:
                value = int(f.read().strip())

            if value > 1000:
                return round(value / 1000, 1)

            return round(float(value), 1)

        except Exception:
            pass

    return None


def read_pi_frequency():
    paths = [
        "/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq",
        "/sys/devices/system/cpu/cpu0/cpufreq/cpuinfo_cur_freq"
    ]

    for path in paths:
        try:
            with open(path, "r") as f:
                value = int(f.read().strip())

            return round(value / 1000)

        except Exception:
            pass

    try:
        frequency = psutil.cpu_freq()

        if frequency:
            return round(frequency.current)

    except Exception:
        pass

    return None


def read_pi_uptime():
    try:
        with open("/proc/uptime", "r") as f:
            seconds = int(float(f.read().split()[0]))

        days = seconds // 86400
        hours = (seconds % 86400) // 3600
        minutes = (seconds % 3600) // 60

        if days > 0:
            return f"{days}d {hours}h {minutes}m"

        return f"{hours}h {minutes}m"

    except Exception:
        return "--"


def read_pi_storage():
    try:
        usage = psutil.disk_usage("/")

        return {
            "used": usage.used,
            "total": usage.total,
            "percent": usage.percent
        }

    except Exception:
        return {
            "used": 0,
            "total": 0,
            "percent": 0
        }


def format_bytes(value):
    try:
        value = float(value)

        if value >= 1024 ** 3:
            return f"{value / (1024 ** 3):.1f} GB"

        if value >= 1024 ** 2:
            return f"{value / (1024 ** 2):.0f} MB"

        return f"{value / 1024:.0f} KB"

    except Exception:
        return "--"


def get_ip_address():
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        sock.close()
        return ip

    except Exception:
        return "Offline"


def update_pi_stats():
    global pi_info

    psutil.cpu_percent(interval=None)

    while running:
        try:
            memory = psutil.virtual_memory()
            storage = read_pi_storage()

            temperature = read_pi_temperature()
            frequency = read_pi_frequency()

            new_info = {
                "model": read_pi_model(),
                "cpu_name": read_pi_cpu_name(),
                "cpu_usage": psutil.cpu_percent(interval=None),
                "cpu_temp": temperature if temperature is not None else "--",
                "ram_used": memory.used,
                "ram_total": memory.total,
                "ram_percent": memory.percent,
                "storage_used": storage["used"],
                "storage_total": storage["total"],
                "storage_percent": storage["percent"],
                "cpu_frequency": frequency if frequency is not None else "--",
                "uptime": read_pi_uptime(),
                "ip": get_ip_address(),
                "architecture": platform.machine(),
                "last_update": time.time()
            }

            with pi_lock:
                pi_info = new_info

        except Exception as error:
            print("Pi monitor error:", error)

        time.sleep(2)


def get_pi_stats():
    with pi_lock:
        return dict(pi_info)


def display_percent(value):
    if value is None:
        return "N/A"

    try:
        return f"{float(value):.0f}%"
    except Exception:
        return "N/A"


# =========================================================
# SYSTEM PAGE
# =========================================================

def draw_ring_tile(rect, label, value, detail, color, soft, radius=38):
    x, y, width, height = rect
    card(rect, soft)

    # The ring sits in the middle of the tile
    middle = y + height // 2

    centered_text(label, x + width / 2, y + 18, color, font_label)
    ring(x + width // 2, middle, radius, value, color, soft)
    centered_text(
        display_percent(value),
        x + width / 2,
        middle,
        TEXT,
        font_title if radius > 45 else font_large
    )
    centered_text(
        fit_text(detail, font_small, width - 16),
        x + width / 2,
        y + height - 17,
        MUTED,
        font_small
    )


def draw_system():
    pi = get_pi_stats()

    draw_header("Raspberry Pi", "IP " + str(pi["ip"]))

    temperature = pi["cpu_temp"]

    draw_ring_tile(
        (16, 44, 142, 132),
        "CPU",
        pi["cpu_usage"],
        "Temp n/a" if temperature == "--" else f"{temperature}°C",
        BLUE,
        BLUE_SOFT
    )

    draw_ring_tile(
        (169, 44, 142, 132),
        "MEMORY",
        pi["ram_percent"],
        format_bytes(pi["ram_used"]) + " / "
        + format_bytes(pi["ram_total"]),
        LAVENDER,
        LAVENDER_SOFT
    )

    draw_ring_tile(
        (322, 44, 142, 132),
        "STORAGE",
        pi["storage_percent"],
        format_bytes(pi["storage_used"]) + " / "
        + format_bytes(pi["storage_total"]),
        PINK,
        PINK_SOFT
    )

    frequency = pi["cpu_frequency"]

    card((16, 186, 219, 76), MINT_SOFT)
    draw_text("CPU SPEED", 30, 196, MINT, font_label)
    draw_text(
        "N/A" if frequency == "--" else f"{frequency} MHz",
        30,
        216,
        TEXT,
        font_title
    )
    draw_text(
        fit_text(pi["model"], font_small, 192),
        30,
        242,
        MUTED,
        font_small
    )

    card((245, 186, 219, 76), YELLOW_SOFT)
    draw_text("UPTIME", 259, 196, YELLOW, font_label)
    draw_text(str(pi["uptime"]), 259, 216, TEXT, font_title)
    draw_text(str(pi["architecture"]), 259, 242, MUTED, font_small)


# =========================================================
# PHONE COMMANDS
# =========================================================

def send_phone_command(command):
    global phone_command_status

    with phone_command_lock:
        target_ip = phone_ip

    if not target_ip:
        phone_command_status = "Phone not connected"
        return False

    try:
        response = requests.post(
            f"http://{target_ip}:{PHONE_COMMAND_PORT}/control",
            json={"command": command},
            headers={"X-DeskOS-Token": PHONE_TOKEN},
            timeout=4
        )

        if response.status_code == 200:
            try:
                result = response.json()
            except Exception:
                result = {}

            if result.get("success"):
                phone_command_status = (
                    "Sent: " + command.replace("_", " ").title()
                )
                return True

            phone_command_status = "Phone rejected command"
            return False

        phone_command_status = "Phone HTTP error"
        return False

    except Exception as error:
        phone_command_status = "Phone unavailable"
        print("Phone command error:", error)
        return False


def run_phone_command(command):
    threading.Thread(
        target=send_phone_command,
        args=(command,),
        daemon=True
    ).start()


# =========================================================
# SCREENSAVER
# =========================================================

saver_lock = threading.Lock()

saver_config = {
    "enabled": True,
    "timeout": 60,      # seconds without touch before it starts
    "interval": 10,     # seconds each picture or GIF stays
    "items": []         # [{"id": ..., "name": ...}]
}

saver_active = False
saver_show_request = False
last_activity = time.time()

# what is on screen now
saver_item = None
saver_frames = []       # [(surface, seconds)]
saver_frame = 0
saver_frame_started = 0
saver_item_started = 0
saver_loading = None    # id being decoded in the background
saver_ready = None      # (id, frames) finished by the background thread


def saver_path(item_id):
    return os.path.join(SCREENSAVER_DIR, item_id)


def load_screensaver():
    try:
        with open(SCREENSAVER_FILE, "r") as f:
            saved = json.load(f)

        with saver_lock:
            saver_config.update(saved)
            saver_config["items"] = [
                item for item in saver_config["items"]
                if os.path.exists(saver_path(item["id"]))
            ]

    except FileNotFoundError:
        pass

    except Exception as error:
        print("Screensaver load error:", error)


def save_screensaver_locked():
    """Call only while holding saver_lock."""
    os.makedirs(CONFIG_DIR, exist_ok=True)
    temporary = SCREENSAVER_FILE + ".tmp"

    with open(temporary, "w") as f:
        json.dump(saver_config, f)

    os.replace(temporary, SCREENSAVER_FILE)


def screensaver_info():
    with saver_lock:
        info = dict(saver_config)
        info["items"] = list(saver_config["items"])

    info["limit"] = SCREENSAVER_LIMIT
    return info


def add_screensaver_item(data, name):
    """Returns (ok, message)."""
    if Image is None:
        return False, "Install python3-pil on the Pi"

    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.width * image.height > SCREENSAVER_MAX_PIXELS:
                return False, "Picture is too large"

            image.verify()

    except Exception:
        return False, "Not a supported picture or GIF"

    with saver_lock:
        if len(saver_config["items"]) >= SCREENSAVER_LIMIT:
            return False, f"Limit of {SCREENSAVER_LIMIT} reached"

        os.makedirs(SCREENSAVER_DIR, exist_ok=True)
        item_id = f"{time.time_ns()}"

        with open(saver_path(item_id), "wb") as f:
            f.write(data)

        saver_config["items"].append({
            "id": item_id,
            "name": name[:80] or "Picture"
        })
        save_screensaver_locked()

    return True, "Added"


def reorder_screensaver_items(ids):
    """Put the pictures in the order of ids (unknown ids ignored, missing
    ones keep their place at the end)."""
    with saver_lock:
        by_id = {item["id"]: item for item in saver_config["items"]}
        ordered = []

        for item_id in ids:
            item = by_id.pop(str(item_id), None)

            if item is not None:
                ordered.append(item)

        ordered.extend(by_id.values())
        saver_config["items"] = ordered
        save_screensaver_locked()


def remove_screensaver_items(item_id=None):
    """Remove one item, or all of them when item_id is None."""
    with saver_lock:
        keep = []

        for item in saver_config["items"]:
            if item_id is None or item["id"] == item_id:
                try:
                    os.remove(saver_path(item["id"]))
                except OSError:
                    pass
            else:
                keep.append(item)

        saver_config["items"] = keep
        save_screensaver_locked()


def update_screensaver_settings(data):
    with saver_lock:
        if "enabled" in data:
            saver_config["enabled"] = bool(data["enabled"])

        if "timeout" in data:
            saver_config["timeout"] = max(10, min(3600, int(data["timeout"])))

        if "interval" in data:
            saver_config["interval"] = max(3, min(600, int(data["interval"])))

        save_screensaver_locked()


def fit_frame(frame):
    """Scale to fit 480x320 with black borders. Returns a pygame surface."""
    frame = frame.convert("RGBA")
    scale = min(WIDTH / frame.width, HEIGHT / frame.height)
    size = (
        max(1, int(frame.width * scale)),
        max(1, int(frame.height * scale))
    )
    frame = frame.resize(size, Image.BILINEAR)

    canvas = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0))
    canvas.paste(
        frame,
        ((WIDTH - size[0]) // 2, (HEIGHT - size[1]) // 2),
        frame
    )

    return pygame.image.frombuffer(
        canvas.tobytes(),
        (WIDTH, HEIGHT),
        "RGB"
    ).copy()


def decode_screensaver_item(item_id):
    """Runs in a background thread so the screen does not freeze."""
    global saver_ready

    frames = []

    try:
        with Image.open(saver_path(item_id)) as image:
            total = getattr(image, "n_frames", 1)

            if total == 1:
                image.draft("RGB", (WIDTH, HEIGHT))
                frames.append((fit_frame(ImageOps.exif_transpose(image)), 0))

            else:
                # Long GIFs skip frames to save memory, keeping their speed
                step = max(1, math.ceil(total / GIF_MAX_FRAMES))
                surface = None
                duration = 0

                for number in range(total):
                    if not running:
                        break

                    image.seek(number)

                    if number % step == 0:
                        if surface is not None:
                            frames.append((surface, duration))

                        surface = fit_frame(image)
                        duration = 0

                    duration += max(20, image.info.get("duration", 100)) / 1000

                if surface is not None:
                    frames.append((surface, duration))

    except Exception as error:
        print("Screensaver picture error:", error)

    saver_ready = (item_id, frames)


def request_screensaver_item(item_id):
    global saver_loading

    saver_loading = item_id
    threading.Thread(
        target=decode_screensaver_item,
        args=(item_id,),
        daemon=True
    ).start()


def stop_screensaver():
    global saver_active, saver_frames, saver_item, saver_ready, last_activity
    global saver_loading

    saver_active = False
    saver_frames = []
    saver_item = None

    if saver_ready is not None:
        saver_ready = None
        saver_loading = None

    last_activity = time.time()


def update_screensaver():
    """Start the screensaver when idle. Returns True while it is showing."""
    global saver_active, saver_show_request

    info = screensaver_info()

    if not info["items"] or Image is None:
        saver_show_request = False

        if saver_active:
            stop_screensaver()

        return False

    if saver_show_request:
        saver_show_request = False
        saver_active = True

    elif (
        not saver_active
        and info["enabled"]
        and time.time() - last_activity >= info["timeout"]
    ):
        saver_active = True

    return saver_active


def draw_screensaver():
    global saver_item, saver_frames, saver_frame, saver_ready
    global saver_frame_started, saver_item_started, saver_loading

    info = screensaver_info()
    ids = [item["id"] for item in info["items"]]
    now = time.time()

    # A decoded picture has arrived
    if saver_ready is not None:
        item_id, frames = saver_ready
        saver_ready = None
        saver_loading = None
        saver_item = item_id
        saver_frames = frames
        saver_frame = 0
        saver_frame_started = now
        saver_item_started = now

    # Time for the next picture (or the current one was removed)
    due = (
        saver_item not in ids
        or now - saver_item_started >= info["interval"]
        or (not saver_frames and now - saver_item_started >= 1)
    )

    if due and saver_loading is None and ids:
        if saver_item in ids:
            following = ids[(ids.index(saver_item) + 1) % len(ids)]
        else:
            following = ids[0]

        if following == saver_item and saver_frames:
            saver_item_started = now     # only one picture: keep it
        else:
            request_screensaver_item(following)

    if not saver_frames:
        screen.fill((0, 0, 0))
        centered_text("Loading...", 240, 160, (200, 200, 200), font_large)
        return

    surface, duration = saver_frames[saver_frame]

    if len(saver_frames) > 1 and now - saver_frame_started >= duration:
        saver_frame = (saver_frame + 1) % len(saver_frames)
        saver_frame_started = now
        surface = saver_frames[saver_frame][0]

    screen.blit(surface, (0, 0))


# =========================================================
# PHONE MUSIC RECEIVER
# =========================================================

class PhoneMusicHandler(BaseHTTPRequestHandler):

    # a stalled upload must not block the server for ever
    timeout = 20

    def authorized(self):
        return self.headers.get("X-DeskOS-Token", "") == PHONE_TOKEN

    def reply(self, status, data):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self.authorized():
            self.reply(403, {"message": "Wrong token"})

        elif self.path == "/screensaver":
            self.reply(200, screensaver_info())

        elif self.path == "/deskos/config":
            self.reply(200, deskos_config())

        elif self.path == "/camera/status":
            self.reply(200, camera_status())

        elif self.path.startswith("/camera/preview"):
            jpeg = camera_preview_jpeg()

            if jpeg is None:
                self.reply(404, {"message": "Camera is off"})
            else:
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(jpeg)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(jpeg)

        else:
            self.reply(404, {"message": "Not found"})

    def handle_deskos(self):
        if not self.authorized():
            self.reply(403, {"message": "Wrong token"})
            return

        try:
            length = int(self.headers.get("Content-Length", 0))

            limit = SCRIBBLE_MAX_BODY if self.path == "/deskos/scribble" else 16 * 1024

            if length < 0 or length > limit:
                self.reply(413, {"message": "Too big"})
                return

            data = json.loads(self.rfile.read(length).decode("utf-8") or "{}")

            if self.path == "/deskos/scribble":
                try:
                    clean = sanitize_scribble(data)
                except ValueError as error:
                    self.reply(400, {"message": str(error)})
                    return

                ui_requests.put(("scribble", {"data": clean, "show": bool(data.get("show", True))}))

            elif self.path == "/deskos/order":
                if not isinstance(data.get("order"), list):
                    self.reply(400, {"message": "Order must be a list"})
                    return

                ui_requests.put(("order", data["order"]))

            elif self.path == "/deskos/face":
                number = int(data["face"])

                if not 1 <= number <= FACE_COUNT:
                    self.reply(400, {"message": f"Face must be 1 to {FACE_COUNT}"})
                    return

                ui_requests.put(("face", number - 1))

            elif self.path == "/deskos/page":
                number = int(data["page"])

                if not 0 <= number < len(PAGES) or not page_available(number):
                    self.reply(400, {"message": "Unknown page"})
                    return

                ui_requests.put(("page", number))

            elif self.path == "/deskos/hidden":
                if not isinstance(data.get("hidden"), list):
                    self.reply(400, {"message": "hidden must be a list"})
                    return

                ui_requests.put(("hidden", data["hidden"]))

            elif self.path == "/deskos/rotate":
                if int(data.get("rotation", -1)) not in (0, 180):
                    self.reply(400, {"message": "Rotation must be 0 or 180"})
                    return

                ui_requests.put(("rotate", int(data["rotation"])))

            elif self.path == "/deskos/voice":
                clean = {}

                if "enabled" in data:
                    clean["enabled"] = bool(data["enabled"])

                if data.get("talk"):
                    clean["talk"] = True

                if "mac" in data:
                    mac = str(data["mac"]).strip().upper()

                    if mac and not re.fullmatch(r"([0-9A-F]{2}:){5}[0-9A-F]{2}", mac):
                        self.reply(400, {"message": "Speaker address must look like AA:BB:CC:DD:EE:FF"})
                        return

                    clean["mac"] = mac

                if not clean:
                    self.reply(400, {"message": "Nothing to change"})
                    return

                ui_requests.put(("voice", clean))

            elif self.path == "/deskos/live":
                clean = {}

                if "stocks" in data:
                    if not isinstance(data["stocks"], list):
                        self.reply(400, {"message": "stocks must be a list"})
                        return

                    symbols = []

                    for item in data["stocks"][:8]:
                        symbol = str(item).strip().upper()

                        if symbol:
                            if not re.fullmatch(r"[A-Z0-9\^\.\=\-]{1,15}", symbol):
                                self.reply(400, {"message": "Bad symbol: " + symbol[:15]})
                                return

                            symbols.append(symbol)

                    clean["stocks"] = symbols

                for key, pattern, limit in (("yt_channel", r"@?[A-Za-z0-9_.\-]{1,60}", 60),
                                            ("yt_key", r"[A-Za-z0-9_\-]{0,80}", 80),
                                            ("ig_user", r"@?[A-Za-z0-9_.]{0,40}", 40)):
                    if key in data:
                        text = str(data[key]).strip()[:limit]

                        if text and not re.fullmatch(pattern, text):
                            self.reply(400, {"message": "Bad value for " + key})
                            return

                        clean[key] = text

                if "gold_duty" in data:
                    try:
                        duty = float(data["gold_duty"])
                    except (TypeError, ValueError):
                        self.reply(400, {"message": "gold_duty must be a number"})
                        return

                    if not 0 <= duty <= 40:
                        self.reply(400, {"message": "gold_duty must be 0 to 40"})
                        return

                    clean["gold_duty"] = duty

                if data.get("refresh"):
                    clean["refresh"] = True

                if not clean:
                    self.reply(400, {"message": "Nothing to change"})
                    return

                ui_requests.put(("live", clean))

            elif self.path == "/deskos/theme":
                if data.get("theme") not in THEMES:
                    self.reply(400, {"message": "Unknown theme"})
                    return

                ui_requests.put(("theme", data["theme"]))

            elif self.path == "/deskos/eye":
                if data.get("eye") not in [item[0] for item in EYE_OPTIONS]:
                    self.reply(400, {"message": "Unknown eye colour"})
                    return

                ui_requests.put(("eye", data["eye"]))

            else:
                self.reply(404, {"message": "Not found"})
                return

            self.reply(200, {"message": "Done"})

        except Exception as error:
            print("DeskOS request error:", error)
            self.reply(400, {"message": "Request failed"})

    def handle_camera(self):
        if not self.authorized():
            self.reply(403, {"message": "Wrong token"})
            return

        try:
            length = int(self.headers.get("Content-Length", 0))

            if length < 0 or length > 4096:
                self.reply(413, {"message": "Too big"})
                return

            data = json.loads(self.rfile.read(length).decode("utf-8") or "{}")

            if self.path == "/camera/control":
                ui_requests.put(("camera", data))

            elif self.path == "/joystick":
                if not IS_PRO:
                    self.reply(404, {"message": "No joystick in DeskOS (no servos)"})
                    return

                move = data.get("move")

                if move not in ("left", "right", "up", "down", "centre"):
                    self.reply(400, {"message": "Unknown move"})
                    return

                ui_requests.put(("joy", move))

            elif self.path == "/games/calibrate":
                ui_requests.put(("calibrate", None))

            else:
                self.reply(404, {"message": "Not found"})
                return

            self.reply(200, {"message": "Done"})

        except Exception as error:
            print("Camera request error:", error)
            self.reply(400, {"message": "Request failed"})

    def handle_screensaver(self):
        global saver_show_request

        if not self.authorized():
            self.reply(403, {"message": "Wrong token"})
            return

        try:
            length = int(self.headers.get("Content-Length", 0))

            if length < 0 or length > SCREENSAVER_MAX_BYTES:
                self.reply(413, {"message": "File is over 10 MB"})
                return

            body = self.rfile.read(length)

            if self.path == "/screensaver/upload":
                name = unquote(self.headers.get("X-File-Name", "Picture"))
                ok, message = add_screensaver_item(body, name)
                self.reply(200 if ok else 400, {"message": message})
                return

            data = json.loads(body.decode("utf-8") or "{}")

            if self.path == "/screensaver/delete":
                remove_screensaver_items(str(data["id"]))

            elif self.path == "/screensaver/clear":
                remove_screensaver_items()

            elif self.path == "/screensaver/order":
                if not isinstance(data.get("ids"), list):
                    self.reply(400, {"message": "ids must be a list"})
                    return

                reorder_screensaver_items(data["ids"])

            elif self.path == "/screensaver/settings":
                update_screensaver_settings(data)

            elif self.path == "/screensaver/show":
                if not screensaver_info()["items"]:
                    self.reply(400, {"message": "Add a picture first"})
                    return

                saver_show_request = True

            else:
                self.reply(404, {"message": "Not found"})
                return

            self.reply(200, {"message": "Done"})

        except Exception as error:
            print("Screensaver request error:", error)
            self.reply(400, {"message": "Request failed"})

    def handle_phone_event(self):
        global phone_ip

        if not self.authorized():
            self.reply(403, {"message": "Wrong token"})
            return

        with phone_command_lock:
            phone_ip = self.client_address[0]

        try:
            length = int(self.headers.get("Content-Length", 0))

            if length < 0 or length > 64 * 1024:
                self.reply(413, {"message": "Too big"})
                return

            data = json.loads(self.rfile.read(length).decode("utf-8") or "{}")

            if self.path == "/notification":
                add_notification(data)
            else:
                add_reminder(data.get("text", "Reminder"), data.get("after", 600))

            self.reply(200, {"message": "Done"})

        except Exception as error:
            print("Phone event error:", error)
            self.reply(400, {"message": "Request failed"})

    def do_POST(self):
        global music_data
        global phone_ip

        if self.path.startswith("/screensaver/"):
            self.handle_screensaver()
            return

        if self.path.startswith("/deskos/"):
            self.handle_deskos()
            return

        if self.path.startswith("/camera/") or self.path in ("/joystick", "/games/calibrate"):
            self.handle_camera()
            return

        if self.path in ("/notification", "/reminder"):
            self.handle_phone_event()
            return

        if self.path != "/music":
            self.send_response(404)
            self.end_headers()
            return

        token = self.headers.get("X-DeskOS-Token", "")

        if token != PHONE_TOKEN:
            self.send_response(403)
            self.end_headers()
            return

        with phone_command_lock:
            phone_ip = self.client_address[0]

        try:
            length = int(self.headers.get("Content-Length", 0))

            if length > 8 * 1024 * 1024:
                self.send_response(413)
                self.end_headers()
                return

            body = self.rfile.read(length)
            data = json.loads(body.decode("utf-8"))

            artwork = data.get("artwork", "")

            artwork_bytes = (
                base64.b64decode(artwork)
                if artwork else None
            )

            with music_lock:
                music_data.update({
                    "title": data.get("title", "Unknown song"),
                    "artist": data.get("artist", "Unknown artist"),
                    "album": data.get("album", ""),
                    "status": data.get("status", "playing"),
                    "position": float(data.get("position", 0)),
                    "duration": float(data.get("duration", 0)),
                    "artwork": artwork_bytes,
                    "updated": time.time()
                })

            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Music information received")

        except Exception as error:
            print("Music receiver error:", error)
            self.send_response(400)
            self.end_headers()

    def log_message(self, format, *args):
        return


def start_music_server():
    try:
        server = HTTPServer(
            ("0.0.0.0", PHONE_PORT),
            PhoneMusicHandler
        )

        server.timeout = 1

        print("Music receiver running on port", PHONE_PORT)

        while running:
            server.handle_request()

        server.server_close()

    except Exception as error:
        if running:
            print("Music server error:", error)


# =========================================================
# LOCAL MUSIC FALLBACK
# =========================================================

def refresh_local_music():
    while running:
        try:
            with music_lock:
                phone_recent = (
                    time.time() - music_data["updated"] < 15
                )

            if not phone_recent:
                title = subprocess.check_output(
                    ["playerctl", "metadata", "title"],
                    stderr=subprocess.DEVNULL,
                    text=True,
                    timeout=2
                ).strip()

                artist = subprocess.check_output(
                    ["playerctl", "metadata", "artist"],
                    stderr=subprocess.DEVNULL,
                    text=True,
                    timeout=2
                ).strip()

                status = subprocess.check_output(
                    ["playerctl", "status"],
                    stderr=subprocess.DEVNULL,
                    text=True,
                    timeout=2
                ).strip()

                position = 0
                duration = 0

                try:
                    position = float(
                        subprocess.check_output(
                            ["playerctl", "position"],
                            stderr=subprocess.DEVNULL,
                            text=True,
                            timeout=2
                        ).strip()
                    )

                    duration = float(
                        subprocess.check_output(
                            [
                                "playerctl",
                                "metadata",
                                "mpris:length"
                            ],
                            stderr=subprocess.DEVNULL,
                            text=True,
                            timeout=2
                        ).strip()
                    ) / 1000000

                except Exception:
                    pass

                with music_lock:
                    music_data["title"] = title
                    music_data["artist"] = artist
                    music_data["status"] = status
                    music_data["position"] = position
                    music_data["duration"] = duration
                    music_data["updated"] = time.time()

        except Exception:
            pass

        time.sleep(3)


# =========================================================
# LYRICS
# =========================================================

LRCLIB_API = "https://lrclib.net/api"


def normalize_language_text(value):
    value = unicodedata.normalize(
        "NFKC",
        str(value or "")
    ).lower()

    value = re.sub(r"[^\w\s]", " ", value)

    return " ".join(value.split())


def count_devanagari(value):
    return sum(
        1 for character in str(value)
        if (
            0x0900 <= ord(character) <= 0x097F
            or 0xA8E0 <= ord(character) <= 0xA8FF
        )
    )


def count_latin_letters(value):
    count = 0

    for character in str(value):
        if character.isalpha():
            name = unicodedata.name(character, "")

            if "LATIN" in name:
                count += 1

    return count


def detect_text_language(value):
    devanagari = count_devanagari(value)
    latin = count_latin_letters(value)

    if devanagari and latin:
        return "mixed"

    if devanagari:
        return "hi"

    if latin:
        return "en"

    return "unknown"


def normalize_match_text(value):
    value = normalize_language_text(value)
    return re.sub(r"\s+", " ", value).strip()


def result_metadata_score(result, title, artist):
    score = 0

    result_title = normalize_match_text(
        result.get("trackName", "")
    )

    result_artist = normalize_match_text(
        result.get("artistName", "")
    )

    requested_title = normalize_match_text(title)
    requested_artist = normalize_match_text(artist)

    if result_title == requested_title:
        score += 20

    elif (
        requested_title
        and result_title
        and (
            requested_title in result_title
            or result_title in requested_title
        )
    ):
        score += 10

    if result_artist == requested_artist:
        score += 20

    elif (
        requested_artist
        and result_artist
        and (
            requested_artist in result_artist
            or result_artist in requested_artist
        )
    ):
        score += 10

    if result.get("syncedLyrics"):
        score += 5

    if result.get("plainLyrics"):
        score += 2

    return score


def parse_lrc_timestamp(timestamp):
    try:
        parts = timestamp.split(":")

        if len(parts) == 2:
            return float(parts[0]) * 60 + float(parts[1])

        if len(parts) == 3:
            return (
                float(parts[0]) * 3600
                + float(parts[1]) * 60
                + float(parts[2])
            )

    except Exception:
        pass

    return None


def parse_lyrics(result, source_field=None, language=None):
    new_lyrics = []

    if source_field:
        lyrics_text = result.get(source_field) or ""
    else:
        lyrics_text = (
            result.get("syncedLyrics")
            or result.get("plainLyrics")
            or ""
        )

    if not lyrics_text.strip():
        return new_lyrics

    def add_line(timestamp, text):
        text = unicodedata.normalize("NFC", text.strip())

        if not text:
            return

        detected = detect_text_language(text)

        if language == "hi" and detected == "en":
            return

        if language == "en" and detected == "hi":
            return

        if detected == "unknown":
            return

        new_lyrics.append((timestamp, text))

    is_synced = (
        source_field == "syncedLyrics"
        or (
            source_field is None
            and bool(result.get("syncedLyrics"))
        )
    )

    if is_synced:
        for line in lyrics_text.splitlines():
            timestamps = re.findall(
                r"\[(\d{1,2}:\d{2}(?:\.\d+)?)\]",
                line
            )

            lyric_text = re.sub(
                r"\[[^\]]+\]",
                "",
                line
            ).strip()

            if not lyric_text:
                continue

            for timestamp in timestamps:
                seconds = parse_lrc_timestamp(timestamp)

                if seconds is not None:
                    add_line(seconds, lyric_text)

    else:
        for line in lyrics_text.splitlines():
            add_line(0, line)

    new_lyrics.sort(key=lambda item: item[0])

    return new_lyrics


def choose_language_lyrics(results, title, artist):
    candidates = {
        "en": [],
        "hi": []
    }

    for result in results:
        metadata_score = result_metadata_score(
            result,
            title,
            artist
        )

        for source_field in ("syncedLyrics", "plainLyrics"):
            lyric_text = result.get(source_field) or ""

            if not lyric_text.strip():
                continue

            field_score = metadata_score

            if source_field == "syncedLyrics":
                field_score += 10
            else:
                field_score += 5

            for language in ("en", "hi"):
                parsed = parse_lyrics(
                    result,
                    source_field=source_field,
                    language=language
                )

                if not parsed:
                    continue

                score = field_score + min(len(parsed), 20)

                candidates[language].append({
                    "score": score,
                    "lyrics": parsed
                })

    selected = {
        "en": None,
        "hi": None
    }

    for language in ("en", "hi"):
        if candidates[language]:
            candidates[language].sort(
                key=lambda item: item["score"],
                reverse=True
            )

            selected[language] = candidates[language][0]

    return selected


def fetch_lyrics(title, artist):
    global lyrics_by_language
    global lyrics_title
    global lyrics_loading

    if not title or title == "No music playing":
        return False

    with music_lock:
        lyrics_loading = True

    print("Searching lyrics:", title, "-", artist)

    headers = {
        "User-Agent": "DeskOS/6.0 (Raspberry Pi)"
    }

    search_requests = [
        {
            "track_name": title,
            "artist_name": artist
        },
        {
            "q": title + " " + artist
        },
        {
            "q": title
        }
    ]

    all_results = []
    seen_results = set()

    try:
        for params in search_requests:
            try:
                response = requests.get(
                    LRCLIB_API + "/search",
                    params=params,
                    headers=headers,
                    timeout=12
                )

                response.raise_for_status()

                found = response.json()

                if not isinstance(found, list):
                    continue

                for item in found:
                    key = (
                        normalize_match_text(
                            item.get("trackName", "")
                        ),
                        normalize_match_text(
                            item.get("artistName", "")
                        ),
                        item.get("syncedLyrics", ""),
                        item.get("plainLyrics", "")
                    )

                    if key not in seen_results:
                        seen_results.add(key)
                        all_results.append(item)

            except Exception as error:
                print("Lyrics search failed:", error)

        if not all_results:
            with music_lock:
                lyrics_loading = False

            return False

        selected = choose_language_lyrics(
            all_results,
            title,
            artist
        )

        with music_lock:
            if lyrics_title == title:
                new_lyrics = {
                    "en": list(lyrics_by_language["en"]),
                    "hi": list(lyrics_by_language["hi"])
                }
            else:
                new_lyrics = {
                    "en": [],
                    "hi": []
                }

        for language in ("en", "hi"):
            candidate = selected[language]

            if candidate:
                new_lyrics[language] = candidate["lyrics"]

        if not new_lyrics["en"] and not new_lyrics["hi"]:
            with music_lock:
                lyrics_loading = False

            return False

        with music_lock:
            if (
                music_data["title"] != title
                or music_data["artist"] != artist
            ):
                lyrics_loading = False
                return False

            lyrics_by_language = new_lyrics
            lyrics_title = title
            lyrics_loading = False

        print("English lyrics:", len(new_lyrics["en"]))
        print("Hindi lyrics:", len(new_lyrics["hi"]))

        return True

    except Exception as error:
        print("Lyrics error:", error)

        with music_lock:
            lyrics_loading = False

        return False


def lyrics_worker():
    global lyrics_by_language
    global lyrics_title
    global lyrics_last_attempt

    last_track = ""

    while running:
        try:
            with music_lock:
                title = music_data["title"]
                artist = music_data["artist"]

                english_available = bool(
                    lyrics_by_language["en"]
                )

                hindi_available = bool(
                    lyrics_by_language["hi"]
                )

            track = title + "|" + artist

            if title != "No music playing":
                if track != last_track:
                    last_track = track

                    with music_lock:
                        lyrics_by_language = {
                            "en": [],
                            "hi": []
                        }

                        lyrics_title = ""

                    lyrics_last_attempt = 0

                    english_available = False
                    hindi_available = False

                if (
                    not english_available
                    or not hindi_available
                ) and (
                    time.time() - lyrics_last_attempt >= 30
                ):
                    lyrics_last_attempt = time.time()
                    fetch_lyrics(title, artist)

            else:
                if last_track:
                    with music_lock:
                        lyrics_by_language = {
                            "en": [],
                            "hi": []
                        }

                        lyrics_title = ""

                    last_track = ""

            time.sleep(2)

        except Exception as error:
            print("Lyrics worker error:", error)
            time.sleep(3)


# =========================================================
# ALBUM ART
# =========================================================

def get_album_surface(size=210):
    global album_surface
    global album_surface_bytes

    with music_lock:
        artwork = music_data.get("artwork")

    if not artwork:
        return None

    try:
        if (
            artwork == album_surface_bytes
            and album_surface is not None
            and album_surface.get_width() == size
        ):
            return album_surface

        image = pygame.image.load(
            io.BytesIO(artwork)
        ).convert_alpha()

        image = pygame.transform.smoothscale(
            image,
            (size, size)
        )

        # Round the corners
        mask = pygame.Surface((size, size), pygame.SRCALPHA)
        pygame.draw.rect(
            mask,
            (255, 255, 255, 255),
            mask.get_rect(),
            border_radius=22
        )
        image.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)

        album_surface = image
        album_surface_bytes = artwork

        return album_surface

    except Exception as error:
        print("Album art error:", error)
        return None


# =========================================================
# MUSIC PAGE
# =========================================================

def get_lyric_lines():
    """Return (lines, index of the current line) for the playing song."""
    with music_lock:
        title = music_data["title"]
        position = music_data["position"]
        current_title = lyrics_title
        lines = list(lyrics_by_language.get("en", []))

    if current_title and current_title != title:
        lines = []

    current = 0

    for index, item in enumerate(lines):
        if item[0] <= position:
            current = index
        else:
            break

    return [item[1] for item in lines], current


def wrap_text(value, font, max_width):
    """Split text into lines that fit max_width."""
    lines = []
    line = ""

    for word in str(value).split():
        candidate = (line + " " + word).strip()

        if line and get_font(font).size(candidate)[0] > max_width:
            lines.append(line)
            line = word
        else:
            line = candidate

    if line:
        lines.append(line)

    return lines


def format_time(seconds):
    seconds = max(0, int(seconds or 0))
    return f"{seconds // 60}:{seconds % 60:02d}"


# =========================================================
# MUSIC PAGE: COVER COLOURS, SOFT LYRICS, LYRICS / CONTROLS SWITCH
# =========================================================

MUSIC_UI = {"mode": "lyrics", "full": False, "line": -1, "title": "", "moved": 0.0}
MUSIC_FALLBACK = [(96, 62, 40), (42, 29, 25)]
MUSIC_TINT = {
    "source": None,
    "target": list(MUSIC_FALLBACK),
    "now": [tuple(float(v) for v in c) for c in MUSIC_FALLBACK]
}
MUSIC_BG = {"key": None, "surface": None}
MUSIC_BLUR = OrderedDict()
MUSIC_WHITE = (255, 255, 255)


def mix_colour(a, b, amount):
    return tuple(int(x + (y - x) * amount) for x, y in zip(a, b))


def music_update_tint(artwork):
    """Work out two background colours from the cover (once per song)."""
    if artwork is MUSIC_TINT["source"]:
        return

    MUSIC_TINT["source"] = artwork
    target = list(MUSIC_FALLBACK)

    if artwork:
        try:
            image = pygame.image.load(io.BytesIO(artwork)).convert()
            tiny = pygame.transform.smoothscale(image, (2, 2))
            top = [tiny.get_at((x, 0))[:3] for x in (0, 1)]
            bottom = [tiny.get_at((x, 1))[:3] for x in (0, 1)]

            def deep(colours, strength):
                average = [sum(c[i] for c in colours) / len(colours) for i in range(3)]
                shade = [v * strength for v in average]
                biggest = max(shade)

                if biggest > 135:
                    shade = [v * 135 / biggest for v in shade]

                return tuple(int(v) for v in shade)

            target = [deep(top, 0.62), deep(bottom, 0.42)]

        except Exception as error:
            print("Cover colour error:", error)

    MUSIC_TINT["target"] = target


def music_background():
    """Slowly blends the background towards the cover's colours."""
    for index in range(2):
        MUSIC_TINT["now"][index] = tuple(
            a + (b - a) * 0.12
            for a, b in zip(MUSIC_TINT["now"][index], MUSIC_TINT["target"][index])
        )

    key = (
        tuple(int(v) for v in MUSIC_TINT["now"][0]),
        tuple(int(v) for v in MUSIC_TINT["now"][1])
    )

    if MUSIC_BG["key"] != key:
        surface = pygame.Surface((WIDTH, HEIGHT))

        for y in range(HEIGHT):
            pygame.draw.line(
                surface, mix_colour(key[0], key[1], y / (HEIGHT - 1)),
                (0, y), (WIDTH, y)
            )

        MUSIC_BG["key"] = key
        MUSIC_BG["surface"] = surface

    screen.blit(MUSIC_BG["surface"], (0, 0))
    return key


def music_blur_text(value, font, level):
    """Frosted, faded text for the lines before and after the current one."""
    key = (value, font, level)
    image = MUSIC_BLUR.get(key)

    if image is None:
        base = render_text(value, font, MUSIC_WHITE)
        width, height = base.get_width(), base.get_height()
        factor = 2 + level
        small = pygame.transform.smoothscale(
            base, (max(1, width // factor), max(1, height // factor))
        )
        image = pygame.transform.smoothscale(small, (width, height))
        image.set_alpha(150 if level == 1 else 78)
        MUSIC_BLUR[key] = image

        if len(MUSIC_BLUR) > 90:
            MUSIC_BLUR.popitem(last=False)

    return image


def get_lyric_timing():
    """(texts, current index, start time, end time) of the playing song."""
    with music_lock:
        title = music_data["title"]
        position = music_data["position"]
        current_title = lyrics_title
        lines = list(lyrics_by_language.get("en", []))

    if current_title and current_title != title:
        lines = []

    current = 0

    for index, item in enumerate(lines):
        if item[0] <= position:
            current = index
        else:
            break

    if not lines:
        return [], 0, 0.0, 0.0

    start = lines[current][0]
    end = lines[current + 1][0] if current + 1 < len(lines) else start + 4.0

    return [item[1] for item in lines], current, start, end


def music_layout():
    """Where things sit. Touch uses the same numbers as drawing."""
    full = MUSIC_UI["full"] and MUSIC_UI["mode"] == "lyrics"
    column = 36 if full else 206
    width = 408 if full else 250

    pills = {
        "lyrics": (column, 230, 124, 26),
        "controls": (column + 134, 230, 124, 26)
    }

    return {
        "full": full,
        "x": column,
        "w": width,
        "top": 72,
        "bottom": 198 if full else 214,
        "pills": pills,
        "art": (20, 26, 160, 160),
        "buttons": {"previous": 242, "play_pause": 331, "next": 420},
        "button_y": 132
    }


def draw_karaoke(rows, font, x, centre, pitch, fraction):
    """The current line: sung words white, the rest soft grey."""
    total = max(1, sum(len(row.split()) for row in rows))
    done = int(fraction * total + 0.999)
    count = 0
    top = centre - (len(rows) - 1) * pitch / 2

    for number, row in enumerate(rows):
        pen = x

        for word in row.split():
            colour = MUSIC_WHITE if count < done else (178, 188, 198)
            image = render_text(word, font, colour)
            screen.blit(image, (int(pen), int(top + number * pitch - image.get_height() / 2)))
            pen += get_font(font).size(word + " ")[0]
            count += 1


def draw_music():
    with music_lock:
        title = music_data["title"]
        artist = music_data["artist"]
        album = music_data["album"]
        status = music_data["status"]
        position = music_data["position"]
        duration = music_data["duration"]

    playing = status.lower() == "playing"

    draw_header(
        "Music",
        "Now playing" if playing else "Paused",
        PINK if playing else MUTED,
        PINK_SOFT if playing else CARD
    )

    card((16, 44, 448, 218), CARD, 26)

    art = get_album_surface(160)

    if art:
        screen.blit(art, (30, 58))
    else:
        card((30, 58, 160, 160), LAVENDER_SOFT, 22)
        dot(110, 138, 54, LAVENDER)
        dot(110, 138, 22, PINK_SOFT)
        dot(110, 138, 5, LAVENDER)

    draw_text(fit_text(title, font_title, 244), 206, 60, TEXT, font_title)
    draw_text(fit_text(artist, font_large, 244), 206, 90, LAVENDER, font_large)
    draw_text(fit_text(album, font_medium, 244), 206, 115, MUTED, font_medium)

    # Equaliser bars, animated only while playing
    now = time.time()

    for index in range(12):
        height = 4

        if playing:
            height += int(abs(math.sin(now * 3 + index * 0.9)) * 18)

        color = (PINK, LAVENDER, BLUE)[index % 3]
        pygame.draw.rect(
            screen,
            color,
            (208 + index * 11, 158 - height, 6, height),
            border_radius=3
        )

    # One current lyric line (up to two rows)
    card((204, 166, 248, 52), PINK_SOFT, 18)
    lyric_lines, current = get_lyric_lines()

    if lyric_lines:
        rows = wrap_text(lyric_lines[current], font_medium_bold, 224)
    elif lyrics_loading:
        rows = ["Searching lyrics..."]
    else:
        rows = ["No lyrics yet"]

    if len(rows) > 2:
        rows = [rows[0], " ".join(rows[1:])]

    for number, row in enumerate(rows):
        centered_text(
            fit_text(row, font_medium_bold, 228),
            328,
            192 + (number - (len(rows) - 1) / 2) * 18,
            TEXT,
            font_medium_bold
        )

    progress = position / duration * 100 if duration > 0 else 0

    bar(30, 232, 420, progress, PINK)
    draw_text(format_time(position), 30, 242, MUTED, font_small)
    right_text(format_time(duration), 450, 242, MUTED, font_small)


def draw_glass_music():
    with music_lock:
        title = music_data["title"]
        artist = music_data["artist"]
        status = music_data["status"]
        position = music_data["position"]
        duration = music_data["duration"]
        artwork = music_data.get("artwork")

    playing = status.lower() == "playing"
    music_update_tint(artwork)
    background = music_background()
    layout = music_layout()
    column, width = layout["x"], layout["w"]
    mode = MUSIC_UI["mode"]
    soft = mix_colour(background[1], MUSIC_WHITE, 0.22)

    # cover (hidden in the wide lyrics view)
    if not layout["full"]:
        art = get_album_surface(160)

        if art:
            screen.blit(art, layout["art"][:2])
        else:
            card(layout["art"], soft, 22)
            dot(100, 106, 46, mix_colour(background[1], MUSIC_WHITE, 0.35))
            dot(100, 106, 18, soft)

    draw_text(fit_text(title, font_title, width), column, 18, MUSIC_WHITE, font_title)
    draw_text(
        fit_text(artist, font_medium, width), column, 46,
        mix_colour(background[1], MUSIC_WHITE, 0.72), font_medium
    )

    # progress
    progress = position / duration * 100 if duration > 0 else 0
    bar_x, bar_w, bar_y = (36, 408, 208) if layout["full"] else (20, 160, 204)

    card((bar_x, bar_y, bar_w, 5), soft, 2)

    if progress > 0:
        card((bar_x, bar_y, max(5, int(bar_w * min(progress, 100) / 100)), 5), MUSIC_WHITE, 2)

    draw_text(format_time(position), bar_x, bar_y + 9, mix_colour(background[1], MUSIC_WHITE, 0.6), font_small)
    right_text(format_time(duration), bar_x + bar_w, bar_y + 9, mix_colour(background[1], MUSIC_WHITE, 0.6), font_small)

    top, bottom = layout["top"], layout["bottom"]
    centre = (top + bottom) // 2

    if mode == "lyrics":
        lines, current, start, end = get_lyric_timing()

        if lines:
            if MUSIC_UI["line"] != current or MUSIC_UI["title"] != title:
                MUSIC_UI["line"] = current
                MUSIC_UI["title"] = title
                MUSIC_UI["moved"] = time.time()

            age = (time.time() - MUSIC_UI["moved"]) / 0.35
            slide = int(26 * (1 - age) ** 3) if age < 1 else 0

            for size in (27, 23, 20):
                font = (size, True)
                rows = wrap_text(lines[current], font, width)

                if len(rows) <= 2:
                    break

            rows = rows[:2]
            pitch = size + 6
            block = len(rows) * pitch
            span = max(0.5, min(end - start, 8.0))
            fraction = max(0.0, min(1.0, (position - start) / span))

            draw_karaoke(rows, font, column, centre + slide, pitch, fraction)

            side = (19, True)
            gap = block / 2 + 18

            for index, offset, level in (
                (current - 1, -gap, 1),
                (current - 2, -gap - 26, 2),
                (current + 1, gap, 1),
                (current + 2, gap + 26, 2)
            ):
                y = centre + offset + slide

                if 0 <= index < len(lines) and top + 6 <= y <= bottom - 6:
                    image = music_blur_text(fit_text(lines[index], side, width), side, level)
                    screen.blit(image, (column, int(y - image.get_height() / 2)))

        else:
            if lyrics_loading:
                note = "Searching lyrics..."
            elif title == "No music playing":
                note = "Play music on your phone"
            else:
                note = "No lyrics for this song"

            draw_text(note, column, centre - 10, MUSIC_WHITE, font_medium_bold)

            for index in range(9):
                height = 4 + (int(abs(math.sin(time.time() * 3 + index)) * 16) if playing else 0)
                pygame.draw.rect(
                    screen, soft,
                    (column + index * 12, centre + 36 - height, 7, height),
                    border_radius=3
                )

    else:
        for name, cx in layout["buttons"].items():
            big = name == "play_pause"
            dot(cx, layout["button_y"], 33 if big else 27,
                mix_colour(background[1], MUSIC_WHITE, 0.38 if big else 0.2))

            if big:
                draw_play_icon(cx, layout["button_y"], playing, MUSIC_WHITE)
            else:
                draw_skip_icon(cx, layout["button_y"], -1 if name == "previous" else 1, MUSIC_WHITE)

        with phone_command_lock:
            connected = phone_ip is not None

        draw_text(
            fit_text(
                phone_command_status if connected and phone_command_status else
                ("Phone connected" if connected else "Waiting for phone"),
                font_small, width
            ),
            column, 188, mix_colour(background[1], MUSIC_WHITE, 0.75), font_small
        )

    # switch: lyrics / controls
    for name, label in (("lyrics", "Lyrics"), ("controls", "Controls")):
        rect = layout["pills"][name]
        active = mode == name

        card(rect, MUSIC_WHITE if active else soft, 13)
        centered_text(
            label, rect[0] + rect[2] // 2, rect[1] + rect[3] // 2,
            background[1] if active else MUSIC_WHITE, font_label
        )


def handle_glass_touch(x, y):
    layout = music_layout()

    for name, rect in layout["pills"].items():
        if hit(rect, x, y):
            MUSIC_UI["mode"] = name

            if name == "controls":
                MUSIC_UI["full"] = False

            return

    if MUSIC_UI["mode"] == "controls":
        for name, cx in layout["buttons"].items():
            if abs(x - cx) <= 38 and abs(y - layout["button_y"]) <= 38:
                run_phone_command(name)
                return

        if not layout["full"] and hit(layout["art"], x, y):
            run_phone_command("refresh")

        return

    # tapping the lyrics widens them over the cover, and back
    if layout["top"] - 10 <= y <= layout["bottom"] and x >= layout["x"] - 10:
        MUSIC_UI["full"] = not MUSIC_UI["full"]
        return

    if hit(layout["art"], x, y):
        run_phone_command("refresh")


# =========================================================
# LYRICS PAGE
# =========================================================

def draw_lyrics():
    with music_lock:
        title = music_data["title"]
        loading = lyrics_loading

    lines, current = get_lyric_lines()

    card((16, 12, 448, 250), LAVENDER_SOFT, 28)

    if not lines:
        if loading:
            message = "Searching lyrics..."
        elif title == "No music playing":
            message = "Play music to see lyrics"
        else:
            message = "English lyrics unavailable"

        centered_text(message, 240, 125, TEXT, font_title)
        centered_text("Lyrics update automatically", 240, 160, MUTED, font_small)
        return

    if current > 0:
        centered_text(
            fit_text(lines[current - 1], font_medium, 410),
            240,
            42,
            MUTED,
            font_medium
        )

    # Largest size that fits the current line in three rows
    for size in (40, 34, 28, 22):
        font = (size, True)
        rows = wrap_text(lines[current], font, 410)

        if len(rows) <= 3:
            break

    rows = rows[:3]
    spacing = size + 10

    for number, row in enumerate(rows):
        centered_text(
            fit_text(row, font, 420),
            240,
            137 + (number - (len(rows) - 1) / 2) * spacing,
            TEXT,
            font
        )

    if current + 1 < len(lines):
        centered_text(
            fit_text(lines[current + 1], font_medium, 410),
            240,
            236,
            MUTED,
            font_medium
        )


# =========================================================
# CONTROL PAGE
# =========================================================

def draw_skip_icon(x, y, direction, color):
    for shift in (-10, 8):
        start = x + shift * direction
        pygame.draw.polygon(
            screen,
            color,
            [
                (start - 8 * direction, y - 11),
                (start + 9 * direction, y),
                (start - 8 * direction, y + 11)
            ]
        )


def draw_play_icon(x, y, playing, color):
    if playing:
        card((x - 12, y - 14, 8, 28), color, 3)
        card((x + 4, y - 14, 8, 28), color, 3)
    else:
        pygame.draw.polygon(
            screen,
            color,
            [(x - 9, y - 15), (x + 15, y), (x - 9, y + 15)]
        )


CONTROL_ART = {"source": None, "image": None}


def get_control_art(size):
    art = get_album_surface(160)

    if art is None:
        return None

    if CONTROL_ART["source"] is not art:
        CONTROL_ART["source"] = art
        CONTROL_ART["image"] = pygame.transform.smoothscale(art, (size, size))

    return CONTROL_ART["image"]


def draw_control():
    with music_lock:
        title = music_data["title"]
        artist = music_data["artist"]
        status = music_data["status"]

    with phone_command_lock:
        connected = phone_ip is not None

    # Cover
    art = get_control_art(156)

    if art:
        screen.blit(art, (16, 12))
    else:
        card((16, 12, 156, 156), LAVENDER_SOFT, 22)
        dot(94, 90, 52, LAVENDER)
        dot(94, 90, 20, PINK_SOFT)
        dot(94, 90, 5, LAVENDER)

    # Song information (tap the top half to refresh)
    card((182, 12, 282, 156), CARD, 24)
    draw_text(fit_text(title, font_title, 246), 200, 32, TEXT, font_title)
    draw_text(fit_text(artist, font_medium, 246), 200, 64, MUTED, font_medium)

    card((200, 94, 160, 24), MINT_SOFT if connected else PEACH_SOFT, 12)
    centered_text(
        "Phone connected" if connected else "Waiting for phone",
        280,
        106,
        MINT if connected else PEACH,
        font_label
    )

    draw_text(
        fit_text(phone_command_status, font_small, 246),
        200,
        128,
        TEXT,
        font_small
    )
    draw_text("Tap here to refresh", 200, 146, MUTED, font_small)

    # Button capsule
    card((16, 178, 448, 80), LAVENDER_SOFT, 40)
    draw_skip_icon(110, 218, -1, LAVENDER)
    dot(240, 218, 31, PINK_SOFT)
    draw_play_icon(240, 218, status.lower() == "playing", PINK)
    draw_skip_icon(370, 218, 1, LAVENDER)


# =========================================================
# SAVED SETTINGS AND DATA
# =========================================================

SETTINGS_FILE = os.path.join(CONFIG_DIR, "settings.json")
DATA_FILE = os.path.join(CONFIG_DIR, "data.json")
PHOTO_DIR = os.path.expanduser("~/DeskOS/Photos")

app_settings = {
    "face": 0,
    "camera_on": True,
    "pan_dir": -1,
    "tilt_dir": 1,
    "hflip": True,
    "vflip": False,
    "rotation": 0,
    "hidden": [],
    "order": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16],
    "voice": False,
    "voice_mac": "",
    "voice_mic": "",
    "voice_names": [],
    "voice_speaker_mic": True,
    "voice_engine": "espeak",
    "voice_wake_loose": True,
    "stocks_symbols": [],
    "yt_channel": "",
    "yt_key": "",
    "ig_user": "",
    "sports_view": 0,
    "gold_duty": 15.0
}

data_lock = threading.RLock()

user_data = {
    "alarms": [
        {"hour": 7, "minute": 0, "enabled": False},
        {"hour": 8, "minute": 30, "enabled": False},
        {"hour": 12, "minute": 0, "enabled": False},
        {"hour": 22, "minute": 0, "enabled": False}
    ],
    "reminders": []
}


def write_json_file(path, data):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        temporary = path + ".tmp"

        with open(temporary, "w") as f:
            json.dump(data, f)

        os.replace(temporary, path)

    except Exception as error:
        print("Save error:", error)


def read_json_file(path):
    try:
        with open(path, "r") as f:
            return json.load(f)

    except FileNotFoundError:
        return None

    except Exception as error:
        print("Load error:", path, error)
        return None


def load_app_settings():
    saved = read_json_file(SETTINGS_FILE)

    if isinstance(saved, dict):
        for key in app_settings:
            if key in saved:
                app_settings[key] = saved[key]


def save_app_settings():
    write_json_file(SETTINGS_FILE, app_settings)


def load_user_data():
    saved = read_json_file(DATA_FILE)

    if not isinstance(saved, dict):
        return

    with data_lock:
        alarms = saved.get("alarms")

        if isinstance(alarms, list):
            for index, alarm in enumerate(alarms[:4]):
                try:
                    user_data["alarms"][index] = {
                        "hour": int(alarm["hour"]) % 24,
                        "minute": int(alarm["minute"]) % 60,
                        "enabled": bool(alarm["enabled"])
                    }
                except Exception:
                    pass

        reminders = saved.get("reminders")

        if isinstance(reminders, list):
            user_data["reminders"] = [
                r for r in reminders
                if isinstance(r, dict) and "at" in r and "text" in r
            ]


def save_user_data():
    with data_lock:
        write_json_file(DATA_FILE, user_data)


# =========================================================
# SMALL UI HELPERS FOR THE NEW PAGES
# =========================================================

def hit(rect, x, y):
    return rect[0] <= x < rect[0] + rect[2] and rect[1] <= y < rect[1] + rect[3]


def button(rect, label, color, soft, font=None, active=False):
    radius = min(rect[3] // 2, 22)

    card(rect, color if active else soft, radius)
    centered_text(
        label,
        rect[0] + rect[2] / 2,
        rect[1] + rect[3] / 2,
        CARD if active else color,
        font or font_medium_bold
    )


# ---------------------------------------------------------
# Toast and alert
# ---------------------------------------------------------

toast_text = ""
toast_until = 0

alert = None
alert_lock = threading.Lock()
beep_sound = None


def show_toast(text, seconds=3.5):
    global toast_text, toast_until

    toast_text = text
    toast_until = time.time() + seconds


def draw_toast():
    if time.time() >= toast_until or not toast_text:
        return

    text = fit_text(toast_text, font_medium_bold, 400)
    width = render_text(text, font_medium_bold, TEXT).get_width() + 32

    card((WIDTH // 2 - width // 2, 6, width, 28), LAVENDER_SOFT, 14)
    centered_text(text, WIDTH // 2, 20, TEXT, font_medium_bold)


def make_beep():
    global beep_sound

    if beep_sound is not None:
        return beep_sound

    try:
        import array

        if not pygame.mixer.get_init():
            pygame.mixer.init(22050, -16, 1)

        samples = array.array("h")

        for index in range(int(22050 * 0.22)):
            fade = min(1.0, index / 400, (4851 - index) / 400)
            samples.append(
                int(9000 * max(0.0, fade) * math.sin(2 * math.pi * 880 * index / 22050))
            )

        beep_sound = pygame.mixer.Sound(buffer=samples.tobytes())

    except Exception as error:
        print("Sound not available:", error)
        beep_sound = False

    return beep_sound


def beep_worker(token):
    sound = make_beep()

    while running and alert is not None and alert.get("token") == token:
        if sound:
            try:
                sound.play()
            except Exception:
                pass

        time.sleep(1.0)


def trigger_alert(title, text, kind="alert"):
    global alert

    with alert_lock:
        token = time.time()
        alert = {
            "title": title,
            "text": text,
            "kind": kind,
            "started": time.time(),
            "token": token
        }

    stop_screensaver()
    threading.Thread(target=beep_worker, args=(token,), daemon=True).start()


def dismiss_alert():
    global alert

    with alert_lock:
        alert = None


def draw_bell(x, y, color, hole):
    dot(x, y - 6, 20, color)
    card((x - 20, y - 6, 40, 24, ), color, 4)
    card((x - 28, y + 14, 56, 8), color, 4)
    dot(x, y + 28, 6, color)


def draw_alert():
    current = alert

    if current is None:
        return

    if time.time() - current["started"] > 60:
        dismiss_alert()
        return

    flash = int((time.time() - current["started"]) * 2) % 2 == 0
    soft = PINK_SOFT if flash else PEACH_SOFT
    color = PINK if flash else PEACH

    card((0, 0, WIDTH, HEIGHT), soft, 0)
    draw_bell(WIDTH // 2, 70, color, soft)

    centered_text(current["title"], WIDTH // 2, 150, TEXT, font_value)

    rows = wrap_text(current["text"], font_large, 420)[:3]

    for number, row in enumerate(rows):
        centered_text(row, WIDTH // 2, 190 + number * 24, MUTED, font_large)

    centered_text("Tap to dismiss", WIDTH // 2, 290, color, font_medium_bold)


# =========================================================
# TIMER, STOPWATCH AND ALARM
# =========================================================

timer_mode = 0          # 0 timer, 1 stopwatch, 2 alarm

timer_left = 0.0
timer_total = 0.0
timer_running = False
timer_end = 0.0

stopwatch_running = False
stopwatch_started = 0.0
stopwatch_elapsed = 0.0
stopwatch_laps = []

alarm_selected = 0
alarm_last_fired = {}

TIMER_TABS = ["Timer", "Stopwatch", "Alarm"]
TIMER_TAB_RECTS = [(16 + i * 154, 12, 140, 34) for i in range(3)]


def format_clock(seconds, tenths=False):
    seconds = max(0.0, seconds)
    whole = int(seconds)
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)

    text = f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"

    if tenths:
        text += f".{int((seconds - whole) * 10)}"

    return text


def timer_remaining():
    if timer_running:
        return max(0.0, timer_end - time.monotonic())

    return timer_left


def timer_add(seconds):
    global timer_left, timer_end, timer_total

    if timer_running:
        timer_end = max(time.monotonic(), timer_end + seconds)
        timer_total = max(timer_total, timer_remaining())
    else:
        timer_left = max(0.0, timer_left + seconds)
        timer_total = max(timer_total, timer_left)


def timer_toggle():
    global timer_running, timer_left, timer_end, timer_total

    if timer_running:
        timer_left = timer_remaining()
        timer_running = False

    elif timer_left > 0:
        timer_end = time.monotonic() + timer_left
        timer_total = max(timer_total, timer_left)
        timer_running = True


def timer_reset():
    global timer_running, timer_left, timer_total

    timer_running = False
    timer_left = 0.0
    timer_total = 0.0


def stopwatch_time():
    if stopwatch_running:
        return stopwatch_elapsed + time.monotonic() - stopwatch_started

    return stopwatch_elapsed


def stopwatch_toggle():
    global stopwatch_running, stopwatch_started, stopwatch_elapsed

    if stopwatch_running:
        stopwatch_elapsed = stopwatch_time()
        stopwatch_running = False
    else:
        stopwatch_started = time.monotonic()
        stopwatch_running = True


def stopwatch_lap():
    if stopwatch_running or stopwatch_elapsed > 0:
        stopwatch_laps.append(stopwatch_time())
        del stopwatch_laps[:-20]


def stopwatch_reset():
    global stopwatch_running, stopwatch_elapsed

    stopwatch_running = False
    stopwatch_elapsed = 0.0
    stopwatch_laps.clear()


# geometry
TIMER_ADD_RECTS = [
    ((16 + i * 116, 168, 100, 38), label, seconds)
    for i, (label, seconds) in enumerate(
        (("+10 sec", 10), ("+1 min", 60), ("+5 min", 300), ("+10 min", 600))
    )
]
TIMER_RESET_RECT = (16, 214, 120, 44)
TIMER_START_RECT = (150, 214, 200, 44)
TIMER_MINUS_RECT = (364, 214, 100, 44)

SW_START_RECT = (16, 214, 210, 44)
SW_LAP_RECT = (240, 214, 110, 44)
SW_RESET_RECT = (364, 214, 100, 44)

ALARM_ROW_RECTS = [(16, 54 + i * 51, 232, 45) for i in range(4)]
ALARM_EDITOR_RECT = (260, 54, 204, 204)
ALARM_HOUR_MINUS = (270, 124, 88, 40)
ALARM_HOUR_PLUS = (366, 124, 88, 40)
ALARM_MIN_MINUS = (270, 170, 88, 40)
ALARM_MIN_PLUS = (366, 170, 88, 40)
ALARM_TOGGLE_RECT = (270, 214, 184, 38)


def draw_timer_tabs():
    for index, rect in enumerate(TIMER_TAB_RECTS):
        button(
            rect, TIMER_TABS[index], LAVENDER, LAVENDER_SOFT,
            active=index == timer_mode
        )


def draw_timer_page():
    draw_timer_tabs()

    if timer_mode == 0:
        remaining = timer_remaining()

        card((16, 54, 448, 106), CARD, 26)
        centered_text(
            format_clock(remaining), 240, 98,
            PINK if timer_running else TEXT, (60, True)
        )

        progress = (
            (1 - remaining / timer_total) * 100 if timer_total > 0 else 0
        )
        bar(48, 138, 384, progress, PINK, 8)

        for rect, label, _ in TIMER_ADD_RECTS:
            button(rect, label, BLUE, BLUE_SOFT)

        button(TIMER_RESET_RECT, "Reset", PEACH, PEACH_SOFT)
        button(
            TIMER_START_RECT,
            "Pause" if timer_running else "Start",
            PINK, PINK_SOFT, font_large, timer_running
        )
        button(TIMER_MINUS_RECT, "-1 min", MINT, MINT_SOFT)

    elif timer_mode == 1:
        card((16, 54, 448, 150), CARD, 26)
        centered_text(
            format_clock(stopwatch_time(), True), 240, 92,
            MINT if stopwatch_running else TEXT, (50, True)
        )

        for number, lap in enumerate(stopwatch_laps[-3:][::-1]):
            index = len(stopwatch_laps) - number
            draw_text(f"Lap {index}", 130, 126 + number * 24, MUTED, font_medium)
            right_text(format_clock(lap, True), 350, 126 + number * 24, TEXT, font_medium_bold)

        button(
            SW_START_RECT, "Stop" if stopwatch_running else "Start",
            MINT, MINT_SOFT, font_large, stopwatch_running
        )
        button(SW_LAP_RECT, "Lap", BLUE, BLUE_SOFT)
        button(SW_RESET_RECT, "Reset", PEACH, PEACH_SOFT)

    else:
        with data_lock:
            alarms = [dict(a) for a in user_data["alarms"]]

        for index, rect in enumerate(ALARM_ROW_RECTS):
            alarm = alarms[index]
            selected = index == alarm_selected

            card(rect, LAVENDER_SOFT if selected else CARD, 22)
            draw_text(
                f"{alarm['hour']:02d}:{alarm['minute']:02d}",
                rect[0] + 18, rect[1] + 7,
                TEXT if alarm["enabled"] else MUTED, font_value
            )

            card((rect[0] + 170, rect[1] + 12, 46, 22), MINT if alarm["enabled"] else TRACK, 11)
            dot(rect[0] + (205 if alarm["enabled"] else 181), rect[1] + 23, 8, CARD)

        alarm = alarms[alarm_selected]

        card(ALARM_EDITOR_RECT, CARD, 26)
        centered_text(
            f"{alarm['hour']:02d}:{alarm['minute']:02d}", 362, 94,
            TEXT, (46, True)
        )

        button(ALARM_HOUR_MINUS, "Hour -", BLUE, BLUE_SOFT)
        button(ALARM_HOUR_PLUS, "Hour +", BLUE, BLUE_SOFT)
        button(ALARM_MIN_MINUS, "Min -", PINK, PINK_SOFT)
        button(ALARM_MIN_PLUS, "Min +", PINK, PINK_SOFT)
        button(
            ALARM_TOGGLE_RECT,
            "Alarm ON" if alarm["enabled"] else "Alarm OFF",
            MINT, MINT_SOFT, active=alarm["enabled"]
        )


def handle_timer_touch(x, y):
    global timer_mode, alarm_selected

    for index, rect in enumerate(TIMER_TAB_RECTS):
        if hit(rect, x, y):
            timer_mode = index
            return

    if timer_mode == 0:
        for rect, _, seconds in TIMER_ADD_RECTS:
            if hit(rect, x, y):
                timer_add(seconds)
                return

        if hit(TIMER_START_RECT, x, y):
            timer_toggle()
        elif hit(TIMER_RESET_RECT, x, y):
            timer_reset()
        elif hit(TIMER_MINUS_RECT, x, y):
            timer_add(-60)

    elif timer_mode == 1:
        if hit(SW_START_RECT, x, y):
            stopwatch_toggle()
        elif hit(SW_LAP_RECT, x, y):
            stopwatch_lap()
        elif hit(SW_RESET_RECT, x, y):
            stopwatch_reset()

    else:
        for index, rect in enumerate(ALARM_ROW_RECTS):
            if hit(rect, x, y):
                if x >= rect[0] + 165:
                    with data_lock:
                        user_data["alarms"][index]["enabled"] = (
                            not user_data["alarms"][index]["enabled"]
                        )
                    save_user_data()

                alarm_selected = index
                return

        with data_lock:
            alarm = user_data["alarms"][alarm_selected]

            if hit(ALARM_HOUR_MINUS, x, y):
                alarm["hour"] = (alarm["hour"] - 1) % 24
            elif hit(ALARM_HOUR_PLUS, x, y):
                alarm["hour"] = (alarm["hour"] + 1) % 24
            elif hit(ALARM_MIN_MINUS, x, y):
                alarm["minute"] = (alarm["minute"] - 5) % 60
            elif hit(ALARM_MIN_PLUS, x, y):
                alarm["minute"] = (alarm["minute"] + 5) % 60
            elif hit(ALARM_TOGGLE_RECT, x, y):
                alarm["enabled"] = not alarm["enabled"]
            else:
                return

        save_user_data()


# =========================================================
# NOTIFICATIONS AND REMINDERS
# =========================================================

notify_lock = threading.Lock()
notifications = []          # newest first
notify_unread = 0
notify_view = 0             # 0 notifications, 1 reminders
notify_selected = 0
reminder_selected = 0

NOTIFY_TAB_RECTS = [(16, 12, 214, 34), (250, 12, 214, 34)]
NOTIFY_ROW_RECTS = [(16, 54 + i * 51, 448, 46) for i in range(3)]
NOTIFY_ACTION_RECTS = [(16 + i * 114, 214, 106, 44) for i in range(4)]


def add_notification(data):
    global notify_unread, notify_selected

    item = {
        "key": str(data.get("key") or time.time()),
        "app": str(data.get("app") or "App")[:40],
        "title": str(data.get("title") or "")[:120],
        "text": str(data.get("text") or "")[:300],
        "time": time.time()
    }

    with notify_lock:
        for index, old in enumerate(notifications):
            if old["key"] == item["key"]:
                del notifications[index]
                break

        notifications.insert(0, item)
        del notifications[30:]
        notify_selected = 0

        if current_page != P_NOTIFY:
            notify_unread += 1

    show_toast(f"{item['app']}: {item['title'] or item['text']}")


def add_reminder(text, after_seconds):
    after_seconds = max(5, min(30 * 86400, int(after_seconds)))

    with data_lock:
        user_data["reminders"].append({
            "id": str(time.time_ns()),
            "text": str(text or "Reminder")[:200],
            "at": time.time() + after_seconds
        })
        user_data["reminders"].sort(key=lambda r: r["at"])
        del user_data["reminders"][30:]

    save_user_data()
    show_toast("Reminder set")


def reminder_in(seconds):
    seconds = max(0, int(seconds))

    if seconds >= 86400:
        return f"{seconds // 86400}d {seconds % 86400 // 3600}h"

    if seconds >= 3600:
        return f"{seconds // 3600}h {seconds % 3600 // 60}m"

    if seconds >= 60:
        return f"{seconds // 60}m"

    return f"{seconds}s"


def window_start(selected, count, size=3):
    return max(0, min(selected - size + 1, count - size)) if selected >= size else 0


def draw_notify_page():
    for index, rect in enumerate(NOTIFY_TAB_RECTS):
        label = ("Notifications", "Reminders")[index]
        button(rect, label, PEACH, PEACH_SOFT, active=index == notify_view)

    if notify_view == 0:
        with notify_lock:
            items = list(notifications)

        if not items:
            card((16, 54, 448, 150), CARD, 26)
            centered_text("No notifications", 240, 118, TEXT, font_large)
            centered_text(
                "They appear here when your phone sends them",
                240, 148, MUTED, font_small
            )
        else:
            start = window_start(notify_selected, len(items))

            for row, rect in enumerate(NOTIFY_ROW_RECTS):
                number = start + row

                if number >= len(items):
                    break

                item = items[number]
                card(rect, LAVENDER_SOFT if number == notify_selected else CARD, 20)
                draw_text(fit_text(item["app"].upper(), font_label, 120), rect[0] + 16, rect[1] + 6, PEACH, font_label)
                right_text(time.strftime("%H:%M", time.localtime(item["time"])), rect[0] + 432, rect[1] + 6, MUTED, font_small)
                draw_text(
                    fit_text(item["title"] or item["text"], font_medium_bold, 410),
                    rect[0] + 16, rect[1] + 21, TEXT, font_medium_bold
                )

            if len(items) > 3:
                right_text(f"{notify_selected + 1} of {len(items)}", 464, 200, MUTED, font_small)

        labels = ("Remind 10m", "Remind 1h", "Dismiss", "Clear all")

        for rect, label in zip(NOTIFY_ACTION_RECTS, labels):
            button(rect, label, BLUE if "Remind" in label else PINK, BLUE_SOFT if "Remind" in label else PINK_SOFT, font_label)

    else:
        with data_lock:
            reminders = list(user_data["reminders"])

        if not reminders:
            card((16, 54, 448, 150), CARD, 26)
            centered_text("No reminders", 240, 118, TEXT, font_large)
            centered_text(
                "Set them from the phone app or with the buttons below",
                240, 148, MUTED, font_small
            )
        else:
            start = window_start(reminder_selected, len(reminders))

            for row, rect in enumerate(NOTIFY_ROW_RECTS):
                number = start + row

                if number >= len(reminders):
                    break

                reminder = reminders[number]
                card(rect, LAVENDER_SOFT if number == reminder_selected else CARD, 20)
                draw_text(
                    "in " + reminder_in(reminder["at"] - time.time()),
                    rect[0] + 16, rect[1] + 6, PEACH, font_label
                )
                right_text(
                    time.strftime("%a %H:%M", time.localtime(reminder["at"])),
                    rect[0] + 432, rect[1] + 6, MUTED, font_small
                )
                draw_text(
                    fit_text(reminder["text"], font_medium_bold, 410),
                    rect[0] + 16, rect[1] + 21, TEXT, font_medium_bold
                )

        for rect, label, color, soft in zip(
            NOTIFY_ACTION_RECTS,
            ("Delete", "Clear all", "+10 min", "+1 hour"),
            (PINK, PINK, BLUE, BLUE),
            (PINK_SOFT, PINK_SOFT, BLUE_SOFT, BLUE_SOFT)
        ):
            button(rect, label, color, soft, font_label)


def handle_notify_touch(x, y):
    global notify_view, notify_selected, reminder_selected

    for index, rect in enumerate(NOTIFY_TAB_RECTS):
        if hit(rect, x, y):
            notify_view = index
            return

    if notify_view == 0:
        with notify_lock:
            count = len(notifications)
            start = window_start(notify_selected, count)

            for row, rect in enumerate(NOTIFY_ROW_RECTS):
                if hit(rect, x, y) and start + row < count:
                    notify_selected = start + row
                    return

            if count == 0:
                return

            selected = min(notify_selected, count - 1)
            item = notifications[selected]

            if hit(NOTIFY_ACTION_RECTS[2], x, y):
                del notifications[selected]
                notify_selected = max(0, min(notify_selected, len(notifications) - 1))
                return

            if hit(NOTIFY_ACTION_RECTS[3], x, y):
                notifications.clear()
                notify_selected = 0
                return

        if hit(NOTIFY_ACTION_RECTS[0], x, y):
            add_reminder(f"{item['app']}: {item['title'] or item['text']}", 600)
        elif hit(NOTIFY_ACTION_RECTS[1], x, y):
            add_reminder(f"{item['app']}: {item['title'] or item['text']}", 3600)

    else:
        with data_lock:
            reminders = user_data["reminders"]
            start = window_start(reminder_selected, len(reminders))

            for row, rect in enumerate(NOTIFY_ROW_RECTS):
                if hit(rect, x, y) and start + row < len(reminders):
                    reminder_selected = start + row
                    return

            if hit(NOTIFY_ACTION_RECTS[0], x, y) and reminders:
                del reminders[min(reminder_selected, len(reminders) - 1)]
                reminder_selected = max(0, min(reminder_selected, len(reminders) - 1))

            elif hit(NOTIFY_ACTION_RECTS[1], x, y):
                reminders.clear()
                reminder_selected = 0

            elif hit(NOTIFY_ACTION_RECTS[2], x, y):
                pass
            elif hit(NOTIFY_ACTION_RECTS[3], x, y):
                pass
            else:
                return

        if hit(NOTIFY_ACTION_RECTS[2], x, y):
            add_reminder("Reminder", 600)
        elif hit(NOTIFY_ACTION_RECTS[3], x, y):
            add_reminder("Reminder", 3600)
        else:
            save_user_data()


# =========================================================
# TIMED EVENTS (timer, alarms, reminders)
# =========================================================

def process_events():
    global timer_running, timer_left

    now = time.monotonic()

    if timer_running and now >= timer_end:
        timer_running = False
        timer_left = 0.0
        trigger_alert("Timer finished", "Your timer is done.", "timer")

    current = datetime.now()
    key = (current.date(), current.hour, current.minute)

    with data_lock:
        for index, alarm in enumerate(user_data["alarms"]):
            if (
                alarm["enabled"]
                and alarm["hour"] == current.hour
                and alarm["minute"] == current.minute
                and alarm_last_fired.get(index) != key
            ):
                alarm_last_fired[index] = key
                trigger_alert(
                    "Alarm",
                    f"It is {alarm['hour']:02d}:{alarm['minute']:02d}",
                    "alarm"
                )

        wall = time.time()
        due = [r for r in user_data["reminders"] if r["at"] <= wall]

        if due:
            user_data["reminders"] = [
                r for r in user_data["reminders"] if r["at"] > wall
            ]

    if due:
        save_user_data()
        trigger_alert("Reminder", due[0]["text"], "reminder")


# =========================================================
# SCRIBBLE PAGE: shows only what you send from the phone app
# =========================================================
# Three kinds of scribble can be sent: a free-hand drawing, a typed
# quote, or pixel art. The Pi never edits them; it only shows them.

SCRIBBLE_FILE = os.path.join(CONFIG_DIR, "scribble.json")
SCRIBBLE_BOX = (12, 8, 456, 252)
SCRIBBLE_MAX_BODY = 160 * 1024
SCRIBBLE_MAX_STROKES = 300
SCRIBBLE_MAX_POINTS = 6000
HEX_COLOUR = re.compile(r"^#[0-9a-fA-F]{6}$")
GRID_DIGITS = "0123456789abcdefghijklmnopqrstuvwxyz"

scribble = {"type": "none"}
scribble_version = 0
scribble_cache = {"version": -1, "image": None}


def scribble_colour(value, default):
    if isinstance(value, str) and HEX_COLOUR.match(value):
        return value.upper()

    return default


def hex_rgb(text):
    return (int(text[1:3], 16), int(text[3:5], 16), int(text[5:7], 16))


def sanitize_scribble(data):
    """Checks what the phone sent and returns a clean copy.
    Raises ValueError with a short message when it is not usable."""
    if not isinstance(data, dict):
        raise ValueError("Bad scribble")

    kind = data.get("type")

    if kind in ("clear", "none"):
        return {"type": "none"}

    if kind == "draw":
        strokes_in = data.get("strokes")

        if not isinstance(strokes_in, list) or not strokes_in:
            raise ValueError("Nothing drawn")

        strokes = []
        total = 0

        for item in strokes_in[:SCRIBBLE_MAX_STROKES]:
            if not isinstance(item, dict) or not isinstance(item.get("p"), list):
                continue

            points = []

            for point in item["p"]:
                try:
                    x, y = float(point[0]), float(point[1])
                except (TypeError, ValueError, IndexError):
                    continue

                points.append([round(max(0.0, min(1.0, x)), 4), round(max(0.0, min(1.0, y)), 4)])

            points = points[:400]
            total += len(points)

            if not points:
                continue

            if total > SCRIBBLE_MAX_POINTS:
                break

            try:
                width = float(item.get("w", 0.01))
            except (TypeError, ValueError):
                width = 0.01

            strokes.append({
                "c": scribble_colour(item.get("c"), "#FFFFFF"),
                "w": round(max(0.003, min(0.08, width)), 4),
                "p": points
            })

        if not strokes:
            raise ValueError("Nothing drawn")

        return {
            "type": "draw",
            "bg": scribble_colour(data.get("bg"), "#101014"),
            "strokes": strokes
        }

    if kind == "quote":
        text = str(data.get("text", "")).strip()[:280]

        if not text:
            raise ValueError("Type a quote first")

        size = data.get("size", "auto")

        return {
            "type": "quote",
            "text": text,
            "author": str(data.get("author", "")).strip()[:60],
            "bg": scribble_colour(data.get("bg"), "#101014"),
            "fg": scribble_colour(data.get("fg"), "#FFFFFF"),
            "size": size if size in ("auto", "small", "medium", "large") else "auto",
            "bold": bool(data.get("bold", True))
        }

    if kind == "pixels":
        try:
            width, height = int(data.get("w")), int(data.get("h"))
        except (TypeError, ValueError):
            raise ValueError("Bad pixel size")

        if not (2 <= width <= 48 and 2 <= height <= 48):
            raise ValueError("Grid must be 2 to 48 cells")

        palette = data.get("palette")

        if not isinstance(palette, list) or not 2 <= len(palette) <= 36:
            raise ValueError("Bad palette")

        palette = [scribble_colour(item, "#000000") for item in palette]
        grid = str(data.get("grid", "")).lower()

        if len(grid) != width * height:
            raise ValueError("Grid size mismatch")

        for char in grid:
            index = GRID_DIGITS.find(char)

            if index < 0 or index >= len(palette):
                raise ValueError("Bad grid colour")

        return {
            "type": "pixels", "w": width, "h": height,
            "palette": palette, "grid": grid,
            "lines": bool(data.get("lines", False))
        }

    raise ValueError("Unknown scribble type")


def save_scribble():
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        temporary = SCRIBBLE_FILE + ".tmp"

        with open(temporary, "w", encoding="utf-8") as file:
            json.dump(scribble, file)

        os.replace(temporary, SCRIBBLE_FILE)
    except Exception as error:
        print("Scribble save error:", error)


def load_scribble():
    global scribble, scribble_version

    try:
        with open(SCRIBBLE_FILE, "r", encoding="utf-8") as file:
            scribble = sanitize_scribble(json.load(file))
    except Exception:
        scribble = {"type": "none"}

    scribble_version += 1


def set_scribble(clean):
    global scribble, scribble_version

    scribble = clean
    scribble_version += 1
    save_scribble()


def wrap_quote(text, font, max_width):
    lines = []

    for paragraph in text.split("\n"):
        words = paragraph.split()
        line = ""

        for word in words:
            test = (line + " " + word).strip()

            if not line or render_text(test, font, (255, 255, 255)).get_width() <= max_width:
                line = test
            else:
                lines.append(line)
                line = word

        lines.append(line)

    return lines


def build_quote_image(data, width, height):
    surface = pygame.Surface((width, height))
    surface.fill(hex_rgb(data["bg"]))
    colour = hex_rgb(data["fg"])
    margin = 22
    author = data.get("author", "")
    author_font = (15, False)
    author_height = 30 if author else 0
    sizes = {"small": [20], "medium": [28], "large": [40], "auto": [46, 40, 34, 30, 26, 22, 19, 16, 14]}[data["size"]]
    chosen = None

    for size in sizes:
        font = (size, data["bold"])
        lines = wrap_quote(data["text"], font, width - 2 * margin)
        line_height = int(size * 1.3)

        if len(lines) * line_height <= height - 2 * margin - author_height:
            chosen = (font, lines, line_height)
            break

    if chosen is None:
        font = (sizes[-1], data["bold"])
        line_height = int(sizes[-1] * 1.3)
        room = max(1, (height - 2 * margin - author_height) // line_height)
        lines = wrap_quote(data["text"], font, width - 2 * margin)[:room]
        lines[-1] = lines[-1][:max(0, len(lines[-1]) - 1)] + "…"
        chosen = (font, lines, line_height)

    font, lines, line_height = chosen
    block = len(lines) * line_height + author_height
    y = (height - block) // 2 + line_height // 2

    for line in lines:
        image = render_text(line, font, colour)
        surface.blit(image, ((width - image.get_width()) // 2, y - image.get_height() // 2))
        y += line_height

    if author:
        image = render_text("— " + author, author_font, tuple(int(v * 0.75 + 255 * 0.0) for v in colour))
        surface.blit(image, ((width - image.get_width()) // 2, y + 6 - image.get_height() // 2 + 6))

    return surface


def build_pixel_image(data, width, height):
    surface = pygame.Surface((width, height))
    surface.fill((16, 16, 20))
    cols, rows = data["w"], data["h"]
    cell = max(2, min((width - 8) // cols, (height - 8) // rows))
    left = (width - cell * cols) // 2
    top = (height - cell * rows) // 2
    palette = [hex_rgb(item) for item in data["palette"]]

    for index, char in enumerate(data["grid"]):
        colour = palette[GRID_DIGITS.find(char)]
        x, y = left + (index % cols) * cell, top + (index // cols) * cell
        pygame.draw.rect(surface, colour, (x, y, cell, cell))

    if data.get("lines") and cell >= 6:
        line_colour = (0, 0, 0)

        for column in range(cols + 1):
            pygame.draw.line(surface, line_colour, (left + column * cell, top), (left + column * cell, top + rows * cell), 1)

        for row in range(rows + 1):
            pygame.draw.line(surface, line_colour, (left, top + row * cell), (left + cols * cell, top + row * cell), 1)

    return surface


def build_draw_image(data, width, height):
    ss = 2
    surface = pygame.Surface((width * ss, height * ss))
    surface.fill(hex_rgb(data["bg"]))

    for stroke in data["strokes"]:
        colour = hex_rgb(stroke["c"])
        thickness = max(2, int(stroke["w"] * width * ss))
        points = [(int(x * width * ss), int(y * height * ss)) for x, y in stroke["p"]]

        if len(points) == 1:
            pygame.draw.circle(surface, colour, points[0], max(1, thickness // 2))
            continue

        pygame.draw.lines(surface, colour, False, points, thickness)

        if thickness > 4:
            for point in points:
                pygame.draw.circle(surface, colour, point, thickness // 2)

    return pygame.transform.smoothscale(surface, (width, height))


def scribble_image():
    """The picture for the current scribble, built once and kept."""
    if scribble_cache["version"] != scribble_version:
        width, height = SCRIBBLE_BOX[2], SCRIBBLE_BOX[3]
        image = None

        try:
            if scribble["type"] == "draw":
                image = build_draw_image(scribble, width, height)
            elif scribble["type"] == "quote":
                image = build_quote_image(scribble, width, height)
            elif scribble["type"] == "pixels":
                image = build_pixel_image(scribble, width, height)
        except Exception as error:
            print("Scribble draw error:", error)

        scribble_cache["image"] = image
        scribble_cache["version"] = scribble_version

    return scribble_cache["image"]


def draw_scribble_page():
    image = scribble_image()

    if image is not None:
        screen.blit(image, (SCRIBBLE_BOX[0], SCRIBBLE_BOX[1]))
        return

    card(SCRIBBLE_BOX, CARD, 24)
    centered_text("Scribble", 240, 104, TEXT, font_large)
    centered_text("Nothing here yet", 240, 138, MUTED, font_medium)
    centered_text("Open the Scribble tab in the DeskOS app", 240, 168, MUTED, font_small)
    centered_text("to draw, type a quote or make pixel art.", 240, 186, MUTED, font_small)



# =========================================================
# CAMERA PAGE
# =========================================================

PREVIEW_RECT = (16, 12, 287, 215)
CAM_BUTTON = (316, 12, 148, 38)
FOLLOW_BUTTON = (316, 56, 148, 38)
SHOT_BUTTON = (316, 100, 148, 56)
HINV_BUTTON = (316, 164, 70, 36)
VINV_BUTTON = (394, 164, 70, 36)

if IS_PRO:
    MIRROR_BUTTON = (316, 208, 70, 38)
    INVERT_BUTTON = (394, 208, 70, 38)
else:
    MIRROR_BUTTON = (316, 164, 70, 38)
    INVERT_BUTTON = (394, 164, 70, 38)


def draw_camera_preview(now, rect=None, overlay=True, radius=22):
    rect = rect or PREVIEW_RECT
    x, y, w, h = rect
    frame = latest_frame

    if not camera_running or frame is None or cv2 is None:
        card(rect, CARD, radius)

        if camera_busy:
            message = "Camera starting..."
        elif cv2 is None:
            message = "OpenCV missing"
        else:
            message = "Camera off"

        centered_text(
            message, x + w / 2, y + h / 2, MUTED,
            font_large if overlay else font_medium_bold
        )
        return

    shown = frame.copy()
    centre_x, centre_y = CAMERA_WIDTH // 2, CAMERA_HEIGHT // 2
    zone_w = int(PAN_DEADZONE * CAMERA_WIDTH / 2)
    zone_h = int(TILT_DEADZONE * CAMERA_HEIGHT / 2)

    if overlay:
        cv2.rectangle(
            shown,
            (centre_x - zone_w, centre_y - zone_h),
            (centre_x + zone_w, centre_y + zone_h),
            (255, 220, 120), 2
        )

    box = last_box

    if overlay and box is not None and now - last_box_time < 1.0:
        bx, by, bw, bh = box
        cv2.rectangle(shown, (bx, by), (bx + bw, by + bh), (150, 220, 120), 3)

    small = cv2.resize(shown, (w, h), interpolation=cv2.INTER_AREA)
    rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
    surface = pygame.image.frombuffer(rgb.tobytes(), (w, h), "RGB")

    # rounded corners
    surface = surface.convert_alpha()
    mask = pygame.Surface((w, h), pygame.SRCALPHA)
    mask.fill((0, 0, 0, 0))
    pygame.draw.rect(mask, (255, 255, 255, 255), mask.get_rect(), border_radius=radius)
    surface.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)

    screen.blit(surface, (x, y))

    if time.time() < flash_until:
        flash = pygame.Surface((w, h), pygame.SRCALPHA)
        flash.fill((255, 255, 255, 200))
        screen.blit(flash, (x, y))


def draw_camera_page():
    draw_camera_preview(time.monotonic())

    status_colour = PINK if tracking_enabled else MUTED
    draw_text(fit_text(status_message, font_medium_bold, 280), 22, 231, status_colour, font_medium_bold)
    draw_text(
        f"Pan {pan.angle:.0f}  Tilt {tilt.angle:.0f}  {detector_label()}",
        22, 247, MUTED, font_small
    )

    button(
        CAM_BUTTON, "Camera: ON" if camera_running else "Camera: OFF",
        MINT, MINT_SOFT, active=camera_running
    )
    button(
        FOLLOW_BUTTON, "Follow: ON" if tracking_enabled else "Follow: OFF",
        PINK, PINK_SOFT, active=tracking_enabled
    )
    button(SHOT_BUTTON, "Capture", LAVENDER, LAVENDER_SOFT, font_large, active=time.time() < flash_until)
    if IS_PRO:
        button(HINV_BUTTON, "H-INV" if pan.direction < 0 else "H-NORM", BLUE, BLUE_SOFT, font_label)
        button(VINV_BUTTON, "V-INV" if tilt.direction < 0 else "V-NORM", BLUE, BLUE_SOFT, font_label)

    button(MIRROR_BUTTON, "Mirror", PEACH, PEACH_SOFT, font_label, active=bool(app_settings["hflip"]))
    button(INVERT_BUTTON, "Invert", PEACH, PEACH_SOFT, font_label, active=bool(app_settings["vflip"]))

    if camera_running and detector_label() != "FACE":
        card((16, 230, 287, 28), PEACH_SOFT, 14)
        centered_text(
            fit_text(detector_note, font_small, 270), 160, 244, PEACH, font_small
        )


def handle_camera_touch(x, y):
    if hit(CAM_BUTTON, x, y):
        toggle_camera()
    elif hit(FOLLOW_BUTTON, x, y):
        toggle_follow()
    elif hit(SHOT_BUTTON, x, y):
        capture_photo()
    elif IS_PRO and hit(HINV_BUTTON, x, y):
        invert_axis(pan)
    elif IS_PRO and hit(VINV_BUTTON, x, y):
        invert_axis(tilt)
    elif hit(MIRROR_BUTTON, x, y):
        toggle_mirror()
    elif hit(INVERT_BUTTON, x, y):
        toggle_invert()


# =========================================================
# JOYSTICK PAGE: move the gimbal by hand
# =========================================================

JOY_PREVIEW = (12, 10, 200, 150)
JOY_CAPTURE = (12, 168, 200, 46)
JOY_CAMERA = (12, 222, 96, 34)
JOY_UP = (317, 12, 70, 70)
JOY_LEFT = (237, 92, 70, 70)
JOY_CENTRE = (317, 92, 70, 70)
JOY_RIGHT = (397, 92, 70, 70)
JOY_DOWN = (317, 172, 70, 70)
JOY_HINV = (237, 184, 70, 36)
JOY_VINV = (397, 184, 70, 36)
JOY_ARROWS = (
    ("up", JOY_UP), ("left", JOY_LEFT),
    ("right", JOY_RIGHT), ("down", JOY_DOWN)
)

JOY_PAN_STEP = 5.0
JOY_TILT_STEP = 5.0
JOY_HOLD_DELAY = 0.60
JOY_REPEAT = 0.10

joy_hold_arrow = None
joy_hold_start = 0.0
joy_last_step = 0.0
joy_hold_applied = False
joy_pressed = None


def joy_arrow_at(x, y):
    for name, rect in JOY_ARROWS:
        # a few pixels of slack around every arrow
        if (
            rect[0] - 3 <= x < rect[0] + rect[2] + 3
            and rect[1] - 3 <= y < rect[1] + rect[3] + 3
        ):
            return name

    return None


def joy_move(arrow):
    """Left / right move only the horizontal (pan) servo.
    Up / down move only the vertical (tilt) servo.
    The mirror setting does not change this. If a direction feels
    reversed for your mounting, use the H-INV / V-INV buttons."""
    global status_message

    if not servo_available:
        status_message = "SERVOS NOT FOUND"
        return

    if arrow == "right":
        pan.set_target(pan.get_target() + pan.direction * JOY_PAN_STEP)
    elif arrow == "left":
        pan.set_target(pan.get_target() - pan.direction * JOY_PAN_STEP)
    elif arrow == "down":
        tilt.set_target(tilt.get_target() + tilt.direction * JOY_TILT_STEP)
    elif arrow == "up":
        tilt.set_target(tilt.get_target() - tilt.direction * JOY_TILT_STEP)

    status_message = "MANUAL"


def joy_centre():
    global status_message

    if servo_available:
        pan.centre_now()
        tilt.centre_now()

    status_message = "CENTRED"


def joystick_update(now):
    """Called every frame: keeps moving while an arrow is held down."""
    global joy_hold_arrow, joy_hold_start, joy_last_step
    global joy_hold_applied, joy_pressed

    held = touch_raw

    if (
        current_page != P_JOY
        or wifi_active
        or alert is not None
        or saver_active
        or held is None
    ):
        joy_hold_arrow = None
        joy_pressed = None
        return

    x, y = normalize_touch(*held)
    arrow = joy_arrow_at(x, y)
    joy_pressed = arrow

    if arrow is None:
        joy_hold_arrow = None
        return

    if arrow != joy_hold_arrow:
        joy_hold_arrow = arrow
        joy_hold_start = now
        joy_last_step = now
        return

    if now - joy_hold_start >= JOY_HOLD_DELAY and now - joy_last_step >= JOY_REPEAT:
        joy_move(arrow)
        joy_last_step = now
        joy_hold_applied = True


def draw_joy_arrow(arrow, rect):
    pressed = joy_pressed == arrow
    card(rect, PINK if pressed else PINK_SOFT, 20)

    x = rect[0] + rect[2] // 2
    y = rect[1] + rect[3] // 2
    colour = CARD if pressed else PINK
    size = 14

    points = {
        "up": [(x, y - size), (x - size, y + size - 4), (x + size, y + size - 4)],
        "down": [(x, y + size), (x - size, y - size + 4), (x + size, y - size + 4)],
        "left": [(x - size, y), (x + size - 4, y - size), (x + size - 4, y + size)],
        "right": [(x + size, y), (x - size + 4, y - size), (x - size + 4, y + size)]
    }[arrow]

    pygame.draw.polygon(screen, colour, points)


def draw_joystick_page():
    draw_camera_preview(time.monotonic(), JOY_PREVIEW, overlay=False, radius=18)

    button(JOY_CAPTURE, "Capture", LAVENDER, LAVENDER_SOFT, font_large,
           active=time.time() < flash_until)
    button(
        JOY_CAMERA, "Cam ON" if camera_running else "Cam OFF",
        MINT, MINT_SOFT, font_label, active=camera_running
    )

    draw_text(f"Pan {pan.angle:.0f}   Tilt {tilt.angle:.0f}", 116, 224, TEXT, font_medium_bold)

    if not servo_available:
        note = "Servos not found"
    elif photo_status:
        note = photo_status
    else:
        note = "Hold an arrow to keep moving"

    draw_text(fit_text(note, font_small, 100), 116, 244, MUTED, font_small)

    for arrow, rect in JOY_ARROWS:
        draw_joy_arrow(arrow, rect)

    button(JOY_CENTRE, "Centre", PINK, PINK_SOFT, font_label)
    button(JOY_HINV, "H-INV" if pan.direction < 0 else "H-NORM", BLUE, BLUE_SOFT, font_label)
    button(JOY_VINV, "V-INV" if tilt.direction < 0 else "V-NORM", BLUE, BLUE_SOFT, font_label)
    draw_text("PAN", 247, 66, MUTED, font_small)
    draw_text("TILT", 399, 40, MUTED, font_small)


def handle_joy_touch(x, y):
    global joy_hold_applied

    arrow = joy_arrow_at(x, y)

    if arrow is not None:
        # a long press already moved the servo while it was held
        if joy_hold_applied:
            joy_hold_applied = False
        else:
            joy_move(arrow)

        return

    joy_hold_applied = False

    if hit(JOY_CENTRE, x, y):
        joy_centre()
    elif hit(JOY_CAPTURE, x, y):
        capture_photo()
    elif hit(JOY_CAMERA, x, y):
        toggle_camera()
    elif hit(JOY_HINV, x, y):
        invert_axis(pan)
    elif hit(JOY_VINV, x, y):
        invert_axis(tilt)


# =========================================================
# GALLERY
# =========================================================

gallery_files = []
gallery_index = 0
gallery_surface = None
gallery_surface_path = None
gallery_status = ""
gallery_confirm_until = 0
gallery_busy = False

GALLERY_IMAGE_RECT = (12, 12, 330, 248)
GALLERY_PREV = (352, 54, 54, 46)
GALLERY_NEXT = (414, 54, 54, 46)
GALLERY_SEND = (352, 108, 116, 46)
GALLERY_DELETE = (352, 162, 116, 46)


def gallery_refresh(select_newest=False):
    global gallery_files, gallery_index, gallery_surface_path

    try:
        names = [
            os.path.join(PHOTO_DIR, n) for n in os.listdir(PHOTO_DIR)
            if n.lower().endswith((".jpg", ".jpeg", ".png"))
        ]
    except OSError:
        names = []

    names.sort(reverse=True)
    gallery_files = names

    if select_newest:
        gallery_index = 0
    else:
        gallery_index = max(0, min(gallery_index, len(names) - 1))

    gallery_surface_path = None


def gallery_picture():
    global gallery_surface, gallery_surface_path

    if not gallery_files:
        return None

    path = gallery_files[min(gallery_index, len(gallery_files) - 1)]

    if path != gallery_surface_path:
        gallery_surface_path = path

        try:
            image = pygame.image.load(path).convert()
            width, height = GALLERY_IMAGE_RECT[2], GALLERY_IMAGE_RECT[3]
            scale = min(width / image.get_width(), height / image.get_height())
            size = (int(image.get_width() * scale), int(image.get_height() * scale))
            image = pygame.transform.smoothscale(image, size).convert_alpha()

            mask = pygame.Surface(size, pygame.SRCALPHA)
            mask.fill((0, 0, 0, 0))
            pygame.draw.rect(mask, (255, 255, 255, 255), mask.get_rect(), border_radius=20)
            image.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
            gallery_surface = image

        except Exception as error:
            print("Gallery picture error:", error)
            gallery_surface = None

    return gallery_surface


def draw_gallery_page():
    card(GALLERY_IMAGE_RECT, CARD, 22)
    picture = gallery_picture()

    if picture is not None:
        x, y, w, h = GALLERY_IMAGE_RECT
        screen.blit(
            picture,
            picture.get_rect(center=(x + w // 2, y + h // 2))
        )
    elif not gallery_files:
        centered_text("No photos yet", 177, 120, TEXT, font_large)
        centered_text("Take one on the Camera tab", 177, 148, MUTED, font_small)

    count = len(gallery_files)

    card((352, 12, 116, 34), LAVENDER_SOFT, 17)
    centered_text(
        f"{min(gallery_index + 1, count)} / {count}" if count else "0 / 0",
        410, 29, LAVENDER, font_medium_bold
    )

    button(GALLERY_PREV, "<", BLUE, BLUE_SOFT, font_large)
    button(GALLERY_NEXT, ">", BLUE, BLUE_SOFT, font_large)
    button(
        GALLERY_SEND, "Sending..." if gallery_busy else "Send to phone",
        MINT, MINT_SOFT, font_label
    )

    confirming = time.time() < gallery_confirm_until
    button(
        GALLERY_DELETE, "Tap again" if confirming else "Delete",
        PINK, PINK_SOFT, font_label, active=confirming
    )

    for number, row in enumerate(wrap_text(gallery_status, font_small, 112)[:4]):
        draw_text(row, 354, 218 + number * 14, MUTED, font_small)


def gallery_send():
    global gallery_status, gallery_busy

    if not gallery_files or gallery_busy:
        return

    path = gallery_files[min(gallery_index, len(gallery_files) - 1)]

    with phone_command_lock:
        target_ip = phone_ip

    if not target_ip:
        gallery_status = "Phone not connected"
        return

    gallery_busy = True
    gallery_status = "Sending..."

    def work():
        global gallery_status, gallery_busy

        try:
            with open(path, "rb") as f:
                data = f.read()

            response = requests.post(
                f"http://{target_ip}:{PHONE_COMMAND_PORT}/photo",
                data=data,
                headers={
                    "X-DeskOS-Token": PHONE_TOKEN,
                    "X-File-Name": os.path.basename(path),
                    "Content-Type": "image/jpeg"
                },
                timeout=30
            )

            ok = response.status_code == 200 and response.json().get("success")
            gallery_status = "Sent to your phone" if ok else "Phone refused it"

        except Exception as error:
            print("Photo send error:", error)
            gallery_status = "Phone unavailable"

        finally:
            gallery_busy = False

    threading.Thread(target=work, daemon=True).start()


def gallery_delete():
    global gallery_status, gallery_confirm_until

    if not gallery_files:
        return

    if time.time() >= gallery_confirm_until:
        gallery_confirm_until = time.time() + 3
        return

    gallery_confirm_until = 0
    path = gallery_files[min(gallery_index, len(gallery_files) - 1)]

    try:
        os.remove(path)
        gallery_status = "Deleted"
    except OSError as error:
        print("Delete error:", error)
        gallery_status = "Could not delete"

    gallery_refresh()


def handle_gallery_touch(x, y):
    global gallery_index, gallery_status, gallery_confirm_until

    count = len(gallery_files)

    if hit(GALLERY_PREV, x, y) and count:
        gallery_index = (gallery_index - 1) % count
        gallery_confirm_until = 0
        gallery_status = ""
    elif hit(GALLERY_NEXT, x, y) and count:
        gallery_index = (gallery_index + 1) % count
        gallery_confirm_until = 0
        gallery_status = ""
    elif hit(GALLERY_SEND, x, y):
        gallery_send()
    elif hit(GALLERY_DELETE, x, y):
        gallery_delete()


# =========================================================
# BOTTOM BAR: arrows and the icon of the current page
# =========================================================

PAGE_COLOURS = [
    "PINK", "BLUE", "LAVENDER", "PEACH", "YELLOW",
    "PINK", "MINT", "BLUE", "YELLOW", "LAVENDER", "PEACH",
    "MINT", "LAVENDER", "MINT",
    "YELLOW", "MINT", "LAVENDER"
]


def draw_chevron(x, y, direction, color):
    pygame.draw.lines(
        screen,
        color,
        False,
        [
            (x - 3 * direction, y - 6),
            (x + 3 * direction, y),
            (x - 3 * direction, y + 6)
        ],
        3
    )


def draw_page_icon(page, x, y, color, hole):
    if page == P_HOME:
        pygame.draw.polygon(screen, color, [(x - 10, y - 1), (x, y - 10), (x + 10, y - 1)])
        pygame.draw.rect(screen, color, (x - 6, y - 1, 13, 9))

    elif page == P_SYSTEM:
        for offset in (-4, 0, 4):
            pygame.draw.line(screen, color, (x + offset, y - 10), (x + offset, y + 10), 1)
            pygame.draw.line(screen, color, (x - 10, y + offset), (x + 10, y + offset), 1)

        card((x - 7, y - 7, 14, 14), color, 3)

    elif page == P_MUSIC:
        dot(x - 4, y + 5, 4, color)
        pygame.draw.line(screen, color, (x - 1, y + 5), (x - 1, y - 8), 2)
        pygame.draw.line(screen, color, (x - 1, y - 8), (x + 7, y - 5), 3)

    elif page == P_SCRIBBLE:
        pygame.draw.line(screen, color, (x - 6, y + 6), (x + 7, y - 7), 4)
        pygame.draw.polygon(screen, color, [(x - 10, y + 10), (x - 9, y + 3), (x - 3, y + 9)])
        pygame.draw.line(screen, color, (x + 3, y + 10), (x + 10, y + 10), 2)

    elif page == P_GLASS:
        pygame.draw.circle(screen, color, (x, y), 10, 2)
        dot(x - 2, y + 3, 3, color)
        pygame.draw.line(screen, color, (x + 1, y + 3), (x + 1, y - 5), 2)

    elif page == P_LYRICS:
        for row, width in enumerate((18, 12, 16)):
            card((x - 9, y - 7 + row * 6, width, 3), color, 1)

    elif page == P_CONTROL:
        pygame.draw.polygon(screen, color, [(x - 6, y - 8), (x + 8, y), (x - 6, y + 8)])

    elif page == P_EMO:
        card((x - 10, y - 5, 8, 10), color, 2)
        card((x + 2, y - 5, 8, 10), color, 2)

    elif page == P_TIMER:
        pygame.draw.circle(screen, color, (x, y + 1), 9, 2)
        pygame.draw.line(screen, color, (x, y + 1), (x, y - 4), 2)
        pygame.draw.line(screen, color, (x, y + 1), (x + 4, y + 3), 2)
        card((x - 3, y - 11, 6, 3), color, 1)

    elif page == P_CAMERA:
        card((x - 10, y - 6, 20, 15), color, 3)
        card((x - 4, y - 9, 8, 4), color, 1)
        dot(x, y + 2, 4, hole)
        dot(x, y + 2, 2, color)

    elif page == P_JOY:
        for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
            cx, cy = x + dx * 8, y + dy * 8
            pygame.draw.polygon(screen, color, [
                (cx + dx * 4, cy + dy * 4),
                (cx - dy * 4 - dx * 2, cy + dx * 4 - dy * 2),
                (cx + dy * 4 - dx * 2, cy - dx * 4 - dy * 2)
            ])

        dot(x, y, 3, color)

    elif page == P_GALLERY:
        pygame.draw.rect(screen, color, (x - 10, y - 8, 20, 16), 2, border_radius=3)
        pygame.draw.polygon(screen, color, [(x - 7, y + 5), (x - 2, y - 2), (x + 2, y + 3), (x + 5, y), (x + 8, y + 5)])

    elif page == P_NOTIFY:
        dot(x, y - 3, 7, color)
        card((x - 8, y - 3, 16, 8), color, 2)
        dot(x, y + 8, 2, color)

    elif page in (P_STOCKS, P_SPORTS, P_SOCIAL):
        draw_live_icon(page, x, y, color, hole)

    else:
        # game pad
        card((x - 12, y - 6, 24, 14), color, 6)
        pygame.draw.line(screen, hole, (x - 7, y), (x - 3, y), 2)
        pygame.draw.line(screen, hole, (x - 5, y - 2), (x - 5, y + 2), 2)
        dot(x + 4, y + 1, 2, hole)
        dot(x + 8, y - 1, 2, hole)


def draw_navigation():
    name = PAGE_COLOURS[current_page]
    color = globals()[name]

    card((16, 270, 70, 36), CARD, 18)
    card((394, 270, 70, 36), CARD, 18)
    draw_chevron(51, 288, -1, MUTED)
    draw_chevron(429, 288, 1, MUTED)

    if current_page == P_HOME:
        card((142, 266, 78, 42), PINK_SOFT, 21)
        card((260, 266, 78, 42), PINK_SOFT, 21)
        draw_chevron(181, 287, -1, PINK)
        draw_chevron(299, 287, 1, PINK)

    dot(240, 285, 18, color)
    draw_page_icon(current_page, 240, 285, CARD, color)
    centered_text(PAGE_NAMES[current_page], 240, 312, MUTED, font_small)

    if notify_unread > 0 and current_page != P_NOTIFY:
        dot(458, 272, 9, PINK)
        centered_text(str(min(notify_unread, 9)), 458, 272, CARD, font_label)


def on_page_change():
    global notify_unread, tracking_enabled, status_message

    close_power_menu()

    if current_page == P_NOTIFY:
        notify_unread = 0

    if current_page == P_JOY:
        tracking_enabled = False
        reset_tracking_state()
        status_message = "MANUAL"

    if current_page == P_GALLERY:
        gallery_refresh()

    if current_page == P_GAMES:
        games_enter()
    else:
        games_leave()

    print("Page:", current_page + 1, PAGES[current_page])


def sanitize_order(value):
    """A list with every page exactly once. Bad entries are dropped and
    missing pages are added at the end."""
    result = []

    if not isinstance(value, (list, tuple)):
        value = []

    for item in value:
        try:
            number = int(item)
        except (TypeError, ValueError):
            continue

        if 0 <= number < len(PAGES) and number not in result:
            result.append(number)

    for number in range(len(PAGES)):
        if number not in result:
            result.append(number)

    return result


def hidden_pages():
    """Tabs switched off in the phone app (Home can never be hidden)."""
    result = set()

    for item in app_settings.get("hidden", []):
        try:
            number = int(item)
        except (TypeError, ValueError):
            continue

        if 0 <= number < len(PAGES) and number != P_HOME:
            result.add(number)

    for number in range(len(PAGES)):
        if not page_available(number):
            result.add(number)

    return result


def visible_order():
    """The pages the arrows go through: the chosen order minus hidden tabs."""
    hidden = hidden_pages()
    result = [page for page in PAGE_ORDER if page not in hidden]
    return result or [P_HOME]


def step_page(step):
    """Next or previous visible page in the order chosen in the phone app."""
    global current_page

    order = visible_order()

    try:
        position = order.index(current_page)
    except ValueError:
        # a hidden tab was opened from the app: carry on from its place
        later = [p for p in PAGE_ORDER[PAGE_ORDER.index(current_page):] if p in order]
        earlier = [p for p in reversed(PAGE_ORDER[:PAGE_ORDER.index(current_page)]) if p in order]
        pick = (later if step > 0 else earlier) or order
        current_page = pick[0]
        on_page_change()
        return

    current_page = order[(position + step) % len(order)]
    on_page_change()


def process_ui_requests():
    global PAGE_ORDER, face_index, face_toast_until
    global current_page, last_activity

    while True:
        try:
            kind, value = ui_requests.get_nowait()
        except queue.Empty:
            return

        try:
            if kind == "order":
                PAGE_ORDER = sanitize_order(value)
                app_settings["order"] = list(PAGE_ORDER)
                save_app_settings()
                show_toast("Tab order updated")

            elif kind == "face":
                face_index = int(value) % FACE_COUNT
                face_toast_until = time.time() + 2.0
                app_settings["face"] = face_index
                save_app_settings()
                show_toast(f"Watch face {face_index + 1}: {face_name(face_index)}")

            elif kind == "theme":
                if value in THEMES and value != theme_mode:
                    set_theme(value)
                    show_toast(THEME_NAMES.get(value, value))

            elif kind == "eye":
                set_eye(value)
                show_toast("Eyes: " + str(value).title())

            elif kind == "hidden":
                clean = []

                for item in value:
                    try:
                        number = int(item)
                    except (TypeError, ValueError):
                        continue

                    if 0 <= number < len(PAGES) and number != P_HOME and number not in clean:
                        clean.append(number)

                app_settings["hidden"] = clean
                save_app_settings()

                if current_page in clean:
                    current_page = visible_order()[0]
                    on_page_change()

                show_toast("Tabs updated")

            elif kind == "camera":
                apply_camera_request(value)

            elif kind == "page":
                if 0 <= int(value) < len(PAGES) and page_available(int(value)):
                    current_page = int(value)
                    last_activity = time.time()

                    if saver_active:
                        stop_screensaver()

                    on_page_change()

            elif kind == "voice":
                voice_request(value)

            elif kind == "live":
                live_request(value)

            elif kind == "rotate":
                app_settings["rotation"] = 180 if int(value) == 180 else 0
                save_app_settings()
                show_toast("Screen turned" if app_settings["rotation"] else "Screen normal")

            elif kind == "joy":
                apply_joy_request(value)

            elif kind == "scribble":
                set_scribble(value["data"])

                if value.get("show") and page_available(P_SCRIBBLE):
                    current_page = P_SCRIBBLE
                    last_activity = time.time()

                    if saver_active:
                        stop_screensaver()

                    on_page_change()

                show_toast("Scribble cleared" if value["data"]["type"] == "none" else "New scribble")

            elif kind == "calibrate":
                ok = hand_calibrate(latest_frame) if camera_running else False
                show_toast("Hand colour saved" if ok else "Turn the camera on first")

        except Exception as error:
            print("Phone request error:", error)


def camera_status():
    return {
        "camera": bool(camera_running),
        "follow": bool(tracking_enabled),
        "mirror": bool(app_settings["hflip"]),
        "vflip": bool(app_settings["vflip"]),
        "invert": bool(app_settings["vflip"]),
        "edition": "pro" if IS_PRO else "standard",
        "pan": round(pan.angle, 1),
        "tilt": round(tilt.angle, 1),
        "servos": bool(servo_available),
        "driver": servo_driver,
        "steady": servo_driver.startswith("pigpio"),
        "status": status_message,
        "rejected_jumps": rejected_jumps,
        "busy": bool(camera_busy)
    }


def camera_preview_jpeg():
    frame = latest_frame

    if not camera_running or frame is None or cv2 is None:
        return None

    try:
        small = cv2.resize(frame, (320, 240), interpolation=cv2.INTER_AREA)
        ok, buffer = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 60])
        return buffer.tobytes() if ok else None
    except Exception:
        return None


def apply_camera_request(data):
    global tracking_enabled, status_message

    if "camera" in data and bool(data["camera"]) != bool(camera_running):
        toggle_camera()

    if "follow" in data and bool(data["follow"]) != bool(tracking_enabled):
        toggle_follow()

    if "mirror" in data and bool(data["mirror"]) != bool(app_settings["hflip"]):
        toggle_mirror()

    wanted = data.get("invert", data.get("vflip"))

    if wanted is not None and bool(wanted) != bool(app_settings["vflip"]):
        toggle_invert()

    if data.get("capture"):
        capture_photo()

    if data.get("centre") and IS_PRO:
        joy_centre()


def apply_joy_request(move):
    global tracking_enabled

    if not IS_PRO:
        return

    # a hand on the joystick always wins over automatic following
    if tracking_enabled:
        tracking_enabled = False
        reset_tracking_state()
        pan.set_target(pan.angle)
        tilt.set_target(tilt.angle)

    if move == "centre":
        joy_centre()
    else:
        joy_move(move)


def deskos_config():
    return {
        "version": "12.0",
        "edition": "pro" if IS_PRO else "standard",
        "face": face_index + 1,
        "face_count": FACE_COUNT,
        "face_names": [face_name(i) for i in range(FACE_COUNT)],
        "theme": theme_mode,
        "themes": [
            {
                "id": key,
                "name": THEME_NAMES[key],
                "dark": THEMES[key]["BASE"] == "dark",
                "bg": "#%02X%02X%02X" % THEMES[key]["BG_TOP"],
                "accent": "#%02X%02X%02X" % THEMES[key]["PINK"],
                "eye": "#%02X%02X%02X" % THEMES[key]["EYE"]
            }
            for key in THEME_ORDER
        ],
        "eye": eye_choice,
        "eyes": [
            {
                "id": key,
                "name": label,
                "color": "#%02X%02X%02X" % (colour if colour else THEMES[theme_mode]["EYE"])
            }
            for key, label, colour in EYE_OPTIONS
        ],
        "pages": [
            {"id": i, "name": PAGE_NAMES[i], "available": page_available(i)}
            for i in range(len(PAGES))
        ],
        "order": list(PAGE_ORDER),
        "hidden": sorted(hidden_pages()),
        "page": current_page,
        "rotation": int(app_settings.get("rotation", 0)),
        "scribble": {"type": scribble["type"], "version": scribble_version},
        "voice": voice_info(),
        "live": live_info()
    }


# =========================================================
# VISION: CAMERA, PERSON DETECTION AND SERVOS
# =========================================================

CAMERA_WIDTH = 640
CAMERA_HEIGHT = 480
CAMERA_FPS = 15

DETECT_WIDTH = 320
DETECT_HEIGHT = 240
DETECT_FPS = 6

# SG90 pins and the same servo numbers you calibrated
PAN_GPIO = 5
TILT_GPIO = 6

PAN_CENTRE = 0
PAN_MIN = -45
PAN_MAX = 45
PAN_SERVO_RANGE = (-45, 45)

# Tilt: -10 is DOWN, -30 is UP
TILT_CENTRE = -20
TILT_MIN = -30
TILT_MAX = -10
TILT_SERVO_RANGE = (-45, 5)

MIN_PULSE = 0.0005
MAX_PULSE = 0.0025

PAN_MAX_SPEED = 40.0
TILT_MAX_SPEED = 25.0
ACCELERATION = 120.0
DETACH_DELAY = 0.7

# How far the picture edge is from the centre, in servo units
PAN_UNITS_PER_HALF_FRAME = 13.5
TILT_UNITS_PER_HALF_FRAME = 5.7
TRACKING_GAIN = 0.7
PAN_DEADZONE = 0.12
TILT_DEADZONE = 0.15
MIN_TARGET_CHANGE = 0.5
MIN_CONSECUTIVE_HITS = 4
SMOOTHING = 0.6
LOST_RETURN_SECONDS = 12

# Steadiness guards. One false detection must never swing the camera.
AIM_STEP_PAN = 4.0       # most a single detection may move the pan target
AIM_STEP_TILT = 2.0
JUMP_LIMIT = 0.55        # a detection this far (-1..1) from the last one
JUMP_CONFIRMS = 4        # ...needs this many agreeing detections in a row
JUMP_AGREE = 0.25
TRACK_STALE = 1.5        # seconds before the last position is forgotten

MIN_FACE_SIZE = 28
MIN_PERSON_WIDTH = 25
MIN_PERSON_HEIGHT = 50

CASCADE_NAME = "haarcascade_frontalface_default.xml"
CASCADE_URL = (
    "https://raw.githubusercontent.com/opencv/opencv/4.x/"
    "data/haarcascades/" + CASCADE_NAME
)


class Axis:
    """One SG90 servo that glides smoothly to a target."""

    def __init__(
        self, name, centre, low, high, direction,
        units_per_half, deadzone, max_speed
    ):
        self.name = name
        self.centre = centre
        self.low = low
        self.high = high
        self.direction = direction
        self.units_per_half = units_per_half
        self.deadzone = deadzone
        self.max_speed = max_speed
        self.servo = None

        self.angle = float(centre)
        self.target = float(centre)
        self.velocity = 0.0
        self.last_written = None
        self.attached = False
        self.last_move = time.monotonic()
        self.lock = threading.Lock()

    def clamp(self, value):
        return max(self.low, min(self.high, value))

    def set_target(self, value):
        with self.lock:
            self.target = self.clamp(value)

    def get_target(self):
        with self.lock:
            return self.target

    def aim(self, angle_at_capture, error):
        """error: -1..1, positive = person is right of / below centre."""
        if abs(error) < self.deadzone:
            return False

        wanted = self.clamp(
            angle_at_capture
            + self.direction * error * self.units_per_half * TRACKING_GAIN
        )

        if abs(wanted - self.get_target()) < MIN_TARGET_CHANGE:
            return False

        # never jump: a single detection can only nudge the target
        cap = AIM_STEP_PAN if self.name == "PAN" else AIM_STEP_TILT
        current = self.get_target()
        wanted = max(current - cap, min(current + cap, wanted))

        self.set_target(wanted)
        return True

    def write(self):
        # an SG90 cannot resolve less than half a unit
        value = round(self.angle * 2) / 2

        if value != self.last_written and self.servo is not None:
            self.servo.angle = value
            self.last_written = value
            self.attached = True

    def detach(self):
        if self.servo is not None and self.attached:
            try:
                self.servo.detach()
            except Exception:
                pass

        self.attached = False

    def step(self, dt, now):
        target = self.get_target()
        distance = target - self.angle

        if abs(distance) < 0.15 and abs(self.velocity) < 1.0:
            self.velocity = 0.0

            if self.angle != target:
                self.angle = target
                self.write()
                self.last_move = now

            elif self.attached and now - self.last_move > DETACH_DELAY:
                self.detach()

            return

        speed = min(self.max_speed, 3.0 * abs(distance) + 1.0)
        wanted = math.copysign(speed, distance)
        change = ACCELERATION * dt

        self.velocity += max(-change, min(change, wanted - self.velocity))

        move = self.velocity * dt

        if move * distance > 0 and abs(move) >= abs(distance):
            self.angle = target
            self.velocity = 0.0
        else:
            self.angle = self.clamp(self.angle + move)

        self.write()
        self.last_move = now

    def centre_now(self):
        self.set_target(self.centre)


pan = Axis(
    "PAN", PAN_CENTRE, PAN_MIN, PAN_MAX, -1,
    PAN_UNITS_PER_HALF_FRAME, PAN_DEADZONE, PAN_MAX_SPEED
)

tilt = Axis(
    "TILT", TILT_CENTRE, TILT_MIN, TILT_MAX, 1,
    TILT_UNITS_PER_HALF_FRAME, TILT_DEADZONE, TILT_MAX_SPEED
)

servo_available = False
servo_driver = "none"


def initialize_servos():
    global servo_available, servo_driver

    if not IS_PRO:
        servo_driver = "not used (DeskOS without servos)"
        return False

    pan.direction = app_settings["pan_dir"]
    tilt.direction = app_settings["tilt_dir"]

    if AngularServo is None:
        servo_driver = "gpiozero missing"
        return False

    factory = None
    servo_driver = "software timing (may jitter)"

    try:
        from gpiozero.pins.pigpio import PiGPIOFactory

        factory = PiGPIOFactory()
        servo_driver = "pigpio (steady)"

    except Exception:
        print("WARNING: pigpio is not running. Servos WILL jitter and twitch.")
        print("Fix: sudo systemctl enable --now pigpiod")

    try:
        for axis, gpio, servo_range in (
            (pan, PAN_GPIO, PAN_SERVO_RANGE),
            (tilt, TILT_GPIO, TILT_SERVO_RANGE)
        ):
            axis.servo = AngularServo(
                gpio,
                min_angle=servo_range[0],
                max_angle=servo_range[1],
                initial_angle=axis.centre,
                min_pulse_width=MIN_PULSE,
                max_pulse_width=MAX_PULSE,
                frame_width=0.020,
                pin_factory=factory
            )

            axis.last_written = axis.centre
            axis.attached = True
            axis.last_move = time.monotonic()

        servo_available = True
        print("Servos ready:", servo_driver)
        return True

    except Exception as error:
        print("Servo error:", error)
        servo_driver = "error"
        servo_available = False
        return False


def park_servos():
    """Move to the centre before letting go."""
    if not servo_available:
        return

    pan.centre_now()
    tilt.centre_now()

    end = time.monotonic() + 2.0

    while time.monotonic() < end:
        pan.step(0.02, time.monotonic())
        tilt.step(0.02, time.monotonic())

        if pan.angle == pan.centre and tilt.angle == tilt.centre:
            break

        time.sleep(0.02)


def close_servos():
    global servo_available

    for axis in (pan, tilt):
        try:
            if axis.servo is not None:
                axis.servo.detach()
                axis.servo.close()
        except Exception as error:
            print("Servo shutdown warning:", error)

        axis.servo = None

    servo_available = False


def servo_loop():
    last = time.monotonic()

    while running:
        now = time.monotonic()
        dt = min(now - last, 0.1)
        last = now

        if servo_available:
            for axis in (pan, tilt):
                try:
                    axis.step(dt, now)
                except Exception as error:
                    print("Servo step error:", error)

        time.sleep(0.02)


# ---------------------------------------------------------
# Camera
# ---------------------------------------------------------

camera = None
camera_running = False
camera_busy = False
camera_lock = threading.Lock()

latest_frame = None
latest_frame_time = 0


def start_camera():
    global camera, camera_running

    if camera_running:
        return True

    if Picamera2 is None:
        print("picamera2 is not installed.")
        return False

    try:
        new_camera = Picamera2()

        options = {}

        if Transform is not None:
            options["transform"] = Transform(
                hflip=int(bool(app_settings["hflip"])),
                vflip=int(bool(app_settings["vflip"]))
            )

        config = new_camera.create_preview_configuration(
            main={
                "size": (CAMERA_WIDTH, CAMERA_HEIGHT),
                "format": "RGB888"
            },
            controls={
                "FrameDurationLimits": (
                    int(1_000_000 / CAMERA_FPS),
                    int(1_000_000 / CAMERA_FPS)
                )
            },
            buffer_count=2,
            **options
        )

        new_camera.configure(config)
        new_camera.start()
        time.sleep(1)

        with camera_lock:
            camera = new_camera
            camera_running = True

        print("Camera started.")
        return True

    except Exception as error:
        print("Camera error:", error)

        with camera_lock:
            camera = None
            camera_running = False

        return False


def stop_camera():
    global camera, camera_running, latest_frame

    with camera_lock:
        old = camera
        camera = None
        camera_running = False
        latest_frame = None

    if old is not None:
        try:
            old.stop()
            old.close()
        except Exception as error:
            print("Camera shutdown warning:", error)

    print("Camera stopped.")


def run_camera_job(job):
    """Start, stop or restart the camera without freezing the screen."""
    global camera_busy

    if camera_busy:
        return

    camera_busy = True

    def work():
        global camera_busy

        try:
            job()
        finally:
            camera_busy = False

    threading.Thread(target=work, daemon=True).start()


def camera_loop():
    global latest_frame, latest_frame_time

    last_submit = 0

    while running:
        with camera_lock:
            active = camera if camera_running else None

            if active is not None:
                try:
                    frame = active.capture_array()
                except Exception as error:
                    print("Camera capture error:", error)
                    frame = None
            else:
                frame = None

        if frame is None:
            time.sleep(0.1 if active is None else 0.5)
            continue

        now = time.monotonic()
        latest_frame = frame
        latest_frame_time = now

        if want_detection() and now - last_submit >= 1.0 / DETECT_FPS:
            submit_frame(frame, now)
            last_submit = now

        check_lost(now)


# ---------------------------------------------------------
# Detection
# ---------------------------------------------------------

face_cascade = None
hog = None
detector_note = "Starting..."


def find_cascade():
    folders = []

    try:
        folders.append(cv2.data.haarcascades)
    except Exception:
        pass

    folders += [
        CONFIG_DIR,
        "/usr/share/opencv4/haarcascades",
        "/usr/share/opencv/haarcascades",
        "/usr/local/share/opencv4/haarcascades"
    ]

    for folder in folders:
        path = os.path.join(folder, CASCADE_NAME)

        try:
            if os.path.exists(path) and os.path.getsize(path) > 100000:
                return path
        except OSError:
            pass

    return None


def load_face_detector():
    global face_cascade, detector_note

    path = find_cascade()

    if path is None:
        return False

    cascade = cv2.CascadeClassifier(path)

    if cascade.empty():
        return False

    face_cascade = cascade
    detector_note = "Face detector ready"
    print("Face detector loaded:", path)
    return True


def download_face_file():
    global detector_note

    detector_note = "Downloading face file..."

    try:
        response = requests.get(CASCADE_URL, timeout=30)
        response.raise_for_status()

        if len(response.content) < 100000:
            raise ValueError("file too small")

        os.makedirs(CONFIG_DIR, exist_ok=True)
        path = os.path.join(CONFIG_DIR, CASCADE_NAME)

        with open(path + ".tmp", "wb") as f:
            f.write(response.content)

        os.replace(path + ".tmp", path)

        if not load_face_detector():
            detector_note = "Face file is not valid"

    except Exception as error:
        detector_note = "Face file missing. Run: sudo apt install opencv-data"
        print("Face file download failed:", error)


def load_detectors():
    global hog, detector_note

    if cv2 is None:
        detector_note = "OpenCV missing: sudo apt install python3-opencv"
        return

    try:
        hog = cv2.HOGDescriptor()
        hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())
    except Exception as error:
        print("Body detector error:", error)
        hog = None

    if not load_face_detector():
        threading.Thread(target=download_face_file, daemon=True).start()


def detector_label():
    if face_cascade is not None:
        return "FACE"

    if cv2 is None:
        return "NO OPENCV"

    return "BODY ONLY"


def detect(gray, previous):
    """Return (x, y, w, h, aim_x, aim_y) in detection pixels, or None."""
    if face_cascade is not None:
        gray = cv2.equalizeHist(gray)

        boxes = face_cascade.detectMultiScale(
            gray,
            scaleFactor=1.1,
            minNeighbors=6,
            minSize=(MIN_FACE_SIZE, MIN_FACE_SIZE)
        )

        # a face is roughly square; wall patterns and curtains are not
        boxes = [
            b for b in boxes
            if 0.75 <= b[2] / float(max(1, b[3])) <= 1.35
        ]
        aim_height = 0.5

    elif hog is not None:
        found, _ = hog.detectMultiScale(
            gray, winStride=(8, 8), padding=(8, 8), scale=1.05
        )
        boxes = [
            b for b in found
            if b[2] >= MIN_PERSON_WIDTH and b[3] >= MIN_PERSON_HEIGHT
        ]
        aim_height = 0.2

    else:
        return None

    if len(boxes) == 0:
        return None

    if previous is None:
        x, y, w, h = max(boxes, key=lambda b: b[2] * b[3])
    else:
        x, y, w, h = min(
            boxes,
            key=lambda b: (
                (b[0] + b[2] / 2 - previous[0]) ** 2
                + (b[1] + b[3] / 2 - previous[1]) ** 2
            )
        )

    return (
        int(x), int(y), int(w), int(h),
        x + w / 2, y + h * aim_height
    )


job_lock = threading.Lock()
pending_job = None

tracking_enabled = False
status_message = "FOLLOW OFF"

last_box = None
last_box_time = 0
last_seen = 0
last_centre = None
person_error = None

hits = 0
misses = 0
smooth = None


def want_detection():
    return (
        camera_running
        and cv2 is not None
        and (
            tracking_enabled
            or current_page in (P_EMO, P_CAMERA)
        )
    )


def reset_tracking_state():
    global hits, misses, smooth, last_centre, last_box, person_error

    hits = 0
    misses = 0
    smooth = None
    last_centre = None
    last_box = None
    person_error = None


def person_look():
    """(x, y) from -1 to 1 while a person was seen a moment ago."""
    if not camera_running or person_error is None:
        return None

    if time.monotonic() - last_seen > 1.5:
        return None

    return person_error


track_last = None          # (error_x, error_y, time) of the last accepted detection
jump_candidate = None      # (error_x, error_y, votes)
rejected_jumps = 0


def jump_check(error_x, error_y, when):
    """True when the detection can be trusted. A sudden large jump is
    only believed after several detections agree on the new place."""
    global track_last, jump_candidate, rejected_jumps

    if track_last is None or when - track_last[2] > TRACK_STALE:
        track_last = (error_x, error_y, when)
        jump_candidate = None
        return True

    far = math.hypot(error_x - track_last[0], error_y - track_last[1])

    if far <= JUMP_LIMIT:
        track_last = (error_x, error_y, when)
        jump_candidate = None
        return True

    if (
        jump_candidate is not None
        and math.hypot(error_x - jump_candidate[0], error_y - jump_candidate[1]) < JUMP_AGREE
    ):
        votes = jump_candidate[2] + 1
    else:
        votes = 1

    jump_candidate = (error_x, error_y, votes)

    if votes >= JUMP_CONFIRMS:
        track_last = (error_x, error_y, when)
        jump_candidate = None
        return True

    rejected_jumps += 1
    return False


def handle_detection(result, pan_angle, tilt_angle, when):
    global hits, misses, smooth, last_seen, last_centre
    global last_box, last_box_time, status_message, person_error

    if result is None:
        misses += 1
        hits = 0
        last_box = None

        if misses >= 3:
            smooth = None
            last_centre = None
            person_error = None

            if tracking_enabled:
                status_message = "SEARCHING"

        return

    x, y, w, h, aim_x, aim_y = result

    if not jump_check(
        aim_x / (DETECT_WIDTH / 2) - 1, aim_y / (DETECT_HEIGHT / 2) - 1, when
    ):
        # looks like a false detection far from where you were
        hits = 0
        last_box = None

        if tracking_enabled:
            status_message = "CHECKING"

        return

    misses = 0
    hits += 1
    last_seen = when
    last_centre = (aim_x, aim_y)

    scale = CAMERA_WIDTH / DETECT_WIDTH
    last_box = (
        int(x * scale), int(y * scale), int(w * scale), int(h * scale)
    )
    last_box_time = when

    # -1 (left / top) to +1 (right / bottom)
    error_x = aim_x / (DETECT_WIDTH / 2) - 1
    error_y = aim_y / (DETECT_HEIGHT / 2) - 1

    if smooth is None:
        smooth = (error_x, error_y)
    else:
        smooth = (
            SMOOTHING * error_x + (1 - SMOOTHING) * smooth[0],
            SMOOTHING * error_y + (1 - SMOOTHING) * smooth[1]
        )

    person_error = smooth

    if not tracking_enabled or not servo_available:
        return

    if hits < MIN_CONSECUTIVE_HITS:
        status_message = "FOUND YOU"
        return

    # The camera picture can be mirrored. A person on the right of a
    # mirrored picture is on the camera's left, so the error flips with it.
    sign_x = -1 if app_settings["hflip"] else 1
    sign_y = -1 if app_settings["vflip"] else 1

    moved_x = pan.aim(pan_angle, smooth[0] * sign_x)
    moved_y = tilt.aim(tilt_angle, smooth[1] * sign_y)

    status_message = "FOLLOWING" if (moved_x or moved_y) else "CENTRED"


def detection_loop():
    global pending_job

    while running:
        with job_lock:
            job = pending_job
            pending_job = None

        if job is None:
            time.sleep(0.02)
            continue

        gray, pan_angle, tilt_angle, when = job

        try:
            result = detect(gray, last_centre)
            handle_detection(result, pan_angle, tilt_angle, when)

        except Exception as error:
            print("Detection error:", error)
            time.sleep(0.2)


def submit_frame(frame, now):
    global pending_job

    small = cv2.resize(
        frame,
        (DETECT_WIDTH, DETECT_HEIGHT),
        interpolation=cv2.INTER_AREA
    )

    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)

    # remember where the servos were when this picture was taken
    job = (gray, pan.angle, tilt.angle, now)

    with job_lock:
        pending_job = job


def check_lost(now):
    global status_message

    if (
        tracking_enabled
        and LOST_RETURN_SECONDS > 0
        and last_seen
        and now - last_seen > LOST_RETURN_SECONDS
        and (
            pan.get_target() != pan.centre
            or tilt.get_target() != tilt.centre
        )
    ):
        pan.centre_now()
        tilt.centre_now()
        status_message = "LOST - CENTRING"


# ---------------------------------------------------------
# Actions used by the Camera page
# ---------------------------------------------------------

flash_until = 0
photo_status = ""


def toggle_camera():
    global tracking_enabled, status_message

    if camera_busy:
        return

    if camera_running:
        tracking_enabled = False
        status_message = "FOLLOW OFF"
        app_settings["camera_on"] = False
        run_camera_job(stop_camera)
    else:
        app_settings["camera_on"] = True
        run_camera_job(start_camera)

    save_app_settings()


def toggle_follow():
    global tracking_enabled, status_message

    if not camera_running:
        status_message = "TURN THE CAMERA ON"
        return

    if not servo_available:
        status_message = "SERVOS NOT FOUND"
        return

    tracking_enabled = not tracking_enabled
    reset_tracking_state()

    if tracking_enabled:
        status_message = "SEARCHING"
    else:
        status_message = "FOLLOW OFF"
        pan.set_target(pan.angle)
        tilt.set_target(tilt.angle)


def invert_axis(axis):
    axis.direction = -axis.direction

    if axis is pan:
        app_settings["pan_dir"] = axis.direction
    else:
        app_settings["tilt_dir"] = axis.direction

    save_app_settings()


def toggle_mirror():
    app_settings["hflip"] = not app_settings["hflip"]
    save_app_settings()

    if camera_running:
        def restart():
            stop_camera()
            start_camera()

        run_camera_job(restart)


def toggle_invert():
    """Upside-down camera picture. On the Pro version the follow
    direction is corrected for it as well (see the tracking code)."""
    app_settings["vflip"] = not app_settings["vflip"]
    save_app_settings()

    if camera_running:
        def restart():
            stop_camera()
            start_camera()

        run_camera_job(restart)


def capture_photo():
    global flash_until, photo_status

    frame = latest_frame

    if not camera_running or frame is None or cv2 is None:
        photo_status = "Camera is off"
        return

    flash_until = time.time() + 0.25
    photo_status = "Saving..."

    def save():
        global photo_status

        try:
            os.makedirs(PHOTO_DIR, exist_ok=True)
            name = datetime.now().strftime("IMG_%Y%m%d_%H%M%S.jpg")
            path = os.path.join(PHOTO_DIR, name)

            if cv2.imwrite(path, frame, [cv2.IMWRITE_JPEG_QUALITY, 92]):
                photo_status = "Saved " + name
                gallery_refresh(select_newest=True)
            else:
                photo_status = "Could not save"

        except Exception as error:
            print("Photo error:", error)
            photo_status = "Could not save"

    threading.Thread(target=save, daemon=True).start()


# =========================================================
# WI-FI SETUP (shown every time DeskOS starts)
# =========================================================

wifi_active = False
wifi_stage = "list"            # list, password, connecting, done
wifi_networks = []
wifi_scan_busy = False
wifi_scroll = 0
wifi_selected = None
wifi_password = ""
wifi_show = False
wifi_layer = "abc"
wifi_shift = False
wifi_message = ""
wifi_current = ""              # name of the network we are connected to
wifi_ip = ""
wifi_done_at = 0.0
wifi_tool_missing = False
wifi_lock = threading.Lock()

WIFI_ROWS = 4
WIFI_ROW_RECTS = [(16, 52 + i * 46, 352, 42) for i in range(WIFI_ROWS)]
WIFI_UP = (380, 52, 84, 38)
WIFI_DOWN = (380, 96, 84, 38)
WIFI_RESCAN = (380, 140, 84, 38)
WIFI_SKIP = (380, 184, 84, 48)

WIFI_FIELD = (6, 4, 332, 38)
WIFI_EYE = (344, 4, 130, 38)
WIFI_DONE_BUTTON = (130, 244, 220, 50)

KEY_H = 42
KEY_GAP = 4
KEY_ROWS_Y = [48 + i * (KEY_H + KEY_GAP) for i in range(5)]

KEYS_ABC = ["1234567890", "qwertyuiop", "asdfghjkl", "zxcvbnm"]
KEYS_SYM = ["1234567890", "-/:;()$&@\"", ".,?!'#%+=", "_\\|<>[]"]


def wifi_split(line):
    """Split one nmcli -t line on ':' that are not escaped with a backslash."""
    fields, current, escaped = [], "", False

    for character in line:
        if escaped:
            current += character
            escaped = False
        elif character == "\\":
            escaped = True
        elif character == ":":
            fields.append(current)
            current = ""
        else:
            current += character

    fields.append(current)
    return fields


def wifi_run(arguments, timeout=25):
    """Run nmcli. Returns (code, output, error), or None if nmcli is missing."""
    for prefix in ([], ["sudo", "-n"]):
        try:
            result = subprocess.run(
                prefix + arguments,
                capture_output=True,
                text=True,
                timeout=timeout
            )
        except FileNotFoundError:
            return None
        except subprocess.TimeoutExpired:
            return (1, "", "Timed out")
        except Exception as error:
            return (1, "", str(error))

        text = (result.stderr + result.stdout).lower()

        if result.returncode == 0 or not any(
            word in text for word in ("not authorized", "permission", "privileges")
        ):
            return (result.returncode, result.stdout, result.stderr)

    return (result.returncode, result.stdout, result.stderr)


def wifi_update_status():
    global wifi_current, wifi_ip

    wifi_ip = get_ip_address()

    if wifi_ip == "Offline":
        wifi_ip = ""

    result = wifi_run(["nmcli", "-t", "-f", "ACTIVE,SSID", "dev", "wifi"], 10)

    if result is None:
        return

    wifi_current = ""

    for line in result[1].splitlines():
        fields = wifi_split(line)

        if len(fields) >= 2 and fields[0] == "yes":
            wifi_current = fields[1]
            break


def wifi_scan():
    global wifi_networks, wifi_scan_busy, wifi_tool_missing, wifi_message

    if wifi_scan_busy:
        return

    wifi_scan_busy = True

    try:
        result = wifi_run(
            ["nmcli", "-t", "-f", "SSID,SIGNAL,SECURITY", "dev", "wifi",
             "list", "--rescan", "yes"],
            30
        )

        if result is None:
            wifi_tool_missing = True
            wifi_message = "Wi-Fi tools not found. You can skip."
            return

        best = {}

        for line in result[1].splitlines():
            fields = wifi_split(line)

            if len(fields) < 3 or not fields[0].strip():
                continue

            ssid = fields[0]
            signal = int(fields[1]) if fields[1].isdigit() else 0
            secure = fields[2].strip() not in ("", "--")

            if ssid not in best or signal > best[ssid]["signal"]:
                best[ssid] = {"ssid": ssid, "signal": signal, "secure": secure}

        wifi_networks = sorted(best.values(), key=lambda n: -n["signal"])
        wifi_update_status()

        if not wifi_networks and result[0] != 0:
            wifi_message = "Could not scan. Is Wi-Fi turned on?"

    finally:
        wifi_scan_busy = False


def wifi_start():
    """Called once at start-up. 'python3 deskos_v7_1.py --skip-wifi' skips it."""
    global wifi_active, wifi_stage, wifi_message

    if "--skip-wifi" in sys.argv:
        wifi_active = False
        return

    wifi_active = True
    wifi_stage = "list"
    wifi_message = ""
    threading.Thread(target=wifi_scan, daemon=True).start()


def wifi_finish(connected=None):
    global wifi_active

    wifi_active = False

    if connected:
        show_toast(f"Wi-Fi {connected}   IP {wifi_ip or get_ip_address()}", 4.5)
    else:
        show_toast("Wi-Fi skipped", 2.5)


def wifi_connect(network, password):
    global wifi_stage, wifi_message, wifi_current, wifi_ip, wifi_done_at

    ssid = network["ssid"]
    wifi_stage = "connecting"
    wifi_message = ""

    def attempt():
        arguments = ["nmcli", "-w", "30", "dev", "wifi", "connect", ssid]

        if password:
            arguments += ["password", password]

        return wifi_run(arguments, 45)

    result = attempt()

    if result is not None and result[0] != 0:
        # an old saved profile with a wrong password can block a new one
        wifi_run(["nmcli", "connection", "delete", "id", ssid], 10)
        result = attempt()

    if result is None:
        wifi_message = "Wi-Fi tools not found"
        wifi_stage = "list"
        return

    if result[0] != 0:
        wifi_message = "Could not connect. Check the password."
        wifi_stage = "password" if network["secure"] else "list"
        return

    wifi_current = ssid
    wifi_ip = ""

    for _ in range(20):
        wifi_ip = get_ip_address()

        if wifi_ip != "Offline":
            break

        wifi_ip = ""
        time.sleep(0.5)

    wifi_done_at = time.time() + 12
    wifi_stage = "done"


def draw_signal(x, y, signal, color):
    filled = 0 if signal <= 0 else 1 + (signal > 30) + (signal > 55) + (signal > 78)

    for bar_number in range(4):
        height = 5 + bar_number * 4
        pygame.draw.rect(
            screen,
            color if bar_number < filled else FAINT,
            (x + bar_number * 7, y + 16 - height, 5, height)
        )


def draw_wifi_list():
    draw_text("Wi-Fi", 18, 9, TEXT, font_title)

    if wifi_current:
        label = "Connected: " + wifi_current
        chip_color, chip_soft = MINT, MINT_SOFT
    else:
        label = "Not connected"
        chip_color, chip_soft = PEACH, PEACH_SOFT

    label = fit_text(label, font_label, 230)
    width = render_text(label, font_label, chip_color).get_width() + 24
    card((464 - width, 11, width, 26), chip_soft, 13)
    centered_text(label, 464 - width / 2, 24, chip_color, font_label)

    networks = list(wifi_networks)

    if not networks:
        card((16, 52, 352, 180), CARD, 22)
        text = "Searching..." if wifi_scan_busy else "No networks found"
        centered_text(text, 192, 134, MUTED, font_large)
    else:
        for row, rect in enumerate(WIFI_ROW_RECTS):
            number = wifi_scroll + row

            if number >= len(networks):
                break

            network = networks[number]
            active = network["ssid"] == wifi_current

            card(rect, MINT_SOFT if active else CARD, 20)
            draw_text(
                fit_text(network["ssid"], font_medium_bold, 220),
                rect[0] + 16, rect[1] + 6, TEXT, font_medium_bold
            )
            draw_text(
                "Connected" if active else ("Secured" if network["secure"] else "Open"),
                rect[0] + 16, rect[1] + 25,
                MINT if active else MUTED, font_small
            )
            draw_signal(rect[0] + 300, rect[1] + 12, network["signal"], PINK)

    button(WIFI_UP, "Up", BLUE, BLUE_SOFT, font_label)
    button(WIFI_DOWN, "Down", BLUE, BLUE_SOFT, font_label)
    button(WIFI_RESCAN, "Scanning" if wifi_scan_busy else "Rescan", MINT, MINT_SOFT, font_label)
    button(
        WIFI_SKIP, "Continue" if wifi_current else "Skip",
        PINK, PINK_SOFT, font_medium_bold, active=True
    )

    card((16, 244, 448, 62), CARD, 20)

    if wifi_message:
        centered_text(fit_text(wifi_message, font_medium_bold, 420), 240, 262, PEACH, font_medium_bold)
    elif wifi_current:
        centered_text(fit_text(f"Connected to {wifi_current}", font_medium_bold, 420), 240, 262, TEXT, font_medium_bold)
    else:
        centered_text("Tap a network to connect", 240, 262, TEXT, font_medium_bold)

    if wifi_ip:
        centered_text(f"IP address  {wifi_ip}", 240, 286, MINT, font_medium_bold)
    else:
        centered_text("Skip if you only want the clock faces", 240, 286, MUTED, font_small)


def keyboard_layout():
    """List of (label, value, rect) for every key of the current layer."""
    keys = []
    rows = KEYS_ABC if wifi_layer == "abc" else KEYS_SYM

    def letter(character):
        return character.upper() if wifi_shift and wifi_layer == "abc" else character

    # rows 1-3: equal keys, centred
    for number in range(3):
        row = rows[number]
        width = 44
        total = len(row) * width + (len(row) - 1) * KEY_GAP
        x = (WIDTH - total) // 2

        for character in row:
            keys.append((letter(character), letter(character),
                         (x, KEY_ROWS_Y[number], width, KEY_H)))
            x += width + KEY_GAP

    # row 4: shift, seven keys, backspace
    row = rows[3]
    y = KEY_ROWS_Y[3]
    keys.append((
        "Shift" if wifi_layer == "abc" else "~",
        "SHIFT" if wifi_layer == "abc" else "~",
        (4, y, 62, KEY_H)
    ))
    x = 4 + 62 + KEY_GAP + 4

    for character in row:
        keys.append((letter(character), letter(character), (x, y, 44, KEY_H)))
        x += 44 + KEY_GAP

    keys.append(("Del", "BACK", (WIDTH - 4 - 62, y, 62, KEY_H)))

    # row 5
    y = KEY_ROWS_Y[4]
    keys.append(("?123" if wifi_layer == "abc" else "abc", "LAYER", (4, y, 72, KEY_H)))
    keys.append(("space", " ", (80, y, 190, KEY_H)))
    keys.append(("Back", "CANCEL", (274, y, 80, KEY_H)))
    keys.append(("Connect", "CONNECT", (358, y, 118, KEY_H)))

    return keys


def draw_wifi_password():
    name = wifi_selected["ssid"] if wifi_selected else ""

    card(WIFI_FIELD, CARD, 16)

    if wifi_password:
        shown = wifi_password if wifi_show else "•" * len(wifi_password)
        shown = shown[-26:]
        draw_text(shown, 18, 14, TEXT, font_medium_bold)
    else:
        draw_text(fit_text("Password for " + name, font_medium, 300), 18, 15, MUTED, font_medium)

    button(WIFI_EYE, "Hide password" if wifi_show else "Show password", BLUE, BLUE_SOFT, font_label)

    for label, value, rect in keyboard_layout():
        if value == "CONNECT":
            button(rect, label, PINK, PINK_SOFT, font_medium_bold, active=True)
        elif value in ("SHIFT", "BACK", "LAYER", "CANCEL"):
            button(rect, label, LAVENDER, LAVENDER_SOFT, font_label, active=(value == "SHIFT" and wifi_shift))
        else:
            card(rect, CARD, 10)
            centered_text(label, rect[0] + rect[2] / 2, rect[1] + rect[3] / 2, TEXT, font_medium_bold)

    if wifi_message:
        centered_text(fit_text(wifi_message, font_small, 440), 240, 308, PEACH, font_small)


def draw_wifi_connecting():
    name = wifi_selected["ssid"] if wifi_selected else ""
    dots = "." * (1 + int(time.time() * 2) % 3)

    card((40, 70, 400, 170), CARD, 30)
    centered_text("Connecting" + dots, 240, 118, TEXT, font_value)
    centered_text(fit_text(name, font_large, 360), 240, 160, PINK, font_large)
    centered_text("This can take up to 30 seconds", 240, 200, MUTED, font_small)


def draw_wifi_done():
    remaining = max(0, int(wifi_done_at - time.time()) + 1)

    card((30, 20, 420, 210), CARD, 30)
    centered_text("Connected", 240, 58, MINT, font_value)
    centered_text(fit_text(wifi_current, font_large, 380), 240, 94, TEXT, font_large)
    centered_text("Raspberry Pi IP address", 240, 136, MUTED, font_small)
    centered_text(wifi_ip or "Waiting for address...", 240, 176, PINK, (44, True))
    centered_text("Use this in the phone app", 240, 212, MUTED, font_small)

    button(
        WIFI_DONE_BUTTON, f"Start DeskOS ({remaining})", PINK, PINK_SOFT,
        font_medium_bold, active=True
    )


def draw_wifi():
    global last_activity

    last_activity = time.time()

    if wifi_stage == "list":
        draw_wifi_list()
    elif wifi_stage == "password":
        draw_wifi_password()
    elif wifi_stage == "connecting":
        draw_wifi_connecting()
    else:
        draw_wifi_done()

        if time.time() >= wifi_done_at:
            wifi_finish(wifi_current)


def handle_wifi_touch(x, y):
    global wifi_stage, wifi_selected, wifi_password, wifi_show
    global wifi_layer, wifi_shift, wifi_message, wifi_scroll

    if wifi_stage == "connecting":
        return

    if wifi_stage == "done":
        if hit(WIFI_DONE_BUTTON, x, y):
            wifi_finish(wifi_current)
        return

    if wifi_stage == "list":
        networks = list(wifi_networks)

        for row, rect in enumerate(WIFI_ROW_RECTS):
            number = wifi_scroll + row

            if hit(rect, x, y) and number < len(networks):
                wifi_selected = networks[number]
                wifi_password = ""
                wifi_show = False
                wifi_layer = "abc"
                wifi_shift = False
                wifi_message = ""

                if wifi_selected["secure"]:
                    wifi_stage = "password"
                else:
                    threading.Thread(
                        target=wifi_connect, args=(wifi_selected, ""), daemon=True
                    ).start()

                return

        if hit(WIFI_UP, x, y):
            wifi_scroll = max(0, wifi_scroll - 1)
        elif hit(WIFI_DOWN, x, y):
            wifi_scroll = max(0, min(wifi_scroll + 1, len(networks) - WIFI_ROWS))
        elif hit(WIFI_RESCAN, x, y):
            wifi_message = ""
            wifi_scroll = 0
            threading.Thread(target=wifi_scan, daemon=True).start()
        elif hit(WIFI_SKIP, x, y):
            wifi_finish(wifi_current)

        return

    # password stage
    if hit(WIFI_EYE, x, y):
        wifi_show = not wifi_show
        return

    for label, value, rect in keyboard_layout():
        if not hit(rect, x, y):
            continue

        wifi_message = ""

        if value == "SHIFT":
            wifi_shift = not wifi_shift
        elif value == "BACK":
            wifi_password = wifi_password[:-1]
        elif value == "LAYER":
            wifi_layer = "sym" if wifi_layer == "abc" else "abc"
        elif value == "CANCEL":
            wifi_stage = "list"
        elif value == "CONNECT":
            if len(wifi_password) < 8:
                wifi_message = "Wi-Fi passwords have at least 8 characters"
            else:
                threading.Thread(
                    target=wifi_connect,
                    args=(wifi_selected, wifi_password),
                    daemon=True
                ).start()
        elif len(wifi_password) < 63:
            wifi_password += value
            wifi_shift = False

        return


# =========================================================
# EMO PAGE
# =========================================================

EYE_SIZE = 112


def emo_eye_colour():
    for key, label, colour in EYE_OPTIONS:
        if key == eye_choice and colour is not None:
            return colour

    return EYE


def eye_image(mood, side, height):
    """One square eye. side is -1 (left) or 1 (right). Cached."""
    eye_color = emo_eye_colour()
    width = EYE_SIZE
    if mood == "SURPRISED":
        width = int(EYE_SIZE * 1.08)

    def build():
        s = 3
        w, h = width * s, height * s
        big = pygame.Surface((w, h), pygame.SRCALPHA)
        big.fill((*eye_color, 0))
        pygame.draw.rect(
            big,
            eye_color,
            (0, 0, w, h),
            border_radius=min(26 * s, h // 2)
        )

        hidden = (0, 0, 0, 0)

        if mood in ("ANGRY", "SAD"):
            # slanted eyelid: low on the inner side if angry,
            # low on the outer side if sad
            inner = w if side < 0 else 0
            low = inner if mood == "ANGRY" else w - inner
            pygame.draw.polygon(
                big,
                hidden,
                [(0, 0), (w, 0), (low, int(h * 0.45))]
            )

        elif mood == "HAPPY":
            pygame.draw.ellipse(
                big,
                hidden,
                (-20 * s, int(h * 0.55), w + 40 * s, int(h * 1.25))
            )

        return pygame.transform.smoothscale(big, (width, height))

    return cached_shape(("eye", mood, side, width, height, eye_color), build)


def update_emo_motion():
    """Blinking and looking around. Returns (openness, x, y)."""
    global emo_next_blink, emo_blink_start
    global emo_next_look, emo_look, emo_target

    now = time.time()

    if now >= emo_next_blink:
        emo_blink_start = now
        emo_next_blink = now + random.uniform(2.5, 5.0)

    openness = 1.0
    elapsed = now - emo_blink_start

    if elapsed < 0.28:
        openness = max(0.08, abs(elapsed - 0.14) / 0.14)

    watching = person_look()

    if watching is not None:
        # Mirror view: a person on the right of the picture is on the
        # right of the screen. Without the mirror it is the other way.
        sign = 1 if app_settings["hflip"] else -1
        sign_y = -1 if app_settings["vflip"] else 1
        emo_target = (
            int(max(-1.0, min(1.0, watching[0])) * 46 * sign),
            int(max(-1.0, min(1.0, watching[1])) * 22 * sign_y)
        )
        emo_next_look = now + 1.0

    elif now >= emo_next_look:
        emo_target = random.choice(
            [(0, 0), (0, 0), (-42, 0), (42, 0), (-24, -14), (24, 12)]
        )
        emo_next_look = now + random.uniform(1.8, 3.8)

    emo_look = [
        value + (target - value) * (0.35 if watching is not None else 0.25)
        for value, target in zip(emo_look, emo_target)
    ]

    return openness, int(round(emo_look[0])), int(round(emo_look[1]))


def draw_emo_face():
    openness, look_x, look_y = update_emo_motion()

    height = EYE_SIZE

    if emo_mode == "SURPRISED":
        height = int(EYE_SIZE * 1.12)
    elif emo_mode == "SLEEPY":
        height = int(EYE_SIZE * 0.3)

    # even steps keep the number of cached images small
    height = max(10, int(height * openness) // 4 * 4)

    for side, center_x in ((-1, 150), (1, 330)):
        image = eye_image(emo_mode, side, height)
        screen.blit(
            image,
            image.get_rect(center=(center_x + look_x, 114 + look_y))
        )

    if emo_mode == "SLEEPY":
        draw_text("z", 58, 48, emo_eye_colour(), font_title)
        draw_text("z", 42, 30, emo_eye_colour(), font_large)


def draw_emo():
    dark_page = theme_is_dark()

    if dark_page:
        screen.fill((0, 0, 0))

    if power_menu_open:
        draw_power_menu()
        return

    if not dark_page:
        card((16, 12, 448, 250), CARD, 30)

    draw_emo_face()
    draw_power_button()
    draw_mic_button()

    card((176, 204, 128, 28), PINK_SOFT if theme_is_dark() else LAVENDER_SOFT, 14)
    centered_text(
        emo_mode.title(), 240, 218,
        PINK if theme_is_dark() else LAVENDER, font_medium_bold
    )
    centered_text(
        "Watching you" if person_look() is not None else (
            "Say Hello Emo" if voice_status["state"] == "idle" else "Tap to change my mood"
        ),
        240, 246, MUTED, font_small
    )


# =========================================================
# POWER
# =========================================================

# small button at the top right of the Emo page
POWER_X = 440
POWER_Y = 36


def draw_power_symbol(x, y, color, background):
    dot(x, y + 1, 9, color)
    dot(x, y + 1, 6, background)
    pygame.draw.rect(screen, background, (x - 4, y - 10, 9, 8))
    card((x - 1, y - 10, 3, 11), color, 1)


def draw_power_button():
    dot(POWER_X, POWER_Y, 16, PINK_SOFT)
    draw_power_symbol(POWER_X, POWER_Y, PINK, PINK_SOFT)


def draw_power_menu():
    card((16, 12, 448, 250), CARD, 30)

    dot(240, 54, 24, PINK_SOFT)
    draw_power_symbol(240, 54, PINK, PINK_SOFT)

    centered_text("Power", 240, 98, TEXT, font_title)
    centered_text(
        fit_text(power_message or "What should the Pi do?", font_medium, 420),
        240,
        124,
        MUTED,
        font_medium
    )

    card((40, 146, 190, 56), PINK_SOFT, 22)
    centered_text("Shut down", 135, 174, PINK, font_large)

    card((250, 146, 190, 56), BLUE_SOFT, 22)
    centered_text("Restart", 345, 174, BLUE, font_large)

    card((145, 214, 190, 38), LAVENDER_SOFT, 19)
    centered_text("Cancel", 240, 233, LAVENDER, font_medium_bold)


def power_worker(action):
    """action is "poweroff" or "reboot"."""
    global power_message

    commands = [
        ["systemctl", "--no-ask-password", action],
        ["sudo", "-n", "/usr/bin/systemctl", action]
    ]

    for command in commands:
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=20
            )

            if result.returncode == 0:
                return

            print("Power command failed:", result.stderr.strip())

        except Exception as error:
            print("Power command error:", error)

    power_message = "Not allowed. Add the sudo rule on the Pi."


def run_power_action(action):
    global power_message

    power_message = (
        "Shutting down..." if action == "poweroff" else "Restarting..."
    )

    threading.Thread(
        target=power_worker,
        args=(action,),
        daemon=True
    ).start()


def close_power_menu():
    global power_menu_open, power_message

    power_menu_open = False
    power_message = ""


def handle_power_menu_touch(x, y):
    if 146 <= y <= 202:
        if 40 <= x <= 230:
            run_power_action("poweroff")

        elif 250 <= x <= 440:
            run_power_action("reboot")

    elif 208 <= y < NAV_TOUCH_Y and 145 <= x <= 335:
        close_power_menu()


# =========================================================
# TOUCHSCREEN
# =========================================================

def find_touch_device():
    """The touchscreen's event number changes when other devices (a USB
    sound card, a keyboard) are plugged in, so look it up by name."""
    forced = str(app_settings.get("touch_device") or "").strip()

    if forced:
        return forced

    try:
        from evdev import list_devices
    except Exception:
        return TOUCH_DEVICE

    found = None

    for path in list_devices():
        try:
            candidate = InputDevice(path)
            name = candidate.name.lower()
            absolute = candidate.capabilities().get(ecodes.EV_ABS, [])
            has_xy = any((item[0] if isinstance(item, tuple) else item) in
                         (ecodes.ABS_X, getattr(ecodes, "ABS_MT_POSITION_X", -1))
                         for item in absolute)
            candidate.close()
        except Exception:
            continue

        if "ads7846" in name or "touchscreen" in name or "xpt2046" in name:
            return path

        if has_xy and "touch" in name and found is None:
            found = path

    return found or TOUCH_DEVICE


def touch_worker():
    """Keeps the touchscreen connected, even if it appears late."""
    if InputDevice is None:
        print("evdev is not installed")
        return

    while running:
        touch_session()

        if running:
            time.sleep(3)


def touch_session():
    global touch_device, touch_raw

    device = None

    try:
        path = find_touch_device()
        device = InputDevice(path)
        touch_device = device

        device.grab()

        print("Touchscreen connected:", device.name, "on", path)

        raw_x = 0
        raw_y = 0
        touching = False

        for event in device.read_loop():
            if not running:
                break

            if event.type == ecodes.EV_ABS:
                if event.code in (
                    ecodes.ABS_X,
                    getattr(ecodes, "ABS_MT_POSITION_X", -1)
                ):
                    raw_x = event.value

                elif event.code in (
                    ecodes.ABS_Y,
                    getattr(ecodes, "ABS_MT_POSITION_Y", -1)
                ):
                    raw_y = event.value

            elif event.type == ecodes.EV_KEY:
                if event.code == ecodes.BTN_TOUCH:
                    if event.value == 1:
                        touching = True

                    elif event.value == 0:
                        if touching:
                            touch_queue.put((raw_x, raw_y))

                        touching = False

            touch_raw = (raw_x, raw_y) if touching else None

    except Exception as error:
        if running:
            print("Touch error:", error)

    finally:
        if device is not None:
            try:
                device.ungrab()
            except Exception:
                pass

            try:
                device.close()
            except Exception:
                pass

        touch_device = None


def normalize_touch(raw_x, raw_y):
    # ORIGINAL WORKING TOUCH CALIBRATION.
    # DO NOT CHANGE.

    x = int(raw_y * WIDTH / 4095)
    y = int((4095 - raw_x) * HEIGHT / 4095)

    x = max(0, min(WIDTH - 1, x))
    y = max(0, min(HEIGHT - 1, y))

    # screen turned upside down from the phone app: the touch turns too
    if app_settings.get("rotation") == 180:
        x = WIDTH - 1 - x
        y = HEIGHT - 1 - y

    return x, y


def handle_touch(x, y):
    global current_page
    global emo_mode
    global last_touch
    global last_activity
    global power_menu_open

    now = time.time()

    if now - last_touch < TOUCH_DEBOUNCE:
        return

    last_touch = now
    last_activity = now

    # The first tap only closes the screensaver
    if saver_active:
        stop_screensaver()
        return

    # A ringing alarm, timer or reminder: any tap silences it
    if alert is not None:
        dismiss_alert()
        return

    # Wi-Fi setup screen at start-up
    if wifi_active:
        handle_wifi_touch(x, y)
        return

    # Home page: big face arrows, with a wide margin around them. The
    # strip above the bar never switches dark/light by accident.
    if current_page == P_HOME and y >= 226:
        if 126 <= x < 230:
            change_face(-1)
        elif 250 <= x < 354:
            change_face(1)
        elif y >= NAV_TOUCH_Y and x < 126:
            step_page(-1)
        elif y >= NAV_TOUCH_Y and x >= 354:
            step_page(1)

        return

    # Bottom bar: left arrow, current page icon (back home), right arrow
    if y >= NAV_TOUCH_Y:
        if x < 170:
            step_page(-1)
        elif x > 310:
            step_page(1)
        else:
            current_page = P_HOME
            on_page_change()

        return

    if current_page == P_HOME:
        # tapping the clock switches dark and light
        toggle_theme()
        return

    if current_page == P_GLASS:
        handle_glass_touch(x, y)
        return

    if current_page == P_CONTROL:
        if y >= 174:
            if x < 175:
                run_phone_command("previous")

            elif x < 305:
                run_phone_command("play_pause")

            else:
                run_phone_command("next")

        else:
            run_phone_command("refresh")

        return

    if current_page == P_TIMER:
        handle_timer_touch(x, y)
        return

    if current_page == P_CAMERA:
        handle_camera_touch(x, y)
        return

    if current_page == P_JOY:
        handle_joy_touch(x, y)
        return

    if current_page == P_GALLERY:
        handle_gallery_touch(x, y)
        return

    if current_page == P_NOTIFY:
        handle_notify_touch(x, y)
        return

    if current_page == P_GAMES:
        handle_games_touch(x, y)
        return

    if current_page in (P_STOCKS, P_SPORTS, P_SOCIAL):
        handle_live_touch(x, y)
        return

    if current_page == P_EMO:
        if power_menu_open:
            handle_power_menu_touch(x, y)
            return

        # a bit larger than the button, so it is easy to hit
        if x >= POWER_X - 32 and y <= POWER_Y + 32:
            power_menu_open = True
            return

        # mic button: tap to talk
        if abs(x - MIC_X) <= 30 and y <= MIC_Y + 30:
            voice_tap()
            return

        modes = [
            "NORMAL",
            "HAPPY",
            "ANGRY",
            "SAD",
            "SLEEPY",
            "SURPRISED"
        ]

        emo_mode = modes[
            (modes.index(emo_mode) + 1) % len(modes)
        ]


def process_touch():
    while not touch_queue.empty():
        try:
            raw_x, raw_y = touch_queue.get_nowait()
        except queue.Empty:
            break

        x, y = normalize_touch(raw_x, raw_y)
        handle_touch(x, y)


# =========================================================
# GAMES: HAND SIGNS WITH THE CAMERA
# =========================================================

GESTURE_FPS = 8
HAND_HISTORY_SECONDS = 3.0
MIN_HAND_AREA = 1100
MAX_HAND_AREA = 32000

hand_state = {"gesture": "NONE", "time": 0.0, "box": None}
hand_history = []
hand_lock = threading.Lock()
hand_method = "starting"

landmark_hands = None
landmark_failed = False
hand_faces = []
hand_frame_count = 0


# skin range tuned on the owner's own hand photos (YCrCb); the Games page
# "Calibrate" button replaces it with a range sampled from your palm.
HAND_SKIN_DEFAULT = {"y_min": 25, "cr_lo": 135, "cr_hi": 152, "cb_lo": 108, "cb_hi": 127}
hand_skin = dict(HAND_SKIN_DEFAULT)
hand_last_debug = {}


def hand_skin_mask(image, skin=None):
    skin = skin or hand_skin
    ycc = cv2.cvtColor(image, cv2.COLOR_BGR2YCrCb)
    mask = cv2.inRange(
        ycc,
        (skin["y_min"], skin["cr_lo"], skin["cb_lo"]),
        (255, skin["cr_hi"], skin["cb_hi"])
    )
    mask = cv2.morphologyEx(
        mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    )
    return cv2.morphologyEx(
        mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    )


def hand_calibrate(frame):
    """Sample the skin colour from the middle of the picture (put your
    palm in the guide box) and store a range around it."""
    global hand_skin

    if cv2 is None or frame is None:
        return False

    h, w = frame.shape[:2]
    patch = frame[int(h * 0.38):int(h * 0.62), int(w * 0.38):int(w * 0.62)]
    ycc = cv2.cvtColor(patch, cv2.COLOR_BGR2YCrCb).reshape(-1, 3)
    lo = np.percentile(ycc, 10, axis=0)
    hi = np.percentile(ycc, 90, axis=0)
    hand_skin = {
        "y_min": int(max(15, lo[0] - 25)),
        "cr_lo": int(max(120, lo[1] - 6)),
        "cr_hi": int(min(185, hi[1] + 6)),
        "cb_lo": int(max(70, lo[2] - 7)),
        "cb_hi": int(min(140, hi[2] + 7)),
    }
    return True


def find_hand_by_colour(frame):
    """Hand signs without any extra library: skin colour, then a ring of
    distances around the palm gives the finger tips. The arm (which
    leaves through the picture edge) is ignored."""
    global hand_faces, hand_frame_count

    fh, fw = frame.shape[:2]
    scale = 320.0 / fw
    small = cv2.resize(frame, (320, max(2, int(fh * scale))), interpolation=cv2.INTER_AREA)
    H, W = small.shape[:2]
    mask = hand_skin_mask(small)

    hand_frame_count += 1

    if face_cascade is not None and hand_frame_count % 4 == 1:
        try:
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            hand_faces = list(
                face_cascade.detectMultiScale(gray, 1.2, 5, minSize=(40, 40))
            )
        except Exception:
            hand_faces = []

    for fx, fy, fw_, fh_ in hand_faces:
        cv2.rectangle(
            mask,
            (max(0, int(fx - fw_ * 0.15)), max(0, int(fy - fh_ * 0.25))),
            (int(fx + fw_ * 1.15), int(fy + fh_ * 1.1)),
            0, -1
        )

    found = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contours = found[0] if len(found) == 2 else found[1]

    if not contours:
        return "NONE", None

    biggest = max(contours, key=cv2.contourArea)
    area = cv2.contourArea(biggest)

    if area < 0.02 * W * H or area > 0.80 * W * H:
        return "NONE", None

    blob = np.zeros_like(mask)
    cv2.drawContours(blob, [biggest], -1, 255, -1)

    # palm = biggest circle that fits inside, kept off the bottom band
    # where the forearm comes in
    distance = cv2.distanceTransform(blob, cv2.DIST_L2, 5)
    distance[int(H * 0.82):, :] = 0
    _, radius, _, centre = cv2.minMaxLoc(distance)

    if radius < 7:
        return "NONE", None

    cx, cy = centre
    band = blob[int(H * 0.9):, :]
    ys, xs = np.nonzero(band)
    arm = None

    if len(xs):
        arm = math.atan2(ys.mean() + H * 0.9 - cy, xs.mean() - cx)

    steps = 120
    ring = np.zeros(steps)

    for i in range(steps):
        angle = 2 * math.pi * i / steps
        dx, dy = math.cos(angle), math.sin(angle)
        d = last = 0.0

        while d < 4.0 * radius:
            x = int(cx + dx * d + 0.5)
            y = int(cy + dy * d + 0.5)

            if x < 0 or y < 0 or x >= W or y >= H:
                break

            if blob[y, x]:
                last = d
            elif d - last > 0.4 * radius:
                break

            d += 1

        ring[i] = last / radius

        if arm is not None:
            gap = abs((angle - arm + math.pi) % (2 * math.pi) - math.pi)

            if gap < math.radians(58):
                ring[i] = min(ring[i], 1.0)

    above = ring > 1.45
    tips = []

    if above.any() and not above.all():
        start = int(np.argmin(above))
        run = None

        for k in range(steps + 1):
            j = (start + k) % steps

            if above[j]:
                if run is None:
                    run = [k, 0]
                run[1] += 1

            elif run is not None:
                width = run[1] * 360.0 / steps
                values = [ring[(start + run[0] + t) % steps] for t in range(run[1])]
                top = max(values)
                limit = 40 if top < 2.2 else 85

                if run[1] >= 2 and width <= limit:
                    # two tips in one run (a V) are split at the dip
                    peaks = [
                        t for t in range(len(values))
                        if values[t] >= top * 0.6
                        and values[t] == max(values[max(0, t - 4):t + 5])
                    ]
                    kept = []

                    for t in peaks:
                        if not kept or t - kept[-1] >= 4 and min(values[kept[-1]:t + 1]) < min(values[kept[-1]], values[t]) - 0.25:
                            kept.append(t)

                    for t in kept or [int(np.argmax(values))]:
                        tips.append(
                            ((start + run[0] + t) % steps * 360.0 / steps, values[t], width)
                        )

                run = None

    x, y, w, h = cv2.boundingRect(biggest)
    box = (int(x / scale), int(y / scale), int(w / scale), int(h / scale))
    hand_last_debug.update({"tips": len(tips), "radius": radius})
    count = len(tips)

    if count == 0:
        return "ROCK", box

    if count >= 4:
        return "PAPER", box

    if count == 3:
        return "PAPER", box

    if count == 1:
        # a wide single tip is index + thumb together: the gun
        return ("GUN" if tips[0][2] > 45 else "FIRE"), box

    spread = abs(tips[0][0] - tips[1][0]) % 360

    if spread > 180:
        spread = 360 - spread

    # thumb + finger are far apart, two fingers of scissors are close
    return ("GUN" if spread >= 60 else "SCISSORS"), box


def find_hand_classic(frame):
    """Hand signs without any extra library: skin colour + finger count.
    Returns (gesture, box). Works best with a plain background, good
    light, and your hand away from your face."""
    global hand_faces, hand_frame_count

    small = cv2.resize(frame, (320, 240), interpolation=cv2.INTER_AREA)
    ycc = cv2.cvtColor(small, cv2.COLOR_BGR2YCrCb)
    mask = cv2.inRange(ycc, (0, 135, 85), (255, 180, 135))

    # the face is skin too, so it is rubbed out (looked up now and then)
    hand_frame_count += 1

    if face_cascade is not None and hand_frame_count % 4 == 1:
        try:
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            hand_faces = list(
                face_cascade.detectMultiScale(gray, 1.2, 4, minSize=(24, 24))
            )
        except Exception:
            hand_faces = []

    for fx, fy, fw, fh in hand_faces:
        cv2.rectangle(
            mask,
            (max(0, int(fx - fw * 0.25)), max(0, int(fy - fh * 0.3))),
            (int(fx + fw * 1.25), int(fy + fh * 1.25)),
            0, -1
        )

    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)

    found = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contours = found[0] if len(found) == 2 else found[1]

    if not contours:
        return "NONE", None

    biggest = max(contours, key=cv2.contourArea)
    area = cv2.contourArea(biggest)

    if area < MIN_HAND_AREA or area > MAX_HAND_AREA:
        return "NONE", None

    blob = mask.copy()
    blob[:] = 0
    cv2.drawContours(blob, [biggest], -1, 255, -1)

    # the palm is the biggest circle that fits inside the hand
    distance = cv2.distanceTransform(blob, cv2.DIST_L2, 5)
    _, radius, _, centre = cv2.minMaxLoc(distance)

    if radius < 7:
        return "NONE", None

    palm_x, palm_y = centre
    hull = cv2.convexHull(biggest)[:, 0, :]

    candidates = []

    for px, py in hull:
        # points on the picture edge are the arm, not a finger
        if px < 3 or px > 316 or py < 3 or py > 236:
            continue

        far = math.hypot(px - palm_x, py - palm_y)

        if far > 1.55 * radius:
            candidates.append((far, int(px), int(py)))

    candidates.sort(reverse=True)
    tips = []

    for far, px, py in candidates:
        if all(
            math.hypot(px - tx, py - ty) > 0.55 * radius
            for _, tx, ty in tips
        ):
            tips.append((far, px, py))

    x, y, w, h = cv2.boundingRect(biggest)
    box = (x * 2, y * 2, w * 2, h * 2)
    count = len(tips)

    if count == 0:
        return "ROCK", box

    longest = tips[0][0] / radius

    if count >= 3:
        return "PAPER", box

    if longest < 1.85:
        # only a thumb or a knuckle sticks out
        return "ROCK", box

    if count == 1:
        return "FIRE", box

    angle_a = math.atan2(tips[0][2] - palm_y, tips[0][1] - palm_x)
    angle_b = math.atan2(tips[1][2] - palm_y, tips[1][1] - palm_x)
    spread = abs(math.degrees(angle_a - angle_b)) % 360

    if spread > 180:
        spread = 360 - spread

    # thumb + finger are far apart, two fingers of scissors are close
    return ("GUN" if spread >= 50 else "SCISSORS"), box


def find_hand_by_landmarks(frame):
    """Better and slower: needs  pip install mediapipe  (64-bit OS)."""
    global landmark_hands, landmark_failed

    if landmark_failed:
        return None

    if landmark_hands is None:
        try:
            import mediapipe

            landmark_hands = mediapipe.solutions.hands.Hands(
                static_image_mode=False,
                max_num_hands=1,
                model_complexity=0,
                min_detection_confidence=0.6,
                min_tracking_confidence=0.5
            )

        except Exception as error:
            landmark_failed = True
            print("MediaPipe not used:", error)
            return None

    small = cv2.resize(frame, (320, 240), interpolation=cv2.INTER_AREA)
    result = landmark_hands.process(cv2.cvtColor(small, cv2.COLOR_BGR2RGB))

    if not result.multi_hand_landmarks:
        return "NONE", None

    points = [(p.x, p.y) for p in result.multi_hand_landmarks[0].landmark]

    def gap(a, b):
        return math.hypot(points[a][0] - points[b][0], points[a][1] - points[b][1])

    scale = max(gap(0, 9), 1e-6)

    def straight(tip, joint):
        return gap(tip, 0) > gap(joint, 0) * 1.1

    index = straight(8, 6)
    middle = straight(12, 10)
    ring_finger = straight(16, 14)
    pinky = straight(20, 18)
    thumb_out = gap(4, 5) / scale > 0.7

    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    box = (
        int(min(xs) * CAMERA_WIDTH), int(min(ys) * CAMERA_HEIGHT),
        int((max(xs) - min(xs)) * CAMERA_WIDTH),
        int((max(ys) - min(ys)) * CAMERA_HEIGHT)
    )

    straight_count = sum((index, middle, ring_finger, pinky))

    if straight_count >= 3:
        return "PAPER", box

    if index and middle and not ring_finger and not pinky:
        return "SCISSORS", box

    if index and not middle and not ring_finger and not pinky:
        return ("GUN" if thumb_out else "FIRE"), box

    if straight_count == 0:
        return "ROCK", box

    return "NONE", box


def recognise_hand(frame):
    global hand_method

    if cv2 is None:
        return "NONE", None

    result = find_hand_by_landmarks(frame)

    if result is not None:
        hand_method = "MediaPipe"
        return result

    # Rock Paper Scissors: the original detector, which worked best for it.
    if game_mode == "RPS":
        hand_method = "Skin colour (classic)"
        return find_hand_classic(frame)

    # Dodge: the finger-tip detector tuned for the finger gun, with the
    # classic one as a back-up when it sees nothing.
    hand_method = "Skin colour (gun)"
    result = find_hand_by_colour(frame)

    if result[0] == "NONE":
        result = find_hand_classic(frame)

    return result


def record_gesture(gesture, box):
    now = time.monotonic()

    with hand_lock:
        hand_history.append((now, gesture))

        while hand_history and now - hand_history[0][0] > HAND_HISTORY_SECONDS:
            hand_history.pop(0)

        hand_state["gesture"] = gesture
        hand_state["time"] = now
        hand_state["box"] = box


def gesture_samples(seconds, since=None):
    start = since if since is not None else time.monotonic() - seconds

    with hand_lock:
        return [name for stamp, name in hand_history if stamp >= start]


def gesture_majority(seconds, minimum=2, since=None):
    """The sign seen most often in the last few moments, or NONE."""
    counts = {}

    for name in gesture_samples(seconds, since):
        if name != "NONE":
            counts[name] = counts.get(name, 0) + 1

    if not counts:
        return "NONE"

    best = max(counts, key=counts.get)
    return best if counts[best] >= minimum else "NONE"


def gesture_count(name, seconds):
    return sum(1 for item in gesture_samples(seconds) if item == name)


def gesture_wanted():
    return (
        current_page == P_GAMES
        and game_mode in ("RPS", "DODGE")
        and camera_running
        and cv2 is not None
        and latest_frame is not None
    )


def gesture_loop():
    last_stamp = 0

    while running:
        if not gesture_wanted():
            time.sleep(0.2)
            continue

        frame = latest_frame
        stamp = latest_frame_time

        if frame is None or stamp == last_stamp:
            time.sleep(0.03)
            continue

        last_stamp = stamp
        started = time.monotonic()

        try:
            gesture, box = recognise_hand(frame)

        except Exception as error:
            print("Hand sign error:", error)
            gesture, box = "NONE", None
            time.sleep(0.5)

        record_gesture(gesture, box)

        spare = 1.0 / GESTURE_FPS - (time.monotonic() - started)

        if spare > 0:
            time.sleep(spare)


# =========================================================
# GAMES: EMO EYES THAT REACT
# =========================================================

game_mode = "MENU"
game_mood = "NORMAL"
game_mood_until = 0.0

BACK_BUTTON = (10, 8, 78, 28)


def set_game_mood(mood, seconds=2.5):
    global game_mood, game_mood_until

    game_mood = mood
    game_mood_until = time.time() + seconds


def current_game_mood(default="NORMAL"):
    if time.time() < game_mood_until:
        return game_mood

    return default


def scaled_eye(mood, side, width, height):
    colour = emo_eye_colour()

    def build():
        base = eye_image(mood, side, EYE_SIZE)
        return pygame.transform.smoothscale(base, (width, height))

    return cached_shape(("game_eye", mood, side, width, height, colour), build)


def draw_star(x, y, radius, colour):
    inner = radius * 0.38
    points = []

    for step in range(8):
        angle = math.pi / 4 * step - math.pi / 2
        reach = radius if step % 2 == 0 else inner
        points.append((x + math.cos(angle) * reach, y + math.sin(angle) * reach))

    pygame.draw.polygon(screen, colour, points)


def draw_spiral(x, y, radius, turn, colour, width=3):
    points = []
    steps = 34

    for step in range(steps):
        fraction = step / (steps - 1)
        angle = fraction * math.pi * 5 + turn
        reach = radius * fraction
        points.append((x + math.cos(angle) * reach, y + math.sin(angle) * reach))

    pygame.draw.lines(screen, colour, False, points, width)


def draw_game_eyes(mood, cx, cy, size, now, look=(0, 0)):
    """Two emo eyes at (cx, cy). size is the width of one eye."""
    colour = emo_eye_colour()
    gap = int(size * 0.82)

    shape = mood
    width = size
    height = size
    shake_x = 0
    shake_y = 0
    bounce = 0
    look_x, look_y = look

    if mood == "NORMAL":
        openness, motion_x, motion_y = update_emo_motion()
        height = max(8, int(size * openness) // 2 * 2)
        look_x += int(motion_x * size / EYE_SIZE)
        look_y += int(motion_y * size / EYE_SIZE)

    elif mood == "SCARED":
        shape = "SURPRISED"
        height = int(size * 1.12)
        shake_x = random.randint(-4, 4)
        shake_y = random.randint(-3, 3)

    elif mood == "EXCITED":
        shape = "HAPPY"
        bounce = -int(abs(math.sin(now * 9)) * size * 0.18)

    elif mood == "CRY":
        shape = "SAD"
        shake_x = int(math.sin(now * 16) * 1.5)
        shake_y = int(size * 0.05)

    elif mood == "DIZZY":
        shape = None
        shake_x = int(math.sin(now * 5) * 6)

    for side in (-1, 1):
        ex = cx + side * gap + shake_x + look_x
        ey = cy + shake_y + bounce + look_y

        if shape is None:
            draw_spiral(ex, ey, size * 0.46, now * 7 * side, colour, 3)
            continue

        image = scaled_eye(shape, side, width, height)
        screen.blit(image, image.get_rect(center=(ex, ey)))

        if mood == "SCARED":
            pupil = BG_TOP if (not theme_is_dark()) else (0, 0, 0)
            dot(ex + int(look_x * 0.3), ey, max(3, int(size * 0.13)), pupil)

        elif mood == "CRY":
            for drop in range(2):
                phase = (now * 1.3 + drop * 0.5 + (0.25 if side > 0 else 0)) % 1.0
                drop_x = ex + (-0.18 if drop == 0 else 0.2) * size
                drop_y = ey + size * 0.34 + phase * size * 0.8
                card(
                    (int(drop_x - 4), int(drop_y - 6), 8, 12),
                    (110, 190, 255), 4
                )

    if mood == "SCARED":
        # a sweat drop on the right
        sweat_x = cx + gap + int(size * 0.62)
        sweat_y = cy - int(size * 0.5) + int(math.sin(now * 8) * 3)
        pygame.draw.polygon(
            screen, (110, 190, 255),
            [(sweat_x, sweat_y - 9), (sweat_x - 5, sweat_y + 2), (sweat_x + 5, sweat_y + 2)]
        )
        dot(sweat_x, sweat_y + 3, 5, (110, 190, 255))

    elif mood == "EXCITED":
        for number in range(3):
            angle = now * 2.5 + number * 2.1
            draw_star(
                int(cx + math.cos(angle) * size * 1.5),
                int(cy - size * 0.2 + math.sin(angle) * size * 0.55),
                max(4, int(size * 0.12)), YELLOW
            )

    elif mood == "DIZZY":
        for number in range(3):
            angle = now * 4 + number * 2.09
            draw_star(
                int(cx + math.cos(angle) * size * 1.2),
                int(cy - size * 0.72 + math.sin(angle) * size * 0.16),
                max(5, int(size * 0.14)), YELLOW
            )


def draw_hand_icon(kind, x, y, size, colour):
    """Little rock / paper / scissors drawings (no emoji fonts needed)."""
    if kind == "ROCK":
        pygame.draw.circle(screen, colour, (x, y + int(size * 0.05)), int(size * 0.38))

        for step in (-1, 0, 1):
            pygame.draw.line(
                screen, CARD,
                (x + int(step * size * 0.17), y - int(size * 0.2)),
                (x + int(step * size * 0.17), y + int(size * 0.02)), 2
            )

    elif kind == "PAPER":
        card((x - int(size * 0.34), y - int(size * 0.06), int(size * 0.68), int(size * 0.5)), colour, 8)

        for step in range(4):
            lift = 0.18 if step in (1, 2) else 0.04
            card(
                (
                    x - int(size * 0.34) + int(step * size * 0.185),
                    y - int(size * (0.34 + lift)),
                    int(size * 0.15), int(size * (0.44 + lift))
                ),
                colour, 4
            )

    elif kind == "SCISSORS":
        pygame.draw.line(
            screen, colour,
            (x - int(size * 0.2), y + int(size * 0.3)),
            (x + int(size * 0.28), y - int(size * 0.4)), 5
        )
        pygame.draw.line(
            screen, colour,
            (x + int(size * 0.2), y + int(size * 0.3)),
            (x - int(size * 0.28), y - int(size * 0.4)), 5
        )

        for side in (-1, 1):
            pygame.draw.circle(
                screen, colour,
                (x + side * int(size * 0.22), y + int(size * 0.34)),
                int(size * 0.13), 3
            )

    else:
        centre_text = "?"
        centered_text(centre_text, x, y, colour, font_huge)


def draw_game_preview(rect):
    now = time.monotonic()
    draw_camera_preview(now, rect, False, 14)

    if not camera_running or latest_frame is None:
        return

    with hand_lock:
        box = hand_state["box"]
        seen = hand_state["time"]

    if box is not None and now - seen < 0.8:
        px, py, pw, ph = rect
        bx = px + int(box[0] * pw / CAMERA_WIDTH)
        by = py + int(box[1] * ph / CAMERA_HEIGHT)
        bw = max(4, int(box[2] * pw / CAMERA_WIDTH))
        bh = max(4, int(box[3] * ph / CAMERA_HEIGHT))
        pygame.draw.rect(screen, PINK, (bx, by, bw, bh), 2, border_radius=4)


def seen_gesture():
    """The sign you are showing now (NONE when no hand is seen)."""
    return gesture_majority(0.8, 1)


def draw_back_button():
    button(BACK_BUTTON, "< Back", MUTED, TRACK, font_label)


# =========================================================
# GAMES: MENU
# =========================================================

GAME_TILES = [
    ("RPS", "Rock Paper", "Scissors", "Show your hand", (16, 62, 142, 188), "PINK"),
    ("DODGE", "Dodge", "Bullet", "Finger gun at Emo", (169, 62, 142, 188), "MINT"),
    ("TTT", "Tic Tac", "Toe", "Touch the board", (322, 62, 142, 188), "BLUE")
]


def draw_menu_icon(key, x, y, colour):
    if key == "RPS":
        draw_hand_icon("SCISSORS", x, y, 52, colour)

    elif key == "DODGE":
        pygame.draw.circle(screen, colour, (x - 8, y), 14)
        pygame.draw.circle(screen, CARD, (x - 8, y), 6)
        card((x + 8, y - 4, 20, 8), colour, 4)
        pygame.draw.line(screen, colour, (x + 28, y), (x + 36, y), 3)

    else:
        for step in (-9, 9):
            pygame.draw.line(screen, colour, (x + step, y - 24), (x + step, y + 24), 3)
            pygame.draw.line(screen, colour, (x - 24, y + step), (x + 24, y + step), 3)

        pygame.draw.line(screen, colour, (x - 22, y - 22), (x - 12, y - 12), 3)
        pygame.draw.line(screen, colour, (x - 22, y - 12), (x - 12, y - 22), 3)
        pygame.draw.circle(screen, colour, (x + 17, y + 17), 6, 3)


def draw_game_menu():
    draw_text("Games", 22, 12, TEXT, font_title)
    draw_text("Play with Emo", 22, 38, MUTED, font_small)

    now = time.time()
    eyes_y = 24 + int(math.sin(now * 2) * 2)
    draw_game_eyes("HAPPY", 392, eyes_y, 22, now)

    for key, line1, line2, hint, rect, name in GAME_TILES:
        colour = globals()[name]
        soft = globals()[name + "_SOFT"]
        x, y, w, h = rect

        card(rect, CARD, 24)
        dot(x + w // 2, y + 52, 38, soft)
        draw_menu_icon(key, x + w // 2, y + 52, colour)

        centered_text(line1, x + w // 2, y + 108, TEXT, font_medium_bold)
        centered_text(line2, x + w // 2, y + 126, TEXT, font_medium_bold)
        centered_text(hint, x + w // 2, y + 146, MUTED, font_small)
        button((x + 20, y + 156, w - 40, 26), "PLAY", colour, soft, font_label)


def handle_menu_touch(x, y):
    for key, _, _, _, rect, _ in GAME_TILES:
        if hit(rect, x, y):
            start_game(key)
            return


# =========================================================
# GAME 1: ROCK PAPER SCISSORS
# =========================================================

RPS_NAMES = ("ROCK", "PAPER", "SCISSORS")
RPS_WORDS = ("ROCK", "PAPER", "SCISSORS", "SHOOT!")
RPS_STEP = 0.75

rps_state = "IDLE"
rps_start = 0.0
rps_you = "NONE"
rps_emo = "NONE"
rps_message = ""
rps_result = ""
rps_until = 0.0
rps_touch_choice = None
rps_cooldown = 0.0
rps_score = {"you": 0, "emo": 0, "draw": 0}

RPS_START_BUTTON = (178, 172, 124, 32)
RPS_CHOICE_BUTTONS = [
    ("ROCK", (166, 212, 48, 36)),
    ("PAPER", (216, 212, 48, 36)),
    ("SCISSORS", (266, 212, 48, 36))
]
RPS_YOU_PANEL = (14, 124, 142, 134)
RPS_EMO_PANEL = (324, 124, 142, 134)
RPS_PREVIEW = (24, 148, 122, 92)


def rps_begin():
    global rps_state, rps_start, rps_emo, rps_message, rps_you

    if rps_state == "COUNT":
        return

    rps_state = "COUNT"
    rps_start = time.monotonic()
    rps_emo = random.choice(RPS_NAMES)
    rps_you = "NONE"
    rps_message = ""
    set_game_mood("NORMAL", 0.1)


def rps_judge(you, emo):
    if you == emo:
        return "draw"

    # paper beats rock, scissors beat paper, rock beats scissors
    difference = (RPS_NAMES.index(you) - RPS_NAMES.index(emo)) % 3
    return "you" if difference == 1 else "emo"


def rps_finish():
    global rps_state, rps_you, rps_result, rps_until, rps_message
    global rps_touch_choice

    window_start = rps_start + RPS_STEP * 3 - 0.1
    seen = gesture_majority(1.2, 2, since=window_start)

    if seen in RPS_NAMES:
        rps_you = seen
    elif rps_touch_choice in RPS_NAMES:
        rps_you = rps_touch_choice
    else:
        rps_you = "NONE"

    rps_touch_choice = None
    rps_state = "RESULT"
    rps_until = time.time() + 3.6

    if rps_you == "NONE":
        rps_result = "none"
        rps_message = "No hand seen"
        set_game_mood("SAD", 2.5)
        return

    rps_result = rps_judge(rps_you, rps_emo)
    rps_score[rps_result] += 1

    if rps_result == "you":
        rps_message = "YOU WIN!"
        set_game_mood("CRY", 3.4)
    elif rps_result == "emo":
        rps_message = "EMO WINS!"
        set_game_mood(random.choice(("HAPPY", "EXCITED")), 3.4)
    else:
        rps_message = "DRAW!"
        set_game_mood("SURPRISED", 2.4)


def update_rps(now_mono):
    global rps_state, rps_cooldown

    if rps_state == "COUNT":
        if now_mono - rps_start >= RPS_STEP * 3 + 0.65:
            rps_finish()

    elif rps_state == "RESULT":
        if time.time() >= rps_until:
            rps_state = "IDLE"
            rps_cooldown = time.monotonic() + 1.2

    elif rps_state == "IDLE":
        # hold a fist for about a second to start the next round
        if now_mono > rps_cooldown and gesture_majority(1.0, 6) == "ROCK":
            rps_begin()


def draw_rps():
    now = time.time()
    now_mono = time.monotonic()
    update_rps(now_mono)

    draw_back_button()
    right_text(
        f"You {rps_score['you']}   Emo {rps_score['emo']}   Draw {rps_score['draw']}",
        470, 16, MUTED, font_label
    )

    mood = current_game_mood("NORMAL")

    if rps_state == "COUNT":
        steps = (now_mono - rps_start) / RPS_STEP
        mood = "NORMAL"
        bob = int(math.sin(steps * math.pi * 2) * 7) if steps < 3 else 0
        draw_game_eyes(mood, 240, 78 + bob, 52, now)
    else:
        draw_game_eyes(mood, 240, 78, 52, now)

    # panels
    card(RPS_YOU_PANEL, CARD, 20)
    draw_text("YOU", RPS_YOU_PANEL[0] + 12, RPS_YOU_PANEL[1] + 6, PINK, font_label)
    draw_game_preview(RPS_PREVIEW)

    shown = seen_gesture()
    label = {
        "ROCK": "Rock", "PAPER": "Paper", "SCISSORS": "Scissors",
        "GUN": "Gun", "FIRE": "Pointing", "NONE": "No hand"
    }.get(shown, "No hand")

    if not camera_running:
        label = "Camera off"

    centered_text(label, RPS_YOU_PANEL[0] + 71, RPS_YOU_PANEL[1] + 123, TEXT, font_medium_bold)

    card(RPS_EMO_PANEL, CARD, 20)
    draw_text("EMO", RPS_EMO_PANEL[0] + 12, RPS_EMO_PANEL[1] + 6, BLUE, font_label)

    centre_x = RPS_EMO_PANEL[0] + 71
    centre_y = RPS_EMO_PANEL[1] + 66

    if rps_state == "RESULT" and rps_emo in RPS_NAMES:
        draw_hand_icon(rps_emo, centre_x, centre_y, 76, BLUE)
        centered_text(rps_emo.title(), centre_x, RPS_EMO_PANEL[1] + 123, TEXT, font_medium_bold)
    else:
        dots = "?" if rps_state != "COUNT" else "?" * (1 + int(now * 4) % 3)
        centered_text(dots, centre_x, centre_y, FAINT, font_huge)

    # the middle
    if rps_state == "COUNT":
        step = min(3, int((now_mono - rps_start) / RPS_STEP))
        word = RPS_WORDS[step]
        centered_text(word, 240, 164, PINK if step == 3 else TEXT, font_huge)
        centered_text("Show your sign on SHOOT!", 240, 200, MUTED, font_small)

    elif rps_state == "RESULT":
        colour = {"you": MINT, "emo": PINK, "draw": YELLOW, "none": MUTED}[rps_result]
        centered_text(rps_message, 240, 164, colour, font_large)

        if rps_you in RPS_NAMES:
            centered_text(f"{rps_you.title()} vs {rps_emo.title()}", 240, 192, MUTED, font_medium)

    else:
        centered_text("Hold a fist or tap START", 240, 152, MUTED, font_small)
        button(RPS_START_BUTTON, "START", PINK, PINK_SOFT, font_large, active=True)

    for name, rect in RPS_CHOICE_BUTTONS:
        selected = rps_touch_choice == name
        card(rect, PINK if selected else TRACK, 14)
        draw_hand_icon(name, rect[0] + 24, rect[1] + 20, 26, CARD if selected else MUTED)


def handle_rps_touch(x, y):
    global rps_touch_choice

    if hit(BACK_BUTTON, x, y):
        start_game("MENU")
        return

    for name, rect in RPS_CHOICE_BUTTONS:
        if hit(rect, x, y):
            rps_touch_choice = name

            # no camera? a tap plays a whole round straight away
            if rps_state in ("IDLE", "RESULT"):
                rps_begin()

            return

    if rps_state in ("IDLE", "RESULT") and hit(RPS_START_BUTTON, x, y):
        rps_begin()


# =========================================================
# GAME 2: DODGE THE BULLET
# =========================================================

FLIGHT_SECONDS = 0.95
DODGE_CHANCE = 0.55
DODGE_EYES = (240, 100)
DODGE_SIZE = 66

dodge_state = "IDLE"
dodge_shot_at = 0.0
dodge_will_dodge = False
dodge_side = 1
dodge_until = 0.0
dodge_cooldown = 0.0
dodge_aim_until = 0.0
dodge_fire_request = False
dodge_flash_until = 0.0
dodge_score = {"shots": 0, "hits": 0, "dodged": 0}
dodge_note = ""

DODGE_PREVIEW = (14, 168, 118, 90)
DODGE_FIRE_BUTTON = (352, 216, 112, 40)


def dodge_fire():
    global dodge_state, dodge_shot_at, dodge_will_dodge, dodge_side
    global dodge_cooldown, dodge_fire_request, dodge_note

    dodge_fire_request = False
    dodge_state = "FLY"
    dodge_shot_at = time.monotonic()
    dodge_will_dodge = random.random() < DODGE_CHANCE
    dodge_side = random.choice((-1, 1))
    dodge_cooldown = dodge_shot_at + 1.4
    dodge_score["shots"] += 1
    dodge_note = ""
    set_game_mood("SCARED", FLIGHT_SECONDS + 0.2)


def smooth_step(value):
    value = max(0.0, min(1.0, value))
    return value * value * (3 - 2 * value)


def dodge_offset(now_mono):
    """How far Emo has slid to the side to get out of the way."""
    if dodge_state == "FLY" and dodge_will_dodge:
        progress = (now_mono - dodge_shot_at) / FLIGHT_SECONDS
        return int(dodge_side * 118 * smooth_step((progress - 0.35) / 0.25))

    if dodge_state == "DODGED":
        back = 1 - smooth_step((time.time() - (dodge_until - 1.8)) / 0.6)
        return int(dodge_side * 118 * back)

    return 0


def update_dodge(now_mono):
    global dodge_state, dodge_until, dodge_aim_until, dodge_flash_until, dodge_note

    now = time.time()

    if dodge_state == "IDLE":
        sign = gesture_majority(0.7, 2)

        if sign in ("GUN", "FIRE"):
            set_game_mood("SCARED", 0.5)

        if sign == "GUN":
            dodge_aim_until = now_mono + 1.6

        ready = now_mono >= dodge_cooldown

        if ready and dodge_fire_request:
            dodge_fire()

        elif (
            ready
            and now_mono < dodge_aim_until
            and gesture_count("FIRE", 0.8) >= 2
        ):
            dodge_fire()

    elif dodge_state == "FLY":
        if now_mono - dodge_shot_at >= FLIGHT_SECONDS:
            if dodge_will_dodge:
                dodge_state = "DODGED"
                dodge_until = now + 1.8
                dodge_score["dodged"] += 1
                dodge_note = "DODGED!"
                set_game_mood(random.choice(("EXCITED", "HAPPY")), 1.8)
            else:
                dodge_state = "HIT"
                dodge_until = now + 2.8
                dodge_flash_until = now + 0.3
                dodge_score["hits"] += 1
                dodge_note = "HIT!"
                set_game_mood("DIZZY", 2.8)

    elif dodge_state in ("HIT", "DODGED"):
        if now >= dodge_until:
            dodge_state = "IDLE"
            dodge_note = ""


def draw_bullet(x, y, colour):
    for step in range(1, 5):
        card((int(x - 2), int(y + step * 6), 4, 5), mix(colour, BG_TOP, step * 0.2), 2)

    card((int(x - 3), int(y - 7), 6, 14), colour, 3)
    card((int(x - 2), int(y - 9), 4, 4), (255, 245, 210), 2)


def draw_dodge():
    now = time.time()
    now_mono = time.monotonic()
    update_dodge(now_mono)

    draw_back_button()
    right_text(
        f"Shots {dodge_score['shots']}   Hits {dodge_score['hits']}   Dodged {dodge_score['dodged']}",
        470, 16, MUTED, font_label
    )

    cx, cy = DODGE_EYES
    offset = dodge_offset(now_mono)
    mood = current_game_mood("NORMAL")

    glance = (offset // 6, 0)

    if dodge_state == "FLY" and dodge_will_dodge:
        progress = (now_mono - dodge_shot_at) / FLIGHT_SECONDS

        if progress > 0.3:
            mood = "SCARED"

    draw_game_eyes(mood, cx + offset, cy, DODGE_SIZE, now, glance)

    # the bullet
    if dodge_state == "FLY":
        progress = (now_mono - dodge_shot_at) / FLIGHT_SECONDS
        start_y = 252
        end_y = cy + 6 if not dodge_will_dodge else cy - 70
        bullet_y = start_y + (end_y - start_y) * min(1.0, progress)
        draw_bullet(cx, bullet_y, YELLOW)

    if now < dodge_flash_until:
        burst = int((dodge_flash_until - now) / 0.3 * 60) + 20
        pygame.draw.circle(screen, YELLOW, (cx, cy), burst, 4)
        draw_star(cx, cy, burst // 2 + 8, (255, 245, 210))

    if dodge_note:
        centered_text(
            dodge_note, cx, 172,
            PINK if dodge_note == "HIT!" else MINT, font_huge
        )

    # camera and help
    draw_game_preview(DODGE_PREVIEW)

    shown = seen_gesture()
    label = {
        "ROCK": "Fist", "PAPER": "Open hand", "SCISSORS": "Two fingers",
        "GUN": "Gun - aim!", "FIRE": "Bang!", "NONE": "No hand"
    }.get(shown, "No hand")

    if not camera_running:
        label = "Camera off"

    draw_text(label, DODGE_PREVIEW[0] + 4, DODGE_PREVIEW[1] - 16, PINK, font_label)

    if dodge_state == "IDLE":
        lines = ("Make a finger gun", "Aim at Emo, drop thumb")
    else:
        lines = ("", "")

    centered_text(lines[0], 240, 206, MUTED, font_small)
    centered_text(lines[1], 240, 222, MUTED, font_small)

    button(DODGE_FIRE_BUTTON, "FIRE", PINK, PINK_SOFT, font_large, active=dodge_state == "FLY")


def handle_dodge_touch(x, y):
    global dodge_fire_request

    if hit(BACK_BUTTON, x, y):
        start_game("MENU")
        return

    if hit(DODGE_FIRE_BUTTON, x, y) and dodge_state == "IDLE":
        dodge_fire_request = True


# =========================================================
# GAME 3: TIC TAC TOE
# =========================================================

TTT_LINES = (
    (0, 1, 2), (3, 4, 5), (6, 7, 8),
    (0, 3, 6), (1, 4, 7), (2, 5, 8),
    (0, 4, 8), (2, 4, 6)
)

TTT_ORIGIN = (28, 56)
TTT_CELL = 62
TTT_NEW_BUTTON = (292, 196, 160, 38)

ttt_board = [""] * 9
ttt_over = False
ttt_winner_name = ""
ttt_line = None
ttt_ai_at = 0.0
ttt_score = {"you": 0, "emo": 0, "draw": 0}


def ttt_check(board):
    for a, b, c in TTT_LINES:
        if board[a] and board[a] == board[b] == board[c]:
            return board[a], (a, b, c)

    if all(board):
        return "DRAW", None

    return "", None


def ttt_minimax(board, player):
    """Best score for O: +1 O wins, -1 X wins, 0 draw."""
    winner, _ = ttt_check(board)

    if winner == "O":
        return 1
    if winner == "X":
        return -1
    if winner == "DRAW":
        return 0

    scores = []

    for index in range(9):
        if not board[index]:
            board[index] = player
            scores.append(ttt_minimax(board, "X" if player == "O" else "O"))
            board[index] = ""

    return max(scores) if player == "O" else min(scores)


def ttt_pick_move(board):
    empty = [i for i in range(9) if not board[i]]

    # now and then Emo slips, so you can win
    if random.random() < 0.22:
        return random.choice(empty)

    best = None
    best_score = -2

    for index in empty:
        board[index] = "O"
        score = ttt_minimax(board, "X")
        board[index] = ""

        if score > best_score:
            best_score = score
            best = index

    return best


def ttt_new():
    global ttt_board, ttt_over, ttt_winner_name, ttt_line, ttt_ai_at

    ttt_board = [""] * 9
    ttt_over = False
    ttt_winner_name = ""
    ttt_line = None
    ttt_ai_at = 0.0
    set_game_mood("NORMAL", 0.1)


def ttt_after_move():
    global ttt_over, ttt_winner_name, ttt_line

    winner, line = ttt_check(ttt_board)

    if not winner:
        return

    ttt_over = True
    ttt_line = line

    if winner == "X":
        ttt_winner_name = "You win!"
        ttt_score["you"] += 1
        set_game_mood("CRY", 30)
    elif winner == "O":
        ttt_winner_name = "Emo wins!"
        ttt_score["emo"] += 1
        set_game_mood("EXCITED", 30)
    else:
        ttt_winner_name = "Draw"
        ttt_score["draw"] += 1
        set_game_mood("SURPRISED", 30)


def update_ttt():
    global ttt_ai_at

    if ttt_over or not ttt_ai_at:
        return

    if time.time() >= ttt_ai_at:
        ttt_ai_at = 0.0
        move = ttt_pick_move(ttt_board)

        if move is not None:
            ttt_board[move] = "O"
            ttt_after_move()


def draw_ttt():
    now = time.time()
    update_ttt()

    draw_back_button()
    right_text(
        f"You {ttt_score['you']}   Emo {ttt_score['emo']}   Draw {ttt_score['draw']}",
        470, 16, MUTED, font_label
    )

    ox, oy = TTT_ORIGIN
    size = TTT_CELL

    card((ox - 10, oy - 8, size * 3 + 20, size * 3 + 16), CARD, 22)

    for step in (1, 2):
        pygame.draw.line(screen, FAINT, (ox + step * size, oy + 6), (ox + step * size, oy + size * 3 - 6), 3)
        pygame.draw.line(screen, FAINT, (ox + 6, oy + step * size), (ox + size * 3 - 6, oy + step * size), 3)

    for index, mark in enumerate(ttt_board):
        cx = ox + (index % 3) * size + size // 2
        cy = oy + (index // 3) * size + size // 2

        if mark == "X":
            pygame.draw.line(screen, PINK, (cx - 16, cy - 16), (cx + 16, cy + 16), 6)
            pygame.draw.line(screen, PINK, (cx - 16, cy + 16), (cx + 16, cy - 16), 6)
        elif mark == "O":
            pygame.draw.circle(screen, BLUE, (cx, cy), 19, 6)

    if ttt_line:
        a, _, c = ttt_line
        ax = ox + (a % 3) * size + size // 2
        ay = oy + (a // 3) * size + size // 2
        cx = ox + (c % 3) * size + size // 2
        cy = oy + (c // 3) * size + size // 2
        pygame.draw.line(screen, YELLOW, (ax, ay), (cx, cy), 5)

    mood = current_game_mood("NORMAL")
    draw_game_eyes(mood, 372, 98, 40, now, (-6, 4) if mood == "NORMAL" else (0, 0))

    if ttt_over:
        colour = {"You win!": MINT, "Emo wins!": PINK}.get(ttt_winner_name, YELLOW)
        centered_text(ttt_winner_name, 372, 162, colour, font_large)
        button(TTT_NEW_BUTTON, "PLAY AGAIN", PINK, PINK_SOFT, font_medium_bold, active=True)
    else:
        text = "Emo is thinking..." if ttt_ai_at else "Your turn: you are X"
        centered_text(text, 372, 162, MUTED, font_medium)


def handle_ttt_touch(x, y):
    global ttt_ai_at

    if hit(BACK_BUTTON, x, y):
        start_game("MENU")
        return

    if ttt_over:
        if hit(TTT_NEW_BUTTON, x, y):
            ttt_new()

        return

    if ttt_ai_at:
        return

    ox, oy = TTT_ORIGIN
    column = (x - ox) // TTT_CELL
    row = (y - oy) // TTT_CELL

    if 0 <= column < 3 and 0 <= row < 3:
        index = int(row * 3 + column)

        if not ttt_board[index]:
            ttt_board[index] = "X"
            ttt_after_move()

            if not ttt_over:
                ttt_ai_at = time.time() + 0.7


# =========================================================
# GAMES: PAGE
# =========================================================

def start_game(name):
    """Open a game ("RPS", "DODGE", "TTT") or go back to the menu."""
    global game_mode, rps_state, rps_touch_choice, rps_cooldown
    global dodge_state, dodge_fire_request, dodge_note, dodge_cooldown

    game_mode = name
    set_game_mood("NORMAL", 0.1)

    with hand_lock:
        del hand_history[:]

    if name == "RPS":
        rps_state = "IDLE"
        rps_touch_choice = None
        rps_cooldown = time.monotonic() + 1.2
        rps_score.update(you=0, emo=0, draw=0)

    elif name == "DODGE":
        dodge_state = "IDLE"
        dodge_fire_request = False
        dodge_note = ""
        dodge_cooldown = time.monotonic() + 0.8
        dodge_score.update(shots=0, hits=0, dodged=0)

    elif name == "TTT":
        ttt_new()
        ttt_score.update(you=0, emo=0, draw=0)

    # the hand games need the camera
    if name in ("RPS", "DODGE") and not camera_running and not camera_busy:
        run_camera_job(start_camera)


def games_enter():
    global tracking_enabled, status_message

    tracking_enabled = False
    reset_tracking_state()
    status_message = "GAMES"

    try:
        pan.centre_now()
        tilt.centre_now()
    except Exception:
        pass

    start_game("MENU")


def games_leave():
    global game_mode

    game_mode = "MENU"


def draw_games_page():
    if game_mode == "RPS":
        draw_rps()
    elif game_mode == "DODGE":
        draw_dodge()
    elif game_mode == "TTT":
        draw_ttt()
    else:
        draw_game_menu()


def handle_games_touch(x, y):
    if game_mode == "RPS":
        handle_rps_touch(x, y)
    elif game_mode == "DODGE":
        handle_dodge_touch(x, y)
    elif game_mode == "TTT":
        handle_ttt_touch(x, y)
    else:
        handle_menu_touch(x, y)


# =========================================================
# PAGE ROUTER
# =========================================================

def draw_page():
    if wifi_active:
        draw_background()
        draw_wifi()
        draw_toast()
        draw_alert()
        return

    if power_menu_open and current_page != P_EMO:
        close_power_menu()

    draw_background()

    if current_page == P_HOME:
        draw_home()

    elif current_page == P_SYSTEM:
        draw_system()

    elif current_page == P_MUSIC:
        draw_music()

    elif current_page == P_GLASS:
        draw_glass_music()

    elif current_page == P_LYRICS:
        draw_lyrics()

    elif current_page == P_CONTROL:
        draw_control()

    elif current_page == P_EMO:
        draw_emo()

    elif current_page == P_TIMER:
        draw_timer_page()

    elif current_page == P_CAMERA:
        draw_camera_page()

    elif current_page == P_JOY:
        draw_joystick_page()

    elif current_page == P_GALLERY:
        draw_gallery_page()

    elif current_page == P_NOTIFY:
        draw_notify_page()

    elif current_page == P_GAMES:
        draw_games_page()

    elif current_page == P_SCRIBBLE:
        draw_scribble_page()

    elif current_page == P_STOCKS:
        draw_stocks_page()

    elif current_page == P_SPORTS:
        draw_sports_page()

    elif current_page == P_SOCIAL:
        draw_social_page()

    draw_navigation()
    draw_toast()
    draw_voice_overlay()
    draw_alert()


# =========================================================
# VOICE: "HELLO GROOT", TAP TO TALK AND SPOKEN ANSWERS
# =========================================================
# Everything here is free and runs on the Pi, with no account:
#   listening : Vosk small English model (offline)
#   speaking  : Piper (offline), or eSpeak-NG as a plain backup
#   audio     : the paired Bluetooth speaker, used in "call" mode so that
#               its microphone works too (PulseAudio / PipeWire tools)
# Run  ./deskos_voice_setup.sh install  once to get all the parts.

import shutil
import select
import wave

VOICE_HOME = os.path.expanduser("~/deskos-voice")
VOICE_MODEL_DIR = os.path.join(VOICE_HOME, "vosk-model")
VOICE_PIPER = os.path.join(VOICE_HOME, "piper", "piper")
VOICE_PIPER_MODEL = os.path.join(VOICE_HOME, "voices", "en_US-lessac-low.onnx")
VOICE_BEEP_FILE = os.path.join(CONFIG_DIR, "voice_beep.wav")

VOICE_RATE = 16000
VOICE_COMMAND_SECONDS = 8.0
VOICE_FOLLOWUP_SECONDS = 7.0

# The wake phrase is "Hello Emo" (or "Hey Emo"). The listener accepts a
# greeting plus a word that sounds like Emo. Run
#   python3 deskos_v12.py --voice-hear
# to see what your speaker hears, then add words in settings.json under
# "voice_names" (or remove words that wake it by mistake).
VOICE_GREETINGS = ("hello", "hey", "hi", "hallo")
VOICE_NAMES = ["emo", "amo", "ammo", "emma", "demo", "emu", "imo", "eemo", "groot"]

# words that wake it even without "hello" (set "voice_wake_loose": false in
# settings.json if it wakes too easily)
VOICE_LOOSE_NAMES = ["emo", "amo", "groot"]

voice_lock = threading.Lock()
voice_status = {
    "state": "off",      # off, starting, idle, listening, thinking, speaking, error
    "message": "Voice is off",
    "heard": "",
    "reply": "",
    "since": 0.0
}
voice_missing_list = []
voice_talk = threading.Event()
voice_model = None
voice_module = None
voice_proc = None
voice_mute_until = 0.0
voice_dry = False
voice_force_a2dp = False
voice_speaker_mic = True
voice_emo_prev = None
voice_emo_timer = None


def set_voice(state=None, message=None, heard=None, reply=None):
    with voice_lock:
        if state is not None and state != voice_status["state"]:
            voice_status["state"] = state
            voice_status["since"] = time.time()
        if message is not None:
            voice_status["message"] = message
        if heard is not None:
            voice_status["heard"] = heard
        if reply is not None:
            voice_status["reply"] = reply


def voice_info():
    with voice_lock:
        info = dict(voice_status)

    info["enabled"] = bool(app_settings.get("voice"))
    info["mac"] = str(app_settings.get("voice_mac") or "")
    info["missing"] = list(voice_missing_list)
    info["available"] = not voice_missing_list
    info.pop("since", None)
    return info


def voice_check_missing():
    """What is not installed yet (empty list = ready)."""
    global voice_module

    missing = []

    try:
        import vosk
        voice_module = vosk
    except Exception:
        missing.append("vosk (pip install vosk)")

    if not os.path.isdir(VOICE_MODEL_DIR):
        missing.append("speech model in " + VOICE_MODEL_DIR)

    if not (shutil.which("parec") or shutil.which("arecord")):
        missing.append("parec or arecord")

    if not (shutil.which("paplay") or shutil.which("aplay")):
        missing.append("paplay or aplay")

    return missing


def voice_run(command, timeout=8):
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, timeout=timeout
        )
        return (result.stdout or "") + (result.stderr or "")
    except Exception:
        return ""


# ---------------------------------------------------------
# Bluetooth speaker: connect, switch to call mode, make it default
# ---------------------------------------------------------

def voice_bluetooth_prepare():
    """Connects the paired speaker and, if wanted, turns its microphone on.
    Returns a short message for the screen."""
    global voice_speaker_mic

    voice_speaker_mic = bool(app_settings.get("voice_speaker_mic", True))

    if not os.environ.get("XDG_RUNTIME_DIR"):
        os.environ["XDG_RUNTIME_DIR"] = "/run/user/%d" % os.getuid()

    if not shutil.which("bluetoothctl") or not shutil.which("pactl"):
        return "Using the default microphone and speaker"

    mac = str(app_settings.get("voice_mac") or "").strip().upper()

    if not mac:
        paired = voice_run(["bluetoothctl", "devices", "Paired"])
        if not paired.strip():
            paired = voice_run(["bluetoothctl", "devices"])

        found = []
        for line in paired.splitlines():
            match = re.match(r"Device\s+([0-9A-Fa-f:]{17})\s+(.*)", line.strip())
            if match:
                found.append(match.group(1).upper())

        for candidate in found:
            info = voice_run(["bluetoothctl", "info", candidate])
            if "Audio Sink" in info or "Handsfree" in info or "Headset" in info:
                mac = candidate
                break

    if not mac:
        return "No Bluetooth speaker is paired. Using the default audio."

    info = voice_run(["bluetoothctl", "info", mac])

    if "Connected: yes" not in info:
        voice_run(["bluetoothctl", "connect", mac], 20)
        time.sleep(2)

    card = ""
    underscored = mac.replace(":", "_")

    for _ in range(10):
        for line in voice_run(["pactl", "list", "short", "cards"]).splitlines():
            if underscored in line:
                card = line.split()[1]
                break
        if card:
            break
        time.sleep(1)

    if not card:
        return "Speaker not connected. Is it on and in range?"

    use_headset = voice_speaker_mic and not voice_force_a2dp

    profile_set = ""

    if use_headset:
        # the speaker's microphone only exists in its "call" (headset) mode
        profiles = ("headset-head-unit-msbc", "headset-head-unit",
                    "headset-head-unit-cvsd")
    else:
        # speaker used only for sound (clear music mode); another microphone listens
        profiles = ("a2dp-sink", "a2dp-sink-sbc_xq")

    for profile in profiles:
        out = voice_run(["pactl", "set-card-profile", card, profile])
        if "Failure" not in out and "not found" not in out.lower():
            profile_set = profile
            break

    time.sleep(1.5)

    sink = source = other = ""

    for line in voice_run(["pactl", "list", "short", "sinks"]).splitlines():
        parts = line.split()
        if len(parts) > 1 and "bluez" in parts[1]:
            sink = parts[1]

    for line in voice_run(["pactl", "list", "short", "sources"]).splitlines():
        parts = line.split()
        if len(parts) < 2 or ".monitor" in parts[1]:
            continue
        if "bluez" in parts[1]:
            source = parts[1]
        elif not other:
            other = parts[1]

    if sink:
        voice_run(["pactl", "set-default-sink", sink])
        voice_run(["pactl", "set-sink-mute", sink, "0"])
        voice_run(["pactl", "set-sink-volume", sink, "100%"])

    chosen = source if use_headset else other

    if chosen:
        voice_run(["pactl", "set-default-source", chosen])
        voice_run(["pactl", "set-source-mute", chosen, "0"])
        voice_run(["pactl", "set-source-volume", chosen, "100%"])

    if use_headset:
        if not profile_set or not source:
            return "Speaker connected, but its microphone did not start"
        return "Speaker and microphone ready"

    if not other:
        return "Speaker ready, but no other microphone found (plug in a USB microphone)"

    return "Speaker for sound, separate microphone for listening"


# ---------------------------------------------------------
# Microphone
# ---------------------------------------------------------

def voice_open_mic():
    source = str(app_settings.get("voice_mic") or "").strip()

    if shutil.which("parec"):
        command = ["parec", "--format=s16le", "--rate=%d" % VOICE_RATE,
                   "--channels=1", "--latency-msec=100"]
        if source:
            command += ["-d", source]
    else:
        command = ["arecord", "-q", "-t", "raw", "-f", "S16_LE",
                   "-r", str(VOICE_RATE), "-c", "1"]
        if source:
            command += ["-D", source]

    return subprocess.Popen(
        command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0
    )


def voice_read(proc, wait=3.0):
    """One chunk of sound (about 0.12 s). None when the microphone is silent
    for too long or has stopped."""
    try:
        ready, _, _ = select.select([proc.stdout], [], [], wait)
        if not ready:
            return None
        chunk = proc.stdout.read(4000)

        if not chunk:
            return None

        # keep every sound sample whole (two bytes each)
        if len(chunk) % 2:
            chunk += proc.stdout.read(1) or b"\x00"

        return chunk
    except Exception:
        return None


def voice_drain(proc):
    """Throw away sound that piled up while the speaker was talking."""
    try:
        while True:
            ready, _, _ = select.select([proc.stdout], [], [], 0)
            if not ready:
                return
            if not proc.stdout.read(4000):
                return
    except Exception:
        return


def voice_close_mic():
    global voice_proc

    proc = voice_proc
    voice_proc = None

    if proc is not None:
        try:
            proc.terminate()
            proc.wait(timeout=2)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass


# ---------------------------------------------------------
# Speaking
# ---------------------------------------------------------

def voice_raw_player(rate):
    if shutil.which("paplay"):
        return ["paplay", "--raw", "--rate=%d" % rate,
                "--format=s16le", "--channels=1"]
    return ["aplay", "-q", "-t", "raw", "-f", "S16_LE", "-r", str(rate), "-c", "1"]


def voice_wav_player():
    if shutil.which("paplay"):
        return ["paplay"]
    return ["aplay", "-q"]


def voice_piper_rate():
    try:
        with open(VOICE_PIPER_MODEL + ".json", "r", encoding="utf-8") as handle:
            return int(json.load(handle)["audio"]["sample_rate"])
    except Exception:
        return 16000


def voice_speak(text):
    """Says the text out loud and waits until it has finished."""
    global voice_mute_until

    text = re.sub(r"\s+", " ", str(text)).strip()[:400]

    if not text:
        return False

    voice_mute_until = time.time() + 60

    spoken = False

    use_piper = (str(app_settings.get("voice_engine", "espeak")).lower() == "piper"
                 or not (shutil.which("espeak-ng") or shutil.which("espeak")))

    try:
        if use_piper and os.path.isfile(VOICE_PIPER) and os.path.isfile(VOICE_PIPER_MODEL):
            try:
                make = subprocess.Popen(
                    [VOICE_PIPER, "--model", VOICE_PIPER_MODEL, "--output-raw"],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL, cwd=os.path.dirname(VOICE_PIPER)
                )
                play = subprocess.Popen(
                    voice_raw_player(voice_piper_rate()),
                    stdin=make.stdout, stderr=subprocess.DEVNULL
                )
                make.stdout.close()
                make.stdin.write((text + "\n").encode("utf-8"))
                make.stdin.close()
                try:
                    play.wait(timeout=12 + len(text) * 0.6)
                except subprocess.TimeoutExpired:
                    play.kill()
                    make.kill()
                    raise
                make.wait(timeout=5)
                spoken = play.returncode == 0
            except Exception as error:
                print("Piper error:", error)

        if not spoken:
            engine = shutil.which("espeak-ng") or shutil.which("espeak")

            if engine:
                make = subprocess.Popen(
                    [engine, "-v", "en-us+f3", "-s", "145", "--stdout", text],
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
                )
                play = subprocess.Popen(
                    voice_wav_player(), stdin=make.stdout,
                    stderr=subprocess.DEVNULL
                )
                make.stdout.close()
                try:
                    play.wait(timeout=12 + len(text) * 0.6)
                except subprocess.TimeoutExpired:
                    play.kill()
                    make.kill()
                    raise
                make.wait(timeout=5)
                spoken = play.returncode == 0
    except Exception as error:
        print("Speak error:", error)

    voice_mute_until = time.time() + 0.6
    return spoken


def voice_beep():
    """A short 'I am listening' beep through the same speaker."""
    try:
        if not os.path.isfile(VOICE_BEEP_FILE):
            os.makedirs(CONFIG_DIR, exist_ok=True)

            with wave.open(VOICE_BEEP_FILE, "wb") as handle:
                handle.setnchannels(1)
                handle.setsampwidth(2)
                handle.setframerate(16000)
                frames = bytearray()

                for i in range(int(16000 * 0.16)):
                    fade = min(1.0, i / 300, (2560 - i) / 300)
                    value = int(9000 * max(0.0, fade) *
                                math.sin(2 * math.pi * 990 * i / 16000))
                    frames += value.to_bytes(2, "little", signed=True)

                handle.writeframes(bytes(frames))

        subprocess.run(
            voice_wav_player() + [VOICE_BEEP_FILE],
            stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL, timeout=5
        )
    except Exception:
        pass


# ---------------------------------------------------------
# Emo shows what it is doing
# ---------------------------------------------------------

def voice_emo(mode, hold=4.0):
    global emo_mode, voice_emo_prev, voice_emo_timer

    if voice_dry:
        return

    if voice_emo_prev is None:
        voice_emo_prev = emo_mode

    emo_mode = mode

    if voice_emo_timer is not None:
        voice_emo_timer.cancel()

    def restore():
        global emo_mode, voice_emo_prev
        if voice_emo_prev is not None:
            emo_mode = voice_emo_prev
            voice_emo_prev = None

    voice_emo_timer = threading.Timer(hold, restore)
    voice_emo_timer.daemon = True
    voice_emo_timer.start()


# ---------------------------------------------------------
# Understanding what was said
# ---------------------------------------------------------

VOICE_PAGE_WORDS = [
    (P_GLASS, ["glass music", "glass"]),
    (P_NOTIFY, ["notifications", "notification", "notify", "reminders"]),
    (P_SYSTEM, ["performance", "system", "stats", "status"]),
    (P_LYRICS, ["lyrics"]),
    (P_MUSIC, ["music", "player"]),
    (P_CONTROL, ["control"]),
    (P_EMO, ["emo", "eyes"]),
    (P_TIMER, ["timer", "stopwatch", "alarm", "alarms"]),
    (P_CAMERA, ["camera"]),
    (P_JOY, ["joystick"]),
    (P_GALLERY, ["gallery", "photos", "pictures"]),
    (P_GAMES, ["games", "game"]),
    (P_SCRIBBLE, ["scribble", "drawing"]),
    (P_STOCKS, ["stocks", "stock", "share market", "markets", "market"]),
    (P_SPORTS, ["sports", "sport", "cricket", "f1", "formula one", "formula 1", "racing"]),
    (P_SOCIAL, ["social", "counter", "subscribers", "followers", "youtube", "instagram"]),
    (P_HOME, ["home", "main", "clock"]),
]

VOICE_OPEN_WORDS = ("open", "go to", "goto", "go", "change", "switch", "show", "take me",
                    "tab", "page", "screen", "launch", "bring up")

# words dropped before checking if the person only said a tab name
VOICE_FILLER = {"the", "a", "tab", "page", "screen", "to", "go", "open", "show", "me",
                "please", "switch", "change", "take", "my", "now", "can", "you",
                "let", "lets", "s", "launch", "bring", "up", "on", "tabs"}


def voice_page_request(text):
    """(page, alias) when the person asks for a tab, else None. Works for
    'go home', 'music tab', 'open the gallery' and just 'music'."""
    core = " ".join(word for word in text.split() if word not in VOICE_FILLER)
    asked = _has_any(text, list(VOICE_OPEN_WORDS))

    for page, aliases in VOICE_PAGE_WORDS:
        for alias in aliases:
            if core == alias or (asked and _has_any(text, [alias])):
                return page, alias

    return None

VOICE_JOKES = [
    "Why did the robot go on holiday? It needed to recharge its batteries.",
    "What do you call a sleepy robot? A snooze button.",
    "Why was the computer cold? It left its Windows open.",
    "I told my Wi-Fi a joke, but it did not get it. Too many connections.",
    "Why do robots never panic? They have nerves of steel."
]

VOICE_HOW_ARE_YOU = [
    "I'm doing great, thank you for asking!",
    "I feel happy and a little bit shiny.",
    "All my circuits are warm and cozy. I'm good!",
    "I'm wonderful. Sitting on your desk is a great job."
]


def voice_do(kind, value):
    if not voice_dry:
        ui_requests.put((kind, value))


def _say_number(value):
    try:
        return str(int(round(float(value))))
    except (TypeError, ValueError):
        return None


def voice_aqi_words(aqi):
    if aqi <= 50:
        return "good"
    if aqi <= 100:
        return "moderate"
    if aqi <= 150:
        return "unhealthy for sensitive people"
    if aqi <= 200:
        return "unhealthy"
    if aqi <= 300:
        return "very unhealthy"
    return "hazardous"


def voice_weather_text(text):
    data = weather_data
    temperature = _say_number(data.get("temperature"))

    if temperature is None:
        return "I don't have the weather yet. Please check the Wi-Fi and try again."

    description = str(data.get("description", "")).lower()
    parts = [f"Right now it is {temperature} degrees and {description}."]

    if "tomorrow" in text:
        days = data.get("days") or []
        if len(days) > 1:
            high = _say_number(days[1].get("hi"))
            low = _say_number(days[1].get("lo"))
            if high and low:
                return f"Tomorrow the high is {high} degrees and the low is {low}."
        return "I don't have tomorrow's forecast yet."

    feels = _say_number(data.get("feels"))
    if feels and feels != temperature:
        parts.append(f"It feels like {feels}.")

    high = _say_number(data.get("hi"))
    low = _say_number(data.get("lo"))
    if high and low:
        parts.append(f"Today's high is {high} and the low is {low}.")

    rain = _say_number(data.get("rain"))
    if rain is not None:
        parts.append(f"The chance of rain is {rain} percent.")

    humidity = _say_number(data.get("humidity"))
    if humidity is not None:
        parts.append(f"Humidity is {humidity} percent.")

    try:
        aqi = int(round(float(data.get("aqi"))))
        parts.append(f"The air quality index is {aqi}, which is {voice_aqi_words(aqi)}.")
    except (TypeError, ValueError):
        pass

    return " ".join(parts)


def voice_feelings(text):
    """Answer to 'how are you feeling?'. Returns (reply, emotion, follow)."""
    words = set(text.split())

    negative = ("not good" in text or "not great" in text or "not well" in text
                or "not okay" in text or "not so good" in text or "not fine" in text
                or "not happy" in text)

    sad = {"bad", "sad", "terrible", "awful", "upset", "stressed", "angry",
           "worse", "depressed", "lonely", "sick", "unwell", "anxious",
           "horrible", "down", "worried"}
    tired = {"tired", "sleepy", "exhausted", "drained", "sleep"}
    good = {"good", "great", "fine", "happy", "awesome", "amazing", "well",
            "excellent", "nice", "okay", "ok", "better", "wonderful",
            "fantastic", "cool", "alright"}

    if negative or words & sad:
        return ("I'm sorry you are feeling that way. Try one slow, deep breath. "
                "Talking to a friend or someone at home can really help. "
                "I'm right here with you.", "SAD", None)

    if words & tired:
        return ("You sound tired. Maybe drink some water and take a short rest. "
                "I'll keep watch.", "SLEEPY", None)

    if words & good:
        return "That's wonderful to hear! It makes me happy too.", "HAPPY", None

    return "Thank you for telling me. I'm always here if you want to talk.", "HAPPY", None


def _has_any(text, words):
    return any(re.search(r"\b" + re.escape(word) + r"\b", text) for word in words)


def voice_understand(text):
    """Returns (reply, emotion, follow). follow is None or a function that
    understands the next thing the person says."""

    text = re.sub(r"[^a-z0-9' ]", " ", str(text).lower())
    text = re.sub(r"\s+", " ", text).strip().replace("what's", "what is")

    if not text:
        return "I didn't hear anything.", "SAD", None

    # --- voice off ---
    if _has_any(text, ["stop listening", "voice off", "turn off voice", "mute yourself"]):
        voice_do("voice", {"enabled": False})
        return ("Okay, voice is off. Tap the mic on the Emo page or use the app "
                "to turn me on again.", "SLEEPY", None)

    # --- tabs ---
    if _has_any(text, ["next tab", "next page"]) or _has_any(text, ["previous tab", "previous page", "last tab"]):
        order = visible_order()
        step = 1 if "next" in text else -1
        index = order.index(current_page) if current_page in order else 0
        target = order[(index + step) % len(order)]
        voice_do("page", target)
        return f"Opening {PAGE_NAMES[target]}.", "HAPPY", None

    request = voice_page_request(text)

    if request:
        page, alias = request

        if not page_available(page):
            return ("The joystick is only in DeskOS Pro, so this one "
                    "does not have it."), "SAD", None

        if page in hidden_pages():
            return f"The {PAGE_NAMES[page]} tab is hidden. Show it in the app first.", "SAD", None

        if page == P_SPORTS:
            global sports_view
            sports_view = 1 if alias in ("f1", "formula one", "formula 1", "racing") else 0

        voice_do("page", page)
        return f"Opening {PAGE_NAMES[page]}.", "HAPPY", None

    # --- watch face and colours ---
    if _has_any(text, ["theme", "colour", "color", "colours", "colors"]) and \
            _has_any(text, ["change", "next", "switch"]):
        index = THEME_ORDER.index(theme_mode) if theme_mode in THEME_ORDER else 0
        voice_do("theme", THEME_ORDER[(index + 1) % len(THEME_ORDER)])
        return "Changing the colours.", "HAPPY", None

    if "face" in text and _has_any(text, ["change", "next", "new", "watch"]):
        voice_do("face", (face_index + 1) % FACE_COUNT)
        return "Here is a new watch face.", "HAPPY", None

    # --- weather ---
    if _has_any(text, ["weather", "temperature", "forecast", "raining", "rain",
                       "umbrella", "hot", "cold", "air quality", "aqi", "humidity"]):
        return voice_weather_text(text), "HAPPY", None

    # --- live data ---
    if _has_any(text, ["subscribers", "subscriber", "followers", "follower", "instagram", "youtube"]):
        return voice_social_text(text), "HAPPY", None

    if _has_any(text, ["f1", "formula one", "formula 1", "grand prix", "race"]):
        if _has_any(text, ["leading", "leader", "leads", "standings", "championship", "won", "winner",
                           "last race", "result", "results", "podium", "position", "positions"]):
            return voice_f1_table_text(text), "HAPPY", None
        return voice_f1_text(), "HAPPY", None

    if _has_any(text, ["cricket", "score", "scores", "live score"]):
        return voice_cricket_text(), "HAPPY", None

    if _has_any(text, ["gold", "silver", "sensex", "nifty", "bitcoin", "stock market",
                       "stocks", "share market", "gold rate", "gold price"]):
        return voice_stocks_text(text), "HAPPY", None

    # --- feelings ---
    if _has_any(text, ["ask me how i am", "ask me how i m", "how am i doing",
                       "check on me", "ask how i am", "ask me how i am doing"]):
        return "Sure! How are you feeling today?", "HAPPY", voice_follow_feelings

    if _has_any(text, ["how are you", "how are you doing", "how do you do",
                       "how is it going", "are you okay", "are you ok", "how r you"]):
        reply = random.choice(VOICE_HOW_ARE_YOU) + " How about you?"
        return reply, "HAPPY", voice_follow_feelings

    # --- time and date ---
    if _has_any(text, ["time", "clock time"]) and "timer" not in text:
        now = datetime.now()
        return "It is " + now.strftime("%I:%M %p").lstrip("0") + ".", "NORMAL", None

    if _has_any(text, ["date", "day", "today"]):
        now = datetime.now()
        return "Today is " + now.strftime("%A, %d %B") + ".", "NORMAL", None

    # --- small talk ---
    if _has_any(text, ["who are you", "your name", "what are you"]):
        return "I am Emo, your DeskOS desk robot. Nice to meet you!", "HAPPY", None

    if _has_any(text, ["thank you", "thanks"]):
        return "You are welcome!", "HAPPY", None

    if _has_any(text, ["joke", "funny"]):
        return random.choice(VOICE_JOKES), "HAPPY", None

    if _has_any(text, ["good morning", "good afternoon", "good evening", "hello", "hi", "hey"]):
        hour = datetime.now().hour
        part = "morning" if hour < 12 else "afternoon" if hour < 18 else "evening"
        return f"Hello! Good {part}. How can I help?", "HAPPY", None

    if _has_any(text, ["good night", "go to sleep"]):
        return "Good night! Sweet dreams.", "SLEEPY", None

    if _has_any(text, ["what can you do", "help", "commands"]):
        return ("You can say: go home, music tab, what is the weather, gold rate, cricket score, "
                "next F1 race, how many subscribers, what time is it, how are you, "
                "or tell me a joke."), "HAPPY", None

    return ("Sorry, I did not understand. Try saying: go home, "
            "or what is the weather."), "SAD", None


def voice_follow_feelings(text):
    text = re.sub(r"[^a-z' ]", " ", str(text).lower()).strip()
    return voice_feelings(text)


# ---------------------------------------------------------
# Listening loop
# ---------------------------------------------------------

def voice_wake_names():
    names = list(VOICE_NAMES)
    extra = app_settings.get("voice_names")

    if isinstance(extra, list):
        names += [str(item).lower() for item in extra if str(item).strip()]

    return names


def voice_wake_loose():
    return bool(app_settings.get("voice_wake_loose", True))


def voice_new_wake_recogniser():
    phrases = [f"{greeting} {name}"
               for greeting in VOICE_GREETINGS for name in voice_wake_names()]

    if voice_wake_loose():
        phrases += list(VOICE_LOOSE_NAMES)

    return voice_module.KaldiRecognizer(
        voice_model, VOICE_RATE, json.dumps(phrases + ["[unk]"])
    )


def voice_is_wake(text):
    words = str(text).split()
    names = voice_wake_names()

    if any(word in VOICE_GREETINGS for word in words) and \
            any(word in names for word in words):
        return True

    return voice_wake_loose() and any(word in VOICE_LOOSE_NAMES for word in words)


def voice_listen(proc, seconds):
    """Listens until the person stops talking. Returns the words or ''."""
    recogniser = voice_module.KaldiRecognizer(voice_model, VOICE_RATE)
    voice_drain(proc)

    end = time.time() + seconds
    last = ""

    while time.time() < end and running:
        chunk = voice_read(proc, 2.0)

        if chunk is None:
            break

        if recogniser.AcceptWaveform(chunk):
            text = json.loads(recogniser.Result()).get("text", "").strip()
            if text:
                return text
        else:
            partial = json.loads(recogniser.PartialResult()).get("partial", "")
            if partial and partial != last:
                last = partial
                set_voice(heard=partial)

    return json.loads(recogniser.FinalResult()).get("text", "").strip()


def voice_answer(reply, emotion):
    set_voice("speaking", reply, reply=reply)
    voice_emo(emotion, 5.0)

    if not voice_speak(reply):
        # no speech engine: the answer is still shown on the screen
        time.sleep(min(6.0, 1.0 + len(reply) / 18.0))


def voice_conversation(proc):
    set_voice("listening", "Listening...", heard="", reply="")
    voice_emo("SURPRISED", 8.0)
    voice_beep()
    time.sleep(0.2)

    text = voice_listen(proc, VOICE_COMMAND_SECONDS)
    follow = None

    for _ in range(3):
        if not text:
            voice_answer("I didn't hear anything.", "SAD")
            break

        set_voice("thinking", "Heard: " + text, heard=text)

        if follow is not None:
            reply, emotion, follow = follow(text)
        else:
            reply, emotion, follow = voice_understand(text)

        voice_answer(reply, emotion)

        if follow is None:
            break

        voice_drain(proc)
        set_voice("listening", "Listening...", heard="")
        voice_beep()
        text = voice_listen(proc, VOICE_FOLLOWUP_SECONDS)


def voice_worker():
    global voice_model, voice_proc, voice_module, voice_force_a2dp

    silent_since = 0.0

    recogniser = None
    ever_checked = False
    last_tried = 0.0

    while running:
        if not app_settings.get("voice"):
            if voice_proc is not None:
                voice_close_mic()
            if voice_model is not None:
                voice_model = None
                recogniser = None
            if voice_status["state"] != "off":
                set_voice("off", "Voice is off")
            voice_talk.clear()
            time.sleep(0.4)
            continue

        if not ever_checked or voice_missing_list:
            if time.time() - last_tried > 3.0:
                last_tried = time.time()
                voice_missing_list[:] = voice_check_missing()
                ever_checked = True

        if voice_missing_list:
            set_voice("error", "Not installed yet: " + ", ".join(voice_missing_list)
                      + ". Run deskos_voice_setup.sh install")
            time.sleep(1.0)
            continue

        try:
            if voice_model is None:
                set_voice("starting", "Loading the speech model...")
                voice_module.SetLogLevel(-1)
                voice_model = voice_module.Model(VOICE_MODEL_DIR)
                recogniser = None

            if voice_proc is None or voice_proc.poll() is not None:
                set_voice("starting", "Connecting the speaker...")
                message = voice_bluetooth_prepare()
                voice_proc = voice_open_mic()
                recogniser = voice_new_wake_recogniser()
                set_voice("idle", message + ". Say Hello Emo.")

            chunk = voice_read(voice_proc, 5.0)

            if chunk is None:
                set_voice("starting", "No sound from the microphone. Retrying...")
                voice_close_mic()
                time.sleep(2.0)
                continue

            if time.time() < voice_mute_until:
                silent_since = 0.0
                continue

            # a microphone that sends only zeros is not working
            if chunk.count(0) == len(chunk):
                silent_since = silent_since or time.time()

                if time.time() - silent_since > 12.0:
                    silent_since = 0.0
                    voice_close_mic()

                    if voice_speaker_mic and not voice_force_a2dp:
                        voice_force_a2dp = True
                        set_voice("starting", "The speaker's mic sends only silence. "
                                  "Switching to a separate microphone...")
                    else:
                        set_voice("error", "The microphone sends only silence. "
                                  "Plug in a USB microphone.")
                        time.sleep(5.0)

                    continue
            else:
                silent_since = 0.0

            woke = False

            if voice_talk.is_set():
                voice_talk.clear()
                woke = True
            elif recogniser.AcceptWaveform(chunk):
                woke = voice_is_wake(json.loads(recogniser.Result()).get("text", ""))
            else:
                woke = voice_is_wake(json.loads(recogniser.PartialResult()).get("partial", ""))

            if woke and voice_status["state"] == "idle":
                voice_conversation(voice_proc)
                voice_drain(voice_proc)
                recogniser = voice_new_wake_recogniser()
                set_voice("idle", "Say Hello Emo.", heard="")

        except Exception as error:
            print("Voice error:", error)
            set_voice("error", "Voice problem: " + str(error)[:70])
            voice_close_mic()
            time.sleep(3.0)

    voice_close_mic()


def voice_tap():
    """Tap on the mic button (Emo page)."""
    if not app_settings.get("voice"):
        voice_request({"enabled": True})
        show_toast("Voice is on. Tap the mic again to talk.")
        return

    state = voice_status["state"]

    if state == "idle":
        voice_talk.set()
        show_toast("Listening...")
    elif state == "error":
        show_toast(fit_text(voice_status["message"], font_medium_bold, 380), 5.0)
    else:
        show_toast("Voice: " + state)


def voice_request(value):
    """Applied on the main loop: turn voice on or off, set the speaker, talk."""
    if "enabled" in value:
        app_settings["voice"] = bool(value["enabled"])
        save_app_settings()
        show_toast("Voice is on. Say Hello Emo" if value["enabled"] else "Voice is off")

    if "mac" in value:
        app_settings["voice_mac"] = str(value["mac"]).upper()
        save_app_settings()
        # reconnect to the new speaker
        voice_close_mic()

    if value.get("talk") and app_settings.get("voice"):
        voice_talk.set()


MIC_X = 40
MIC_Y = 36


def draw_mic_button():
    state = voice_status["state"]
    on = bool(app_settings.get("voice"))

    if state == "listening":
        colour = (255, 70, 70) if int(time.time() * 3) % 2 else PINK
    else:
        colour = PINK if on else MUTED

    dot(MIC_X, MIC_Y, 16, PINK_SOFT)
    card((MIC_X - 4, MIC_Y - 11, 8, 14), colour, 4)
    pygame.draw.arc(screen, colour, (MIC_X - 8, MIC_Y - 7, 16, 14), math.pi, 2 * math.pi, 2)
    pygame.draw.line(screen, colour, (MIC_X, MIC_Y + 7), (MIC_X, MIC_Y + 11), 2)
    pygame.draw.line(screen, colour, (MIC_X - 4, MIC_Y + 11), (MIC_X + 4, MIC_Y + 11), 2)

    if not on:
        pygame.draw.line(screen, colour, (MIC_X - 10, MIC_Y + 10), (MIC_X + 10, MIC_Y - 10), 2)


def draw_voice_overlay():
    """A small banner on every page while Groot listens or answers."""
    state = voice_status["state"]

    if state not in ("listening", "thinking", "speaking"):
        return

    title = {"listening": "Listening", "thinking": "Thinking", "speaking": "Emo says"}[state]

    if state == "speaking":
        body = voice_status["reply"]
    else:
        body = voice_status["heard"] or "Go ahead, I'm listening"

    card((50, 40, 380, 50), PINK_SOFT, 18)
    dot(70, 58, 5, PINK if int(time.time() * 3) % 2 else PINK_SOFT)
    draw_text(title, 82, 47, PINK, font_small)
    draw_text(fit_text(body, font_small, 330), 82, 67, TEXT, font_small)


def voice_shutdown():
    voice_close_mic()


# ---------------------------------------------------------
# Command line helpers for setting the voice up
#   python3 deskos_v12.py --voice-test   (full test, answers are not acted on)
#   python3 deskos_v12.py --voice-hear   (shows what the microphone hears)
# ---------------------------------------------------------

def voice_selftest(hear_only=False):
    global voice_model, voice_proc, voice_dry, running

    voice_dry = True
    running = True
    load_app_settings()

    print("Checking the parts...")
    missing = voice_check_missing()

    if missing:
        print("MISSING:", ", ".join(missing))
        print("Run ./deskos_voice_setup.sh install first.")
        return

    print("OK: speech engine, model, microphone and speaker tools found.")
    print("Speaker:", voice_bluetooth_prepare())

    voice_module.SetLogLevel(-1)
    voice_model = voice_module.Model(VOICE_MODEL_DIR)
    voice_proc = voice_open_mic()

    if not hear_only:
        print("Saying hello...")
        ok = voice_speak("Hello, I am Emo. This is the voice test.")
        print("Speech played." if ok else "COULD NOT SPEAK: check eSpeak and the speaker.")

    voice_drain(voice_proc)

    if hear_only:
        import array

        print("\nSpeak now. Press Ctrl+C to stop. Say 'hello emo' a few times.")
        print("The 'level' line shows how loud the microphone is (0 = silence, 32767 = max).")
        recogniser = voice_module.KaldiRecognizer(voice_model, VOICE_RATE)
        wake_listener = voice_new_wake_recogniser()
        peak = 0
        shown = time.time()
        last = ""

        while True:
            chunk = voice_read(voice_proc, 5.0)

            if chunk is None:
                print("(no sound from the microphone)")
                continue

            if wake_listener.AcceptWaveform(chunk):
                wake_text = json.loads(wake_listener.Result()).get("text", "")
            else:
                wake_text = json.loads(wake_listener.PartialResult()).get("partial", "")

            if voice_is_wake(wake_text):
                print(">>> WAKE WORD DETECTED (heard as: %s)" % wake_text)
                wake_listener = voice_new_wake_recogniser()

            samples = array.array("h", chunk)
            if samples:
                peak = max(peak, max(abs(value) for value in samples))

            if time.time() - shown >= 1.0:
                print("level:", peak)
                peak = 0
                shown = time.time()

            if recogniser.AcceptWaveform(chunk):
                text = json.loads(recogniser.Result()).get("text", "")
                if text:
                    print("HEARD:", text, " <- wake word?", voice_is_wake(text))
                last = ""
            else:
                partial = json.loads(recogniser.PartialResult()).get("partial", "")
                if partial and partial != last:
                    last = partial
                    print("   ...", partial)
        return

    print("\nSay: Hello Emo ... then a command. Press Ctrl+C to stop.")
    recogniser = voice_new_wake_recogniser()

    while True:
        chunk = voice_read(voice_proc, 5.0)

        if chunk is None:
            print("(no sound from the microphone)")
            continue

        if time.time() < voice_mute_until:
            continue

        if recogniser.AcceptWaveform(chunk):
            text = json.loads(recogniser.Result()).get("text", "")
        else:
            text = json.loads(recogniser.PartialResult()).get("partial", "")

        if voice_is_wake(text):
            print("Wake word heard!")
            voice_conversation(voice_proc)
            print("Heard:", voice_status["heard"], "| Answer:", voice_status["reply"])
            voice_drain(voice_proc)
            recogniser = voice_new_wake_recogniser()
            print("\nListening for Hello Emo again...")


# =========================================================
# LIVE TABS: STOCKS, SPORTS (CRICKET AND F1), SOCIAL COUNTER
# =========================================================
# All data comes from free web services, read only while a tab is open
# (so a Pi Zero 2 W stays light). None of them is guaranteed to stay free
# or unchanged: when one fails the tab says why instead of showing old
# numbers as if they were live.
#   stocks  : Yahoo Finance chart data (no account)
#   cricket : ESPNcricinfo's public match list (no account)
#   F1      : Jolpica-F1 (the free Ergast replacement, no account)
#   YouTube : YouTube Data API (free key from Google Cloud)
#   Instagram: Instagram's public profile data (often blocked, best effort)

from datetime import timezone, timedelta

LIVE_UA = {"User-Agent": "Mozilla/5.0 (X11; Linux armv7l) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/120 Safari/537.36"}

STOCK_DEFAULTS = ["GC=F", "SI=F", "^NSEI", "^BSESN", "RELIANCE.NS",
                  "TCS.NS", "BTC-USD", "INR=X"]
STOCK_NAMES = {
    "GC=F": "Gold oz", "SI=F": "Silver oz", "^NSEI": "Nifty 50",
    "^BSESN": "Sensex", "BTC-USD": "Bitcoin", "INR=X": "USD/INR",
    "CL=F": "Crude oil", "^GSPC": "S&P 500", "^IXIC": "Nasdaq",
    "ETH-USD": "Ethereum", "HDFCBANK.NS": "HDFC Bank", "INFY.NS": "Infosys",
    "RELIANCE.NS": "Reliance", "TCS.NS": "TCS", "SBIN.NS": "SBI"
}

CRICKET_URL = "https://hs-consumer-api.espncricinfo.com/v1/pages/matches/current?lang=en&latest=true"
F1_NEXT_URL = "https://api.jolpi.ca/ergast/f1/current/next.json"
F1_LAST_URL = "https://api.jolpi.ca/ergast/f1/current/last/results.json"
F1_STANDINGS_URL = "https://api.jolpi.ca/ergast/f1/current/driverStandings.json"

live_lock = threading.Lock()
live_force = set()
live_stamp = {"stocks": 0.0, "cricket": 0.0, "f1": 0.0, "social": 0.0}

stocks_data = {"rows": [], "gold": None, "updated": 0.0, "error": ""}
cricket_data = {"matches": [], "updated": 0.0, "error": ""}
f1_data = {"race": None, "sessions": [], "last": "", "standings": [], "results": [],
           "results_name": "", "updated": 0.0, "error": ""}
social_data = {
    "youtube": {"count": None, "name": "", "base": None, "updated": 0.0, "error": ""},
    "instagram": {"count": None, "name": "", "base": None, "updated": 0.0, "error": ""}
}

sports_view = 0     # 0 cricket, 1 F1 next race, 2 F1 tables

SPORTS_TAB_RECTS = [(16, 8, 100, 30), (122, 8, 110, 30), (238, 8, 116, 30)]

LIVE_GREEN = (70, 190, 110)
LIVE_RED = (232, 80, 80)
YOUTUBE_RED = (235, 48, 48)
INSTAGRAM_PINK = (214, 62, 150)


def live_get(url, headers=None, timeout=10):
    merged = dict(LIVE_UA)

    if headers:
        merged.update(headers)

    response = requests.get(url, headers=merged, timeout=timeout)
    response.raise_for_status()
    return response.json()


def fmt_number(value, decimals=None):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "--"

    if decimals is None:
        decimals = 0 if abs(number) >= 1000 else 2

    return f"{number:,.{decimals}f}"


def fmt_inr(value):
    """Indian digit grouping: 1,28,450"""
    try:
        number = int(round(float(value)))
    except (TypeError, ValueError):
        return "--"

    sign = "-" if number < 0 else ""
    digits = str(abs(number))

    if len(digits) <= 3:
        return sign + digits

    head, tail = digits[:-3], digits[-3:]
    groups = []

    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]

    if head:
        groups.insert(0, head)

    return sign + ",".join(groups) + "," + tail


def fmt_percent(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return ""

    return f"{number:+.2f}%"


def clock_text(stamp):
    return time.strftime("%H:%M", time.localtime(stamp)) if stamp else "--:--"


# ---------------------------------------------------------
# Stocks
# ---------------------------------------------------------

def stocks_symbol_list():
    saved = app_settings.get("stocks_symbols")

    if isinstance(saved, list):
        cleaned = [str(item).strip().upper() for item in saved if str(item).strip()]
        if cleaned:
            return cleaned[:8]

    return list(STOCK_DEFAULTS)


def yahoo_quote(symbol):
    from urllib.parse import quote

    url = ("https://query1.finance.yahoo.com/v8/finance/chart/"
           + quote(symbol, safe="^=.-") + "?range=1d&interval=1d")
    meta = live_get(url)["chart"]["result"][0]["meta"]

    price = meta.get("regularMarketPrice")
    previous = meta.get("chartPreviousClose") or meta.get("previousClose")
    change = None

    if price is not None and previous:
        change = (price - previous) / previous * 100.0

    return {
        "symbol": symbol,
        "name": STOCK_NAMES.get(symbol) or symbol.split(".")[0].replace("^", ""),
        "price": price,
        "change": change
    }


def gold_duty_percent():
    try:
        return max(0.0, min(40.0, float(app_settings.get("gold_duty", 15.0))))
    except (TypeError, ValueError):
        return 15.0


def live_fetch_stocks():
    rows = []
    quotes = {}
    error = ""

    wanted = stocks_symbol_list()

    for symbol in wanted + [s for s in ("GC=F", "INR=X") if s not in wanted]:
        try:
            quote_row = yahoo_quote(symbol)
            quotes[symbol] = quote_row

            if symbol in wanted:
                rows.append(quote_row)
        except Exception as problem:
            error = str(problem)[:60]

    gold = None
    gold_quote = quotes.get("GC=F")
    rupee = quotes.get("INR=X")

    if gold_quote and rupee and gold_quote["price"] and rupee["price"]:
        world = gold_quote["price"] * rupee["price"] / 31.1035 * 10.0
        # India: import duty (15% since May 2026, changeable in the app) and 3% GST
        india = world * (1 + gold_duty_percent() / 100.0) * 1.03

        gold = {
            "usd_oz": gold_quote["price"],
            "world_10g": world,
            "inr_10g": india,
            "k22_10g": india * 22 / 24,
            "change": gold_quote["change"]
        }

    with live_lock:
        if rows or gold:
            stocks_data.update(rows=rows, gold=gold, updated=time.time(), error="")
        else:
            stocks_data["error"] = error or "No prices received"

    live_stamp["stocks"] = time.time()


# ---------------------------------------------------------
# Cricket
# ---------------------------------------------------------

def parse_cricket(data):
    matches = data.get("matches") if isinstance(data, dict) else None

    if not isinstance(matches, list):
        raise ValueError("Cricket service sent unexpected data")

    result = []

    for match in matches:
        if not isinstance(match, dict):
            continue

        teams = []

        for item in match.get("teams") or []:
            info = item.get("team") or {}
            teams.append({
                "name": str(info.get("abbreviation") or info.get("name") or "?"),
                "long": str(info.get("longName") or info.get("name") or ""),
                "score": str(item.get("score") or ""),
                "info": str(item.get("scoreInfo") or "")
            })

        state = str(match.get("state") or "").upper()
        stage = str(match.get("stage") or "").upper()

        if state == "LIVE" or stage == "RUNNING":
            rank, label = 0, "LIVE"
        elif state in ("PRE", "SCHEDULED") or stage == "SCHEDULED":
            rank, label = 1, "SOON"
        else:
            rank, label = 2, "DONE"

        series = match.get("series") or {}
        title = " - ".join(
            part for part in (str(series.get("alternateName") or series.get("name") or ""),
                              str(match.get("title") or "")) if part
        )

        result.append({
            "rank": rank, "label": label, "teams": teams[:2],
            "title": title, "status": str(match.get("statusText") or "")
        })

    result.sort(key=lambda item: item["rank"])
    return result[:3]


def live_fetch_cricket():
    url = str(app_settings.get("cricket_url") or CRICKET_URL)

    try:
        matches = parse_cricket(live_get(url))

        with live_lock:
            cricket_data.update(matches=matches, updated=time.time(), error="")
    except Exception as problem:
        with live_lock:
            cricket_data["error"] = str(problem)[:70]

    live_stamp["cricket"] = time.time()


# ---------------------------------------------------------
# Formula 1
# ---------------------------------------------------------

def f1_time(date_text, time_text):
    if not date_text:
        return None

    stamp = date_text + " " + (time_text or "12:00:00Z")
    stamp = stamp.replace("Z", "")

    try:
        parsed = datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None

    return parsed.replace(tzinfo=timezone.utc).astimezone()


def parse_f1(data):
    races = data["MRData"]["RaceTable"]["Races"]

    if not races:
        return None, []

    race = races[0]
    start = f1_time(race.get("date"), race.get("time"))
    circuit = race.get("Circuit") or {}
    place = circuit.get("Location") or {}

    summary = {
        "name": str(race.get("raceName") or "Grand Prix"),
        "round": str(race.get("round") or ""),
        "circuit": str(circuit.get("circuitName") or ""),
        "place": ", ".join(x for x in (place.get("locality"), place.get("country")) if x),
        "start": start
    }

    sessions = []

    for key, label in (("FirstPractice", "Practice 1"), ("SecondPractice", "Practice 2"),
                       ("ThirdPractice", "Practice 3"), ("SprintQualifying", "Sprint Quali"),
                       ("Sprint", "Sprint"), ("Qualifying", "Qualifying")):
        item = race.get(key)

        if isinstance(item, dict):
            when = f1_time(item.get("date"), item.get("time"))
            if when:
                sessions.append({"label": label, "time": when})

    if start:
        sessions.append({"label": "Race", "time": start})

    sessions.sort(key=lambda item: item["time"])
    return summary, sessions


def live_fetch_f1():
    problem = ""
    race, sessions = None, []

    try:
        race, sessions = parse_f1(live_get(F1_NEXT_URL))
    except Exception as error:
        problem = str(error)[:70]

    last = results_name = ""
    results = []

    try:
        races = live_get(F1_LAST_URL)["MRData"]["RaceTable"]["Races"]

        if races and races[0].get("Results"):
            results_name = str(races[0].get("raceName", "Last race"))
            winner = races[0]["Results"][0]["Driver"]
            last = "%s: %s won" % (results_name, winner.get("familyName", "?"))

            for item in races[0]["Results"][:10]:
                driver = item.get("Driver") or {}
                results.append({
                    "pos": str(item.get("position", "")),
                    "code": str(driver.get("code") or str(driver.get("familyName", "?"))[:3].upper()),
                    "name": (str(driver.get("givenName", "")) + " " + str(driver.get("familyName", ""))).strip(),
                    "time": str((item.get("Time") or {}).get("time") or item.get("status") or "")
                })
    except Exception as error:
        problem = problem or str(error)[:70]

    standings = []

    try:
        table = live_get(F1_STANDINGS_URL)["MRData"]["StandingsTable"]["StandingsLists"][0]["DriverStandings"]

        for item in table[:10]:
            driver = item.get("Driver") or {}
            constructors = item.get("Constructors") or [{}]
            standings.append({
                "pos": str(item.get("position", "")),
                "code": str(driver.get("code") or str(driver.get("familyName", "?"))[:3].upper()),
                "name": (str(driver.get("givenName", "")) + " " + str(driver.get("familyName", ""))).strip(),
                "points": str(item.get("points", "")),
                "team": str(constructors[0].get("name", ""))
            })
    except Exception as error:
        problem = problem or str(error)[:70]

    with live_lock:
        if race or standings or results:
            f1_data.update(race=race, sessions=sessions, last=last, standings=standings,
                           results=results, results_name=results_name,
                           updated=time.time(),
                           error="" if race else "No more races this season")
        else:
            f1_data["error"] = problem or "No F1 data"

    live_stamp["f1"] = time.time()


def f1_countdown(when):
    seconds = int((when - datetime.now(timezone.utc).astimezone()).total_seconds())

    if seconds <= -2 * 3600:
        return "finished"

    if seconds <= 0:
        return "RACE ON NOW"

    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes = rest // 60

    if days:
        return f"in {days}d {hours}h"

    if hours:
        return f"in {hours}h {minutes}m"

    return f"in {minutes} min"


# ---------------------------------------------------------
# Social counters
# ---------------------------------------------------------

def live_fetch_social():
    channel = str(app_settings.get("yt_channel") or "").strip()
    key = str(app_settings.get("yt_key") or "").strip()
    user = str(app_settings.get("ig_user") or "").strip().lstrip("@")

    youtube = social_data["youtube"]

    if not channel or not key:
        youtube["error"] = "Add your channel and API key in the app"
    else:
        try:
            from urllib.parse import quote

            if channel.startswith("UC"):
                selector = "id=" + quote(channel)
            else:
                selector = "forHandle=" + quote(channel if channel.startswith("@") else "@" + channel)

            data = live_get(
                "https://www.googleapis.com/youtube/v3/channels?part=statistics,snippet&"
                + selector + "&key=" + quote(key)
            )
            item = data["items"][0]
            stats = item["statistics"]

            if stats.get("hiddenSubscriberCount"):
                raise ValueError("Subscriber count is hidden")

            count = int(stats["subscriberCount"])

            with live_lock:
                if youtube["base"] is None:
                    youtube["base"] = count
                youtube.update(count=count, name=item["snippet"].get("title", ""),
                               updated=time.time(), error="")
        except Exception as problem:
            youtube["error"] = ("Channel not found or key not accepted"
                                if "items" in str(problem) or "403" in str(problem)
                                else str(problem)[:60])

    instagram = social_data["instagram"]

    if not user:
        instagram["error"] = "Add your Instagram name in the app"
    else:
        try:
            data = live_get(
                "https://www.instagram.com/api/v1/users/web_profile_info/?username=" + user,
                {"x-ig-app-id": "936619743392459"}
            )
            info = data["data"]["user"]
            count = int(info["edge_followed_by"]["count"])

            with live_lock:
                if instagram["base"] is None:
                    instagram["base"] = count
                instagram.update(count=count, name=info.get("full_name") or user,
                                 updated=time.time(), error="")
        except Exception:
            instagram["error"] = "Instagram blocked the request (it often does)"

    live_stamp["social"] = time.time()


# ---------------------------------------------------------
# Worker: fetches only for the tab that is open
# ---------------------------------------------------------

def live_worker():
    while running:
        try:
            now = time.time()
            wanted = None

            if current_page == P_STOCKS:
                if "stocks" in live_force or now - live_stamp["stocks"] > 60:
                    wanted = "stocks"
            elif current_page == P_SPORTS:
                name = "f1" if sports_view >= 1 else "cricket"
                limit = 900 if name == "f1" else 30
                if name in live_force or now - live_stamp[name] > limit:
                    wanted = name
            elif current_page == P_SOCIAL:
                if "social" in live_force or now - live_stamp["social"] > 300:
                    wanted = "social"

            if wanted:
                live_force.discard(wanted)
                live_stamp[wanted] = now      # no hammering when it fails
                {"stocks": live_fetch_stocks, "cricket": live_fetch_cricket,
                 "f1": live_fetch_f1, "social": live_fetch_social}[wanted]()
        except Exception as problem:
            print("Live data error:", problem)

        time.sleep(1.5)


def live_fresh(name, seconds):
    """For voice answers: fetch now if what we have is old."""
    if time.time() - live_stamp[name] > seconds:
        {"stocks": live_fetch_stocks, "cricket": live_fetch_cricket,
         "f1": live_fetch_f1, "social": live_fetch_social}[name]()


def live_request(value):
    """From the phone app (main loop)."""
    if "stocks" in value:
        app_settings["stocks_symbols"] = list(value["stocks"])
        live_force.add("stocks")

    if "gold_duty" in value:
        app_settings["gold_duty"] = value["gold_duty"]
        live_force.add("stocks")

    for key in ("yt_channel", "yt_key", "ig_user"):
        if key in value:
            app_settings[key] = value[key]
            live_force.add("social")

            for name in ("youtube", "instagram"):
                social_data[name]["base"] = None

    if value.get("refresh"):
        live_force.update(("stocks", "cricket", "f1", "social"))

    save_app_settings()
    show_toast("Live tab settings saved")


def live_info():
    return {
        "stocks": stocks_symbol_list(),
        "yt_channel": str(app_settings.get("yt_channel") or ""),
        "yt_key_set": bool(app_settings.get("yt_key")),
        "ig_user": str(app_settings.get("ig_user") or ""),
        "gold_duty": gold_duty_percent()
    }


# ---------------------------------------------------------
# Spoken answers (used by the voice assistant)
# ---------------------------------------------------------

def _spoken_score(text):
    return re.sub(r"(\d+)/(\d+)", r"\1 for \2", str(text))


def voice_stocks_text(text):
    live_fresh("stocks", 120)

    with live_lock:
        gold = stocks_data["gold"]
        rows = list(stocks_data["rows"])

    if not gold and not rows:
        return "I could not get the prices right now."

    def change_words(change):
        if change is None:
            return ""
        return (", up " if change >= 0 else ", down ") + f"{abs(change):.1f} percent"

    wants = lambda *words: any(re.search(r"\b" + w + r"\b", text) for w in words)
    parts = []

    if wants("gold", "rate", "price", "prices") and gold and not wants("sensex", "nifty", "silver", "bitcoin"):
        parts.append("In India, 24 carat gold is about %s rupees per 10 grams%s, and 22 carat is about %s. "
                     "That is an estimate with %s percent import duty and 3 percent GST. "
                     "The world price works out to %s." % (
                         fmt_inr(gold["inr_10g"]), change_words(gold["change"]), fmt_inr(gold["k22_10g"]),
                         f"{gold_duty_percent():g}", fmt_inr(gold["world_10g"])))

    for row in rows:
        keys = {"^NSEI": ("nifty", "stock", "stocks", "market"), "^BSESN": ("sensex", "stock", "stocks", "market"),
                "SI=F": ("silver",), "BTC-USD": ("bitcoin",), "GC=F": ()}.get(row["symbol"], ())
        if keys and wants(*keys):
            parts.append("%s is %s%s." % (row["name"], fmt_number(row["price"], 0),
                                          change_words(row["change"])))

    if not parts and gold:
        parts.append("In India, 24 carat gold is about %s rupees per 10 grams%s." % (fmt_inr(gold["inr_10g"]), change_words(gold["change"])))

    return " ".join(parts[:3]) or "I could not find that price."


def voice_cricket_text():
    live_fresh("cricket", 45)

    with live_lock:
        matches = list(cricket_data["matches"])
        error = cricket_data["error"]

    if not matches:
        return "I could not get cricket scores right now." if error else "There are no cricket matches right now."

    match = matches[0]
    teams = ", ".join(
        f"{team['name']} {_spoken_score(team['score'])}".strip() for team in match["teams"] if team["score"] or team["name"]
    )
    kind = {"LIVE": "Live", "SOON": "Coming up", "DONE": "Result"}[match["label"]]
    return f"{kind}: {teams}. {match['status']}".strip()


def voice_f1_text():
    live_fresh("f1", 600)

    with live_lock:
        race = f1_data["race"]
        last = f1_data["last"]

    if not race or not race["start"]:
        return "I could not find the next Formula 1 race."

    when = race["start"]
    words = f1_countdown(when)
    words = re.sub(r"(\d+)d", r"\1 days", words)
    words = re.sub(r"(\d+)h", r"\1 hours", words)
    words = re.sub(r"(\d+)m\b", r"\1 minutes", words)
    day = when.strftime("%A %d %B at %I:%M %p").replace(" 0", " ")
    reply = f"The next race is the {race['name']} in {race['place'] or 'the next round'}, on {day}"
    reply += "." if words in ("finished", "RACE ON NOW") else f", {words}."

    if words == "RACE ON NOW":
        reply = f"The {race['name']} is on right now."

    return reply + (" Last time, " + last + "." if last else "")


def voice_f1_table_text(text):
    live_fresh("f1", 600)

    with live_lock:
        standings = list(f1_data["standings"])
        results = list(f1_data["results"])
        name = f1_data["results_name"]
        race = f1_data["race"]

    live_now = bool(race and race["start"] and f1_countdown(race["start"]) == "RACE ON NOW")
    note = ("The race is on right now, but live positions are not free, so here is what I have. "
            if live_now else "")

    if any(word in text for word in ("won", "winner", "last race", "result", "results", "podium")):
        if not results:
            return note + "I could not find the last race result."
        podium = ", ".join(f"{item['pos']}, {item['name']}" for item in results[:3])
        return f"{note}In the {name}, the top three were: {podium}."

    if not standings:
        return note + "I could not get the championship table."

    top = standings[:3]
    reply = f"{top[0]['name']} leads the championship with {top[0]['points']} points"
    others = [f"{item['name']} with {item['points']}" for item in top[1:]]

    if others:
        reply += ", then " + " and ".join(others)

    return note + reply + "."


def voice_social_text(text):
    live_fresh("social", 120)

    with live_lock:
        youtube = dict(social_data["youtube"])
        instagram = dict(social_data["instagram"])

    parts = []
    want_ig = "instagram" in text or "follower" in text
    want_yt = "youtube" in text or "subscriber" in text or not want_ig

    if want_yt and youtube["count"] is not None:
        parts.append(f"Your YouTube channel has {fmt_number(youtube['count'], 0)} subscribers.")
    elif want_yt:
        parts.append("I could not read your YouTube subscribers. " + youtube["error"])

    if want_ig and instagram["count"] is not None:
        parts.append(f"Instagram has {fmt_number(instagram['count'], 0)} followers.")
    elif want_ig:
        parts.append("I could not read your Instagram followers.")

    return " ".join(parts)


# ---------------------------------------------------------
# Drawing
# ---------------------------------------------------------

def draw_live_icon(page, x, y, color, hole):
    if page == P_STOCKS:
        for offset, height in ((-8, 6), (-2, 11), (4, 16)):
            card((x + offset - 2, y + 9 - height, 5, height), color, 1)
        pygame.draw.line(screen, color, (x - 10, y + 10), (x + 10, y + 10), 2)

    elif page == P_SPORTS:
        pygame.draw.circle(screen, color, (x, y), 10, 2)
        pygame.draw.line(screen, color, (x - 7, y - 7), (x + 7, y + 7), 2)
        pygame.draw.line(screen, color, (x - 3, y - 9), (x + 9, y + 3), 1)

    elif page == P_SOCIAL:
        dot(x - 4, y - 3, 5, color)
        dot(x + 4, y - 3, 5, color)
        pygame.draw.polygon(screen, color, [(x - 9, y), (x + 9, y), (x, y + 10)])


def _updated_chip(stamp, error):
    if error and not stamp:
        return "offline"
    return "updated " + clock_text(stamp) if stamp else "loading"


def draw_stocks_page():
    with live_lock:
        gold = stocks_data["gold"]
        rows = list(stocks_data["rows"])
        stamp = stocks_data["updated"]
        error = stocks_data["error"]

    draw_header("Stocks", _updated_chip(stamp, error), YELLOW, YELLOW_SOFT)

    card((16, 42, 448, 66), YELLOW_SOFT, 22)
    draw_text("GOLD 24K  PER 10 G  INDIA ESTIMATE", 32, 47, YELLOW, font_label)

    if gold:
        draw_text("Rs " + fmt_inr(gold["inr_10g"]), 32, 62, TEXT, font_huge)
        right_text("22K  Rs " + fmt_inr(gold["k22_10g"]), 448, 48, TEXT, font_medium_bold)
        right_text("World  Rs " + fmt_inr(gold["world_10g"]) + "  $" + fmt_number(gold["usd_oz"], 0), 448, 66, MUTED, font_small)

        if gold["change"] is not None:
            colour = LIVE_GREEN if gold["change"] >= 0 else LIVE_RED
            right_text(fmt_percent(gold["change"]) + " today", 448, 82, colour, font_small)

        right_text("incl. duty + 3% GST", 448, 94, MUTED, font_small)
    else:
        draw_text(fit_text(error or "Loading prices...", font_medium, 400), 32, 74, MUTED, font_medium)

    for index, row in enumerate(rows[:8]):
        x = 16 + (index % 2) * 228
        y = 116 + (index // 2) * 36

        card((x, y, 220, 32), CARD, 16)
        draw_text(fit_text(row["name"], font_medium_bold, 92), x + 12, y + 8, TEXT, font_medium_bold)
        right_text(fmt_number(row["price"]), x + 154, y + 9, TEXT, font_medium)

        if row["change"] is not None:
            colour = LIVE_GREEN if row["change"] >= 0 else LIVE_RED
            right_text(fmt_percent(row["change"]), x + 210, y + 10, colour, font_label)

    if error and rows:
        draw_text(fit_text("Could not refresh: " + error, font_small, 440), 18, 256, MUTED, font_small)


def draw_sports_page():
    for index, rect in enumerate(SPORTS_TAB_RECTS):
        button(rect, ("Cricket", "F1 Next", "F1 Table")[index], MINT, MINT_SOFT, font_medium_bold,
               active=index == sports_view)

    if sports_view == 0:
        draw_cricket()
    elif sports_view == 1:
        draw_f1()
    else:
        draw_f1_table()


def draw_cricket():
    with live_lock:
        matches = list(cricket_data["matches"])
        stamp = cricket_data["updated"]
        error = cricket_data["error"]

    chip = _updated_chip(stamp, error)
    width = render_text(chip, font_label, TEXT).get_width() + 24
    card((464 - width, 12, width, 24), MINT_SOFT, 12)
    centered_text(chip, 464 - width / 2, 24, MINT, font_label)

    if not matches:
        card((16, 46, 448, 120), CARD, 26)
        message = error or ("Loading scores..." if not stamp else "No cricket matches right now")
        centered_text(fit_text(message, font_medium_bold, 410), 240, 100, TEXT, font_medium_bold)
        centered_text("Tap to refresh", 240, 128, MUTED, font_small)
        return

    for index, match in enumerate(matches):
        y = 46 + index * 70
        live = match["label"] == "LIVE"

        card((16, y, 448, 64), CARD, 20)
        draw_text(fit_text(match["title"], font_label, 330), 30, y + 6, MUTED, font_label)

        chip_color = LIVE_RED if live else MINT
        label = {"LIVE": "LIVE", "SOON": "UPCOMING", "DONE": "RESULT"}[match["label"]]
        chip_width = render_text(label, font_label, TEXT).get_width() + 18
        card((450 - chip_width, y + 6, chip_width, 18), chip_color if live else MINT_SOFT, 9)
        centered_text(label, 450 - chip_width / 2, y + 15, CARD if live else MINT, font_label)

        for row, team in enumerate(match["teams"]):
            line = f"{team['name']}  {team['score']}".strip()
            draw_text(fit_text(line, font_medium_bold, 220), 30, y + 24 + row * 18, TEXT, font_medium_bold)
            if row == 0 and team["info"]:
                draw_text(fit_text(team["info"], font_small, 150), 262, y + 26, MUTED, font_small)

        draw_text(fit_text(match["status"], font_small, 200), 262, y + 46, MINT, font_small)


def draw_f1():
    with live_lock:
        race = f1_data["race"]
        sessions = list(f1_data["sessions"])
        last = f1_data["last"]
        stamp = f1_data["updated"]
        error = f1_data["error"]

    chip = _updated_chip(stamp, error)
    width = render_text(chip, font_label, TEXT).get_width() + 24
    card((464 - width, 12, width, 24), MINT_SOFT, 12)
    centered_text(chip, 464 - width / 2, 24, MINT, font_label)

    if not race:
        card((16, 46, 448, 120), CARD, 26)
        centered_text(fit_text(error or "Loading the F1 calendar...", font_medium_bold, 410),
                      240, 100, TEXT, font_medium_bold)
        centered_text("Tap to refresh", 240, 128, MUTED, font_small)
        return

    card((16, 46, 222, 212), CARD, 24)
    draw_text("NEXT RACE  ROUND " + race["round"], 30, 54, MINT, font_label)
    name_font = font_large if render_text(race["name"], font_large, TEXT).get_width() <= 196 else font_medium_bold
    draw_text(fit_text(race["name"], name_font, 196), 30, 74, TEXT, name_font)
    draw_text(fit_text(race["circuit"], font_small, 196), 30, 96, MUTED, font_small)
    draw_text(fit_text(race["place"], font_small, 196), 30, 110, MUTED, font_small)

    if race["start"]:
        words = f1_countdown(race["start"])
        live = words == "RACE ON NOW"
        draw_text(race["start"].strftime("%a %d %b  %I:%M %p"), 30, 134, TEXT, font_medium_bold)
        draw_text(words if not live else "LIVE", 30, 156, LIVE_RED if live else MINT, font_value)

    if last:
        draw_text(fit_text(last, font_small, 196), 30, 232, MUTED, font_small)

    card((246, 46, 218, 212), MINT_SOFT, 24)
    draw_text("SESSIONS (YOUR TIME)", 260, 54, MINT, font_label)

    now = datetime.now(timezone.utc).astimezone()

    for row, session in enumerate(sessions[:6]):
        y = 76 + row * 29
        done = session["time"] < now - timedelta(hours=2)
        colour = MUTED if done else TEXT
        draw_text(session["label"], 260, y, colour, font_medium_bold)
        draw_text(session["time"].strftime("%a %d %b  %I:%M %p"), 260, y + 14, MUTED, font_small)


def draw_f1_table():
    with live_lock:
        standings = list(f1_data["standings"])
        results = list(f1_data["results"])
        name = f1_data["results_name"]
        stamp = f1_data["updated"]
        error = f1_data["error"]

    chip = _updated_chip(stamp, error)
    width = render_text(chip, font_label, TEXT).get_width() + 18
    card((464 - width, 12, width, 24), MINT_SOFT, 12)
    centered_text(chip, 464 - width / 2, 24, MINT, font_label)

    if not standings and not results:
        card((16, 46, 448, 120), CARD, 26)
        centered_text(fit_text(error or "Loading the tables...", font_medium_bold, 410),
                      240, 100, TEXT, font_medium_bold)
        centered_text("Tap to refresh", 240, 128, MUTED, font_small)
        return

    def column(x, title, rows, last_key):
        card((x, 46, 222, 212), CARD, 24)
        draw_text(fit_text(title, font_label, 198), x + 14, 54, MINT, font_label)

        for row, item in enumerate(rows[:8]):
            y = 72 + row * 23
            lead = row == 0
            if lead:
                card((x + 8, y - 2, 206, 22), MINT_SOFT, 11)

            draw_text(item["pos"], x + 14, y + 1, MINT if lead else MUTED, font_medium_bold)
            draw_text(item["code"], x + 38, y + 1, TEXT, font_medium_bold)
            right_text(fit_text(item[last_key], font_small, 100), x + 210, y + 3, TEXT if lead else MUTED, font_small)

    column(16, "CHAMPIONSHIP (POINTS)", [dict(i, points=i["points"] + " pts") for i in standings], "points")
    column(242, (name or "LAST RACE").upper()[:26], results, "time")


def _draw_counter_tile(x, name, label, colour, data, configured_hint):
    card((x, 44, 222, 214), CARD, 26)

    if name == "youtube":
        card((x + 20, 60, 46, 32), colour, 10)
        pygame.draw.polygon(screen, CARD, [(x + 36, 68), (x + 36, 84), (x + 50, 76)])
    else:
        pygame.draw.rect(screen, colour, (x + 22, 58, 36, 36), 4, border_radius=11)
        pygame.draw.circle(screen, colour, (x + 40, 76), 8, 3)
        dot(x + 52, 66, 2, colour)

    draw_text(label, x + 76, 66, colour, font_label)
    draw_text(fit_text(data["name"] or ("YouTube" if name == "youtube" else "Instagram"),
                       font_medium_bold, 130), x + 76, 80, TEXT, font_medium_bold)

    if data["count"] is None:
        draw_text(fit_text(data["error"] or "Loading...", font_small, 190), x + 18, 130, MUTED, font_small)
        draw_text(fit_text(configured_hint, font_small, 190), x + 18, 150, MUTED, font_small)
        return

    text = f"{data['count']:,}"
    font = font_huge if len(text) <= 8 else font_value
    centered_text(text, x + 111, 142, TEXT, font)

    gain = data["count"] - (data["base"] if data["base"] is not None else data["count"])
    colour_gain = LIVE_GREEN if gain >= 0 else LIVE_RED
    centered_text(("+" if gain >= 0 else "") + f"{gain:,} since DeskOS started", x + 111, 180, colour_gain, font_small)
    centered_text("updated " + clock_text(data["updated"]), x + 111, 200, MUTED, font_small)


def draw_social_page():
    with live_lock:
        youtube = dict(social_data["youtube"])
        instagram = dict(social_data["instagram"])

    draw_header("Social", "refreshes every 5 min", LAVENDER, LAVENDER_SOFT)

    # header is 11-35; tiles start at 44
    _draw_counter_tile(16, "youtube", "SUBSCRIBERS", YOUTUBE_RED, youtube,
                       "App > Social counter")
    _draw_counter_tile(242, "instagram", "FOLLOWERS", INSTAGRAM_PINK, instagram,
                       "App > Social counter")


def handle_live_touch(x, y):
    global sports_view

    if current_page == P_STOCKS:
        live_force.add("stocks")
        show_toast("Refreshing prices...")

    elif current_page == P_SPORTS:
        for index, rect in enumerate(SPORTS_TAB_RECTS):
            if hit(rect, x, y):
                sports_view = index
                app_settings["sports_view"] = index
                return

        live_force.add("f1" if sports_view >= 1 else "cricket")
        show_toast("Refreshing...")

    elif current_page == P_SOCIAL:
        live_force.add("social")
        show_toast("Refreshing counts...")


def live_restore():
    global sports_view
    try:
        sports_view = int(app_settings.get("sports_view", 0)) % 3
    except (TypeError, ValueError):
        sports_view = 0


# =========================================================
# CLEAN SHUTDOWN
# =========================================================

def cleanup():
    global running
    global cleaning_up
    global touch_device

    if cleaning_up:
        return

    cleaning_up = True
    running = False

    print("\nDeskOS shutting down...")

    try:
        voice_shutdown()
    except Exception:
        pass

    try:
        stop_camera()
    except Exception as error:
        print("Camera stop error:", error)

    try:
        park_servos()
        close_servos()
    except Exception as error:
        print("Servo stop error:", error)

    if touch_device is not None:
        try:
            touch_device.ungrab()
        except Exception:
            pass

        try:
            touch_device.close()
        except Exception:
            pass

        touch_device = None

    try:
        if pygame.display.get_init():
            display_surface = pygame.display.get_surface()

            if display_surface is not None:
                display_surface.fill((0, 0, 0))
                pygame.display.flip()
                pygame.time.delay(150)

    except Exception as error:
        print("Display clear error:", error)

    try:
        pygame.event.clear()
    except Exception:
        pass

    try:
        pygame.display.quit()
    except Exception:
        pass

    try:
        pygame.quit()
    except Exception:
        pass

    print("DeskOS stopped.")


# =========================================================
# MAIN
# =========================================================

def hide_cursor():
    try:
        pygame.mouse.set_visible(False)

        # a fully transparent cursor, for desktops that ignore the line above
        pygame.mouse.set_cursor(
            (0, 0),
            pygame.Surface((8, 8), pygame.SRCALPHA)
        )

    except Exception as error:
        print("Cursor hide error:", error)


def main():
    global screen
    global clock
    global running
    global current_page
    global last_activity

    pygame.init()
    pygame.font.init()
    last_activity = time.time()

    global face_index
    global PAGE_ORDER

    load_theme()
    load_scribble()
    load_screensaver()
    load_app_settings()
    load_user_data()
    live_restore()
    face_index = int(app_settings["face"]) % FACE_COUNT
    PAGE_ORDER = sanitize_order(app_settings.get("order"))
    current_page = visible_order()[0]
    os.makedirs(PHOTO_DIR, exist_ok=True)

    screen = pygame.display.set_mode(
        (WIDTH, HEIGHT),
        pygame.FULLSCREEN
    )

    pygame.display.set_caption(EDITION_TITLE + " V12")
    hide_cursor()

    clock = pygame.time.Clock()

    init_fonts()

    print("================================")
    print("         " + EDITION_TITLE.upper() + " V12")
    print("================================")
    print("Theme:", theme_mode)
    print("Pages:", len(PAGES), "| first page:", PAGE_NAMES[current_page])
    print("Games: Rock Paper Scissors, Dodge Bullet, Tic Tac Toe")
    print("Touch device: found automatically by name (fallback", TOUCH_DEVICE + ")")
    print("Music receiver:", PHONE_PORT)
    print("Phone controls:", PHONE_COMMAND_PORT)
    print("Lyrics provider: LRCLIB")
    print("Raspberry Pi system monitoring")
    print("Screensaver: up to", SCREENSAVER_LIMIT, "pictures or GIFs")
    print("Watch faces:", FACE_COUNT)
    print("Camera libraries: OpenCV", "yes" if cv2 else "NO",
          "| Picamera2", "yes" if Picamera2 else "NO",
          "| servos", "yes" if AngularServo else "NO")
    print("Voice: say Hello Emo or tap the mic on the Emo page (switch it on in the app)")
    print("Pastel UI enabled")
    print("Original touch calibration preserved")
    print("================================")

    initialize_servos()
    gallery_refresh()
    wifi_start()
    on_page_change()

    workers = [
        update_weather,
        voice_worker,
        live_worker,
        update_pi_stats,
        refresh_local_music,
        lyrics_worker,
        start_music_server,
        touch_worker,
        camera_loop,
        detection_loop,
        gesture_loop,
        servo_loop,
        load_detectors
    ]

    for worker in workers:
        threading.Thread(
            target=worker,
            daemon=True
        ).start()

    if app_settings["camera_on"]:
        run_camera_job(start_camera)

    try:
        while running:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False

                elif event.type == pygame.KEYDOWN:
                    last_activity = time.time()

                    if saver_active and event.key != pygame.K_ESCAPE:
                        stop_screensaver()
                        continue

                    if event.key == pygame.K_ESCAPE:
                        running = False

                    elif event.key == pygame.K_RIGHT:
                        step_page(1)

                    elif event.key == pygame.K_LEFT:
                        step_page(-1)

                    elif event.key == pygame.K_f and current_page == P_HOME:
                        change_face(1)

                    elif event.key == pygame.K_t:
                        toggle_theme()

            if not running:
                break

            process_touch()
            process_ui_requests()
            joystick_update(time.monotonic())
            process_events()

            if update_screensaver():
                close_power_menu()
                draw_screensaver()
            else:
                draw_page()

            if app_settings.get("rotation") == 180:
                screen.blit(pygame.transform.flip(screen, True, True), (0, 0))

            pygame.display.flip()
            clock.tick(FPS)

    except KeyboardInterrupt:
        print("\nCtrl+C received.")

    finally:
        cleanup()


if __name__ == "__main__":
    if "--voice-test" in sys.argv:
        voice_selftest()
    elif "--voice-hear" in sys.argv:
        voice_selftest(hear_only=True)
    else:
        main()
