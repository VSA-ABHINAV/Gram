"""Local transformation history viewer for Gram.

Displays past Fix and Refine transformations stored in %APPDATA%\\Gram\\history.db.
Provides searching, viewing details, and user-directed clearing.

Owner: M3 — Settings & Storage.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from gram import history, winutil
from gram.ui import theme


class HistoryDialog(QDialog):
    """Dialog displaying historical transformation records."""

    def __init__(self, db_path: pathlib.Path | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._db_path = db_path
        self._entries: list[history.HistoryEntry] = []
        self._setup_window()
        self._setup_ui()
        self._load_data()
        self.apply_theme()

    def _setup_window(self) -> None:
        self.setWindowTitle("Gram Transformation History")
        self.setMinimumSize(680, 480)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowType.WindowContextHelpButtonHint)

    def apply_theme(self) -> None:
        current_theme = theme.get_current_theme()
        self.setStyleSheet(theme.generate_stylesheet(current_theme))

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        splitter = QSplitter(Qt.Orientation.Vertical)

        # 1. Table of History Records
        self.table = QTableWidget()
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(["Time", "Mode", "App", "Original Preview"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self._on_row_selected)
        splitter.addWidget(self.table)

        # 2. Detail View
        detail_container = QWidget()
        detail_layout = QHBoxLayout(detail_container)
        detail_layout.setContentsMargins(0, 4, 0, 0)
        detail_layout.setSpacing(8)

        v1 = QVBoxLayout()
        v1.addWidget(QLabel("Original Input:"))
        self.txt_original = QTextEdit()
        self.txt_original.setReadOnly(True)
        v1.addWidget(self.txt_original)
        detail_layout.addLayout(v1)

        v2 = QVBoxLayout()
        v2.addWidget(QLabel("Result / Refined:"))
        self.txt_result = QTextEdit()
        self.txt_result.setReadOnly(True)
        v2.addWidget(self.txt_result)
        detail_layout.addLayout(v2)

        splitter.addWidget(detail_container)
        splitter.setSizes([260, 180])
        layout.addWidget(splitter)

        # Footer Buttons
        footer = QHBoxLayout()
        self.lbl_count = QLabel("0 entries")
        footer.addWidget(self.lbl_count)

        footer.addStretch()

        self.btn_copy = QPushButton("Copy Result")
        self.btn_copy.clicked.connect(self._copy_selected_result)
        footer.addWidget(self.btn_copy)

        self.btn_clear = QPushButton("Clear History")
        self.btn_clear.clicked.connect(self._clear_all)
        footer.addWidget(self.btn_clear)

        self.btn_close = QPushButton("Close")
        self.btn_close.clicked.connect(self.accept)
        footer.addWidget(self.btn_close)

        layout.addLayout(footer)

    def _load_data(self) -> None:
        self._entries = history.get_entries(limit=100, db_path=self._db_path)
        self.table.setRowCount(len(self._entries))
        self.lbl_count.setText(f"{len(self._entries)} records")

        for row, e in enumerate(self._entries):
            self.table.setItem(row, 0, QTableWidgetItem(e.formatted_time))
            self.table.setItem(row, 1, QTableWidgetItem(e.mode.upper()))
            self.table.setItem(row, 2, QTableWidgetItem(e.process_name or "-"))
            preview = e.original_text.replace("\n", " ")
            if len(preview) > 60:
                preview = preview[:57] + "..."
            self.table.setItem(row, 3, QTableWidgetItem(preview))

        if self._entries:
            self.table.selectRow(0)

    def _on_row_selected(self) -> None:
        selected = self.table.selectedIndexes()
        if not selected:
            return
        row = selected[0].row()
        if 0 <= row < len(self._entries):
            entry = self._entries[row]
            self.txt_original.setPlainText(entry.original_text)
            self.txt_result.setPlainText(entry.result_text)

    def _copy_selected_result(self) -> None:
        text = self.txt_result.toPlainText().strip()
        if text:
            winutil.set_clipboard_text(text, exclude_history=False)
            QMessageBox.information(self, "Copied", "Result copied to clipboard.")

    def _clear_all(self) -> None:
        reply = QMessageBox.question(
            self,
            "Clear History",
            "Are you sure you want to delete all history records?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            history.clear_history(db_path=self._db_path)
            self.txt_original.clear()
            self.txt_result.clear()
            self._load_data()
