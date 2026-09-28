"""深色主题 QSS。"""

QSS = """
* { font-family: 'Microsoft YaHei', 'Segoe UI', sans-serif; font-size: 13px; }

QMainWindow, QWidget#sidebar, QDialog { background: #1e1f22; color: #dfe1e5; }
QMainWindow { background: #17181b; }

/* ---------- 侧栏 ---------- */
QWidget#sidebar { border-right: 1px solid #2e3035; }
QLabel#appTitle { font-size: 15px; font-weight: 600; color: #ffffff; padding: 4px 2px; }
QPushButton#navButton {
    text-align: left; padding: 8px 12px; border: none; border-radius: 6px;
    background: transparent; color: #b6bac1;
}
QPushButton#navButton:hover { background: #2a2c31; color: #ffffff; }
QPushButton#navButton:checked { background: #2f4c83; color: #ffffff; font-weight: 600; }
QLabel#statusDot { font-size: 13px; }

/* ---------- 通用控件 ---------- */
QLabel { color: #dfe1e5; }
QLabel#muted { color: #8b8f96; }
QLabel#h1 { font-size: 17px; font-weight: 600; }
QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTimeEdit, QDateEdit {
    background: #26282c; border: 1px solid #3a3d43; border-radius: 5px;
    padding: 4px 8px; color: #dfe1e5; selection-background-color: #2f4c83;
}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus { border-color: #4f8cff; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView { background: #2a2c31; color: #dfe1e5; selection-background-color: #2f4c83; }
QPushButton {
    background: #35383e; color: #dfe1e5; border: 1px solid #44474e;
    border-radius: 5px; padding: 6px 14px;
}
QPushButton:hover { background: #3f434a; border-color: #5a5e66; }
QPushButton:pressed { background: #2e3136; }
QPushButton:disabled { color: #6a6e75; background: #2a2c31; }
QPushButton#primary { background: #2f6fdb; border-color: #3d7bea; color: white; font-weight: 600; }
QPushButton#primary:hover { background: #3d7bea; }
QPushButton#danger { background: #8a2f2f; border-color: #a53d3d; color: white; }
QPushButton#danger:hover { background: #a53d3d; }
QPushButton#success { background: #2ea043; border-color: #3fb950; color: white; font-weight: 600; }
QPushButton#success:hover { background: #3fb950; }
QPushButton#big {
    font-size: 17px; font-weight: 700; padding: 14px 22px; border-radius: 8px;
}
QPushButton#bigSuccess { background:#2ea043; border-color:#3fb950; color:white;
    font-size:17px; font-weight:700; padding:14px 22px; border-radius:8px; }
QPushButton#bigSuccess:hover { background:#3fb950; }
QPushButton#bigDanger { background:#a13531; border-color:#c24641; color:white;
    font-size:17px; font-weight:700; padding:14px 22px; border-radius:8px; }
QPushButton#bigDanger:hover { background:#c24641; }

QCheckBox { color: #dfe1e5; spacing: 6px; }
QCheckBox::indicator { width: 15px; height: 15px; border-radius: 3px; border: 1px solid #4a4e55; background: #26282c; }
QCheckBox::indicator:checked { background: #2f6fdb; border-color: #3d7bea; }

QGroupBox {
    border: 1px solid #33363c; border-radius: 6px; margin-top: 10px;
    padding: 8px 8px 8px 8px; font-weight: 600;
}
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; color: #aeb3ba; }

QListWidget, QTableView, QTableWidget, QTreeView, QListView, QTreeView {
    background: #232529; alternate-background-color: #26282c;
    border: 1px solid #33363c; border-radius: 5px; outline: none;
}
QListWidget::item, QListView::item { padding: 5px 6px; border-radius: 4px; color: #dfe1e5; }
QListWidget::item:selected, QListView::item:selected { background: #2f4c83; color: white; }
QListWidget::item:hover, QListView::item:hover { background: #2c2e33; }
QHeaderView::section {
    background: #2a2c31; color: #aeb3ba; border: none; border-right: 1px solid #33363c;
    padding: 5px 8px; font-weight: 600;
}
QTableWidget { gridline-color: #33363c; }

QTabWidget::pane { border: 1px solid #33363c; border-radius: 5px; }
QTabBar::tab { padding: 6px 16px; background: #26282c; color: #9aa0a8; border-radius: 4px; margin-right: 2px;}
QTabBar::tab:selected { background: #35383e; color: white; }

QProgressBar { background: #26282c; border: 1px solid #3a3d43; border-radius: 5px; text-align: center; color: #dfe1e5; height: 18px;}
QProgressBar::chunk { background: #2f6fdb; border-radius: 4px; }

QSplitter::handle { background: #2e3035; width: 3px; height: 3px; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: #3f434a; border-radius: 5px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: #4c515a; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
QScrollBar:horizontal { background: transparent; height: 10px; }
QScrollBar::handle:horizontal { background: #3f434a; border-radius: 5px; min-width: 30px; }

QMenu { background: #2a2c31; color: #dfe1e5; border: 1px solid #3a3d43; }
QMenu::item { padding: 6px 24px; }
QMenu::item:selected { background: #2f4c83; }

QToolTip { background: #2a2c31; color: #dfe1e5; border: 1px solid #4a4e55; padding: 4px; }

QTextEdit#logConsole { font-family: 'Cascadia Mono', 'Consolas', monospace; font-size: 12px; }
QPlainTextEdit { font-family: 'Cascadia Mono', 'Consolas', monospace; font-size: 13px; }

/* 运行页状态条 */
QWidget#statusStrip { background: #232529; border: 1px solid #33363c; border-radius: 6px; }
QLabel#cellCaption { color: #8b8f96; font-size: 11px; }
QLabel#cellValue { font-weight: 600; }
"""

# 日志等级 → 颜色
LOG_COLORS = {
    "info": "#a8c7fa",
    "success": "#3fb950",
    "warn": "#d29922",
    "error": "#f85149",
    "debug": "#8b8f96",
}
