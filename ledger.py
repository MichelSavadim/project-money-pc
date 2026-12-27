"""Local ledger and Zenmoney CSV interchange."""
import csv
import json
import re
import sqlite3
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

HEADERS = (
    "date", "categoryName", "payee", "comment", "outcomeAccountName", "outcome",
    "outcomeCurrencyShortTitle", "incomeAccountName", "income",
    "incomeCurrencyShortTitle", "createdDate", "changedDate", "qrCode",
)
ZERO = Decimal(0)
INITIAL_CATEGORIES = (
    "Alimentação", "Compras", "Transporte", "Casa", "Saúde", "Lazer", "Salário", "Outros",
)


def amount(value):
    value = str(value).strip()
    decimal_mark = "," if "," in value else "."
    if decimal_mark == "," and "." in value:
        if not re.fullmatch(r"[+-]?\d{1,3}(\.\d{3})+,\d+", value):
            raise ValueError("Valor inválido.")
        value = value.replace(".", "")
    value = value.replace(",", ".")
    if not re.fullmatch(r"[+-]?\d{1,15}(\.\d{1,8})?", value):
        raise ValueError("Informe um valor com até 15 dígitos inteiros e 8 decimais.")
    try:
        return Decimal(value)
    except InvalidOperation as error:
        raise ValueError("Valor inválido.") from error


def currency_code(value):
    value = value.strip().upper() or "BRL"
    if not re.fullmatch(r"[A-Z0-9]{2,12}", value):
        raise ValueError("Informe um código de moeda válido, como BRL ou USD.")
    return value


def iso_day(value):
    day = date.fromisoformat(value.strip()).isoformat()
    if day != value.strip():
        raise ValueError("Use a data no formato AAAA-MM-DD.")
    return day


class Ledger:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA foreign_keys = ON;
            CREATE TABLE IF NOT EXISTS accounts (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL,
                currency TEXT NOT NULL, opening TEXT NOT NULL DEFAULT '0',
                UNIQUE(name COLLATE NOCASE, currency)
            );
            CREATE TABLE IF NOT EXISTS categories (
                name TEXT PRIMARY KEY COLLATE NOCASE
            );
            CREATE TABLE IF NOT EXISTS entries (
                id INTEGER PRIMARY KEY,
                day TEXT NOT NULL, category TEXT REFERENCES categories(name)
                    ON UPDATE CASCADE,
                payee TEXT NOT NULL, comment TEXT NOT NULL,
                source INTEGER REFERENCES accounts(id),
                spent TEXT NOT NULL,
                destination INTEGER REFERENCES accounts(id),
                received TEXT NOT NULL,
                created TEXT NOT NULL, changed TEXT NOT NULL,
                qr TEXT NOT NULL DEFAULT '',
                import_key TEXT UNIQUE, original TEXT,
                CHECK(source IS NOT NULL OR destination IS NOT NULL)
            );
            CREATE INDEX IF NOT EXISTS entries_day ON entries(day);
            CREATE TABLE IF NOT EXISTS settings (
                name TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS budgets (
                month TEXT NOT NULL,
                category TEXT NOT NULL REFERENCES categories(name) ON UPDATE CASCADE,
                currency TEXT NOT NULL,
                target TEXT NOT NULL,
                PRIMARY KEY(month, category, currency)
            );
        """)

        self._seed_categories()

    def _seed_categories(self):
        if self.setting("initial_categories"):
            return
        with self.db:
            known = {name.casefold() for name in self.categories()}
            self.db.executemany(
                "INSERT OR IGNORE INTO categories VALUES (?)",
                ((name,) for name in INITIAL_CATEGORIES if name.casefold() not in known),
            )
            self.db.execute("INSERT OR IGNORE INTO settings VALUES ('initial_categories', '1')")

    def setting(self, name, default=""):
        row = self.db.execute("SELECT value FROM settings WHERE name=?", (name,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, name, value):
        with self.db:
            self.db.execute(
                "INSERT INTO settings VALUES (?, ?) ON CONFLICT(name) DO UPDATE SET value=excluded.value",
                (name, value),
            )

    def accounts(self):
        return self.db.execute("SELECT * FROM accounts ORDER BY name COLLATE NOCASE, currency").fetchall()

    def categories(self):
        return [row[0] for row in self.db.execute("SELECT name FROM categories ORDER BY name COLLATE NOCASE")]

    def entries(self, month=None):
        sql = """
            SELECT e.*, s.name AS source_name, s.currency AS source_currency,
                   d.name AS destination_name, d.currency AS destination_currency
            FROM entries e LEFT JOIN accounts s ON s.id = e.source
            LEFT JOIN accounts d ON d.id = e.destination
        """
        if month:
            return self.db.execute(
                sql + " WHERE day >= ? AND day <= ? ORDER BY day DESC, e.id DESC",
                (month + "-01", month + "-31"),
            ).fetchall()
        return self.db.execute(sql + " ORDER BY day DESC, e.id DESC").fetchall()

    def balances(self):
        balances = {row["id"]: Decimal(row["opening"]) for row in self.accounts()}
        for row in self.entries():
            if row["source"] is not None:
                balances[row["source"]] -= Decimal(row["spent"])
            if row["destination"] is not None:
                balances[row["destination"]] += Decimal(row["received"])
        return balances

    def save_account(self, account_id, name, currency, opening):
        name = name.strip()
        if not name:
            raise ValueError("Informe o nome da conta.")
        currency = currency_code(currency)
        opening = str(amount(opening))
        with self.db:
            if account_id is None:
                self.db.execute(
                    "INSERT INTO accounts(name, currency, opening) VALUES (?, ?, ?)",
                    (name, currency, opening),
                )
            else:
                account = self.db.execute("SELECT currency FROM accounts WHERE id=?", (account_id,)).fetchone()
                used = self.db.execute(
                    "SELECT 1 FROM entries WHERE source=? OR destination=? LIMIT 1",
                    (account_id, account_id),
                ).fetchone()
                if used and account["currency"] != currency:
                    raise ValueError("A moeda de uma conta com transações não pode ser alterada.")
                self.db.execute(
                    "UPDATE accounts SET name=?, currency=?, opening=? WHERE id=?",
                    (name, currency, opening, account_id),
                )

    def save_category(self, previous, name):
        name = name.strip()
        if not name:
            raise ValueError("Informe o nome da categoria.")
        with self.db:
            if previous is None:
                self.db.execute("INSERT INTO categories VALUES (?)", (name,))
            else:
                self.db.execute("UPDATE categories SET name=? WHERE name=?", (name, previous))
                # SQLite treats case-only changes as equal under NOCASE, so
                # its foreign-key cascade may leave the original spelling.
                self.db.execute("UPDATE entries SET category=? WHERE category=?", (name, previous))
                self.db.execute("UPDATE budgets SET category=? WHERE category=?", (name, previous))

    def save_entry(self, entry_id, day, category, payee, comment, source, spent, destination, received):
        day = iso_day(day)
        spent, received = amount(spent), amount(received)
        if source is None and destination is None:
            raise ValueError("Selecione pelo menos uma conta.")
        if source is not None and source == destination:
            raise ValueError("Selecione contas diferentes para a transferência.")
        for account, value in ((source, spent), (destination, received)):
            if (account is None and value != ZERO) or (account is not None and value <= ZERO):
                raise ValueError("Informe um valor positivo para cada conta selecionada.")
        now = datetime.now().isoformat(sep=" ", timespec="seconds")
        fields = (day, category or None, payee.strip(), comment.strip(), source, str(spent), destination, str(received))
        with self.db:
            if entry_id is None:
                self.db.execute("""
                    INSERT INTO entries(day, category, payee, comment, source, spent, destination, received, created, changed)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (*fields, now, now))
            else:
                self.db.execute("""
                    UPDATE entries SET day=?, category=?, payee=?, comment=?, source=?, spent=?,
                        destination=?, received=?, changed=?, original=NULL WHERE id=?
                """, (*fields, now, entry_id))

    def delete_entry(self, entry_id):
        with self.db:
            self.db.execute("DELETE FROM entries WHERE id=?", (entry_id,))

    def budgets(self, month):
        return self.db.execute("SELECT * FROM budgets WHERE month=? ORDER BY category, currency", (month,)).fetchall()

    def save_budget(self, month, category, currency, target, previous=None):
        iso_day(month + "-01")
        currency = currency_code(currency)
        target = amount(target)
        if not category or target <= ZERO:
            raise ValueError("Selecione uma categoria e informe um limite positivo.")
        with self.db:
            if previous:
                self.db.execute("DELETE FROM budgets WHERE month=? AND category=? AND currency=?", previous)
            self.db.execute("INSERT INTO budgets VALUES (?, ?, ?, ?)", (month, category, currency, str(target)))

    def delete_budget(self, month, category, currency):
        with self.db:
            self.db.execute("DELETE FROM budgets WHERE month=? AND category=? AND currency=?", (month, category, currency))

    def _import_account(self, name, currency):
        self.db.execute("INSERT OR IGNORE INTO accounts(name, currency) VALUES (?, ?)", (name, currency))
        return self.db.execute(
            "SELECT id FROM accounts WHERE name=? AND currency=?", (name, currency)
        ).fetchone()[0]

    @staticmethod
    def _csv_row(entry):
        if entry["original"]:
            original = json.loads(entry["original"])
            if ((original[1] or None) == entry["category"]
                    and (not entry["source"] or original[4].strip() == entry["source_name"])
                    and (not entry["destination"] or original[7].strip() == entry["destination_name"])):
                return original
        return (
            entry["day"], entry["category"] or "", entry["payee"], entry["comment"],
            entry["source_name"] or entry["destination_name"], entry["spent"],
            entry["source_currency"] or entry["destination_currency"],
            entry["destination_name"] or entry["source_name"], entry["received"],
            entry["destination_currency"] or entry["source_currency"],
            entry["created"], entry["changed"], entry["qr"],
        )

    def export_csv(self, path):
        with Path(path).open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream, delimiter=";")
            writer.writerow(HEADERS)
            writer.writerows(map(self._csv_row, self.entries()))

    def import_csv(self, path):
        added = ignored = 0
        with Path(path).open(encoding="utf-8-sig", newline="") as stream, self.db:
            reader = csv.reader(stream, delimiter=";", strict=True)
            if tuple(next(reader, ())) != HEADERS:
                raise ValueError("O arquivo deve usar o cabeçalho de 13 colunas do Zenmoney.")
            known = {tuple(self._csv_row(entry)) for entry in self.entries()}
            for row in reader:
                if not row:
                    continue
                try:
                    if len(row) != len(HEADERS):
                        raise ValueError("Quantidade de colunas incorreta.")
                    day = iso_day(row[0])
                    spent, received = (amount(row[index] or "0") for index in (5, 8))
                    if spent < ZERO or received < ZERO or spent == received == ZERO:
                        raise ValueError("Valores de entrada ou saída inválidos.")
                    if (spent and not row[4].strip()) or (received and not row[7].strip()):
                        raise ValueError("Conta de entrada ou saída ausente.")
                    key = json.dumps(row, ensure_ascii=False)
                    if tuple(row) in known or self.db.execute(
                        "SELECT 1 FROM entries WHERE import_key=?", (key,)
                    ).fetchone():
                        ignored += 1
                        continue
                    source = self._import_account(row[4].strip(), currency_code(row[6])) if spent else None
                    destination = self._import_account(row[7].strip(), currency_code(row[9])) if received else None
                    category = row[1].strip() or None
                    if category:
                        self.db.execute("INSERT OR IGNORE INTO categories VALUES (?)", (category,))
                        category = self.db.execute("SELECT name FROM categories WHERE name=?", (category,)).fetchone()[0]
                    self.db.execute("""
                        INSERT INTO entries(day, category, payee, comment, source, spent, destination,
                            received, created, changed, qr, import_key, original)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (day, category, row[2], row[3], source, str(spent), destination,
                          str(received), row[10], row[11], row[12], key, key))
                    known.add(tuple(row))
                    added += 1
                except ValueError as error:
                    raise ValueError(f"Linha {reader.line_num}: {error}") from error
        return added, ignored
