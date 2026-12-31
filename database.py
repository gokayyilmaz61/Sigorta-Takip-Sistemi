import os
import sqlite3
from datetime import date, datetime, timedelta

from utils import COMPANY_SEEDS, RENEWAL_WINDOW_DAYS, money


def backup_database(path):
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return None
    stamp = datetime.now().strftime("%Y%m%d")
    backup_path = f"{path}.backup_{stamp}"
    # SQLite's backup API includes committed WAL content; a plain file copy may not.
    if not os.path.exists(backup_path):
        source = sqlite3.connect(path)
        target = sqlite3.connect(backup_path)
        try:
            source.backup(target)
        finally:
            target.close()
            source.close()
    return backup_path



class Database:
    """SQLite data layer. Existing clients/policies rows are preserved."""

    def __init__(self, path):
        self.path = path
        existed = os.path.exists(path) and os.path.getsize(path) > 0
        if existed:
            self.backup_path = backup_database(path)
        else:
            self.backup_path = None
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self._create_and_migrate()

    def _columns(self, table):
        return {r["name"] for r in self.conn.execute(f"PRAGMA table_info({table})")}

    def _add_column(self, table, name, definition):
        if name not in self._columns(table):
            self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")

    def _create_and_migrate(self):
        with self.conn:
            self.conn.executescript("""
                CREATE TABLE IF NOT EXISTS clients (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    phone TEXT,
                    email TEXT,
                    note TEXT
                );
                CREATE TABLE IF NOT EXISTS policies (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    policy_no TEXT NOT NULL UNIQUE,
                    client_id INTEGER NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
                    type TEXT,
                    premium REAL NOT NULL DEFAULT 0,
                    commission_rate REAL NOT NULL DEFAULT 0,
                    start_date TEXT NOT NULL,
                    end_date TEXT NOT NULL,
                    renewal_status INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS insurance_companies (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    active INTEGER NOT NULL DEFAULT 1,
                    note TEXT
                );
                CREATE TABLE IF NOT EXISTS quotes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    client_id INTEGER NOT NULL REFERENCES clients(id) ON DELETE RESTRICT,
                    company_id INTEGER NOT NULL REFERENCES insurance_companies(id) ON DELETE RESTRICT,
                    type TEXT NOT NULL,
                    premium REAL NOT NULL DEFAULT 0,
                    coverage TEXT,
                    installments TEXT,
                    quote_date TEXT NOT NULL,
                    valid_until TEXT,
                    status TEXT NOT NULL DEFAULT 'Bekliyor',
                    notes TEXT,
                    converted_policy_id INTEGER REFERENCES policies(id) ON DELETE SET NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS payments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    policy_id INTEGER NOT NULL REFERENCES policies(id) ON DELETE RESTRICT,
                    amount REAL NOT NULL CHECK(amount > 0),
                    payment_date TEXT NOT NULL,
                    method TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    note TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS commissions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    policy_id INTEGER NOT NULL UNIQUE REFERENCES policies(id) ON DELETE CASCADE,
                    basis_amount REAL NOT NULL DEFAULT 0,
                    rate REAL NOT NULL DEFAULT 0,
                    amount REAL NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'Hak Edildi',
                    paid_date TEXT,
                    note TEXT,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS commission_rules (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    company_id INTEGER NOT NULL REFERENCES insurance_companies(id) ON DELETE CASCADE,
                    policy_type TEXT NOT NULL,
                    rate REAL NOT NULL DEFAULT 0,
                    UNIQUE(company_id, policy_type)
                );
            """)

            # Safe, additive migrations for existing databases.
            self._add_column("clients", "address", "TEXT")
            self._add_column("policies", "renewal_status", "INTEGER NOT NULL DEFAULT 0")
            self._add_column("policies", "company_id", "INTEGER REFERENCES insurance_companies(id) ON DELETE SET NULL")
            self._add_column("policies", "renewal_of_policy_id", "INTEGER REFERENCES policies(id) ON DELETE SET NULL")
            self._add_column("policies", "source_quote_id", "INTEGER REFERENCES quotes(id) ON DELETE SET NULL")

            for company in COMPANY_SEEDS:
                self.conn.execute(
                    "INSERT OR IGNORE INTO insurance_companies(name, active) VALUES (?, 1)",
                    (company,)
                )

            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_policies_client ON policies(client_id)")
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_policies_end_date ON policies(end_date)")
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_quotes_client ON quotes(client_id)")
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_payments_policy ON payments(policy_id)")
            # One-time migration of commission figures already explicitly stored on legacy policies.
            # Existing commission_rate values are preserved; zero-rate policies are not guessed.
            self.conn.execute("""
                INSERT OR IGNORE INTO commissions(policy_id, basis_amount, rate, amount, status)
                SELECT id, premium, commission_rate, ROUND(premium * commission_rate / 100.0, 2), 'Kontrol Edilmeli'
                FROM policies WHERE COALESCE(commission_rate, 0) > 0
            """)
            # Expire unconverted quotes whose validity date has passed.
            self.conn.execute("""
                UPDATE quotes SET status='Süresi Doldu'
                WHERE valid_until IS NOT NULL AND valid_until < ?
                  AND status NOT IN ('Kabul Edildi', 'Reddedildi')
            """, (date.today().isoformat(),))

    def close(self):
        try:
            self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            self.conn.close()
        except sqlite3.Error:
            pass

    # ----- shared lookups -----
    def companies(self, active_only=False):
        sql = "SELECT * FROM insurance_companies"
        if active_only:
            sql += " WHERE active=1"
        return self.conn.execute(sql + " ORDER BY name COLLATE NOCASE").fetchall()

    def get_company(self, company_id):
        return self.conn.execute("SELECT * FROM insurance_companies WHERE id=?", (company_id,)).fetchone()

    def save_company(self, company_id, name, note=""):
        with self.conn:
            if company_id:
                self.conn.execute("UPDATE insurance_companies SET name=?, note=? WHERE id=?", (name, note, company_id))
            else:
                self.conn.execute("INSERT INTO insurance_companies(name, note) VALUES (?, ?)", (name, note))

    def commission_rule(self, company_id, policy_type):
        if not company_id:
            return None
        row = self.conn.execute(
            "SELECT rate FROM commission_rules WHERE company_id=? AND policy_type=?",
            (company_id, policy_type)
        ).fetchone()
        return float(row[0]) if row else None

    def commission_rules(self):
        return self.conn.execute("""
            SELECT cr.*, ic.name AS company_name
            FROM commission_rules cr JOIN insurance_companies ic ON ic.id=cr.company_id
            ORDER BY ic.name, cr.policy_type
        """).fetchall()

    def save_commission_rule(self, company_id, policy_type, rate):
        with self.conn:
            self.conn.execute("""
                INSERT INTO commission_rules(company_id, policy_type, rate)
                VALUES (?, ?, ?)
                ON CONFLICT(company_id, policy_type) DO UPDATE SET rate=excluded.rate
            """, (company_id, policy_type, rate))

    # ----- clients -----
    def clients(self, search=""):
        q = f"%{search}%"
        return self.conn.execute("""
            SELECT c.*, (SELECT COUNT(*) FROM policies p WHERE p.client_id=c.id) AS policy_count
            FROM clients c
            WHERE c.name LIKE ? OR COALESCE(c.phone,'') LIKE ? OR COALESCE(c.email,'') LIKE ?
            ORDER BY c.name COLLATE NOCASE
        """, (q, q, q)).fetchall()

    def get_client(self, client_id):
        return self.conn.execute("SELECT * FROM clients WHERE id=?", (client_id,)).fetchone()

    def save_client(self, client_id, name, phone, email, note, address=""):
        with self.conn:
            if client_id:
                self.conn.execute(
                    "UPDATE clients SET name=?, phone=?, email=?, note=?, address=? WHERE id=?",
                    (name, phone, email, note, address, client_id)
                )
            else:
                self.conn.execute(
                    "INSERT INTO clients(name, phone, email, note, address) VALUES (?, ?, ?, ?, ?)",
                    (name, phone, email, note, address)
                )

    def delete_client(self, client_id):
        count = self.conn.execute("SELECT COUNT(*) FROM policies WHERE client_id=?", (client_id,)).fetchone()[0]
        if count:
            raise ValueError("Bu müşteriye bağlı poliçeler var. Veri kaybını önlemek için müşteri silinmedi. Önce poliçeleri arşivleyin veya ilgili kayıtları yönetin.")
        with self.conn:
            self.conn.execute("DELETE FROM clients WHERE id=?", (client_id,))

    def client_policy_summary(self, client_id):
        return self.conn.execute("""
            SELECT p.*, COALESCE(ic.name, 'Belirtilmedi') AS company_name
            FROM policies p LEFT JOIN insurance_companies ic ON ic.id=p.company_id
            WHERE p.client_id=? ORDER BY p.id DESC
        """, (client_id,)).fetchall()

    # ----- policies -----
    def policies(self, search="", limit=None):
        q = f"%{search}%"
        sql = """
            SELECT p.*, c.name AS client_name, COALESCE(ic.name, 'Belirtilmedi') AS company_name,
                   COALESCE((SELECT SUM(pm.amount) FROM payments pm WHERE pm.policy_id=p.id), 0) AS paid_amount
            FROM policies p JOIN clients c ON c.id=p.client_id
            LEFT JOIN insurance_companies ic ON ic.id=p.company_id
            WHERE p.policy_no LIKE ? OR c.name LIKE ? OR p.type LIKE ? OR COALESCE(ic.name,'') LIKE ?
            ORDER BY p.id DESC
        """
        params = [q, q, q, q]
        if limit:
            sql += " LIMIT ?"
            params.append(limit)
        return self.conn.execute(sql, params).fetchall()

    def get_policy(self, policy_id):
        return self.conn.execute("SELECT * FROM policies WHERE id=?", (policy_id,)).fetchone()

    def next_policy_no(self):
        n = self.conn.execute("SELECT COALESCE(MAX(id), 0)+1 FROM policies").fetchone()[0]
        return f"POL-{n:05d}"

    def _sync_commission(self, policy_id, premium, rate):
        existing = self.conn.execute("SELECT * FROM commissions WHERE policy_id=?", (policy_id,)).fetchone()
        amount = round(float(premium) * float(rate) / 100.0, 2)
        if existing:
            # Preserve an already paid record's payment state/date; recalculate the amount transparently.
            self.conn.execute("""
                UPDATE commissions SET basis_amount=?, rate=?, amount=?, updated_at=CURRENT_TIMESTAMP
                WHERE policy_id=?
            """, (premium, rate, amount, policy_id))
        else:
            self.conn.execute("""
                INSERT INTO commissions(policy_id, basis_amount, rate, amount, status)
                VALUES (?, ?, ?, ?, 'Hak Edildi')
            """, (policy_id, premium, rate, amount))

    def save_policy(self, policy_id, policy_no, client_id, ptype, premium, rate,
                    start, end, company_id=None, source_quote_id=None):
        with self.conn:
            if policy_id:
                self.conn.execute("""
                    UPDATE policies SET policy_no=?, client_id=?, type=?, premium=?, commission_rate=?,
                    start_date=?, end_date=?, company_id=? WHERE id=?
                """, (policy_no, client_id, ptype, premium, rate, start, end, company_id, policy_id))
                pid = policy_id
            else:
                cur = self.conn.execute("""
                    INSERT INTO policies(policy_no, client_id, type, premium, commission_rate,
                                         start_date, end_date, company_id, source_quote_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (policy_no, client_id, ptype, premium, rate, start, end, company_id, source_quote_id))
                pid = cur.lastrowid
            self._sync_commission(pid, premium, rate)
            return pid

    def delete_policy(self, policy_id):
        payments = self.conn.execute("SELECT COUNT(*) FROM payments WHERE policy_id=?", (policy_id,)).fetchone()[0]
        if payments:
            raise ValueError("Bu poliçeye bağlı tahsilat kayıtları var. Finansal geçmişi korumak için poliçe silinmedi.")
        with self.conn:
            self.conn.execute("DELETE FROM policies WHERE id=?", (policy_id,))

    def total_paid(self, policy_id):
        return float(self.conn.execute("SELECT COALESCE(SUM(amount), 0) FROM payments WHERE policy_id=?", (policy_id,)).fetchone()[0])

    def policy_balance(self, policy_id):
        p = self.get_policy(policy_id)
        if not p:
            return 0.0
        return round(float(p["premium"]) - self.total_paid(policy_id), 2)

    # ----- renewal tracking -----
    def renewal_list(self, search="", ptype="", scope="90", show_done=False):
        today = date.today()
        q = f"%{search}%"
        sql = """
            SELECT p.*, c.name AS client_name, c.phone AS client_phone, c.email AS client_email,
                   COALESCE(ic.name, 'Belirtilmedi') AS company_name
            FROM policies p JOIN clients c ON c.id=p.client_id
            LEFT JOIN insurance_companies ic ON ic.id=p.company_id
            WHERE (p.policy_no LIKE ? OR c.name LIKE ? OR COALESCE(c.phone,'') LIKE ?)
        """
        params = [q, q, q]
        if ptype:
            sql += " AND p.type=?"
            params.append(ptype)
        if not show_done:
            sql += " AND p.renewal_status=0"
        if scope == "expired":
            sql += " AND p.end_date < ?"
            params.append(today.isoformat())
        else:
            sql += " AND p.end_date <= ?"
            params.append((today + timedelta(days=int(scope))).isoformat())
        sql += " ORDER BY p.end_date ASC"
        return self.conn.execute(sql, params).fetchall()

    def renewal_counts(self):
        today = date.today().isoformat()
        d7 = (date.today() + timedelta(days=7)).isoformat()
        d30 = (date.today() + timedelta(days=RENEWAL_WINDOW_DAYS)).isoformat()
        def one(sql, *args):
            return self.conn.execute(sql, args).fetchone()[0]
        base = "FROM policies WHERE renewal_status=0 AND "
        renewed = one("SELECT COUNT(*) FROM policies WHERE renewal_status=1")
        lost = one("SELECT COUNT(*) FROM policies WHERE renewal_status=2")
        return {
            "expired": one("SELECT COUNT(*) " + base + "end_date < ?", today),
            "w7": one("SELECT COUNT(*) " + base + "end_date BETWEEN ? AND ?", today, d7),
            "w30": one("SELECT COUNT(*) " + base + "end_date BETWEEN ? AND ?", today, d30),
            "risk": one("SELECT COALESCE(SUM(premium), 0) " + base + "end_date <= ?", d30),
            "renewed": renewed,
            "lost": lost,
        }

    def set_renewal_status(self, policy_id, status):
        with self.conn:
            self.conn.execute("UPDATE policies SET renewal_status=? WHERE id=?", (status, policy_id))

    def renew_policy(self, old_id, policy_no, client_id, ptype, premium, rate, start, end, company_id=None):
        with self.conn:
            old = self.get_policy(old_id)
            if not old or old["renewal_status"] != 0:
                raise ValueError("Bu poliçe artık yenileme bekleyen durumda değil.")
            cur = self.conn.execute("""
                INSERT INTO policies(policy_no, client_id, type, premium, commission_rate,
                                     start_date, end_date, company_id, renewal_of_policy_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (policy_no, client_id, ptype, premium, rate, start, end, company_id, old_id))
            new_id = cur.lastrowid
            self._sync_commission(new_id, premium, rate)
            self.conn.execute("UPDATE policies SET renewal_status=1 WHERE id=?", (old_id,))
            return new_id

    def renewals(self, days=60, limit=5):
        today = date.today()
        return self.conn.execute("""
            SELECT p.*, c.name AS client_name
            FROM policies p JOIN clients c ON c.id=p.client_id
            WHERE p.renewal_status=0 AND p.end_date BETWEEN ? AND ?
            ORDER BY p.end_date ASC LIMIT ?
        """, (today.isoformat(), (today + timedelta(days=days)).isoformat(), limit)).fetchall()

    # ----- quotes -----
    def quotes(self, search="", status="Tümü", ptype="Tüm Türler"):
        with self.conn:
            self.conn.execute("""
                UPDATE quotes SET status='Süresi Doldu'
                WHERE valid_until IS NOT NULL AND valid_until < ?
                  AND status NOT IN ('Kabul Edildi', 'Reddedildi')
            """, (date.today().isoformat(),))
        q = f"%{search}%"
        sql = """
            SELECT q.*, c.name AS client_name, ic.name AS company_name
            FROM quotes q JOIN clients c ON c.id=q.client_id
            JOIN insurance_companies ic ON ic.id=q.company_id
            WHERE (c.name LIKE ? OR ic.name LIKE ? OR q.type LIKE ?)
        """
        params = [q, q, q]
        if status != "Tümü":
            sql += " AND q.status=?"
            params.append(status)
        if ptype != "Tüm Türler":
            sql += " AND q.type=?"
            params.append(ptype)
        sql += " ORDER BY q.id DESC"
        return self.conn.execute(sql, params).fetchall()

    def save_quote(self, quote_id, client_id, company_id, ptype, premium, coverage,
                   installments, quote_date, valid_until, status, notes):
        with self.conn:
            if quote_id:
                self.conn.execute("""
                    UPDATE quotes SET client_id=?, company_id=?, type=?, premium=?, coverage=?,
                    installments=?, quote_date=?, valid_until=?, status=?, notes=? WHERE id=?
                """, (client_id, company_id, ptype, premium, coverage, installments,
                      quote_date, valid_until, status, notes, quote_id))
            else:
                self.conn.execute("""
                    INSERT INTO quotes(client_id, company_id, type, premium, coverage, installments,
                                       quote_date, valid_until, status, notes)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (client_id, company_id, ptype, premium, coverage, installments,
                      quote_date, valid_until, status, notes))

    def get_quote(self, quote_id):
        return self.conn.execute("SELECT * FROM quotes WHERE id=?", (quote_id,)).fetchone()

    def set_quote_status(self, quote_id, status):
        with self.conn:
            self.conn.execute("UPDATE quotes SET status=? WHERE id=?", (status, quote_id))

    def convert_quote_to_policy(self, quote_id, policy_no, start, end, rate):
        with self.conn:
            q = self.get_quote(quote_id)
            if not q:
                raise ValueError("Teklif bulunamadı.")
            if q["status"] == "Süresi Doldu" or (q["valid_until"] and q["valid_until"] < date.today().isoformat()):
                raise ValueError("Süresi dolmuş teklif poliçeye dönüştürülemez.")
            if q["converted_policy_id"]:
                raise ValueError("Bu teklif daha önce poliçeye dönüştürülmüş.")
            cur = self.conn.execute("""
                INSERT INTO policies(policy_no, client_id, type, premium, commission_rate,
                                     start_date, end_date, company_id, source_quote_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (policy_no, q["client_id"], q["type"], q["premium"], rate,
                  start, end, q["company_id"], quote_id))
            pid = cur.lastrowid
            self._sync_commission(pid, q["premium"], rate)
            self.conn.execute("UPDATE quotes SET status='Kabul Edildi', converted_policy_id=? WHERE id=?", (pid, quote_id))
            return pid

    # ----- payments -----
    def payments(self, search=""):
        q = f"%{search}%"
        return self.conn.execute("""
            SELECT pm.*, p.policy_no, c.name AS client_name, COALESCE(ic.name,'Belirtilmedi') AS company_name
            FROM payments pm JOIN policies p ON p.id=pm.policy_id
            JOIN clients c ON c.id=p.client_id
            LEFT JOIN insurance_companies ic ON ic.id=p.company_id
            WHERE p.policy_no LIKE ? OR c.name LIKE ? ORDER BY pm.payment_date DESC, pm.id DESC
        """, (q, q)).fetchall()

    def add_payment(self, policy_id, amount, payment_date, method, channel, note=""):
        balance = self.policy_balance(policy_id)
        if amount <= 0:
            raise ValueError("Ödeme tutarı sıfırdan büyük olmalı.")
        if amount - balance > 0.005:
            raise ValueError(f"Ödeme tutarı kalan borcu aşamaz. Kalan borç: {money(balance)}")
        with self.conn:
            self.conn.execute("""
                INSERT INTO payments(policy_id, amount, payment_date, method, channel, note)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (policy_id, amount, payment_date, method, channel, note))

    def policy_options(self):
        return self.conn.execute("""
            SELECT p.id, p.policy_no, p.premium, c.name AS client_name
            FROM policies p JOIN clients c ON c.id=p.client_id ORDER BY p.id DESC
        """).fetchall()

    # ----- commissions -----
    def commissions(self, search="", status="Tümü"):
        q = f"%{search}%"
        sql = """
            SELECT cm.*, p.policy_no, p.type, c.name AS client_name,
                   COALESCE(ic.name,'Belirtilmedi') AS company_name
            FROM commissions cm JOIN policies p ON p.id=cm.policy_id
            JOIN clients c ON c.id=p.client_id
            LEFT JOIN insurance_companies ic ON ic.id=p.company_id
            WHERE (p.policy_no LIKE ? OR c.name LIKE ? OR ic.name LIKE ?)
        """
        params = [q, q, q]
        if status != "Tümü":
            sql += " AND cm.status=?"
            params.append(status)
        sql += " ORDER BY cm.id DESC"
        return self.conn.execute(sql, params).fetchall()

    def confirm_commission(self, commission_id):
        with self.conn:
            self.conn.execute("""
                UPDATE commissions SET status='Hak Edildi', updated_at=CURRENT_TIMESTAMP
                WHERE id=? AND status='Kontrol Edilmeli'
            """, (commission_id,))

    def mark_commission_paid(self, commission_id, paid_date):
        row = self.conn.execute("SELECT status FROM commissions WHERE id=?", (commission_id,)).fetchone()
        if not row or row["status"] not in ("Hak Edildi", "Ödendi"):
            raise ValueError("Önce komisyon tutarını kontrol edip 'Hak Edildi' olarak onaylayın.")
        with self.conn:
            self.conn.execute("UPDATE commissions SET status='Ödendi', paid_date=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                              (paid_date, commission_id))

    def commission_totals(self):
        row = self.conn.execute("""
            SELECT COALESCE(SUM(CASE WHEN status IN ('Hak Edildi','Ödendi') THEN amount ELSE 0 END), 0) AS total,
                   COALESCE(SUM(CASE WHEN status='Ödendi' THEN amount ELSE 0 END), 0) AS paid,
                   COALESCE(SUM(CASE WHEN status='Hak Edildi' THEN amount ELSE 0 END), 0) AS outstanding,
                   COALESCE(SUM(CASE WHEN status='Kontrol Edilmeli' THEN amount ELSE 0 END), 0) AS review
            FROM commissions
        """).fetchone()
        return dict(row)

    # ----- dashboard and reports -----
    def stats(self):
        today = date.today()
        year_start = f"{today.year}-01-01"
        next_year = f"{today.year + 1}-01-01"
        soon = (today + timedelta(days=RENEWAL_WINDOW_DAYS)).isoformat()
        return {
            "active": self.conn.execute("SELECT COUNT(*) FROM policies WHERE end_date>=? AND renewal_status!=1", (today.isoformat(),)).fetchone()[0],
            "clients": self.conn.execute("SELECT COUNT(*) FROM clients").fetchone()[0],
            "due": self.conn.execute("SELECT COUNT(*) FROM policies WHERE renewal_status=0 AND end_date BETWEEN ? AND ?", (today.isoformat(), soon)).fetchone()[0],
            "premium": self.conn.execute("SELECT COALESCE(SUM(premium), 0) FROM policies WHERE start_date>=? AND start_date<?", (year_start, next_year)).fetchone()[0],
            "commission": self.conn.execute("SELECT COALESCE(SUM(amount), 0) FROM commissions cm JOIN policies p ON p.id=cm.policy_id WHERE p.start_date>=? AND p.start_date<? AND cm.status IN ('Hak Edildi','Ödendi')", (year_start, next_year)).fetchone()[0],
            "paid": self.conn.execute("SELECT COALESCE(SUM(pm.amount), 0) FROM payments pm JOIN policies p ON p.id=pm.policy_id WHERE p.start_date>=? AND p.start_date<?", (year_start, next_year)).fetchone()[0],
        }

    def report_summary(self, start_date=None, end_date=None):
        where = "WHERE 1=1"
        params = []
        if start_date:
            where += " AND p.start_date>=?"
            params.append(start_date)
        if end_date:
            where += " AND p.start_date<=?"
            params.append(end_date)
        policy = self.conn.execute(f"""
            SELECT COUNT(*) AS count, COALESCE(SUM(p.premium), 0) AS premium
            FROM policies p {where}
        """, params).fetchone()
        payments = self.conn.execute(f"""
            SELECT COALESCE(SUM(pm.amount), 0) AS paid
            FROM payments pm JOIN policies p ON p.id=pm.policy_id {where}
        """, params).fetchone()
        commissions = self.conn.execute(f"""
            SELECT COALESCE(SUM(cm.amount), 0) AS total,
                   COALESCE(SUM(CASE WHEN cm.status='Ödendi' THEN cm.amount ELSE 0 END), 0) AS paid
            FROM commissions cm JOIN policies p ON p.id=cm.policy_id {where}
        """, params).fetchone()
        by_type = self.conn.execute(f"""
            SELECT COALESCE(p.type,'Diğer') AS label, COUNT(*) AS count, COALESCE(SUM(p.premium), 0) AS premium
            FROM policies p {where} GROUP BY p.type ORDER BY premium DESC
        """, params).fetchall()
        by_company = self.conn.execute(f"""
            SELECT COALESCE(ic.name,'Belirtilmedi') AS label, COUNT(*) AS count, COALESCE(SUM(p.premium), 0) AS premium
            FROM policies p LEFT JOIN insurance_companies ic ON ic.id=p.company_id
            {where} GROUP BY ic.name ORDER BY premium DESC
        """, params).fetchall()
        return {"policy": dict(policy), "payments": dict(payments), "commissions": dict(commissions),
                "by_type": by_type, "by_company": by_company}
