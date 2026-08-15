import sys
import math
import requests
import dbus
from dbus.mainloop.glib import DBusGMainLoop
from PySide6.QtCore import Qt, QTimer, QRectF
from PySide6.QtGui import QPainter, QPixmap, QColor, QBrush, QPen, QPainterPath
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, 
    QDialog, QLabel, QComboBox, QSlider, QPushButton, QColorDialog
)

# Enable DBus Loop
DBusGMainLoop(set_as_default=True)

class SettingsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        
        layout = QVBoxLayout(self)

        # Theme Selector
        layout.addWidget(QLabel("Theme Mode:"))
        self.theme_combo = QComboBox()
        self.theme_combo.addItems(["Dark", "Light"])
        self.theme_combo.setCurrentText(parent.theme_mode)
        self.theme_combo.currentTextChanged.connect(parent.set_theme)
        layout.addWidget(self.theme_combo)

        # Disc Rotation Toggle
        layout.addWidget(QLabel("Disc Animation:"))
        self.rot_combo = QComboBox()
        self.rot_combo.addItems(["Rotating", "Stopped"])
        self.rot_combo.setCurrentText("Rotating" if parent.is_rotating_enabled else "Stopped")
        self.rot_combo.currentTextChanged.connect(parent.toggle_rotation)
        layout.addWidget(self.rot_combo)

        # Background Color Button
        self.bg_btn = QPushButton("Choose Background Color")
        self.bg_btn.clicked.connect(parent.choose_bg_color)
        layout.addWidget(self.bg_btn)

        # Volume Control Slider
        layout.addWidget(QLabel("Volume:"))
        self.vol_slider = QSlider(Qt.Horizontal)
        self.vol_slider.setRange(0, 100)
        self.vol_slider.setValue(parent.get_spotify_volume())
        self.vol_slider.valueChanged.connect(parent.set_spotify_volume)
        layout.addWidget(self.vol_slider)


class BetterMusic(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Better Music")
        self.resize(450, 560)

        # Defaults
        self.theme_mode = "Dark"
        self.bg_color = QColor("#121212")
        self.is_rotating_enabled = True
        self.rotation_angle = 0
        self.album_art = None
        self.current_art_url = ""
        self.track_title = "WELCOME"

        # Track Position & Length (in seconds)
        self.position_sec = 0
        self.length_sec = 0

        # Mouse / Drag tracking
        self.last_angle = 0
        self.is_dragging_disc = False
        self.is_dragging_progress = False

        # Timer for disc rotation (~30 FPS, lightweight)
        self.timer = QTimer(self)
        self.timer.setInterval(33)
        self.timer.timeout.connect(self.rotate_disc)
        self.timer.start()

        # Timer to poll Spotify MPRIS DBus state (position, artwork, title)
        self.dbus_timer = QTimer(self)
        self.dbus_timer.setInterval(500)  # Polling twice per sec for smooth time updates
        self.dbus_timer.timeout.connect(self.update_spotify_info)
        self.dbus_timer.start()

        self.init_ui()
        self.update_spotify_info()

    def init_ui(self):
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(10, 10, 10, 10)

        # Top Bar
        top_bar = QHBoxLayout()
        self.settings_btn = QPushButton("⚙ Settings")
        self.settings_btn.setFixedWidth(90)
        self.settings_btn.setStyleSheet("color: white; background-color: #333;")
        self.settings_btn.clicked.connect(self.open_settings)
        top_bar.addWidget(self.settings_btn, alignment=Qt.AlignRight)
        
        self.layout.addLayout(top_bar)
        self.layout.addStretch()

    # --- DBus / Spotify Integration ---
    def get_spotify_player(self):
        try:
            bus = dbus.SessionBus()
            spotify_bus = bus.get_object('org.mpris.MediaPlayer2.spotify', '/org/mpris/MediaPlayer2')
            return dbus.Interface(spotify_bus, 'org.mpris.MediaPlayer2.Player'), dbus.Interface(spotify_bus, 'org.freedesktop.DBus.Properties')
        except Exception:
            return None, None

    def update_spotify_info(self):
        player, props = self.get_spotify_player()
        if not props:
            if self.track_title != "WELCOME":
                self.track_title = "WELCOME"
                self.album_art = None
                self.position_sec = 0
                self.length_sec = 0
                self.update()
            return

        try:
            metadata = props.Get('org.mpris.MediaPlayer2.Player', 'Metadata')
            art_url = str(metadata.get('mpris:artUrl', ''))
            title = str(metadata.get('xesam:title', 'WELCOME'))
            length_us = int(metadata.get('mpris:length', 0))

            # Fetch Position (in microseconds)
            try:
                pos_us = int(props.Get('org.mpris.MediaPlayer2.Player', 'Position'))
            except Exception:
                pos_us = 0

            self.track_title = title
            self.length_sec = length_us / 1_000_000.0
            
            if not self.is_dragging_progress:
                self.position_sec = pos_us / 1_000_000.0

            if art_url and art_url != self.current_art_url:
                self.current_art_url = art_url
                self.load_album_art(art_url)

            self.update()
        except Exception:
            pass

    def load_album_art(self, url):
        try:
            # Upgrade Spotify URL from low-res thumbnail to high-res image
            if "i.scdn.co/image/" in url or "open.spotify.com/image/" in url:
                url = url.replace("ab67616d0000b273", "ab67616d00001e02")

            if url.startswith('http'):
                data = requests.get(url, timeout=3).content
                pixmap = QPixmap()
                pixmap.loadFromData(data)
                
                if not pixmap.isNull():
                    self.album_art = pixmap
        except Exception:
            self.album_art = None

    def set_spotify_volume(self, val):
        player, props = self.get_spotify_player()
        if props:
            try:
                props.Set('org.mpris.MediaPlayer2.Player', 'Volume', float(val / 100.0))
            except Exception:
                pass

    def get_spotify_volume(self):
        player, props = self.get_spotify_player()
        if props:
            try:
                return int(props.Get('org.mpris.MediaPlayer2.Player', 'Volume') * 100)
            except Exception:
                return 50
        return 50

    def set_spotify_position(self, target_sec):
        player, props = self.get_spotify_player()
        if player and props:
            try:
                metadata = props.Get('org.mpris.MediaPlayer2.Player', 'Metadata')
                track_id = metadata.get('mpris:trackid', '')
                if track_id:
                    player.SetPosition(track_id, int(target_sec * 1_000_000))
            except Exception:
                pass

    def skip_spotify(self, seconds):
        player, props = self.get_spotify_player()
        if player:
            try:
                player.Seek(int(seconds * 1_000_000))
            except Exception:
                pass

    def toggle_play_pause(self):
        player, props = self.get_spotify_player()
        if player:
            try:
                player.PlayPause()
            except Exception:
                pass

    def format_time(self, seconds):
        m, s = divmod(int(seconds), 60)
        return f"{m}:{s:02d}"

    # --- Geometry Helpers ---
    def get_progress_bar_rect(self):
        w, h = self.width(), self.height()
        bar_width = w * 0.8
        bar_height = 8
        x = (w - bar_width) / 2
        y = h - 45
        return QRectF(x, y, bar_width, bar_height)

    # --- UI & High-Quality Custom Drawing ---
    def rotate_disc(self):
        if self.is_rotating_enabled and not self.is_dragging_disc:
            self.rotation_angle = (self.rotation_angle + 1) % 360
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)

        # Background Fill
        painter.fillRect(self.rect(), self.bg_color)

        w, h = self.width(), self.height()
        disc_size = min(w, h - 140) * 0.85
        center_x, center_y = w / 2, (h - 90) / 2

        # 1. Draw Disc Base
        painter.save()
        painter.translate(center_x, center_y)
        painter.rotate(self.rotation_angle)

        rect = QRectF(-disc_size / 2, -disc_size / 2, disc_size, disc_size)

        # Outer Vinyl Edge
        painter.setBrush(QBrush(QColor("#111111")))
        painter.setPen(QPen(QColor("#333333"), 2))
        painter.drawEllipse(rect)

        # Fine Grooves
        painter.setPen(QPen(QColor("#222222"), 1))
        for r in range(int(disc_size / 2 - 10), int(disc_size / 4), -8):
            painter.drawEllipse(QRectF(-r, -r, r * 2, r * 2))

        # 2. Cover Art Center Label
        label_size = disc_size * 0.58
        label_rect = QRectF(-label_size / 2, -label_size / 2, label_size, label_size)

        path = QPainterPath()
        path.addEllipse(label_rect)
        painter.setClipPath(path)

        if self.album_art and not self.album_art.isNull():
            scaled_art = self.album_art.scaled(
                label_rect.size().toSize(),
                Qt.KeepAspectRatioByExpanding,
                Qt.SmoothTransformation
            )
            painter.drawPixmap(label_rect.toRect(), scaled_art)
        else:
            painter.fillRect(label_rect, QColor("#333333"))

        # Center CD Hole
        hole_size = disc_size * 0.12
        hole_rect = QRectF(-hole_size / 2, -hole_size / 2, hole_size, hole_size)
        painter.setClipping(False)
        painter.setBrush(QBrush(self.bg_color))
        painter.setPen(QPen(QColor("#555555"), 2))
        painter.drawEllipse(hole_rect)

        painter.restore()

        # 3. Track Title Text
        text_color = QColor("#FFFFFF") if self.theme_mode == "Dark" else QColor("#000000")
        painter.setPen(text_color)
        font = painter.font()
        font.setPointSize(11)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(QRectF(10, h - 100, w - 20, 25), Qt.AlignCenter, self.track_title)

        # 4. Progress Bar & Track Timers
        bar_rect = self.get_progress_bar_rect()
        
        # Background Track (Empty Bar)
        track_color = QColor("#444444") if self.theme_mode == "Dark" else QColor("#CCCCCC")
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(track_color))
        painter.drawRoundedRect(bar_rect, 4, 4)

        # Filled Track (Progress)
        progress_pct = (self.position_sec / self.length_sec) if self.length_sec > 0 else 0
        progress_pct = max(0.0, min(1.0, progress_pct))
        
        filled_width = bar_rect.width() * progress_pct
        filled_rect = QRectF(bar_rect.x(), bar_rect.y(), filled_width, bar_rect.height())
        
        accent_color = QColor("#1DB954")  # Spotify Green Accent
        painter.setBrush(QBrush(accent_color))
        painter.drawRoundedRect(filled_rect, 4, 4)

        # Handle Knob at current position
        knob_x = bar_rect.x() + filled_width
        knob_y = bar_rect.y() + bar_rect.height() / 2
        painter.setBrush(QBrush(QColor("#FFFFFF")))
        painter.drawEllipse(QPointF(knob_x, knob_y), 6, 6)

        # Current Time / Remaining Time Labels
        font.setPointSize(9)
        font.setBold(False)
        painter.setFont(font)
        painter.setPen(text_color)

        curr_str = self.format_time(self.position_sec)
        rem_str = f"-{self.format_time(max(0, self.length_sec - self.position_sec))}" if self.length_sec > 0 else "0:00"

        painter.drawText(QRectF(bar_rect.x(), bar_rect.y() + 12, 60, 20), Qt.AlignLeft, curr_str)
        painter.drawText(QRectF(bar_rect.right() - 60, bar_rect.y() + 12, 60, 20), Qt.AlignRight, rem_str)

    # --- Mouse Controls ---
    def get_angle(self, pos):
        w, h = self.width(), self.height()
        center_x, center_y = w / 2, (h - 90) / 2
        dx = pos.x() - center_x
        dy = pos.y() - center_y
        return math.degrees(math.atan2(dy, dx))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            pos = event.position()
            bar_rect = self.get_progress_bar_rect()
            # Expand hit box slightly for easier clicking
            hit_box = bar_rect.adjusted(-5, -10, 5, 10)

            if hit_box.contains(pos):
                self.is_dragging_progress = True
                self.update_progress_from_mouse(pos.x())
            else:
                self.is_dragging_disc = True
                self.last_angle = self.get_angle(pos)

    def mouseMoveEvent(self, event):
        pos = event.position()
        if self.is_dragging_progress:
            self.update_progress_from_mouse(pos.x())
        elif self.is_dragging_disc:
            current_angle = self.get_angle(pos)
            delta = current_angle - self.last_angle

            if delta > 180: delta -= 360
            elif delta < -180: delta += 360

            self.rotation_angle = (self.rotation_angle + delta) % 360

            if delta > 30:
                self.skip_spotify(10)
                self.last_angle = current_angle
            elif delta < -30:
                self.skip_spotify(-10)
                self.last_angle = current_angle

            self.update()

    def mouseReleaseEvent(self, event):
        if self.is_dragging_progress:
            self.set_spotify_position(self.position_sec)
            self.is_dragging_progress = False
        self.is_dragging_disc = False

    def mouseDoubleClickEvent(self, event):
        self.toggle_play_pause()

    def update_progress_from_mouse(self, mouse_x):
        bar_rect = self.get_progress_bar_rect()
        rel_x = mouse_x - bar_rect.x()
        pct = rel_x / bar_rect.width()
        pct = max(0.0, min(1.0, pct))
        self.position_sec = pct * self.length_sec
        self.update()

    # --- Settings Handlers ---
    def open_settings(self):
        dlg = SettingsDialog(self)
        dlg.exec()

    def set_theme(self, mode):
        self.theme_mode = mode
        if mode == "Dark":
            self.bg_color = QColor("#121212")
            self.settings_btn.setStyleSheet("color: white; background-color: #333;")
        else:
            self.bg_color = QColor("#F0F0F0")
            self.settings_btn.setStyleSheet("color: black; background-color: #DDD;")
        self.update()

    def toggle_rotation(self, status):
        self.is_rotating_enabled = (status == "Rotating")

    def choose_bg_color(self):
        color = QColorDialog.getColor(self.bg_color, self)
        if color.isValid():
            self.bg_color = color
            self.update()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = BetterMusic()
    window.show()
    sys.exit(app.exec())
