"""Current PySide6 interface for Parallel.

Provides the Dashboard, inventory and snip review, reward overlays, settings,
market-token dialogs, OCR health/install controls and voluntary support UI.
main.py supplies application workflows and market callbacks.
"""

from __future__ import annotations

import sys
import ctypes
from ctypes import wintypes
from html import escape as html_escape
from collections import deque
import queue
import json
import os
import threading
import time
import tempfile
import shutil
import subprocess
import weakref
import cv2
import numpy as np
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QEvent, QEventLoop, QObject, QPoint, QPointF, QRect, QRectF, QSize, QStringListModel, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QDesktopServices,
    QFont,
    QGuiApplication,
    QIcon,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QBoxLayout,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QCompleter,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFontComboBox,
    QFrame,
    QGridLayout,
    QGraphicsDropShadowEffect,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSlider,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionButton,
    QStyleOptionViewItem,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

import config
import name_prompt
import tutorial
from account_store import AccountStore, StoredListing, split_listing_key
from themes import ACCENTS, DEFAULT_ACCENT, DEFAULT_THEME, THEMES, accent_swatch, build_palette, is_light
from arcane_catalog import ArcaneCatalog, ArcaneStock, stock_key
from pillar3_api import ranked_key
from set_catalog import MasteryList, SetCatalog, SetStatus, fetch_set, known_set_names
from alert_sound import generated_styles, play_alert
from inventory_scanner import InventoryItem
from settings_validation import MAX_SETTINGS_BYTES, sanitize_settings
from progress_overlay import OVERLAY_SPECS, StepOverlay, clean_corner

# Set by the running UI so a saved Settings window can restyle the progress pills.
_overlay_refresh_hook = None
from name_aliases import normalize_alias_text, sanitize_name_aliases
from pillar2_ocr import MatchedItem, is_ocr_backend_available, validate_ocr_backend
from pillar3_api import ExistingListing, PriceInfo


C_BG = "#12161D"
C_BG2 = "#1C2029"
C_BG3 = "#272D38"
C_HEADER = "#10141A"
C_GOLD = "#C8A96E"
C_GOLD2 = "#E8C97E"
C_TEXT = "#E4E7EE"
C_MUTED = "#929AAB"
C_GREEN = "#38A94D"
C_RED = "#C83A32"
C_BLUE = "#2587C7"

_THEMED_BUTTONS: weakref.WeakSet[QPushButton] = weakref.WeakSet()
_UI_ICONS: dict[tuple[str, str], QIcon] = {}


def _ui_icon(name: str, color: str) -> QIcon:
    """Draw small native icons without additional assets or Qt modules."""
    key = (name, color)
    if key in _UI_ICONS:
        return _UI_ICONS[key]
    pixmap = QPixmap(96, 96)
    pixmap.setDevicePixelRatio(4)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(QPen(QColor(color), 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    painter.setBrush(Qt.NoBrush)

    def lines(points, close=False):
        path = QPainterPath(QPointF(*points[0]))
        for point in points[1:]:
            path.lineTo(QPointF(*point))
        if close:
            path.closeSubpath()
        painter.drawPath(path)

    if name == "brand":
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(color))
        # Parallel mark: two parallel slanted bars (the second one dimmer).
        lines([(3, 22), (8, 22), (14, 2), (9, 2)], True)
        soft = QColor(color)
        soft.setAlpha(120)
        painter.setBrush(soft)
        lines([(11, 22), (16, 22), (22, 2), (17, 2)], True)
    elif name == "help":
        painter.drawEllipse(QRectF(3, 3, 18, 18))
        font = QFont("Segoe UI")
        font.setPixelSize(17)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(QRectF(3, 1, 18, 21), Qt.AlignCenter, "?")
    elif name == "chat":
        lines([(5, 4), (19, 4), (21, 6), (21, 15), (19, 17), (10, 17),
               (5, 21), (5, 17), (3, 15), (3, 6)], True)
    elif name == "key":
        painter.drawEllipse(QRectF(3, 3, 8, 8))
        lines([(10, 10), (20, 20), (22, 18), (19, 15), (17, 17)])
    elif name == "refresh":
        painter.drawArc(QRectF(4, 4, 16, 16), 30 * 16, 145 * 16)
        painter.drawArc(QRectF(4, 4, 16, 16), 210 * 16, 145 * 16)
        lines([(19, 3), (20, 8), (15, 8)])
        lines([(5, 21), (4, 16), (9, 16)])
    elif name == "settings":
        painter.drawEllipse(QRectF(6, 6, 12, 12))
        painter.drawEllipse(QRectF(9, 9, 6, 6))
        for start, end in (((12, 2), (12, 6)), ((12, 18), (12, 22)),
                           ((2, 12), (6, 12)), ((18, 12), (22, 12)),
                           ((5, 5), (7, 7)), ((17, 17), (19, 19)),
                           ((5, 19), (7, 17)), ((17, 7), (19, 5))):
            lines([start, end])
    elif name == "heart":
        path = QPainterPath(QPointF(12, 21))
        path.cubicTo(10, 18, 2, 13, 2, 7)
        path.cubicTo(2, 1, 10, 1, 12, 7)
        path.cubicTo(14, 1, 22, 1, 22, 7)
        path.cubicTo(22, 13, 14, 18, 12, 21)
        painter.drawPath(path)
    elif name == "gift":
        painter.drawRect(QRectF(4, 10, 16, 11))
        painter.drawRect(QRectF(3, 7, 18, 4))
        lines([(12, 7), (12, 21)])
        painter.drawEllipse(QRectF(6, 2, 6, 5))
        painter.drawEllipse(QRectF(12, 2, 6, 5))
    elif name == "inventory":
        lines([(12, 2), (21, 7), (21, 17), (12, 22), (3, 17), (3, 7)], True)
        lines([(3, 7), (12, 12), (21, 7)])
        lines([(12, 12), (12, 22)])
    elif name == "delete":
        lines([(4, 6), (20, 6)])
        lines([(6, 6), (7, 21), (17, 21), (18, 6)])
        lines([(9, 6), (9, 3), (15, 3), (15, 6)])
        lines([(10, 10), (10, 17)])
        lines([(14, 10), (14, 17)])
    elif name == "check":
        lines([(4, 12), (9, 17), (20, 6)])
    elif name == "clock":
        painter.drawEllipse(QRectF(3, 3, 18, 18))
        lines([(12, 6), (12, 12), (17, 15)])
    elif name == "search":
        painter.drawEllipse(QRectF(3, 3, 13, 13))
        lines([(15, 15), (21, 21)])
    elif name == "minimize":
        lines([(5, 12), (19, 12)])
    elif name == "maximize":
        painter.drawRect(QRectF(5, 5, 14, 14))
    elif name == "restore":
        lines([(9, 5), (19, 5), (19, 15), (16, 15)])
        painter.drawRect(QRectF(5, 9, 10, 10))
    elif name == "close":
        lines([(6, 6), (18, 18)])
        lines([(18, 6), (6, 18)])
    elif name == "sets":
        for x, y in ((4, 4), (13, 4), (4, 13), (13, 13)):
            painter.drawRect(QRectF(x, y, 7, 7))
    elif name == "mastery":
        import math
        star = []
        for i in range(10):
            radius = 10 if i % 2 == 0 else 4.4
            angle = math.radians(-90 + 36 * i)
            star.append((12 + radius * math.cos(angle), 12.5 + radius * math.sin(angle)))
        lines(star, True)
    elif name == "arcane":
        lines([(12, 2), (21, 12), (12, 22), (3, 12)], True)
        lines([(12, 8), (16, 12), (12, 16), (8, 12)], True)
    elif name == "trade":
        lines([(4, 8), (20, 8), (16, 4)])
        lines([(20, 16), (4, 16), (8, 20)])
    elif name == "live":
        painter.drawEllipse(QRectF(10, 10, 4, 4))
        painter.drawArc(QRectF(6, 6, 12, 12), 135 * 16, 90 * 16)
        painter.drawArc(QRectF(6, 6, 12, 12), -45 * 16, 90 * 16)
        painter.drawArc(QRectF(2, 2, 20, 20), 135 * 16, 90 * 16)
        painter.drawArc(QRectF(2, 2, 20, 20), -45 * 16, 90 * 16)
    elif name == "daily":
        painter.drawEllipse(QRectF(8, 8, 8, 8))
        for start, end in (((12, 2), (12, 5)), ((12, 19), (12, 22)), ((2, 12), (5, 12)), ((19, 12), (22, 12)),
                           ((5, 5), (7, 7)), ((17, 17), (19, 19)), ((5, 19), (7, 17)), ((17, 7), (19, 5))):
            lines([start, end])
    elif name == "weekly":
        painter.drawRect(QRectF(3, 5, 18, 16))
        lines([(3, 10), (21, 10)])
        lines([(8, 2), (8, 7)])
        lines([(16, 2), (16, 7)])
        lines([(8, 15), (11, 18), (16, 13)])
    elif name == "circuit":
        painter.drawArc(QRectF(4, 4, 16, 16), 60 * 16, 300 * 16)
        lines([(13, 3), (17, 5), (14, 8)])
        painter.drawEllipse(QRectF(10, 10, 4, 4))
    elif name == "archimedea":
        lines([(6, 3), (18, 3), (18, 7), (13, 12), (18, 17), (18, 21), (6, 21), (6, 17), (11, 12), (6, 7)], True)
    elif name == "arbitration":
        painter.drawEllipse(QRectF(3, 3, 18, 18))
        painter.drawEllipse(QRectF(8, 8, 8, 8))
        lines([(12, 1), (12, 5)])
        lines([(12, 19), (12, 23)])
    elif name == "news":
        painter.drawRect(QRectF(4, 3, 16, 18))
        lines([(8, 8), (16, 8)])
        lines([(8, 12), (16, 12)])
        lines([(8, 16), (13, 16)])
    painter.end()
    icon = QIcon(pixmap)
    _UI_ICONS[key] = icon
    return icon


class _StyledCheckBox(QCheckBox):
    """Keep Qt checkbox behavior and accessibility; paint the theme indicator."""

    def paintEvent(self, event):
        super().paintEvent(event)
        option = QStyleOptionButton()
        self.initStyleOption(option)
        rect = self.style().subElementRect(QStyle.SE_CheckBoxIndicator, option, self)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(rect, QColor(C_BG))
        checked = self.checkState() != Qt.Unchecked
        painter.setOpacity(1.0 if self.isEnabled() else 0.45)
        painter.setPen(QPen(QColor(C_GOLD if checked else C_MUTED), 1))
        painter.setBrush(QColor(C_GOLD if checked else C_BG2))
        box = QRectF(rect).adjusted(1, 1, -1, -1)
        painter.drawRoundedRect(box, 2, 2)
        if checked:
            painter.setPen(QPen(QColor(C_HEADER), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            if self.checkState() == Qt.PartiallyChecked:
                painter.drawLine(box.topLeft() + QPointF(3, box.height() / 2),
                                 box.topRight() + QPointF(-3, box.height() / 2))
            else:
                path = QPainterPath(box.topLeft() + QPointF(box.width() * .2, box.height() * .5))
                path.lineTo(box.topLeft() + QPointF(box.width() * .43, box.height() * .73))
                path.lineTo(box.topLeft() + QPointF(box.width() * .8, box.height() * .27))
                painter.drawPath(path)


def _theme_role_for_color(value: str) -> str | None:
    normalized = str(value).strip().lower()
    for role, current in {
        "Background": C_BG,
        "Panel": C_BG2,
        "Control": C_BG3,
        "Header": C_HEADER,
        "Accent": C_GOLD,
        "Accent hover": C_GOLD2,
        "Text": C_TEXT,
        "Muted text": C_MUTED,
        "Success": C_GREEN,
        "Danger": C_RED,
        "Info": C_BLUE,
    }.items():
        if normalized == str(current).strip().lower():
            return role
    return None


def _active_theme_palette() -> dict[str, str]:
    return {
        "Background": C_BG,
        "Panel": C_BG2,
        "Control": C_BG3,
        "Header": C_HEADER,
        "Accent": C_GOLD,
        "Accent hover": C_GOLD2,
        "Text": C_TEXT,
        "Muted text": C_MUTED,
        "Success": C_GREEN,
        "Danger": C_RED,
        "Info": C_BLUE,
    }

DEFAULT_UI_COLORS = build_palette(DEFAULT_THEME, DEFAULT_ACCENT)


def _load_color_settings():
    global C_BG, C_BG2, C_BG3, C_HEADER, C_GOLD, C_GOLD2, C_TEXT, C_MUTED, C_GREEN, C_RED, C_BLUE
    colors = dict(DEFAULT_UI_COLORS)
    colors.update(getattr(config, "UI_COLORS", {}) or {})
    C_BG = colors["Background"]
    C_BG2 = colors["Panel"]
    C_BG3 = colors["Control"]
    C_HEADER = colors["Header"]
    C_GOLD = colors["Accent"]
    C_GOLD2 = colors["Accent hover"]
    C_TEXT = colors["Text"]
    C_MUTED = colors["Muted text"]
    C_GREEN = colors["Success"]
    C_RED = colors["Danger"]
    C_BLUE = colors["Info"]


_load_color_settings()


PARALLEL_VISUALS = {
    # Both options use Parallel's own mark; the original character artwork is no longer shipped.
    "robot": ("Parallel mark", "Parallel.png"),
    "maid": ("Parallel mark", "Parallel.png"),
}


def _parallel_visual_asset() -> str:
    key = str(getattr(config, "PARALLEL_VISUAL_CHARACTER", "robot")).strip().lower()
    return PARALLEL_VISUALS.get(key, PARALLEL_VISUALS["robot"])[1]


def _app_icon() -> QIcon:
    for filename in ("Parallel.ico", "Parallel.png"):
        path = config.resource_path(filename)
        try:
            if path.exists() and path.stat().st_size > 0:
                icon = QIcon(str(path))
                if not icon.isNull():
                    return icon
        except OSError:
            continue
    return QIcon()


class UserDecision:
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"
    TIMEOUT = "timeout"


class _Invoker(QObject):
    call = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.call.connect(self._execute, Qt.ConnectionType.QueuedConnection)

    def _execute(self, fn):
        try:
            fn()
        except Exception:
            import traceback
            traceback.print_exc()


class LogStream(QObject):
    text_written = Signal(str)

    def __init__(self, target, max_chunks: int = 4000):
        super().__init__()
        self.target = target
        self.buffer = deque(maxlen=max_chunks)
        self.file = None

    def open_file(self, path, max_bytes: int = 3_000_000):
        """Also keep the log on disk (one earlier session is kept beside it)."""
        try:
            path = Path(path)
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists() and path.stat().st_size > max_bytes:
                path.replace(path.with_name(path.stem + ".previous" + path.suffix))
            self.file = open(path, "a", encoding="utf-8", errors="replace", buffering=1)
            stamp = time.strftime("%Y-%m-%d %H:%M:%S")
            self.file.write(f"\n===== Parallel {config.APP_VERSION} started {stamp} =====\n")
        except Exception:
            self.file = None

    def write(self, text: str):
        if self.target is not None:
            try:
                self.target.write(text)
            except Exception:
                pass
        if self.file is not None and text:
            try:
                self.file.write(text)
            except Exception:
                self.file = None
        if not text:
            return
        self.buffer.append(text)
        self.text_written.emit(text)

    def flush(self):
        if self.target is not None:
            try:
                self.target.flush()
            except Exception:
                pass

    def current_text(self) -> str:
        return "".join(self.buffer)

    def clear(self):
        self.buffer.clear()


_LOG_STREAM: LogStream | None = None


def _install_log_capture() -> LogStream:
    global _LOG_STREAM
    if isinstance(sys.stdout, LogStream):
        _LOG_STREAM = sys.stdout
        return _LOG_STREAM
    if _LOG_STREAM is None:
        _LOG_STREAM = LogStream(sys.stdout)
        if os.environ.get("PARALLEL_NO_LOG_FILE") != "1" and "unittest.main" not in sys.modules:
            _LOG_STREAM.open_file(config.USER_DATA_DIR / "parallel.log")
    sys.stdout = _LOG_STREAM
    sys.stderr = _LOG_STREAM
    return _LOG_STREAM


def _button(text: str, color: str | None = None, text_color: str | None = None) -> QPushButton:
    color = C_BG3 if color is None else color
    text_color = C_TEXT if text_color is None else text_color
    button = QPushButton(text)
    button.setCursor(Qt.PointingHandCursor)
    icon_name = {
        "Scanner Help": "help", "Trade Chat": "chat", "Recruitment Chat": "chat",
        "Login / Token": "key", "Refresh WFM profile": "refresh", "Settings": "settings",
        "Preset Help": "help", "Delete": "delete",
        "Delete selected": "delete", "Update selected": "check", "💬": "chat",
    }.get(text)
    if text.startswith("Review rewards ("):
        icon_name = "gift"
    if icon_name:
        button.setProperty("parallel_icon", icon_name)
        button.setIconSize(QSize(16, 16))
        if text == "💬":
            button.setText("")
            button.setAccessibleName("Show active buyers")
    button.setProperty("parallel_theme_background_role", _theme_role_for_color(color))
    button.setProperty("parallel_theme_text_role", _theme_role_for_color(text_color))
    button.setProperty("parallel_theme_background_fallback", str(color))
    button.setProperty("parallel_theme_text_fallback", str(text_color))
    button.setProperty("parallel_theme_managed", True)
    _THEMED_BUTTONS.add(button)
    _refresh_themed_button(button)
    return button


def _refresh_themed_button(button: QPushButton):
    if not button.property("parallel_theme_managed"):
        return
    palette = _active_theme_palette()
    background_role = button.property("parallel_theme_background_role")
    text_role = button.property("parallel_theme_text_role")
    background = palette.get(background_role, button.property("parallel_theme_background_fallback"))
    foreground = palette.get(text_role, button.property("parallel_theme_text_fallback"))
    top = QColor(background).lighter(110).name()
    border = C_BG3 if background_role in {"Background", "Panel", "Control", "Header"} else QColor(background).lighter(120).name()
    hover = QColor(background).lighter(128).name()
    padding = "0" if button.property("parallel_stepper") else "8px 10px"
    if button.property("parallel_compact"):
        padding = "3px 10px"
    icon_name = button.property("parallel_icon")
    if icon_name:
        icon = QIcon(_ui_icon(icon_name, foreground))
        # A disabled button swaps to the muted palette, so its icon must follow.
        icon.addPixmap(_ui_icon(icon_name, C_MUTED).pixmap(QSize(16, 16)), QIcon.Disabled)
        button.setIcon(icon)
    button.setStyleSheet(
        f"""
        QPushButton {{
            background: {background};
            color: {foreground};
            border: 1px solid {border};
            border-radius: 2px;
            padding: {padding};
            font-weight: 600;
        }}
        QPushButton:hover {{ background: {hover}; border-color: {C_GOLD}; }}
        QPushButton:pressed {{ background: {QColor(background).darker(115).name()}; }}
        QPushButton:focus {{ border-color: {C_GOLD}; }}
        QPushButton:disabled {{ color: {C_MUTED}; background: {C_BG2}; border-color: {C_BG3}; }}
        """
    )


def _refresh_themed_buttons():
    for button in tuple(_THEMED_BUTTONS):
        try:
            _refresh_themed_button(button)
        except RuntimeError:  # the Qt object was deleted but the Python wrapper is still alive
            _THEMED_BUTTONS.discard(button)


def _is_prime_item(display_name: str, url_name: str = "") -> bool:
    text = f" {display_name} {url_name} ".lower().replace("_", " ")
    return " prime " in text


def _save_ui_settings():
    data = {
        "alert_sound_enabled": bool(getattr(config, "ALERT_SOUND_ENABLED", True)),
        "alert_sound_style": str(getattr(config, "ALERT_SOUND_STYLE", "Random")),
        "alert_sound_volume": float(getattr(config, "ALERT_SOUND_VOLUME", 0.45)),
        "alert_sound_custom_path": str(getattr(config, "ALERT_SOUND_CUSTOM_PATH", "")),
        "wfm_ingame_name": str(getattr(config, "WFM_INGAME_NAME", "")),
        "ocr_name_aliases": sanitize_name_aliases(getattr(config, "OCR_NAME_ALIASES", {})),
        "min_listing_price": int(getattr(config, "MIN_LISTING_PRICE", 2)),
        "visual_notifications_enabled": bool(getattr(config, "VISUAL_NOTIFICATIONS_ENABLED", True)),
        "notification_corner": str(getattr(config, "NOTIFICATION_CORNER", "top_left")),
        "step_overlay_enabled": bool(getattr(config, "STEP_OVERLAY_ENABLED", True)),
        "step_overlay_corner": str(getattr(config, "STEP_OVERLAY_CORNER", "top_right")),
        "step_overlay_labels": bool(getattr(config, "STEP_OVERLAY_LABELS", True)),
        "step_overlay_hide_seconds": int(getattr(config, "STEP_OVERLAY_HIDE_SECONDS", 0)),
        "reward_owned_style": str(getattr(config, "REWARD_OWNED_STYLE", "cards")),
        "reward_rank_by": str(getattr(config, "REWARD_RANK_BY", "plat")),
        "parallel_notification_mascot": bool(getattr(config, "PARALLEL_NOTIFICATION_MASCOT", False)),
        "parallel_visual_character": str(getattr(config, "PARALLEL_VISUAL_CHARACTER", "robot")),
        "parallel_welcome_visual_frequency": str(getattr(config, "PARALLEL_WELCOME_VISUAL_FREQUENCY", "once_a_day")),
        "parallel_welcome_audio_enabled": bool(getattr(config, "PARALLEL_WELCOME_AUDIO_ENABLED", True)),
        "update_check_frequency": getattr(config, "UPDATE_CHECK_FREQUENCY", "daily"),
        "parallel_welcome_visual_last_shown": str(getattr(config, "PARALLEL_WELCOME_VISUAL_LAST_SHOWN", "")),
        "ui_font_family": str(getattr(config, "UI_FONT_FAMILY", "Segoe UI")),
        "ui_font_size": int(getattr(config, "UI_FONT_SIZE", 12)),
        "ui_table_text_alignment": str(getattr(config, "UI_TABLE_TEXT_ALIGNMENT", "left")),
        "ui_colors": dict(getattr(config, "UI_COLORS", {})),
        "ui_theme": str(getattr(config, "UI_THEME_NAME", DEFAULT_THEME)),
        "ui_accent": str(getattr(config, "UI_ACCENT_NAME", DEFAULT_ACCENT)),
        "trade_chat_messages": [
            str(message)
            for message in list(getattr(config, "TRADE_CHAT_MESSAGES", [""]) or [""])
        ],
        "recruitment_chat_messages": [
            str(message)
            for message in list(getattr(config, "RECRUITMENT_CHAT_MESSAGES", [""]) or [""])
        ],
        "ocr_engines": dict(getattr(config, "OCR_ENGINE_BY_CONTEXT", {})),
        "ocr_fallback_enabled": bool(getattr(config, "OCR_FALLBACK_ENABLED", False)),
        "ocr_fallback_engine": str(getattr(config, "OCR_FALLBACK_ENGINE", "rapidocr")),
        "ocr_fallback_min_score": int(getattr(config, "OCR_FALLBACK_MIN_SCORE", 85)),
        "ocr_settings_version": int(getattr(config, "OCR_SETTINGS_VERSION", 1)),
        "ducat_filter_enabled": bool(getattr(config, "DUCAT_FILTER_ENABLED", True)),
        "ducat_bulk_plat_values": {
            str(ducats): int(platinum)
            for ducats, platinum in dict(getattr(config, "DUCAT_BULK_PLAT_VALUES", {})).items()
        },
        "reward_price_check_enabled": bool(getattr(config, "REWARD_PRICE_CHECK_ENABLED", True)),
        "hotkeys": {
            "scan": str(getattr(config, "HOTKEY_SCAN", "ctrl+shift+s")),
            "inventory_scan": str(getattr(config, "HOTKEY_INVENTORY_SCAN", "ctrl+shift+i")),
            "inventory_bottom_scan": str(
                getattr(config, "HOTKEY_INVENTORY_BOTTOM_SCAN", "ctrl+shift+b")
            ),
            "arcane_scan": str(getattr(config, "HOTKEY_ARCANE_SCAN", "ctrl+shift+a")),
            "trade_monitor": str(getattr(config, "HOTKEY_TRADE_MONITOR", "ctrl+shift+t")),
            "account_ui": str(getattr(config, "HOTKEY_ACCOUNT_UI", "ctrl+shift+m")),
            "reward_scan": str(getattr(config, "HOTKEY_REWARD_SCAN", "ctrl+shift+r")),
            "ocr_warmup": str(getattr(config, "HOTKEY_OCR_WARMUP", "ctrl+shift+o")),
            "quit": str(getattr(config, "HOTKEY_QUIT", "ctrl+shift+q")),
        },
    }
    tmp_path: Path | None = None
    try:
        config.APP_SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=config.APP_SETTINGS_PATH.parent,
            prefix=f".{config.APP_SETTINGS_PATH.name}.",
            suffix=".tmp",
            delete=False,
        ) as f:
            tmp_path = Path(f.name)
            json.dump(data, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, config.APP_SETTINGS_PATH)
        config.OCR_SETTINGS_NEEDS_SAVE = False
    except Exception as e:
        print(f"[Settings] Could not save {config.APP_SETTINGS_PATH}: {e}")
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass


def _prepare_table(table: QTableWidget, widths: list[int], stretch_column: int | None = None):
    table.verticalHeader().setVisible(False)
    table.horizontalHeader().setSectionsMovable(False)
    header = table.horizontalHeader()
    font_size = int(getattr(config, "UI_FONT_SIZE", 12))
    scale = max(1.0, font_size / 12)
    header.setSectionResizeMode(QHeaderView.Fixed)
    if stretch_column is not None and 0 <= stretch_column < len(widths):
        header.setSectionResizeMode(stretch_column, QHeaderView.Stretch if font_size <= 16 else QHeaderView.Interactive)
    table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
    table.setSelectionBehavior(QTableWidget.SelectRows)
    table.setSelectionMode(QTableWidget.SingleSelection)
    table.verticalHeader().setDefaultSectionSize(max(38, int(getattr(config, "UI_FONT_SIZE", 12)) + 26))
    for i, width in enumerate(widths):
        table.setColumnWidth(i, round(width * scale))


def _table_text_alignment():
    value = str(getattr(config, "UI_TABLE_TEXT_ALIGNMENT", "left")).strip().lower()
    if value == "center":
        return Qt.AlignCenter
    if value == "right":
        return Qt.AlignRight | Qt.AlignVCenter
    return Qt.AlignLeft | Qt.AlignVCenter


def _table_item(text: object, mono: bool = False) -> QTableWidgetItem:
    item = QTableWidgetItem(str(text))
    item.setTextAlignment(_table_text_alignment())
    if mono:
        item.setFont(_mono_font(item.font()))
    return item


def _hotkey_choices() -> list[str]:
    keys = (
        [chr(code) for code in range(ord("a"), ord("z") + 1)]
        + [str(i) for i in range(10)]
        + [f"f{i}" for i in range(1, 13)]
        + ["space", "tab", "esc", "enter"]
    )
    modifiers = [
        "",
        "ctrl+",
        "shift+",
        "alt+",
        "ctrl+shift+",
        "ctrl+alt+",
        "shift+alt+",
        "ctrl+shift+alt+",
    ]
    return [f"{modifier}{key}" for modifier in modifiers for key in keys]


class NumberEditor(QWidget):
    valueChanged = Signal(int)
    userEdited = Signal(int)   # typed or stepped by the user, never set by the program

    def __init__(self, minimum: int, maximum: int, value: int):
        super().__init__()
        self.minimum = minimum
        self.maximum = maximum
        self.setObjectName("NumberEditor")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.minus = _button("-", C_BG3, C_TEXT)
        self.plus = _button("+", C_BG3, C_TEXT)
        self.edit = QLineEdit(str(value))
        self.applyAlignment()
        self.minus.setFixedWidth(24)
        self.plus.setFixedWidth(24)
        for button in (self.minus, self.plus):
            button.setProperty("parallel_stepper", True)
            button.setMinimumHeight(max(30, int(getattr(config, "UI_FONT_SIZE", 12)) + 14))
            _refresh_themed_button(button)
        self.edit.setMinimumWidth(32)
        self.edit.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.minus.clicked.connect(lambda: self._step(-1))
        self.plus.clicked.connect(lambda: self._step(1))
        self.edit.textEdited.connect(self._typed)
        self.edit.editingFinished.connect(lambda: self.setValue(self.value()))
        layout.addWidget(self.minus)
        layout.addWidget(self.edit)
        layout.addWidget(self.plus)

    def _step(self, delta: int):
        self.setValue(self.value() + delta)
        self.userEdited.emit(self.value())

    def _typed(self, text: str):
        if text.strip().isdigit():   # a cleared box mid-typing is not a value yet
            self.userEdited.emit(self.value())

    def value(self) -> int:
        try:
            return max(self.minimum, min(self.maximum, int(self.edit.text())))
        except ValueError:
            return self.minimum

    def setValue(self, value: int):
        value = max(self.minimum, min(self.maximum, int(value)))
        self.edit.setText(str(value))
        self.valueChanged.emit(value)

    def applyAlignment(self):
        self.edit.setAlignment(_table_text_alignment())


class CopyOnClickTextEdit(QTextEdit):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setStyleSheet(
            f"""
            QTextEdit {{
                background: {C_BG3};
                color: {C_TEXT};
                border: 1px solid #4a4650;
                padding: 4px;
            }}
            """
        )

def _mono_font(base: QFont | None = None) -> QFont:
    """Fixed-width digits for number columns."""
    font = QFont(base) if base is not None else QFont()
    font.setFamilies(["Consolas", "Cascadia Mono", "Courier New"])
    font.setStyleHint(QFont.Monospace)
    return font


class NavTabs(QFrame):
    """Left navigation rail with a QTabWidget-compatible API.

    The pages live in ``self.stack`` (a QStackedWidget the Dashboard places
    beside the rail); addTab/count/tabText/currentIndex/setCurrentIndex/
    currentChanged behave like their QTabWidget namesakes.
    """

    currentChanged = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("NavRail")
        self.setProperty("parallel_nav_rail", True)
        self.setFixedWidth(208)
        self.stack = QStackedWidget()
        self._buttons: list[QPushButton] = []
        self._icons: list[str] = []
        self._texts: list[str] = []
        self._current = -1
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 16, 12, 14)
        layout.setSpacing(4)
        self.brand_slot = QVBoxLayout()
        self.brand_slot.setContentsMargins(4, 0, 0, 14)
        layout.addLayout(self.brand_slot)
        # The page buttons scroll if they still cannot fit, so they are never squashed.
        self.nav_scroll = QScrollArea()
        self.nav_scroll.setObjectName("NavScrollArea")
        self.nav_scroll.setWidgetResizable(True)
        self.nav_scroll.setFrameShape(QFrame.NoFrame)
        self.nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.nav_widget = QWidget()
        self.nav_widget.setObjectName("NavScroll")
        holder = QVBoxLayout(self.nav_widget)
        holder.setContentsMargins(0, 0, 0, 0)
        self._nav = QVBoxLayout()
        self._nav.setSpacing(2)
        holder.addLayout(self._nav)
        holder.addStretch(1)
        self.nav_scroll.setWidget(self.nav_widget)
        self.nav_widget.setAutoFillBackground(False)
        self.nav_scroll.viewport().setAutoFillBackground(False)
        layout.addWidget(self.nav_scroll, 1)
        self.compact = False
        self._full_height = 0
        self.tools_slot = QVBoxLayout()      # help, chat, settings buttons
        self.tools_slot.setSpacing(5)
        layout.addLayout(self.tools_slot)
        layout.addSpacing(8)
        self.status = QLabel("")
        self.status.setObjectName("RailStatus")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.account_slot = QVBoxLayout()    # market profile refresh, OCR load
        self.account_slot.setSpacing(5)
        layout.addLayout(self.account_slot)

    def full_height(self) -> int:
        """The height the sidebar needs with everything at its normal size."""
        if not self.compact:
            self._full_height = (self.layout().sizeHint().height() - self.nav_scroll.sizeHint().height()
                                 + self.nav_widget.sizeHint().height())
        return self._full_height

    def set_compact(self, compact: bool):
        """Tighter rows for short windows."""
        if compact == self.compact:
            return
        self.compact = compact
        self.setProperty("compact", compact)
        self.layout().setContentsMargins(12, 8 if compact else 16, 12, 8 if compact else 14)
        self.brand_slot.setContentsMargins(4, 0, 0, 4 if compact else 14)
        for child in self.nav_widget.findChildren(QWidget):
            child.style().unpolish(child)
            child.style().polish(child)
            child.updateGeometry()
        for slot in (self.tools_slot, self.account_slot):
            slot.setSpacing(3 if compact else 5)
            for index in range(slot.count()):
                button = slot.itemAt(index).widget()
                if isinstance(button, QPushButton):
                    button.setProperty("parallel_compact", compact)
                    _refresh_themed_button(button)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.set_compact(self.height() < self.full_height())

    def set_status(self, text: str, ok: bool):
        self.status.setText(("● " if ok else "○ ") + text.upper())
        self.status.setProperty("ok", ok)
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)

    def addTab(self, page: QWidget, *args) -> int:
        icon_name = "inventory"
        if len(args) == 2:  # QTabWidget style (icon, text); the icon name is given by the caller
            icon_name, text = args[0] if isinstance(args[0], str) else "inventory", args[1]
        else:
            text = args[0]
        index = self.stack.addWidget(page)
        button = QPushButton(text)
        button.setObjectName("NavItem")
        button.setCheckable(True)
        button.setCursor(Qt.PointingHandCursor)
        button.setIconSize(QSize(18, 18))
        button.setFocusPolicy(Qt.StrongFocus)
        font = button.font()
        font.setLetterSpacing(QFont.AbsoluteSpacing, 0.6)
        button.setFont(font)
        button.clicked.connect(lambda _c=False, i=index: self.setCurrentIndex(i))
        self._nav.addWidget(button)
        self._buttons.append(button)
        self._icons.append(icon_name)
        self._texts.append(text)
        if self._current < 0:
            self._current = 0
            self.stack.setCurrentIndex(0)
        self.refresh_icons()
        return index

    def addGroup(self, text: str):
        """A small heading in the rail (not a page)."""
        label = QLabel(text.upper())
        label.setObjectName("NavGroup")
        self._nav.addWidget(label)

    def setTabText(self, index: int, text: str):
        if 0 <= index < len(self._buttons):
            self._texts[index] = text
            self._buttons[index].setText(text)

    def count(self) -> int:
        return len(self._buttons)

    def tabText(self, index: int) -> str:
        return self._texts[index] if 0 <= index < len(self._texts) else ""

    def currentIndex(self) -> int:
        return self._current

    def currentWidget(self) -> QWidget | None:
        return self.stack.currentWidget()

    def widget(self, index: int) -> QWidget | None:
        return self.stack.widget(index)

    def setCurrentIndex(self, index: int):
        if not 0 <= index < self.count():
            return
        changed = index != self._current
        self._current = index
        self.stack.setCurrentIndex(index)
        self.refresh_icons()
        if changed:
            self.currentChanged.emit(index)

    def refresh_icons(self):
        for i, button in enumerate(self._buttons):
            active = i == self._current
            button.setChecked(active)
            button.setIcon(_ui_icon(self._icons[i], C_GOLD if active else C_MUTED))


def _refresh_tab_icons(tabs: NavTabs):
    tabs.refresh_icons()


def _apply_app_style(app: QApplication):
    font_family = getattr(config, "UI_FONT_FAMILY", "Segoe UI")
    font_size = int(getattr(config, "UI_FONT_SIZE", 12))
    title_size = max(font_size + 3, 13)
    light_theme = QColor(C_BG).lightness() > 140
    border = (QColor(C_BG3).darker(112) if light_theme else QColor(C_BG3).lighter(132)).name()
    app.setStyleSheet(
        f"""
        QWidget {{
            background: {C_BG};
            color: {C_TEXT};
            font-family: {font_family};
            font-size: {font_size}px;
        }}
        QMainWindow, QDialog {{ background: {C_BG}; }}
        QFrame#Header {{ background: {C_HEADER}; }}
        QFrame#Panel, QFrame#Toolbar, QFrame#InventoryStatus {{
            background: {C_BG2};
            border: 1px solid {border};
            border-radius: 2px;
        }}
        QWidget#ToolbarGroup, QWidget#InventoryPage, QWidget#NumberEditor {{ background: transparent; }}
        QLabel {{ background: transparent; }}
        QLabel#Title {{ color: {C_GOLD}; font-size: {title_size}px; font-weight: 700; }}
        QLabel#Muted {{ color: {C_MUTED}; }}
        QLabel#BrandTitle {{ color: {C_GOLD}; font-size: {font_size + 8}px; font-weight: 700; }}
        QLabel#BrandSubtitle {{ color: {C_MUTED}; font-size: {max(font_size - 2, 9)}px; }}
        QLabel#SelectionFeedback {{ color: {C_GOLD}; font-size: {font_size + 2}px; font-weight: 600; }}
        QPushButton[parallel_caption="true"] {{
            background: transparent; border: 0; border-radius: 3px; padding: 0;
        }}
        QPushButton[parallel_caption="true"]:hover,
        QPushButton[parallel_caption_hover="true"] {{ background: {C_BG3}; }}
        QPushButton[parallel_caption="true"]:pressed {{ background: {border}; }}
        QPushButton#CaptionClose:hover, QPushButton#CaptionClose:pressed {{ background: {C_RED}; }}
        QPushButton[parallel_caption="true"]:focus {{ border: 1px solid {C_GOLD}; }}
        QTableWidget {{
            background: {C_BG};
            alternate-background-color: {C_BG2};
            gridline-color: {C_BG3};
            border: 1px solid {border};
            selection-background-color: {C_BG3};
            selection-color: {C_TEXT};
        }}
        QTableWidget::item {{ padding: 6px 8px; }}
        QHeaderView::section {{
            background: {C_BG2};
            color: {C_MUTED if not light_theme else C_TEXT};
            border: 0;
            border-right: 1px solid {border};
            border-bottom: 1px solid {border};
            padding: 10px 8px;
            font-weight: 600;
        }}
        QLabel#StatusBanner {{
            background: {C_BG2};
            border: 1px solid {border};
            border-left: 3px solid {C_GOLD};
            border-radius: 4px;
            padding: 7px 10px;
            color: {C_TEXT};
        }}
        QLabel#InventorySummary {{ color: {C_GOLD}; font-size: {font_size + 2}px; }}
        QFrame#Divider {{ background: {border}; border: none; }}
        QLineEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
            background: {C_BG2};
            color: {C_TEXT};
            border: 1px solid {border};
            border-radius: 2px;
            padding: 7px 8px;
        }}
        QTableWidget:focus, QListWidget:focus {{ border-color: {C_GOLD}; }}
        QCheckBox:focus {{ color: {C_GOLD}; }}
        QLineEdit:focus, QTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
            border-color: {C_GOLD};
        }}
        QLineEdit:disabled, QComboBox:disabled {{ color: {C_MUTED}; background: {C_BG}; }}
        QWidget#NumberEditor QLineEdit {{
            background: {C_BG3}; border-radius: 0; padding: 4px 2px;
        }}
        QComboBox::drop-down {{ border: none; width: 20px; }}
        QComboBox QAbstractItemView, QListWidget {{
            background: {C_BG2}; color: {C_TEXT}; border: 1px solid {border};
            selection-background-color: {C_BG3}; selection-color: {C_GOLD};
        }}
        QListWidget::item {{ padding: 7px; }}
        QCheckBox {{ color: {C_TEXT}; spacing: 8px; background: transparent; }}
        QCheckBox::indicator {{ width: 18px; height: 18px; }}
        QScrollArea {{ border: none; background: transparent; }}
        QScrollBar:vertical {{ background: {C_BG}; width: 10px; margin: 0; }}
        QScrollBar:horizontal {{ background: {C_BG}; height: 10px; margin: 0; }}
        QScrollBar::handle {{ background: {border}; border-radius: 4px; min-width: 24px; min-height: 24px; }}
        QScrollBar::handle:hover {{ background: {C_MUTED}; }}
        QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
        QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
        QTabWidget::pane {{
            border: 1px solid {border};
            border-top: 1px solid {C_GOLD};
            margin-top: 0;
        }}
        QTabBar::tab {{
            background: {C_BG2};
            color: {C_MUTED};
            border: 1px solid {border};
            border-bottom: 0;
            padding: 8px 14px;
            margin-right: 2px;
            font-weight: 600;
        }}
        QTabBar::tab:selected {{
            background: {C_BG3};
            color: {C_GOLD};
            border-top: 2px solid {C_GOLD};
        }}
        QTabBar::tab:hover {{ color: {C_TEXT}; }}
        QFrame#NavRail {{
            background: {C_HEADER};
            border: 0;
            border-right: 1px solid {border};
            border-radius: 0;
        }}
        QFrame#NavRail QLabel {{ background: transparent; }}
        QLabel#NavGroup {{
            color: {C_MUTED}; font-size: {max(font_size - 3, 8)}px; font-weight: 700;
            letter-spacing: 1px; padding: 10px 4px 3px 4px;
        }}
        QPushButton#NavItem {{
            background: transparent;
            color: {C_MUTED};
            border: 0;
            border-left: 2px solid transparent;
            border-radius: 0;
            padding: 8px 10px;
            text-align: left;
            font-weight: 600;
        }}
        QScrollArea#NavScrollArea, QWidget#NavScroll {{ background: transparent; border: 0; }}
        QFrame#NavRail[compact="true"] QPushButton#NavItem {{ padding: 3px 10px; }}
        QFrame#NavRail[compact="true"] QLabel#NavGroup {{ padding: 3px 4px 1px 4px; }}
        QPushButton#NavItem:hover {{ background: {C_BG2}; color: {C_TEXT}; }}
        QPushButton#NavItem:checked {{
            background: {C_BG3};
            color: {C_GOLD};
            border-left: 2px solid {C_GOLD};
        }}
        QPushButton#NavItem:focus {{ border: 1px solid {C_GOLD}; border-left: 2px solid {C_GOLD}; }}
        QLabel#RailStatus {{ color: {C_MUTED}; font-size: {max(font_size - 2, 9)}px; padding: 6px 4px 0 4px; }}
        QLabel#RailStatus[ok="true"] {{ color: {C_GOLD}; }}
        QProgressBar {{ background: {C_BG3}; border: 0; max-height: 4px; }}
        QProgressBar::chunk {{ background: {C_GOLD}; }}
        QToolTip {{ background: {C_BG2}; color: {C_TEXT}; border: 1px solid {C_GOLD}; padding: 4px 6px; }}
        """
    )
    _refresh_themed_buttons()
    for widget in app.allWidgets():
        if isinstance(widget, QLabel) and widget.property("parallel_icon"):
            widget.setPixmap(_ui_icon(widget.property("parallel_icon"), C_GOLD).pixmap(widget.size()))
        if isinstance(widget, NavTabs):
            widget.refresh_icons()
        if isinstance(widget, QPushButton) and widget.property("parallel_caption_icon"):
            widget.setIcon(_ui_icon(widget.property("parallel_caption_icon"), C_TEXT))


class Toast(QFrame):
    COLORS = {
        "success": C_GREEN,
        "error": C_RED,
        "warning": "#E67E22",
        "info": C_BLUE,
    }

    def __init__(self, message: str, status: str, duration_ms: int, busy: bool = False):
        flags = Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
        try:
            flags |= Qt.WindowTransparentForInput
        except AttributeError:
            pass
        super().__init__(None, flags)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setObjectName("ToastRoot")
        self.setStyleSheet(
            """
            QFrame#ToastRoot {
                background: transparent;
                border: none;
            }
            QLabel#ToastMascot {
                background: transparent;
            }
            """
        )

        screen = QApplication.primaryScreen().availableGeometry()
        mascot_enabled = bool(getattr(config, "PARALLEL_NOTIFICATION_MASCOT", False))
        mascot_label: QLabel | None = None
        mascot_width = 0
        mascot_height = 0
        if mascot_enabled:
            pixmap = QPixmap(str(config.resource_path(_parallel_visual_asset())))
            if not pixmap.isNull():
                mascot_height = int(max(128, min(screen.height() * 0.2, 260)))
                mascot_width = int(mascot_height * 0.78)
                mascot_label = QLabel()
                mascot_label.setObjectName("ToastMascot")
                mascot_label.setFixedSize(mascot_width, mascot_height)
                mascot_label.setAlignment(Qt.AlignCenter)
                mascot_label.setAttribute(Qt.WA_TransparentForMouseEvents)
                mascot_label.setPixmap(
                    pixmap.scaled(
                        mascot_width,
                        mascot_height,
                        Qt.KeepAspectRatio,
                        Qt.SmoothTransformation,
                    )
                )

        root_layout = QHBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(8)

        panel = QFrame()
        panel.setObjectName("Panel")
        panel.setFixedSize(380, 76)
        panel_layout = QHBoxLayout(panel)
        panel_layout.setContentsMargins(0, 0, 12, 0)
        bar = QFrame()
        bar.setFixedWidth(5)
        bar.setStyleSheet(f"background: {self.COLORS.get(status, C_BLUE)};")
        label = QLabel(message)
        label.setWordWrap(True)
        label.setFixedWidth(330)
        self.label = label
        panel_layout.addWidget(bar)
        if busy:
            # Moving bar under the text: the hotkey worked and Parallel is still reading.
            column = QVBoxLayout()
            column.setContentsMargins(0, 10, 0, 12)
            column.setSpacing(6)
            column.addWidget(label, 1)
            progress = QProgressBar()
            progress.setRange(0, 0)
            progress.setTextVisible(False)
            progress.setFixedHeight(4)
            progress.setFixedWidth(330)
            progress.setStyleSheet(
                f"QProgressBar {{ background: transparent; border: none; }}"
                f"QProgressBar::chunk {{ background: {self.COLORS.get(status, C_BLUE)}; border-radius: 2px; }}"
            )
            column.addWidget(progress)
            panel_layout.addLayout(column)
        else:
            panel_layout.addWidget(label)

        corner = str(getattr(config, "NOTIFICATION_CORNER", "top_left"))
        if mascot_label is not None and "right" not in corner:
            root_layout.addWidget(mascot_label)
        root_layout.addWidget(panel, 0, Qt.AlignVCenter)
        if mascot_label is not None and "right" in corner:
            root_layout.addWidget(mascot_label)

        width = 380 + (mascot_width + 8 if mascot_label is not None else 0)
        height = max(76, mascot_height)
        self.resize(width, height)
        QTimer.singleShot(duration_ms, self.close)

    def set_message(self, message: str):
        self.label.setText(message)

    def place(self, index: int):
        screen = QApplication.primaryScreen().availableGeometry()
        margin = 24
        gap = 8
        offset = index * (self.height() + gap)
        corner = str(getattr(config, "NOTIFICATION_CORNER", "top_left"))
        if "right" in corner:
            x = screen.right() - self.width() - margin
        else:
            x = screen.left() + margin
        if "bottom" in corner:
            y = screen.bottom() - self.height() - margin - offset
        else:
            y = screen.top() + 32 + offset
        self.move(x, y)


def _owned_color(owned: dict) -> str:
    have, total = int(owned.get("have", 0)), int(owned.get("total", 0))
    if total and have >= total:
        return C_GREEN
    return C_GOLD2 if have > 0 else C_MUTED


class RewardSetTag(QFrame):
    """Lists the parts of a reward's set, ticked when owned, under the reward card."""

    def __init__(self, owned: dict, x: int, y: int, duration_ms: int, width: int = 220):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setObjectName("Panel")
        self.setFixedWidth(width)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(1)
        title = QLabel(f"{owned.get('set_name', 'Set')} {int(owned['have'])}/{int(owned['total'])}")
        title.setTextFormat(Qt.PlainText)
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet(f"color: {_owned_color(owned)}; font-size: 14px; font-weight: 700;")
        layout.addWidget(title)
        parts = list(owned.get("parts") or [])
        for part in parts:
            have = bool(part.get("owned"))
            name = str(part.get("name", ""))
            suffix = " (this)" if part.get("this") else ""
            line = QLabel(f"{'✓' if have else '✗'} {name}{suffix}")
            line.setTextFormat(Qt.PlainText)
            line.setStyleSheet(f"color: {C_GREEN if have else C_MUTED}; font-size: 13px;")
            line.setWordWrap(True)
            layout.addWidget(line)
        self.adjustSize()
        self.move(x, y)
        QTimer.singleShot(duration_ms, self.close)


class RewardPriceTag(QFrame):
    def __init__(
        self,
        label: str,
        price: int | None,
        match_score: int,
        x: int,
        y: int,
        duration_ms: int,
        owned: dict | None = None,
        width: int = 190,
        vaulted: bool = False,
        trend: dict | None = None,
    ):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setObjectName("Panel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        price_text = "?" if price is None else f"{price}p"
        if trend and price is not None:
            trend_color = {"up": C_GREEN, "down": C_RED}.get(str(trend.get("direction")), C_MUTED)
            price_text = f'{price_text} <span style="font-size:14px; color:{trend_color}">{trend.get("arrow", "")}</span>'
        if vaulted:
            price_text += f' <span style="font-size:13px; color:{C_GOLD}">V</span>'
        if owned:
            price_text = (
                f'{price_text} <span style="font-size:13px; color:{_owned_color(owned)}">'
                f'| Own {int(owned["have"])}/{int(owned["total"])}</span>'
            )
        score = max(0, min(100, int(match_score or 0)))
        if score >= int(getattr(config, "REWARD_CONFIDENCE_OK_SCORE", 92)):
            confidence_color = C_GREEN
        elif score >= int(getattr(config, "REWARD_CONFIDENCE_WARN_SCORE", 82)):
            confidence_color = C_GOLD2
        else:
            confidence_color = C_RED
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        dot = QFrame()
        dot.setFixedSize(12, 12)
        dot.setStyleSheet(f"background: {confidence_color}; border-radius: 6px;")
        price_label = QLabel(price_text)
        price_label.setAlignment(Qt.AlignCenter)
        price_label.setStyleSheet(f"color: {C_GOLD2}; font-size: 22px; font-weight: 800;")
        score_label = QLabel(f"{score}%")
        score_label.setObjectName("Muted")
        score_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        top.addWidget(dot)
        top.addStretch()
        top.addWidget(price_label)
        top.addStretch()
        top.addWidget(score_label)
        name_label = QLabel(label)
        name_label.setAlignment(Qt.AlignCenter)
        name_label.setWordWrap(True)
        name_label.setStyleSheet(f"color: {C_TEXT}; font-size: 14px;")
        name_label.setFixedWidth(width - 20)
        layout.addLayout(top)
        layout.addWidget(name_label)
        self.resize(width, 72)
        self.move(x, y)
        QTimer.singleShot(duration_ms, self.close)


class RewardRankPanel(QFrame):
    """One small ranked list in the top-left corner of the screen.

    It sits far from the cards and from the area the app reads to see which reward you
    picked, ignores the mouse, and is updated in place so it never flickers.
    """

    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setObjectName("Panel")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(12, 8, 12, 8)
        self._layout.setSpacing(3)
        self._labels: list[QLabel] = []
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    @staticmethod
    def _sort_key(row: dict, rank_by: str):
        price = row.get("price")
        ducats = row.get("ducats")
        plat = -1 if price is None else int(price)
        duc = -1 if ducats is None else int(ducats)
        return (-duc, -plat) if rank_by == "ducats" else (-plat, -duc)

    @staticmethod
    def row_html(rank: int, row: dict, best: bool) -> str:
        name = str(row.get("display_name", ""))
        if len(name) > 30:
            name = name[:29] + "…"
        price = row.get("price")
        price_text = "?" if price is None else f"{int(price)}p"
        trend = row.get("trend") or {}
        arrow = ""
        if trend:
            color = {"up": C_GREEN, "down": C_RED}.get(str(trend.get("direction")), C_MUTED)
            arrow = f' <span style="color:{color}">{html_escape(str(trend.get("arrow", "")))}</span>'
        vaulted = f' <span style="color:{C_GOLD}">V</span>' if row.get("vaulted") else ""
        ducats = row.get("ducats")
        ducat_text = f' <span style="color:{C_MUTED}">{int(ducats)}d</span>' if ducats is not None else ""
        set_text = ""
        owned = row.get("owned")
        if owned:
            pips, have, total = [], int(owned["have"]), int(owned["total"])
            adds = False
            for part in owned.get("parts") or []:
                have_it, this = bool(part.get("owned")), bool(part.get("this"))
                if this and not have_it:
                    adds = True
                    pips.append(f'<span style="color:{C_GREEN}"><b>+</b></span>')
                elif have_it:
                    pips.append(f'<span style="color:{C_GREEN if not this else C_MUTED}">●</span>')
                else:
                    pips.append(f'<span style="color:{C_MUTED}">○</span>')
            if adds:
                after = min(total, have + 1)
                done = " set done" if after >= total else ""
                tail = f'<span style="color:{C_GREEN}"> {have}/{total} → {after}/{total}{done}</span>'
            else:
                tail = f'<span style="color:{C_MUTED}"> {have}/{total} (have it)</span>' if pips else ""
            set_text = "&nbsp;&nbsp;" + "".join(pips) + tail
        rank_color = C_GREEN if best else C_MUTED
        return (
            f'<span style="color:{rank_color}"><b>{rank}</b></span>&nbsp;&nbsp;'
            f'<span style="color:{C_TEXT}">{html_escape(name)}</span>&nbsp;&nbsp;'
            f'<span style="color:{C_GOLD2}"><b>{price_text}</b></span>{arrow}{vaulted}{ducat_text}{set_text}'
        )

    def update_rows(self, rows: list[dict], duration_ms: int):
        rank_by = str(getattr(config, "REWARD_RANK_BY", "plat"))
        ordered = sorted(rows, key=lambda row: self._sort_key(row, rank_by))
        while len(self._labels) < len(ordered):
            label = QLabel()
            label.setTextFormat(Qt.RichText)
            label.setStyleSheet("font-size: 14px;")
            self._layout.addWidget(label)
            self._labels.append(label)
        for index, label in enumerate(self._labels):
            if index < len(ordered):
                label.setText(self.row_html(index + 1, ordered[index], best=index == 0))
                label.show()
            else:
                label.hide()
        self.adjustSize()
        screen = QGuiApplication.primaryScreen().geometry()
        self.move(screen.left() + 16, screen.top() + 16)
        self._timer.start(max(500, int(duration_ms)))
        if not self.isVisible():
            self.show()


def _reward_set_html(row: dict) -> str:
    """Set progress for one reward: one dot per part, then what this pick does to the count."""
    owned = row.get("owned")
    if not owned:
        return ""
    pips, have, total = [], int(owned["have"]), int(owned["total"])
    adds = False
    for part in owned.get("parts") or []:
        have_it, this = bool(part.get("owned")), bool(part.get("this"))
        if this and not have_it:
            adds = True
            pips.append(f'<span style="color:{C_GREEN}"><b>+</b></span>')
        elif have_it:
            pips.append(f'<span style="color:{C_GREEN if not this else C_MUTED}">●</span>')
        else:
            pips.append(f'<span style="color:{C_MUTED}">○</span>')
    if adds:
        after = min(total, have + 1)
        done = " set done" if after >= total else ""
        tail = f'<span style="color:{C_GREEN}"> {have}/{total} → {after}/{total}{done}</span>'
    else:
        tail = f'<span style="color:{C_MUTED}"> {have}/{total} (have it)</span>' if pips else ""
    return "".join(pips) + tail


def _reward_ranks(rows: list[dict]) -> dict[int, int]:
    """Map each reward's slot position (index in ``rows``) to its recommendation number, 1 = best."""
    rank_by = str(getattr(config, "REWARD_RANK_BY", "plat"))
    priced = [i for i, row in enumerate(rows) if row.get("price") is not None]   # Forma etc. get no number
    order = sorted(priced, key=lambda i: RewardRankPanel._sort_key(rows[i], rank_by))
    return {index: place + 1 for place, index in enumerate(order)}


class RewardCardTag(QFrame):
    """A small click-through label placed above or below one reward card."""

    def __init__(self, wrap: bool):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setObjectName("Panel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(0)
        self.label = QLabel()
        self.label.setStyleSheet("font-size: 15px;")
        self.label.setTextFormat(Qt.RichText)
        self.label.setWordWrap(wrap)
        self.label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.label)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def place(self, html: str, center_x: float, y: float, width: int | None, above: bool, duration_ms: int):
        self.label.setText(html)
        if width is not None:
            self.setFixedWidth(max(80, int(width)))
        self.adjustSize()
        top = int(y - self.height()) if above else int(y)
        self.move(int(center_x - self.width() / 2), max(0, top))
        self._timer.start(max(500, int(duration_ms)))
        if not self.isVisible():
            self.show()


class RewardCardTags:
    """Per-card overlay: plat and ducats above each card, recommendation number, name and set below.

    The bottom label sits below the area the app reads to see which reward was picked. Tags are
    reused between updates, so a second price pass never flickers.
    """

    def __init__(self):
        self.pairs: list[tuple[RewardCardTag, RewardCardTag]] = []

    def hide(self):
        for top, bottom in self.pairs:
            top.hide()
            bottom.hide()

    def close(self):
        for top, bottom in self.pairs:
            top.close()
            bottom.close()
        self.pairs = []

    @staticmethod
    def top_html(row: dict, best: bool) -> str:
        price, ducats = row.get("price"), row.get("ducats")
        color = C_GREEN if best else C_GOLD2
        duc_color = C_GREEN if best else C_MUTED
        trend = row.get("trend") or {}
        arrow = ""
        if trend:
            arrow_color = {"up": C_GREEN, "down": C_RED}.get(str(trend.get("direction")), C_MUTED)
            arrow = f' <span style="color:{arrow_color}">{html_escape(str(trend.get("arrow", "")))}</span>'
        vaulted = f' <span style="color:{C_GOLD}">V</span>' if row.get("vaulted") else ""
        price_text = "?" if price is None else f"{int(price)}p"
        duc_text = "" if ducats is None else f'&nbsp;&nbsp;<span style="color:{duc_color}">{int(ducats)}d</span>'
        return (
            f'<span style="font-size:17px; color:{color}"><b>{price_text}</b></span>{arrow}{vaulted}'
            f'<span style="font-size:15px">{duc_text}</span>'
        )

    @staticmethod
    def bottom_html(row: dict, rank: int) -> str:
        if not rank:
            return f'<span style="color:{C_MUTED}">{html_escape(str(row.get("display_name", "")))}</span>'
        best = rank == 1
        number_color = C_GREEN if best else C_MUTED
        name = html_escape(str(row.get("display_name", "")))
        set_html = _reward_set_html(row)
        second = f"<br>{set_html}" if set_html else ""
        return (
            f'<span style="font-size:20px; color:{number_color}"><b>{rank}</b></span>&nbsp;&nbsp;'
            f'<span style="color:{C_TEXT}">{name}</span>{second}'
        )

    def update(self, rewards: list[dict], duration_ms: int):
        screen = QGuiApplication.primaryScreen()
        ratio = max(0.1, screen.devicePixelRatio())
        origin = screen.geometry().topLeft()
        if len(self.pairs) != len(rewards):
            self.close()
            self.pairs = [(RewardCardTag(wrap=False), RewardCardTag(wrap=True)) for _ in rewards]
        card_xs = sorted(origin.x() + reward["card_rect"][0] / ratio for reward in rewards)
        gaps = [b - a for a, b in zip(card_xs, card_xs[1:]) if b - a > 20]
        slot = int(min(gaps)) - 6 if gaps else 260
        ranks = _reward_ranks(rewards)
        base_card_w = float(getattr(config, "REWARD_CARD_RECTS", [(0, 0, 240, 240)])[0][2])
        for index, (reward, (top, bottom)) in enumerate(zip(rewards, self.pairs)):
            x, y, w, _h = reward["card_rect"]
            x, y, w = origin.x() + x / ratio, origin.y() + y / ratio, w / ratio
            scale = max(0.1, float(w) / base_card_w)
            center = x + w / 2
            rank = ranks.get(index, 0)
            if rank:
                top.place(self.top_html(reward, rank == 1), center, y - 6 * scale, None, True, duration_ms)
            else:
                top.hide()
            # Below the area where the game shows who picked what and the stacked player names
            # (card top + ~250 to ~400 for a full squad).
            bottom.place(self.bottom_html(reward, rank), center, y + 415 * scale, slot, False, duration_ms)


class RewardAlternateTag(QFrame):
    def __init__(self, alternates: list[dict], x: int, y: int, duration_ms: int, width: int = 230):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setObjectName("Panel")
        self.setFixedWidth(width)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 5, 8, 5)
        title = QLabel("Other reads")
        title.setObjectName("Muted")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet(f"color: {C_MUTED}; font-size: 13px; font-weight: 600;")
        layout.addWidget(title)
        for alt in alternates[: int(getattr(config, "REWARD_ANALYSIS_MAX_ALTERNATES", 3))]:
            name = str(alt.get("display_name", "")).strip()
            price = alt.get("price")
            price_text = "?" if price is None else f"{int(price)}p"
            score = int(alt.get("match_score", 0) or 0)
            count = int(alt.get("scan_count", 0) or 0)
            label = QLabel(
                f'<span style="color:{C_GOLD2}; font-weight:700">{html_escape(price_text)}</span>'
                f'&nbsp;&nbsp;{html_escape(name)}&nbsp;&nbsp;{score}% x{count}'
            )
            label.setAlignment(Qt.AlignCenter)
            label.setWordWrap(True)
            label.setStyleSheet(f"color: {C_TEXT}; font-size: 14px;")
            layout.addWidget(label)
        self.adjustSize()
        self.move(x, y)
        QTimer.singleShot(duration_ms, self.close)


class LogViewerDialog(QDialog):
    def __init__(self, stream: LogStream, parent=None):
        super().__init__(parent)
        self.stream = stream
        self.setWindowTitle("Logs")
        self.resize(900, 560)
        layout = QVBoxLayout(self)

        self.text = QTextEdit()
        self.text.setReadOnly(True)
        self.text.setPlainText(stream.current_text())
        self.text.moveCursor(QTextCursor.End)
        layout.addWidget(self.text)

        footer = QHBoxLayout()
        clear = _button("Clear")
        close = _button("Close", C_GREEN, "white")
        clear.clicked.connect(self._clear)
        close.clicked.connect(self.close)
        footer.addStretch()
        footer.addWidget(clear)
        footer.addWidget(close)
        layout.addLayout(footer)

        self.stream.text_written.connect(self._append)

    def _append(self, text: str):
        self.text.moveCursor(QTextCursor.End)
        self.text.insertPlainText(text)
        self.text.moveCursor(QTextCursor.End)

    def _clear(self):
        self.stream.clear()
        self.text.clear()


class ScreenSelectionOverlay(QDialog):
    """Fullscreen drag-to-select overlay backed by a frozen screen image."""

    def __init__(self, screen, screenshot: QPixmap):
        super().__init__(None)
        self.screen = screen
        self.screenshot = screenshot
        self.selected_image: QImage | None = None
        self._origin: QPoint | None = None
        self._selection = QRect()
        self.setWindowTitle("Select one item")
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setGeometry(screen.geometry())
        self.setCursor(Qt.CrossCursor)
        self.setModal(True)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.drawPixmap(self.rect(), self.screenshot)
        painter.fillRect(self.rect(), QColor(0, 0, 0, 105))

        selection = self._selection.normalized().intersected(self.rect())
        if selection.width() > 0 and selection.height() > 0:
            ratio = self.screenshot.devicePixelRatio()
            crop_rect = QRect(
                round(selection.x() * ratio),
                round(selection.y() * ratio),
                round(selection.width() * ratio),
                round(selection.height() * ratio),
            )
            painter.drawPixmap(selection, self.screenshot, crop_rect)
            painter.setPen(QPen(QColor(C_BLUE), 2))
            painter.drawRect(selection)

        banner = QRect(0, 0, self.width(), 52)
        painter.fillRect(banner, QColor(16, 16, 22, 225))
        painter.setPen(QColor(C_TEXT))
        painter.setFont(QFont("Segoe UI", 14, QFont.Bold))
        painter.drawText(
            banner,
            Qt.AlignCenter,
            "Drag around one item — include its name and quantity badge.  •  Esc cancels",
        )

    def mousePressEvent(self, event):
        if event.button() == Qt.RightButton:
            self.reject()
            return
        if event.button() == Qt.LeftButton:
            self._origin = event.position().toPoint()
            self._selection = QRect(self._origin, self._origin)
            self.update()

    def mouseMoveEvent(self, event):
        if self._origin is None:
            return
        self._selection = QRect(self._origin, event.position().toPoint()).normalized()
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton or self._origin is None:
            return
        self._selection = QRect(self._origin, event.position().toPoint()).normalized()
        self._origin = None
        selection = self._selection.intersected(self.rect())
        if selection.width() < 24 or selection.height() < 18:
            self._selection = QRect()
            self.update()
            return

        ratio = self.screenshot.devicePixelRatio()
        crop_rect = QRect(
            round(selection.x() * ratio),
            round(selection.y() * ratio),
            round(selection.width() * ratio),
            round(selection.height() * ratio),
        )
        self.selected_image = self.screenshot.toImage().copy(crop_rect)
        self.accept()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.reject()
            return
        super().keyPressEvent(event)


class InventoryReviewDialog(QDialog):
    def __init__(
        self,
        items: list[InventoryItem],
        price_map: dict[str, PriceInfo],
        existing_listing_map: dict[str, ExistingListing] | None = None,
        scan_title: str = "Inventory scan",
        saved_ducat_items: list[dict] | None = None,
        failed_positions: list[tuple[int, int]] | None = None,
        preselect_single_item: bool = False,
        parent: QWidget | None = None,
        queued_reward_rows: list[dict] | None = None,
        compact: bool = False,
    ):
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.setWindowFlag(Qt.WindowMinimizeButtonHint, True)
        # Compact = the small one-item review opened by the single-item scan (Ctrl+Shift+S).
        self.compact = bool(compact) and queued_reward_rows is None
        self.add_to_list_box = None
        self.items = items
        self.price_map = price_map
        self.existing_listing_map = existing_listing_map or {}
        self.is_reward_queue_review = queued_reward_rows is not None
        self.saved_ducat_items = saved_ducat_items or []
        self.failed_positions = failed_positions or []
        self.selected_items: list[InventoryItem] = []
        self.queued_reward_rows = [dict(row) for row in queued_reward_rows or []]
        self.removed_queued_rewards: dict[str, dict] = {}
        self.setWindowTitle("Reward Queue Review" if self.is_reward_queue_review else "Inventory Review")
        if self.is_reward_queue_review:
            available = self.screen().availableGeometry() if self.screen() is not None else None
            if available is None:
                dialog_width, dialog_height = 1060, 740
            else:
                dialog_width = max(720, min(1060, available.width() - 64))
                dialog_height = max(560, available.height() - 48)
            self.resize(dialog_width, dialog_height)
            self.setMinimumSize(min(860, dialog_width), min(620, dialog_height))
        elif self.compact:
            self.resize(940, 330)
        else:
            self.resize(940, 760)

        layout = QVBoxLayout(self)
        self.tabs = None if self.is_reward_queue_review else QTabWidget()
        if self.tabs is not None:
            layout.addWidget(self.tabs, 1)

        review_page = QWidget()
        review_layout = QVBoxLayout(review_page)
        header = QHBoxLayout()
        detected_count = len(items) if self.is_reward_queue_review else len(items) + len(self.saved_ducat_items)
        title = QLabel(f"{scan_title} - {detected_count} items detected")
        title.setObjectName("Title")
        self.mode = QComboBox()
        self.mode.addItems(["Most Common", "Most Common -1", "Most Common -2", "Quicksell", "Lowest -1p", "Lowest +1p", "Lowest +2p", "Lowest +3p"])
        self.mode.currentTextChanged.connect(self._apply_prices)
        header.addWidget(title)
        header.addStretch()
        header.addWidget(QLabel("Selling Preset:"))
        header.addWidget(self.mode)
        review_layout.addLayout(header)

        if self.is_reward_queue_review:
            listing_note = QLabel(
                "Queued reward quantities are added to the WFM quantity. A successful listing action consumes those queued units; skipped or failed items remain. You can also remove rewards from Parallel locally."
            )
            listing_note.setObjectName("Muted")
            listing_note.setWordWrap(True)
            review_layout.addWidget(listing_note)

        self.table = QTableWidget(0, 10 if self.is_reward_queue_review else 8)
        self.table.setHorizontalHeaderLabels(
            ["List", "Reward", "Queued", "WFM Qty", "Lowest", "Common", "Highest", "Price", "WFM Action", "Don't list"]
            if self.is_reward_queue_review
            else ["Use", "Item", "Quantity", "Lowest", "Most Common", "Highest", "Price", "Action"]
        )
        self.table.setAlternatingRowColors(True)
        _prepare_table(
            self.table,
            [42, 240, 62, 96, 62, 75, 66, 96, 96, 110]
            if self.is_reward_queue_review
            else [42, 340, 96, 70, 100, 78, 96, 92],
        )
        review_layout.addWidget(self.table, 1)
        self._build_rows()
        if preselect_single_item and self.table.rowCount() == 1:
            self.table.cellWidget(0, 0).setChecked(True)
        if not items and not self.is_reward_queue_review:
            empty_note = QLabel("No items need one-by-one listing. Review the Saved for Ducats tab.")
            empty_note.setObjectName("Muted")
            review_layout.insertWidget(1, empty_note)
        if self.failed_positions:
            missed = ", ".join(
                f"row {row + 1}, col {col + 1}"
                for col, row in self.failed_positions
            )
            missed_note = QLabel(f"Empty or unreadable slots ({len(self.failed_positions)}): {missed}")
            missed_note.setObjectName("Muted")
            missed_note.setWordWrap(True)
            review_layout.insertWidget(1, missed_note)

        selection_bar = QHBoxLayout()
        selection_bar.addWidget(QLabel("Select:"))
        self.selection_feedback = QLabel("0 selected")
        self.selection_feedback.setObjectName("Muted")
        all_btn = _button("All")
        prime_btn = _button("Prime")
        non_prime_btn = _button("Non-Prime")
        unlisted_btn = _button("Select unlisted")
        none_btn = _button("None")
        update_all = _button("List" if self.is_reward_queue_review else "UPDATE", C_BLUE, "white")
        delete_all = _button("DELETE", C_RED, "white")
        skip_all = _button("Don't list all" if self.is_reward_queue_review else "SKIP")
        if self.is_reward_queue_review:
            delete_all.hide()
        all_btn.clicked.connect(lambda: self._set_all(True))
        prime_btn.clicked.connect(lambda _checked=False: self._select_prime())
        non_prime_btn.clicked.connect(lambda _checked=False: self._select_non_prime())
        unlisted_btn.clicked.connect(self._select_unlisted)
        none_btn.clicked.connect(lambda: self._set_all(False))
        update_all.clicked.connect(lambda: self._set_all_actions("UPDATE"))
        delete_all.clicked.connect(lambda: self._set_all_actions("DELETE"))
        if self.is_reward_queue_review:
            skip_all.clicked.connect(lambda: self._tick_dont_list(range(self.table.rowCount())))
        else:
            skip_all.clicked.connect(lambda: self._set_all_actions("SKIP"))
        selection_bar.addWidget(all_btn)
        selection_bar.addWidget(prime_btn)
        selection_bar.addWidget(non_prime_btn)
        selection_bar.addWidget(unlisted_btn)
        selection_bar.addWidget(none_btn)
        selection_bar.addWidget(self.selection_feedback)
        selection_bar.addWidget(QLabel("Set all:" if self.is_reward_queue_review else "Set all actions:"))
        selection_bar.addWidget(update_all)
        if not self.is_reward_queue_review:
            selection_bar.addWidget(delete_all)
        selection_bar.addWidget(skip_all)
        if not self.compact:
            review_layout.addLayout(selection_bar)
        if self.is_reward_queue_review:
            queue_actions = QHBoxLayout()
            queue_actions.addWidget(QLabel(
                "These rewards are already in your Item List. Tick Don't list on a reward to keep it there "
                "without posting it, then press Apply selected."
            ))
            queue_actions.addStretch()
            delete_rewards = _button("Delete", C_RED, "white")
            delete_rewards.setToolTip(
                "Deletes the rewards ticked in the List column from this review and from your Item List, "
                "after you confirm. Nothing is listed."
            )
            delete_rewards.clicked.connect(self._delete_selected_queued_rewards)
            queue_actions.addWidget(delete_rewards)
            remove_rewards = _button("Keep in Item List", C_BLUE, "white")
            remove_rewards.setToolTip("Ticks Don't list on the rewards you have ticked in the List column.")
            remove_rewards.clicked.connect(self._tick_dont_list_for_selected)
            queue_actions.addWidget(remove_rewards)
            review_layout.addLayout(queue_actions)
            layout.addWidget(review_page, 1)
        else:
            self.tabs.addTab(review_page, f"Listings ({len(items)})")

        if self.saved_ducat_items and not self.is_reward_queue_review:
            ducat_page = QWidget()
            ducat_layout = QVBoxLayout(ducat_page)
            note = QLabel("These detected items were saved for bulk ducat trading instead of one-by-one listings.")
            note.setObjectName("Muted")
            note.setWordWrap(True)
            ducat_layout.addWidget(note)
            table = QTableWidget(0, 6)
            table.setHorizontalHeaderLabels(["Item", "Qty", "Ducats", "Lowest", "Bulk value", "Reason"])
            table.setAlternatingRowColors(True)
            _prepare_table(table, [320, 60, 80, 80, 100, 260])
            for item in self.saved_ducat_items:
                row = table.rowCount()
                table.insertRow(row)
                table.setItem(row, 0, _table_item(str(item.get("display_name", ""))))
                table.setItem(row, 1, _table_item(str(item.get("quantity", "?"))))
                table.setItem(row, 2, _table_item(f"{item.get('ducats', '?')}d"))
                table.setItem(row, 3, _table_item(f"{item.get('lowest', '?')}p"))
                table.setItem(row, 4, _table_item(f"{item.get('bulk_value', '?')}p"))
                table.setItem(row, 5, _table_item(str(item.get("reason", ""))))
            ducat_layout.addWidget(table, 1)
            self.tabs.addTab(ducat_page, f"Saved for Ducats ({len(self.saved_ducat_items)})")

        footer = QHBoxLayout()
        if self.compact:
            if self.tabs is not None and not self.saved_ducat_items:
                self.tabs.tabBar().hide()
            owned = int(getattr(items[0], "_owned_quantity", 0)) if items else 0
            self.add_to_list_box = _StyledCheckBox()
            self.add_to_list_box.setChecked(owned <= 0)
            add_label = QLabel(
                "Add to Item List" if owned <= 0 else f"Add to Item List (you already have {owned})"
            )
            footer.addWidget(self.add_to_list_box)
            footer.addWidget(add_label)
            hint = QLabel("Tick Use to also list it on warframe.market.")
            hint.setObjectName("Muted")
            footer.addSpacing(16)
            footer.addWidget(hint)
        footer.addStretch()
        confirm = _button(
            "Apply" if self.compact else ("Apply selected" if items else "Done"), C_GREEN, "white"
        )
        cancel = _button("Close", C_BG3)
        confirm.clicked.connect(self._confirm)
        cancel.clicked.connect(self.reject)
        footer.addWidget(confirm)
        footer.addWidget(cancel)
        layout.addLayout(footer)

    def _delete_selected_queued_rewards(self):
        """Delete the rewards ticked in the List column: out of this queue and the Item List.

        Nothing is listed and warframe.market is not touched. The Item List removal is
        carried out by the caller (see ``delete_from_item_list``) once the window closes.
        """
        selected = {}
        for row in range(self.table.rowCount()):
            box = self.table.cellWidget(row, 0)
            if box is None or not box.isChecked():
                continue
            url_name = self.table.verticalHeaderItem(row).text()
            reward = next((item for item in self.queued_reward_rows if item.get("url_name") == url_name), None)
            if reward is not None:
                selected[url_name] = {**reward, "delete_from_item_list": True}
        if not selected:
            QMessageBox.information(
                self, "Nothing selected", "Tick the rewards you want to delete in the List column first."
            )
            return
        count = sum(int(row.get("quantity", 0)) for row in selected.values())
        answer = QMessageBox.question(
            self,
            "Delete selected rewards?",
            f"Delete {count} reward(s) across {len(selected)} item(s)? They are removed from this "
            "review and from your Item List. Nothing is listed and Warframe.market is not changed.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.removed_queued_rewards.update(selected)
        self.queued_reward_rows = [
            row for row in self.queued_reward_rows if row.get("url_name") not in selected
        ]
        for row in reversed(range(self.table.rowCount())):
            if self.table.verticalHeaderItem(row).text() in selected:
                self.table.removeRow(row)
        self.selection_feedback.setText(f"0 of {self.table.rowCount()} selected")

    def _build_rows(self):
        self.table.setRowCount(0)
        for item in self.items:
            price = self.price_map.get(item.url_name)
            if price is None:
                continue
            row = self.table.rowCount()
            self.table.insertRow(row)
            existing = self.existing_listing_map.get(item.url_name)

            use = _StyledCheckBox()
            # Items picked by hand in Item List start ticked; scan results start unticked.
            use.setChecked(bool(getattr(item, "_picked_by_user", False)))
            use.toggled.connect(self._update_selection_feedback)
            self.table.setCellWidget(row, 0, use)
            name = item.display_name
            if not self.is_reward_queue_review and not getattr(item, "_picked_by_user", False):
                col, grid_row = item.grid_position
                name += f"  [row {grid_row + 1}, col {col + 1}]"
            if existing:
                name += f"  [listed {existing.quantity}x @ {existing.platinum}p]"
            self.table.setItem(row, 1, _table_item(name))
            if self.is_reward_queue_review:
                queued_quantity = max(1, int(getattr(item, "_queued_reward_quantity", item.quantity)))
                self.table.setItem(row, 2, _table_item(str(queued_quantity)))
                qty = NumberEditor(1, 999, item.quantity)
                self.table.setCellWidget(row, 3, qty)
                self.table.setItem(row, 4, _table_item(f"{price.lowest_sell_price}p"))
                self.table.setItem(row, 5, _table_item(f"{price.suggested_listing_price}p"))
                self.table.setItem(row, 6, _table_item(f"{price.highest_sell_price}p"))
                sell_price = NumberEditor(
                    config.MIN_LISTING_PRICE,
                    99999,
                    existing.platinum if existing else price.suggested_listing_price,
                )
                self.table.setCellWidget(row, 7, sell_price)
                action = QComboBox()
                if getattr(item, "_saved_for_ducats", False):
                    action.addItem("SAVED FOR DUCATS")
                    action.setEnabled(False)
                    use.setEnabled(False)
                    qty.setEnabled(False)
                    sell_price.setEnabled(False)
                else:
                    # One choice: List. If it is already listed, the new copies are added to that listing.
                    action.addItem("List", "UPDATE")
                self.table.setCellWidget(row, 8, action)
                self.table.setCellWidget(row, 9, _StyledCheckBox())
                self.table.cellWidget(row, 9).setToolTip(
                    "Tick to keep this reward in your Item List without listing it."
                )
            else:
                qty = NumberEditor(1, 999, item.quantity)
                self.table.setCellWidget(row, 2, qty)
                self.table.setItem(row, 3, _table_item(f"{price.lowest_sell_price}p"))
                self.table.setItem(row, 4, _table_item(f"{price.suggested_listing_price}p"))
                self.table.setItem(row, 5, _table_item(f"{price.highest_sell_price}p"))
                sell_price = NumberEditor(
                    config.MIN_LISTING_PRICE,
                    99999,
                    existing.platinum if existing else price.suggested_listing_price,
                )
                self.table.setCellWidget(row, 6, sell_price)
                action = QComboBox()
                action.addItems(["SKIP", "UPDATE", "DELETE"] if existing else ["UPDATE"])
                action.setCurrentText("SKIP" if existing else "UPDATE")
                self.table.setCellWidget(row, 7, action)
            self.table.setVerticalHeaderItem(row, QTableWidgetItem(item.url_name))
        self._update_selection_feedback()

    def _apply_prices(self):
        mode = self.mode.currentText()
        for row in range(self.table.rowCount()):
            url = self.table.verticalHeaderItem(row).text()
            info = self.price_map[url]
            if mode == "Quicksell":
                price = info.lowest_sell_price
            elif mode == "Most Common -1":
                price = info.suggested_listing_price - 1
            elif mode == "Most Common -2":
                price = info.suggested_listing_price - 2
            elif mode == "Lowest -1p":
                price = info.lowest_sell_price - 1
            elif mode == "Lowest +1p":
                price = info.lowest_sell_price + 1
            elif mode == "Lowest +2p":
                price = info.lowest_sell_price + 2
            elif mode == "Lowest +3p":
                price = info.lowest_sell_price + 3
            else:
                price = info.suggested_listing_price
            price_column = 7 if self.is_reward_queue_review else 6
            self.table.cellWidget(row, price_column).setValue(max(config.MIN_LISTING_PRICE, int(price)))

    def _set_all(self, value: bool):
        for row in range(self.table.rowCount()):
            self.table.cellWidget(row, 0).setChecked(value)
        self._update_selection_feedback()

    def _select_prime(self):
        items_by_url = {item.url_name: item for item in self.items}
        for row in range(self.table.rowCount()):
            url = self.table.verticalHeaderItem(row).text()
            item = items_by_url.get(url)
            display_name = item.display_name if item is not None else ""
            self.table.cellWidget(row, 0).setChecked(_is_prime_item(display_name, url))
        self._update_selection_feedback()

    def _select_non_prime(self):
        items_by_url = {item.url_name: item for item in self.items}
        for row in range(self.table.rowCount()):
            url = self.table.verticalHeaderItem(row).text()
            item = items_by_url.get(url)
            display_name = item.display_name if item is not None else ""
            self.table.cellWidget(row, 0).setChecked(not _is_prime_item(display_name, url))
        self._update_selection_feedback()

    def _update_selection_feedback(self, _checked: bool = False):
        if not hasattr(self, "selection_feedback"):
            return
        selected = sum(
            bool(self.table.cellWidget(row, 0).isChecked())
            for row in range(self.table.rowCount())
        )
        total = self.table.rowCount()
        self.selection_feedback.setText(f"{selected} of {total} selected")

    def _select_unlisted(self):
        for row in range(self.table.rowCount()):
            url = self.table.verticalHeaderItem(row).text()
            is_unlisted = url not in self.existing_listing_map
            self.table.cellWidget(row, 0).setChecked(is_unlisted)
            action = self.table.cellWidget(row, 8 if self.is_reward_queue_review else 7)
            index = self._action_index(action, "UPDATE")
            if is_unlisted and index >= 0:
                action.setCurrentIndex(index)

    @staticmethod
    def _action_index(combo, action_text: str) -> int:
        """Find an action by its stored value (the reward review shows 'List' for UPDATE)."""
        index = combo.findData(action_text)
        return index if index >= 0 else combo.findText(action_text)

    def _row_action(self, row: int) -> str:
        combo = self.table.cellWidget(row, 8 if self.is_reward_queue_review else 7)
        data = combo.currentData()
        return str(data) if data else combo.currentText()

    def _tick_dont_list(self, rows):
        """Reward review: mark rows as 'Don't list' (kept in the Item List, never posted)."""
        for row in rows:
            box = self.table.cellWidget(row, 9)
            if box is not None and box.isEnabled():
                box.setChecked(True)

    def _tick_dont_list_for_selected(self):
        rows = [row for row in range(self.table.rowCount()) if self.table.cellWidget(row, 0).isChecked()]
        self._tick_dont_list(rows)

    def _set_all_actions(self, action_text: str):
        for row in range(self.table.rowCount()):
            action = self.table.cellWidget(row, 8 if self.is_reward_queue_review else 7)
            index = self._action_index(action, action_text)
            if index >= 0:
                action.setCurrentIndex(index)
                if action_text in {"UPDATE", "DELETE"}:
                    self.table.cellWidget(row, 0).setChecked(True)
                    if self.is_reward_queue_review:
                        self.table.cellWidget(row, 9).setChecked(False)
            elif action_text == "DELETE":
                self.table.cellWidget(row, 0).setChecked(False)

    def _confirm(self):
        by_url = {item.url_name: item for item in self.items}
        selected: list[InventoryItem] = []
        delete_count = 0
        for row in range(self.table.rowCount()):
            if self.is_reward_queue_review and self.table.cellWidget(row, 9).isChecked():
                # "Skip listing" ticked: keep it in the Item List, never post it, and clear it from the queue.
                skip_url = self.table.verticalHeaderItem(row).text()
                reward = next((r for r in self.queued_reward_rows if r.get("url_name") == skip_url), None)
                if reward is not None:
                    self.removed_queued_rewards[skip_url] = reward
                continue
            use = self.table.cellWidget(row, 0).isChecked()
            action = self._row_action(row)
            if not use or action not in {"UPDATE", "DELETE"}:
                continue
            url = self.table.verticalHeaderItem(row).text()
            item = by_url[url]
            item._listing_action = action
            item.quantity = self.table.cellWidget(row, 3 if self.is_reward_queue_review else 2).value()
            item._override_price = self.table.cellWidget(row, 7 if self.is_reward_queue_review else 6).value()
            existing = self.existing_listing_map.get(url)
            if existing:
                item._existing_order_id = existing.order_id
                item._item_id = existing.item_id
            if action == "DELETE":
                delete_count += 1
            selected.append(item)
        if delete_count:
            answer = QMessageBox.question(
                self,
                "Delete selected listings?",
                f"This will permanently delete {delete_count} selected warframe.market sell listing(s). Continue?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        if self.compact and self.items:
            add_to_list = bool(self.add_to_list_box is not None and self.add_to_list_box.isChecked())
            item = self.items[0]
            item._add_to_item_list = add_to_list
            if add_to_list and item not in selected and self.table.rowCount():
                # Add only: keep the item in the list without touching warframe.market.
                item._listing_action = "SKIP"
                item.quantity = self.table.cellWidget(0, 2).value()
                selected.append(item)
        self.selected_items = selected
        self.accept()


class SavedDucatDialog(QDialog):
    def __init__(self, rows: list[dict], title: str = "Saved for ducats"):
        super().__init__()
        self.setWindowTitle(title)
        self.resize(760, 360)
        layout = QVBoxLayout(self)
        heading = QLabel(title)
        heading.setObjectName("Title")
        layout.addWidget(heading)
        note = QLabel("These items were not opened for one-by-one listing because their market value is at or below your ducat bulk value.")
        note.setObjectName("Muted")
        note.setWordWrap(True)
        layout.addWidget(note)

        table = QTableWidget(0, 5)
        table.setHorizontalHeaderLabels(["Item", "Ducats", "Lowest", "Bulk value", "Action"])
        table.setAlternatingRowColors(True)
        _prepare_table(table, [320, 80, 80, 100, 120])
        layout.addWidget(table)

        for item in rows:
            row = table.rowCount()
            table.insertRow(row)
            table.setItem(row, 0, _table_item(str(item.get("display_name", ""))))
            table.setItem(row, 1, _table_item(f"{item.get('ducats', '?')}d"))
            table.setItem(row, 2, _table_item(f"{item.get('lowest', '?')}p"))
            table.setItem(row, 3, _table_item(f"{item.get('bulk_value', '?')}p"))
            table.setItem(row, 4, _table_item("SAVEDUCAT"))

        footer = QHBoxLayout()
        close = _button("Close", C_GREEN, "white")
        close.clicked.connect(self.accept)
        footer.addStretch()
        footer.addWidget(close)
        layout.addLayout(footer)


class ChatMessagesDialog(QDialog):
    def __init__(
        self,
        messages: list[str],
        on_changed: Callable[[list[str]], None],
        on_copy: Callable[[str, str, str], bool],
        chat_name: str = "Trade",
        parent=None,
    ):
        super().__init__(parent)
        self.messages = [str(message) for message in messages]
        if not self.messages:
            self.messages = [""]
        self.on_changed = on_changed
        self.on_copy = on_copy
        self.chat_name = str(chat_name)
        self.editors: list[CopyOnClickTextEdit] = []
        self.setWindowTitle(f"{self.chat_name} Chat")
        available = self.screen().availableGeometry() if self.screen() is not None else None
        if available is None:
            dialog_width, dialog_height = 1060, 740
        else:
            dialog_width = max(720, min(1060, available.width() - 64))
            dialog_height = max(560, available.height() - 48)
        self.resize(dialog_width, dialog_height)
        self.setMinimumSize(min(860, dialog_width), min(620, dialog_height))
        self._maximum_dialog_height = available.height() - 32 if available is not None else dialog_height
        self._base_dialog_height = dialog_height

        layout = QVBoxLayout(self)
        title = QLabel(f"{self.chat_name} Chat")
        title.setObjectName("Title")
        layout.addWidget(title)

        note = QLabel(f"Write reusable {self.chat_name.lower()}-chat messages here. Edits save automatically. Use a message's copy button to copy it.")
        note.setObjectName("Muted")
        note.setWordWrap(True)
        layout.addWidget(note)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.content = QWidget()
        self.content.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.message_layout = QVBoxLayout(self.content)
        self.message_layout.setContentsMargins(0, 0, 0, 0)
        self.message_layout.setSpacing(10)
        self.scroll.setWidget(self.content)
        layout.addWidget(self.scroll, 1)

        footer = QHBoxLayout()
        add = _button("Add chatbox", C_BLUE, "white")
        add.clicked.connect(self._add_message)
        close = _button("Close", C_BG3)
        close.clicked.connect(self.accept)
        footer.addWidget(add)
        footer.addStretch()
        footer.addWidget(close)
        layout.addLayout(footer)

        self._rebuild()

    def _rebuild(self):
        while self.message_layout.count():
            item = self.message_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self.editors = []
        for index, message in enumerate(self.messages):
            self._add_row(index, message)
        self.message_layout.addStretch()

    def _add_row(self, index: int, message: str):
        frame = QFrame()
        frame.setObjectName("Panel")
        row_layout = QVBoxLayout(frame)
        row_layout.setContentsMargins(10, 10, 10, 10)
        row_layout.setSpacing(6)

        header = QHBoxLayout()
        label = QLabel(f"Chatbox {index + 1}")
        label.setObjectName("Title")
        copy = _button("💬 Copy", C_GREEN, "white")
        delete = _button("Delete", C_RED, "white")
        copy.clicked.connect(lambda _checked=False, i=index: self._copy_message(i))
        delete.clicked.connect(lambda _checked=False, i=index: self._delete_message(i))
        header.addWidget(label)
        header.addStretch()
        header.addWidget(copy)
        header.addWidget(delete)
        row_layout.addLayout(header)

        editor = CopyOnClickTextEdit()
        editor.setPlainText(message)
        editor.setMinimumHeight(0)
        editor.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        editor.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        editor.textChanged.connect(lambda e=editor: self._resize_editor(e))
        editor.textChanged.connect(lambda i=index, e=editor: self._update_message(i, e.toPlainText()))
        self.editors.append(editor)
        row_layout.addWidget(editor)
        self.message_layout.addWidget(frame)
        self._resize_editor(editor)

    @staticmethod
    def _resize_editor(editor: CopyOnClickTextEdit):
        document = editor.document()
        document.setTextWidth(max(1, editor.viewport().width()))
        line_height = editor.fontMetrics().lineSpacing()
        line_count = max(3, int(document.size().height() / line_height + 0.5))
        margins = editor.contentsMargins()
        padding = 14
        editor.setFixedHeight(line_count * line_height + margins.top() + margins.bottom() + padding)

    def _update_message(self, index: int, text: str):
        if index < 0 or index >= len(self.messages):
            return
        self.messages[index] = text
        self.on_changed(list(self.messages))

    def _copy_message(self, index: int):
        if index < 0 or index >= len(self.messages):
            self.on_copy("", f"{self.chat_name} chat copied.", f"No {self.chat_name.lower()}-chat message to copy.")
            return
        self.on_copy(
            self.messages[index],
            f"{self.chat_name} chat {index + 1} copied to clipboard.",
            f"{self.chat_name} chat {index + 1} is empty.",
        )

    def _add_message(self):
        self.messages.append("")
        self.on_changed(list(self.messages))
        self._rebuild()
        self._grow_for_chatbox()

    def _grow_for_chatbox(self):
        if len(self.messages) <= 1:
            return
        row = self.message_layout.itemAt(self.message_layout.count() - 2)
        row_widget = row.widget() if row is not None else None
        if row_widget is None:
            return
        required_height = self.height() + row_widget.sizeHint().height() + self.message_layout.spacing()
        target_height = min(self._maximum_dialog_height, max(self._base_dialog_height, required_height))
        if target_height > self.height():
            self.resize(self.width(), target_height)

    def _delete_message(self, index: int):
        if index < 0 or index >= len(self.messages):
            return
        del self.messages[index]
        if not self.messages:
            self.messages.append("")
        self.on_changed(list(self.messages))
        self._rebuild()


class TokenDialog(QDialog):
    message_ready = Signal(str)

    def __init__(
        self,
        on_save_token: Callable[[str], str],
    ):
        super().__init__()
        self.on_save_token = on_save_token
        self.setWindowTitle("warframe.market Login")
        self.resize(620, 360)
        layout = QVBoxLayout(self)
        title = QLabel("warframe.market login token")
        title.setObjectName("Title")
        layout.addWidget(title)
        auto_btn = _button("Get token automatically", C_GREEN, "white")
        auto_btn.setToolTip("Sign in on warframe.market and let Parallel pick up the token for you.")
        auto_btn.clicked.connect(self._get_token_auto)
        layout.addWidget(auto_btn)
        help_btn = _button("How to extract JWT?", C_BG3, C_GOLD)
        help_btn.clicked.connect(self._show_help)
        layout.addWidget(help_btn)
        self.status = QLabel(
            "Paste only the warframe.market JWT cookie value. Accepted formats: JWT=eyJ... or eyJ... "
            "Do not paste your whole cookie list."
        )
        self.status.setObjectName("Muted")
        self.status.setWordWrap(True)
        self.message_ready.connect(self._handle_message)
        layout.addWidget(self.status)
        self.token = QTextEdit()
        self.token.setPlaceholderText("Paste JWT cookie value here")
        layout.addWidget(self.token)
        row = QHBoxLayout()
        save = _button("Save pasted JWT", C_GREEN, "white")
        save.clicked.connect(self._save)
        row.addWidget(save)
        layout.addLayout(row)

    def _run(self, fn: Callable[[], str]):
        self.status.setText("Working...")

        def worker():
            try:
                msg = fn()
            except Exception as e:
                msg = f"ERROR: {e}"
            self.message_ready.emit(msg)

        threading.Thread(target=worker, daemon=True).start()

    def _save(self):
        self._run(lambda: self.on_save_token(self.token.toPlainText()))

    def _get_token_auto(self):
        """Sign-in window (or clipboard helper); the captured token then takes the normal save path."""
        import token_capture

        def adopt_token():
            # The capture dialog already saved the token; pass it through the usual
            # callback so the market connection and the status line update too.
            self._run(lambda: self.on_save_token(str(getattr(config, "WFM_TOKEN", ""))))

        dialog = token_capture.open_best_dialog(self, on_success=adopt_token)
        if dialog is None:
            QMessageBox.information(self, "Get token automatically", "This helper is not available. Use the manual steps below.")
            return
        dialog.exec()

    def _handle_message(self, message: str):
        self.status.setText(message)
        if message.startswith("Token saved and authenticated"):
            QTimer.singleShot(800, self.accept)

    def _show_help(self):
        QMessageBox.information(
            self,
            "How to extract JWT",
            "1. Open warframe.market in your browser and log in.\n"
            "2. Press F12 to open Developer Tools.\n"
            "3. Open the Network tab.\n"
            "4. Filter by Fetch/XHR.\n"
            "5. Update one of your market listings or refresh your profile/listings.\n"
            "6. Click the request to api.warframe.market.\n"
            "7. Open Headers.\n"
            "8. Find Request Headers -> Cookie.\n"
            "9. Copy only the JWT value. You may paste either JWT=eyJ... or just eyJ...\n\n"
            "Do not share this token. It acts like a login session.",
        )


class SettingsDialog(QDialog):
    ocr_pack_install_finished = Signal(str, str, bool)
    item_list_refreshed = Signal(str)

    COLOR_OPTIONS = [
        ("Window background", ("Background",), "Main app and dialog background."),
        ("Panels and tables", ("Panel", "Header"), "Tables, grouped panels, and table headers."),
        ("Inputs and controls", ("Control",), "Text boxes, dropdowns, small buttons, and inputs."),
        ("Accent / headings", ("Accent", "Accent hover"), "Gold titles, section labels, and emphasis."),
        ("Main text", ("Text",), "Normal readable text."),
        ("Secondary text", ("Muted text",), "Muted helper/status text."),
        ("Success buttons", ("Success",), "Positive actions such as update/list/save."),
        ("Danger buttons", ("Danger",), "Delete/cancel/destructive actions."),
        ("Info buttons", ("Info",), "Scan/refresh/action buttons."),
    ]

    HOTKEY_FIELDS = [
        ("Select one item (snip)", "HOTKEY_SCAN"),
        ("Inventory scan (6x3)", "HOTKEY_INVENTORY_SCAN"),
        ("Inventory scan (bottom 6)", "HOTKEY_INVENTORY_BOTTOM_SCAN"),
        ("Arcane scan (counts)", "HOTKEY_ARCANE_SCAN"),
        ("Trade monitor", "HOTKEY_TRADE_MONITOR"),
        ("Account manager", "HOTKEY_ACCOUNT_UI"),
        ("Reward price check", "HOTKEY_REWARD_SCAN"),
        ("Load / unload OCRs", "HOTKEY_OCR_WARMUP"),
        ("Quit app", "HOTKEY_QUIT"),
    ]

    OCR_FIELDS = [
        ("Single item scan", "single_scan"),
        ("Inventory scan (6x3)", "inventory_6x3"),
        ("Inventory scan (bottom 6)", "inventory_bottom6"),
        ("Trade monitor", "trade_monitor"),
        ("Reward prices / Live Reward Overlay", "reward_prices"),
    ]

    OCR_ENGINE_LABELS = [
        ("RapidOCR", "rapidocr"),
        ("PaddleOCR", "paddleocr"),
    ]

    def __init__(
        self,
        parent=None,
        on_hotkeys_changed: Callable[[], None] | None = None,
        on_ocr_changed: Callable[[], None] | None = None,
        on_save_settings_token: Callable[[str], str] | None = None,
    ):
        super().__init__(parent)
        self.on_hotkeys_changed = on_hotkeys_changed
        self.on_ocr_changed = on_ocr_changed
        self.on_save_settings_token = on_save_settings_token or (lambda _token: "")
        self.setWindowTitle("Settings")
        available = self.screen().availableGeometry() if self.screen() is not None else None
        if available is None:
            dialog_width, dialog_height = 1060, 740
        else:
            dialog_width = max(720, min(1060, available.width() - 64))
            dialog_height = max(560, min(740, available.height() - 80))
        self.resize(dialog_width, dialog_height)
        self.setMinimumSize(min(860, dialog_width), min(620, dialog_height))
        self._initial_wfm_token = str(getattr(config, "WFM_TOKEN", "") or "").strip()
        self.color_buttons: dict[str, QPushButton] = {}
        self.hotkey_boxes: dict[str, QComboBox] = {}
        self.ocr_pack_labels: dict[str, QLabel] = {}
        self.ducat_spins: dict[int, NumberEditor] = {}
        self._pending = self._snapshot_settings()
        self._initial_hotkeys = dict(self._pending["hotkeys"])
        self._initial_ocr_engines = dict(self._pending["ocr_engines"])
        self._initial_ocr_fallback = (
            bool(self._pending["ocr_fallback_enabled"]),
            str(self._pending["ocr_fallback_engine"]).strip().lower(),
            int(self._pending["ocr_fallback_min_score"]),
        )
        self.ocr_pack_install_finished.connect(self._finish_ocr_pack_install)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.setSpacing(8)

        tabs = QTabWidget()
        tabs.setObjectName("SettingsTabs")
        tabs.setUsesScrollButtons(True)
        tabs.setStyleSheet(
            "QTabBar::tab { min-width: 72px; padding: 8px 10px; }"
        )
        outer.addWidget(tabs)

        def make_tab(label: str) -> QVBoxLayout:
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.NoFrame)
            content = QWidget()
            layout = QVBoxLayout(content)
            layout.setContentsMargins(12, 12, 12, 12)
            layout.setSpacing(10)
            scroll.setWidget(content)
            short_labels = {
                "Notifications": "Alerts",
                "Parallel Visual": "Visuals",
                "Ducat saver": "Ducats",
            }
            index = tabs.addTab(scroll, short_labels.get(label, label))
            tabs.setTabToolTip(index, label)
            return layout

        ui_layout = make_tab("UI Appearance")
        title = QLabel("UI Appearance")
        title.setObjectName("Title")
        ui_layout.addWidget(title)

        font_grid = QGridLayout()
        font_grid.setColumnStretch(1, 1)
        font_grid.addWidget(QLabel("Font:"), 0, 0)
        self.font_combo = QFontComboBox()
        self.font_combo.setCurrentFont(QFont(self._pending["ui_font_family"]))
        self.font_combo.currentFontChanged.connect(self._set_font)
        font_grid.addWidget(self.font_combo, 0, 1)
        font_grid.addWidget(QLabel("Size:"), 0, 2)
        self.font_size = NumberEditor(9, 24, int(self._pending["ui_font_size"]))
        self.font_size.valueChanged.connect(self._set_font_size)
        font_grid.addWidget(self.font_size, 0, 3)
        font_grid.addWidget(QLabel("Text center:"), 1, 0)
        self.table_alignment = QComboBox()
        self.table_alignment.addItem("Left", "left")
        self.table_alignment.addItem("Center", "center")
        self.table_alignment.addItem("Right", "right")
        current_alignment = str(self._pending["ui_table_text_alignment"]).strip().lower()
        if current_alignment not in ("left", "center", "right"):
            current_alignment = "left"
        self.table_alignment.setCurrentText(current_alignment.title())
        self.table_alignment.currentIndexChanged.connect(
            lambda _index: self._set_table_text_alignment(self.table_alignment.currentData())
        )
        font_grid.addWidget(self.table_alignment, 1, 1)
        ui_layout.addLayout(font_grid)
        font_note = QLabel("You can use any font installed on your computer.")
        font_note.setObjectName("Muted")
        font_note.setWordWrap(True)
        ui_layout.addWidget(font_note)
        log_title = QLabel("Troubleshooting")
        log_title.setObjectName("Title")
        ui_layout.addWidget(log_title)
        self.log_viewing = _StyledCheckBox("Enable log viewing")
        dashboard_log = getattr(parent, "log_check", None)
        if dashboard_log is None:
            self.log_viewing.setEnabled(False)
        else:
            self.log_viewing.setChecked(dashboard_log.isChecked())
            self.log_viewing.toggled.connect(dashboard_log.setChecked)
        ui_layout.addWidget(self.log_viewing)
        log_note = QLabel("Opens a window with Parallel's activity log. Only needed when sending a bug report.")
        log_note.setObjectName("Muted")
        log_note.setWordWrap(True)
        ui_layout.addWidget(log_note)

        account_layout = make_tab("Account")
        account_title = QLabel("Account")
        account_title.setObjectName("Title")
        account_layout.addWidget(account_title)
        account_grid = QGridLayout()
        account_grid.setColumnStretch(1, 1)
        account_grid.addWidget(QLabel("Warframe name:"), 0, 0)
        self.ingame_name = QLineEdit(str(self._pending["wfm_ingame_name"]))
        self.ingame_name.setPlaceholderText("Your exact in-game name; used by trade and reward scanners")
        self.ingame_name.editingFinished.connect(self._set_ingame_name)
        account_grid.addWidget(self.ingame_name, 0, 1)
        account_grid.addWidget(QLabel("Backup JWT token:"), 1, 0)
        token_box = QHBoxLayout()
        self.wfm_token = QLineEdit(str(self._pending["wfm_token"]))
        self.wfm_token.setEchoMode(QLineEdit.EchoMode.Password)
        self.wfm_token.setPlaceholderText("JWT=eyJ... or eyJ...")
        self.wfm_token.editingFinished.connect(self._set_wfm_token)
        token_box.addWidget(self.wfm_token, 1)
        self.show_token = _StyledCheckBox("Show token")
        self.show_token.toggled.connect(self._toggle_token_visibility)
        token_box.addWidget(self.show_token)
        account_grid.addLayout(token_box, 1, 1)
        token_note = QLabel(f"Stored in {config.ENV_PATH}. Hidden here to avoid accidental screenshots. Token backups are private credentials; never share them.")
        token_note.setObjectName("Muted")
        token_note.setWordWrap(True)
        account_grid.addWidget(token_note, 2, 1)
        backup_row = QHBoxLayout()
        export_backup = _button("Export settings/token backup", C_BLUE, "white")
        import_backup = _button("Import settings/token backup", C_BG3, C_TEXT)
        export_backup.clicked.connect(self._export_backup)
        import_backup.clicked.connect(self._import_backup)
        backup_row.addWidget(export_backup)
        backup_row.addWidget(import_backup)
        account_grid.addLayout(backup_row, 3, 1)
        full_row = QHBoxLayout()
        full_backup = _button("Back up everything (items, sales, lists)", C_BLUE, "white")
        full_restore = _button("Restore everything from backup", C_BG3, C_TEXT)
        full_backup.setToolTip("One file with what you own, your listings, your sales log, mastery list, arcanes and settings. The token is not included.")
        full_backup.clicked.connect(self._full_backup)
        full_restore.clicked.connect(self._full_restore)
        full_row.addWidget(full_backup)
        full_row.addWidget(full_restore)
        account_grid.addLayout(full_row, 4, 1)
        auto_note = QLabel("A backup is also made automatically about once a day and the last 10 are kept in the backups folder of your data folder.")
        auto_note.setObjectName("Muted")
        auto_note.setWordWrap(True)
        account_grid.addWidget(auto_note, 5, 1)
        account_layout.addLayout(account_grid)

        account_layout.addStretch()

        pricing_layout = make_tab("Pricing")
        pricing_title = QLabel("Pricing")
        pricing_title.setObjectName("Title")
        pricing_layout.addWidget(pricing_title)
        pricing_grid = QGridLayout()
        pricing_grid.setColumnStretch(1, 1)
        pricing_grid.addWidget(QLabel("Minimum platinum per listing:"), 0, 0)
        self.min_listing_price = NumberEditor(
            1,
            999,
            int(self._pending["min_listing_price"]),
        )
        self.min_listing_price.valueChanged.connect(self._set_min_listing_price)
        pricing_grid.addWidget(self.min_listing_price, 0, 1)
        pricing_layout.addLayout(pricing_grid)
        pricing_note = QLabel("Parallel will never price a listing below this platinum amount.")
        pricing_note.setObjectName("Muted")
        pricing_note.setWordWrap(True)
        pricing_layout.addWidget(pricing_note)
        pricing_layout.addStretch()

        ocr_layout = make_tab("OCR")
        ocr_title = QLabel("OCR")
        ocr_title.setObjectName("Title")
        ocr_layout.addWidget(ocr_title)
        ocr_note = QLabel(
            "Choose one OCR engine for all scans. RapidOCR is the default and is bundled. PaddleOCR is an optional install."
        )
        ocr_note.setObjectName("Muted")
        ocr_note.setWordWrap(True)
        ocr_layout.addWidget(ocr_note)
        ocr_help = _button("OCR Information Help", C_BG3, C_TEXT)
        ocr_help.clicked.connect(self._show_ocr_information_help)
        ocr_layout.addWidget(ocr_help, 0, Qt.AlignLeft)
        ocr_grid = QGridLayout()
        ocr_grid.setColumnStretch(1, 1)
        label_by_value = {value: label for label, value in self.OCR_ENGINE_LABELS}
        engine_by_context = dict(self._pending["ocr_engines"])
        self.ocr_backend = QComboBox()
        for engine_label, engine_value in self.OCR_ENGINE_LABELS:
            self.ocr_backend.addItem(engine_label, engine_value)
        self._set_combo_data(self.ocr_backend, self._ocr_selection_for_contexts(engine_by_context))
        self.ocr_backend.currentIndexChanged.connect(self._set_all_ocr_engines)
        ocr_grid.addWidget(QLabel("OCR engine:"), 0, 0)
        ocr_grid.addWidget(self.ocr_backend, 0, 1)
        recommended_label = QLabel("RapidOCR is ready to use. Install PaddleOCR below before selecting it.")
        recommended_label.setWordWrap(True)
        recommended_label.setObjectName("Muted")
        ocr_grid.addWidget(recommended_label, 0, 2)
        ocr_layout.addLayout(ocr_grid)

        aliases_title = QLabel("My name corrections")
        aliases_title.setObjectName("Title")
        ocr_layout.addWidget(aliases_title)
        self.name_alias_account = QLabel()
        self.name_alias_account.setWordWrap(True)
        ocr_layout.addWidget(self.name_alias_account)
        aliases_note = QLabel(
            "Add known OCR spellings of your name, one per line (up to 20). "
            "Trade and reward scans accept these exact spellings, ignoring letter case. "
            "Corrections are saved separately for each Warframe account."
        )
        aliases_note.setObjectName("Muted")
        aliases_note.setWordWrap(True)
        ocr_layout.addWidget(aliases_note)
        self.name_aliases = QTextEdit()
        self.name_aliases.setAcceptRichText(False)
        self.name_aliases.setFixedHeight(96)
        self.name_aliases.setAccessibleName("Accepted OCR spellings of my name")
        self.name_aliases.setPlaceholderText("Use this settings menu to correct OCR results if needed.\nEnter one accepted spelling of your name per line.")
        self.name_aliases.setToolTip("Enter complete spellings, up to 64 characters each. Leave empty to use only your real name.")
        ocr_layout.addWidget(self.name_aliases)
        self._load_name_alias_editor()
        self.ingame_name.textChanged.connect(self._on_alias_account_changed)

        fallback_title = QLabel("Fallback")
        fallback_title.setObjectName("Title")
        ocr_layout.addWidget(fallback_title)
        fallback_grid = QGridLayout()
        fallback_grid.setColumnStretch(1, 1)
        self.ocr_fallback_enabled = _StyledCheckBox("Retry missed inventory cells with another OCR (slower)")
        self.ocr_fallback_enabled.setChecked(bool(self._pending["ocr_fallback_enabled"]))
        self.ocr_fallback_enabled.toggled.connect(self._set_ocr_fallback_enabled)
        fallback_grid.addWidget(self.ocr_fallback_enabled, 0, 0, 1, 3)
        fallback_grid.addWidget(QLabel("Fallback OCR:"), 1, 0)
        self.ocr_fallback_engine = QComboBox()
        for engine_label, engine_value in self.OCR_ENGINE_LABELS:
            self.ocr_fallback_engine.addItem(engine_label, engine_value)
        current_fallback = str(self._pending["ocr_fallback_engine"]).strip().lower()
        self.ocr_fallback_engine.setCurrentText(label_by_value.get(current_fallback, "RapidOCR"))
        self.ocr_fallback_engine.currentIndexChanged.connect(
            lambda _index: self._set_ocr_fallback_engine(self.ocr_fallback_engine.currentData())
        )
        fallback_grid.addWidget(self.ocr_fallback_engine, 1, 1)
        fallback_grid.addWidget(QLabel("Only accept fallback score ≥"), 2, 0)
        self.ocr_fallback_score = NumberEditor(
            0,
            100,
            int(self._pending["ocr_fallback_min_score"]),
        )
        self.ocr_fallback_score.valueChanged.connect(self._set_ocr_fallback_min_score)
        fallback_grid.addWidget(self.ocr_fallback_score, 2, 1)
        ocr_layout.addLayout(fallback_grid)

        packs_title = QLabel("Optional OCR packs")
        packs_title.setObjectName("Title")
        ocr_layout.addWidget(packs_title)
        packs_note = QLabel(
            f"RapidOCR is bundled. PaddleOCR is optional. Install / Repair saves packs under {config.OCR_PACKS_DIR}\\<backend>. Test checks model loading and inference, not screenshot accuracy."
        )
        packs_note.setObjectName("Muted")
        packs_note.setWordWrap(True)
        ocr_layout.addWidget(packs_note)
        pack_grid = QGridLayout()
        pack_grid.setColumnStretch(1, 1)
        pack_info = {
            "rapidocr": ("RapidOCR", "RapidOCR 3.9.2 / PP-OCRv6 small, bundled for fast scanning."),
            "paddleocr": ("PaddleOCR", "PaddleOCR 3.7.0 / PaddlePaddle 3.3.1, optional; install separately."),
        }
        for row_idx, (backend, (label, description)) in enumerate(pack_info.items()):
            grid_row = row_idx * 2
            pack_grid.addWidget(QLabel(label), grid_row, 0)
            status = QLabel("")
            status.setObjectName("Muted")
            self.ocr_pack_labels[backend] = status
            pack_grid.addWidget(status, grid_row, 1)
            install = _button("Install / Repair", C_BLUE, "white")
            install.clicked.connect(lambda _checked=False, b=backend: self._install_ocr_pack(b))
            folder = _button("Open folder", C_BG3, C_TEXT)
            folder.clicked.connect(lambda _checked=False, b=backend: self._open_ocr_pack_folder(b))
            pack_grid.addWidget(install, grid_row, 2)
            pack_grid.addWidget(folder, grid_row, 3)
            test = _button("Test", C_BG3, C_TEXT)
            test.clicked.connect(lambda _checked=False, b=backend: self._test_ocr_pack(b))
            pack_grid.addWidget(test, grid_row, 4)
            desc = QLabel(description)
            desc.setObjectName("Muted")
            desc.setWordWrap(True)
            pack_grid.addWidget(desc, grid_row + 1, 1, 1, 3)
        ocr_layout.addLayout(pack_grid)
        self._refresh_ocr_pack_status()

        items_title = QLabel("Market item names")
        items_title.setObjectName("Title")
        ocr_layout.addWidget(items_title)
        items_note = QLabel(
            "Scans match what they read against warframe.market's item list. Parallel refreshes it "
            "by itself once a day; update it now if a new item or Prime part is not being recognised."
        )
        items_note.setObjectName("Muted")
        items_note.setWordWrap(True)
        ocr_layout.addWidget(items_note)
        items_row = QHBoxLayout()
        self.item_list_status = QLabel("")
        self.item_list_status.setObjectName("Muted")
        items_row.addWidget(self.item_list_status, 1)
        self.item_list_button = _button("Update item names now", C_BLUE, "white")
        self.item_list_button.clicked.connect(self._update_item_list)
        items_row.addWidget(self.item_list_button)
        ocr_layout.addLayout(items_row)
        self.item_list_refreshed.connect(self._finish_item_list_update)
        self._show_item_list_status()
        ocr_layout.addStretch()

        notify_layout = make_tab("Notifications")
        notify_title = QLabel("Notifications")
        notify_title.setObjectName("Title")
        notify_layout.addWidget(notify_title)

        notify_grid = QGridLayout()
        notify_grid.setColumnStretch(2, 1)
        self.sound_check = _StyledCheckBox("Sound alerts")
        self.sound_check.setChecked(bool(self._pending["alert_sound_enabled"]))
        self.sound_check.toggled.connect(self._set_sound_enabled)
        notify_grid.addWidget(self.sound_check, 0, 0)
        notify_grid.addWidget(QLabel("Sound:"), 0, 1)
        self.sound_style = QComboBox()
        self.sound_style.addItems(["Random", *generated_styles(), "Custom File"])
        self.sound_style.setCurrentText(str(self._pending["alert_sound_style"]))
        self.sound_style.currentTextChanged.connect(self._set_sound_style)
        notify_grid.addWidget(self.sound_style, 0, 2)
        custom_sound = _button("Sound file", C_BG3, C_TEXT)
        custom_sound.clicked.connect(self._pick_custom_sound)
        notify_grid.addWidget(custom_sound, 0, 3)
        preview_sound = _button("Preview", C_BG3, C_TEXT)
        preview_sound.clicked.connect(self._preview_sound)
        notify_grid.addWidget(preview_sound, 0, 4)
        notify_grid.addWidget(QLabel("Volume:"), 0, 5)
        self.sound_volume = QSlider(Qt.Horizontal)
        self.sound_volume.setRange(0, 100)
        self.sound_volume.setFixedWidth(100)
        self.sound_volume.setValue(int(float(self._pending["alert_sound_volume"]) * 100))
        self.sound_volume.valueChanged.connect(lambda value: self._set_sound_volume(value / 100))
        notify_grid.addWidget(self.sound_volume, 0, 6)

        self.visual_check = _StyledCheckBox("Visual notifications")
        self.visual_check.setChecked(bool(self._pending["visual_notifications_enabled"]))
        self.visual_check.toggled.connect(self._set_visual_notifications)
        notify_grid.addWidget(self.visual_check, 1, 0)
        notify_grid.addWidget(QLabel("Corner:"), 1, 1)
        self.corner_combo = QComboBox()
        self.corner_combo.addItems(["top_left", "top_right", "bottom_left", "bottom_right"])
        self.corner_combo.setCurrentText(str(self._pending["notification_corner"]))
        self.corner_combo.currentTextChanged.connect(self._set_notification_corner)
        notify_grid.addWidget(self.corner_combo, 1, 2)
        notify_grid.addWidget(QLabel("Reward screen ownership:"), 2, 0)
        self.reward_owned_combo = QComboBox()
        self.reward_owned_combo.addItem("Tags on each card: plat, ducats, number, set (recommended)", "cards")
        self.reward_owned_combo.addItem("One ranked list in the top-left corner", "panel")
        self.reward_owned_combo.addItem("Own 2/4 beside the price", "inline")
        self.reward_owned_combo.addItem("Set parts listed under each reward", "list")
        self._set_combo_data(self.reward_owned_combo, str(self._pending.get("reward_owned_style", "inline")))
        self.reward_owned_combo.currentIndexChanged.connect(
            lambda _i: self._pending.__setitem__(
                "reward_owned_style", str(self.reward_owned_combo.currentData() or "inline")
            )
        )
        notify_grid.addWidget(self.reward_owned_combo, 2, 1, 1, 2)
        notify_grid.addWidget(QLabel("Rank rewards by:"), 3, 0)
        self.reward_rank_combo = QComboBox()
        self.reward_rank_combo.addItem("Platinum", "plat")
        self.reward_rank_combo.addItem("Ducats", "ducats")
        self._set_combo_data(self.reward_rank_combo, str(self._pending.get("reward_rank_by", "plat")))
        self.reward_rank_combo.currentIndexChanged.connect(
            lambda _i: self._pending.__setitem__("reward_rank_by", str(self.reward_rank_combo.currentData() or "plat"))
        )
        notify_grid.addWidget(self.reward_rank_combo, 3, 1, 1, 2)
        self.overlay_check = _StyledCheckBox("Progress overlay (dots over the game)")
        self.overlay_check.setChecked(bool(self._pending.get("step_overlay_enabled", True)))
        self.overlay_check.setToolTip(
            "A small pill that lights one dot per step while Void Fissure Scanning is on."
        )
        notify_grid.addWidget(self.overlay_check, 4, 0)
        notify_grid.addWidget(QLabel("Overlay corner:"), 4, 1)
        self.overlay_corner_combo = QComboBox()
        self.overlay_corner_combo.addItems(["top_left", "top_right", "bottom_left", "bottom_right"])
        self.overlay_corner_combo.setCurrentText(str(self._pending.get("step_overlay_corner", "top_right")))
        notify_grid.addWidget(self.overlay_corner_combo, 4, 2)
        self.overlay_labels_check = _StyledCheckBox("Words beside the dots")
        self.overlay_labels_check.setChecked(bool(self._pending.get("step_overlay_labels", True)))
        notify_grid.addWidget(self.overlay_labels_check, 5, 0)
        notify_grid.addWidget(QLabel("Hide after (seconds):"), 5, 1)
        self.overlay_hide_spin = QSpinBox()
        self.overlay_hide_spin.setRange(0, 120)
        self.overlay_hide_spin.setSpecialValueText("Stay visible")
        self.overlay_hide_spin.setValue(int(self._pending.get("step_overlay_hide_seconds", 0)))
        notify_grid.addWidget(self.overlay_hide_spin, 5, 2)
        notify_layout.addLayout(notify_grid)
        notify_layout.addStretch()

        assistant_layout = make_tab("Parallel Visual")
        assistant_title = QLabel("Parallel Visual")
        assistant_title.setObjectName("Title")
        assistant_layout.addWidget(assistant_title)
        assistant_note = QLabel(
            "Controls whether Parallel character pictures appear beside visual notifications."
        )
        assistant_note.setObjectName("Muted")
        assistant_note.setWordWrap(True)
        assistant_layout.addWidget(assistant_note)
        self.mascot_check = _StyledCheckBox("Show Parallel assistant pictures")
        self.mascot_check.setChecked(bool(self._pending.get("parallel_notification_mascot", False)))
        self.mascot_check.toggled.connect(self._set_notification_mascot)
        assistant_layout.addWidget(self.mascot_check)
        visual_grid = QGridLayout()
        visual_grid.setColumnStretch(1, 1)
        visual_grid.addWidget(QLabel("Character:"), 0, 0)
        self.parallel_visual_combo = QComboBox()
        for visual_key, (label, _filename) in PARALLEL_VISUALS.items():
            self.parallel_visual_combo.addItem(label, visual_key)
        self._set_combo_data(
            self.parallel_visual_combo,
            str(self._pending.get("parallel_visual_character", "robot")),
        )
        self.parallel_visual_combo.currentIndexChanged.connect(
            lambda _index: self._set_parallel_visual_character(self.parallel_visual_combo.currentData())
        )
        visual_grid.addWidget(self.parallel_visual_combo, 0, 1)
        assistant_layout.addLayout(visual_grid)
        self.parallel_visual_preview = QLabel()
        self.parallel_visual_preview.setAlignment(Qt.AlignCenter)
        self.parallel_visual_preview.setMinimumHeight(220)
        self.parallel_visual_preview.setObjectName("Panel")
        assistant_layout.addWidget(self.parallel_visual_preview)
        self._update_parallel_visual_preview()
        assistant_layout.addStretch()

        ducat_layout = make_tab("Ducat saver")
        ducat_title = QLabel("Ducat saver")
        ducat_title.setObjectName("Title")
        ducat_layout.addWidget(ducat_title)
        ducat_note = QLabel(
            "Parallel will skip one-by-one listings when an item's market price is at or below your ducat-to-platinum value."
        )
        ducat_note.setObjectName("Muted")
        ducat_note.setWordWrap(True)
        ducat_layout.addWidget(ducat_note)
        self.ducat_check = _StyledCheckBox("Skip one-by-one listings at/below bulk ducat value")
        self.ducat_check.setChecked(bool(self._pending["ducat_filter_enabled"]))
        self.ducat_check.toggled.connect(self._set_ducat_filter_enabled)
        ducat_layout.addWidget(self.ducat_check)

        ducat_grid = QGridLayout()
        ducat_grid.setColumnStretch(1, 1)
        ducat_values = dict(self._pending["ducat_bulk_plat_values"])
        for row_idx, ducats in enumerate((15, 25, 45, 65, 100)):
            ducat_grid.addWidget(QLabel(f"{ducats} ducats ->"), row_idx, 0)
            spin = NumberEditor(0, 999, int(ducat_values.get(ducats, 0)))
            spin.valueChanged.connect(lambda value, d=ducats: self._set_ducat_value(d, value))
            self.ducat_spins[ducats] = spin
            ducat_grid.addWidget(spin, row_idx, 1)
        ducat_layout.addLayout(ducat_grid)
        ducat_layout.addStretch()

        color_layout = ui_layout
        color_title = QLabel("Colors")
        color_title.setObjectName("Title")
        color_layout.addWidget(color_title)
        color_note = QLabel("Choose a swatch to change that color. Save & Close applies changes across Parallel.")
        color_note.setObjectName("Muted")
        color_note.setWordWrap(True)
        color_layout.addWidget(color_note)
        theme_row = QHBoxLayout()
        theme_row.setSpacing(10)
        theme_row.addWidget(QLabel("Theme"))
        self.theme_combo = QComboBox()
        self.theme_combo.addItems(list(THEMES))
        self.theme_combo.setCurrentText(str(self._pending.get("ui_theme", DEFAULT_THEME)))
        theme_row.addWidget(self.theme_combo)
        theme_row.addWidget(QLabel("Accent"))
        self.accent_combo = QComboBox()
        for accent_name in ACCENTS:
            self.accent_combo.addItem(accent_name, accent_name)
        self.accent_combo.setCurrentIndex(max(0, self.accent_combo.findData(self._pending.get("ui_accent", DEFAULT_ACCENT))))
        theme_row.addWidget(self.accent_combo)
        theme_row.addStretch()
        self._refresh_accent_swatches(self.theme_combo.currentText())
        self.theme_combo.currentIndexChanged.connect(self._choose_theme)
        self.accent_combo.currentIndexChanged.connect(self._choose_theme)
        color_layout.addLayout(theme_row)
        colors = dict(self._pending["ui_colors"])
        color_grid = QGridLayout()
        color_grid.setContentsMargins(0, 4, 0, 0)
        color_grid.setHorizontalSpacing(10)
        color_grid.setVerticalSpacing(10)
        for row_idx, (label, internal_keys, description) in enumerate(self.COLOR_OPTIONS):
            card = QFrame()
            card.setObjectName("Panel")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(10, 9, 10, 9)
            card_layout.setSpacing(6)
            title = QLabel(label)
            title.setObjectName("Title")
            card_layout.addWidget(title)
            role = QLabel(description)
            role.setObjectName("Muted")
            role.setWordWrap(True)
            card_layout.addWidget(role)
            primary_key = internal_keys[0]
            btn = _button(colors.get(primary_key, DEFAULT_UI_COLORS[primary_key]))
            btn.setMinimumHeight(38)
            btn.setToolTip(f"{description} Click to choose a color.")
            btn.clicked.connect(lambda _checked=False, k=label: self._pick_color(k))
            self.color_buttons[label] = btn
            self._update_color_button(label, colors.get(primary_key, DEFAULT_UI_COLORS[primary_key]))
            card_layout.addWidget(btn)
            grid_row, grid_col = divmod(row_idx, 3)
            color_grid.addWidget(card, grid_row, grid_col)
        for col in range(3):
            color_grid.setColumnStretch(col, 1)
        color_layout.addLayout(color_grid)
        reset = _button("Reset appearance", C_BG3, C_TEXT)
        reset.clicked.connect(self._reset)
        color_layout.addWidget(reset, 0, Qt.AlignLeft)
        color_layout.addStretch()

        hotkey_layout = make_tab("Hotkeys")
        hotkey_title = QLabel("Hotkeys")
        hotkey_title.setObjectName("Title")
        hotkey_layout.addWidget(hotkey_title)
        choices = _hotkey_choices()
        hotkey_grid = QGridLayout()
        for row_idx, (label, attr) in enumerate(self.HOTKEY_FIELDS):
            hotkey_grid.addWidget(QLabel(label), row_idx, 0)
            box = QComboBox()
            box.addItems(choices)
            current = str(self._pending["hotkeys"].get(attr, getattr(config, attr, "")))
            if current and box.findText(current) < 0:
                box.insertItem(0, current)
            box.setCurrentText(current)
            box.currentTextChanged.connect(lambda value, a=attr: self._set_hotkey(a, value))
            self.hotkey_boxes[attr] = box
            hotkey_grid.addWidget(box, row_idx, 1)
        hotkey_layout.addLayout(hotkey_grid)
        hotkey_layout.addStretch()

        tracker_hub = getattr(parent, "tracker_hub", None)
        if tracker_hub is not None:
            from trackers_ui import build_settings_tab
            build_settings_tab(make_tab("Trackers"), tracker_hub)

        updates_layout = make_tab("Updates")
        updates_title = QLabel("Parallel updates")
        updates_title.setObjectName("Title")
        updates_layout.addWidget(updates_title)
        updates_layout.addWidget(QLabel(f"Installed version: {config.APP_VERSION}"))
        updates_layout.addWidget(QLabel("Check for updates automatically"))
        self.update_frequency_combo = QComboBox()
        for label, value in (("Daily", "daily"), ("Weekly", "weekly"), ("Monthly", "monthly"), ("Never", "never")):
            self.update_frequency_combo.addItem(label, value)
        self._set_combo_data(self.update_frequency_combo, self._pending.get("update_check_frequency", "daily"))
        updates_layout.addWidget(self.update_frequency_combo)
        updates_note = QLabel("Checks run at startup when due: daily, every 7 days, or every 30 days. Never disables automatic checks. Installation restarts the app and preserves your settings.")
        updates_note.setWordWrap(True)
        updates_layout.addWidget(updates_note)
        check_updates = _button("Check for updates", C_BLUE, "white")
        def check_updates_now():
            from update_ui import check_for_updates
            check_for_updates()
        check_updates.clicked.connect(check_updates_now)
        updates_layout.addWidget(check_updates)
        updates_layout.addStretch()

        footer = QHBoxLayout()
        self.replay_tutorial_button = _button("Replay tutorial", C_BG3, C_TEXT)
        self.replay_tutorial_button.setToolTip("Show the first-run tour again")
        self.replay_tutorial_button.clicked.connect(lambda _checked=False: tutorial.replay_tutorial(self))
        footer.addWidget(self.replay_tutorial_button)
        close = _button("Save && Close", C_GREEN, "white")
        close.clicked.connect(self.accept)
        footer.addStretch()
        footer.addWidget(close)
        outer.addLayout(footer)

    def _snapshot_settings(self) -> dict:
        settings = {
            "alert_sound_enabled": bool(getattr(config, "ALERT_SOUND_ENABLED", True)),
            "alert_sound_style": str(getattr(config, "ALERT_SOUND_STYLE", "Random")),
            "alert_sound_volume": float(getattr(config, "ALERT_SOUND_VOLUME", 0.45)),
            "alert_sound_custom_path": str(getattr(config, "ALERT_SOUND_CUSTOM_PATH", "")),
            "wfm_ingame_name": str(getattr(config, "WFM_INGAME_NAME", "")),
            "ocr_name_aliases": sanitize_name_aliases(getattr(config, "OCR_NAME_ALIASES", {})),
            "wfm_token": str(getattr(config, "WFM_TOKEN", "")),
            "min_listing_price": int(getattr(config, "MIN_LISTING_PRICE", 2)),
            "visual_notifications_enabled": bool(getattr(config, "VISUAL_NOTIFICATIONS_ENABLED", True)),
            "notification_corner": str(getattr(config, "NOTIFICATION_CORNER", "top_left")),
            "step_overlay_enabled": bool(getattr(config, "STEP_OVERLAY_ENABLED", True)),
            "step_overlay_corner": str(getattr(config, "STEP_OVERLAY_CORNER", "top_right")),
            "step_overlay_labels": bool(getattr(config, "STEP_OVERLAY_LABELS", True)),
            "step_overlay_hide_seconds": int(getattr(config, "STEP_OVERLAY_HIDE_SECONDS", 0)),
            "reward_owned_style": str(getattr(config, "REWARD_OWNED_STYLE", "cards")),
        "reward_rank_by": str(getattr(config, "REWARD_RANK_BY", "plat")),
            "parallel_notification_mascot": bool(getattr(config, "PARALLEL_NOTIFICATION_MASCOT", False)),
            "parallel_visual_character": str(getattr(config, "PARALLEL_VISUAL_CHARACTER", "robot")),
            "parallel_welcome_visual_frequency": str(getattr(config, "PARALLEL_WELCOME_VISUAL_FREQUENCY", "once_a_day")),
            "parallel_welcome_audio_enabled": bool(getattr(config, "PARALLEL_WELCOME_AUDIO_ENABLED", True)),
            "update_check_frequency": getattr(config, "UPDATE_CHECK_FREQUENCY", "daily"),
            "ui_font_family": str(getattr(config, "UI_FONT_FAMILY", "Segoe UI")),
            "ui_font_size": int(getattr(config, "UI_FONT_SIZE", 12)),
            "ui_table_text_alignment": str(getattr(config, "UI_TABLE_TEXT_ALIGNMENT", "left")),
            "ui_colors": dict(getattr(config, "UI_COLORS", {}) or {}),
            "ui_theme": str(getattr(config, "UI_THEME_NAME", DEFAULT_THEME)),
            "ui_accent": str(getattr(config, "UI_ACCENT_NAME", DEFAULT_ACCENT)),
            "ocr_engines": dict(getattr(config, "OCR_ENGINE_BY_CONTEXT", {}) or {}),
            "ocr_fallback_enabled": bool(getattr(config, "OCR_FALLBACK_ENABLED", False)),
        "ocr_fallback_engine": str(getattr(config, "OCR_FALLBACK_ENGINE", "rapidocr")),
            "ocr_fallback_min_score": int(getattr(config, "OCR_FALLBACK_MIN_SCORE", 85)),
            "ducat_filter_enabled": bool(getattr(config, "DUCAT_FILTER_ENABLED", True)),
            "ducat_bulk_plat_values": {
                int(ducats): int(platinum)
                for ducats, platinum in dict(getattr(config, "DUCAT_BULK_PLAT_VALUES", {}) or {}).items()
            },
            "hotkeys": {
                attr: str(getattr(config, attr, ""))
                for _label, attr in self.HOTKEY_FIELDS
            },
        }
        if getattr(config, "OCR_SETTINGS_NEEDS_SAVE", False):
            settings["ocr_engines"] = dict(config.OCR_ENGINE_BY_CONTEXT)
            settings["ocr_fallback_enabled"] = config.OCR_FALLBACK_ENABLED
            settings["ocr_fallback_engine"] = config.OCR_FALLBACK_ENGINE
        return settings

    def _color_option_keys(self, label: str) -> tuple[str, ...]:
        for option_label, internal_keys, _description in self.COLOR_OPTIONS:
            if option_label == label:
                return internal_keys
        return (label,)

    def _collect_widget_values(self):
        self._store_name_alias_editor()
        self._pending["ui_font_family"] = self.font_combo.currentFont().family()
        self._pending["ui_font_size"] = self.font_size.value()
        self._pending["ui_table_text_alignment"] = str(self.table_alignment.currentData()).strip().lower()
        self._pending["wfm_ingame_name"] = self.ingame_name.text().strip()
        self._pending["wfm_token"] = self.wfm_token.text().strip()
        self._pending["min_listing_price"] = self.min_listing_price.value()
        self._pending["alert_sound_enabled"] = self.sound_check.isChecked()
        self._pending["alert_sound_style"] = self.sound_style.currentText()
        self._pending["alert_sound_volume"] = self.sound_volume.value() / 100
        self._pending["visual_notifications_enabled"] = self.visual_check.isChecked()
        self._pending["notification_corner"] = self.corner_combo.currentText()
        self._pending["step_overlay_enabled"] = self.overlay_check.isChecked()
        self._pending["step_overlay_corner"] = self.overlay_corner_combo.currentText()
        self._pending["step_overlay_labels"] = self.overlay_labels_check.isChecked()
        self._pending["step_overlay_hide_seconds"] = self.overlay_hide_spin.value()
        self._pending["reward_owned_style"] = str(self.reward_owned_combo.currentData() or "cards")
        self._pending["reward_rank_by"] = str(self.reward_rank_combo.currentData() or "plat")
        self._pending["parallel_notification_mascot"] = self.mascot_check.isChecked()
        self._pending["parallel_visual_character"] = str(self.parallel_visual_combo.currentData() or "robot")
        self._pending["update_check_frequency"] = self.update_frequency_combo.currentData()
        self._pending["ducat_filter_enabled"] = self.ducat_check.isChecked()
        self._pending["ducat_bulk_plat_values"] = {
            ducats: spin.value()
            for ducats, spin in self.ducat_spins.items()
        }
        self._set_all_ocr_engines()
        self._pending["ocr_fallback_enabled"] = self.ocr_fallback_enabled.isChecked()
        self._pending["ocr_fallback_engine"] = str(self.ocr_fallback_engine.currentData()).strip().lower()
        self._pending["ocr_fallback_min_score"] = self.ocr_fallback_score.value()
        self._pending["hotkeys"] = {
            attr: box.currentText()
            for attr, box in self.hotkey_boxes.items()
        }

    def _show_ocr_information_help(self):
        QMessageBox.information(
            self,
            "OCR Information Help",
            "RapidOCR\n"
            "The default engine for every scan. It is bundled with Parallel, including its models, and works without a separate Python installation.\n\n"
            "PaddleOCR\n"
            "An optional alternative. Use Install / Repair below, then Test before selecting it. Installation requires Python 3.12; its models download on first use.\n\n"
            "The selected engine applies to all scans. Different engines may read a particular image better; fallback OCR can retry missed inventory cells with the other engine, but takes longer."
        )

    def accept(self):
        if getattr(self, "_ocr_pack_busy", False):
            QMessageBox.information(self, "OCR operation in progress", "Leave Settings open until OCR installation or testing finishes.")
            return
        self._collect_widget_values()
        hotkeys_changed = self._pending["hotkeys"] != self._initial_hotkeys
        ocr_changed = (
            self._pending["ocr_engines"] != self._initial_ocr_engines
            or (
                bool(self._pending["ocr_fallback_enabled"]),
                str(self._pending["ocr_fallback_engine"]).strip().lower(),
                int(self._pending["ocr_fallback_min_score"]),
            ) != self._initial_ocr_fallback
        )

        config.ALERT_SOUND_ENABLED = bool(self._pending["alert_sound_enabled"])
        config.ALERT_SOUND_STYLE = str(self._pending["alert_sound_style"])
        config.ALERT_SOUND_VOLUME = float(self._pending["alert_sound_volume"])
        config.ALERT_SOUND_CUSTOM_PATH = str(self._pending["alert_sound_custom_path"])
        config.VISUAL_NOTIFICATIONS_ENABLED = bool(self._pending["visual_notifications_enabled"])
        config.NOTIFICATION_CORNER = str(self._pending["notification_corner"])
        config.STEP_OVERLAY_ENABLED = bool(self._pending["step_overlay_enabled"])
        config.STEP_OVERLAY_CORNER = clean_corner(str(self._pending["step_overlay_corner"]))
        config.STEP_OVERLAY_LABELS = bool(self._pending["step_overlay_labels"])
        config.STEP_OVERLAY_HIDE_SECONDS = max(0, int(self._pending["step_overlay_hide_seconds"]))
        style = str(self._pending.get("reward_owned_style"))
        config.REWARD_OWNED_STYLE = style if style in ("cards", "panel", "inline", "list") else "cards"
        config.REWARD_RANK_BY = "ducats" if str(self._pending.get("reward_rank_by")) == "ducats" else "plat"
        config.PARALLEL_NOTIFICATION_MASCOT = bool(self._pending["parallel_notification_mascot"])
        config.PARALLEL_VISUAL_CHARACTER = str(self._pending["parallel_visual_character"]).strip().lower()
        if config.PARALLEL_VISUAL_CHARACTER not in PARALLEL_VISUALS:
            config.PARALLEL_VISUAL_CHARACTER = "robot"
        config.PARALLEL_WELCOME_VISUAL_FREQUENCY = str(
            self._pending.get("parallel_welcome_visual_frequency", "once_a_day")
        ).strip().lower()
        if config.PARALLEL_WELCOME_VISUAL_FREQUENCY not in ("once_a_day", "every_launch", "never"):
            config.PARALLEL_WELCOME_VISUAL_FREQUENCY = "once_a_day"
        config.UPDATE_CHECK_FREQUENCY = self._pending.get("update_check_frequency", "daily")
        config.PARALLEL_WELCOME_AUDIO_ENABLED = bool(
            self._pending.get("parallel_welcome_audio_enabled", True)
        )
        config.WFM_INGAME_NAME = str(self._pending["wfm_ingame_name"]).strip()
        config.TRADE_MY_NAME = config.WFM_INGAME_NAME
        config.OCR_NAME_ALIASES = sanitize_name_aliases(self._pending["ocr_name_aliases"])
        new_token = str(self._pending["wfm_token"]).strip()
        token_error = ""
        if new_token and new_token != self._initial_wfm_token:
            try:
                token_message = self.on_save_settings_token(new_token)
            except Exception as e:
                token_error = str(e)
            else:
                if token_message:
                    QMessageBox.information(self, "Login token", token_message)
        config.MIN_LISTING_PRICE = max(1, int(self._pending["min_listing_price"]))
        config.UI_FONT_FAMILY = str(self._pending["ui_font_family"])
        config.UI_FONT_SIZE = int(self._pending["ui_font_size"])
        config.UI_TABLE_TEXT_ALIGNMENT = str(self._pending["ui_table_text_alignment"]).strip().lower()
        if config.UI_TABLE_TEXT_ALIGNMENT not in ("left", "center", "right"):
            config.UI_TABLE_TEXT_ALIGNMENT = "left"
        config.UI_COLORS = dict(self._pending["ui_colors"])
        config.UI_THEME_NAME = str(self._pending.get("ui_theme", DEFAULT_THEME))
        config.UI_ACCENT_NAME = str(self._pending.get("ui_accent", DEFAULT_ACCENT))
        config.OCR_ENGINE_BY_CONTEXT = dict(self._pending["ocr_engines"])
        config.OCR_FALLBACK_ENABLED = bool(self._pending["ocr_fallback_enabled"])
        config.OCR_FALLBACK_ENGINE = str(self._pending["ocr_fallback_engine"]).strip().lower()
        config.OCR_FALLBACK_MIN_SCORE = max(0, min(100, int(self._pending["ocr_fallback_min_score"])))
        config.DUCAT_FILTER_ENABLED = bool(self._pending["ducat_filter_enabled"])
        config.DUCAT_BULK_PLAT_VALUES = {
            int(ducats): max(0, int(platinum))
            for ducats, platinum in dict(self._pending["ducat_bulk_plat_values"]).items()
        }
        for attr, value in dict(self._pending["hotkeys"]).items():
            setattr(config, attr, value)

        _save_ui_settings()
        _load_color_settings()
        _apply_app_style(QApplication.instance())
        if _overlay_refresh_hook is not None:
            _overlay_refresh_hook()
        if hotkeys_changed and self.on_hotkeys_changed is not None:
            self.on_hotkeys_changed()
        if ocr_changed and self.on_ocr_changed is not None:
            self.on_ocr_changed()
        if token_error:
            QMessageBox.warning(self, "Login token not saved", token_error)
        else:
            message = "Settings saved."
            if ocr_changed:
                message += " Active scans are stopping and OCR engines are being unloaded."
            QMessageBox.information(self, "Settings", message)
        super().accept()

    def reject(self):
        if getattr(self, "_ocr_pack_busy", False):
            QMessageBox.information(self, "OCR operation in progress", "Leave Settings open until OCR installation or testing finishes.")
            return
        super().reject()

    def closeEvent(self, event):
        if getattr(self, "_ocr_pack_busy", False):
            QMessageBox.information(self, "OCR operation in progress", "Leave Settings open until OCR installation or testing finishes.")
            event.ignore()
            return
        super().closeEvent(event)

    def _set_font(self, font):
        self._pending["ui_font_family"] = font.family()

    def _set_font_size(self, value: int):
        self._pending["ui_font_size"] = int(value)

    def _set_table_text_alignment(self, value: str):
        selected = str(value or "left").strip().lower()
        if selected not in ("left", "center", "right"):
            selected = "left"
        self._pending["ui_table_text_alignment"] = selected

    def _set_ingame_name(self):
        self._pending["wfm_ingame_name"] = self.ingame_name.text().strip()

    def _store_name_alias_editor(self):
        mapping = sanitize_name_aliases(self._pending.get("ocr_name_aliases", {}))
        if self._alias_account_key:
            values = sanitize_name_aliases({
                self._alias_account_key: self.name_aliases.toPlainText().splitlines(),
            }).get(self._alias_account_key, [])
            if values:
                mapping[self._alias_account_key] = values
            else:
                mapping.pop(self._alias_account_key, None)
        self._pending["ocr_name_aliases"] = mapping

    def _load_name_alias_editor(self):
        name = self.ingame_name.text().strip()
        self._alias_account_key = normalize_alias_text(name)
        mapping = sanitize_name_aliases(self._pending.get("ocr_name_aliases", {}))
        self.name_aliases.setPlainText("\n".join(mapping.get(self._alias_account_key, [])))
        self.name_aliases.setEnabled(bool(self._alias_account_key))
        self.name_alias_account.setText(
            f"Corrections for: {name}" if self._alias_account_key
            else "Set your Warframe name in the Account tab first."
        )

    def _on_alias_account_changed(self, _name: str):
        self._store_name_alias_editor()
        self._load_name_alias_editor()

    def _set_wfm_token(self):
        self._pending["wfm_token"] = self.wfm_token.text().strip()

    def _toggle_token_visibility(self, value: bool):
        self.wfm_token.setEchoMode(
            QLineEdit.EchoMode.Normal if value else QLineEdit.EchoMode.Password
        )

    def _export_backup(self):
        self._collect_widget_values()
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Parallel backup",
            "parallel-settings-backup.json",
            "JSON files (*.json)",
        )
        if not path:
            return
        backup = {
            "app": config.APP_NAME,
            "version": config.APP_VERSION,
            "settings": self._pending,
        }
        try:
            Path(path).write_text(json.dumps(backup, indent=2), encoding="utf-8")
            QMessageBox.information(self, "Backup exported", f"Saved:\n{path}")
        except Exception as e:
            QMessageBox.critical(self, "Backup export failed", str(e))

    def _import_backup(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Import Parallel backup",
            "",
            "JSON files (*.json)",
        )
        if not path:
            return
        try:
            if Path(path).stat().st_size > MAX_SETTINGS_BYTES:
                raise ValueError("Backup file is too large.")
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            imported = data.get("settings", data)
            if not isinstance(imported, dict):
                raise ValueError("Backup file does not contain a settings object.")
            self._pending.update(sanitize_settings(imported))
            self._normalize_pending_after_import()
            self._apply_pending_to_widgets()
            QMessageBox.information(self, "Backup imported", "Review the imported values, then click Save & Close.")
        except Exception as e:
            QMessageBox.critical(self, "Backup import failed", str(e))

    def _full_backup(self):
        import backup_manager

        path, _ = QFileDialog.getSaveFileName(
            self,
            "Back up everything",
            f"parallel-backup-{time.strftime('%Y%m%d')}.zip",
            "Backup files (*.zip)",
        )
        if not path:
            return
        try:
            backup_manager.create_backup(Path(path))
            QMessageBox.information(self, "Backup saved", f"Saved:\n{path}\n\nThe market token is not included. Sign in again after restoring on a new computer.")
        except Exception as e:
            QMessageBox.critical(self, "Backup failed", str(e))

    def _full_restore(self):
        import backup_manager

        path, _ = QFileDialog.getOpenFileName(self, "Restore from backup", "", "Backup files (*.zip)")
        if not path:
            return
        try:
            backup_manager.read_backup_info(Path(path))
            answer = QMessageBox.question(
                self,
                "Restore backup",
                "This replaces your current items, listings, sales log, lists and settings with the backup. "
                "A safety copy of the current data is saved first.\n\nRestore now?",
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            restored = backup_manager.restore_backup(Path(path))
            QMessageBox.information(self, "Backup restored", f"Restored {len(restored)} file(s). Close and reopen Parallel to load them.")
        except Exception as e:
            QMessageBox.critical(self, "Restore failed", str(e))

    def _normalize_pending_after_import(self):
        self._pending["ocr_name_aliases"] = sanitize_name_aliases(self._pending.get("ocr_name_aliases", {}))
        self._pending["min_listing_price"] = max(1, int(self._pending.get("min_listing_price", 2)))
        self._pending["ui_font_size"] = int(self._pending.get("ui_font_size", 12))
        self._pending["ocr_fallback_min_score"] = max(0, min(100, int(self._pending.get("ocr_fallback_min_score", 85))))
        self._pending["ocr_engines"] = {
            key: (
                str(value).strip().lower()
                if str(value).strip().lower() in getattr(config, "OCR_ENGINE_CHOICES", ())
                else dict(getattr(config, "OCR_ENGINE_BY_CONTEXT", {})).get(key, "rapidocr")
            )
            for key, value in dict(self._pending.get("ocr_engines", {})).items()
        }
        for _label, context in self.OCR_FIELDS:
            self._pending["ocr_engines"].setdefault(context, config.OCR_ENGINE_BY_CONTEXT.get(context, "rapidocr"))
        visual = str(self._pending.get("parallel_visual_character", "robot")).strip().lower()
        self._pending["parallel_visual_character"] = visual if visual in PARALLEL_VISUALS else "robot"
        welcome_frequency = str(
            self._pending.get("parallel_welcome_visual_frequency", "once_a_day")
        ).strip().lower()
        self._pending["parallel_welcome_visual_frequency"] = (
            welcome_frequency if welcome_frequency in ("once_a_day", "every_launch", "never") else "once_a_day"
        )
        self._pending["parallel_welcome_audio_enabled"] = bool(
            self._pending.get("parallel_welcome_audio_enabled", True)
        )
        ducats = self._pending.get("ducat_bulk_plat_values", {})
        self._pending["ducat_bulk_plat_values"] = {
            int(k): max(0, int(v))
            for k, v in dict(ducats).items()
        }
        hotkeys = dict(self._pending.get("hotkeys", {}))
        compact_to_attr = {
            "scan": "HOTKEY_SCAN",
            "inventory_scan": "HOTKEY_INVENTORY_SCAN",
            "inventory_bottom_scan": "HOTKEY_INVENTORY_BOTTOM_SCAN",
            "arcane_scan": "HOTKEY_ARCANE_SCAN",
            "trade_monitor": "HOTKEY_TRADE_MONITOR",
            "account_ui": "HOTKEY_ACCOUNT_UI",
            "reward_scan": "HOTKEY_REWARD_SCAN",
            "ocr_warmup": "HOTKEY_OCR_WARMUP",
            "quit": "HOTKEY_QUIT",
        }
        for compact, attr in compact_to_attr.items():
            if compact in hotkeys and attr not in hotkeys:
                hotkeys[attr] = hotkeys[compact]
        self._pending["hotkeys"] = hotkeys
        for _label, attr in self.HOTKEY_FIELDS:
            self._pending["hotkeys"].setdefault(attr, str(getattr(config, attr, "")))

    @staticmethod
    def _set_combo_data(combo: QComboBox, value: str):
        for index in range(combo.count()):
            if str(combo.itemData(index)) == str(value):
                combo.setCurrentIndex(index)
                return
        if combo.findText(str(value)) >= 0:
            combo.setCurrentText(str(value))

    def _apply_pending_to_widgets(self):
        self._set_combo_data(self.update_frequency_combo, self._pending.get("update_check_frequency", "daily"))
        self.font_combo.setCurrentFont(QFont(str(self._pending.get("ui_font_family", "Segoe UI"))))
        self.font_size.setValue(int(self._pending.get("ui_font_size", 12)))
        self._set_combo_data(self.table_alignment, str(self._pending.get("ui_table_text_alignment", "left")))
        self.ingame_name.blockSignals(True)
        self.ingame_name.setText(str(self._pending.get("wfm_ingame_name", "")))
        self.ingame_name.blockSignals(False)
        self._load_name_alias_editor()
        self.wfm_token.setText(str(self._pending.get("wfm_token", "")))
        self.min_listing_price.setValue(int(self._pending.get("min_listing_price", 2)))
        self.sound_check.setChecked(bool(self._pending.get("alert_sound_enabled", True)))
        self.sound_style.setCurrentText(str(self._pending.get("alert_sound_style", "Random")))
        self.sound_volume.setValue(int(float(self._pending.get("alert_sound_volume", 0.45)) * 100))
        self.visual_check.setChecked(bool(self._pending.get("visual_notifications_enabled", True)))
        self.corner_combo.setCurrentText(str(self._pending.get("notification_corner", "top_left")))
        self.overlay_check.setChecked(bool(self._pending.get("step_overlay_enabled", True)))
        self.overlay_corner_combo.setCurrentText(str(self._pending.get("step_overlay_corner", "top_right")))
        self.overlay_labels_check.setChecked(bool(self._pending.get("step_overlay_labels", True)))
        self.overlay_hide_spin.setValue(int(self._pending.get("step_overlay_hide_seconds", 0)))
        self._set_combo_data(self.reward_owned_combo, str(self._pending.get("reward_owned_style", "cards")))
        self._set_combo_data(self.reward_rank_combo, str(self._pending.get("reward_rank_by", "plat")))
        self.mascot_check.setChecked(bool(self._pending.get("parallel_notification_mascot", False)))
        self._set_combo_data(self.parallel_visual_combo, str(self._pending.get("parallel_visual_character", "robot")))
        self._update_parallel_visual_preview()
        selected_backend = self._ocr_selection_for_contexts(self._pending["ocr_engines"])
        self.ocr_backend.blockSignals(True)
        self._set_combo_data(self.ocr_backend, selected_backend)
        self.ocr_backend.blockSignals(False)
        self._set_all_ocr_engines()
        self.ocr_fallback_enabled.setChecked(bool(self._pending.get("ocr_fallback_enabled", False)))
        fallback = str(self._pending.get("ocr_fallback_engine", "rapidocr"))
        if fallback not in dict(self.OCR_ENGINE_LABELS).values():
            fallback = "rapidocr"
        self._set_combo_data(self.ocr_fallback_engine, fallback)
        self.ocr_fallback_score.setValue(int(self._pending.get("ocr_fallback_min_score", 85)))
        self.ducat_check.setChecked(bool(self._pending.get("ducat_filter_enabled", True)))
        for ducats, spin in self.ducat_spins.items():
            spin.setValue(int(dict(self._pending.get("ducat_bulk_plat_values", {})).get(ducats, spin.value())))
        for attr, box in self.hotkey_boxes.items():
            box.setCurrentText(str(dict(self._pending.get("hotkeys", {})).get(attr, box.currentText())))
        colors = dict(self._pending.get("ui_colors", {}))
        for label, internal_keys, _description in self.COLOR_OPTIONS:
            self._update_color_button(
                label,
                colors.get(internal_keys[0], DEFAULT_UI_COLORS[internal_keys[0]]),
            )

    def _set_min_listing_price(self, value: int):
        self._pending["min_listing_price"] = max(1, int(value))

    def _ocr_selection_for_contexts(self, engines: dict) -> str:
        backends = set(engines.values())
        if len(backends) == 1:
            selected = next(iter(backends))
            if selected in dict(self.OCR_ENGINE_LABELS).values():
                return selected
        return "rapidocr"

    def _set_all_ocr_engines(self, _index: int = -1):
        if not hasattr(self, "ocr_backend"):
            return
        selected = str(self.ocr_backend.currentData() or "rapidocr").strip().lower()
        if selected not in dict(self.OCR_ENGINE_LABELS).values():
            selected = "rapidocr"
        self._pending["ocr_engines"] = {
            context: selected for _label, context in self.OCR_FIELDS
        }

    def _set_ocr_fallback_enabled(self, value: bool):
        self._pending["ocr_fallback_enabled"] = bool(value)

    def _set_ocr_fallback_engine(self, value: str):
        selected = str(value or "").strip().lower()
        if selected in getattr(config, "OCR_ENGINE_CHOICES", ()):
            self._pending["ocr_fallback_engine"] = selected

    def _set_ocr_fallback_min_score(self, value: int):
        self._pending["ocr_fallback_min_score"] = max(0, min(100, int(value)))

    def _ocr_pack_dir(self, backend: str) -> Path:
        return Path(getattr(config, "OCR_PACKS_DIR", config.USER_DATA_DIR / "ocr_packs")) / backend

    def _refresh_ocr_pack_status(self):
        for backend, label in self.ocr_pack_labels.items():
            available, dependency = is_ocr_backend_available(backend)
            pack_dir = self._ocr_pack_dir(backend)
            if available:
                suffix = "from pack" if pack_dir.exists() else "available in app/Python"
                result = getattr(self, "_ocr_pack_results", {}).get(backend)
                state = "Ready — inference tested" if result is True else "Test failed" if result is False else "Installed — not tested"
                label.setText(f"{state} ({dependency}, {suffix})")
            else:
                label.setText(f"Not installed ({dependency})")

    def _open_ocr_pack_folder(self, backend: str):
        pack_dir = self._ocr_pack_dir(backend)
        pack_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(pack_dir)))

    def _install_ocr_pack(self, backend: str):
        if getattr(self, "_ocr_pack_busy", False):
            return
        backend = str(backend).strip().lower()
        pack_dir = self._ocr_pack_dir(backend)
        pack_dir.mkdir(parents=True, exist_ok=True)
        python_base = self._pack_installer_python_base()
        if python_base is None:
            QMessageBox.information(
                self,
                "OCR pack install",
                "No Python interpreter was found for optional OCR pack installation.\n\n"
                "Install Python, or wait for prebuilt Parallel OCR pack zips in the release assets.",
            )
            self._open_ocr_pack_folder(backend)
            return
        commands = {
            "rapidocr": [*python_base, "-m", "pip", "install", "--no-deps", "-r", str(config.APP_DIR / "requirements-rapidocr-test.txt"), "--target", str(pack_dir), "--upgrade"],
            "paddleocr": [*python_base, "-m", "pip", "install", "--no-deps", "-r", str(config.APP_DIR / "requirements-paddleocr-test.txt"), "--target", str(pack_dir), "--upgrade"],
        }
        command = commands.get(backend)
        if not command:
            return
        answer = QMessageBox.question(
            self,
            "Install OCR pack",
            f"Install or repair {backend} into:\n{pack_dir}\n\n"
            "This downloads packages from PyPI. Continue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._ocr_pack_busy = True
        self._ocr_pack_results = {}

        if backend in self.ocr_pack_labels:
            self.ocr_pack_labels[backend].setText("Installing...")

        def worker():
            try:
                completed = subprocess.run(command, cwd=str(config.APP_DIR), capture_output=True, text=True, timeout=1200)
                if completed.returncode:
                    detail = (completed.stderr or "").strip() or (completed.stdout or "").strip()
                    raise RuntimeError(f"pip exited with code {completed.returncode}.\n...{detail[-800:]}")
                validate_ocr_backend(backend)
                message = f"{backend} installed; initialization and inference passed. Restart Parallel before using it."
                ok = True
            except Exception as e:
                message = f"{backend} installation or validation failed: {e}"
                ok = False
            self.ocr_pack_install_finished.emit(backend, message, ok)

        threading.Thread(target=worker, daemon=True).start()

    def _show_item_list_status(self, extra: str = ""):
        try:
            path = Path(config.ITEMS_CACHE_PATH)
            count = len(json.loads(path.read_text(encoding="utf-8")))
            when = time.strftime("%b %d, %I:%M %p", time.localtime(path.stat().st_mtime))
            text = f"{count} items, last updated {when}."
        except Exception:
            text = "Item list not downloaded yet."
        self.item_list_status.setText(f"{text} {extra}".strip())

    def _update_item_list(self):
        self.item_list_button.setEnabled(False)
        self.item_list_status.setText("Downloading the item list...")

        def worker():
            try:
                from pillar2_ocr import ItemsCache
                try:
                    before = len(json.loads(Path(config.ITEMS_CACHE_PATH).read_text(encoding="utf-8")))
                except Exception:
                    before = 0
                path = Path(config.ITEMS_CACHE_PATH)
                stamp_before = path.stat().st_mtime if path.exists() else 0
                cache = ItemsCache()
                cache._fetch_and_save()
                after = len(cache._cache)
                if after <= 0 or (path.exists() and path.stat().st_mtime == stamp_before):
                    raise RuntimeError("could not reach warframe.market")
                new = max(0, after - before)
                message = f"Updated: {new} new item{'s' if new != 1 else ''}. Restart Parallel to use it."
            except Exception as e:
                message = f"Could not update: {e}"
            self.item_list_refreshed.emit(message)

        threading.Thread(target=worker, daemon=True).start()

    def _finish_item_list_update(self, message: str):
        self.item_list_button.setEnabled(True)
        self._show_item_list_status(message)

    def _test_ocr_pack(self, backend: str):
        if getattr(self, "_ocr_pack_busy", False):
            return
        self._ocr_pack_busy = True
        self.ocr_pack_labels[backend].setText("Testing model loading and inference...")
        def worker():
            try:
                validate_ocr_backend(backend)
                message, ok = f"{backend}: initialization and inference passed.", True
            except Exception as exc:
                message, ok = f"{backend} test failed: {exc}", False
            self.ocr_pack_install_finished.emit(backend, message, ok)
        threading.Thread(target=worker, daemon=True).start()

    def _finish_ocr_pack_install(self, backend: str, message: str, ok: bool):
        self._ocr_pack_busy = False
        if not hasattr(self, "_ocr_pack_results"):
            self._ocr_pack_results = {}
        self._ocr_pack_results[backend] = ok
        self._refresh_ocr_pack_status()
        QMessageBox.information(self, "OCR pack install", message)

    def _pack_installer_python_base(self) -> list[str] | None:
        if not getattr(sys, "frozen", False):
            return [sys.executable]
        major = sys.version_info.major
        minor = sys.version_info.minor
        py_launcher = shutil.which("py")
        if py_launcher:
            try:
                check = subprocess.run(
                    [py_launcher, f"-{major}.{minor}", "-c", "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"],
                    capture_output=True, text=True, timeout=10,
                )
                if check.returncode == 0 and check.stdout.strip() == f"{major}.{minor}":
                    return [py_launcher, f"-{major}.{minor}"]
            except (OSError, subprocess.TimeoutExpired):
                pass
        python = shutil.which("python")
        if python:
            try:
                check = subprocess.run(
                    [python, "-c", "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"],
                    capture_output=True, text=True, timeout=10,
                )
                if check.returncode == 0 and check.stdout.strip() == f"{major}.{minor}":
                    return [python]
            except (OSError, subprocess.TimeoutExpired):
                pass
        return None

    def _set_sound_enabled(self, value: bool):
        self._pending["alert_sound_enabled"] = bool(value)

    def _set_sound_style(self, value: str):
        self._pending["alert_sound_style"] = value

    def _set_sound_volume(self, value: float):
        self._pending["alert_sound_volume"] = float(value)

    def _preview_sound(self):
        old_enabled = bool(getattr(config, "ALERT_SOUND_ENABLED", True))
        old_style = str(getattr(config, "ALERT_SOUND_STYLE", "Random"))
        old_volume = float(getattr(config, "ALERT_SOUND_VOLUME", 0.45))
        old_custom = str(getattr(config, "ALERT_SOUND_CUSTOM_PATH", ""))
        try:
            config.ALERT_SOUND_ENABLED = True
            config.ALERT_SOUND_STYLE = str(self.sound_style.currentText())
            config.ALERT_SOUND_VOLUME = self.sound_volume.value() / 100
            config.ALERT_SOUND_CUSTOM_PATH = str(self._pending.get("alert_sound_custom_path", ""))
            play_alert("trade")
        finally:
            config.ALERT_SOUND_ENABLED = old_enabled
            config.ALERT_SOUND_STYLE = old_style
            config.ALERT_SOUND_VOLUME = old_volume
            config.ALERT_SOUND_CUSTOM_PATH = old_custom

    def _pick_custom_sound(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Choose alert WAV",
            "",
            "WAV files (*.wav)",
        )
        if not path:
            return
        self._pending["alert_sound_custom_path"] = path
        self._pending["alert_sound_style"] = "Custom File"
        self.sound_style.setCurrentText("Custom File")

    def _set_visual_notifications(self, value: bool):
        self._pending["visual_notifications_enabled"] = bool(value)

    def _set_notification_corner(self, value: str):
        self._pending["notification_corner"] = value

    def _set_notification_mascot(self, value: bool):
        self._pending["parallel_notification_mascot"] = bool(value)

    def _set_parallel_visual_character(self, value: str):
        selected = str(value or "robot").strip().lower()
        if selected not in PARALLEL_VISUALS:
            selected = "robot"
        self._pending["parallel_visual_character"] = selected
        self._update_parallel_visual_preview()

    def _update_parallel_visual_preview(self):
        if not hasattr(self, "parallel_visual_preview"):
            return
        selected = str(self._pending.get("parallel_visual_character", "robot")).strip().lower()
        label, filename = PARALLEL_VISUALS.get(selected, PARALLEL_VISUALS["robot"])
        pixmap = QPixmap(str(config.resource_path(filename)))
        if pixmap.isNull():
            self.parallel_visual_preview.setPixmap(QPixmap())
            self.parallel_visual_preview.setText(f"{label}\n{filename} not found.")
            return
        self.parallel_visual_preview.setText("")
        self.parallel_visual_preview.setPixmap(
            pixmap.scaled(
                180,
                210,
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation,
            )
        )

    def _set_ducat_filter_enabled(self, value: bool):
        self._pending["ducat_filter_enabled"] = bool(value)

    def _set_ducat_value(self, ducats: int, platinum: int):
        values = dict(self._pending["ducat_bulk_plat_values"])
        values[int(ducats)] = max(0, int(platinum))
        self._pending["ducat_bulk_plat_values"] = values

    def _pick_color(self, option_label: str):
        internal_keys = self._color_option_keys(option_label)
        primary_key = internal_keys[0]
        initial = QColor(self._pending["ui_colors"].get(primary_key, self.color_buttons[option_label].text()))
        color = QColorDialog.getColor(initial, self, f"Select {option_label}")
        if not color.isValid():
            return
        colors = dict(self._pending["ui_colors"])
        for internal_key in internal_keys:
            colors[internal_key] = color.name()
        self._pending["ui_colors"] = colors
        self._update_color_button(option_label, color.name())

    def _update_color_button(self, option_label: str, color_value: str):
        color = QColor(color_value)
        if not color.isValid():
            color = QColor(DEFAULT_UI_COLORS[self._color_option_keys(option_label)[0]])
        hex_color = color.name().upper()
        text_color = "#14141A" if color.lightness() >= 150 else "#FFFFFF"
        button = self.color_buttons.get(option_label)
        if button is None:
            return
        button.setProperty("parallel_theme_managed", False)
        button.setText(f"{hex_color}  ·  Change")
        button.setStyleSheet(
            f"QPushButton {{ background: {hex_color}; color: {text_color}; "
            "border: 1px solid #555563; padding: 7px 10px; font-weight: 700; }"
            "QPushButton:hover { border: 1px solid white; }"
            "QPushButton:disabled { color: #777; background: #30303c; }"
        )

    def _set_hotkey(self, attr: str, value: str):
        if not value:
            return
        hotkeys = dict(self._pending["hotkeys"])
        hotkeys[attr] = value
        self._pending["hotkeys"] = hotkeys

    def _choose_theme(self, *_args):
        """Apply the picked theme + accent to the colour swatches (saved on Save & Close)."""
        theme = self.theme_combo.currentText()
        accent = self.accent_combo.currentData() or DEFAULT_ACCENT
        palette = build_palette(theme, accent)
        self._pending["ui_theme"] = theme
        self._pending["ui_accent"] = accent
        self._pending["ui_colors"] = palette
        for label, internal_keys, _description in self.COLOR_OPTIONS:
            self._update_color_button(label, palette[internal_keys[0]])
        self._refresh_accent_swatches(theme)

    def _refresh_accent_swatches(self, theme: str):
        current = self.accent_combo.currentData()
        self.accent_combo.blockSignals(True)
        for index in range(self.accent_combo.count()):
            name = self.accent_combo.itemData(index)
            pixmap = QPixmap(16, 16)
            pixmap.fill(QColor(accent_swatch(name, theme)))
            self.accent_combo.setItemIcon(index, QIcon(pixmap))
        self.accent_combo.setCurrentIndex(max(0, self.accent_combo.findData(current)))
        self.accent_combo.blockSignals(False)

    def _reset(self):
        self._pending["ui_theme"] = DEFAULT_THEME
        self._pending["ui_accent"] = DEFAULT_ACCENT
        self.theme_combo.blockSignals(True)
        self.theme_combo.setCurrentText(DEFAULT_THEME)
        self.theme_combo.blockSignals(False)
        self.accent_combo.blockSignals(True)
        self.accent_combo.setCurrentIndex(max(0, self.accent_combo.findData(DEFAULT_ACCENT)))
        self.accent_combo.blockSignals(False)
        self._refresh_accent_swatches(DEFAULT_THEME)
        self._pending["ui_colors"] = {}
        self._pending["ui_font_family"] = "Segoe UI"
        self._pending["ui_font_size"] = 12
        self._pending["ui_table_text_alignment"] = "left"
        for label, internal_keys, _description in self.COLOR_OPTIONS:
            self._update_color_button(label, DEFAULT_UI_COLORS[internal_keys[0]])
        self.font_combo.setCurrentFont(QFont("Segoe UI"))
        self.font_size.setValue(12)
        self.table_alignment.setCurrentText("Left")


class BuyerListDialog(QDialog):
    def __init__(
        self,
        result: dict,
        on_copy: Callable[[str, str, str], bool],
        parent=None,
    ):
        super().__init__(parent)
        self.result = dict(result)
        self.on_copy = on_copy
        self.current_whisper = ""
        self.setWindowTitle(f"Available buyers - {self.result.get('display_name', '')}")
        self.resize(600, 420)

        layout = QVBoxLayout(self)
        title = QLabel(f"Available buyers for {self.result.get('display_name', '')}")
        title.setObjectName("Title")
        layout.addWidget(title)

        self.status = QLabel("Select a buyer to preview their WTS whisper, then copy it when ready.")
        self.status.setObjectName("Muted")
        layout.addWidget(self.status)

        self.buyer_list = QListWidget()
        self.buyer_list.setMinimumHeight(190)
        self.buyer_list.itemClicked.connect(self._select_buyer)
        self.buyer_list.itemActivated.connect(self._select_buyer)
        layout.addWidget(self.buyer_list)

        self.whisper = QTextEdit()
        self.whisper.setReadOnly(True)
        self.whisper.setMaximumHeight(88)
        layout.addWidget(self.whisper)

        for order in self.result.get("top_orders", []) or []:
            item = QListWidgetItem(
                f"{order.get('price', '?')}p x{order.get('quantity', '?')}  "
                f"{order.get('buyer', '')} ({order.get('status', '')})"
            )
            item.setData(Qt.UserRole, dict(order))
            self.buyer_list.addItem(item)

        footer = QHBoxLayout()
        footer.addStretch()
        self.copy_button = _button("💬 Copy WTS whisper", C_GREEN, "white")
        self.copy_button.setEnabled(False)
        self.copy_button.clicked.connect(self._copy_current)
        close = _button("Close", C_BG3)
        close.clicked.connect(self.accept)
        footer.addWidget(self.copy_button)
        footer.addWidget(close)
        layout.addLayout(footer)

        if self.buyer_list.count():
            self.buyer_list.setCurrentRow(0)
            self._select_buyer(self.buyer_list.currentItem())
        else:
            self.status.setText("No active buyers found.")

    def _select_buyer(self, item: QListWidgetItem | None):
        if item is None:
            return
        order = item.data(Qt.UserRole) or {}
        self.current_whisper = str(order.get("whisper", "") or "")
        self.whisper.setPlainText(self.current_whisper)
        self.copy_button.setEnabled(bool(self.current_whisper))
        buyer = str(order.get("buyer", "") or "")
        price = order.get("price", "?")
        self.status.setText(f"Buyer selected: {buyer} at {price}p.")

    def _copy_current(self):
        self.on_copy(
            self.current_whisper,
            "WTS whisper copied to clipboard.",
            "No buyer whisper to copy.",
        )


class _WindowsDashboardFrame:
    """Keep Windows resizing and Snap with Qt-drawn caption buttons."""

    class MonitorInfo(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT),
                    ("work", wintypes.RECT), ("flags", wintypes.DWORD)]

    class MinMaxInfo(ctypes.Structure):
        _fields_ = [("reserved", wintypes.POINT), ("max_size", wintypes.POINT),
                    ("max_position", wintypes.POINT), ("min_track", wintypes.POINT),
                    ("max_track", wintypes.POINT)]

    def __init__(self, window):
        self.window = window
        self.hwnd = None
        self.pressed = None
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        signatures = {
            "GetWindowLongPtrW": ([wintypes.HWND, ctypes.c_int], ctypes.c_ssize_t),
            "SetWindowLongPtrW": ([wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t], ctypes.c_ssize_t),
            "SetWindowPos": ([wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                              ctypes.c_int, ctypes.c_int, wintypes.UINT], wintypes.BOOL),
            "ScreenToClient": ([wintypes.HWND, ctypes.POINTER(wintypes.POINT)], wintypes.BOOL),
            "GetDpiForWindow": ([wintypes.HWND], wintypes.UINT),
            "GetSystemMetricsForDpi": ([ctypes.c_int, wintypes.UINT], ctypes.c_int),
            "MonitorFromWindow": ([wintypes.HWND, wintypes.DWORD], wintypes.HANDLE),
            "GetMonitorInfoW": ([wintypes.HANDLE, ctypes.POINTER(self.MonitorInfo)], wintypes.BOOL),
            "SetCapture": ([wintypes.HWND], wintypes.HWND),
            "ReleaseCapture": ([], wintypes.BOOL),
            "ShowWindow": ([wintypes.HWND, ctypes.c_int], wintypes.BOOL),
        }
        for name, (args, result) in signatures.items():
            function = getattr(self.user32, name)
            function.argtypes, function.restype = args, result

    def configure(self):
        self.hwnd = wintypes.HWND(int(self.window.winId()))
        style = self.user32.GetWindowLongPtrW(self.hwnd, -16)
        # Retain the native resize/system-menu/maximize capabilities, but no
        # Windows caption. Qt paints and operates the three buttons itself.
        desired = (style | 0x000F0000) & ~0x00C00000
        if style != desired:
            self.user32.SetWindowLongPtrW(self.hwnd, -16, desired)
            self.user32.SetWindowPos(self.hwnd, None, 0, 0, 0, 0, 0x0037)
        dwm = ctypes.WinDLL("dwmapi")
        margins = (ctypes.c_int * 4)(1, 1, 1, 1)
        dwm.DwmExtendFrameIntoClientArea.argtypes = [wintypes.HWND, ctypes.c_void_p]
        dwm.DwmExtendFrameIntoClientArea(self.hwnd, ctypes.byref(margins))
        corners = ctypes.c_int(2)  # DWMWCP_ROUND, ignored on Windows 10.
        dwm.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        dwm.DwmSetWindowAttribute(self.hwnd, 33, ctypes.byref(corners), ctypes.sizeof(corners))

    def point(self, packed, screen):
        point = wintypes.POINT(ctypes.c_short(packed & 0xFFFF).value,
                               ctypes.c_short((packed >> 16) & 0xFFFF).value)
        if screen:
            self.user32.ScreenToClient(self.hwnd, ctypes.byref(point))
        scale = self.window.devicePixelRatioF()
        return QPoint(round(point.x / scale), round(point.y / scale))

    def minimize(self):
        # Let Windows retain the native restore state. Qt can also classify a
        # borderless maximized window as fullscreen when it fills the monitor;
        # showMinimized() then reapplies fullscreen styles during this change.
        self.user32.ShowWindow(self.hwnd, 6)  # SW_MINIMIZE

    def caption_buttons(self):
        return ((8, self.window.window_minimize_button),
                (9, self.window.window_maximize_button))

    def caption_rect(self, button):
        return QRect(button.mapTo(self.window, QPoint()), button.size())

    def caption_at(self, point):
        if self.window.isEnabled():
            for hit, button in self.caption_buttons():
                if button.isEnabled() and self.caption_rect(button).contains(point):
                    return hit, button
        return 1, None  # HTCLIENT

    def hover(self, current=None):
        for _, button in self.caption_buttons():
            active = button is current
            if bool(button.property("parallel_caption_hover")) != active:
                button.setProperty("parallel_caption_hover", active)
                button.style().unpolish(button)
                button.style().polish(button)
                button.update()

    def cancel_press(self):
        button, self.pressed = self.pressed, None
        if button is not None:
            button.setDown(False)

    def handle(self, msg):
        window = self.window
        if msg.message == 0x0024:  # WM_GETMINMAXINFO: maximize to the work area.
            monitor = self.user32.MonitorFromWindow(self.hwnd, 2)
            info = self.MonitorInfo()
            info.size = ctypes.sizeof(info)
            if self.user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
                limits = self.MinMaxInfo.from_address(msg.lParam)
                limits.max_position.x = info.work.left - info.monitor.left
                limits.max_position.y = info.work.top - info.monitor.top
                limits.max_size.x = info.work.right - info.work.left
                limits.max_size.y = info.work.bottom - info.work.top
                scale = window.devicePixelRatioF()
                # A high-DPI monitor can have a smaller logical work area than
                # the preferred minimum. Maximizing must still fit that screen.
                limits.min_track.x = min(round(window.minimumWidth() * scale), limits.max_size.x)
                limits.min_track.y = min(round(window.minimumHeight() * scale), limits.max_size.y)
                return True, 0
        elif msg.message == 0x0084:  # WM_NCHITTEST
            point = self.point(msg.lParam, True)
            if not window.isMaximized() and not window.isFullScreen():
                dpi = self.user32.GetDpiForWindow(self.hwnd)
                border = (self.user32.GetSystemMetricsForDpi(32, dpi)
                          + self.user32.GetSystemMetricsForDpi(92, dpi)) / window.devicePixelRatioF()
                left, right = point.x() < border, point.x() >= window.width() - border
                top, bottom = point.y() < border, point.y() >= window.height() - border
                if left:
                    return True, 13 if top else (16 if bottom else 10)
                if right:
                    return True, 14 if top else (17 if bottom else 11)
                if top or bottom:
                    return True, 12 if top else 15
            hit, button = self.caption_at(point)
            self.hover(button)
            return True, hit  # HTMINBUTTON / HTMAXBUTTON / HTCLIENT
        elif msg.message == 0x0021 and (msg.lParam & 0xFFFF) in (8, 9):
            # WM_MOUSEACTIVATE: activate without discarding the caption click.
            return True, 1  # MA_ACTIVATE
        elif msg.message in (0x00A1, 0x00A3) and msg.wParam in (8, 9):
            # NC button events bypass QPushButton. Route both halves of the
            # click back to the widget, including minimize from a maximized
            # window, without mixing Qt client and native caption input paths.
            self.cancel_press()
            _, button = self.caption_at(self.point(msg.lParam, True))
            if button is not None:
                self.pressed = button
                button.setDown(True)
                self.user32.SetCapture(self.hwnd)
            return True, 0
        elif msg.message in (0x00A2, 0x0202) and self.pressed is not None:
            button = self.pressed
            inside = self.caption_rect(button).contains(self.point(msg.lParam, msg.message == 0x00A2))
            self.cancel_press()
            self.user32.ReleaseCapture()
            if inside and window.isEnabled() and button.isEnabled():
                button.click()
            return True, 0
        elif msg.message == 0x0200 and self.pressed is not None:  # Captured client mouse move.
            self.pressed.setDown(self.caption_rect(self.pressed).contains(self.point(msg.lParam, False)))
            return True, 0
        elif msg.message in (0x001F, 0x0215):  # WM_CANCELMODE / WM_CAPTURECHANGED
            self.cancel_press()
        elif msg.message == 0x00A0 and msg.wParam in (8, 9):  # WM_NCMOUSEMOVE
            _, button = self.caption_at(self.point(msg.lParam, True))
            self.hover(button)
            return True, 0
        elif msg.message == 0x02A2:  # WM_NCMOUSELEAVE
            self.hover()
        return False, 0


class _DashboardHeader(QWidget):
    """Use the existing branding area as the system window drag surface."""

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            handle = self.window().windowHandle()
            if handle is not None and handle.startSystemMove():
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            window = self.window()
            window.showNormal() if window.isMaximized() else window.showMaximized()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class _ProgressItem(QTableWidgetItem):
    """Sorts by completion ratio (UserRole+1) rather than by the label text."""

    def __lt__(self, other):
        mine, theirs = self.data(Qt.UserRole + 1), other.data(Qt.UserRole + 1)
        if isinstance(mine, (int, float)) and isinstance(theirs, (int, float)):
            return mine < theirs
        return super().__lt__(other)


class _SetProgressDelegate(QStyledItemDelegate):
    """Label plus a thin progress bar; complete sets use the accent colour."""

    BAR_HEIGHT = 4

    def paint(self, painter, option, index):
        ratio = index.data(Qt.UserRole + 1)
        if not isinstance(ratio, (int, float)) or ratio < 0:
            super().paint(painter, option, index)
            return
        text_option = QStyleOptionViewItem(option)
        text_option.rect = option.rect.adjusted(0, 0, 0, -(self.BAR_HEIGHT + 8))
        text_option.font = _mono_font(option.font)
        super().paint(painter, text_option, index)
        track = QRect(option.rect.left() + 8, option.rect.bottom() - self.BAR_HEIGHT - 6,
                      option.rect.width() - 16, self.BAR_HEIGHT)
        painter.save()
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(C_BG3))
        painter.drawRect(track)
        fill = QColor(C_GOLD if ratio >= 1 else C_BLUE)
        painter.setBrush(fill)
        painter.drawRect(QRect(track.left(), track.top(), round(track.width() * min(1.0, ratio)), track.height()))
        painter.restore()


def _market_item_names() -> dict[str, str]:
    """warframe.market display name -> url_name, from the cached item list (empty if unavailable)."""
    try:
        with open(config.ITEMS_CACHE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return {str(k): str(v) for k, v in data.items()}
    except Exception:
        return {}


def _ask_sold(parent, entries: list[tuple[str, str, int, int]]) -> list[tuple[str, str, int, int]]:
    """Ask which manually removed items were sold; returns the ones to add to the Sales log."""
    from trading_tools_ui import ask_sold   # imported late: it imports this module
    return ask_sold(parent, entries)


def _ask_removed(parent, entries: list[tuple[str, str, int, int]]):
    """Ask how many of each listing are being removed; None when cancelled."""
    from trading_tools_ui import ask_removed   # imported late: it imports this module
    return ask_removed(parent, entries)


class ItemEditDialog(QDialog):
    """Add an item by hand, or fix the name/quantity of one the scanner got wrong."""

    def __init__(self, parent, names: dict[str, str], name: str = "", quantity: int = 1):
        super().__init__(parent)
        self.setWindowTitle("Edit item" if name else "Add item")
        self.setMinimumWidth(420)
        self._names = names
        self._by_folded = {k.casefold(): (k, v) for k, v in names.items()}
        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        layout.addWidget(QLabel("Item name (start typing and pick from the list):"))
        self.name_input = QLineEdit(name)
        self.name_input.setAccessibleName("Item name")
        completer = QCompleter(sorted(names), self.name_input)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        completer.setFilterMode(Qt.MatchContains)
        self.name_input.setCompleter(completer)
        layout.addWidget(self.name_input)
        layout.addWidget(QLabel("Quantity:"))
        self.quantity_input = QSpinBox()
        self.quantity_input.setRange(1, 9999)
        self.quantity_input.setValue(max(1, int(quantity)))
        layout.addWidget(self.quantity_input)
        self.error = QLabel("")
        self.error.setStyleSheet(f"color: {C_RED};")
        layout.addWidget(self.error)
        row = QHBoxLayout()
        row.addStretch()
        cancel = _button("Cancel", C_BG3, C_TEXT)
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        self.ok_button = _button("Save", C_GREEN, "white")
        self.ok_button.clicked.connect(self._accept)
        row.addWidget(self.ok_button)
        layout.addLayout(row)
        self.result_item: tuple[str, str, int] | None = None

    def _accept(self):
        found = self._by_folded.get(self.name_input.text().strip().casefold())
        if found is None:
            self.error.setText("That name is not on warframe.market. Pick one from the suggestions.")
            return
        self.result_item = (found[1], found[0], self.quantity_input.value())
        self.accept()


class OwnedInventoryPage(QWidget):
    """Everything Parallel knows you own, with listing state and set completion."""

    sets_refreshed = Signal(str)
    listings_checked = Signal(str)
    removal_done = Signal(str, object)
    lowered = Signal(str)

    FILTERS = [
        "All items",
        "Can build a set now",
        "Missing 1-2 parts",
        "Prime parts",
        "Listed on market",
        "Not listed",
        "On Mastery List",
    ]

    def __init__(self, store: AccountStore, notify: Callable[[str, str, int], None] | None = None):
        super().__init__()
        self.store = store
        self.catalog = SetCatalog()
        # Set slugs on the Mastery List; supplied by the dashboard so items can show a star.
        self.mastery_slugs: Callable[[], set[str]] = lambda: set()
        self._notify_cb = notify
        self._refreshing = False
        self._auto_refreshed = False
        self.sets_refreshed.connect(self._finish_refresh)
        self.listings_checked.connect(self._finish_check_listings)
        self.removal_done.connect(self._finish_removal)
        self.lowered.connect(self._finish_lowered)
        self.update_listings: Callable[[dict], str] | None = None
        self.delete_listings: Callable[[list[str]], str] | None = None
        self.refresh_listings: Callable[[], str] | None = None
        self._checking = False
        self._listed_before: set[str] = set()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        bar_frame = QFrame()
        bar_frame.setObjectName("InventoryStatus")
        bar_rows = QVBoxLayout(bar_frame)
        bar_rows.setContentsMargins(12, 9, 12, 9)
        bar_rows.setSpacing(8)
        bar = QHBoxLayout()          # top row: summary, filter, search, set data
        bar.setSpacing(10)
        bar2 = QHBoxLayout()         # second row: actions on the selected items
        bar2.setSpacing(10)
        bar_rows.addLayout(bar)
        bar_rows.addLayout(bar2)
        self.summary = QLabel("")
        self.summary.setObjectName("InventorySummary")
        self.summary.setMinimumHeight(32)
        bar.addWidget(self.summary, 1)
        self.filter_combo = QComboBox()
        self.filter_combo.addItems(self.FILTERS)
        self.filter_combo.currentIndexChanged.connect(lambda _i: self._apply_filters())
        bar.addWidget(self.filter_combo)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search by name...")
        self.search.setAccessibleName("Search owned items by name")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(240)
        self.search.setMaximumWidth(340)
        self.search.textChanged.connect(lambda _t: self._apply_filters())
        bar.addWidget(self.search)
        self.refresh_button = _button("Refresh set data", C_BG3, C_TEXT)
        self.refresh_button.setToolTip(
            "Looks up how many parts each set needs on warframe.market (cached after the first time)"
        )
        self.refresh_button.clicked.connect(lambda: self.refresh_sets(manual=True))
        bar.addWidget(self.refresh_button)
        self.select_all_button = _button("Select all", C_BG3, C_TEXT)
        self.select_all_button.setToolTip("Selects every row; press again to clear the selection")
        self.select_all_button.clicked.connect(self._toggle_select_all)
        bar.addWidget(self.select_all_button)
        self.add_to_mastery: Callable[[str], None] | None = None
        self.sell_items: Callable[[list[str]], None] | None = None
        self.sell_button = _button("Sell selected on warframe.market", C_GREEN, "white")
        self.sell_button.setToolTip(
            "Opens the same review window as an inventory scan for the selected items, "
            "with prices. Nothing is listed until you confirm there."
        )
        self.sell_button.clicked.connect(self._sell_selected)
        bar2.addWidget(self.sell_button)
        self.mastery_button = _button("Add set to Mastery List", C_GREEN, "white")
        self.mastery_button.setToolTip("Adds the set of the selected item to the Mastery List tab")
        self.mastery_button.clicked.connect(self._add_selected_to_mastery)
        bar2.addWidget(self.mastery_button)
        self.get_api: Callable[[], object] = lambda: None
        self.compare_button = _button("Set vs parts", C_BG3, C_TEXT)
        self.compare_button.setToolTip(
            "For the selected item's set: is the whole set worth more than selling the parts one by one?"
        )
        self.compare_button.clicked.connect(self._compare_selected_set)
        bar2.addWidget(self.compare_button)
        self.combine_set: Callable[[str], None] | None = None
        self.combine_button = _button("Combine set", C_GREEN, "white")
        self.combine_button.setToolTip(
            "Lists one full set from the selected item's parts and lowers the listings of those parts so the "
            "same items are not sold twice. You choose the price and confirm every change."
        )
        self.combine_button.clicked.connect(self._combine_selected_set)
        bar2.addWidget(self.combine_button)
        self.combine_all_sets: Callable[[], None] | None = None
        self.combine_all_button = _button("Combine all ready sets", C_GREEN, "white")
        self.combine_all_button.setToolTip(
            "Finds every set whose parts are all on your Item List and not yet listed as a set, then lists "
            "them together and lowers the listings of their parts. You choose the prices and confirm every change."
        )
        self.combine_all_button.clicked.connect(self._combine_all_ready)
        bar2.addWidget(self.combine_all_button)
        self.add_to_watchlist: Callable[[list[tuple[str, str]]], None] | None = None
        self.watch_button = _button("Add to watchlist", C_BG3, C_TEXT)
        self.watch_button.setToolTip("Sends the selected items to Trading Tools, Watchlist")
        self.watch_button.clicked.connect(self._watch_selected)
        bar2.addWidget(self.watch_button)
        self.watch_missing_button = _button("Watch still-needed parts", C_BG3, C_TEXT)
        self.watch_missing_button.setToolTip(
            "For the sets of the selected items, sends only the parts you still need to the Watchlist"
        )
        self.watch_missing_button.clicked.connect(self._watch_missing)
        bar2.addWidget(self.watch_missing_button)
        bar2.addStretch(1)
        layout.addWidget(bar_frame)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["Item", "Owned", "Listed", "Set", "Set progress", "Still needed"]
        )
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setSortingEnabled(True)
        _prepare_table(self.table, [300, 80, 140, 220, 140, 360], stretch_column=5)
        self.table.horizontalHeader().setSectionsClickable(True)
        self.table.setItemDelegateForColumn(4, _SetProgressDelegate(self.table))
        self.table.verticalHeader().setDefaultSectionSize(52)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.ExtendedSelection)
        self.table.itemSelectionChanged.connect(self._sync_select_all_label)
        layout.addWidget(self.table, 1)

        footer_frame = QFrame()
        footer_frame.setObjectName("Toolbar")
        footer = QHBoxLayout(footer_frame)
        footer.setContentsMargins(12, 10, 12, 10)
        footer.setSpacing(10)
        self.items_changed: Callable[[], None] | None = None
        self.remove_button = _button("Remove selected items", C_RED, "white")
        self.remove_button.setToolTip(
            "Remove items from this list, e.g. after they sold or if they were detected wrongly. "
            "If an item is listed on warframe.market you are asked whether to delete that listing "
            "too. Hold Ctrl or Shift to pick several."
        )
        self.remove_button.clicked.connect(self._remove_selected_items)
        footer.addWidget(self.remove_button)
        self.add_item_button = _button("Add item", C_GREEN, "white")
        self.add_item_button.setToolTip("Add an item by hand that the scanner missed")
        self.add_item_button.clicked.connect(lambda: self._edit_item(None))
        footer.addWidget(self.add_item_button)
        self.edit_item_button = _button("Edit selected item", C_BG3, C_TEXT)
        self.edit_item_button.setToolTip(
            "Fix the name or quantity of the selected item (you can also double-click a row)"
        )
        self.edit_item_button.clicked.connect(self._edit_selected)
        footer.addWidget(self.edit_item_button)
        self.table.doubleClicked.connect(lambda _index: self._edit_selected())
        self.check_button = _button("Check my listings", C_BG3, C_TEXT)
        self.check_button.setToolTip(
            "Compares your list with what is on warframe.market right now. Items that were listed "
            "before but are gone (sold or deleted) can be removed from this list."
        )
        self.check_button.clicked.connect(self._check_listings)
        footer.addWidget(self.check_button)
        footer.addStretch()
        layout.addWidget(footer_frame)

        self.reload()

    def _check_listings(self):
        if self._checking or self.refresh_listings is None:
            return
        self._checking = True
        self.check_button.setEnabled(False)
        self.summary.setText("Checking warframe.market...")
        self._listed_before = {url for url, listing in self.store.listings.items() if listing.quantity > 0}

        def worker():
            try:
                message = self.refresh_listings()
            except Exception as e:
                message = f"ERROR: Could not check listings: {e}"
            self.listings_checked.emit(message)

        threading.Thread(target=worker, daemon=True).start()

    def _finish_check_listings(self, message: str):
        self._checking = False
        self.check_button.setEnabled(True)
        self.reload()
        if self.items_changed is not None:
            self.items_changed()
        if message.startswith("ERROR") or message.startswith("Not authenticated"):
            if self._notify_cb is not None:
                self._notify_cb(message, "error", 5000)
            return
        listed_now = {url for url, listing in self.store.listings.items() if listing.quantity > 0}
        gone = sorted(
            (url for url in self._listed_before - listed_now if url in self.store.items),
            key=lambda url: self.store.display_name(url).casefold(),
        )
        if not gone:
            if self._notify_cb is not None:
                self._notify_cb(f"Up to date: {len(listed_now)} items are listed on warframe.market.", "info", 4000)
            return
        names = "\n".join(f"  • {self.store.display_name(url)}" for url in gone[:15])
        if len(gone) > 15:
            names += f"\n  …and {len(gone) - 15} more"
        answer = QMessageBox.question(
            self,
            "No longer listed",
            f"{len(gone)} item(s) were listed before but are not on warframe.market any more "
            f"(sold or deleted):\n\n{names}\n\nRemove them from the Item List?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        removed = self.store.remove_items(gone)
        self.reload()
        if self.items_changed is not None:
            self.items_changed()
        if self._notify_cb is not None:
            self._notify_cb(f"Removed {removed} item{'s' if removed != 1 else ''} from your list.", "info", 3500)

    def _edit_selected(self):
        rows = sorted({index.row() for index in self.table.selectionModel().selectedRows()})
        if len(rows) != 1 or self.table.item(rows[0], 0) is None:
            if self._notify_cb is not None:
                self._notify_cb("Select one item to edit.", "warning", 3000)
            return
        self._edit_item(self.table.item(rows[0], 0).data(Qt.UserRole))

    def _edit_item(self, slug: str | None):
        names = _market_item_names()
        if not names:
            if self._notify_cb is not None:
                self._notify_cb("The item list is not loaded yet. Run a scan or try again shortly.", "warning", 4000)
            return
        current = self.store.items.get(slug) if slug else None
        dialog = ItemEditDialog(
            self, names, current.display_name if current else "", current.quantity if current else 1
        )
        if dialog.exec() != QDialog.Accepted or dialog.result_item is None:
            return
        url_name, display_name, quantity = dialog.result_item
        self.store.set_item(slug, url_name, display_name, quantity)
        self.reload()
        if self.items_changed is not None:
            self.items_changed()
        if self._notify_cb is not None:
            self._notify_cb(f"Saved {display_name} x{quantity}.", "info", 3000)

    def _sell_selected(self):
        rows = sorted({index.row() for index in self.table.selectionModel().selectedRows()})
        slugs = [self.table.item(row, 0).data(Qt.UserRole) for row in rows if self.table.item(row, 0) is not None]
        if not slugs:
            if self._notify_cb is not None:
                self._notify_cb("Select the item(s) you want to sell first (Ctrl or Shift for several).", "warning", 3500)
            return
        if self.sell_items is None:
            return
        self.sell_items(slugs)

    def _remove_selected_items(self):
        rows = sorted({index.row() for index in self.table.selectionModel().selectedRows()})
        slugs = [self.table.item(row, 0).data(Qt.UserRole) for row in rows if self.table.item(row, 0) is not None]
        if not slugs:
            if self._notify_cb is not None:
                self._notify_cb("Select the item(s) you want to remove first.", "warning", 3000)
            return
        self._pending_sales = {}
        sold = _ask_sold(self, [
            (slug, self.store.display_name(slug), int(self.store.items[slug].quantity) if slug in self.store.items else 1,
             int(self.store.listings[slug].platinum * max(1, self.store.items[slug].quantity))
             if slug in self.store.listings and slug in self.store.items else 0)
            for slug in slugs
        ])
        sales = {slug: (name, qty, plat) for slug, name, qty, plat in sold}
        # Some of an item sold (e.g. 1 of 2): record that many and keep the rest on the list.
        partial = {
            slug for slug, (_n, qty, _p) in sales.items()
            if slug in self.store.items and qty < int(self.store.items[slug].quantity)
        }
        self._pending_sales = {slug: sale for slug, sale in sales.items() if slug not in partial}
        slugs = [slug for slug in slugs if slug not in partial]

        def apply_partial_sales():
            lower = {}
            for slug in partial:
                name, qty, plat = sales[slug]
                listing = self.store.listings.get(slug)
                if listing is not None and int(listing.quantity) > qty and self.update_listings is not None:
                    lower[slug] = {
                        "price": listing.platinum, "quantity": int(listing.quantity) - qty, "visible": listing.visible,
                    }
                self.store.add_sale(slug, name, qty, plat, take_from_items=True)
            if lower and QMessageBox.question(
                self,
                "Lower the market listing too?",
                f"{len(lower)} of these are listed on warframe.market. Lower those listings by the number you sold "
                "(the rest stays listed)?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            ) == QMessageBox.StandardButton.Yes:
                def worker():
                    try:
                        message = self.update_listings(lower)
                    except Exception as e:
                        message = f"ERROR: {e}"
                    self.lowered.emit(message)
                threading.Thread(target=worker, daemon=True).start()

        if not slugs:
            apply_partial_sales()
            self.reload()
            if self.items_changed is not None:
                self.items_changed()
            if self._notify_cb is not None:
                self._notify_cb(f"Recorded {len(partial)} sale(s); the rest stays on your Item List.", "info", 4000)
            return
        names = ", ".join(self.store.display_name(slug) for slug in slugs[:3])
        if len(slugs) > 3:
            names += f" and {len(slugs) - 3} more"
        listed = [
            slug for slug in slugs
            if slug in self.store.listings and self.store.listings[slug].quantity > 0
        ] if self.delete_listings is not None else []
        note = (
            "Some of these are listed on warframe.market; you will be asked about those next."
            if listed else
            "This only changes Parallel. It does not touch your warframe.market listings."
        )
        answer = QMessageBox.question(
            self,
            "Remove from Item List?",
            f"Remove {names} from Parallel's list of items you own?\n\n{note}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            self._pending_sales = {}
            return
        apply_partial_sales()
        if listed:
            delete_market = QMessageBox.question(
                self,
                "Delete the market listing too?",
                f"{len(listed)} of these are listed on warframe.market. Delete those listings too?\n\n"
                "Choose Yes if they were sold. Choose No to keep the listings on the market.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            ) == QMessageBox.StandardButton.Yes
            if delete_market:
                self._delete_listings_then_forget(slugs, listed)
                return
        self._forget_items(slugs)
    def _forget_items(self, slugs: list[str], prefix: str = ""):
        pending = getattr(self, "_pending_sales", {})
        for slug in slugs:
            sale = pending.pop(slug, None)
            if sale is not None:   # only items that really leave the list are logged as sold
                name, quantity, platinum = sale
                self.store.add_sale(slug, name, quantity, platinum)
        removed = self.store.remove_items(slugs)
        self.reload()
        if self.items_changed is not None:
            self.items_changed()
        if self._notify_cb is not None:
            self._notify_cb(
                f"{prefix}Removed {removed} item{'s' if removed != 1 else ''} from your list.", "info", 3500
            )

    def _delete_listings_then_forget(self, slugs: list[str], listed: list[str]):
        self.remove_button.setEnabled(False)
        self.summary.setText("Deleting listings on warframe.market...")

        def worker():
            try:
                message = self.delete_listings(listed)
            except Exception as e:
                message = f"ERROR: {e}"
            self.removal_done.emit(message, slugs)

        threading.Thread(target=worker, daemon=True).start()

    def _finish_lowered(self, message: str):
        self.reload()
        if self._notify_cb is not None:
            self._notify_cb(message, "info", 5000)

    def _finish_removal(self, message: str, slugs: object):
        self.remove_button.setEnabled(True)
        # Keep any item whose listing could not be deleted, so nothing is left half done.
        keep = {slug for slug in slugs if slug in self.store.listings and self.store.listings[slug].quantity > 0}
        self._forget_items([slug for slug in slugs if slug not in keep], prefix=f"{message} ")
        if keep and self._notify_cb is not None:
            self._notify_cb(f"{len(keep)} listing(s) could not be deleted, so those items were kept.", "warning", 5000)

    # ── building rows ────────────────────────────────────────────
    def _owned_map(self) -> dict[str, int]:
        return {url: item.quantity for url, item in self.store.items.items() if item.quantity > 0}

    def reload(self):
        owned = self._owned_map()
        mastery = set(self.mastery_slugs())
        rows = []
        for url, qty in owned.items():
            item = self.store.items[url]
            listing = self.store.listing_for_item(url)   # arcanes: the ranked listing counts too
            set_slug = self.catalog.set_slug_for(url)
            status = self.catalog.status_for(set_slug, owned) if set_slug else None
            rows.append((item, qty, listing, status, bool(set_slug and set_slug in mastery)))

        self.table.setSortingEnabled(False)
        self.table.setUpdatesEnabled(False)
        try:
            self.table.setRowCount(0)
            for item, qty, listing, status, on_mastery in rows:
                row = self.table.rowCount()
                self.table.insertRow(row)
                is_listed = listing is not None and listing.quantity > 0
                # A part with no listing of its own still counts as listed when its full set is on the market.
                set_slug = self.catalog.set_slug_for(item.url_name)
                set_listing = self.store.listings.get(set_slug) if set_slug and set_slug != item.url_name else None
                in_set_listing = bool(set_listing is not None and set_listing.quantity > 0 and not is_listed)
                # ★ = its set is on the Mastery List, $ = listed on warframe.market
                marks = ("  ★" if on_mastery else "") + ("  $" if is_listed else "")
                name_item = _table_item(item.display_name + marks)
                name_item.setData(Qt.UserRole, item.url_name)
                self.table.setItem(row, 0, name_item)
                qty_item = QTableWidgetItem()
                qty_item.setData(Qt.DisplayRole, int(qty))
                qty_item.setTextAlignment(_table_text_alignment())
                self.table.setItem(row, 1, qty_item)
                if listing is not None and listing.quantity > 0:
                    state = f"{listing.quantity} @ {listing.platinum}p"
                    if not listing.visible:
                        state += " (hidden)"
                elif in_set_listing:
                    state = f"Set listed ({set_listing.quantity} @ {set_listing.platinum}p)"
                else:
                    state = "—"
                self.table.setItem(row, 2, _table_item(state))

                if status is None:
                    set_text, progress, needed, tag = "—", "—", "", ""
                    sort_value = -1
                else:
                    set_text = status.set_name
                    buildable = status.buildable
                    if buildable > 0:
                        progress = f"Complete ×{buildable}"
                        tag = "can_build"
                    elif status.set_owned:
                        progress = "Set item held"
                        tag = ""
                    else:
                        progress = f"{status.parts_have}/{status.parts_total} parts"
                        tag = "near" if 0 < sum(p.missing for p in status.missing_parts) <= 2 else ""
                    needed = ", ".join(
                        f"{p.name.replace(status.set_name.removesuffix(' Set') + ' ', '')} ×{p.missing}"
                        for p in status.missing_parts
                    )
                    sort_value = status.parts_have / max(1, status.parts_total)
                self.table.setItem(row, 3, _table_item(set_text))
                progress_item = _ProgressItem(progress)
                progress_item.setTextAlignment(_table_text_alignment())
                progress_item.setData(Qt.UserRole + 1, sort_value)
                self.table.setItem(row, 4, progress_item)
                self.table.setItem(row, 5, _table_item(needed))

                for column in range(6):
                    cell = self.table.item(row, column)
                    cell.setData(Qt.UserRole + 2, tag)
                    cell.setData(Qt.UserRole + 3, is_listed or in_set_listing)
                    cell.setData(Qt.UserRole + 4, "prime" in item.url_name)
                    cell.setData(Qt.UserRole + 5, on_mastery)
                    if tag == "can_build":
                        cell.setForeground(QColor(C_GOLD))
                    elif tag == "near":
                        cell.setForeground(QColor(C_BLUE if QColor(C_BG).lightness() > 140 else C_GOLD2))
                self.table.item(row, 1).setFont(_mono_font(self.table.font()))
                self.table.item(row, 2).setFont(_mono_font(self.table.font()))
                if is_listed or in_set_listing:
                    # Listed items stand out in green on the "Listed" column.
                    self.table.item(row, 2).setForeground(QColor(C_GREEN))
        finally:
            self.table.setUpdatesEnabled(True)
            self.table.setSortingEnabled(True)
        self._apply_filters()

    def _apply_filters(self):
        query = self.search.text().strip().casefold()
        mode = self.filter_combo.currentText()
        shown = buildable = 0
        for row in range(self.table.rowCount()):
            name = self.table.item(row, 0)
            tag = name.data(Qt.UserRole + 2)
            listed = bool(name.data(Qt.UserRole + 3))
            prime = bool(name.data(Qt.UserRole + 4))
            visible = not query or query in name.text().casefold()
            if mode == "Can build a set now":
                visible = visible and tag == "can_build"
            elif mode == "Missing 1-2 parts":
                visible = visible and tag == "near"
            elif mode == "Prime parts":
                visible = visible and prime
            elif mode == "Listed on market":
                visible = visible and listed
            elif mode == "Not listed":
                visible = visible and not listed
            elif mode == "On Mastery List":
                visible = visible and bool(name.data(Qt.UserRole + 5))
            self.table.setRowHidden(row, not visible)
            shown += 1 if visible else 0
            buildable += 1 if tag == "can_build" else 0
        total = self.table.rowCount()
        complete_sets = len({
            self.catalog.set_slug_for(self.table.item(r, 0).data(Qt.UserRole))
            for r in range(total)
            if self.table.item(r, 0).data(Qt.UserRole + 2) == "can_build"
        })
        self.summary.setText(
            f"{shown} of {total} items  ·  {complete_sets} set{'s' if complete_sets != 1 else ''} ready to build"
            "  ·  ★ on Mastery List   $ listed on market"
        )

    def _add_selected_to_mastery(self):
        row = self.table.currentRow()
        item = self.table.item(row, 0) if row >= 0 else None
        if item is None or self.add_to_mastery is None:
            if self._notify_cb is not None:
                self._notify_cb("Select an item first.", "warning", 3000)
            return
        self.add_to_mastery(item.data(Qt.UserRole))

    def _selected_slugs(self) -> list[str]:
        rows = sorted({index.row() for index in self.table.selectionModel().selectedRows()})
        return [self.table.item(row, 0).data(Qt.UserRole) for row in rows if self.table.item(row, 0) is not None]

    def _watch_selected(self):
        slugs = self._selected_slugs()
        if not slugs:
            if self._notify_cb is not None:
                self._notify_cb("Select the item(s) first (Ctrl or Shift for several, or Select all).", "warning", 3500)
            return
        if self.add_to_watchlist is not None:
            self.add_to_watchlist([(slug, self.store.display_name(slug)) for slug in slugs])

    def _watch_missing(self):
        slugs = self._selected_slugs()
        if not slugs:
            if self._notify_cb is not None:
                self._notify_cb("Select the item(s) first (Ctrl or Shift for several, or Select all).", "warning", 3500)
            return
        owned = self._owned_map()
        wanted: dict[str, str] = {}
        for slug in slugs:
            set_slug = self.catalog.set_slug_for(slug)
            status = self.catalog.status_for(set_slug, owned) if set_slug else None
            for part in (status.missing_parts if status else []):
                wanted[part.slug] = part.name
        if not wanted:
            if self._notify_cb is not None:
                self._notify_cb("Nothing is missing for the selected sets.", "info", 3500)
            return
        if self.add_to_watchlist is not None:
            self.add_to_watchlist(sorted(wanted.items(), key=lambda kv: kv[1]))

    def _compare_selected_set(self):
        row = self.table.currentRow()
        item = self.table.item(row, 0) if row >= 0 else None
        api = self.get_api()
        if item is None and not self._selected_slugs():
            if self._notify_cb is not None:
                self._notify_cb("Select one or more items first.", "warning", 3000)
            return
        if api is None:
            if self._notify_cb is not None:
                self._notify_cb("Log in to warframe.market first (Login / Token).", "warning", 4000)
            return
        set_slugs: list[str] = []
        for slug in self._selected_slugs() or ([item.data(Qt.UserRole)] if item is not None else []):
            set_slug = self.catalog.set_slug_for(slug)
            if set_slug and set_slug not in set_slugs:
                set_slugs.append(set_slug)
        if not set_slugs:
            if self._notify_cb is not None:
                self._notify_cb("None of the selected items are part of a set. Try Refresh set data.", "warning", 4000)
            return
        from trading_tools_ui import SetCompareDialog   # imported late: it imports this module
        SetCompareDialog(self, api, self.catalog, set_slugs, self._owned_map()).exec()

    def _combine_selected_set(self):
        slugs = self._selected_slugs()
        notify = self._notify_cb or (lambda *args: None)
        if len(slugs) != 1:
            notify("Select one part of the set you want to combine.", "warning", 3500)
            return
        set_slug = self.catalog.set_slug_for(slugs[0])
        status = self.catalog.status_for(set_slug, self._owned_map()) if set_slug else None
        if status is None or not status.parts:
            notify("That item is not part of a set. Try Refresh set data.", "warning", 4000)
            return
        if status.buildable < 1:
            missing = ", ".join(part.name for part in status.missing_parts[:4])
            notify(f"You can not combine {status.set_name} yet. Missing: {missing}.", "warning", 6000)
            return
        if self.combine_set is None:
            return
        parts = "\n".join(f"• {part.name}" + (f" x{part.needed}" if part.needed > 1 else "") for part in status.parts)
        answer = QMessageBox.question(
            self, "Combine set?",
            f"Combine {status.set_name}?\n\nThis uses one of each part:\n{parts}\n\n"
            "Next you choose the set price, then you see exactly which part listings change before anything is sent.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.combine_set(status.set_slug)

    def _ready_sets(self):
        return [status for status in self.catalog.all_statuses(self._owned_map()) if status.buildable >= 1]

    def _combine_all_ready(self):
        notify = self._notify_cb or (lambda *args: None)
        ready = self._ready_sets()
        if not ready:
            notify("No set has all of its parts yet. Try Refresh set data if you expected one.", "warning", 4500)
            return
        if self.combine_all_sets is None:
            return
        names = "\n".join(f"• {status.set_name}" for status in ready[:15])
        more = f"\n...and {len(ready) - 15} more" if len(ready) > 15 else ""
        answer = QMessageBox.question(
            self, "Combine all ready sets?",
            f"{len(ready)} set(s) have all their parts:\n{names}{more}\n\n"
            "Next you choose each set price, then you see exactly which listings change before anything is sent. "
            "Sets you already have listed are skipped.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.combine_all_sets()

    def _toggle_select_all(self):
        from PySide6.QtCore import QItemSelectionModel
        visible = [r for r in range(self.table.rowCount()) if not self.table.isRowHidden(r)]
        selected = {i.row() for i in self.table.selectionModel().selectedRows()}
        if visible and set(visible) <= selected:
            self.table.clearSelection()
        else:
            model = self.table.selectionModel()
            for r in visible:
                model.select(self.table.model().index(r, 0),
                             QItemSelectionModel.Select | QItemSelectionModel.Rows)
        self._sync_select_all_label()

    def _sync_select_all_label(self):
        visible = {r for r in range(self.table.rowCount()) if not self.table.isRowHidden(r)}
        selected = {i.row() for i in self.table.selectionModel().selectedRows()}
        everything = bool(visible) and visible <= selected
        self.select_all_button.setText("Deselect all" if everything else "Select all")

    # ── set data refresh ─────────────────────────────────────────
    def _uncached_slugs(self) -> list[str]:
        return [
            url for url in self._owned_map()
            if ("prime" in url or url.endswith("_set")) and not self.catalog.is_known(url)
        ]

    def maybe_auto_refresh(self):
        """Fetch set data once, the first time the tab is opened."""
        if self._auto_refreshed:
            return
        self._auto_refreshed = True
        if self._uncached_slugs():
            self.refresh_sets(manual=False)

    def refresh_sets(self, manual: bool = True):
        if self._refreshing:
            return
        slugs = self._uncached_slugs()
        if manual:
            # A manual refresh also re-checks sets that are already cached.
            slugs = [u for u in self._owned_map() if "prime" in u or u.endswith("_set")]
            for slug in slugs:
                self.catalog.member_of.pop(slug, None)
        if not slugs:
            self.sets_refreshed.emit("Set data is already up to date.")
            return
        self._refreshing = True
        self.refresh_button.setEnabled(False)
        self.summary.setText(f"Looking up set data for {len(slugs)} items...")

        def worker():
            try:
                self.catalog.refresh(slugs)
                message = "Set data updated."
            except Exception as e:
                message = f"ERROR: Set lookup failed: {e}"
            self.sets_refreshed.emit(message)

        threading.Thread(target=worker, daemon=True).start()

    def _finish_refresh(self, message: str):
        self._refreshing = False
        self.refresh_button.setEnabled(True)
        self.reload()
        if self._notify_cb is not None:
            self._notify_cb(message, "error" if message.startswith("ERROR") else "info", 3500)


class MasteryListPage(QWidget):
    """Sets the user wants to build, with what is owned and what is still missing."""

    lookup_done = Signal(str, str)

    def __init__(self, store: AccountStore, catalog: SetCatalog, notify: Callable[[str, str, int], None] | None = None):
        super().__init__()
        self.store = store
        self.catalog = catalog
        self.mastery = MasteryList()
        self._notify_cb = notify
        self._busy = False
        self.lookup_done.connect(self._finish_lookup)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        bar_frame = QFrame()
        bar_frame.setObjectName("InventoryStatus")
        bar = QHBoxLayout(bar_frame)
        bar.setContentsMargins(12, 9, 12, 9)
        bar.setSpacing(10)
        self.summary = QLabel("")
        self.summary.setObjectName("InventorySummary")
        self.summary.setMinimumHeight(32)
        bar.addWidget(self.summary, 1)
        self.lookup = QLineEdit()
        self.lookup.setPlaceholderText("Look up a set, e.g. Kronen Prime Set")
        self.lookup.setAccessibleName("Set to add to the mastery list")
        self.lookup.setClearButtonEnabled(True)
        self.lookup.setMinimumWidth(300)
        self.lookup.returnPressed.connect(self._add_from_lookup)
        self._completer_model = QStringListModel()
        completer = QCompleter(self._completer_model, self.lookup)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        completer.setFilterMode(Qt.MatchContains)
        self.lookup.setCompleter(completer)
        bar.addWidget(self.lookup)
        self.add_button = _button("Add set to list", C_GREEN, "white")
        self.add_button.clicked.connect(self._add_from_lookup)
        bar.addWidget(self.add_button)
        layout.addWidget(bar_frame)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Set", "Part", "Needed", "Owned", "Missing", "Status"])
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        _prepare_table(self.table, [320, 260, 90, 90, 90, 160], stretch_column=1)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        layout.addWidget(self.table, 1)

        footer_frame = QFrame()
        footer_frame.setObjectName("Toolbar")
        footer = QHBoxLayout(footer_frame)
        footer.setContentsMargins(12, 10, 12, 10)
        footer.setSpacing(10)
        self.items_changed: Callable[[], None] | None = None
        self.remove_button = _button("Remove selected set", C_RED, "white")
        self.remove_button.clicked.connect(self._remove_selected)
        self.not_owned_button = _button("I don't own this part", C_BG3, C_TEXT)
        self.not_owned_button.setToolTip(
            "Select a part row that is counted as owned by mistake and forget it. "
            "Only changes Parallel, never your warframe.market listings."
        )
        self.not_owned_button.clicked.connect(self._remove_selected_part)
        self.copy_button = _button("Copy shopping list", C_BG3, C_TEXT)
        self.copy_button.setToolTip("Copies every missing part, e.g. for searching warframe.market")
        self.copy_button.clicked.connect(self._copy_shopping_list)
        self.add_to_watchlist: Callable[[list[tuple[str, str]]], None] | None = None
        self.watch_button = _button("Add missing parts to watchlist", C_BG3, C_TEXT)
        self.watch_button.setToolTip(
            "Sends the parts you still need to Trading Tools, Watchlist. Uses the selected set, "
            "or every set on the list if none is selected."
        )
        self.watch_button.clicked.connect(self._watch_missing)
        footer.addWidget(self.remove_button)
        footer.addWidget(self.not_owned_button)
        footer.addStretch()
        footer.addWidget(self.watch_button)
        footer.addWidget(self.copy_button)
        layout.addWidget(footer_frame)

        self.reload()

    # ── data ─────────────────────────────────────────────────────
    def _owned(self) -> dict[str, int]:
        return {url: item.quantity for url, item in self.store.items.items() if item.quantity > 0}

    def _statuses(self) -> list[SetStatus]:
        owned = self._owned()
        return [s for s in (self.catalog.status_for(slug, owned) for slug in self.mastery.slugs) if s is not None]

    def reload(self):
        self._completer_model.setStringList(sorted(known_set_names()))
        statuses = self._statuses()
        pending = [slug for slug in self.mastery.slugs if self.catalog.status_for(slug, {}) is None]
        self.table.setUpdatesEnabled(False)
        try:
            self.table.setRowCount(0)
            for status in statuses:
                for index, part in enumerate(status.parts):
                    row = self.table.rowCount()
                    self.table.insertRow(row)
                    if index == 0:
                        label = f"{status.set_name}  ({status.parts_have}/{status.parts_total})"
                    else:
                        label = ""
                    cells = [
                        label, part.name, str(part.needed), str(part.owned), str(part.missing),
                        "Have enough" if part.missing == 0 else "Need more",
                    ]
                    for column, text in enumerate(cells):
                        item = _table_item(text, mono=column in (2, 3, 4))
                        item.setData(Qt.UserRole, status.set_slug)
                        item.setData(Qt.UserRole + 1, part.slug)
                        if part.missing == 0:
                            item.setForeground(QColor(C_GREEN))
                        elif part.owned > 0:
                            item.setForeground(QColor(C_GOLD2))
                        if index == 0 and column == 0:
                            font = item.font()
                            font.setBold(True)
                            item.setFont(font)
                        self.table.setItem(row, column, item)
        finally:
            self.table.setUpdatesEnabled(True)
        missing = sum(p.missing for s in statuses for p in s.parts)
        ready = sum(1 for s in statuses if s.buildable > 0)
        text = f"{len(statuses)} sets on your list  ·  {ready} ready to build  ·  {missing} parts still needed"
        if pending:
            text += f"  ·  {len(pending)} waiting for set data"
        self.summary.setText(text)

    # ── adding / removing ────────────────────────────────────────
    def _resolve_slug(self, text: str) -> tuple[str | None, str]:
        names = known_set_names()
        text = text.strip()
        if not text:
            return None, "Type a set name first."
        exact = {n.casefold(): s for n, s in names.items()}
        if text.casefold() in exact:
            return exact[text.casefold()], ""
        matches = [(n, s) for n, s in names.items() if text.casefold() in n.casefold()]
        if len(matches) == 1:
            return matches[0][1], ""
        if not matches:
            return None, f"No set matches “{text}”. Try e.g. “Kronen Prime Set”."
        return None, f"{len(matches)} sets match “{text}”. Pick one from the suggestions."

    def _add_from_lookup(self):
        slug, error = self._resolve_slug(self.lookup.text())
        if slug is None:
            self._notify(error, "warning")
            return
        self.add_set_slug(slug)
        self.lookup.clear()

    def add_set_slug(self, set_slug: str):
        """Add a set (by its *_set slug or any part slug) to the list, fetching its recipe if needed."""
        if self._busy:
            self._notify("Still looking up the previous set.", "warning")
            return
        self._busy = True
        self.add_button.setEnabled(False)
        self.summary.setText("Looking up set...")

        def worker():
            try:
                target = self.catalog.set_slug_for(set_slug)
                if target is None or self.catalog.status_for(target, {}) is None:
                    data = fetch_set(set_slug)
                    self.catalog._store_result(set_slug, data)
                    self.catalog.save()
                    target = self.catalog.set_slug_for(set_slug)
                if target is None:
                    self.lookup_done.emit("That item is not part of a set.", "warning")
                    return
                name = self.catalog.sets[target]["name"]
                added = self.mastery.add(target)
                self.lookup_done.emit(
                    f"{name} added to your mastery list." if added else f"{name} is already on your list.",
                    "info",
                )
            except Exception as e:
                self.lookup_done.emit(f"ERROR: Set lookup failed: {e}", "error")

        threading.Thread(target=worker, daemon=True).start()

    def _finish_lookup(self, message: str, status: str):
        self._busy = False
        self.add_button.setEnabled(True)
        self.reload()
        if self.items_changed is not None:
            self.items_changed()   # Item List shows a star for items on this list
        self._notify(message, status)

    def _remove_selected(self):
        row = self.table.currentRow()
        item = self.table.item(row, 0) if row >= 0 else None
        if item is None:
            self._notify("Select a row of the set you want to remove.", "warning")
            return
        slug = item.data(Qt.UserRole)
        if self.mastery.remove(slug):
            self.reload()
            if self.items_changed is not None:
                self.items_changed()
            self._notify("Set removed from your mastery list.", "info")

    def _remove_selected_part(self):
        row = self.table.currentRow()
        item = self.table.item(row, 1) if row >= 0 else None
        slug = item.data(Qt.UserRole + 1) if item is not None else None
        if not slug:
            self._notify("Select the part row you do not own first.", "warning")
            return
        if self.store.items.get(slug) is None or self.store.items[slug].quantity <= 0:
            self._notify(f"{item.text()} is not counted as owned.", "info")
            return
        answer = QMessageBox.question(
            self,
            "Not owned?",
            f"Stop counting {item.text()} as owned?\n\n"
            "This only changes Parallel. It does not touch your warframe.market listings.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.store.remove_items([slug])
        self.reload()
        if self.items_changed is not None:
            self.items_changed()
        self._notify(f"{item.text()} removed from the items you own.", "info")

    def _watch_missing(self):
        owned = self._owned()
        row = self.table.currentRow()
        item = self.table.item(row, 0) if row >= 0 else None
        statuses = self._statuses()
        if item is not None:
            statuses = [s for s in statuses if s.set_slug == item.data(Qt.UserRole)]
        wanted = {part.slug: part.name for s in statuses for part in s.missing_parts}
        if not wanted:
            self._notify("Nothing is missing for that set.", "info")
            return
        if self.add_to_watchlist is not None:
            self.add_to_watchlist(sorted(wanted.items(), key=lambda kv: kv[1]))

    def _copy_shopping_list(self):
        lines = []
        for status in self._statuses():
            for part in status.missing_parts:
                lines.append(f"{part.missing}x {part.name}")
        if not lines:
            self._notify("Nothing missing — everything on your list is covered.", "info")
            return
        QApplication.clipboard().setText("\n".join(lines))
        self._notify(f"Copied {len(lines)} missing parts to the clipboard.", "info")

    def _notify(self, message: str, status: str = "info", duration_ms: int = 3500):
        if self._notify_cb is not None:
            self._notify_cb(message, status, duration_ms)


def _price_for_mode(mode: str, info) -> int:
    """Selling-preset price for a PriceInfo (same rules as the review windows)."""
    offsets = {
        "Most Common -1": ("suggested", -1), "Most Common -2": ("suggested", -2),
        "Quicksell": ("lowest", 0), "Lowest -1p": ("lowest", -1), "Lowest +1p": ("lowest", 1),
        "Lowest +2p": ("lowest", 2), "Lowest +3p": ("lowest", 3),
    }
    base, offset = offsets.get(mode, ("suggested", 0))
    value = info.suggested_listing_price if base == "suggested" else info.lowest_sell_price
    return max(config.MIN_LISTING_PRICE, int(value) + offset)


class ArcanesPage(QWidget):
    """Arcane stock per rank with rank-specific prices and listing actions."""

    market_ready = Signal(object, object, str)
    action_done = Signal(str, str)

    MODES = ["Most Common", "Most Common -1", "Most Common -2", "Quicksell", "Lowest -1p",
             "Lowest +1p", "Lowest +2p", "Lowest +3p"]

    def __init__(
        self,
        get_api: Callable[[], object] | None = None,
        notify: Callable[..., None] | None = None,
        on_listings_changed: Callable[[dict], None] | None = None,
    ):
        super().__init__()
        self.get_api = get_api or (lambda: None)
        self._notify_cb = notify
        self._on_listings_changed = on_listings_changed   # lets the Trading Post show the new listings
        self.catalog = ArcaneCatalog()
        self.stock = ArcaneStock()
        self.prices: dict[str, object] = {}       # stock key -> PriceInfo | error str
        self.listings: dict[str, object] = {}     # ranked key -> ExistingListing
        self._busy = False
        self._catalog_attempted = False
        self.market_ready.connect(self._finish_market)
        self.action_done.connect(self._finish_action)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        add_frame = QFrame()
        add_frame.setObjectName("InventoryStatus")
        add_bar = QHBoxLayout(add_frame)
        add_bar.setContentsMargins(12, 9, 12, 9)
        add_bar.setSpacing(10)
        self.summary = QLabel("")
        self.summary.setObjectName("InventorySummary")
        self.summary.setMinimumHeight(32)
        add_bar.addWidget(self.summary, 1)
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Arcane name, e.g. Arcane Energize")
        self.name_input.setAccessibleName("Arcane to add")
        self.name_input.setClearButtonEnabled(True)
        self.name_input.setMinimumWidth(260)
        self._names_model = QStringListModel()
        completer = QCompleter(self._names_model, self.name_input)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        completer.setFilterMode(Qt.MatchContains)
        self.name_input.setCompleter(completer)
        self.name_input.returnPressed.connect(self._add_stock)
        add_bar.addWidget(self.name_input)
        self.qty_input = NumberEditor(1, 999, 1)
        add_bar.addWidget(self.qty_input)
        self.add_button = _button("Add to stock", C_GREEN, "white")
        self.add_button.clicked.connect(self._add_stock)
        add_bar.addWidget(self.add_button)
        layout.addWidget(add_frame)

        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(
            ["Use", "Arcane", "Rank", "Owned", "Lowest", "Most common", "Your listing", "List at"]
        )
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        _prepare_table(self.table, [42, 280, 90, 90, 90, 120, 150, 120], stretch_column=1)
        layout.addWidget(self.table, 1)

        footer_frame = QFrame()
        footer_frame.setObjectName("Toolbar")
        footer = QHBoxLayout(footer_frame)
        footer.setContentsMargins(12, 10, 12, 10)
        footer.setSpacing(10)
        self.remove_button = _button("Remove from stock", C_BG3, C_TEXT)
        self.remove_button.clicked.connect(self._remove_ticked)
        self.check_button = _button("Check market", C_BLUE, "white")
        self.check_button.setToolTip("Looks up prices from in-game sellers and your current listings")
        self.check_button.clicked.connect(self.check_market)
        self.mode = QComboBox()
        self.mode.addItems(self.MODES)
        self.mode.currentTextChanged.connect(lambda _t: self._apply_mode())
        self.delete_button = _button("Delete ticked listings", C_RED, "white")
        self.delete_button.clicked.connect(self._delete_ticked)
        self.list_button = _button("List / update ticked", C_GREEN, "white")
        self.list_button.clicked.connect(self._list_ticked)
        footer.addWidget(self.remove_button)
        footer.addStretch()
        footer.addWidget(self.check_button)
        footer.addWidget(QLabel("Price strategy"))
        footer.addWidget(self.mode)
        footer.addWidget(self.delete_button)
        footer.addWidget(self.list_button)
        layout.addWidget(footer_frame)

        self.reload()

    # ── helpers ──────────────────────────────────────────────────
    def _notify(self, message: str, status: str = "info", duration_ms: int = 3500):
        if self._notify_cb is not None:
            self._notify_cb(message, status, duration_ms)

    def _row_key(self, row: int) -> str:
        return self.table.item(row, 1).data(Qt.UserRole)

    def _row_stock(self, row: int):
        return self.stock.rows.get(self._row_key(row))

    def _ticked_rows(self) -> list[int]:
        return [r for r in range(self.table.rowCount())
                if isinstance(self.table.cellWidget(r, 0), _StyledCheckBox) and self.table.cellWidget(r, 0).isChecked()]

    # ── table ────────────────────────────────────────────────────
    def on_shown(self):
        """Load the arcane list the first time the tab is opened (never at startup)."""
        if self.catalog.is_stale() and not self._busy and not self._catalog_attempted:
            self._catalog_attempted = True
            self._refresh_catalog()

    def reload(self):
        self._names_model.setStringList(sorted(self.catalog.names()))
        ticked = {self._row_key(r) for r in self._ticked_rows()}
        self.table.setRowCount(0)
        for stock_row in self.stock.sorted_rows():
            key = stock_key(stock_row.slug, stock_row.rank)
            info = self.catalog.info(stock_row.slug)
            row = self.table.rowCount()
            self.table.insertRow(row)
            use = _StyledCheckBox()
            use.setChecked(key in ticked)
            self.table.setCellWidget(row, 0, use)
            name = _table_item(info.name if info else stock_row.slug)
            name.setData(Qt.UserRole, key)
            self.table.setItem(row, 1, name)
            max_rank = info.max_rank if info else 0
            rank_text = f"{stock_row.rank} (max)" if max_rank and stock_row.rank == max_rank else str(stock_row.rank)
            self.table.setItem(row, 2, _table_item(rank_text, mono=True))   # prices/listings below are per rank
            self.table.setItem(row, 3, _table_item(stock_row.quantity, mono=True))
            for column in (4, 5, 6):
                self.table.setItem(row, column, _table_item("—", mono=True))
            self.table.setCellWidget(row, 7, NumberEditor(config.MIN_LISTING_PRICE, 99999, config.MIN_LISTING_PRICE))
        self._fill_market_cells()
        self._update_summary()

    def _fill_market_cells(self):
        for row in range(self.table.rowCount()):
            key = self._row_key(row)
            stock_row = self._row_stock(row)
            price = self.prices.get(key)
            if isinstance(price, str):
                lowest = common = price
            elif price is not None:
                lowest, common = f"{price.lowest_sell_price}p", f"{price.suggested_listing_price}p"
            else:
                lowest = common = "—"
            self.table.item(row, 4).setText(lowest)
            self.table.item(row, 5).setText(common)
            listing = self.listings.get(ranked_key(stock_row.slug, stock_row.rank))
            self.table.item(row, 6).setText(
                f"{listing.quantity} @ {listing.platinum}p" if listing is not None else "not listed"
            )
        self._apply_mode()

    def _apply_mode(self):
        mode = self.mode.currentText()
        for row in range(self.table.rowCount()):
            price = self.prices.get(self._row_key(row))
            stock_row = self._row_stock(row)
            editor = self.table.cellWidget(row, 7)
            if price is not None and not isinstance(price, str):
                editor.setValue(_price_for_mode(mode, price))
            else:
                listing = self.listings.get(ranked_key(stock_row.slug, stock_row.rank))
                if listing is not None:
                    editor.setValue(max(config.MIN_LISTING_PRICE, int(listing.platinum)))

    def _update_summary(self):
        copies = sum(r.quantity for r in self.stock.sorted_rows())
        listed = sum(
            1 for r in self.stock.sorted_rows() if self.listings.get(ranked_key(r.slug, r.rank)) is not None
        )
        self.summary.setText(
            f"{len(self.stock.rows)} arcane/rank entries  ·  {copies} copies  ·  {listed} listed"
        )

    # ── stock editing ────────────────────────────────────────────
    def _resolve(self, text: str) -> str | None:
        names = self.catalog.names()
        text = text.strip().casefold()
        if not text:
            return None
        exact = [slug for name, slug in names.items() if name.casefold() == text]
        if exact:
            return exact[0]
        partial = [slug for name, slug in names.items() if text in name.casefold()]
        return partial[0] if len(partial) == 1 else None

    def _add_stock(self):
        """Typed-in copies are unranked (rank 0); the ARCANES-screen scan adds the real ranks."""
        slug = self._resolve(self.name_input.text())
        if slug is None:
            self._notify("Pick an arcane from the suggestions (name not found or not unique).", "warning")
            return
        info = self.catalog.info(slug)
        self.stock.add(slug, 0, self.qty_input.value())
        self.name_input.clear()
        self.reload()

    def _remove_ticked(self):
        rows = self._ticked_rows()
        if not rows:
            self._notify("Tick the entries you want to remove first.", "warning")
            return
        for row in rows:
            stock_row = self._row_stock(row)
            self.stock.set_quantity(stock_row.slug, stock_row.rank, 0)
        self.reload()

    def _refresh_catalog(self):
        def worker():
            try:
                self.catalog.refresh()
                self.action_done.emit("Arcane list updated.", "info")
            except Exception as e:
                self.action_done.emit(f"ERROR: Could not load the arcane list: {e}", "error")

        self._busy = True
        threading.Thread(target=worker, daemon=True).start()

    # ── market ───────────────────────────────────────────────────
    def check_market(self):
        api = self.get_api()
        if api is None:
            self._notify("Not authenticated — add your market token first.", "error", 5000)
            return
        if self._busy:
            self._notify("Still working on the previous request.", "warning")
            return
        entries = [(r.slug, r.rank) for r in self.stock.sorted_rows()]
        if not entries:
            self._notify("Add some arcanes to your stock first.", "info")
            return
        self._busy = True
        self.check_button.setEnabled(False)
        self.summary.setText("Checking prices...")

        def worker():
            prices: dict[str, object] = {}
            error = ""
            try:
                listings = api.get_existing_sell_listing_map()
            except Exception as e:
                listings, error = {}, f"ERROR: Could not read your listings: {e}"
            for slug, rank in entries:
                try:
                    prices[stock_key(slug, rank)] = api.get_price_info(
                        slug, config.PRICE_STRATEGY_MOST_COMMON, rank=rank
                    )
                except Exception as e:
                    text = str(e)
                    prices[stock_key(slug, rank)] = "no sellers" if "No visible sell orders" in text else "error"
                    if "no sellers" != prices[stock_key(slug, rank)]:
                        print(f"[Arcanes] {slug} rank {rank}: {e}")
            self.market_ready.emit(prices, listings, error)

        threading.Thread(target=worker, daemon=True).start()

    def _finish_market(self, prices, listings, error: str):
        self._busy = False
        self.check_button.setEnabled(True)
        self.prices, self.listings = prices, listings
        self._fill_market_cells()
        self._update_summary()
        if error:
            self._notify(error, "error", 5000)

    # ── listing actions (each asks for confirmation first) ───────
    def _list_ticked(self):
        api = self.get_api()
        rows = self._ticked_rows()
        if api is None:
            self._notify("Not authenticated — add your market token first.", "error", 5000)
            return
        if not rows or self._busy:
            self._notify("Tick the entries to list first." if not rows else "Still working on the previous request.", "warning")
            return
        plan = []
        for row in rows:
            stock_row = self._row_stock(row)
            info = self.catalog.info(stock_row.slug)
            plan.append((stock_row, info, int(self.table.cellWidget(row, 7).value())))
        lines = []
        for stock_row, info, price in plan:
            existing = self.listings.get(ranked_key(stock_row.slug, stock_row.rank))
            verb = "Update" if existing is not None else "Create"
            lines.append(
                f"{verb}: {stock_row.quantity}x {info.name if info else stock_row.slug} "
                f"(rank {stock_row.rank}) @ {price}p"
            )
        if QMessageBox.question(
            self, "List arcanes on warframe.market",
            "This will change your live market listings:\n\n" + "\n".join(lines) + "\n\nContinue?",
        ) != QMessageBox.Yes:
            return
        self._busy = True

        def worker():
            import random
            done = failed = 0
            try:
                current = api.get_existing_sell_listing_map()
            except Exception:
                current = dict(self.listings)
            for stock_row, info, price in plan:
                try:
                    existing = current.get(ranked_key(stock_row.slug, stock_row.rank))
                    if existing is not None:
                        api.update_order_price(
                            existing.order_id, price, quantity=stock_row.quantity, visible=existing.visible
                        )
                    else:
                        item_id = (info.item_id if info else "") or api.get_item_id(stock_row.slug)
                        if not item_id:
                            raise RuntimeError("could not resolve the item id")
                        api.create_sell_order(item_id, price, quantity=stock_row.quantity, rank=stock_row.rank)
                    done += 1
                except Exception as e:
                    failed += 1
                    print(f"[Arcanes] ❌ {stock_row.slug} rank {stock_row.rank}: {e}")
                time.sleep(random.uniform(
                    config.LISTING_REQUEST_DELAY_MIN_SECONDS, config.LISTING_REQUEST_DELAY_MAX_SECONDS
                ))
            try:
                self.listings = api.get_existing_sell_listing_map()
            except Exception:
                pass
            self.action_done.emit(
                f"Arcane listings: {done} applied" + (f", {failed} failed (see log)" if failed else ""),
                "warning" if failed else "success",
            )

        threading.Thread(target=worker, daemon=True).start()

    def _delete_ticked(self):
        api = self.get_api()
        rows = self._ticked_rows()
        if api is None:
            self._notify("Not authenticated — add your market token first.", "error", 5000)
            return
        targets = []
        for row in rows:
            stock_row = self._row_stock(row)
            listing = self.listings.get(ranked_key(stock_row.slug, stock_row.rank))
            if listing is not None:
                info = self.catalog.info(stock_row.slug)
                targets.append((listing, f"{info.name if info else stock_row.slug}"))
        if not targets or self._busy:
            self._notify("None of the ticked entries has a listing (run Check market first)." if not targets
                         else "Still working on the previous request.", "warning")
            return
        if QMessageBox.question(
            self, "Delete arcane listings",
            "Delete these listings from warframe.market?\n\n" + "\n".join(name for _l, name in targets),
        ) != QMessageBox.Yes:
            return
        self._busy = True

        def worker():
            import random
            deleted = sum(1 for listing, _n in targets if self._delete_one(api, listing, random))
            try:
                self.listings = api.get_existing_sell_listing_map()
            except Exception:
                pass
            failed = len(targets) - deleted
            self.action_done.emit(
                f"Deleted {deleted} listing(s)" + (f", {failed} failed" if failed else ""),
                "warning" if failed else "success",
            )

        threading.Thread(target=worker, daemon=True).start()

    @staticmethod
    def _delete_one(api, listing, random) -> bool:
        ok = api.delete_order(listing.order_id)
        time.sleep(random.uniform(
            config.LISTING_REQUEST_DELAY_MIN_SECONDS, config.LISTING_REQUEST_DELAY_MAX_SECONDS
        ))
        return bool(ok)

    def _finish_action(self, message: str, status: str):
        self._busy = False
        self.reload() if not message.startswith("Arcane list") else self._names_model.setStringList(sorted(self.catalog.names()))
        self._fill_market_cells()
        self._update_summary()
        if self._on_listings_changed is not None and message.startswith(("Arcane listings", "Deleted")):
            try:
                self._on_listings_changed(self.listings)
            except Exception as e:
                print(f"[Arcanes] Could not refresh the Trading Post: {e}")
        self._notify(message, status, 5000)


class Dashboard(QMainWindow):
    prices_ready = Signal(dict, str)
    background_ready = Signal(str, bool)
    buyer_search_ready = Signal(dict)
    buyer_search_error = Signal(str)

    def __init__(
        self,
        store: AccountStore,
        on_refresh: Callable[[], str],
        on_update_prices: Callable[[dict[str, dict[str, object]], str], str],
        on_delete_all_listings: Callable[[], str],
        on_delete_listings: Callable[[list[str]], str],
        on_delete_listing: Callable[[str], str],
        on_price_preview: Callable[[list[str], str], dict[str, dict[str, int]]],
        on_buyer_search: Callable[[str, str], dict],
        on_save_token: Callable[[str], str],
        on_save_settings_token: Callable[[str], str],
        on_inventory_scan: Callable[[], None],
        on_inventory_bottom_scan: Callable[[], None],
        on_trade_monitor: Callable[[], None],
        on_reward_scan: Callable[[], None],
        on_ocr_warmup: Callable[[], None],
        on_reward_toggle: Callable[[bool], None],
        on_trade_scan_toggle: Callable[[bool], None],
        on_review_rewards: Callable[[], None] | None = None,
        on_hotkeys_changed: Callable[[], None] | None = None,
        on_ocr_changed: Callable[[], None] | None = None,
        get_api: Callable[[], object] | None = None,
        on_sell_items: Callable[[list[str]], None] | None = None,
        on_combine_set: Callable[[str], None] | None = None,
        on_combine_all_sets: Callable[[], None] | None = None,
    ):
        super().__init__()
        self.store = store
        self.on_sell_items = on_sell_items
        self.on_combine_set = on_combine_set
        self.on_combine_all_sets = on_combine_all_sets
        self.get_api = get_api or (lambda: None)
        self.on_refresh = on_refresh
        self.on_update_prices = on_update_prices
        self.on_delete_all_listings = on_delete_all_listings
        self.on_delete_listings = on_delete_listings
        self.on_delete_listing = on_delete_listing
        self.on_price_preview = on_price_preview
        self.on_buyer_search = on_buyer_search
        self.on_save_token = on_save_token
        self.on_save_settings_token = on_save_settings_token
        self.on_inventory_scan = on_inventory_scan
        self.on_inventory_bottom_scan = on_inventory_bottom_scan
        self.on_trade_monitor = on_trade_monitor
        self.on_reward_scan = on_reward_scan
        self.on_ocr_warmup = on_ocr_warmup
        self.on_reward_toggle = on_reward_toggle
        self.on_trade_scan_toggle = on_trade_scan_toggle
        self.on_review_rewards = on_review_rewards or (lambda: None)
        self.on_hotkeys_changed = on_hotkeys_changed
        self.on_ocr_changed = on_ocr_changed
        self.market_prices: dict[str, dict[str, int]] = {}
        # Edits made in the listings table that warframe.market does not have yet:
        # url -> {"price"/"quantity"/"visible": (value listed when edited, new value)}
        self._unsent: dict[str, dict[str, tuple]] = {}
        self._sent_urls: set[str] = set()
        self._background_busy = False
        self.log_stream = _install_log_capture()
        self.log_dialog: LogViewerDialog | None = None
        self.trade_chat_dialog: ChatMessagesDialog | None = None
        self.recruitment_chat_dialog: ChatMessagesDialog | None = None
        self.prices_ready.connect(self._finish_prices)
        self.background_ready.connect(self._finish_background)
        self.buyer_search_ready.connect(self._finish_buyer_search)
        self.buyer_search_error.connect(self._fail_buyer_search)
        self.local_toasts: list[Toast] = []
        self.setWindowTitle(config.APP_NAME)
        self.setWindowFlags(self.windowFlags() | Qt.FramelessWindowHint)
        self._windows_frame = None
        if sys.platform == "win32" and QGuiApplication.platformName() == "windows":
            self._windows_frame = _WindowsDashboardFrame(self)
        self.resize(1440, 900)
        self.setMinimumSize(1120, 740)
        self._build()
        self.refresh_rows()
        QTimer.singleShot(300, self.preview_prices)
        if getattr(config, "FIRST_LAUNCH", False):
            QTimer.singleShot(700, self._first_launch)   # asks for the name when the tour is closed
        else:
            QTimer.singleShot(1200, self._ask_for_name)

    def _build(self):
        central = QWidget()
        central.setAttribute(Qt.WA_ContentsMarginsRespectsSafeArea, False)
        self.setCentralWidget(central)
        outer = QHBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.tabs = NavTabs()
        outer.addWidget(self.tabs)
        content = QWidget()
        outer.addWidget(content, 1)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(16, 8, 16, 14)
        layout.setSpacing(8)
        self._responsive_bars = []

        def toolbar_group():
            group = QWidget()
            group.setObjectName("ToolbarGroup")
            group.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
            group_layout = QHBoxLayout(group)
            group_layout.setContentsMargins(0, 0, 0, 0)
            group_layout.setSpacing(8)
            return group, group_layout

        self.window_header = _DashboardHeader()
        header = QHBoxLayout(self.window_header)
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(16)
        brand = QLabel()
        brand.setObjectName("BrandMark")
        brand.setProperty("parallel_icon", "brand")
        brand.setFixedSize(44, 50)
        brand.setPixmap(_ui_icon("brand", C_GOLD).pixmap(44, 50))
        brand_text = QVBoxLayout()
        brand_text.setSpacing(0)
        title = QLabel(config.APP_NAME.upper())
        title.setObjectName("BrandTitle")
        title_font = title.font()
        title_font.setLetterSpacing(QFont.AbsoluteSpacing, 3)
        title.setFont(title_font)
        title.setStyleSheet("font-size: 17px;")
        subtitle = QLabel("WARFRAME TRADING COMPANION")
        subtitle.setObjectName("BrandSubtitle")
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet("font-size: 9px;")
        brand_text.addWidget(title)
        brand_text.addWidget(subtitle)
        brand_text.addStretch()
        brand_row = QWidget()
        brand_layout = QHBoxLayout(brand_row)
        brand_layout.setContentsMargins(0, 0, 0, 0)
        brand_layout.setSpacing(8)
        brand_layout.addWidget(brand)
        brand_layout.addLayout(brand_text, 1)
        self.tabs.brand_slot.addWidget(brand_row)
        header.addStretch()
        caption = QWidget()
        caption_layout = QHBoxLayout(caption)
        caption_layout.setContentsMargins(0, 0, 0, 0)
        caption_layout.setSpacing(0)
        for name, callback in (("minimize", self._minimize_window),
                               ("maximize", self._toggle_maximized), ("close", self.close)):
            button = QPushButton()
            button.setProperty("parallel_caption", True)
            button.setProperty("parallel_caption_icon", name)
            button.setObjectName("CaptionClose" if name == "close" else "CaptionButton")
            button.setFixedSize(44, 32)
            button.setIcon(_ui_icon(name, C_TEXT))
            button.setIconSize(QSize(16, 16))
            button.setAccessibleName(name.capitalize())
            button.setToolTip(name.capitalize())
            button.clicked.connect(callback)
            caption_layout.addWidget(button)
            setattr(self, f"window_{name}_button", button)
        header.addWidget(caption, 0, Qt.AlignTop)
        layout.addWidget(self.window_header)

        self.login_button = None
        rail_tools = self.tabs.tools_slot
        rail_account = self.tabs.account_slot

        def rail_button(text, callback, color=C_BG3):
            btn = _button(text, color, C_TEXT)
            btn.clicked.connect(callback)
            btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            return btn

        for text, callback in (
            ("Scanner Help", self._scanner_help),
            ("Trade Chat", self._trade_chat),
            ("Recruitment Chat", self._recruitment_chat),
            ("Settings", self._settings),
        ):
            rail_tools.addWidget(rail_button(text, callback))
        self.reward_queue_button = _button("Review rewards (0)", C_GREEN, "white")
        self.reward_queue_button.setEnabled(False)
        self.reward_queue_button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.reward_queue_button.clicked.connect(lambda _checked=False: self.on_review_rewards())
        rail_tools.addWidget(self.reward_queue_button)

        if not getattr(config, "WFM_TOKEN", ""):
            self.login_button = rail_button("Login / Token", self._token)
            rail_account.addWidget(self.login_button)
        rail_account.addWidget(rail_button("Refresh WFM profile", self._refresh, C_BLUE))
        self.ocr_warmup_button = _button("Load OCRs", C_GREEN, "white")
        self.ocr_warmup_button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.ocr_warmup_button.setToolTip(
            f"Load configured OCR engines, or unload them to release memory ({config.HOTKEY_OCR_WARMUP})"
        )
        self.ocr_warmup_button.clicked.connect(lambda _checked=False: self.on_ocr_warmup())
        rail_account.addWidget(self.ocr_warmup_button)
        # The "Loaded: ..." text is now a one-time notification (see set_ocr_load_state).
        self.ocr_warmup_status = QLabel("")
        self.ocr_warmup_status.hide()
        self.set_ocr_load_state(False, "OCR engines are unloaded")

        self.reward_check = _StyledCheckBox("Void Fissure Scanning")
        config.REWARD_PRICE_CHECK_ENABLED = False
        self.reward_check.setChecked(False)
        self.reward_check.toggled.connect(self._set_reward_enabled)
        self.trade_scan_check = _StyledCheckBox("Live Trade Scanning")
        self.trade_scan_check.setChecked(False)
        self.trade_scan_check.toggled.connect(self._set_trade_scan_enabled)
        # Also mirrored by the Troubleshooting checkbox in Settings.
        self.log_check = _StyledCheckBox("Logs")
        self.log_check.setToolTip("Open Parallel's activity log window")
        self.log_check.toggled.connect(self._set_log_viewing)
        header.insertWidget(0, self.reward_check)
        header.insertWidget(1, self.trade_scan_check)
        header.insertWidget(2, self.log_check)
        layout.addWidget(self.tabs.stack, 1)

        inventory_tab = QWidget()
        inventory_tab.setObjectName("InventoryPage")
        inventory_layout = QVBoxLayout(inventory_tab)
        inventory_layout.setContentsMargins(0, 0, 0, 0)
        inventory_layout.setSpacing(0)

        self.summary = QLabel("")
        self.summary.setObjectName("InventorySummary")
        self.summary.setMinimumHeight(32)
        self.summary.setText("Ready")
        status_frame = QFrame()
        status_frame.setObjectName("InventoryStatus")
        inventory_status = QHBoxLayout(status_frame)
        inventory_status.setContentsMargins(12, 9, 12, 9)
        inventory_status.setSpacing(10)
        inventory_status.addWidget(self.summary, 1)
        self.inventory_search = QLineEdit()
        self.inventory_search.setPlaceholderText("Search by name...")
        self.inventory_search.setAccessibleName("Search inventory by name")
        self.inventory_search.setClearButtonEnabled(True)
        self.inventory_search.setMinimumWidth(260)
        self.inventory_search.setMaximumWidth(360)
        self.inventory_search.textChanged.connect(self._filter_inventory_rows)
        inventory_status.addWidget(self.inventory_search)
        inventory_layout.addWidget(status_frame)

        self.table = QTableWidget(0, 11)
        self.table.setHorizontalHeaderLabels([
            "Use", "Names ↕", "Chat", "Quantity ↕", "Lowest", "Most Common", "Highest",
            "Price ↕", "Visible", "Delete", "Sort",
        ])
        self.table.setAlternatingRowColors(True)
        _prepare_table(self.table, [42, 330, 56, 112, 78, 104, 78, 112, 96, 102, 0], stretch_column=1)
        self.table.setColumnHidden(10, True)
        self._listing_sort_orders = {
            1: Qt.AscendingOrder,
            3: Qt.DescendingOrder,
            7: Qt.DescendingOrder,
        }
        self._active_listing_sort_column: int | None = None
        self.table.horizontalHeader().sectionClicked.connect(self._sort_inventory_column)
        self.table.horizontalHeaderItem(1).setToolTip("Click to sort names A-Z or Z-A")
        self.table.horizontalHeaderItem(3).setToolTip("Click to sort by your listed quantity")
        self.table.horizontalHeaderItem(7).setToolTip("Click to sort by your listed price")
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setDefaultSectionSize(max(44, int(getattr(config, "UI_FONT_SIZE", 12)) + 28))
        inventory_layout.addWidget(self.table, 1)

        footer_frame = QFrame()
        footer_frame.setObjectName("Toolbar")
        inventory_layout.addSpacing(12)
        footer_bar = QBoxLayout(QBoxLayout.LeftToRight, footer_frame)
        footer_bar.setContentsMargins(12, 10, 12, 10)
        footer_bar.setSpacing(12)
        selection_group, selection_controls = toolbar_group()
        action_group, action_controls = toolbar_group()
        footer_bar.addWidget(selection_group)
        footer_bar.addStretch()
        footer_bar.addWidget(action_group)
        self._responsive_bars.append((footer_bar, selection_group, action_group))
        footer = selection_controls
        select_label = QLabel("Select rows")
        select_label.setObjectName("Muted")
        footer.addWidget(select_label)
        self.selection_feedback = QLabel("0 selected")
        self.selection_feedback.setObjectName("SelectionFeedback")
        all_btn = _button("All")
        prime_btn = _button("Prime")
        non_prime_btn = _button("Non-Prime")
        none_btn = _button("None")
        update = _button("Update selected", C_GREEN, "white")
        delete_selected = _button("Delete selected", C_RED, "white")
        self.mode = QComboBox()
        self.mode.addItems(["Most Common", "Most Common -1", "Most Common -2", "Quicksell", "Lowest -1p", "Lowest +1p", "Lowest +2p", "Lowest +3p"])
        self.mode.currentTextChanged.connect(self._change_mode)
        preset_help = _button("Preset Help", C_BG3, C_TEXT)
        preset_help.clicked.connect(self._preset_help)
        all_btn.clicked.connect(lambda: self._set_all(True))
        prime_btn.clicked.connect(self._select_prime)
        non_prime_btn.clicked.connect(self._select_non_prime)
        none_btn.clicked.connect(lambda: self._set_all(False))
        update.clicked.connect(self._update_selected)
        delete_selected.clicked.connect(self._delete_selected)
        footer.addWidget(all_btn)
        footer.addWidget(prime_btn)
        footer.addWidget(non_prime_btn)
        footer.addWidget(none_btn)
        footer.addWidget(self.selection_feedback)
        footer = action_controls
        preset_label = QLabel("Price strategy")
        preset_label.setObjectName("Muted")
        footer.addWidget(preset_label)
        footer.addWidget(self.mode)
        footer.addWidget(preset_help)
        footer.addWidget(delete_selected)
        footer.addWidget(update)
        inventory_layout.addWidget(footer_frame)

        self.tabs.addGroup("Trading")
        self.tabs.addTab(inventory_tab, "inventory", "Trading Post")
        self.owned_inventory = OwnedInventoryPage(
            self.store, lambda message, status, ms: self._notify(message, status, ms)
        )
        self.owned_tab_index = self.tabs.addTab(self.owned_inventory, "sets", "Item List")
        self.mastery_page = MasteryListPage(
            self.store, self.owned_inventory.catalog, lambda message, status="info", ms=3500: self._notify(message, status, ms)
        )
        self.mastery_tab_index = self.tabs.addTab(self.mastery_page, "mastery", "Mastery List")
        self.arcanes_page = ArcanesPage(
            lambda: self.get_api(), lambda message, status="info", ms=3500: self._notify(message, status, ms),
            self._arcane_listings_changed,
        )
        self.arcanes_tab_index = self.tabs.addTab(self.arcanes_page, "arcane", "Arcanes")
        from trading_tools_ui import TradingToolsPage   # imported late: it imports this module
        self.trading_page = TradingToolsPage(
            self.store, lambda: self.get_api(), lambda message, status="info", ms=3500: self._notify(message, status, ms)
        )
        self.trading_tab_index = self.tabs.addTab(self.trading_page, "trade", "Trading Tools")
        self._build_trackers()
        self.owned_inventory.get_api = lambda: self.get_api()
        self.owned_inventory.combine_set = self.on_combine_set
        self.owned_inventory.combine_all_sets = self.on_combine_all_sets
        self.owned_inventory.update_listings = lambda updates: self.on_update_prices(updates, self._strategy())
        self.owned_inventory.add_to_watchlist = self._send_to_watchlist
        self.mastery_page.add_to_watchlist = self._send_to_watchlist
        self.owned_inventory.add_to_mastery = self.mastery_page.add_set_slug
        self.owned_inventory.sell_items = self.on_sell_items
        self.owned_inventory.refresh_listings = self.on_refresh
        self.owned_inventory.delete_listings = self.on_delete_listings
        self.owned_inventory.mastery_slugs = lambda: set(self.mastery_page.mastery.slugs)
        self.owned_inventory.reload()
        self.owned_inventory.items_changed = self.mastery_page.reload
        self.mastery_page.items_changed = self.owned_inventory.reload
        self.tabs.currentChanged.connect(self._on_dashboard_tab_changed)
        self._update_connection_status()
        all_visible = _button("Show all", C_BG3, C_TEXT)
        all_hidden = _button("Hide all", C_BG3, C_TEXT)
        all_visible.clicked.connect(lambda: self._set_all_visibility(True))
        all_hidden.clicked.connect(lambda: self._set_all_visibility(False))
        inventory_status.addWidget(all_visible)
        inventory_status.addWidget(all_hidden)

    # ── Trackers (Live, Daily, Weekly, The Circuit, Archimedea, Arbitration, News) ──

    def _build_trackers(self):
        from trackers_ui import (
            ArbitrationPage, ArchimedeaPage, CircuitPage, DailyPage, LazyPage, LivePage, NewsPage, TrackerHub,
            TrayController, WeeklyPage,
        )
        self.tracker_hub = hub = TrackerHub(parent=self)
        self.tracker_page_index: dict[str, int] = {}
        self.tabs.addGroup("Trackers")
        for key, icon, page_class in (
            ("live", "live", LivePage), ("daily", "daily", DailyPage), ("weekly", "weekly", WeeklyPage),
            ("circuit", "circuit", CircuitPage), ("archimedea", "archimedea", ArchimedeaPage), ("arbitration", "arbitration", ArbitrationPage),
            ("news", "news", NewsPage),
        ):
            page = LazyPage(lambda cls=page_class: cls(hub))
            self.tracker_page_index[key] = self.tabs.addTab(page, icon, hub.state.page_title(key))
        hub.go_to_page = self._open_tracker_page
        hub.go_to_baro = self._open_baro_section
        hub.layout_changed.connect(self._retitle_tracker_tabs)
        hub.notify.connect(self._tracker_notification)
        self._quitting = False
        self.tracker_tray = TrayController(self, hub, self.windowIcon() if not self.windowIcon().isNull() else _app_icon(), self.quit_app)
        if QGuiApplication.platformName() != "offscreen":   # tests run offscreen and must not touch the network
            hub.start()

    def _retitle_tracker_tabs(self):
        for key, index in self.tracker_page_index.items():
            self.tabs.setTabText(index, self.tracker_hub.state.page_title(key))

    def _open_tracker_page(self, key: str):
        index = self.tracker_page_index.get(key)
        if index is not None:
            self.tabs.setCurrentIndex(index)

    def _open_baro_section(self):
        self.tabs.setCurrentIndex(self.trading_tab_index)
        self.trading_page.tabs.setCurrentWidget(self.trading_page.baro)
        self.trading_page.on_shown()

    def _tracker_notification(self, title: str, text: str):
        if self.tracker_hub.state.option("notify_sound"):
            play_alert("info")
        if self.isVisible() and not self.isMinimized():
            self._notify(f"{title}: {text}", "info", 6000, quiet=True)
        else:
            self.tracker_tray.message(title, text)

    def quit_app(self):
        """Really quit (the close button only hides to the tray when that is on)."""
        self._quitting = True
        self.close()
        QTimer.singleShot(0, QApplication.instance().quit)   # the window may already be hidden in the tray

    def closeEvent(self, event):
        tray = getattr(self, "tracker_tray", None)
        if tray is not None and not self._quitting and tray.should_hide_on_close():
            # While the window is hidden, a toast closing must not count as "the last window closed".
            QApplication.instance().setQuitOnLastWindowClosed(False)
            event.ignore()
            self.hide()
            tray.hidden_hint()
            return
        QApplication.instance().setQuitOnLastWindowClosed(True)
        if hasattr(self, "tracker_hub"):
            self.tracker_hub.stop()
        if tray is not None:
            tray.tray.hide()
        super().closeEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_bars()

    def _fit_bars(self):
        for bar, left, right in getattr(self, "_responsive_bars", []):
            margins = bar.contentsMargins()
            needed = left.minimumSizeHint().width() + right.minimumSizeHint().width() + bar.spacing()
            available = self.width() - 32 - margins.left() - margins.right()
            bar.setDirection(QBoxLayout.TopToBottom if needed > available else QBoxLayout.LeftToRight)

    def showEvent(self, event):
        if self._windows_frame is not None:
            self._windows_frame.configure()
        super().showEvent(event)

    def _toggle_maximized(self):
        self.showNormal() if self.isMaximized() else self.showMaximized()

    def _minimize_window(self):
        frame = self._windows_frame
        if frame is not None and frame.hwnd is not None:
            frame.minimize()
        else:
            self.showMinimized()

    def changeEvent(self, event):
        if event.type() == QEvent.WindowStateChange and hasattr(self, "window_maximize_button"):
            name = "restore" if self.isMaximized() else "maximize"
            button = self.window_maximize_button
            button.setProperty("parallel_caption_icon", name)
            button.setIcon(_ui_icon(name, C_TEXT))
            button.setAccessibleName(name.capitalize())
            button.setToolTip(name.capitalize())
            frame = getattr(self, "_windows_frame", None)
            if frame is not None:
                frame.hover()
        super().changeEvent(event)

    def nativeEvent(self, event_type, message):
        if sys.platform == "win32" and bytes(event_type) == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message in (0x0083, 0x0085):  # WM_NCCALCSIZE / WM_NCPAINT
                return True, 0
            if msg.message == 0x0086:  # WM_NCACTIVATE: never paint a system caption.
                return True, 1
            frame = getattr(self, "_windows_frame", None)
            if frame is not None and frame.hwnd is not None:
                handled, result = frame.handle(msg)
                if handled:
                    return True, result
        return super().nativeEvent(event_type, message)

    def _first_launch(self):
        config.FIRST_LAUNCH = False
        tutorial.show_tutorial_if_needed(self)
        self._ask_for_name()

    def _ask_for_name(self):
        def save_name(name: str):
            config.WFM_INGAME_NAME = name
            _save_ui_settings()
            self._notify(f"Saved your Warframe name: {name}. Change it in Settings, Account.", "success")

        name_prompt.ask_for_name_if_needed(self, save_name)

    def _side_text(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("Muted")
        label.setWordWrap(True)
        return label

    def set_ocr_load_state(self, loaded: bool, status: str | None = None):
        button = getattr(self, "ocr_warmup_button", None)
        if button is None:
            return
        # Gold is the available load action; red still marks the unload action.
        role = "Danger" if loaded else "Accent"
        fallback = C_RED if loaded else C_GOLD
        button.setText("Unload OCRs" if loaded else "Load OCRs")
        button.setProperty("parallel_theme_background_role", role)
        button.setProperty("parallel_theme_background_fallback", fallback)
        button.setProperty("parallel_theme_text_role", "Text" if loaded else "Header")
        button.setProperty("parallel_theme_text_fallback", C_TEXT if loaded else C_HEADER)
        _refresh_themed_button(button)
        if status is not None and hasattr(self, "ocr_warmup_status"):
            self.ocr_warmup_status.setText(status)
        was_loaded = bool(getattr(self, "_ocr_was_loaded", False))
        self._ocr_was_loaded = bool(loaded)
        if loaded and not was_loaded:
            try:   # one-time heads-up instead of a permanent label
                self._notify(f"OCR engines are ready. {status or ''}".strip(), "success", 4000)
            except Exception as e:
                print(f"[UI] OCR ready notice skipped: {e}")

    def _feature_info(self, title: str, body: str):
        QMessageBox.information(self, title, body)

    def _scanner_help(self):
        QMessageBox.information(
            self,
            "Scanner Help",
            "Single item scan\n"
            "Drag around one item on screen. Include its name and quantity badge (xN) in the selection; press Esc or right-click to cancel. "
            "Parallel reads the name, uses an included xN badge as the starting quantity, then looks up market prices and checks for an existing sell listing.\n"
            "Review the item, quantity, price, and action before confirming. You can create a new listing, update an existing listing, or skip it.\n"
            f"Hotkey: {config.HOTKEY_SCAN}\n\n"
            "Inventory scan (6x3)\n"
            f"Reads the first three visible Inventory/Sell rows and opens the listing review.\n"
            f"Hotkey: {config.HOTKEY_INVENTORY_SCAN}\n\n"
            "Inventory scan (bottom 6)\n"
            f"Reads only the final visible bottom row after you scroll to the end.\n"
            f"Hotkey: {config.HOTKEY_INVENTORY_BOTTOM_SCAN}\n\n"
            "Trade monitor\n"
            "Use this on the trade screen after your item is placed. It queues that item and waits for the final successful trade dialog before updating your WFM listing.\n"
            f"Hotkey: {config.HOTKEY_TRADE_MONITOR}\n\n"
            "Reward prices\n"
            "Reads Void Fissure reward cards and shows market values. Live monitoring queues each selected reward without opening a dialog; use Review rewards after your fissure run to review the batch.\n"
            "Use the checkbox for live overlay, or press the manual hotkey.\n"
            f"Hotkey: {config.HOTKEY_REWARD_SCAN}",
        )

    def _preset_help(self):
        QMessageBox.information(
            self,
            "Selling presets",
            "Most Common: Uses the most common price in the lowest price band supported by at least two sellers. "
            "Isolated cheaper offers are skipped; each seller counts once. If tied, picks the lower value. "
            "If no band has two sellers, uses the next-lowest offer when available.\n\n"
            "Most Common -1 / -2: Same as Most Common, then subtracts 1 or 2 platinum for faster selling.\n\n"
            "Quicksell: Matches the lowest online-in-game seller.\n\n"
            "Lowest -1p: Undercuts the current lowest online-in-game seller by 1 platinum.\n\n"
            "Lowest +1p / +2p / +3p: Adds that amount to the current lowest online-in-game seller.\n\n"
            "All presets respect your minimum platinum setting.",
        )

    def _trade_chat(self):
        messages = list(getattr(config, "TRADE_CHAT_MESSAGES", [""]) or [""])
        self.trade_chat_dialog = ChatMessagesDialog(
            messages,
            self._save_trade_chat_messages,
            self._copy_text,
            "Trade",
            self,
        )
        self.trade_chat_dialog.exec()

    def _recruitment_chat(self):
        messages = list(getattr(config, "RECRUITMENT_CHAT_MESSAGES", [""]) or [""])
        self.recruitment_chat_dialog = ChatMessagesDialog(
            messages,
            self._save_recruitment_chat_messages,
            self._copy_text,
            "Recruitment",
            self,
        )
        self.recruitment_chat_dialog.exec()

    def _save_trade_chat_messages(self, messages: list[str]):
        config.TRADE_CHAT_MESSAGES = [str(message) for message in messages]
        if not config.TRADE_CHAT_MESSAGES:
            config.TRADE_CHAT_MESSAGES = [""]
        _save_ui_settings()

    def _save_recruitment_chat_messages(self, messages: list[str]):
        config.RECRUITMENT_CHAT_MESSAGES = [str(message) for message in messages]
        if not config.RECRUITMENT_CHAT_MESSAGES:
            config.RECRUITMENT_CHAT_MESSAGES = [""]
        _save_ui_settings()

    def _notify(self, message: str, status: str = "info", duration_ms: int = 3500, sound: str | None = None, quiet: bool = False):
        if hasattr(self, "summary"):
            self.summary.setText(message)
        sound_event = sound or {
            "success": "success",
            "warning": "warning",
            "error": "error",
            "trade": "trade",
        }.get(status, "info")
        if not quiet:
            play_alert(sound_event)
        if not getattr(config, "VISUAL_NOTIFICATIONS_ENABLED", True):
            return
        toast = Toast(message, status, duration_ms)
        self.local_toasts = [item for item in self.local_toasts if item.isVisible()]
        self.local_toasts.append(toast)
        toast.destroyed.connect(lambda _obj=None, t=toast: self._remove_local_toast(t))
        self._place_local_toasts()
        toast.show()

    def _remove_local_toast(self, toast: Toast):
        self.local_toasts = [item for item in self.local_toasts if item is not toast and item.isVisible()]
        self._place_local_toasts()

    def _place_local_toasts(self):
        for index, toast in enumerate(self.local_toasts[:5]):
            toast.place(index)

    def _copy_text(self, text: str, success_message: str, failure_message: str) -> bool:
        text = str(text or "").strip()
        if not text:
            self._notify(failure_message, "warning")
            return False
        QApplication.clipboard().setText(text)
        self._notify(success_message, "success")
        return True

    def _show_buyers(self, url_name: str, display_name: str):
        url_name = str(url_name or "").strip()
        display_name = str(display_name or "").strip()
        if not url_name:
            self._notify("No item URL found for buyer lookup.", "warning")
            return
        self.summary.setText(f"Looking up buyers for {display_name}...")

        def worker():
            try:
                self.buyer_search_ready.emit(self.on_buyer_search(url_name, display_name))
            except Exception as e:
                self.buyer_search_error.emit(str(e))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_buyer_search(self, result: dict):
        orders = result.get("top_orders", []) or []
        display_name = str(result.get("display_name", "") or "item")
        if not orders:
            self._notify(f"No active buyers found for {display_name}.", "warning")
            return
        dialog = BuyerListDialog(result, self._copy_text, self)
        dialog.exec()

    def _fail_buyer_search(self, message: str):
        self._notify(f"Buyer lookup failed: {message}", "error", 5000)

    def _listed_value(self, url: str, field: str):
        listing = self.store.listings.get(url)
        if listing is None:
            return None
        if field == "price":
            return max(config.MIN_LISTING_PRICE, listing.platinum)
        if field == "quantity":
            return max(1, listing.quantity)
        return bool(listing.visible)

    def _record_edit(self, url: str, field: str, value):
        """The user changed a cell: remember it, tick the row and mark it as not sent."""
        listed = self._listed_value(url, field)
        if listed is None:
            return
        edits = self._unsent.setdefault(url, {})
        # A price put back to the listed one is still a choice: the preset must not replace it.
        if value == listed and field != "price":
            edits.pop(field, None)
        else:
            edits[field] = (listed, value)
        if not edits:
            del self._unsent[url]
        row = self._row_of(url)
        if row is not None:
            if url in self._unsent:
                self.table.cellWidget(row, 0).setChecked(True)
            self._mark_row(row, url)
        self._update_selection_feedback()

    def _row_of(self, url: str) -> int | None:
        for row in range(self.table.rowCount()):
            header = self.table.verticalHeaderItem(row)
            if header is not None and header.text() == url:
                return row
        return None

    def _unsent_changes(self, url: str) -> list[str]:
        """What differs between a row and the market, in words."""
        changes = []
        for field, (_base, value) in self._unsent.get(url, {}).items():
            listed = self._listed_value(url, field)
            if value == listed:
                continue
            if field == "visible":
                changes.append("visible" if value else "hidden")
            else:
                changes.append(f"{field} {listed} \u2192 {value}")
        return changes

    def _mark_row(self, row: int, url: str):
        item = self.table.item(row, 1)
        if item is None:
            return
        changes = self._unsent_changes(url)
        font = item.font()
        font.setItalic(bool(changes))
        font.setBold(bool(changes))
        item.setFont(font)
        item.setData(Qt.ForegroundRole, QColor(C_GOLD) if changes else None)
        item.setToolTip(
            f"Not sent yet: {', '.join(changes)}. Press Update selected to send it." if changes else ""
        )

    def _settle_unsent(self) -> list[str]:
        """Drop edits the market now has, or that no longer apply. Returns the names to warn about."""
        outdated = []
        for url in list(self._unsent):
            edits = self._unsent[url]
            for field, (base, value) in list(edits.items()):
                listed = self._listed_value(url, field)
                if listed == value and (value != base or url in self._sent_urls):
                    del edits[field]
                elif listed != base:
                    # e.g. some sold since the edit: sending the old number would list them again.
                    del edits[field]
                    if listed is not None:
                        outdated.append(f"{self.store.display_name(url)} ({field})")
            if not edits:
                del self._unsent[url]
        return outdated

    def refresh_rows(self):
        self.store.load()
        rows = self.store.listed_rows()
        outdated = self._settle_unsent()
        ticked = {url for _row, url in self._selected_rows() if url in self._unsent}
        self.table.setUpdatesEnabled(False)
        try:
            self.table.setRowCount(0)
            for listing in rows:
                row = self.table.rowCount()
                self.table.insertRow(row)
                use = _StyledCheckBox()
                use.setChecked(listing.url_name in ticked)
                use.toggled.connect(self._update_selection_feedback)
                self.table.setCellWidget(row, 0, use)
                self.table.setItem(row, 1, _table_item(listing.display_name))
                chat = _button("💬", C_BG3, C_TEXT)
                chat.setToolTip("Show active buyers and copy a WTS whisper")
                chat.clicked.connect(
                    lambda _checked=False, url=listing.url_name, name=listing.display_name: self._show_buyers(url, name)
                )
                self.table.setCellWidget(row, 2, chat)
                qty = NumberEditor(1, 999, max(1, listing.quantity))
                self.table.setCellWidget(row, 3, qty)
                market = self.market_prices.get(listing.url_name, {})
                self.table.setItem(row, 4, _table_item(f"{market.get('lowest', '...')}p" if market else "...", mono=True))
                self.table.setItem(row, 5, _table_item(f"{market.get('most_common', market.get('price', '...'))}p" if market else "...", mono=True))
                self.table.setItem(row, 6, _table_item(f"{market.get('highest', '...')}p" if market else "...", mono=True))
                price = NumberEditor(config.MIN_LISTING_PRICE, 99999, max(config.MIN_LISTING_PRICE, listing.platinum))
                self.table.setCellWidget(row, 7, price)
                visible = QComboBox()
                visible.addItem("visible", True)
                visible.addItem("hidden", False)
                visible.setCurrentText("visible" if listing.visible else "hidden")
                self.table.setCellWidget(row, 8, visible)
                url = listing.url_name
                edits = self._unsent.get(url, {})
                if "quantity" in edits:
                    qty.setValue(edits["quantity"][1])
                if "price" in edits:
                    price.setValue(edits["price"][1])
                if "visible" in edits:
                    visible.setCurrentText("visible" if edits["visible"][1] else "hidden")
                qty.userEdited.connect(lambda value, url=url: self._record_edit(url, "quantity", value))
                price.userEdited.connect(lambda value, url=url: self._record_edit(url, "price", value))
                visible.activated.connect(
                    lambda _index, url=url, box=visible: self._record_edit(url, "visible", bool(box.currentData()))
                )
                delete = _button("Delete", C_RED, "white")
                delete.clicked.connect(lambda _checked=False, url=listing.url_name: self._delete_one(url))
                self.table.setCellWidget(row, 9, delete)
                self.table.setVerticalHeaderItem(row, QTableWidgetItem(listing.url_name))
                sort_key = QTableWidgetItem()
                sort_key.setData(Qt.EditRole, 0)
                sort_key.setData(Qt.UserRole, listing.url_name)
                self.table.setItem(row, 10, sort_key)
                self._mark_row(row, url)
        finally:
            self.table.setUpdatesEnabled(True)
            self.table.viewport().update()
        self._update_selection_feedback()
        self.summary.setText(f"Ready  ·  {len(self.store.listings)} listings")
        self._filter_inventory_rows(self.inventory_search.text())
        if hasattr(self, "owned_inventory"):
            self.owned_inventory.reload()
            self.mastery_page.reload()
        if outdated:
            self._notify(
                "These listings changed on warframe.market, so your unsent edit was dropped: "
                + ", ".join(outdated), "warning", 8000,
            )

    def _arcane_listings_changed(self, listing_map: dict):
        """The Arcanes tab changed the market listings: bring the Trading Post up to date."""
        self.store.replace_listings(listing_map)
        self.market_prices.clear()
        self.refresh_rows()
        self.preview_prices()

    def _send_to_watchlist(self, items: list[tuple[str, str]]):
        """Open Trading Tools, Watchlist and add items sent from the Item List or Mastery List."""
        self.tabs.setCurrentIndex(self.trading_tab_index)
        self.trading_page.tabs.setCurrentWidget(self.trading_page.watchlist)
        self.trading_page.watchlist.add_from_pages(items)

    def _on_dashboard_tab_changed(self, index: int):
        if index == getattr(self, "owned_tab_index", -1):
            self.owned_inventory.reload()
            self.owned_inventory.maybe_auto_refresh()
        elif index == getattr(self, "mastery_tab_index", -1):
            self.mastery_page.reload()
        elif index == getattr(self, "arcanes_tab_index", -1):
            self.arcanes_page.on_shown()
        elif index == getattr(self, "trading_tab_index", -1):
            self.trading_page.on_shown()

    def _filter_inventory_rows(self, query: str):
        query = str(query or "").strip().casefold()
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 1)
            name = item.text() if item is not None else ""
            self.table.setRowHidden(row, bool(query) and query not in name.casefold())

    def _sort_inventory_column(self, column: int):
        if column not in (1, 3, 7):
            return
        sort_order = self._listing_sort_orders[column]
        self._listing_sort_orders[column] = (
            Qt.AscendingOrder if sort_order == Qt.DescendingOrder else Qt.DescendingOrder
        )
        for row in range(self.table.rowCount()):
            if column == 1:
                name = self.table.item(row, 1)
                value = name.text().casefold() if name is not None else ""
            else:
                editor = self.table.cellWidget(row, column)
                value = editor.value() if isinstance(editor, NumberEditor) else 0
            sort_key = self.table.item(row, 10)
            if sort_key is None:
                sort_key = QTableWidgetItem()
                self.table.setItem(row, 10, sort_key)
                header = self.table.verticalHeaderItem(row)
                sort_key.setData(Qt.UserRole, header.text() if header is not None else "")
            sort_key.setData(Qt.EditRole, value)
        self.table.sortItems(10, sort_order)
        for row in range(self.table.rowCount()):
            sort_key = self.table.item(row, 10)
            if sort_key is not None:
                self.table.setVerticalHeaderItem(row, QTableWidgetItem(str(sort_key.data(Qt.UserRole) or "")))
        self._active_listing_sort_column = column
        quantity_label = "Quantity ↕"
        price_label = "Price ↕"
        names_label = "Names ↕"
        if column == 3:
            quantity_label = "Quantity ↓" if sort_order == Qt.DescendingOrder else "Quantity ↑"
        elif column == 7:
            price_label = "Price ↓" if sort_order == Qt.DescendingOrder else "Price ↑"
        else:
            names_label = "Names A-Z" if sort_order == Qt.AscendingOrder else "Names Z-A"
        self.table.setHorizontalHeaderItem(1, QTableWidgetItem(names_label))
        self.table.setHorizontalHeaderItem(3, QTableWidgetItem(quantity_label))
        self.table.setHorizontalHeaderItem(7, QTableWidgetItem(price_label))
        self.table.horizontalHeaderItem(1).setToolTip("Click to sort names A-Z or Z-A")
        self.table.horizontalHeaderItem(3).setToolTip("Click to sort by your listed quantity")
        self.table.horizontalHeaderItem(7).setToolTip("Click to sort by your listed price")

    def _apply_table_alignment(self):
        alignment = _table_text_alignment()
        for row in range(self.table.rowCount()):
            for col in range(self.table.columnCount()):
                item = self.table.item(row, col)
                if item is not None:
                    item.setTextAlignment(alignment)
                widget = self.table.cellWidget(row, col)
                if isinstance(widget, NumberEditor):
                    widget.applyAlignment()

    def _set_all(self, value: bool):
        for row in range(self.table.rowCount()):
            self.table.cellWidget(row, 0).setChecked(value)
        self._update_selection_feedback()

    def _select_prime(self):
        for row in range(self.table.rowCount()):
            url_item = self.table.verticalHeaderItem(row)
            name_item = self.table.item(row, 1)
            url = url_item.text() if url_item is not None else ""
            display_name = name_item.text() if name_item is not None else ""
            self.table.cellWidget(row, 0).setChecked(_is_prime_item(display_name, url))
        self._update_selection_feedback()

    def _select_non_prime(self):
        for row in range(self.table.rowCount()):
            url_item = self.table.verticalHeaderItem(row)
            name_item = self.table.item(row, 1)
            url = url_item.text() if url_item is not None else ""
            display_name = name_item.text() if name_item is not None else ""
            self.table.cellWidget(row, 0).setChecked(not _is_prime_item(display_name, url))
        self._update_selection_feedback()

    def _update_selection_feedback(self, _checked: bool = False):
        if not hasattr(self, "selection_feedback"):
            return
        selected = sum(
            bool(self.table.cellWidget(row, 0).isChecked())
            for row in range(self.table.rowCount())
        )
        total = self.table.rowCount()
        unsent = sum(bool(self._unsent_changes(url)) for url in self._unsent)
        note = f"  \u00b7  {unsent} unsent" if unsent else ""
        self.selection_feedback.setText(f"{selected} of {total} selected{note}")
        self._fit_bars()   # the longer label may no longer fit beside the buttons

    def _set_reward_enabled(self, value: bool):
        config.REWARD_PRICE_CHECK_ENABLED = bool(value)
        _save_ui_settings()
        self.on_reward_toggle(bool(value))

    def _set_trade_scan_enabled(self, value: bool):
        self.on_trade_scan_toggle(bool(value))

    def set_reward_queue_count(self, count: int):
        count = max(0, int(count))
        self.reward_queue_button.setText(f"Review rewards ({count})")
        self.reward_queue_button.setEnabled(count > 0)

    def _set_log_viewing(self, value: bool):
        if value:
            if self.log_dialog is None:
                self.log_dialog = LogViewerDialog(self.log_stream, self)
                self.log_dialog.finished.connect(lambda _result: self.log_check.setChecked(False))
            self.log_dialog.show()
            self.log_dialog.raise_()
            self.log_dialog.activateWindow()
            return
        if self.log_dialog is not None and self.log_dialog.isVisible():
            self.log_dialog.close()

    def preview_prices(self):
        urls = [self.table.verticalHeaderItem(row).text() for row in range(self.table.rowCount())]
        if not urls:
            return
        self.summary.setText("Fetching market prices...")

        def worker():
            try:
                prices = self.on_price_preview(urls, config.PRICE_STRATEGY_MOST_COMMON)
                msg = f"Loaded market prices for {len(prices)} item(s)."
            except Exception as e:
                prices = {}
                msg = f"ERROR: {e}"
            self.prices_ready.emit(prices, msg)

        threading.Thread(target=worker, daemon=True).start()

    def _finish_prices(self, prices: dict[str, dict[str, int]], msg: str):
        self.market_prices.update(prices)
        self.table.setUpdatesEnabled(False)
        try:
            for row in range(self.table.rowCount()):
                url = self.table.verticalHeaderItem(row).text()
                if url in self.market_prices:
                    info = self.market_prices[url]
                    for column, value in (
                        (4, info.get("lowest", "...")),
                        (5, info.get("most_common", info.get("price", "..."))),
                        (6, info.get("highest", "...")),
                    ):
                        item = self.table.item(row, column)
                        if item is not None:
                            item.setText(f"{value}p")
                            item.setTextAlignment(_table_text_alignment())
            self.apply_mode()
        finally:
            self.table.setUpdatesEnabled(True)
            self.table.viewport().update()
        self.summary.setText(msg)

    def _change_mode(self, _mode: str = ""):
        """Picking a price strategy replaces typed prices too: the user asked for the preset."""
        for url in list(self._unsent):
            self._unsent[url].pop("price", None)
            if not self._unsent[url]:
                del self._unsent[url]
            row = self._row_of(url)
            if row is not None:
                self._mark_row(row, url)
        self._update_selection_feedback()
        self.apply_mode()

    def apply_mode(self):
        mode = self.mode.currentText()
        missing = False
        for row in range(self.table.rowCount()):
            url = self.table.verticalHeaderItem(row).text()
            if "price" in self._unsent.get(url, {}):
                continue
            info = self.market_prices.get(url)
            if not info:
                missing = True
                continue
            lowest = info["lowest"]
            if mode == "Quicksell":
                price = lowest
            elif mode == "Most Common -1":
                price = info["price"] - 1
            elif mode == "Most Common -2":
                price = info["price"] - 2
            elif mode == "Lowest -1p":
                price = lowest - 1
            elif mode == "Lowest +1p":
                price = lowest + 1
            elif mode == "Lowest +2p":
                price = lowest + 2
            elif mode == "Lowest +3p":
                price = lowest + 3
            else:
                price = info["price"]
            self.table.cellWidget(row, 7).setValue(max(config.MIN_LISTING_PRICE, int(price)))
        if missing and self.table.rowCount():
            self.summary.setText("Some rows do not have loaded market prices yet.")

    def _refresh(self):
        self._run_background(self.on_refresh, reload_rows=True)

    def _token(self):
        TokenDialog(self.on_save_token).exec()
        if getattr(config, "WFM_TOKEN", ""):
            self._hide_login_button()
            self._notify("Token saved. Login button moved to Settings backup token.", "success")

    def _settings(self):
        old_token = str(getattr(config, "WFM_TOKEN", "") or "")
        result = SettingsDialog(
            self,
            on_hotkeys_changed=self.on_hotkeys_changed,
            on_ocr_changed=self.on_ocr_changed,
            on_save_settings_token=self.on_save_settings_token,
        ).exec()
        _load_color_settings()
        _apply_app_style(QApplication.instance())
        self._apply_table_alignment()
        new_token = str(getattr(config, "WFM_TOKEN", "") or "")
        self._update_connection_status()
        if result == QDialog.Accepted and new_token and new_token != old_token:
            self._hide_login_button()
            self._run_background(self.on_refresh, reload_rows=True)

    def _update_connection_status(self):
        has_token = bool(str(getattr(config, "WFM_TOKEN", "") or "").strip())
        self.tabs.set_status("Market linked" if has_token else "No market token", has_token)

    def _hide_login_button(self):
        self._update_connection_status()
        if self.login_button is None:
            return
        self.login_button.hide()
        self.login_button.setParent(None)
        self.login_button = None

    def _update_selected(self):
        selected = {}
        for row, url in self._selected_rows():
            selected[url] = {
                "price": self.table.cellWidget(row, 7).value(),
                "quantity": self.table.cellWidget(row, 3).value(),
                "visible": bool(self.table.cellWidget(row, 8).currentData()),
            }
        if not selected:
            self.summary.setText("No rows selected.")
            return
        self._send_updates(selected)

    def _update_rows(self, rows: list[tuple[int, str]], summary_empty: str = "No rows selected."):
        selected = {}
        for row, url in rows:
            selected[url] = {
                "price": self.table.cellWidget(row, 7).value(),
                "quantity": self.table.cellWidget(row, 3).value(),
                "visible": bool(self.table.cellWidget(row, 8).currentData()),
            }
        if not selected:
            self.summary.setText(summary_empty)
            return
        self._send_updates(selected)

    def _send_updates(self, selected: dict):
        if not self._background_busy:
            self._sent_urls = set(selected)
        self._run_background(lambda: self.on_update_prices(selected, self._strategy()), reload_rows=True)

    def _set_all_visibility(self, visible: bool):
        rows: list[tuple[int, str]] = []
        label = "visible" if visible else "hidden"
        for row in range(self.table.rowCount()):
            header = self.table.verticalHeaderItem(row)
            combo = self.table.cellWidget(row, 8)
            if header is None or combo is None:
                continue
            rows.append((row, header.text()))
        if not rows:
            self.summary.setText("No listings loaded.")
            return
        answer = QMessageBox.question(
            self,
            f"Make all listings {label}?",
            f"This will update {len(rows)} current warframe.market sell listing(s) to {label}. Continue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        for row, _url in rows:
            combo = self.table.cellWidget(row, 8)
            if combo is not None:
                combo.setCurrentText(label)
                self._record_edit(_url, "visible", visible)   # kept and marked if sending fails
        self._update_rows(rows, "No listings loaded.")

    def _strategy(self) -> str:
        return {
            "Most Common -1": config.PRICE_STRATEGY_MOST_COMMON_MINUS_1,
            "Most Common -2": config.PRICE_STRATEGY_MOST_COMMON_MINUS_2,
            "Lowest -1p": config.PRICE_STRATEGY_LOWEST_MINUS_1,
            "Quicksell": config.PRICE_STRATEGY_FAST_SELL,
            "Lowest +1p": config.PRICE_STRATEGY_LOWEST_PLUS_1,
            "Lowest +2p": config.PRICE_STRATEGY_LOWEST_PLUS_2,
            "Lowest +3p": config.PRICE_STRATEGY_LOWEST_PLUS_3,
        }.get(self.mode.currentText(), config.PRICE_STRATEGY_MOST_COMMON)

    def _run_background(self, action: Callable[[], str], reload_rows: bool = False, notify: bool = True):
        if self._background_busy:
            self.summary.setText("An action is already running. Please wait for it to finish.")
            return
        self._background_busy = True
        self._background_notify = notify
        self.summary.setText("Working...")

        def worker():
            try:
                msg = action()
            except Exception as e:
                msg = f"ERROR: {e}"
            self.background_ready.emit(msg, reload_rows)

        threading.Thread(target=worker, daemon=True).start()

    def _finish_background(self, msg: str, reload_rows: bool):
        self._background_busy = False
        if reload_rows:
            self.market_prices.clear()
            self.refresh_rows()
            self._sent_urls = set()
            self.preview_prices()
        if getattr(self, "_background_notify", True) or msg.startswith("ERROR:"):
            self._notify(msg, self._background_status(msg), 6000)

    def _background_status(self, msg: str) -> str:
        text = str(msg or "").strip().lower()
        if not text:
            return "info"
        if text.startswith("error") or text.startswith("not authenticated"):
            return "error"
        if " failed" in text:
            if "0 failed" not in text and "0 skipped/failed" not in text:
                return "warning"
        if any(token in text for token in ("complete", "saved", "updated", "deleted")):
            return "success"
        return "info"

    def _update_all(self):
        self._set_all(True)
        self._update_selected()

    def _selected_rows(self) -> list[tuple[int, str]]:
        rows: list[tuple[int, str]] = []
        for row in range(self.table.rowCount()):
            use = self.table.cellWidget(row, 0)
            header = self.table.verticalHeaderItem(row)
            if use is None or header is None or not use.isChecked():
                continue
            rows.append((row, header.text()))
        return rows

    def _confirm_delete(self, title: str, text: str, urls: list[str] | None = None):
        """Ask before removing from listings.

        Returns (confirmed, also_forget_items, sales, removed). ``sales`` maps url ->
        (name, quantity, total platinum) for what was sold; ``removed`` maps url -> how
        many to take off each listing, sold or not.
        """
        cancelled = (False, False, {}, {})
        answer = QMessageBox.question(
            self,
            title,
            text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return cancelled
        entries = []
        for url in urls or []:
            listing = self.store.listings.get(url)
            quantity = int(listing.quantity) if listing is not None else 1
            total = int(listing.platinum) * quantity if listing is not None else 0
            entries.append((url, self.store.display_name(url), quantity, total))
        picked = _ask_removed(self, entries)
        if picked is None:
            return cancelled
        sold, removed = picked
        sales = {slug: (name, qty, plat) for slug, name, qty, plat in sold}
        if sales and all(url in sales for url in urls or []):
            return True, True, sales, removed
        forget = QMessageBox.question(
            self,
            "Remove from Item List too?",
            "Also take what was not sold off the Item List?\n\n"
            "Choose Yes if you no longer have it. Choose No to keep it in your item list.\n"
            "Parts that your listed sets need are kept either way.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        return True, forget == QMessageBox.StandardButton.Yes, sales, removed

    def _split_partial(
        self, urls: list[str], sales: dict | None, removed: dict[str, int] | None = None,
    ) -> tuple[list[str], dict[str, int]]:
        """Split urls into listings to delete and listings to lower (fewer removed than the listing holds)."""
        reduce: dict[str, int] = {}
        for url in urls:
            sale = (sales or {}).get(url)
            count = sale[1] if sale else (removed or {}).get(url)
            listing = self.store.listings.get(url)
            if count is not None and listing is not None and int(count) < int(listing.quantity):
                reduce[url] = int(listing.quantity) - int(count)
        return [url for url in urls if url not in reduce], reduce

    def _parts_needed_by_listed_sets(self, slug: str) -> int:
        """How many of a part the Set listings still on the market are made of."""
        needed = 0
        for listing in list(self.store.listings.values()):
            if not listing.slug.endswith("_set"):
                continue
            status = self.owned_inventory.catalog.status_for(listing.slug, {})
            for part in (status.parts if status is not None else []):
                if part.slug == slug:
                    needed += int(part.needed) * int(listing.quantity)
        return needed

    def _take_off_item_list(self, url: str, count: int | None) -> tuple[int, int, int]:
        """Take unsold, removed copies off the Item List (all of them when ``count`` is None).

        Returns (rows removed, copies lowered, copies kept for listed sets).
        """
        slug = split_listing_key(url)[0]
        item = self.store.items.get(slug)
        if item is None:
            return 0, 0, 0
        owned = int(item.quantity)
        wanted = 0 if count is None else max(0, owned - int(count))
        left = max(wanted, min(owned, Dashboard._parts_needed_by_listed_sets(self, slug)))
        if left <= 0:
            return self.store.remove_items([slug]), 0, 0
        if left < owned:
            self.store.take_item_quantity(slug, owned - left)
        return 0, owned - left, left - wanted

    def _delete_and_forget(
        self, delete: Callable[[], str], urls: list[str], forget: bool, sales: dict | None = None,
        reduce: dict[str, int] | None = None, removed: dict[str, int] | None = None,
    ) -> Callable[[], str]:
        """Wrap a delete action so what was removed also leaves the Item List.

        ``reduce`` maps url -> quantity to leave on the listing: those listings are lowered, not deleted.
        Sold copies always leave the Item List; unsold ones only with ``forget``.
        """
        sales = sales or {}
        removed = removed or {}

        def take_parts(url: str, quantity: int):
            """A sold Set uses up its parts, so they leave the Item List too."""
            if url.endswith("_set"):
                self.store.take_set_parts(url, quantity, self.owned_inventory.catalog)

        def action() -> str:
            notes = []
            unsold: list[tuple[str, int | None]] = []   # taken off the Item List once listings are settled
            if reduce:
                updates = {}
                for url, remaining in reduce.items():
                    listing = self.store.listings.get(url)
                    if listing is not None:
                        updates[url] = {"price": listing.platinum, "quantity": remaining, "visible": listing.visible}
                notes.append(self.on_update_prices(updates, self._strategy()))
                for url, remaining in reduce.items():
                    listing = self.store.listings.get(url)
                    if listing is None or int(listing.quantity) != remaining:
                        continue   # the market was not lowered, so nothing else changes
                    if url in sales:
                        name, quantity, platinum = sales[url]
                        self.store.add_sale(url, name, quantity, platinum, take_from_items=True)
                        take_parts(url, quantity)
                    elif forget:
                        unsold.append((url, removed.get(url)))
            message = delete() if urls else ""
            if notes:
                message = " ".join(n for n in (*notes, message) if n)
            # The delete refreshes the listings from the market, so anything no
            # longer listed was really deleted.
            gone = [url for url in urls if url not in self.store.listings]
            dropped = lowered = kept = 0
            for url in gone:
                if url in sales:   # only listings that really went are logged as sold
                    name, quantity, platinum = sales[url]
                    slug = split_listing_key(url)[0]
                    owned = int(self.store.items[slug].quantity) if slug in self.store.items else quantity
                    if quantity < owned:   # sold only some: keep the rest on the Item List
                        self.store.add_sale(url, name, quantity, platinum, take_from_items=True)
                    else:
                        self.store.add_sale(url, name, quantity, platinum)
                        dropped += self.store.remove_items([url])
                    take_parts(url, quantity)
                elif forget:
                    unsold.append((url, removed.get(url)))
            for url, count in unsold:
                rows, copies, held = Dashboard._take_off_item_list(self, url, count)
                dropped, lowered, kept = dropped + rows, lowered + copies, kept + held
            if dropped:
                message += f" Removed {dropped} from the Item List."
            if lowered:
                message += f" Took {lowered} off the Item List."
            if kept:
                message += f" Kept {kept} there for your listed sets."
            return message
        return action

    def _delete_selected(self):
        selected = [url for _row, url in self._selected_rows()]
        if not selected:
            self.summary.setText("No rows selected.")
            return
        confirmed, forget, sales, removed = self._confirm_delete(
            "Remove from selected listings?",
            f"Remove from {len(selected)} selected warframe.market sell listing(s)?\n\n"
            "Next you choose how many to remove from each.",
            selected,
        )
        if not confirmed:
            return
        to_delete, reduce = self._split_partial(selected, sales, removed)
        self._run_background(
            self._delete_and_forget(
                lambda: self.on_delete_listings(to_delete), to_delete, forget, sales, reduce, removed),
            reload_rows=True,
        )

    def _delete_all(self):
        count = self.table.rowCount()
        if count <= 0:
            self.summary.setText("No listings to delete.")
            return
        urls = list(self.store.listings)
        confirmed, forget, sales, removed = self._confirm_delete(
            "Remove from all listings?",
            f"Remove from all {count} current warframe.market sell listings?\n\n"
            "Next you choose how many to remove from each.",
            urls,
        )
        if not confirmed:
            return
        to_delete, reduce = self._split_partial(urls, sales, removed)
        delete_action = self.on_delete_all_listings if not reduce else (lambda: self.on_delete_listings(to_delete))
        self._run_background(
            self._delete_and_forget(delete_action, to_delete, forget, sales, reduce, removed),
            reload_rows=True,
        )

    def _delete_one(self, url_name: str):
        display_name = self.store.display_name(url_name)
        text = f"Remove from this warframe.market sell listing?\n\n{display_name}"
        if self._unsent_changes(url_name):
            text += (f"\n\nIt has an unsent change ({', '.join(self._unsent_changes(url_name))}). "
                     "The next step counts from what is listed on warframe.market now.")
        confirmed, forget, sales, removed = self._confirm_delete("Remove from listing?", text, [url_name])
        if not confirmed:
            return
        to_delete, reduce = self._split_partial([url_name], sales, removed)
        self._run_background(
            self._delete_and_forget(
                lambda: self.on_delete_listing(url_name), to_delete, forget, sales, reduce, removed),
            reload_rows=True,
        )


class UIController:
    def __init__(self):
        self.app = QApplication.instance() or QApplication([])
        self.log_stream = _install_log_capture()
        icon = _app_icon()
        if not icon.isNull():
            self.app.setWindowIcon(icon)
        _apply_app_style(self.app)
        self.invoker = _Invoker()
        self.dashboard: Dashboard | None = None
        self.reward_queue_count = 0
        self.reward_tags: list[RewardPriceTag] = []
        self.toasts: list[Toast] = []
        global _overlay_refresh_hook
        _overlay_refresh_hook = self.overlay_refresh_options
        self.saved_ducat_dialogs: list[SavedDucatDialog] = []
    def invoke(self, fn: Callable[[], object], wait: bool = False):
        if wait and QThread.currentThread() == self.app.thread():
            return fn()
        if not wait:
            self.invoker.call.emit(fn)
            return None
        done = threading.Event()
        result: queue.Queue = queue.Queue(maxsize=1)

        def wrapped():
            try:
                result.put((True, fn()))
            except Exception as e:
                result.put((False, e))
            finally:
                done.set()

        self.invoker.call.emit(wrapped)
        done.wait()
        ok, value = result.get()
        if ok:
            return value
        raise value

    def show_dashboard(self, **kwargs):
        def _show():
            if self.dashboard is None:
                self.dashboard = Dashboard(**kwargs)
                self.dashboard.set_reward_queue_count(self.reward_queue_count)
            self.dashboard.showMaximized()
            self.dashboard.raise_()
            self.dashboard.activateWindow()
        self.invoke(_show)

    def bring_to_front(self):
        """Show the existing window, even from the tray (used when Parallel is opened again)."""
        def _show():
            dashboard = self.dashboard
            if dashboard is None:
                return
            QApplication.instance().setQuitOnLastWindowClosed(True)
            dashboard.showMaximized()
            dashboard.raise_()
            dashboard.activateWindow()
        self.invoke(_show)

    def refresh_dashboard_profile(self):
        """Reload the visible listing profile after an external profile mutation."""
        def _refresh():
            dashboard = self.dashboard
            if dashboard is None or not dashboard.isVisible():
                return
            dashboard.refresh_rows()
            dashboard.market_prices.clear()
            dashboard.preview_prices()
        self.invoke(_refresh)

    def set_reward_queue_count(self, count: int):
        self.reward_queue_count = max(0, int(count))
        self.invoke(
            lambda: self.dashboard.set_reward_queue_count(self.reward_queue_count)
            if self.dashboard is not None else None
        )

    def show_inventory_review(
        self,
        items: list[InventoryItem],
        price_map: dict[str, PriceInfo],
        existing_listing_map: dict[str, ExistingListing] | None = None,
        scan_title: str = "Inventory scan",
        saved_ducat_items: list[dict] | None = None,
        failed_positions: list[tuple[int, int]] | None = None,
        preselect_single_item: bool = False,
        queued_reward_rows: list[dict] | None = None,
        compact: bool = False,
    ):
        def _show():
            dialog = InventoryReviewDialog(
                items,
                price_map,
                existing_listing_map,
                scan_title,
                saved_ducat_items,
                failed_positions,
                preselect_single_item,
                parent=None,
                queued_reward_rows=queued_reward_rows,
                compact=compact,
            )
            # Independent native window: dashboard focus/minimization must not
            # follow the review, and reviewing must not block other windows.
            dialog.setWindowModality(Qt.NonModal)

            def _bring_review_forward_once():
                dialog.raise_()
                dialog.activateWindow()
                if sys.platform != "win32":
                    return
                try:
                    import ctypes

                    hwnd = int(dialog.winId())
                    user32 = ctypes.windll.user32
                    flags = 0x0001 | 0x0002 | 0x0040  # NOSIZE | NOMOVE | SHOWWINDOW
                    user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, flags)  # HWND_TOPMOST
                    user32.SetForegroundWindow(hwnd)
                except Exception:
                    pass

            # Wait for the result without QDialog.exec(), which would make this
            # independent window application-modal. Keep the UI event loop live.
            review_loop = QEventLoop()
            dialog.finished.connect(review_loop.quit)
            QApplication.instance().aboutToQuit.connect(review_loop.quit)
            dialog.show()
            QTimer.singleShot(0, _bring_review_forward_once)
            review_loop.exec()
            if dialog.result() == QDialog.Accepted:
                selected_items = dialog.selected_items
            else:
                selected_items = []
            dialog.hide()
            dialog.deleteLater()
            if queued_reward_rows is not None:
                return selected_items, dialog.removed_queued_rewards
            return selected_items
        return self.invoke(_show, wait=True)

    def show_saved_ducat_items(self, rows: list[dict], title: str = "Saved for ducats"):
        if not rows:
            return

        def _show():
            dialog = SavedDucatDialog(rows, title)
            dialog.setAttribute(Qt.WA_DeleteOnClose)
            self.saved_ducat_dialogs = [item for item in self.saved_ducat_dialogs if item.isVisible()]
            self.saved_ducat_dialogs.append(dialog)
            dialog.destroyed.connect(
                lambda _obj=None, d=dialog: self.saved_ducat_dialogs.remove(d)
                if d in self.saved_ducat_dialogs else None
            )
            dialog.show()
            dialog.raise_()
            dialog.activateWindow()

        self.invoke(_show)

    def snip_screen_area(self):
        def _show():
            screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
            if screen is None:
                return None
            screenshot = screen.grabWindow(0)
            if screenshot.isNull():
                self.toast("Could not capture this screen for item selection.", "error", 5000)
                return None
            dialog = ScreenSelectionOverlay(screen, screenshot)
            if dialog.exec() != QDialog.Accepted or dialog.selected_image is None:
                return None
            image = dialog.selected_image.convertToFormat(QImage.Format.Format_RGB888)
            pixels = np.frombuffer(
                image.constBits(),
                dtype=np.uint8,
                count=image.sizeInBytes(),
            )
            rgb = pixels.reshape(image.height(), image.bytesPerLine())[:, : image.width() * 3]
            rgb = rgb.reshape(image.height(), image.width(), 3)
            return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR).copy(), dialog.selected_image.copy()

        return self.invoke(_show, wait=True)

    def toast(self, message: str, status: str = "info", duration_ms: int = 3500):
        if not getattr(config, "VISUAL_NOTIFICATIONS_ENABLED", True):
            return

        def _show():
            toast = Toast(message, status, duration_ms)
            self.toasts = [item for item in self.toasts if item.isVisible()]
            self.toasts.append(toast)
            toast.destroyed.connect(lambda _obj=None, t=toast: self._remove_toast(t))
            self._place_toasts()
            toast.show()

        self.invoke(_show)

    def alert(self, message: str, status: str = "info", duration_ms: int = 5000, sound: str = "info"):
        self.toast(message, status, duration_ms)
        play_alert(sound)

    # ── progress overlay (dots over the game) ─────────────
    def _step_overlay(self, kind: str) -> StepOverlay | None:
        spec = OVERLAY_SPECS.get(kind)
        if spec is None:
            return None
        overlays = self.__dict__.setdefault("_step_overlays", {})
        overlay = overlays.get(kind)
        if overlay is None:
            overlay = StepOverlay(
                spec[0], spec[1],
                corner=getattr(config, "STEP_OVERLAY_CORNER", "top_right"),
                show_labels=getattr(config, "STEP_OVERLAY_LABELS", True),
                hide_after=getattr(config, "STEP_OVERLAY_HIDE_SECONDS", 0),
            )
            overlays[kind] = overlay
        return overlay

    def overlay_active(self, kind: str, active: bool):
        """Show or hide a task's pill: it is only up while its feature is switched on."""
        def _apply():
            self.__dict__.setdefault("_step_overlay_wanted", {})[kind] = bool(active)
            overlay = self._step_overlay(kind)
            if overlay is not None:
                overlay.set_active(bool(active) and bool(getattr(config, "STEP_OVERLAY_ENABLED", True)))
        self.invoke(_apply)

    def overlay_step(self, kind: str, index: int, state: str = "done", note: str = ""):
        def _apply():
            overlay = self._step_overlay(kind)
            if overlay is not None:
                overlay.set_state(index, state, note)
        self.invoke(_apply)

    def overlay_reset(self, kind: str):
        def _apply():
            overlay = self._step_overlay(kind)
            if overlay is not None:
                overlay.reset()
        self.invoke(_apply)

    def overlay_refresh_options(self):
        """Apply changed Settings (corner, words, hide delay, on/off) to pills already built."""
        def _apply():
            wanted = self.__dict__.get("_step_overlay_wanted", {})
            for kind, overlay in self.__dict__.get("_step_overlays", {}).items():
                overlay.apply_options(
                    getattr(config, "STEP_OVERLAY_CORNER", "top_right"),
                    getattr(config, "STEP_OVERLAY_LABELS", True),
                    getattr(config, "STEP_OVERLAY_HIDE_SECONDS", 0),
                )
                overlay.set_active(
                    bool(wanted.get(kind)) and bool(getattr(config, "STEP_OVERLAY_ENABLED", True))
                )
        self.invoke(_apply)

    def busy_start(self, message: str, max_ms: int = 120000):
        """Show a notification with a moving bar until busy_end(); returns a handle or None."""
        if not getattr(config, "VISUAL_NOTIFICATIONS_ENABLED", True):
            return None

        def _show():
            toast = Toast(message, "info", max_ms, busy=True)
            self.toasts = [item for item in self.toasts if item.isVisible()]
            self.toasts.append(toast)
            toast.destroyed.connect(lambda _obj=None, t=toast: self._remove_toast(t))
            self._place_toasts()
            toast.show()
            return toast

        return self.invoke(_show, wait=True)

    def busy_update(self, handle, message: str):
        if handle is not None:
            self.invoke(lambda: handle.set_message(message))

    def busy_end(self, handle):
        if handle is not None:
            self.invoke(handle.close)

    def _remove_toast(self, toast: Toast):
        self.toasts = [item for item in self.toasts if item is not toast and item.isVisible()]
        self._place_toasts()

    def _place_toasts(self):
        for index, toast in enumerate(self.toasts[:5]):
            toast.place(index)

    def show_reward_prices(self, rewards: list[dict], duration_ms: int | None = None):
        def _show():
            display_ms = int(
                duration_ms
                if duration_ms is not None
                else getattr(config, "REWARD_PRICE_OVERLAY_DURATION_MS", 8000)
            )
            for tag in self.reward_tags:
                tag.close()
            self.reward_tags = []
            style = str(getattr(config, "REWARD_OWNED_STYLE", "cards"))
            card_tags = getattr(self, "reward_card_tags", None)
            panel = getattr(self, "reward_panel", None)
            if style == "cards":
                if panel is not None:
                    panel.hide()
                if card_tags is None:
                    card_tags = self.reward_card_tags = RewardCardTags()
                card_tags.update(rewards, display_ms)
                return
            if card_tags is not None:
                card_tags.hide()
            if style == "panel":
                if panel is None:
                    panel = self.reward_panel = RewardRankPanel()
                panel.update_rows(rewards, display_ms)
                return
            if panel is not None:
                panel.hide()
            # Card rects are capture pixels; Qt positions windows in scaled units.
            screen = QGuiApplication.primaryScreen()
            ratio = max(0.1, screen.devicePixelRatio())
            origin = screen.geometry().topLeft()
            # Tags must not be wider than the gap between neighbouring cards, or they
            # cut each other's text off.
            card_xs = sorted(origin.x() + reward["card_rect"][0] / ratio for reward in rewards)
            gaps = [b - a for a, b in zip(card_xs, card_xs[1:]) if b - a > 20]
            slot = int(min(gaps)) - 6 if gaps else 10_000
            price_w = max(120, min(190, slot))
            panel_w = max(120, min(220, slot))
            for reward in rewards:
                x, y, w, _h = reward["card_rect"]
                x = origin.x() + x / ratio
                y = origin.y() + y / ratio
                w = w / ratio
                base_card_w = float(getattr(config, "REWARD_CARD_RECTS", [(0, 0, 240, 240)])[0][2])
                scale = max(0.1, float(w) / base_card_w)
                tag_x = int(x + (w / 2) - (price_w / 2))
                if getattr(config, "REWARD_PRICE_TAG_POSITION", "above") == "above":
                    tag_y = max(0, int(y - (84 * scale)))
                else:
                    fixed_tag_y = getattr(config, "REWARD_PRICE_TAG_Y", None)
                    tag_y = int((y + 238 * scale) if fixed_tag_y is None else fixed_tag_y * scale)
                owned = reward.get("owned")
                owned_style = str(getattr(config, "REWARD_OWNED_STYLE", "inline"))
                tag = RewardPriceTag(
                    reward["display_name"],
                    reward.get("price"),
                    int(reward.get("match_score", 0) or 0),
                    tag_x,
                    tag_y,
                    display_ms,
                    owned=owned if owned_style != "list" else None,
                    width=price_w,
                    vaulted=bool(reward.get("vaulted")),
                    trend=reward.get("trend"),
                )
                tag.show()
                self.reward_tags.append(tag)
                below = int(y + getattr(config, "REWARD_ALTERNATE_TAG_Y_OFFSET", 410) * scale)
                if owned and owned_style == "list":
                    set_tag = RewardSetTag(
                        owned,
                        int(x + (w / 2) - (panel_w / 2)),
                        int(y + 356 * scale),
                        display_ms,
                        width=panel_w,
                    )
                    set_tag.show()
                    self.reward_tags.append(set_tag)
                    # Keep "Other reads" under the set box instead of overlapping it.
                    below = max(below, set_tag.y() + set_tag.height() + 8)
                alternates = list(reward.get("alternates") or [])
                if alternates and getattr(config, "REWARD_ALTERNATE_TAG_ENABLED", True):
                    alt_x = int(x + (w / 2) - (panel_w / 2))
                    alt_y = below
                    alt_tag = RewardAlternateTag(alternates, alt_x, alt_y, display_ms, width=panel_w)
                    alt_tag.show()
                    self.reward_tags.append(alt_tag)

        self.invoke(_show)

    def run(self):
        self.app.exec()

    def stop(self):
        def stop():
            self.app.quit()
        if QThread.currentThread() == self.app.thread():
            stop()
        else:
            self.invoke(stop)
