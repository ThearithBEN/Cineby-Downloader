#!/usr/bin/env python3
"""
Cineby Desktop Downloader (PyQt6)
Modern GUI application for downloading movies & TV series from Cineby.
"""

import sys
import os
import re
import html
import json
import subprocess
import urllib.request
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QComboBox, QFileDialog,
    QProgressBar, QTextEdit, QSpinBox, QGroupBox, QMessageBox, QFrame
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QSettings
from PyQt6.QtGui import QFont, QIcon, QPixmap

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36',
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
}

def sanitize_filename(name: str) -> str:
    return re.sub(r'[\\/*?:"<>|]', "", name).strip()

def fetch_page(url: str) -> str:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.read().decode('utf-8', errors='ignore')

def extract_media_details(page_url: str):
    html_content = fetch_page(page_url)
    ctx_match = re.search(r'data-player-context=[\'"]([^\'"]+)[\'"]', html_content)
    if not ctx_match:
        raise ValueError("Could not find player metadata on Cineby page.")
    
    context = json.loads(html.unescape(ctx_match.group(1)))
    media_id = context.get('id')
    media_type = context.get('type', 'movie')
    season = context.get('season', 1)
    episode = context.get('episode', 1)

    title = f"{media_type.capitalize()}_{media_id}"
    ld_match = re.search(r'<script type=["\']application/ld\+json["\']>([\s\S]*?)</script>', html_content)
    if ld_match:
        try:
            ld_json = json.loads(ld_match.group(1))
            raw_name = ld_json.get('name')
            date_pub = ld_json.get('datePublished', '')
            year = date_pub[:4] if len(date_pub) >= 4 else ''
            if raw_name:
                title = f"{raw_name} ({year})" if year else raw_name
        except Exception:
            pass

    return {
        'id': media_id,
        'type': media_type,
        'season': season,
        'episode': episode,
        'title': sanitize_filename(title)
    }

def resolve_stream_url(media_type: str, media_id: int, season: int = 1, episode: int = 1):
    params = f"type={media_type}&id={media_id}"
    if media_type == 'tv':
        params += f"&season={season}&episode={episode}"
    
    servers = ["orion", "callisto", "fastva", "vega", "quantum", "tampa"]
    for srv in servers:
        resolve_url = f"https://vidbolt.xyz/api/resolve?{params}&prefer={srv}"
        req = urllib.request.Request(
            resolve_url,
            headers={
                'User-Agent': HEADERS['User-Agent'],
                'Referer': f"https://vidbolt.xyz/{media_type}/{media_id}"
            }
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode('utf-8'))
                stream = data.get('stream')
                if stream and stream.get('sources'):
                    return stream['sources'][0]['url'], "https://vidbolt.xyz/"
        except Exception:
            continue
    raise RuntimeError(f"Unable to find working stream cluster for {media_type} ID: {media_id}")


class DownloadWorker(QThread):
    progress_signal = pyqtSignal(int, str, str, str, str)  # (pct, speed, eta, total_size, frags)
    log_signal = pyqtSignal(str)
    finished_signal = pyqtSignal(bool, str)

    def __init__(self, m3u8_url, referer, output_file, quality):
        super().__init__()
        self.m3u8_url = m3u8_url
        self.referer = referer
        self.output_file = output_file
        self.quality = quality
        self.process = None
        self._is_cancelled = False

    def run(self):
        cmd = [
            "yt-dlp",
            "--newline",
            "--referer", self.referer,
            "--user-agent", HEADERS['User-Agent'],
            self.m3u8_url,
            "-o", self.output_file,
            "--no-part",
            "--concurrent-fragments", "5"
        ]

        if self.quality == "best":
            cmd.extend(["-f", "bestvideo+bestaudio/best"])
        else:
            cmd.extend(["-f", f"bv*[height<={self.quality}]+ba/b[height<={self.quality}]/best"])

        self.log_signal.emit(f"[*] Starting download with yt-dlp...")
        try:
            startupinfo = None
            if os.name == 'nt':
                startupinfo = subprocess.STARTUPINFO()
                startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                startupinfo.wShowWindow = subprocess.SW_HIDE

            self.process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding='utf-8',
                errors='replace',
                startupinfo=startupinfo
            )

            for line in self.process.stdout:
                line_str = line.strip()
                if not line_str:
                    continue
                
                # Check for progress line e.g.:
                # [download]  32.9% of ~   2.26GiB at    2.25MiB/s ETA 13:38 (frag 476/1449)
                if line_str.startswith("[download]"):
                    prog_match = re.search(r'\[download\]\s+([\d\.]+)%', line_str)
                    if prog_match:
                        try:
                            pct = int(float(prog_match.group(1)))
                            # Extract size
                            size_match = re.search(r'of\s+~?\s*([\d\.]+\s*[KMGT]?i?B)', line_str, re.IGNORECASE)
                            total_size = size_match.group(1) if size_match else "--"
                            # Extract speed
                            speed_match = re.search(r'at\s+([\d\.]+\s*[KMGT]?i?B/s)', line_str, re.IGNORECASE)
                            speed = speed_match.group(1) if speed_match else "--"
                            # Extract ETA
                            eta_match = re.search(r'ETA\s+([\d:]+)', line_str)
                            eta = eta_match.group(1) if eta_match else "--"
                            # Extract fragment count
                            frag_match = re.search(r'\((frag\s+[\d/]+)\)', line_str)
                            frags = frag_match.group(1) if frag_match else ""

                            self.progress_signal.emit(pct, speed, eta, total_size, frags)
                        except Exception:
                            pass
                        continue
                    elif "100%" in line_str or "Destination:" in line_str:
                        self.log_signal.emit(line_str)
                        continue
                
                # Emit meaningful non-spam status lines
                self.log_signal.emit(line_str)

            self.process.wait()
            if self._is_cancelled:
                self.finished_signal.emit(False, "Download was cancelled.")
            elif self.process.returncode == 0:
                self.progress_signal.emit(100, "--", "00:00", "", "")
                self.finished_signal.emit(True, f"Successfully saved to:\n{self.output_file}")
            else:
                self.finished_signal.emit(False, f"yt-dlp exited with error code {self.process.returncode}")

        except FileNotFoundError:
            # Fallback to ffmpeg
            self.log_signal.emit("[!] yt-dlp not found, running ffmpeg copy...")
            ffmpeg_cmd = [
                "ffmpeg",
                "-headers", f"Referer: {self.referer}\r\nUser-Agent: {HEADERS['User-Agent']}\r\n",
                "-i", self.m3u8_url,
                "-c", "copy",
                self.output_file,
                "-y"
            ]
            self.process = subprocess.Popen(
                ffmpeg_cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding='utf-8',
                errors='replace',
                startupinfo=startupinfo
            )
            for line in self.process.stdout:
                if line.strip():
                    self.log_signal.emit(line.strip())
            self.process.wait()
            if self.process.returncode == 0:
                self.progress_signal.emit(100, "Download completed!")
                self.finished_signal.emit(True, f"Successfully saved to:\n{self.output_file}")
            else:
                self.finished_signal.emit(False, "FFmpeg failed to download.")
        except Exception as e:
            self.finished_signal.emit(False, str(e))

    def cancel(self):
        self._is_cancelled = True
        if self.process:
            try:
                self.process.terminate()
            except Exception:
                pass


class InfoWorker(QThread):
    info_ready = pyqtSignal(dict)
    info_error = pyqtSignal(str)

    def __init__(self, url):
        super().__init__()
        self.url = url

    def run(self):
        try:
            info = extract_media_details(self.url)
            self.info_ready.emit(info)
        except Exception as e:
            self.info_error.emit(str(e))


class CinebyApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Cineby Downloader Pro")
        self.resize(800, 740)
        self.setMinimumSize(720, 640)
        self.media_info = None
        self.download_worker = None
        self.settings = QSettings("CinebyDownloader", "Preferences")

        # Set Application Icon
        icon_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon.ico")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))

        self.apply_dark_theme()
        self.init_ui()

    def apply_dark_theme(self):
        self.setStyleSheet("""
            QMainWindow {
                background-color: #0f111a;
            }
            QWidget {
                color: #e2e8f0;
                font-family: 'Segoe UI', Arial, sans-serif;
                font-size: 14px;
            }
            QGroupBox {
                border: 1px solid #23293e;
                border-radius: 8px;
                margin-top: 26px;
                padding-top: 14px;
                font-size: 14px;
                font-weight: bold;
                color: #94a3b8;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                subcontrol-position: top left;
                left: 14px;
                top: 4px;
                padding: 0 6px;
                background-color: #0f111a;
            }
            QLineEdit, QSpinBox, QComboBox {
                background-color: #191c2b;
                border: 1px solid #2d3748;
                border-radius: 6px;
                padding: 6px 12px;
                min-height: 40px;
                max-height: 40px;
                font-size: 14px;
                color: #f8fafc;
            }
            QLineEdit:focus, QSpinBox:focus, QComboBox:focus {
                border: 1px solid #7c3aed;
            }
            QComboBox {
                padding-right: 30px;
            }
            QComboBox::drop-down {
                subcontrol-origin: padding;
                subcontrol-position: top right;
                width: 30px;
                border-left: 1px solid #2d3748;
            }
            QComboBox QAbstractItemView {
                background-color: #191c2b;
                color: #f8fafc;
                selection-background-color: #7c3aed;
                padding: 8px;
            }
            QPushButton {
                background-color: #7c3aed;
                color: #ffffff;
                border: none;
                border-radius: 6px;
                padding: 4px 18px;
                min-height: 38px;
                font-size: 14px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #6d28d9;
            }
            QPushButton:pressed {
                background-color: #5b21b6;
            }
            QPushButton:disabled {
                background-color: #334155;
                color: #64748b;
            }
            QPushButton#secondaryBtn {
                background-color: #272e42;
                color: #cbd5e1;
            }
            QPushButton#secondaryBtn:hover {
                background-color: #333c56;
            }
            QPushButton#cancelBtn {
                background-color: #ef4444;
            }
            QPushButton#cancelBtn:hover {
                background-color: #dc2626;
            }
            QProgressBar {
                background-color: #1a202c;
                border-radius: 6px;
                text-align: center;
                color: #f8fafc;
                font-size: 14px;
                font-weight: bold;
                height: 28px;
            }
            QProgressBar::chunk {
                background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #7c3aed, stop:1 #a855f7);
                border-radius: 6px;
            }
            QFrame#metricsPanel {
                background-color: #141724;
                border: 1px solid #23293e;
                border-radius: 8px;
                padding: 12px 16px;
            }
            QLabel.statTitle {
                color: #64748b;
                font-size: 11px;
                font-weight: 600;
                text-transform: uppercase;
            }
            QLabel.statValue {
                color: #38bdf8;
                font-size: 15px;
                font-weight: bold;
            }
            QTextEdit {
                background-color: #0b0d13;
                border: 1px solid #1f2538;
                border-radius: 6px;
                font-family: 'Consolas', 'Courier New', monospace;
                font-size: 12px;
                color: #94a3b8;
                padding: 8px;
            }
        """)

    def init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        # Header with Logo
        title_box = QHBoxLayout()
        
        logo_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logo.png")
        if os.path.exists(logo_path):
            logo_label = QLabel()
            pixmap = QPixmap(logo_path).scaled(42, 42, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            logo_label.setPixmap(pixmap)
            title_box.addWidget(logo_label)
            title_box.addSpacing(10)

        header = QLabel("Cineby Downloader")
        header.setFont(QFont("Segoe UI", 18, QFont.Weight.Bold))
        header.setStyleSheet("color: #f8fafc;")
        subtitle = QLabel("High-speed video downloader for movies & series")
        subtitle.setStyleSheet("color: #64748b; font-size: 12px; margin-top: 2px;")
        
        header_col = QVBoxLayout()
        header_col.addWidget(header)
        header_col.addWidget(subtitle)
        title_box.addLayout(header_col)
        title_box.addStretch()
        layout.addLayout(title_box)

        # URL Input Group
        url_group = QGroupBox("Target Cineby URL")
        url_layout = QHBoxLayout(url_group)
        url_layout.setContentsMargins(16, 24, 16, 16)
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("Paste Cineby URL here (e.g. https://cineby.rocks/watch/movie/...)")
        
        self.fetch_btn = QPushButton("Inspect URL")
        self.fetch_btn.setObjectName("secondaryBtn")
        self.fetch_btn.clicked.connect(self.start_fetch_info)

        url_layout.addWidget(self.url_input, stretch=1)
        url_layout.addWidget(self.fetch_btn)
        layout.addWidget(url_group)

        # Media Details Group
        self.details_group = QGroupBox("Media Details")
        details_layout = QVBoxLayout(self.details_group)
        details_layout.setContentsMargins(16, 24, 16, 16)
        
        self.info_label = QLabel("Click 'Inspect URL' or enter a link to fetch title & format")
        self.info_label.setStyleSheet("color: #38bdf8; font-weight: 500;")
        details_layout.addWidget(self.info_label)

        # TV Controls row (hidden if movie)
        self.tv_row = QWidget()
        tv_layout = QHBoxLayout(self.tv_row)
        tv_layout.setContentsMargins(0, 4, 0, 0)
        tv_layout.addWidget(QLabel("Season:"))
        self.season_spin = QSpinBox()
        self.season_spin.setRange(1, 99)
        self.season_spin.setValue(1)
        tv_layout.addWidget(self.season_spin)

        tv_layout.addWidget(QLabel("Episode:"))
        self.episode_spin = QSpinBox()
        self.episode_spin.setRange(1, 999)
        self.episode_spin.setValue(1)
        tv_layout.addWidget(self.episode_spin)
        tv_layout.addStretch()
        self.tv_row.setVisible(False)
        details_layout.addWidget(self.tv_row)

        layout.addWidget(self.details_group)

        # Options Group (Quality & Destination)
        opt_group = QGroupBox("Download Settings")
        opt_group.setMinimumHeight(135)
        opt_layout = QVBoxLayout(opt_group)
        opt_layout.setContentsMargins(16, 24, 16, 16)
        opt_layout.setSpacing(14)

        # Save destination row
        dest_row = QHBoxLayout()
        save_label = QLabel("Save Folder:")
        save_label.setFixedWidth(95)
        dest_row.addWidget(save_label)
        default_dir = self.settings.value("save_folder", os.path.join(os.path.expanduser("~"), "Downloads"))
        self.dest_input = QLineEdit(str(default_dir))
        self.dest_input.textChanged.connect(lambda txt: self.settings.setValue("save_folder", txt.strip()))
        self.browse_btn = QPushButton("Browse...")
        self.browse_btn.setObjectName("secondaryBtn")
        self.browse_btn.setFixedWidth(110)
        self.browse_btn.clicked.connect(self.browse_folder)
        dest_row.addWidget(self.dest_input, stretch=1)
        dest_row.addWidget(self.browse_btn)
        opt_layout.addLayout(dest_row)

        # Quality row
        qual_row = QHBoxLayout()
        qual_label = QLabel("Quality:")
        qual_label.setFixedWidth(95)
        qual_row.addWidget(qual_label)
        self.quality_combo = QComboBox()
        self.quality_combo.addItems(["best (Highest Available)", "1080", "720", "480"])
        saved_quality = self.settings.value("quality", "best (Highest Available)")
        idx = self.quality_combo.findText(str(saved_quality))
        if idx != -1:
            self.quality_combo.setCurrentIndex(idx)
        self.quality_combo.currentTextChanged.connect(lambda txt: self.settings.setValue("quality", txt))
        qual_row.addWidget(self.quality_combo, stretch=1)
        qual_row.addStretch()
        opt_layout.addLayout(qual_row)

        layout.addWidget(opt_group)

        # Progress bar
        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("%p%")
        layout.addWidget(self.progress_bar)

        # Real-time Metrics Card (Speed, Size, ETA, Frags)
        self.metrics_card = QFrame()
        self.metrics_card.setObjectName("metricsPanel")
        m_layout = QHBoxLayout(self.metrics_card)
        m_layout.setContentsMargins(15, 8, 15, 8)

        # Speed
        v1 = QVBoxLayout()
        l1 = QLabel("DOWNLOAD SPEED")
        l1.setProperty("class", "statTitle")
        self.speed_val = QLabel("--")
        self.speed_val.setProperty("class", "statValue")
        v1.addWidget(l1)
        v1.addWidget(self.speed_val)
        m_layout.addLayout(v1)

        # Total Size
        v2 = QVBoxLayout()
        l2 = QLabel("TOTAL SIZE")
        l2.setProperty("class", "statTitle")
        self.size_val = QLabel("--")
        self.size_val.setProperty("class", "statValue")
        v2.addWidget(l2)
        v2.addWidget(self.size_val)
        m_layout.addLayout(v2)

        # ETA
        v3 = QVBoxLayout()
        l3 = QLabel("ESTIMATED TIME")
        l3.setProperty("class", "statTitle")
        self.eta_val = QLabel("--")
        self.eta_val.setProperty("class", "statValue")
        v3.addWidget(l3)
        v3.addWidget(self.eta_val)
        m_layout.addLayout(v3)

        # Fragments
        v4 = QVBoxLayout()
        l4 = QLabel("FRAGMENTS")
        l4.setProperty("class", "statTitle")
        self.frag_val = QLabel("--")
        self.frag_val.setProperty("class", "statValue")
        v4.addWidget(l4)
        v4.addWidget(self.frag_val)
        m_layout.addLayout(v4)

        layout.addWidget(self.metrics_card)

        # Action Buttons
        btn_box = QHBoxLayout()
        self.start_btn = QPushButton("Start Download")
        self.start_btn.setMinimumHeight(42)
        self.start_btn.clicked.connect(self.start_download)

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("cancelBtn")
        self.cancel_btn.setMinimumHeight(42)
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self.cancel_download)

        btn_box.addWidget(self.start_btn, stretch=2)
        btn_box.addWidget(self.cancel_btn, stretch=1)
        layout.addLayout(btn_box)

        # Log Header with Clear Button
        log_header = QHBoxLayout()
        log_label = QLabel("Download Activity Log:")
        log_label.setStyleSheet("color: #64748b; font-size: 11px; font-weight: bold;")
        self.clear_log_btn = QPushButton("Clear Log")
        self.clear_log_btn.setObjectName("secondaryBtn")
        self.clear_log_btn.setFixedHeight(22)
        self.clear_log_btn.setStyleSheet("padding: 2px 10px; font-size: 11px;")
        self.clear_log_btn.clicked.connect(lambda: self.log_text.clear())
        
        log_header.addWidget(log_label)
        log_header.addStretch()
        log_header.addWidget(self.clear_log_btn)
        layout.addLayout(log_header)

        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setMinimumHeight(130)
        layout.addWidget(self.log_text)

    def browse_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Download Directory", self.dest_input.text())
        if folder:
            self.dest_input.setText(folder)
            self.settings.setValue("save_folder", folder)

    def log(self, text: str):
        self.log_text.append(text)
        sb = self.log_text.verticalScrollBar()
        sb.setValue(sb.maximum())

    def start_fetch_info(self):
        url = self.url_input.text().strip()
        if not url:
            QMessageBox.warning(self, "Error", "Please enter a valid Cineby URL.")
            return

        self.fetch_btn.setEnabled(False)
        self.info_label.setText("Fetching metadata from Cineby...")
        self.log(f"[*] Inspecting page: {url}")

        self.info_worker = InfoWorker(url)
        self.info_worker.info_ready.connect(self.on_info_ready)
        self.info_worker.info_error.connect(self.on_info_error)
        self.info_worker.start()

    def on_info_ready(self, info: dict):
        self.fetch_btn.setEnabled(True)
        self.media_info = info
        self.info_label.setText(f"🎬 {info['title']}  •  [{info['type'].upper()}]")
        
        if info['type'] == 'tv':
            self.tv_row.setVisible(True)
            self.season_spin.setValue(info.get('season', 1))
            self.episode_spin.setValue(info.get('episode', 1))
        else:
            self.tv_row.setVisible(False)

        self.log(f"[+] Found: {info['title']} (Type: {info['type']})")

    def on_info_error(self, err_msg: str):
        self.fetch_btn.setEnabled(True)
        self.info_label.setText(f"⚠️ Error: {err_msg}")
        self.log(f"[-] Metadata error: {err_msg}")

    def start_download(self):
        url = self.url_input.text().strip()
        if not url:
            QMessageBox.warning(self, "Missing URL", "Please enter a Cineby URL.")
            return

        dest_dir = self.dest_input.text().strip()
        if not os.path.exists(dest_dir):
            try:
                os.makedirs(dest_dir, exist_ok=True)
            except Exception as e:
                QMessageBox.critical(self, "Directory Error", f"Cannot create folder: {e}")
                return

        self.start_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.progress_bar.setValue(0)
        self.log("\n================ Starting Process ================")

        # If not fetched yet, fetch first then resolve
        try:
            if not self.media_info:
                self.log("[*] Fetching media info...")
                self.media_info = extract_media_details(url)
                self.info_label.setText(f"🎬 {self.media_info['title']}  •  [{self.media_info['type'].upper()}]")
                if self.media_info['type'] == 'tv':
                    self.tv_row.setVisible(True)

            media_type = self.media_info['type']
            media_id = self.media_info['id']
            season = self.season_spin.value() if media_type == 'tv' else 1
            episode = self.episode_spin.value() if media_type == 'tv' else 1

            self.log(f"[*] Resolving streaming cluster for {self.media_info['title']}...")
            stream_url, referer = resolve_stream_url(media_type, media_id, season, episode)
            self.log(f"[+] Direct HLS Stream obtained: {stream_url[:60]}...")

            # Output filename
            if media_type == 'tv':
                filename = f"{self.media_info['title']} - S{season:02d}E{episode:02d}.mp4"
            else:
                filename = f"{self.media_info['title']}.mp4"
            output_filepath = os.path.join(dest_dir, filename)

            quality_val = self.quality_combo.currentText().split()[0]
            self.download_worker = DownloadWorker(stream_url, referer, output_filepath, quality_val)
            self.download_worker.progress_signal.connect(self.on_download_progress)
            self.download_worker.log_signal.connect(self.log)
            self.download_worker.finished_signal.connect(self.on_download_finished)
            self.download_worker.start()

        except Exception as e:
            self.log(f"[-] Error: {e}")
            QMessageBox.critical(self, "Error", str(e))
            self.start_btn.setEnabled(True)
            self.cancel_btn.setEnabled(False)

    def on_download_progress(self, pct: int, speed: str, eta: str, total_size: str, frags: str):
        self.progress_bar.setValue(pct)
        if speed and speed != "--":
            self.speed_val.setText(speed)
        if eta and eta != "--":
            self.eta_val.setText(eta)
        if total_size and total_size != "--":
            self.size_val.setText(total_size)
        if frags:
            self.frag_val.setText(frags.replace("frag ", ""))

    def reset_for_new_download(self):
        """Resets the UI widgets so user can download another video immediately."""
        self.url_input.clear()
        self.media_info = None
        self.info_label.setText("Click 'Inspect URL' or enter a link to fetch title & format")
        self.tv_row.setVisible(False)
        self.season_spin.setValue(1)
        self.episode_spin.setValue(1)
        self.progress_bar.setValue(0)
        self.speed_val.setText("--")
        self.size_val.setText("--")
        self.eta_val.setText("--")
        self.frag_val.setText("--")
        self.start_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)

    def on_download_finished(self, success: bool, message: str):
        if success:
            self.speed_val.setText("Done")
            self.eta_val.setText("00:00")
            QMessageBox.information(self, "Finished", message)
            self.reset_for_new_download()
            self.log("\n[✓] Ready for next download. Paste a new URL above.")
        else:
            self.start_btn.setEnabled(True)
            self.cancel_btn.setEnabled(False)
            QMessageBox.warning(self, "Download Notice", message)

    def cancel_download(self):
        if self.download_worker and self.download_worker.isRunning():
            self.log("[!] Cancelling download process...")
            self.download_worker.cancel()
            self.cancel_btn.setEnabled(False)
            self.start_btn.setEnabled(True)
            self.speed_val.setText("Stopped")
            self.eta_val.setText("--")
            self.progress_bar.setValue(0)


def main():
    app = QApplication(sys.argv)
    window = CinebyApp()
    window.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
