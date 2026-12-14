"""Heusk look: deep ink background, warm amber accent, Segoe UI Variable."""
BG = "#0E0F13"
PANEL = "#161820"
LINE = "#262935"
TEXT = "#E9E6DF"
MUTED = "#8A8F98"
ACCENT = "#E8A23A"

QSS = f"""
* {{ font-family: "Segoe UI Variable Text", "Segoe UI"; font-size: 10pt; color: {TEXT}; }}
#Root {{ background: {BG}; border: 1px solid {LINE}; border-radius: 14px; }}
#Wordmark {{ font-family: "Segoe UI Variable Display", "Segoe UI"; font-size: 15pt; font-weight: 600;
             letter-spacing: 6px; color: {TEXT}; }}
#Sub, #Hint {{ color: {MUTED}; font-size: 9pt; }}
#Card {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 10px; }}
#StateLabel {{ font-family: "Segoe UI Variable Display", "Segoe UI"; font-size: 14pt; font-weight: 600; }}
#SectionTitle {{ color: {MUTED}; font-size: 8pt; letter-spacing: 2px; }}
QPushButton {{ background: transparent; border: 1px solid {LINE}; border-radius: 8px; padding: 6px 12px; }}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton#Primary {{ background: {ACCENT}; color: #1A1206; border: none; font-weight: 600; }}
QPushButton#Icon {{ border: none; padding: 4px 8px; font-size: 11pt; color: {MUTED}; }}
QPushButton#Icon:hover {{ color: {TEXT}; }}
QPushButton#Icon:checked {{ color: #F2645A; }}
QListWidget {{ background: transparent; border: none; }}
QListWidget::item {{ padding: 6px 2px; border-bottom: 1px solid {LINE}; }}
QDialog, QTabWidget::pane {{ background: {BG}; }}
QTabWidget::pane {{ border: 1px solid {LINE}; border-radius: 8px; top: -1px; }}
QTabBar::tab {{ background: transparent; color: {MUTED}; padding: 8px 12px; border: none; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit {{ background: {PANEL}; border: 1px solid {LINE};
    border-radius: 6px; padding: 4px 6px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; }}
QProgressBar {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 6px; min-height: 14px;
    text-align: center; color: {MUTED}; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 5px; }}
QMenu {{ background: {PANEL}; border: 1px solid {LINE}; }}
QMenu::item:selected {{ background: {LINE}; }}
"""
