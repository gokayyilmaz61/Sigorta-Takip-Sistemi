"""Qt Designer formları ve ortak giriş doğrulaması."""

import os
from PyQt5 import uic
from PyQt5.QtGui import QValidator
from PyQt5.QtWidgets import QDialog
from utils import BASE_DIR


class InputValidator(QValidator):
    def __init__(self, check, parent):
        super().__init__(parent)
        self.check = check

    def validate(self, text, pos):
        state = self.Acceptable if self.check(text) else self.Invalid
        return state, text, pos


class FormDialog(QDialog):
    def __init__(self, parent, form, title=None):
        super().__init__(parent)
        uic.loadUi(os.path.join(BASE_DIR, form + ".ui"), self)
        if title:
            self.setWindowTitle(title)
        self.cancelButton.clicked.connect(self.reject)
        self.saveButton.setDefault(True)

    @staticmethod
    def fill_combo(combo, values, current=""):
        combo.addItems(values)
        combo.setCurrentIndex(combo.findText(current))
        if combo.isEditable():
            combo.setEditText(current)

    def run(self, save):
        self.saveButton.clicked.connect(save)
        try:
            return self.exec_()
        finally:
            self.saveButton.clicked.disconnect(save)
            self.deleteLater()
