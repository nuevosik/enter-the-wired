import logging

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import (
    QDialog,
    QGroupBox,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from core.steam_helpers import (
    MILLENNIUM_UNINSTALL_COMMAND,
    MILLENNIUM_UNINSTALL_COMMAND_FISH,
    MILLENNIUM_UNINSTALL_URL,
    find_millennium_installation,
)
from utils.settings import get_settings

logger = logging.getLogger(__name__)


class MillenniumRepairDialog(QDialog):
    """Show Millennium leftovers and the manual uninstall commands on Linux."""

    def __init__(self, parent=None, detected_paths=None):
        super().__init__(parent)
        self.setWindowTitle("Steam não abre? (Millennium)")
        self.setMinimumWidth(600)
        self.resize(640, 440)
        self.settings = get_settings()
        self.accent_color = self.settings.value("accent_color", "#C06C84")
        self.detected_paths = (
            list(detected_paths)
            if detected_paths is not None
            else find_millennium_installation()
        )
        self.main_layout = QVBoxLayout(self)
        self.setStyleSheet(
            f"""
            QGroupBox {{
                color: {self.accent_color};
            }}
        """
        )

        logger.debug("Opening MillenniumRepairDialog.")
        self._create_content()

        close_button = QPushButton("Close")
        close_button.clicked.connect(self.reject)
        self.main_layout.addWidget(close_button)

    def _create_content(self):
        group = QGroupBox("Steam não abre? (Millennium)")
        layout = QVBoxLayout()

        info = QLabel(
            "A Steam pode não abrir por causa do Millennium. "
            "Remova o Millennium e restaure /usr/bin/steam. "
            "O app não executa esses comandos automaticamente."
        )
        info.setWordWrap(True)
        layout.addWidget(info)

        if self.detected_paths:
            paths_text = "Encontrado:\n" + "\n".join(
                f"• {path}" for path in self.detected_paths
            )
        else:
            paths_text = "Nenhum resíduo do Millennium encontrado."
        paths_label = QLabel(paths_text)
        paths_label.setWordWrap(True)
        paths_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        paths_label.setStyleSheet("font-family: monospace; font-size: 11px;")
        layout.addWidget(paths_label)

        self._add_command(layout, "Comando (bash/zsh):", MILLENNIUM_UNINSTALL_COMMAND)
        self._add_command(layout, "Comando em fish:", MILLENNIUM_UNINSTALL_COMMAND_FISH)

        link_label = QLabel(
            f'<a href="{MILLENNIUM_UNINSTALL_URL}">'
            "Abrir guia de desinstalação do Millennium</a>"
        )
        link_label.setTextFormat(Qt.TextFormat.RichText)
        link_label.setOpenExternalLinks(True)
        link_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.LinksAccessibleByMouse
            | Qt.TextInteractionFlag.LinksAccessibleByKeyboard
        )
        layout.addWidget(link_label)

        group.setLayout(layout)
        self.main_layout.addWidget(group)

    def _add_command(self, layout, title, command):
        layout.addWidget(QLabel(title))
        command_box = QPlainTextEdit(command)
        command_box.setReadOnly(True)
        command_box.setFixedHeight(64)
        command_box.setStyleSheet("font-family: monospace; font-size: 11px;")
        layout.addWidget(command_box)

        copy_button = QPushButton("Copy")
        copy_button.clicked.connect(
            lambda: self._copy_command(command, copy_button)
        )
        layout.addWidget(copy_button)

    @staticmethod
    def _copy_command(command, button):
        QGuiApplication.clipboard().setText(command)
        button.setText("Copied")
