import logging

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QDialog, QGroupBox, QLabel, QPushButton, QVBoxLayout

from utils.settings import get_settings

logger = logging.getLogger(__name__)


class OnlineGuideDialog(QDialog):
    """Help dialog explaining how to play online with Steamworks games."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Como jogo Online?")
        self.setMinimumWidth(520)
        self.resize(560, 340)
        self.settings = get_settings()
        self.accent_color = self.settings.value("accent_color", "#C06C84")
        self.main_layout = QVBoxLayout(self)
        self.setStyleSheet(
            f"""
            QGroupBox {{
                color: {self.accent_color};
            }}
        """
        )

        logger.debug("Opening OnlineGuideDialog.")
        self._create_content()

        close_button = QPushButton("Close")
        close_button.clicked.connect(self.reject)
        self.main_layout.addWidget(close_button)

    def _create_content(self):
        group = QGroupBox("Como jogo Online?")
        group_layout = QVBoxLayout()

        guide_label = QLabel(
            "<p>Esses métodos buscam funcionar em jogos que usam Steamworks "
            "(onde você convida amigos direto pela lista da Steam), mas atenção: "
            "não são todos os jogos desse tipo que funcionam. Jogos que exigem "
            "launchers externos (EA, Ubisoft, Battle.net) nunca funcionam.</p>"
            "<p><b>Linux:</b> A recomendação principal é o <b>SLSonline</b>. "
            "Tem tutorial no canal "
            '<a href="https://www.youtube.com/watch?v=b2kVDJS0JU4">aqui</a>. '
            "Como alternativa ao SLSonline, você pode usar "
            '<a href="https://github.com/ZzEdovec/onlinefix-linux">esse aplicativo</a>.</p>'
            "<p><b>Windows:</b> Use ferramentas como <b>Unsteam</b> ou "
            "<b>Online Fix</b>.</p>"
            "<p>Online Fix e Unsteam são ferramentas para jogos Steamworks no "
            "Windows, instale apenas em jogos compatíveis.</p>"
        )
        guide_label.setWordWrap(True)
        guide_label.setTextFormat(Qt.TextFormat.RichText)
        guide_label.setOpenExternalLinks(True)
        guide_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.LinksAccessibleByMouse
            | Qt.TextInteractionFlag.LinksAccessibleByKeyboard
        )
        guide_label.setStyleSheet("font-size: 12px;")
        group_layout.addWidget(guide_label)

        group.setLayout(group_layout)
        self.main_layout.addWidget(group)
