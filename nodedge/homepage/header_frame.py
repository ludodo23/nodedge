from PySide6.QtGui import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QSizePolicy

from nodedge.homepage.header_button import (
    HeaderIconButton,
    HeaderMenuIconButton,
)

class HeaderFrame(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameStyle(QFrame.StyledPanel | QFrame.Raised)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumHeight(50)
        self.setFixedHeight(65)

        self.layout = QHBoxLayout()
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(0)
        self.setLayout(self.layout)

        self.leftFrame = QFrame()
        self.leftLayout = QHBoxLayout()
        self.leftFrame.setLayout(self.leftLayout)
        self.leftLayout.setAlignment(Qt.AlignLeft)
        self.layout.addWidget(self.leftFrame)

        self.menuButton = HeaderMenuIconButton(
            self,
            iconId="ui.menu",
            toggleIconId="ui.chevron_left",
        )

        self.nodedgeButton = HeaderIconButton(self, "ui.flow_chart", text="Nodedge")
        self.datsButton = HeaderIconButton(self, iconId="ui.line_chart", text="Dats")

        self.leftLayout.addWidget(self.menuButton)
        self.leftLayout.addWidget(self.nodedgeButton)
        self.leftLayout.addWidget(self.datsButton)
