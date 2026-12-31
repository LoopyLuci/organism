"""Calm learning, mesh, and promotion-gate watch. No extra process and no GPU."""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QPushButton

from organism_desktop.panels._widgets import BasePanel, mono_text
from organism_sdk.learn_watch import watch_text
from organism_sdk.memory_guard import circuit


class LearningPanel(BasePanel):
    panel_id = "learning"
    panel_title = "Learning"

    def __init__(self, service, parent=None):
        super().__init__(service, parent)
        self.view = mono_text("No learning samples yet.")
        self.view.setObjectName("learning_watch_view")
        self._root.addWidget(self.view)
        button = QPushButton("Refresh learning")
        button.setObjectName("learning_refresh")
        button.clicked.connect(self.refresh)
        self._root.addWidget(button)
        self._last = ""
        self._timer = QTimer(self)
        self._timer.setInterval(2000)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()
        self.refresh()

    def refresh(self) -> None:
        body = watch_text()
        samples = 0 if body.startswith("No learning") else body.count("\n") + 1
        text = body + f"\n\nGuard {circuit(samples, samples)}. The host firewall is not changed."
        if text == self._last:
            return
        self._last = text
        self.view.setPlainText(text)
