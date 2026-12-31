"""SigortaPro ana penceresi. Arayüzü düzenlemek için MainWindow.ui dosyasını açın."""

import os
import sys
import traceback
from PyQt5 import uic
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication, QMainWindow, QMessageBox, QScrollArea, QFrame

from database import Database
from pages import PagesMixin
from utils import BASE_DIR, DB_PATH


class App(PagesMixin, QMainWindow):
    def __init__(self, db_path=DB_PATH):
        super().__init__()
        uic.loadUi(os.path.join(BASE_DIR, "MainWindow.ui"), self)
        self.db = Database(db_path)
        self.connect_ui()
        self.refresh_all()
        self.show_page(0)
        area = QApplication.primaryScreen().availableGeometry()
        if area.width() < 1090 or area.height() < 720:
            # Küçük ekranlarda alt düğmelerin pencere dışında kalmasını önle.
            scroll = QScrollArea()
            scroll.setFrameShape(QFrame.NoFrame)
            scroll.setWidgetResizable(True)
            scroll.setWidget(self.takeCentralWidget())
            self.setCentralWidget(scroll)
        self.resize(min(1450, area.width() - 16), min(850, area.height() - 48))

    def closeEvent(self, event):
        self.db.close()
        super().closeEvent(event)


def report_error(kind, exc, tb):
    traceback.print_exception(kind, exc, tb)
    QMessageBox.critical(QApplication.activeWindow(), "SigortaPro", str(exc))


def main():
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    if hasattr(QApplication, "setHighDpiScaleFactorRoundingPolicy"):
        QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    sys.excepthook = report_error
    window = App()
    window.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
