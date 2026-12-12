import os
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QTextEdit, QPushButton, QCheckBox, QLabel
)
from PyQt6.QtGui import QTextCursor, QColor
from PyQt6.QtCore import Qt, pyqtSignal

class LogViewer(QDialog):
    stop_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Nhật ký tiến trình")
        self.resize(550, 680)
        self.setWindowFlags(
            self.windowFlags()
            | Qt.WindowType.WindowMaximizeButtonHint
            | Qt.WindowType.WindowMinimizeButtonHint
        )

        self.setStyleSheet("QDialog { background-color: #0F172A; }")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        header_lbl = QLabel("📜  NHẬT KÝ XỬ LÝ HỆ THỐNG (REAL-TIME LOG)")
        header_lbl.setStyleSheet("color: #E2E8F0; font-size: 13px; font-weight: 700; padding: 2px 4px;")
        layout.addWidget(header_lbl)

        # Log text area (Sleek dark terminal)
        self.text_area = QTextEdit()
        self.text_area.setReadOnly(True)
        self.text_area.setStyleSheet("""
            QTextEdit {
                background-color: #020617;
                color: #E2E8F0;
                font-family: 'Consolas', 'Courier New', monospace;
                font-size: 12.5px;
                border: 1px solid #1E293B;
                border-radius: 8px;
                padding: 8px;
            }
        """)
        layout.addWidget(self.text_area)

        # Bottom controls
        bottom_layout = QHBoxLayout()

        self.btn_stop = QPushButton("⏹ Dừng tiến trình")
        self.btn_stop.setStyleSheet("""
            QPushButton {
                background-color: #DC2626;
                color: #FFFFFF;
                border: 1px solid #B91C1C;
                padding: 7px 18px;
                font-weight: 700;
                border-radius: 6px;
            }
            QPushButton:hover {
                background-color: #B91C1C;
            }
            QPushButton:disabled {
                background-color: #334155;
                color: #94A3B8;
                border: 1px solid #1E293B;
            }
        """)
        self.btn_stop.clicked.connect(self._on_stop)
        bottom_layout.addWidget(self.btn_stop)

        bottom_layout.addStretch()

        self.chk_auto_scroll = QCheckBox("Tự động cuộn")
        self.chk_auto_scroll.setChecked(True)
        self.chk_auto_scroll.setStyleSheet("QCheckBox { color: #E2E8F0; font-weight: 600; }")
        bottom_layout.addWidget(self.chk_auto_scroll)

        self.chk_auto_close = QCheckBox("Tự đóng khi xong")
        self.chk_auto_close.setChecked(False)
        self.chk_auto_close.setStyleSheet("QCheckBox { color: #E2E8F0; font-weight: 600; }")
        bottom_layout.addWidget(self.chk_auto_close)

        self.btn_close = QPushButton("Đóng")
        self.btn_close.setStyleSheet("""
            QPushButton {
                background-color: #1E293B;
                color: #F8FAFC;
                border: 1px solid #334155;
                padding: 7px 18px;
                font-weight: 600;
                border-radius: 6px;
            }
            QPushButton:hover {
                background-color: #334155;
            }
        """)
        self.btn_close.clicked.connect(self.hide)
        bottom_layout.addWidget(self.btn_close)

        layout.addLayout(bottom_layout)

    def append_log(self, message: str, level: str = "info"):
        color_hex = "#38bdf8"  # Cyan default
        if level == "success":
            color_hex = "#22c55e"  # Bright green
        elif level == "warning":
            color_hex = "#f59e0b"  # Amber / orange
        elif level == "error":
            color_hex = "#ef4444"  # Red
        elif level == "white":
            color_hex = "#f3f4f6"

        html_msg = f'<span style="color: {color_hex};">{message}</span><br>'
        self.text_area.moveCursor(QTextCursor.MoveOperation.End)
        self.text_area.insertHtml(html_msg)

        if self.chk_auto_scroll.isChecked():
            self.text_area.moveCursor(QTextCursor.MoveOperation.End)

    def clear_logs(self):
        self.text_area.clear()

    def _on_stop(self):
        self.append_log("[NGƯỜI DÙNG BẤM DỪNG] Đang yêu cầu dừng tiến trình...", "warning")
        self.stop_requested.emit()
