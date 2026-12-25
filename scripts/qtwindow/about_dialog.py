"""The About dialog: version, purpose, links, licence and the licence of each tool it installs."""

import html

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QVBoxLayout

import about


class AboutDialog(QDialog):

    def __init__(self, parent, logo, open_manual):
        super().__init__(parent)
        self.setWindowTitle("About %s" % about.NAME)
        layout = QVBoxLayout(self)
        head = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(QIcon(logo).pixmap(72, 72))
        icon.setAccessibleName("%s logo" % about.NAME)
        name = QLabel("<b style='font-size:16pt'>%s</b><br>Version %s" % (about.NAME, html.escape(about.version())))
        head.addWidget(icon)
        head.addWidget(name, 1)
        layout.addLayout(head)

        summary = QLabel(about.SUMMARY)
        summary.setWordWrap(True)
        layout.addWidget(summary)
        links = QLabel('<a href="manual">Manual (on this computer)</a><br>'
                       '<a href="%s">Source code and releases (GitHub)</a><br>%s, %s licence'
                       % (about.WEBSITE, html.escape(about.COPYRIGHT), about.LICENCE))
        self.open_manual = open_manual
        links.linkActivated.connect(self.on_link)
        links.setTextInteractionFlags(Qt.TextBrowserInteraction)
        layout.addWidget(links)

        rows = "".join("<tr><td><a href='%s'>%s</a></td><td style='padding-left:16px'>%s</td></tr>"
                       % (url, html.escape(tool), html.escape(licence)) for tool, licence, url in about.TOOLS)
        tools = QLabel("<b>Tools it installs</b> (each keeps its own licence)<table>%s</table>" % rows)
        tools.setOpenExternalLinks(True)
        tools.setTextInteractionFlags(Qt.TextBrowserInteraction)
        layout.addWidget(tools)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def on_link(self, link):
        """The manual through the window (in its theme), web addresses in the browser."""
        if link == "manual":
            self.open_manual()
        else:
            QDesktopServices.openUrl(QUrl(link))
