"""Modern Dark Slate / Obsidian Design Tokens and QSS Stylesheet for PyQt6."""
from __future__ import annotations

from pathlib import Path

COLORS = {
    "bg_canvas": "#0B101B",
    "bg_sidebar": "#0F1624",
    "bg_card": "#151E30",
    "bg_elevated": "#1C2740",
    "bg_input": "#0C1220",
    "border": "#24324D",
    "border_focus": "#38BDF8",
    "text_primary": "#F1F5F9",
    "text_secondary": "#94A3B8",
    "text_muted": "#64748B",
    "accent": "#38BDF8",
    "accent_hover": "#7DD3FC",
    "green": "#10B981",
    "green_hover": "#34D399",
    "red": "#EF4444",
    "red_hover": "#F87171",
    "amber": "#F59E0B",
    "violet": "#A855F7",
}

_ASSETS_DIR = Path(__file__).resolve().parent / "assets"


def _asset_url(filename: str) -> str:
    return (_ASSETS_DIR / filename).as_posix()


def build_stylesheet() -> str:
    chevron_url = _asset_url("chevron-down.svg")
    check_url = _asset_url("check.svg")
    radio_dot_url = _asset_url("radio-dot.svg")
    return f"""
QMainWindow, QWidget {{
    background-color: #0B101B;
    color: #F1F5F9;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 13px;
}}

/* Sidebar */
QFrame#Sidebar {{
    background-color: #0F1624;
    border-right: 1px solid #1E293B;
}}

QPushButton[nav="true"] {{
    background-color: transparent;
    color: #94A3B8;
    border: 1px solid transparent;
    border-radius: 10px;
    padding: 11px 14px;
    text-align: left;
    font-size: 13px;
    font-weight: 600;
}}
QPushButton[nav="true"]:hover {{
    background-color: #162136;
    color: #E2E8F0;
}}
QPushButton[nav="true"][active="true"] {{
    background-color: rgba(56, 189, 248, 0.14);
    color: #38BDF8;
    border: 1px solid rgba(56, 189, 248, 0.35);
}}

/* Cards */
QFrame[card="true"] {{
    background-color: #151E30;
    border: 1px solid #23304A;
    border-radius: 12px;
}}
QFrame[subcard="true"] {{
    background-color: #0F1727;
    border: 1px solid #1E293B;
    border-radius: 10px;
}}

QLabel {{
    background-color: transparent;
}}
QLabel[role="page_title"] {{
    font-size: 20px;
    font-weight: 700;
    color: #F8FAFC;
}}
QLabel[role="page_sub"] {{
    font-size: 12px;
    color: #94A3B8;
}}
QLabel[role="section"] {{
    font-size: 12px;
    font-weight: 700;
    color: #94A3B8;
    letter-spacing: 0.4px;
}}
QLabel[role="muted"] {{
    font-size: 12px;
    color: #94A3B8;
}}

/* Inputs */
QLineEdit {{
    background-color: #0C1220;
    color: #F1F5F9;
    border: 1px solid #263552;
    border-radius: 8px;
    padding: 5px 10px;
    min-height: 22px;
    selection-background-color: #0284C7;
}}
QLineEdit:focus {{
    border: 1px solid #38BDF8;
    background-color: #0E1627;
}}

QComboBox {{
    background-color: #0C1220;
    color: #F1F5F9;
    border: 1px solid #263552;
    border-radius: 8px;
    padding: 5px 28px 5px 10px;
    min-height: 22px;
    selection-background-color: #0284C7;
}}
QComboBox:focus {{
    border: 1px solid #38BDF8;
    background-color: #0E1627;
}}
QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: center right;
    width: 26px;
    border-left: 1px solid #1E2C45;
    border-top-right-radius: 7px;
    border-bottom-right-radius: 7px;
}}
QComboBox::down-arrow {{
    image: url("{chevron_url}");
    width: 12px;
    height: 12px;
}}
QComboBox QAbstractItemView {{
    background-color: #151E30;
    color: #F1F5F9;
    border: 1px solid #2E3F5F;
    padding: 4px;
    selection-background-color: #0284C7;
    outline: none;
}}

/* Buttons */
QPushButton {{
    background-color: #1E293B;
    color: #E2E8F0;
    border: 1px solid #334155;
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 600;
}}
QPushButton:hover {{
    background-color: #29384F;
    border-color: #475569;
}}
QPushButton:disabled {{
    background-color: #151C2C;
    color: #475569;
    border-color: #1E293B;
}}

QPushButton[variant="primary"] {{
    background-color: #0EA5E9;
    color: #08101C;
    border: none;
    font-weight: 700;
}}
QPushButton[variant="primary"]:hover {{
    background-color: #38BDF8;
}}
QPushButton[variant="primary"]:disabled {{
    background-color: #1E3A4C;
    color: #64748B;
}}

QPushButton[variant="success"] {{
    background-color: #10B981;
    color: #042218;
    border: none;
    font-weight: 700;
}}
QPushButton[variant="success"]:hover {{
    background-color: #34D399;
}}
QPushButton[variant="success"]:disabled {{
    background-color: #14362D;
    color: #64748B;
}}

QPushButton[variant="danger"] {{
    background-color: #EF4444;
    color: #FFFFFF;
    border: none;
    font-weight: 700;
}}
QPushButton[variant="danger"]:hover {{
    background-color: #F87171;
}}
QPushButton[variant="danger"]:disabled {{
    background-color: #3D1D22;
    color: #7F4449;
}}

QPushButton[variant="pill"] {{
    background-color: #172338;
    color: #93C5FD;
    border: 1px solid #263B5E;
    border-radius: 14px;
    padding: 4px 12px;
    font-size: 11px;
    font-weight: 600;
}}
QPushButton[variant="pill"]:hover {{
    background-color: #1E3150;
    border-color: #38BDF8;
    color: #E0F2FE;
}}

/* CheckBox & RadioButton (locked 18x18 outer box across all states -> zero shift) */
QCheckBox, QRadioButton {{
    background-color: transparent;
    color: #CBD5E1;
    spacing: 8px;
}}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 14px;
    height: 14px;
    border: 2px solid #475569;
    background-color: #0C1220;
}}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{
    border-color: #7DD3FC;
}}
QCheckBox::indicator {{
    border-radius: 4px;
}}
QCheckBox::indicator:checked {{
    background-color: #38BDF8;
    border: 2px solid #38BDF8;
    border-radius: 4px;
    image: url("{check_url}");
}}
QRadioButton::indicator {{
    border-radius: 9px;
}}
QRadioButton::indicator:checked {{
    background-color: #0C1220;
    border: 2px solid #38BDF8;
    border-radius: 9px;
    image: url("{radio_dot_url}");
}}

/* TabWidget (sub-tabs) */
QTabWidget::pane {{
    border: 1px solid #23304A;
    border-radius: 10px;
    background-color: #151E30;
    top: -1px;
}}
QTabBar::tab {{
    background-color: #0F1727;
    color: #94A3B8;
    border: 1px solid #23304A;
    border-bottom: none;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    padding: 7px 16px;
    margin-right: 4px;
    font-weight: 600;
}}
QTabBar::tab:selected {{
    background-color: #151E30;
    color: #38BDF8;
    border-bottom: 2px solid #38BDF8;
}}
QTabBar::tab:hover:!selected {{
    color: #E2E8F0;
    background-color: #162238;
}}

/* Tables */
QTableWidget {{
    background-color: #0C1220;
    alternate-background-color: #101829;
    color: #E2E8F0;
    gridline-color: #1C273F;
    border: 1px solid #1E293B;
    border-radius: 8px;
    selection-background-color: rgba(56, 189, 248, 0.22);
    selection-color: #F8FAFC;
}}
QHeaderView::section {{
    background-color: #151E30;
    color: #94A3B8;
    padding: 7px 10px;
    border: none;
    border-bottom: 1px solid #24324D;
    font-weight: 700;
    font-size: 11px;
}}

/* TextEdit / Console */
QTextEdit, QPlainTextEdit {{
    background-color: #090E19;
    color: #CBD5E1;
    border: 1px solid #1E293B;
    border-radius: 8px;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 12px;
    padding: 6px;
}}

/* ProgressBar */
QProgressBar {{
    background-color: #0C1220;
    border: 1px solid #1E293B;
    border-radius: 5px;
    text-align: center;
    color: transparent;
    max-height: 8px;
}}
QProgressBar::chunk {{
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0EA5E9, stop:1 #10B981);
    border-radius: 4px;
}}

/* Scrollbars */
QScrollBar:vertical {{
    background-color: transparent;
    width: 8px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background-color: #2B3B58;
    border-radius: 4px;
    min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{
    background-color: #3E547A;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
QScrollBar:horizontal {{
    background-color: transparent;
    height: 8px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background-color: #2B3B58;
    border-radius: 4px;
    min-width: 24px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
}}

QStatusBar {{
    background-color: #0D1422;
    color: #64748B;
    border-top: 1px solid #1E293B;
    font-size: 11px;
}}
"""


APP_STYLESHEET = build_stylesheet()
