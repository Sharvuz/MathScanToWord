import os
import tempfile
from PyQt6.QtGui import QPalette, QColor, QFont, QPixmap, QPainter, QPen
from PyQt6.QtCore import Qt, QPointF
from PyQt6.QtWidgets import QApplication


def _ensure_ui_icons():
    """Tạo bộ icon vector sắc nét (HiDPI) cho CheckBox và ComboBox, hoạt động 100% cả khi đóng gói .EXE."""
    tmp = tempfile.gettempdir()
    chk_path = os.path.join(tmp, "mathscantoword_chk_white_v1.png")
    chev_path = os.path.join(tmp, "mathscantoword_chev_slate_v1.png")
    try:
        if not os.path.exists(chk_path):
            pix = QPixmap(32, 32)
            pix.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pix)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            pen = QPen(QColor("#FFFFFF"), 3.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.drawLine(QPointF(7.0, 16.5), QPointF(13.2, 22.8))
            painter.drawLine(QPointF(13.2, 22.8), QPointF(25.0, 9.5))
            painter.end()
            pix.save(chk_path, "PNG")
        if not os.path.exists(chev_path):
            pix2 = QPixmap(24, 24)
            pix2.fill(Qt.GlobalColor.transparent)
            p2 = QPainter(pix2)
            p2.setRenderHint(QPainter.RenderHint.Antialiasing)
            pen2 = QPen(QColor("#475569"), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            p2.setPen(pen2)
            p2.drawLine(QPointF(6.5, 9.5), QPointF(12.0, 15.0))
            p2.drawLine(QPointF(12.0, 15.0), QPointF(17.5, 9.5))
            p2.end()
            pix2.save(chev_path, "PNG")
    except Exception:
        return "", ""
    return chk_path.replace("\\", "/"), chev_path.replace("\\", "/")


ENTERPRISE_QSS = """
/* ===== GLOBAL ENTERPRISE LIGHT SLATE THEME ===== */
QWidget {
    font-family: 'Segoe UI', 'Inter', 'Arial', sans-serif;
    font-size: 13px;
    color: #0F172A;
}

QMainWindow, QDialog {
    background-color: #F1F5F9;
}

/* ===== TABS ===== */
QTabWidget::pane {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 10px;
    top: -1px;
    padding: 6px;
}

QTabBar::tab {
    background-color: #E2E8F0;
    color: #475569;
    font-weight: 600;
    font-size: 13px;
    padding: 9px 20px;
    margin-right: 4px;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    border: 1px solid #CBD5E1;
    border-bottom: none;
}

QTabBar::tab:hover {
    background-color: #F8FAFC;
    color: #1E293B;
}

QTabBar::tab:selected {
    background-color: #FFFFFF;
    color: #1D4ED8;
    border-top: 3px solid #2563EB;
    border-left: 1px solid #CBD5E1;
    border-right: 1px solid #CBD5E1;
    padding-top: 7px;
}

/* ===== ELEVATED CARDS & GROUPBOXES ===== */
QGroupBox {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    margin-top: 12px;
    padding: 12px 14px 10px 14px;
    font-weight: 700;
    font-size: 12.5px;
    color: #1E293B;
}

QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 12px;
    padding: 0 6px;
    background-color: #FFFFFF;
    color: #334155;
}

QFrame[card="true"] {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
}

/* ===== INPUTS & DROPDOWNS ===== */
QLineEdit, QComboBox, QSpinBox {
    background-color: #FFFFFF;
    color: #0F172A;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 5px 10px;
    min-height: 20px;
    selection-background-color: #2563EB;
    selection-color: #FFFFFF;
}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus {
    border: 1.5px solid #2563EB;
    background-color: #FFFFFF;
}

QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled {
    background-color: #F1F5F9;
    color: #94A3B8;
    border-color: #E2E8F0;
}

QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 26px;
    border: none;
}

QComboBox::down-arrow {
    width: 14px;
    height: 14px;
    __CHEVRON_IMG__
}

QComboBox QAbstractItemView {
    background-color: #FFFFFF;
    color: #0F172A;
    border: 1px solid #CBD5E1;
    selection-background-color: #EFF6FF;
    selection-color: #1D4ED8;
    outline: 0;
}

QTextEdit, QListWidget {
    background-color: #FFFFFF;
    color: #0F172A;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 4px;
    selection-background-color: #DBEAFE;
    selection-color: #1E3A8A;
}

QListWidget::item {
    padding: 6px 8px;
    border-radius: 4px;
}

QListWidget::item:selected {
    background-color: #EFF6FF;
    color: #1D4ED8;
    font-weight: 600;
}

/* ===== CHECKBOXES & RADIOS (CRISP CORPORATE BLUE) ===== */
QCheckBox, QRadioButton {
    spacing: 7px;
    color: #1E293B;
    font-weight: 500;
    padding: 2px 0;
}

QCheckBox:hover, QRadioButton:hover {
    color: #0F172A;
}

QCheckBox:disabled, QRadioButton:disabled {
    color: #94A3B8;
}

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1.5px solid #94A3B8;
    background-color: #FFFFFF;
}

QCheckBox::indicator:hover {
    border-color: #2563EB;
}

QCheckBox::indicator:checked {
    background-color: #2563EB;
    border-color: #2563EB;
    __CHECKMARK_IMG__
}

QRadioButton::indicator {
    width: 15px;
    height: 15px;
    border-radius: 9px;
    border: 1.5px solid #94A3B8;
    background-color: #FFFFFF;
}

QRadioButton::indicator:hover {
    border-color: #2563EB;
}

QRadioButton::indicator:checked {
    width: 8px;
    height: 8px;
    border-radius: 9px;
    background-color: #FFFFFF;
    border: 5px solid #2563EB;
}

/* ===== DEFAULT BUTTONS ===== */
QPushButton {
    background-color: #FFFFFF;
    color: #1E293B;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 6px 14px;
    font-weight: 600;
}

QPushButton:hover {
    background-color: #F8FAFC;
    border-color: #94A3B8;
    color: #0F172A;
}

QPushButton:pressed {
    background-color: #E2E8F0;
}

QPushButton:disabled {
    background-color: #F1F5F9;
    color: #94A3B8;
    border-color: #E2E8F0;
}

/* Semantic Button Variants */
QPushButton[variant="primary"] {
    background-color: #2563EB;
    color: #FFFFFF;
    border: 1px solid #1D4ED8;
}
QPushButton[variant="primary"]:hover {
    background-color: #1D4ED8;
    color: #FFFFFF;
}
QPushButton[variant="primary"]:pressed {
    background-color: #1E40AF;
}
QPushButton[variant="primary"]:disabled {
    background-color: #93C5FD;
    border-color: #93C5FD;
    color: #EFF6FF;
}

QPushButton[variant="cta"] {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #1D4ED8, stop:1 #2563EB);
    color: #FFFFFF;
    border: none;
    border-radius: 8px;
    font-size: 14px;
    font-weight: 700;
    padding: 10px 20px;
}
QPushButton[variant="cta"]:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #1E40AF, stop:1 #1D4ED8);
}
QPushButton[variant="cta"]:disabled {
    background: #94A3B8;
    color: #F8FAFC;
}

QPushButton[variant="success"] {
    background-color: #059669;
    color: #FFFFFF;
    border: 1px solid #047857;
}
QPushButton[variant="success"]:hover {
    background-color: #047857;
    color: #FFFFFF;
}
QPushButton[variant="success"]:disabled {
    background-color: #CBD5E1;
    border-color: #CBD5E1;
    color: #64748B;
}

QPushButton[variant="danger"] {
    background-color: #FEE2E2;
    color: #B91C1C;
    border: 1px solid #FECACA;
}
QPushButton[variant="danger"]:hover {
    background-color: #FECACA;
    color: #991B1B;
}

QPushButton[variant="topbar"] {
    background-color: rgba(255, 255, 255, 0.12);
    color: #F8FAFC;
    border: 1px solid rgba(255, 255, 255, 0.22);
    border-radius: 6px;
    padding: 6px 13px;
    font-size: 12.5px;
    font-weight: 600;
}
QPushButton[variant="topbar"]:hover {
    background-color: rgba(255, 255, 255, 0.22);
    border-color: rgba(255, 255, 255, 0.38);
    color: #FFFFFF;
}

QPushButton[variant="topbarAccent"] {
    background-color: #38BDF8;
    color: #0F172A;
    border: none;
    border-radius: 6px;
    padding: 6px 14px;
    font-size: 12.5px;
    font-weight: 700;
}
QPushButton[variant="topbarAccent"]:hover {
    background-color: #7DD3FC;
}

QPushButton[variant="pill"] {
    background-color: #F1F5F9;
    color: #334155;
    border: 1px solid #CBD5E1;
    border-radius: 5px;
    padding: 3px 10px;
    font-size: 11.5px;
    font-weight: 600;
}
QPushButton[variant="pill"]:hover {
    background-color: #E2E8F0;
    color: #0F172A;
}
QPushButton[variant="pill"]:checked {
    background-color: #1D4ED8;
    color: #FFFFFF;
    border-color: #1D4ED8;
}

/* ===== PROGRESS BAR ===== */
QProgressBar {
    background-color: #E2E8F0;
    border: none;
    border-radius: 6px;
    height: 20px;
    text-align: center;
    font-size: 11.5px;
    font-weight: 700;
    color: #0F172A;
}
QProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0EA5E9, stop:1 #10B981);
    border-radius: 6px;
}

/* ===== SPLITTER & SCROLLBARS ===== */
QSplitter::handle {
    background-color: #E2E8F0;
    width: 6px;
    border-radius: 3px;
}
QSplitter::handle:hover {
    background-color: #2563EB;
}

QScrollBar:vertical {
    background: #F1F5F9;
    width: 9px;
    border-radius: 4px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #CBD5E1;
    min-height: 28px;
    border-radius: 4px;
}
QScrollBar::handle:vertical:hover {
    background: #94A3B8;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    height: 0px;
    width: 0px;
}

QScrollBar:horizontal {
    background: #F1F5F9;
    height: 9px;
    border-radius: 4px;
    margin: 0;
}
QScrollBar::handle:horizontal {
    background: #CBD5E1;
    min-width: 28px;
    border-radius: 4px;
}
QScrollBar::handle:horizontal:hover {
    background: #94A3B8;
}

QMessageBox {
    background-color: #FFFFFF;
}
QMessageBox QLabel {
    color: #0F172A;
}
"""


def apply_enterprise_theme(app: QApplication):
    """Áp dụng bảng màu và stylesheet Enterprise đồng bộ 100% bất kể Windows đang bật Dark hay Light Mode."""
    app.setStyle("Fusion")
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor("#F1F5F9"))
    pal.setColor(QPalette.ColorRole.WindowText, QColor("#0F172A"))
    pal.setColor(QPalette.ColorRole.Base, QColor("#FFFFFF"))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor("#F8FAFC"))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor("#0F172A"))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor("#F8FAFC"))
    pal.setColor(QPalette.ColorRole.Text, QColor("#0F172A"))
    pal.setColor(QPalette.ColorRole.Button, QColor("#FFFFFF"))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor("#0F172A"))
    pal.setColor(QPalette.ColorRole.BrightText, QColor("#FFFFFF"))
    pal.setColor(QPalette.ColorRole.Highlight, QColor("#2563EB"))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor("#94A3B8"))
    app.setPalette(pal)
    app.setFont(QFont("Segoe UI", 10))
    chk_url, chev_url = _ensure_ui_icons()
    chk_css = f'image: url("{chk_url}");' if chk_url else ""
    chev_css = f'image: url("{chev_url}");' if chev_url else ""
    qss = ENTERPRISE_QSS.replace("__CHECKMARK_IMG__", chk_css).replace("__CHEVRON_IMG__", chev_css)
    app.setStyleSheet(qss)
