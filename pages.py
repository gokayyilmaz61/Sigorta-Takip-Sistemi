"""Sekmeler, tablo güncellemeleri ve formların veritabanı bağlantıları."""

import csv
import os
import sqlite3
from datetime import date, datetime, timedelta

from PyQt5.QtCore import Qt, QEvent, QRectF, QSignalBlocker
from PyQt5.QtGui import QColor, QPainter, QPen, QPixmap, QFont
from PyQt5.QtWidgets import (
    QApplication,
    QMessageBox,
    QFileDialog,
    QTableWidgetItem,
    QLabel,
    QHBoxLayout,
    QSizePolicy,
    QWidget,
    QTableWidget,
    QHeaderView,
)

from dialogs import FormDialog, InputValidator
from utils import (
    TEXT,
    MUTED,
    GREEN,
    GREEN_DIM,
    GOLD,
    RED,
    ORANGE,
    FONT,
    POLICY_TYPES,
    PAYMENT_METHODS,
    PAYMENT_CHANNELS,
    QUOTE_STATUSES,
    add_year,
    days_text,
    fmt_date,
    money,
    parse_date,
    parse_number,
    status_of,
    urgency,
    combo_map,
)

COLORS = {
    "aktif": GREEN,
    "yenileme": GOLD,
    "bitti": RED,
    "acil": ORANGE,
    "yenilendi": MUTED,
    "bekliyor": GOLD,
    "odendi": GREEN,
    "hata": RED,
}


def selected_id(table):
    rows = table.selectionModel().selectedRows()
    return table.item(rows[0].row(), 0).data(Qt.UserRole) if rows else None


def add_row(table, values, record_id=None, tag=None):
    row = table.rowCount()
    table.insertRow(row)
    for col, value in enumerate(values):
        text = "" if value is None else str(value)
        item = QTableWidgetItem(text)
        item.setToolTip(text)
        if col == 0:
            item.setData(Qt.UserRole, record_id)
        if tag in COLORS:
            item.setForeground(QColor(COLORS[tag]))
        table.setItem(row, col, item)


def confirm(parent, title, text):
    return (
        QMessageBox.question(parent, title, text, QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        == QMessageBox.Yes
    )


class PagesMixin:
    def connect_ui(self):
        self.nav_buttons = [getattr(self, f"nav{i}") for i in range(self.stack.count())]
        for i, button in enumerate(self.nav_buttons):
            button.clicked.connect(lambda checked, index=i: self.show_page(index))
        self.dbLocation.setText(f"Aktif dosya: {self.db.path}")
        self.report_start.setText(f"01.01.{date.today().year}")
        self.report_end.setText(date.today().strftime("%d.%m.%Y"))
        self.ren_type.addItems(["Tüm Türler"] + POLICY_TYPES)
        self.quote_type_filter.addItems(["Tüm Türler"] + POLICY_TYPES)
        self.quote_status_filter.addItems(["Tümü"] + QUOTE_STATUSES)
        self.commission_status.addItems(["Tümü", "Kontrol Edilmeli", "Hak Edildi", "Ödendi", "İptal"])
        self.ren_scope = "90"
        self._ren_rows = []
        for key in ("90", "expired", "7", "30", "60"):
            getattr(self, "scope" + key).clicked.connect(lambda checked, k=key: self._set_ren_scope(k))
        self.ren_search.textChanged.connect(self.refresh_renewals_page)
        self.ren_type.currentTextChanged.connect(self.refresh_renewals_page)
        self.ren_done.toggled.connect(self.refresh_renewals_page)
        self.ren_tree.itemSelectionChanged.connect(self._render_ren_detail)
        self.ren_tree.cellDoubleClicked.connect(self.ren_renew)
        self.policy_search.textChanged.connect(self.refresh_policies)
        self.client_search.textChanged.connect(self.refresh_clients)
        self.payment_search.textChanged.connect(self.refresh_payments)
        self.quote_search.textChanged.connect(self.refresh_quotes)
        self.quote_status_filter.currentTextChanged.connect(self.refresh_quotes)
        self.quote_type_filter.currentTextChanged.connect(self.refresh_quotes)
        self.commission_status.currentTextChanged.connect(self.refresh_commissions)
        self.commission_search.textChanged.connect(self.refresh_commissions)
        self.client_tree.cellDoubleClicked.connect(self._edit_tree_client)
        for table in (self.dashboard_tree, self.policy_tree):
            table.cellDoubleClicked.connect(lambda row, col, t=table: self._edit_tree_policy(t))

        actions = {
            self.dashClient: self.open_client_dialog,
            self.newClient: self.open_client_dialog,
            self.dashPolicy: self.open_policy_dialog,
            self.newPolicy: self.open_policy_dialog,
            self.deletePolicy: lambda: self.delete_selected_policy(self.policy_tree),
            self.addPayment: self.open_payment_dialog,
            self.newPayment: self.open_payment_dialog,
            self.clientPolicies: self.show_client_policies,
            self.deleteClient: self.delete_selected_client,
            self.exportRen: self.export_renewals_csv,
            self.renLost: self.ren_mark_lost,
            self.renew: self.ren_renew,
            self.detailRenew: self.ren_renew,
            self.detailLost: self.ren_mark_lost,
            self.detailRestore: self.restore_renewal,
            self.detailCopy: self.copy_phone,
            self.newQuote: self.open_quote_dialog,
            self.editQuote: self.edit_selected_quote,
            self.quoteStatus: self.change_quote_status,
            self.convertQuote: self.convert_selected_quote,
            self.confirmCommission: self.confirm_selected_commission,
            self.paidCommission: self.mark_selected_commission_paid,
            self.reportButton: self.refresh_reports,
            self.exportReport: self.export_report_csv,
            self.newCompany: self.open_company_dialog,
            self.editCompany: self.edit_selected_company,
            self.newRule: self.open_commission_rule_dialog,
            self.backupButton: self.backup_now,
        }
        for button, callback in actions.items():
            button.clicked.connect(lambda checked, fn=callback: fn())

        for table in self.findChildren(QTableWidget):
            table.verticalHeader().setDefaultSectionSize(32)
            table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
            table.horizontalHeader().setMinimumSectionSize(48)
            table.setWordWrap(False)
            table.setTextElideMode(Qt.ElideRight)
            table.viewport().installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Resize and isinstance(obj.parent(), QTableWidget):
            table = obj.parent()
            # Alana sığmayan sütunlar için yatay kaydırmaya izin ver.
            header = table.horizontalHeader()
            if obj is table.viewport():
                minima = [
                    max(
                        52,
                        header.fontMetrics().horizontalAdvance(table.horizontalHeaderItem(i).text()) + 10,
                    )
                    for i in range(table.columnCount())
                ]
                for i in range(table.columnCount()):
                    if table.horizontalHeaderItem(i).text() in {
                        "Başlangıç",
                        "Bitiş",
                        "Tarih",
                        "Geçerlilik",
                        "Teklif Tarihi",
                        "Ödeme Tarihi",
                    }:
                        minima[i] = max(minima[i], table.fontMetrics().horizontalAdvance("00.00.0000") + 14)
                widths = [max(m, min(table.sizeHintForColumn(i) + 6, 200)) for i, m in enumerate(minima)]
                # Geniş alanı eşit böl, dar alanda sadece esnek boşlukları azalt.
                available = max(0, obj.width() - sum(minima))
                flexible = sum(widths) - sum(minima)
                if flexible > available:
                    widths = [m + (w - m) * available // flexible for w, m in zip(widths, minima)]
                extra = max(0, obj.width() - sum(widths))
                header.setSectionResizeMode(QHeaderView.Interactive)
                for i, width in enumerate(widths):
                    table.setColumnWidth(i, width + extra // len(widths) + (i < extra % len(widths)))
        return False

    def show_page(self, index):
        self.stack.setCurrentIndex(index)
        self.nav_buttons[index].setChecked(True)
        if self.stack.currentWidget() is self.settingsPage:
            self.refresh_settings()

    def refresh_all(self):
        self.refresh_stats()
        self.refresh_dashboard_table()
        self.refresh_dashboard_renewals()
        self.refresh_donut()
        self.refresh_policies(self.policy_search.text())
        self.refresh_clients(self.client_search.text())
        self.refresh_renewals_page()
        self.refresh_quotes()
        self.refresh_payments(self.payment_search.text())
        self.refresh_commissions()
        self.refresh_reports()
        self.refresh_settings()

    def refresh_stats(self):
        s = self.db.stats()
        self.active.setText(f"{s['active']:,}".replace(",", "."))
        self.clients.setText(f"{s['clients']:,}".replace(",", "."))
        self.due.setText(f"{s['due']:,}".replace(",", "."))
        self.premium.setText(money(s["premium"]))

    def refresh_dashboard_renewals(self):
        while self.rem_body.count():
            widget = self.rem_body.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
        rows = self.db.renewals(days=60, limit=5)
        if not rows:
            hint = QLabel("Önümüzdeki 60 günde yenilenecek poliçe yok.")
            hint.setStyleSheet(f"color:{MUTED}")
            hint.setWordWrap(True)
            self.rem_body.addWidget(hint)
        for r in rows:
            left = (date.fromisoformat(r["end_date"]) - date.today()).days
            color = RED if left < 0 else (ORANGE if left <= 7 else GOLD)
            item = QWidget()
            line = QHBoxLayout(item)
            line.setContentsMargins(0, 3, 0, 3)
            for text, fg, stretch in [
                ("▦", GREEN, 0),
                (fmt_date(r["end_date"]), TEXT, 0),
                (f"{r['type']} ({r['client_name']})", MUTED, 1),
                (days_text(left), color, 0),
            ]:
                label = QLabel()
                label.setTextFormat(Qt.PlainText)
                label.setText(text)
                label.setToolTip(text)
                label.setStyleSheet(
                    f"color:{fg}; font-size:12px; font-weight:{'normal' if stretch else 'bold'}"
                )
                if stretch:
                    label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
                line.addWidget(label, stretch)
            self.rem_body.addWidget(item)

    def refresh_donut(self):
        s = self.db.stats()
        total = float(s["premium"] or 0)
        com = float(s["commission"] or 0)
        com_pct = max(0, min(100, 100 * com / total)) if total > 0 else 0
        net_pct = 100 - com_pct if total > 0 else 0
        self.netPct.setText(f"{net_pct:.0f}%")
        self.comPct.setText(f"{com_pct:.0f}%")
        pix = QPixmap(280, 280)
        pix.setDevicePixelRatio(2)
        pix.fill(Qt.transparent)
        painter = QPainter(pix)
        painter.setRenderHint(QPainter.Antialiasing)
        ring = QRectF(13, 13, 114, 114)
        painter.setPen(QPen(QColor(GREEN_DIM if total > 0 else "#25382f"), 15))
        painter.drawEllipse(ring)
        painter.setPen(QPen(QColor(GREEN), 15, Qt.SolidLine, Qt.FlatCap))
        painter.drawArc(ring, 90 * 16, -round(net_pct * 3.6 * 16))
        font = QFont(FONT, 10, QFont.Bold)
        font.setPixelSize(12)
        painter.setFont(font)
        while painter.fontMetrics().horizontalAdvance(money(total)) > 95 and font.pixelSize() > 7:
            font.setPixelSize(font.pixelSize() - 1)
            painter.setFont(font)
        painter.setPen(QColor(TEXT))
        painter.drawText(QRectF(0, 51, 140, 20), Qt.AlignCenter, money(total))
        font.setPixelSize(11)
        font.setBold(False)
        painter.setFont(font)
        painter.setPen(QColor(MUTED))
        painter.drawText(QRectF(0, 70, 140, 18), Qt.AlignCenter, "Toplam Prim")
        painter.end()
        self.donut.setPixmap(pix)
        self.donut.setAlignment(Qt.AlignCenter)
        self.donut.setToolTip(money(total))

    def _set_ren_scope(self, scope):
        self.ren_scope = scope
        self.refresh_renewals_page()

    def refresh_renewals_page(self, *_):
        tree = self.ren_tree
        selected = selected_id(tree)
        ptype = self.ren_type.currentText() if self.ren_type.currentIndex() > 0 else ""
        rows = self.db.renewal_list(
            self.ren_search.text().strip(), ptype, self.ren_scope, self.ren_done.isChecked()
        )
        self._ren_rows = rows
        with QSignalBlocker(tree):
            tree.setRowCount(0)
            for i, r in enumerate(rows):
                st = r["renewal_status"]
                if st == 0:
                    priority, tag, days = urgency(r["end_date"])
                    status, remaining = "● " + priority, days_text(days)
                else:
                    status, remaining, tag = (
                        ("✓ Yenilendi" if st == 1 else "✕ Yenilenmedi"),
                        "",
                        "yenilendi",
                    )
                add_row(
                    tree,
                    (
                        status,
                        r["policy_no"],
                        r["client_name"],
                        r["company_name"],
                        r["type"],
                        fmt_date(r["end_date"]),
                        remaining,
                        money(r["premium"]),
                    ),
                    r["id"],
                    tag,
                )
                if r["id"] == selected:
                    tree.selectRow(i)
        self.ren_count.setText(f"{len(rows)} poliçe listeleniyor")
        counts = self.db.renewal_counts()
        self.expired.setText(str(counts["expired"]))
        self.w7.setText(str(counts["w7"]))
        self.w30.setText(str(counts["w30"]))
        self.risk.setText(money(counts["risk"]))
        decided = counts["renewed"] + counts["lost"]
        self.rate.setText(f"%{counts['renewed']/decided*100:.0f}" if decided else "—")
        self._render_ren_detail()

    def _render_ren_detail(self):
        pid = selected_id(self.ren_tree)
        r = next((row for row in self._ren_rows if row["id"] == pid), None)
        self.detailHint.setVisible(r is None)
        self.details.setVisible(r is not None)
        if r is None:
            return
        st = r["renewal_status"]
        priority, tag, days = urgency(r["end_date"])
        badge = (
            f"{priority} · {days_text(days)}" if st == 0 else ("Yenilendi" if st == 1 else "Yenilenmedi")
        )
        self.detailStatus.setStyleSheet(
            f"background:{COLORS.get(tag,MUTED)};color:#04150e;font-weight:bold;padding:3px;"
        )
        for label, text in [
            (self.detailName, r["client_name"]),
            (self.detailStatus, badge),
            (self.detailPhone, "Telefon: " + (r["client_phone"] or "—")),
            (self.detailEmail, "E-posta: " + (r["client_email"] or "—")),
            (self.detailNumber, r["policy_no"]),
            (self.detailCompany, r["company_name"]),
            (self.detailType, r["type"]),
            (self.detailPremium, money(r["premium"])),
            (
                self.detailCommission,
                f"{money(r['premium']*r['commission_rate']/100)} (%{r['commission_rate']:g})",
            ),
            (self.detailStart, fmt_date(r["start_date"])),
            (self.detailEnd, fmt_date(r["end_date"])),
        ]:
            label.setText(text)
            label.setToolTip(text)
        self.detailRenew.setVisible(st == 0)
        self.detailLost.setVisible(st == 0)
        self.detailRestore.setVisible(st != 0)
        self.detailCopy.setVisible(bool(r["client_phone"]))

    def restore_renewal(self):
        pid = self._ren_selected()
        if pid is not None:
            self._ren_set_status(pid, 0)

    def copy_phone(self):
        pid = selected_id(self.ren_tree)
        for row in self._ren_rows:
            if row["id"] == pid and row["client_phone"]:
                QApplication.clipboard().setText(row["client_phone"])
                QMessageBox.information(self, "Kopyalandı", "Bilgi panoya kopyalandı.")
                return

    def refresh_dashboard_table(self):
        tree = self.dashboard_tree
        tree.setRowCount(0)
        for r in self.db.policies(limit=9):
            label, tag = status_of(r["end_date"], r["renewal_status"])
            add_row(
                tree,
                (
                    r["policy_no"],
                    r["client_name"],
                    r["type"],
                    r["company_name"],
                    money(r["premium"]),
                    fmt_date(r["end_date"]),
                    label,
                ),
                r["id"],
                tag,
            )

    def refresh_policies(self, search=""):
        tree = self.policy_tree
        tree.setRowCount(0)
        for r in self.db.policies(search):
            label, tag = status_of(r["end_date"], r["renewal_status"])
            balance = max(0, float(r["premium"]) - float(r["paid_amount"]))
            add_row(
                tree,
                (
                    r["policy_no"],
                    r["client_name"],
                    r["company_name"],
                    r["type"],
                    money(r["premium"]),
                    money(r["paid_amount"]),
                    money(balance),
                    fmt_date(r["start_date"]),
                    fmt_date(r["end_date"]),
                    label,
                ),
                r["id"],
                tag,
            )

    def _edit_tree_policy(self, tree):
        selection = selected_id(tree)
        if selection is not None:
            self.open_policy_dialog(selection)

    def delete_selected_policy(self, tree):
        selection = selected_id(tree)
        if selection is None:
            QMessageBox.information(self, "Seçim yok", "Silmek için listeden bir poliçe seçin.")
            return
        pid = selection
        if not confirm(self, "Poliçeyi sil", "Seçili poliçe silinsin mi? Bu işlem geri alınamaz."):
            return
        try:
            self.db.delete_policy(pid)
        except ValueError as exc:
            QMessageBox.warning(self, "Kayıt korunuyor", str(exc))
            return
        self.refresh_all()

    def refresh_clients(self, search=""):
        tree = self.client_tree
        tree.setRowCount(0)
        for r in self.db.clients(search):
            add_row(
                tree,
                (
                    r["name"],
                    r["phone"] or "",
                    r["email"] or "",
                    r["policy_count"],
                    r["address"] or "",
                    r["note"] or "",
                ),
                r["id"],
            )

    def _edit_tree_client(self):
        selection = selected_id(self.client_tree)
        if selection is not None:
            self.open_client_dialog(selection)

    def delete_selected_client(self):
        selection = selected_id(self.client_tree)
        if selection is None:
            QMessageBox.information(self, "Seçim yok", "Silmek için bir müşteri seçin.")
            return
        if not confirm(self, "Müşteriyi sil", "Seçili müşteri silinsin mi?"):
            return
        try:
            self.db.delete_client(selection)
        except ValueError as exc:
            QMessageBox.warning(self, "Müşteri silinemedi", str(exc))
            return
        self.refresh_all()

    def show_client_policies(self):
        selection = selected_id(self.client_tree)
        if selection is None:
            QMessageBox.information(self, "Seçim yok", "Önce bir müşteri seçin.")
            return
        client = self.db.get_client(selection)
        rows = self.db.client_policy_summary(selection)
        lines = [f"Müşteri: {client['name']}", "", "Poliçeler:"]
        if not rows:
            lines.append("Bu müşteriye ait poliçe bulunmuyor.")
        for r in rows:
            label, _ = status_of(r["end_date"], r["renewal_status"])
            lines.append(
                f"{r['policy_no']} | {r['type']} | {r['company_name']} | {money(r['premium'])} | {label}"
            )
        QMessageBox.information(self, "Müşteri Poliçeleri", "\n".join(lines))

    def _ren_selected(self):
        selection = selected_id(self.ren_tree)
        if selection is None:
            QMessageBox.information(self, "Seçim yok", "Önce listeden bir poliçe seçin.")
            return None
        return selection

    def ren_renew(self):
        pid = self._ren_selected()
        if pid is None:
            return
        p = self.db.get_policy(pid)
        if not p or p["renewal_status"] != 0:
            QMessageBox.information(self, "Bilgi", "Bu poliçe için yenileme işlemi zaten tamamlanmış.")
            return
        self.open_policy_dialog(renew_from=pid)

    def ren_mark_lost(self):
        pid = self._ren_selected()
        if pid is not None:
            self._ren_set_status(pid, 2)

    def _ren_set_status(self, pid, status):
        if status == 2 and not confirm(
            self, "Yenilenmeyecek", "Bu poliçe yenilenmedi olarak işaretlensin mi?"
        ):
            return
        self.db.set_renewal_status(pid, status)
        self.refresh_all()

    def export_renewals_csv(self):
        if not self._ren_rows:
            QMessageBox.information(self, "Boş liste", "Dışa aktarılacak kayıt yok.")
            return
        path = QFileDialog.getSaveFileName(
            self, "CSV Dışa Aktar", f"yenilemeler_{date.today():%d%m%Y}.csv", "CSV dosyası (*.csv)"
        )[0]
        if not path:
            return
        if not os.path.splitext(path)[1]:
            path += ".csv"
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f, delimiter=";")
            writer.writerow(
                [
                    "Poliçe No",
                    "Müşteri",
                    "Telefon",
                    "E-posta",
                    "Şirket",
                    "Tür",
                    "Prim",
                    "Başlangıç",
                    "Bitiş",
                    "Durum",
                ]
            )
            for r in self._ren_rows:
                state = {0: "Bekliyor", 1: "Yenilendi", 2: "Yenilenmedi"}[r["renewal_status"]]
                writer.writerow(
                    [
                        r["policy_no"],
                        r["client_name"],
                        r["client_phone"] or "",
                        r["client_email"] or "",
                        r["company_name"],
                        r["type"],
                        r["premium"],
                        fmt_date(r["start_date"]),
                        fmt_date(r["end_date"]),
                        state,
                    ]
                )
        QMessageBox.information(self, "Tamamlandı", f"{len(self._ren_rows)} kayıt dışa aktarıldı.")

    def refresh_quotes(self):
        tree = self.quote_tree
        tree.setRowCount(0)
        for r in self.db.quotes(
            self.quote_search.text().strip(),
            self.quote_status_filter.currentText(),
            self.quote_type_filter.currentText(),
        ):
            tag = (
                "odendi"
                if r["status"] == "Kabul Edildi"
                else ("hata" if r["status"] in ("Reddedildi", "Süresi Doldu") else "bekliyor")
            )
            add_row(
                tree,
                (
                    r["client_name"],
                    r["company_name"],
                    r["type"],
                    money(r["premium"]),
                    (r["coverage"] or "")[:48],
                    r["installments"] or "—",
                    fmt_date(r["quote_date"]),
                    fmt_date(r["valid_until"]),
                    r["status"],
                ),
                r["id"],
                tag,
            )

    def _selected_quote_id(self):
        selection = selected_id(self.quote_tree)
        if selection is None:
            QMessageBox.information(self, "Seçim yok", "Önce bir teklif seçin.")
            return None
        return selection

    def open_quote_dialog(self, quote_id=None):
        clients = self.db.clients()
        companies = self.db.companies(active_only=True)
        if not clients:
            QMessageBox.information(self, "Müşteri yok", "Teklif oluşturmak için önce müşteri ekleyin.")
            return
        if not companies:
            QMessageBox.information(self, "Şirket yok", "Önce Ayarlar bölümünden sigorta şirketi ekleyin.")
            return
        quote = self.db.get_quote(quote_id) if quote_id else None
        dlg = FormDialog(self, "Quote", "Teklifi Düzenle" if quote else "Yeni Teklif")
        client_map = combo_map(clients, lambda r: f"{r['name']}  [#{r['id']}]")
        company_map = combo_map(companies, lambda r: r["name"])
        current_client = next((k for k, v in client_map.items() if quote and v == quote["client_id"]), "")
        current_company = next(
            (k for k, v in company_map.items() if quote and v == quote["company_id"]), companies[0]["name"]
        )
        dlg.fill_combo(dlg.field_client_var, list(client_map), current_client)
        dlg.fill_combo(dlg.field_company_var, list(company_map), current_company)
        dlg.fill_combo(dlg.field_type_var, POLICY_TYPES, quote["type"] if quote else POLICY_TYPES[0])
        dlg.field_premium_var.setText((f"{quote['premium']:g}" if quote else "") or "")
        dlg.field_coverage.setPlainText((quote["coverage"] if quote else "") or "")
        dlg.field_installments_var.setText((quote["installments"] if quote else "Peşin") or "")
        dlg.field_quote_date_var.setText(
            (fmt_date(quote["quote_date"]) if quote else date.today().strftime("%d.%m.%Y")) or ""
        )
        dlg.field_valid_var.setText(
            (fmt_date(quote["valid_until"]) if quote and quote["valid_until"] else "") or ""
        )
        dlg.fill_combo(dlg.field_status_var, QUOTE_STATUSES, quote["status"] if quote else "Bekliyor")
        dlg.field_notes.setPlainText((quote["notes"] if quote else "") or "")

        def save():
            try:
                if (
                    dlg.field_client_var.currentText() not in client_map
                    or dlg.field_company_var.currentText() not in company_map
                ):
                    raise ValueError("Müşteri ve sigorta şirketi seçilmelidir.")
                premium = parse_number(dlg.field_premium_var.text(), "Teklif tutarı")
                if premium <= 0:
                    raise ValueError("Teklif tutarı sıfırdan büyük olmalı.")
                qdate = parse_date(dlg.field_quote_date_var.text(), "Teklif tarihi")
                valid = (
                    parse_date(dlg.field_valid_var.text(), "Geçerlilik tarihi")
                    if dlg.field_valid_var.text().strip()
                    else None
                )
                if valid and valid < qdate:
                    raise ValueError("Geçerlilik tarihi teklif tarihinden önce olamaz.")
                self.db.save_quote(
                    quote_id,
                    client_map[dlg.field_client_var.currentText()],
                    company_map[dlg.field_company_var.currentText()],
                    dlg.field_type_var.currentText(),
                    premium,
                    dlg.field_coverage.toPlainText().strip(),
                    dlg.field_installments_var.text().strip(),
                    qdate,
                    valid,
                    dlg.field_status_var.currentText(),
                    dlg.field_notes.toPlainText().strip(),
                )
            except (ValueError, sqlite3.IntegrityError) as exc:
                QMessageBox.critical(dlg, "Teklif kaydedilemedi", str(exc))
                return
            dlg.accept()
            self.refresh_all()

        dlg.run(save)

    def edit_selected_quote(self):
        qid = self._selected_quote_id()
        if qid is not None:
            q = self.db.get_quote(qid)
            if q["converted_policy_id"]:
                QMessageBox.information(self, "Bilgi", "Poliçeye dönüştürülmüş teklif düzenlenemez.")
                return
            self.open_quote_dialog(qid)

    def change_quote_status(self):
        qid = self._selected_quote_id()
        if qid is None:
            return
        q = self.db.get_quote(qid)
        if q["converted_policy_id"]:
            QMessageBox.information(self, "Bilgi", "Poliçeye dönüştürülmüş teklifin durumu değiştirilemez.")
            return
        dlg = FormDialog(self, "QuoteStatus", "Teklif Durumunu Değiştir")
        dlg.fill_combo(dlg.field_status, QUOTE_STATUSES, q["status"])

        def save():
            self.db.set_quote_status(qid, dlg.field_status.currentText())
            dlg.accept()
            self.refresh_all()

        dlg.run(save)

    def convert_selected_quote(self):
        qid = self._selected_quote_id()
        if qid is None:
            return
        q = self.db.get_quote(qid)
        if q["converted_policy_id"]:
            QMessageBox.information(self, "Bilgi", "Bu teklif zaten poliçeye dönüştürülmüş.")
            return
        if q["status"] in ("Reddedildi", "Süresi Doldu"):
            QMessageBox.warning(
                self, "Teklif uygun değil", "Reddedilmiş veya süresi dolmuş teklif poliçeye dönüştürülemez."
            )
            return
        company_rate = self.db.commission_rule(q["company_id"], q["type"])
        dlg = FormDialog(self, "Conversion", "Tekliften Poliçe Oluştur")
        dlg.field_no_var.setText((self.db.next_policy_no()) or "")
        today = date.today()
        dlg.field_start_var.setText((today.strftime("%d.%m.%Y")) or "")
        dlg.field_end_var.setText((add_year(today).strftime("%d.%m.%Y")) or "")
        dlg.field_rate_var.setText((str(company_rate if company_rate is not None else 0)) or "")
        dlg.infoLabel.setText(
            f"Müşteri: {self.db.get_client(q['client_id'])['name']}  |  Şirket: {self.db.get_company(q['company_id'])['name']}  |  Teklif: {money(q['premium'])}"
        )

        def save():
            try:
                policy_no = dlg.field_no_var.text().strip()
                if not policy_no:
                    raise ValueError("Poliçe numarası boş olamaz.")
                start = parse_date(dlg.field_start_var.text(), "Başlangıç tarihi")
                end = parse_date(dlg.field_end_var.text(), "Bitiş tarihi")
                if end <= start:
                    raise ValueError("Bitiş tarihi başlangıç tarihinden sonra olmalı.")
                rate = parse_number(dlg.field_rate_var.text() or "0", "Komisyon oranı")
                if not 0 <= rate <= 100:
                    raise ValueError("Komisyon oranı 0 ile 100 arasında olmalı.")
                self.db.convert_quote_to_policy(qid, policy_no, start, end, rate)
            except (ValueError, sqlite3.IntegrityError) as exc:
                QMessageBox.critical(dlg, "Poliçe oluşturulamadı", str(exc))
                return
            dlg.accept()
            QMessageBox.information(
                self,
                "Tamamlandı",
                "Teklif poliçe kaydına dönüştürüldü. Resmî poliçe numarası ve düzenleme işlemi ilgili sigorta şirketi sisteminde tamamlanmalıdır.",
            )
            self.refresh_all()

        dlg.run(save)

    def refresh_payments(self, search=""):
        tree = self.payment_tree
        tree.setRowCount(0)
        for r in self.db.payments(search):
            add_row(
                tree,
                (
                    fmt_date(r["payment_date"]),
                    r["policy_no"],
                    r["client_name"],
                    r["company_name"],
                    money(r["amount"]),
                    r["method"],
                    r["channel"],
                    r["note"] or "",
                ),
            )

    def open_payment_dialog(self):
        policies = self.db.policy_options()
        if not policies:
            QMessageBox.information(self, "Poliçe yok", "Ödeme kaydetmek için önce poliçe oluşturun.")
            return
        dlg = FormDialog(self, "Payment", "Yeni Ödeme Kaydı")
        pmap = {
            f"{p['policy_no']} | {p['client_name']} | Prim {money(p['premium'])}": p["id"] for p in policies
        }
        dlg.fill_combo(dlg.field_policy_var, list(pmap))
        dlg.field_amount_var.clear()
        dlg.field_date_var.setText((date.today().strftime("%d.%m.%Y")) or "")
        dlg.fill_combo(dlg.field_method_var, PAYMENT_METHODS, PAYMENT_METHODS[1])
        dlg.fill_combo(dlg.field_channel_var, PAYMENT_CHANNELS, PAYMENT_CHANNELS[0])
        dlg.field_note_var.clear()

        def update_balance(*_):
            pid = pmap.get(dlg.field_policy_var.currentText())
            if pid:
                dlg.infoLabel.setText(f"Kalan borç: {money(self.db.policy_balance(pid))}")

        dlg.field_policy_var.currentTextChanged.connect(update_balance)
        update_balance()

        def save():
            try:
                pid = pmap.get(dlg.field_policy_var.currentText())
                if not pid:
                    raise ValueError("Bir poliçe seçin.")
                amount = parse_number(dlg.field_amount_var.text(), "Ödeme tutarı")
                pdate = parse_date(dlg.field_date_var.text(), "Ödeme tarihi")
                if datetime.strptime(pdate, "%Y-%m-%d").date() > date.today():
                    raise ValueError("Ödeme tarihi gelecekte olamaz.")
                self.db.add_payment(
                    pid,
                    amount,
                    pdate,
                    dlg.field_method_var.currentText(),
                    dlg.field_channel_var.currentText(),
                    dlg.field_note_var.text().strip(),
                )
            except ValueError as exc:
                QMessageBox.critical(dlg, "Ödeme kaydedilemedi", str(exc))
                return
            dlg.accept()
            self.refresh_all()

        dlg.run(save)

    def refresh_commissions(self):
        tree = self.commission_tree
        tree.setRowCount(0)
        for r in self.db.commissions(
            self.commission_search.text().strip(), self.commission_status.currentText()
        ):
            tag = (
                "odendi"
                if r["status"] in ("Ödendi", "Hak Edildi")
                else ("hata" if r["status"] == "İptal" else "bekliyor")
            )
            add_row(
                tree,
                (
                    r["policy_no"],
                    r["client_name"],
                    r["company_name"],
                    r["type"],
                    money(r["basis_amount"]),
                    f"%{r['rate']:g}",
                    money(r["amount"]),
                    r["status"],
                    fmt_date(r["paid_date"]) if r["paid_date"] else "—",
                ),
                r["id"],
                tag,
            )
        totals = self.db.commission_totals()
        self.commission_totals_label.setText(
            f"Onaylı komisyon: {money(totals['total'])}     Ödenen: {money(totals['paid'])}     Hak edildi, bekleyen: {money(totals['outstanding'])}     Kontrol edilmeli: {money(totals['review'])}"
        )

    def confirm_selected_commission(self):
        selection = selected_id(self.commission_tree)
        if selection is None:
            QMessageBox.information(self, "Seçim yok", "Önce bir komisyon kaydı seçin.")
            return
        commission_id = selection
        row = self.db.conn.execute("SELECT status FROM commissions WHERE id=?", (commission_id,)).fetchone()
        if not row or row["status"] != "Kontrol Edilmeli":
            QMessageBox.information(self, "Bilgi", "Seçilen kayıt kontrol bekleyen bir komisyon değil.")
            return
        if not confirm(
            self,
            "Komisyonu onayla",
            "Şirket/acente sözleşmesindeki oranı kontrol ettiğinizi ve bu komisyonun hak edildiğini onaylıyor musunuz?",
        ):
            return
        self.db.confirm_commission(commission_id)
        self.refresh_all()

    def mark_selected_commission_paid(self):
        selection = selected_id(self.commission_tree)
        if selection is None:
            QMessageBox.information(self, "Seçim yok", "Önce bir komisyon kaydı seçin.")
            return
        row = self.db.conn.execute("SELECT status FROM commissions WHERE id=?", (selection,)).fetchone()
        if not row or row["status"] == "Ödendi":
            QMessageBox.information(self, "Bilgi", "Seçili komisyon zaten ödendi olarak işaretli.")
            return
        if not confirm(self, "Komisyon ödemesi", "Seçili komisyon acenteye ödendi olarak işaretlensin mi?"):
            return
        try:
            self.db.mark_commission_paid(selection, date.today().isoformat())
        except ValueError as exc:
            QMessageBox.warning(self, "Komisyon onayı gerekli", str(exc))
            return
        self.refresh_all()

    def _report_range(self):
        start = (
            parse_date(self.report_start.text(), "Başlangıç tarihi")
            if self.report_start.text().strip()
            else None
        )
        end = parse_date(self.report_end.text(), "Bitiş tarihi") if self.report_end.text().strip() else None
        if start and end and end < start:
            raise ValueError("Bitiş tarihi başlangıç tarihinden önce olamaz.")
        return start, end

    def refresh_reports(self):
        try:
            start, end = self._report_range()
            report = self.db.report_summary(start, end)
        except ValueError as exc:
            QMessageBox.critical(self, "Tarih hatası", str(exc))
            return
        p = report["policy"]
        pm = report["payments"]
        cm = report["commissions"]
        self.report_summary_label.setText(
            f"Poliçe sayısı: {p['count']}     Toplam prim: {money(p['premium'])}\n"
            f"Tahsil edilen: {money(pm['paid'])}     Komisyon toplamı: {money(cm['total'])}     Ödenen komisyon: {money(cm['paid'])}"
        )
        self.report_type_tree.setRowCount(0)
        for r in report["by_type"]:
            add_row(self.report_type_tree, (r["label"], r["count"], money(r["premium"])))
        self.report_company_tree.setRowCount(0)
        for r in report["by_company"]:
            add_row(self.report_company_tree, (r["label"], r["count"], money(r["premium"])))

    def export_report_csv(self):
        try:
            start, end = self._report_range()
            report = self.db.report_summary(start, end)
        except ValueError as exc:
            QMessageBox.critical(self, "Tarih hatası", str(exc))
            return
        path = QFileDialog.getSaveFileName(
            self, "CSV Dışa Aktar", "sigortapro_rapor.csv", "CSV dosyası (*.csv)"
        )[0]
        if not path:
            return
        if not os.path.splitext(path)[1]:
            path += ".csv"
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f, delimiter=";")
            writer.writerow(["Rapor", "Değer"])
            writer.writerow(["Poliçe sayısı", report["policy"]["count"]])
            writer.writerow(["Toplam prim", report["policy"]["premium"]])
            writer.writerow(["Tahsil edilen", report["payments"]["paid"]])
            writer.writerow(["Komisyon toplamı", report["commissions"]["total"]])
            writer.writerow(["Ödenen komisyon", report["commissions"]["paid"]])
            writer.writerow([])
            writer.writerow(["Sigorta Türü", "Poliçe", "Prim"])
            for r in report["by_type"]:
                writer.writerow([r["label"], r["count"], r["premium"]])
            writer.writerow([])
            writer.writerow(["Sigorta Şirketi", "Poliçe", "Prim"])
            for r in report["by_company"]:
                writer.writerow([r["label"], r["count"], r["premium"]])
        QMessageBox.information(self, "Tamamlandı", "Rapor CSV dosyası olarak dışa aktarıldı.")

    def refresh_settings(self):
        self.company_tree.setRowCount(0)
        for r in self.db.companies():
            add_row(
                self.company_tree,
                (r["name"], "Aktif" if r["active"] else "Pasif", r["note"] or ""),
                r["id"],
            )
        self.rule_tree.setRowCount(0)
        for r in self.db.commission_rules():
            add_row(self.rule_tree, (r["company_name"], r["policy_type"], f"%{r['rate']:g}"))

    def open_company_dialog(self, company_id=None):
        company = self.db.get_company(company_id) if company_id else None
        dlg = FormDialog(self, "Company", "Şirketi Düzenle" if company else "Yeni Sigorta Şirketi")
        dlg.field_name.setText((company["name"] if company else "") or "")
        dlg.field_note.setText((company["note"] if company else "") or "")

        def save():
            if not dlg.field_name.text().strip():
                QMessageBox.critical(dlg, "Eksik bilgi", "Şirket adı boş olamaz.")
                return
            try:
                self.db.save_company(
                    company_id, dlg.field_name.text().strip(), dlg.field_note.text().strip()
                )
            except sqlite3.IntegrityError:
                QMessageBox.critical(dlg, "Kayıt mevcut", "Bu şirket zaten kayıtlı.")
                return
            dlg.accept()
            self.refresh_all()

        dlg.run(save)

    def edit_selected_company(self):
        selection = selected_id(self.company_tree)
        if selection is None:
            QMessageBox.information(self, "Seçim yok", "Önce bir şirket seçin.")
            return
        self.open_company_dialog(selection)

    def open_commission_rule_dialog(self):
        companies = self.db.companies(active_only=True)
        if not companies:
            QMessageBox.information(self, "Şirket yok", "Önce sigorta şirketi ekleyin.")
            return
        dlg = FormDialog(self, "CommissionRule", "Komisyon Oranı Tanımla")
        cmap = combo_map(companies, lambda r: r["name"])
        dlg.fill_combo(dlg.field_company_var, list(cmap), companies[0]["name"])
        dlg.fill_combo(dlg.field_type_var, POLICY_TYPES, POLICY_TYPES[0])
        dlg.field_rate_var.clear()

        def save():
            try:
                rate = parse_number(dlg.field_rate_var.text(), "Komisyon oranı")
                if not 0 <= rate <= 100:
                    raise ValueError("Komisyon oranı 0 ile 100 arasında olmalı.")
                self.db.save_commission_rule(
                    cmap[dlg.field_company_var.currentText()], dlg.field_type_var.currentText(), rate
                )
            except (ValueError, sqlite3.Error) as exc:
                QMessageBox.critical(dlg, "Kaydedilemedi", str(exc))
                return
            dlg.accept()
            self.refresh_settings()

        dlg.run(save)

    def backup_now(self):
        try:
            self.db.conn.commit()
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            target = os.path.join(
                os.path.dirname(os.path.abspath(self.db.path)), f"sigorta_yedek_{stamp}.db"
            )
            backup = sqlite3.connect(target)
            self.db.conn.backup(backup)
            backup.close()
            QMessageBox.information(self, "Yedekleme tamamlandı", f"Veritabanı yedeklendi:\n{target}")
        except sqlite3.Error as exc:
            QMessageBox.critical(self, "Yedekleme hatası", str(exc))

    def open_client_dialog(self, client_id=None):
        client = self.db.get_client(client_id) if client_id else None
        dlg = FormDialog(self, "Client", "Müşteriyi Düzenle" if client else "Yeni Müşteri")

        def valid_name(value):
            allowed_punctuation = " -'’."
            return all(char.isalpha() or char.isspace() or char in allowed_punctuation for char in value)

        def valid_phone(value):
            allowed_formatting = " +()-"
            return all(char.isdigit() or char in allowed_formatting for char in value)

        dlg.field_name.setText(client["name"] if client else "")
        dlg.field_name.setValidator(InputValidator(valid_name, dlg.field_name))
        dlg.field_phone.setText((client["phone"] or "") if client else "")
        dlg.field_phone.setValidator(InputValidator(valid_phone, dlg.field_phone))
        dlg.field_email.setText((client["email"] or "") if client else "")
        dlg.field_address.setText((client["address"] or "") if client else "")
        dlg.field_note.setText((client["note"] or "") if client else "")

        def save():
            name_value = dlg.field_name.text().strip()
            phone_value = dlg.field_phone.text().strip()

            if not name_value:
                QMessageBox.critical(dlg, "Eksik bilgi", "Ad Soyad boş olamaz.")
                return
            if not any(char.isalpha() for char in name_value) or not valid_name(name_value):
                QMessageBox.critical(
                    dlg,
                    "Geçersiz ad",
                    "Ad Soyad yalnızca harf, boşluk, kısa çizgi, kesme işareti ve nokta içerebilir.",
                )
                return
            if not valid_phone(phone_value):
                QMessageBox.critical(
                    dlg,
                    "Geçersiz telefon",
                    "Telefon alanına yalnızca rakam ve + ( ) - gibi telefon biçimlendirme karakterleri girebilirsiniz.",
                )
                return

            self.db.save_client(
                client_id,
                name_value,
                phone_value,
                dlg.field_email.text().strip(),
                dlg.field_note.text().strip(),
                dlg.field_address.text().strip(),
            )
            dlg.accept()
            self.refresh_all()

        dlg.run(save)

    def open_policy_dialog(self, policy_id=None, renew_from=None):
        clients = self.db.clients()
        companies = self.db.companies(active_only=True)
        if not clients:
            if confirm(
                self,
                "Müşteri yok",
                "Poliçe kaydetmek için önce müşteri eklemelisiniz. Şimdi müşteri eklemek ister misiniz?",
            ):
                self.open_client_dialog()
            return
        policy = self.db.get_policy(policy_id) if policy_id else None
        source = self.db.get_policy(renew_from) if renew_from else None
        base = policy or source
        dlg_title = "Poliçeyi Düzenle" if policy else ("Poliçeyi Yenile" if source else "Yeni Poliçe")
        dlg = FormDialog(self, "Policy", dlg_title)
        client_map = combo_map(clients, lambda r: f"{r['name']}  [#{r['id']}] ")
        company_map = combo_map(companies, lambda r: r["name"])
        current_client = next((k for k, v in client_map.items() if base and v == base["client_id"]), "")
        current_company = next((k for k, v in company_map.items() if base and v == base["company_id"]), "")
        today = date.today()
        if policy:
            start_text, end_text = fmt_date(policy["start_date"]), fmt_date(policy["end_date"])
        elif source:
            old_end = datetime.strptime(source["end_date"], "%Y-%m-%d").date()
            new_start = old_end + timedelta(days=1)
            start_text, end_text = new_start.strftime("%d.%m.%Y"), add_year(new_start).strftime("%d.%m.%Y")
        else:
            start_text, end_text = today.strftime("%d.%m.%Y"), add_year(today).strftime("%d.%m.%Y")
        dlg.field_no_var.setText((policy["policy_no"] if policy else self.db.next_policy_no()) or "")
        dlg.fill_combo(dlg.field_client_var, list(client_map), current_client)
        company_values = ["Şirket seçilmedi"] + list(company_map)
        if current_company:
            company_default = current_company
        else:
            company_default = company_values[0]
        dlg.fill_combo(dlg.field_company_var, company_values, company_default)
        dlg.fill_combo(dlg.field_type_var, POLICY_TYPES, base["type"] if base else POLICY_TYPES[0])
        dlg.field_premium_var.setText((f"{base['premium']:g}" if base else "") or "")
        initial_rate = f"{base['commission_rate']:g}" if base else ""
        dlg.field_rate_var.setText(initial_rate)
        dlg.field_start_var.setText(start_text)
        dlg.field_end_var.setText(end_text)

        def apply_rule(*_):
            key = dlg.field_company_var.currentText()
            cid = company_map.get(key)
            rule = self.db.commission_rule(cid, dlg.field_type_var.currentText().strip()) if cid else None
            if rule is not None and not policy:
                dlg.field_rate_var.setText(str(rule))

        dlg.field_company_var.currentTextChanged.connect(apply_rule)
        dlg.field_type_var.currentTextChanged.connect(apply_rule)

        def save():
            try:
                policy_no = dlg.field_no_var.text().strip()
                if not policy_no:
                    raise ValueError("Poliçe numarası boş olamaz.")
                if dlg.field_client_var.currentText() not in client_map:
                    raise ValueError("Bir müşteri seçmelisiniz.")
                ptype = dlg.field_type_var.currentText().strip()
                if not ptype:
                    raise ValueError("Sigorta türü boş olamaz.")
                premium = parse_number(dlg.field_premium_var.text(), "Prim")
                if premium < 0:
                    raise ValueError("Prim negatif olamaz.")
                company_id = company_map.get(dlg.field_company_var.currentText())
                rate_text = dlg.field_rate_var.text().strip()
                if not rate_text and company_id:
                    suggested = self.db.commission_rule(company_id, ptype)
                    rate = suggested if suggested is not None else 0.0
                else:
                    rate = parse_number(rate_text or "0", "Komisyon oranı")
                if not 0 <= rate <= 100:
                    raise ValueError("Komisyon oranı 0 ile 100 arasında olmalı.")
                start = parse_date(dlg.field_start_var.text(), "Başlangıç tarihi")
                end = parse_date(dlg.field_end_var.text(), "Bitiş tarihi")
                if end <= start:
                    raise ValueError("Bitiş tarihi başlangıç tarihinden sonra olmalı.")
                args = (
                    policy_no,
                    client_map[dlg.field_client_var.currentText()],
                    ptype,
                    premium,
                    rate,
                    start,
                    end,
                    company_id,
                )
                if source:
                    self.db.renew_policy(renew_from, *args)
                else:
                    self.db.save_policy(policy_id, *args)
            except (ValueError, sqlite3.IntegrityError) as exc:
                QMessageBox.critical(dlg, "Hatalı bilgi", str(exc))
                return
            dlg.accept()
            self.refresh_all()

        dlg.run(save)
