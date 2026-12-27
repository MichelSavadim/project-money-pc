"""Project Money desktop application."""
import csv
import sqlite3
import tkinter as tk
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from ledger import Ledger, ZERO, iso_day
from update_ui import ReleaseControls
from updater import data_directory

BG = "#181920"
INK = "#f3f3f7"
MUTED = "#adaeba"
LINE = "#343640"
PAPER = "#22232c"
INPUT = "#292a35"
ACCENT = "#a7b4ff"
ACCENT_TINT = "#313755"
BLUE = "#415cde"
CORAL = "#ff827a"
CORAL_TINT = "#3c292e"
GREEN = "#70d8ae"
RED = "#ff827a"

CATEGORY_ASSETS = {
    "alimentação": "alimentacao", "compras": "compras", "transporte": "transporte",
    "casa": "casa", "saúde": "saude", "lazer": "lazer", "salário": "salario",
    "outros": "outros",
}

MONTHS = (
    "janeiro", "fevereiro", "março", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
)
WEEKDAYS = ("segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
            "sexta-feira", "sábado", "domingo")
ERRORS = (ValueError, OSError, csv.Error, sqlite3.Error)


def money(value, currency):
    value = Decimal(value)
    places = max(2, -value.normalize().as_tuple().exponent)
    formatted = f"{value:,.{places}f}".translate(str.maketrans(",.", ".,"))
    symbol = "R$" if currency == "BRL" else currency
    return f"{symbol} {formatted}"


def month_offset(month, offset):
    year, number = map(int, month.split("-"))
    year, index = divmod(year * 12 + number - 1 + offset, 12)
    return f"{year:04d}-{index + 1:02d}"


class Form(tk.Toplevel):
    def __init__(self, app, title, fields, on_save, *, masked=()):
        super().__init__(app.root)
        self.title(title)
        self.configure(bg=PAPER)
        self.transient(app.root)
        self.resizable(False, False)
        self.values = {}
        frame = ttk.Frame(self, padding=22, style="Paper.TFrame")
        frame.pack()
        first = None
        for index, (label, value, choices) in enumerate(fields):
            ttk.Label(frame, text=label, style="Paper.TLabel").grid(row=index, column=0, sticky="w", padx=(0, 16), pady=5)
            variable = tk.StringVar(self, value)
            self.values[label] = variable
            if choices is None:
                control = ttk.Entry(frame, textvariable=variable, width=38)
                if label in masked:
                    control.configure(show="*")
            else:
                control = ttk.Combobox(frame, textvariable=variable, values=choices, state="readonly", width=36)
            control.grid(row=index, column=1, sticky="ew", pady=5)
            first = first or control

        def save():
            try:
                on_save({label: variable.get() for label, variable in self.values.items()})
            except ERRORS as error:
                messagebox.showerror(title, str(error), parent=self)
                return
            self.destroy()
            app.show()

        ttk.Button(frame, text="Cancelar", command=self.destroy).grid(row=len(fields), column=0, pady=(14, 0))
        ttk.Button(frame, text="Salvar", style="Accent.TButton", command=save).grid(
            row=len(fields), column=1, sticky="e", pady=(14, 0)
        )
        self.bind("<Escape>", lambda _: self.destroy())
        self.bind("<Return>", lambda _: save())
        self.grab_set()
        first.focus_set()


class App:
    NAVIGATION = (
        ("Contas", ""), ("Transações", ""), ("Planos", ""), ("Análises", ""),
        ("Categorias", ""), ("Importar e exportar", ""),
    )

    def __init__(self, root, ledger):
        self.root, self.ledger = root, ledger
        self.page = "Contas"
        self.month = tk.StringVar(value=date.today().isoformat()[:7])
        self.query = tk.StringVar()
        self.kind = tk.StringVar(value="Todos")
        root.title("Project Money")
        root.geometry("1220x760")
        root.minsize(940, 610)
        root.configure(bg=BG)
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure(".", font=("Segoe UI", 10), background=PAPER, foreground=INK,
                        bordercolor=LINE, lightcolor=LINE, darkcolor=LINE, troughcolor=BG,
                        arrowcolor=MUTED, selectbackground=ACCENT_TINT, selectforeground=INK)
        style.configure("TFrame", background=BG)
        style.configure("Paper.TFrame", background=PAPER)
        style.configure("TLabel", background=BG, foreground=INK)
        style.configure("Paper.TLabel", background=PAPER)
        style.configure("TButton", padding=(13, 8), background=INPUT, foreground=INK)
        style.map("TButton", background=[("active", ACCENT_TINT)])
        style.configure("Accent.TButton", padding=(13, 8), foreground="#ffffff", background=BLUE,
                        bordercolor=BLUE, lightcolor=BLUE, darkcolor=BLUE)
        style.map("Accent.TButton", background=[("active", "#4d67ed")])
        style.configure("Transaction.TButton", padding=(13, 8), foreground="#ffffff", background="#be3337",
                        bordercolor="#be3337", lightcolor="#be3337", darkcolor="#be3337")
        style.map("Transaction.TButton", background=[("active", "#ca4044")])
        style.configure("Treeview", background=PAPER, fieldbackground=PAPER, foreground=INK,
                        rowheight=46, borderwidth=0, relief="flat")
        style.configure("Treeview.Heading", background=PAPER, foreground=MUTED, padding=(10, 8),
                        relief="flat", borderwidth=0)
        style.map("Treeview", background=[("selected", ACCENT_TINT)], foreground=[("selected", INK)])
        style.map("Treeview.Heading", background=[("active", INPUT)])
        style.configure("TEntry", padding=6, fieldbackground=INPUT, foreground=INK, insertcolor=INK)
        style.configure("TCombobox", padding=5, fieldbackground=INPUT, foreground=INK)
        style.map("TCombobox", fieldbackground=[("readonly", INPUT)], foreground=[("readonly", INK)])
        style.configure("Vertical.TScrollbar", background=INPUT, gripcount=0)
        root.option_add("*TCombobox*Listbox.background", INPUT)
        root.option_add("*TCombobox*Listbox.foreground", INK)
        root.option_add("*TCombobox*Listbox.selectBackground", ACCENT_TINT)
        root.option_add("*TCombobox*Listbox.selectForeground", INK)

        asset_dir = Path(__file__).resolve().parent / "assets" / "categorias"
        self.category_images = {
            name: tk.PhotoImage(master=root, file=asset_dir / f"{asset}.png")
            for name, asset in CATEGORY_ASSETS.items()
        }

        sidebar = tk.Frame(root, bg=PAPER, width=204)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        brand = tk.Frame(sidebar, bg=PAPER)
        brand.pack(fill="x", padx=18, pady=(26, 26))
        mark = tk.Canvas(brand, width=32, height=32, bg=PAPER, highlightthickness=0)
        mark.pack(side="left", padx=(0, 9))
        mark.create_oval(1, 1, 31, 31, fill=CORAL, outline="")
        mark.create_line(9, 21, 14, 16, 18, 19, 23, 11, fill=BG, width=2,
                         capstyle="round", joinstyle="round")
        tk.Label(brand, text="Project Money", bg=PAPER, fg=INK, font=("Segoe UI", 13, "bold")).pack(side="left")
        self.release_controls = ReleaseControls(root, sidebar, ledger)
        self.navigation = {}
        for index, (page, icon) in enumerate(self.NAVIGATION):
            if index == 4:
                tk.Frame(sidebar, bg=LINE, height=1).pack(fill="x", padx=20, pady=16)
            item = tk.Frame(sidebar, bg=PAPER, cursor="hand2")
            item.pack(fill="x", padx=12, pady=2)
            glyph = tk.Label(item, text=icon, bg=PAPER, fg=MUTED, font=("Segoe MDL2 Assets", 12))
            glyph.pack(side="left", padx=(12, 10))
            button = tk.Button(item, text=page, bg=PAPER, fg=INK, relief="flat", bd=0,
                               activebackground=CORAL_TINT, activeforeground=CORAL,
                               anchor="w", pady=10, font=("Segoe UI", 10), cursor="hand2",
                               command=lambda selected=page: self.show(selected))
            button.pack(side="left", fill="x", expand=True)
            glyph.bind("<Button-1>", lambda _, selected=page: self.show(selected))
            item.bind("<Button-1>", lambda _, selected=page: self.show(selected))
            self.navigation[page] = (item, glyph, button)
        tk.Frame(root, bg=LINE, width=1).pack(side="left", fill="y")
        self.body = ttk.Frame(root, padding=(28, 24))
        self.body.pack(side="left", expand=True, fill="both")
        self.show()

    def show(self, page=None):
        if page:
            self.page = page
        for name, (item, glyph, button) in self.navigation.items():
            background = CORAL_TINT if name == self.page else PAPER
            item.configure(bg=background)
            glyph.configure(bg=background, fg=CORAL if name == self.page else MUTED)
            button.configure(bg=background, fg=CORAL if name == self.page else INK)
        for child in self.body.winfo_children():
            child.destroy()
        header = ttk.Frame(self.body)
        header.pack(fill="x", pady=(0, 22))
        ttk.Label(header, text=self.page, font=("Segoe UI", 27, "bold")).pack(side="left")
        if self.page in ("Análises", "Planos"):
            month = ttk.Frame(header)
            month.pack(side="right")
            ttk.Button(month, text="‹", width=2, command=lambda: self.shift_month(-1)).pack(side="left")
            year, number = self.month.get().split("-")
            ttk.Label(month, text=f"{MONTHS[int(number) - 1].capitalize()} de {year}",
                      padding=(12, 0)).pack(side="left")
            ttk.Button(month, text="›", width=2, command=lambda: self.shift_month(1)).pack(side="left")
        pages = {
            "Análises": self.overview, "Transações": self.transactions,
            "Contas": self.accounts, "Categorias": self.categories,
            "Planos": self.planning, "Importar e exportar": self.csv_page,
        }
        pages[self.page]()

    def shift_month(self, offset):
        new_month = month_offset(self.month.get(), offset)
        try:
            iso_day(new_month + "-01")
        except ValueError:
            return
        self.month.set(new_month)
        self.show()

    def table(self, columns, parent=None, grouped=False):
        container = ttk.Frame(parent or self.body, style="Paper.TFrame", padding=(8, 5))
        container.pack(fill="both", expand=True)
        identifiers = [column[0] for column in columns if column[0] != "#0"]
        tree = ttk.Treeview(container, columns=identifiers,
                            show="tree headings" if grouped else "headings", selectmode="browse")
        scroll = ttk.Scrollbar(container, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)
        for label, width, align in columns:
            tree.heading(label, text="Categoria / descrição" if label == "#0" else label, anchor=align)
            tree.column(label, width=width, minwidth=55, anchor=align)
        tree.tag_configure("day", background=BG, foreground=INK, font=("Segoe UI", 10, "bold"))
        tree.tag_configure("negative", foreground=RED)
        tree.tag_configure("positive", foreground=GREEN)
        return tree

    @staticmethod
    def empty(parent, title, hint):
        card = ttk.Frame(parent, style="Paper.TFrame", padding=(20, 24))
        card.pack(fill="x")
        ttk.Label(card, text=title, style="Paper.TLabel",
                  font=("Segoe UI", 14, "bold")).pack(anchor="w")
        ttk.Label(card, text=hint, style="Paper.TLabel", foreground=MUTED,
                  wraplength=400).pack(anchor="w", pady=(5, 0))

    @staticmethod
    def summary(parent, cards):
        strip = ttk.Frame(parent)
        strip.pack(fill="x", pady=(0, 18))
        for index, (label, values, color) in enumerate(cards):
            strip.columnconfigure(index, weight=1, uniform="cards")
            card = tk.Frame(strip, bg=PAPER, padx=16, pady=13)
            card.grid(row=0, column=index, sticky="nsew", padx=(0, 10 if index + 1 < len(cards) else 0))
            tk.Label(card, text=label, bg=PAPER, fg=MUTED, font=("Segoe UI", 10)).pack(anchor="w")
            text = "\n".join(values[:4]) or money(ZERO, "BRL")
            if len(values) > 4:
                text += f"\n+ {len(values) - 4} moedas em Contas"
            tk.Label(card, text=text, bg=PAPER, fg=color, justify="left",
                     font=("Segoe UI", 17, "bold")).pack(anchor="w", pady=(5, 0))

    def toolbar(self):
        frame = ttk.Frame(self.body)
        frame.pack(fill="x", pady=(0, 12))
        return frame

    @staticmethod
    def action(parent, label, command, primary=False):
        button = ttk.Button(parent, text=label, command=command,
                            style="Accent.TButton" if primary else "TButton")
        button.pack(side="left", padx=(0, 8))
        return button

    @staticmethod
    def selected(tree, callback):
        selection = tree.selection()
        if selection:
            callback(selection[0])

    def category_icon(self, category):
        return self.category_images.get((category or "").casefold(), self.category_images["outros"])

    @property
    def balance_hidden(self):
        return self.ledger.setting("balance_hidden") == "1"

    def toggle_balance(self):
        try:
            self.ledger.set_setting("balance_hidden", "0" if self.balance_hidden else "1")
        except sqlite3.Error as error:
            messagebox.showerror("Saldo", str(error), parent=self.root)
            return
        self.show()

    def balance_banner(self, accounts, balances):
        card = ttk.Frame(self.body, style="Paper.TFrame", padding=(16, 12))
        card.pack(fill="x", pady=(0, 16))
        toggle = "Mostrar saldo" if self.balance_hidden else "Ocultar saldo"
        ttk.Button(card, text=toggle, command=self.toggle_balance).pack(side="right", padx=(12, 0))
        totals = defaultdict(lambda: ZERO)
        for account in accounts:
            totals[account["currency"]] += balances[account["id"]]
        if not totals:
            totals["BRL"] = ZERO
        value = "***" if self.balance_hidden else "   ·   ".join(
            money(total, code) for code, total in sorted(totals.items())
        )
        ttk.Label(card, text="Saldo", style="Paper.TLabel", foreground=MUTED).pack(anchor="w")
        ttk.Label(card, text=value, style="Paper.TLabel", wraplength=490,
                  font=("Segoe UI", 22, "bold")).pack(anchor="w", pady=(4, 0))

    def overview(self):
        totals = defaultdict(lambda: [ZERO, ZERO, ZERO])
        expenses = defaultdict(lambda: ZERO)
        balances = self.ledger.balances()
        for account in self.ledger.accounts():
            totals[account["currency"]][0] += balances[account["id"]]
        for row in self.ledger.entries(self.month.get()):
            if row["source"] and not row["destination"]:
                currency = row["source_currency"]
                value = Decimal(row["spent"])
                totals[currency][2] += value
                expenses[row["category"] or "Sem categoria", currency] += value
            elif row["destination"] and not row["source"]:
                totals[row["destination_currency"]][1] += Decimal(row["received"])

        self.summary(self.body, [
            (label, ["***"] if index == 0 and self.balance_hidden else
             [money(values[index], currency) for currency, values in sorted(totals.items())], color)
            for index, (label, color) in enumerate((
                ("Saldo atual", INK), ("Renda do mês", GREEN), ("Gastos do mês", RED)
            ))
        ])
        ttk.Label(self.body, text="Gastos por categoria", font=("Segoe UI", 15, "bold")).pack(
            anchor="w", pady=(2, 10)
        )
        if not expenses:
            self.empty(self.body, "Nenhum gasto no período", "Os gastos registrados aparecem aqui por categoria.")
            return
        chart = tk.Canvas(self.body, bg=PAPER, height=174, highlightthickness=0)
        chart.pack(fill="x", pady=(0, 12))
        currency = "BRL" if any(code == "BRL" for _, code in expenses) else min(code for _, code in expenses)
        top = sorted(((name, value) for (name, code), value in expenses.items() if code == currency),
                     key=lambda item: item[1], reverse=True)[:4]

        def draw_chart(event):
            chart.delete("all")
            largest = top[0][1]
            for index, (name, value) in enumerate(top):
                y = 23 + index * 40
                label = name if len(name) <= 25 else name[:24] + "…"
                chart.create_text(16, y, text=label, anchor="w", fill=INK, font=("Segoe UI", 10))
                right = event.width - 140
                chart.create_rectangle(188, y - 5, right, y + 5, fill=ACCENT_TINT, outline="")
                chart.create_rectangle(188, y - 5, 188 + (right - 188) * float(value / largest),
                                       y + 5, fill=BLUE, outline="")
                chart.create_text(event.width - 16, y, text=money(value, currency),
                                  anchor="e", fill=INK, font=("Segoe UI", 10, "bold"))

        chart.bind("<Configure>", draw_chart)
        tree = self.table([("Categoria", 240, "w"), ("Moeda", 75, "w"), ("Total do mês", 140, "e")])
        for (category, currency), value in sorted(expenses.items(), key=lambda item: (item[0][1], -item[1])):
            tree.insert("", "end", values=(category, currency, money(value, currency)))

    def accounts(self):
        rows = {str(row["id"]): row for row in self.ledger.accounts()}
        balances = self.ledger.balances()
        self.balance_banner(rows.values(), balances)
        toolbar = self.toolbar()
        self.action(toolbar, "+ Nova conta", lambda: self.account_form(), True)
        if not rows:
            self.empty(self.body, "Nenhuma conta cadastrada",
                       "Crie uma conta ou importe um CSV para acompanhar os saldos.")
            return
        def edit():
            self.selected(tree, lambda key: self.account_form(rows[key]))

        self.action(toolbar, "Editar", edit)
        ttk.Label(self.body, text="Cartões e contas", font=("Segoe UI", 15, "bold")).pack(
            anchor="w", pady=(2, 10)
        )
        tree = self.table([("Conta", 240, "w"), ("Moeda", 75, "w"), ("Saldo inicial", 140, "e"),
                           ("Saldo atual", 140, "e")])
        hidden = self.balance_hidden
        for key, row in rows.items():
            currency = row["currency"]
            opening = "***" if hidden else money(row["opening"], currency)
            current = "***" if hidden else money(balances[row["id"]], currency)
            tree.insert("", "end", iid=key, values=(row["name"], currency, opening, current),
                        tags=("negative",) if not hidden and balances[row["id"]] < ZERO else ())
        tree.bind("<Double-1>", lambda _: edit())

    def account_form(self, row=None):
        fields = [("Nome", row["name"] if row else "", None), ("Moeda", row["currency"] if row else "BRL", None),
                  ("Saldo inicial", row["opening"] if row else "0", None)]
        Form(self, "Editar conta" if row else "Nova conta", fields, lambda value: self.ledger.save_account(
            row["id"] if row else None, value["Nome"], value["Moeda"], value["Saldo inicial"]
        ), masked=("Saldo inicial",) if row and self.balance_hidden else ())

    def categories(self):
        toolbar = self.toolbar()
        self.action(toolbar, "Nova categoria", lambda: self.category_form(), True)
        self.action(toolbar, "Editar", lambda: self.selected(tree, self.category_form))
        tree = self.table([("#0", 400, "w")], grouped=True)
        tree.heading("#0", text="Categoria")
        for category in self.ledger.categories():
            tree.insert("", "end", iid=category, text=category, image=self.category_icon(category))
        tree.bind("<Double-1>", lambda _: self.selected(tree, self.category_form))

    def category_form(self, category=None):
        Form(self, "Categoria", [("Nome", category or "", None)],
             lambda value: self.ledger.save_category(category, value["Nome"]))

    @staticmethod
    def entry_type(row):
        if row["source"] and row["destination"]:
            return "Transferência"
        return "Despesa" if row["source"] else "Receita"

    def transactions(self):
        self.balance_banner(self.ledger.accounts(), self.ledger.balances())
        toolbar = self.toolbar()
        ttk.Button(toolbar, text="+ Nova transação", command=self.entry_form,
                   style="Transaction.TButton").pack(side="left", padx=(0, 8))
        rows = {f"entry-{row['id']}": row for row in self.ledger.entries()}
        if not rows:
            self.empty(self.body, "Nenhuma transação registrada",
                       "Adicione uma transação ou importe um CSV do Zenmoney.")
            return

        def edit(key):
            if key in rows:
                self.entry_form(rows[key])

        def delete(key):
            if key in rows:
                self.remove_entry(rows[key]["id"])

        ttk.Label(toolbar, text="Buscar").pack(side="left", padx=(10, 8))
        search = ttk.Entry(toolbar, textvariable=self.query, width=21)
        search.pack(side="left", padx=(0, 10))
        kinds = ttk.Combobox(toolbar, textvariable=self.kind,
                             values=("Todos", "Despesa", "Receita", "Transferência"),
                             width=15, state="readonly")
        kinds.pack(side="left")
        pane = ttk.Frame(self.body)
        pane.pack(fill="both", expand=True)
        pane.columnconfigure(0, weight=1)
        pane.rowconfigure(0, weight=1)
        listing = ttk.Frame(pane)
        listing.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        detail = ttk.Frame(pane, style="Paper.TFrame", padding=16, width=225)
        detail.grid(row=0, column=1, sticky="ns")
        detail.grid_propagate(False)
        detail.pack_propagate(False)
        tree = self.table([("#0", 206, "w"), ("Conta", 115, "w"), ("Valor", 120, "e")],
                          parent=listing, grouped=True)
        ttk.Label(detail, text="Detalhes", style="Paper.TLabel",
                  font=("Segoe UI", 14, "bold")).pack(anchor="w", pady=(0, 12))
        detail_body = ttk.Frame(detail, style="Paper.TFrame")
        detail_body.pack(fill="both", expand=True)

        def show_detail(_=None):
            for child in detail_body.winfo_children():
                child.destroy()
            selection = tree.selection()
            row = rows.get(selection[0]) if selection else None
            if row is None:
                ttk.Label(detail_body, text="Selecione uma transação para ver os detalhes.",
                          style="Paper.TLabel", wraplength=185, foreground=MUTED).pack(anchor="w")
                return
            kind = self.entry_type(row)
            ttk.Label(detail_body, text=kind, style="Paper.TLabel", foreground=MUTED).pack(anchor="w")
            ttk.Label(detail_body, text=row["category"] or row["payee"] or kind, style="Paper.TLabel",
                      font=("Segoe UI", 15, "bold"), wraplength=185).pack(anchor="w", pady=(4, 11))
            for account, value, currency, sign, color in (
                (row["source_name"], row["spent"], row["source_currency"], "−", RED),
                (row["destination_name"], row["received"], row["destination_currency"], "+", GREEN),
            ):
                if account:
                    ttk.Label(detail_body, text=sign + money(value, currency), style="Paper.TLabel",
                              foreground=color, font=("Segoe UI", 12, "bold"),
                              wraplength=185).pack(anchor="w")
                    ttk.Label(detail_body, text=account, style="Paper.TLabel",
                              foreground=MUTED, wraplength=185).pack(anchor="w", pady=(0, 8))
            for text in (date.fromisoformat(row["day"]).strftime("%d/%m/%Y"), row["payee"], row["comment"]):
                if text:
                    clipped = text if len(text) <= 140 else text[:139] + "…"
                    ttk.Label(detail_body, text=clipped, style="Paper.TLabel",
                              wraplength=185).pack(anchor="w", pady=(0, 5))
            actions = ttk.Frame(detail_body, style="Paper.TFrame")
            actions.pack(side="bottom", anchor="w", pady=(8, 0))
            self.action(actions, "Editar", lambda: edit(selection[0]))
            self.action(actions, "Excluir", lambda: delete(selection[0]))

        def refresh(_=None):
            tree.delete(*tree.get_children())
            query = self.query.get().strip().casefold()
            kind_filter = self.kind.get()
            previous_day = None
            for key, row in rows.items():
                accounts = " → ".join(filter(None, (row["source_name"], row["destination_name"])))
                description = " · ".join(filter(None, (row["payee"], row["comment"])))
                category = row["category"] or ""
                entry_kind = self.entry_type(row)
                day = date.fromisoformat(row["day"])
                searchable = " ".join((row["day"], day.strftime("%d/%m/%Y"), accounts, description, category)).casefold()
                if (kind_filter != "Todos" and kind_filter != entry_kind) or query not in searchable:
                    continue
                if day != previous_day:
                    heading = f"{day.day} de {MONTHS[day.month - 1]}, {WEEKDAYS[day.weekday()]}"
                    tree.insert("", "end", iid=row["day"], text=heading, tags=("day",), open=True)
                    previous_day = day
                if entry_kind == "Transferência":
                    value = "↔ " + money(row["spent"], row["source_currency"])
                elif row["source"]:
                    value = "−" + money(row["spent"], row["source_currency"])
                else:
                    value = "+" + money(row["received"], row["destination_currency"])
                heading = category or description or entry_kind
                tree.insert(row["day"], "end", iid=key, text=heading, values=(accounts, value),
                            image=self.category_icon(category) if entry_kind != "Transferência" else "")
            if not tree.get_children():
                tree.insert("", "end", text="Nenhuma transação encontrada", tags=("day",))
            show_detail()

        search.bind("<KeyRelease>", refresh)
        kinds.bind("<<ComboboxSelected>>", refresh)
        tree.bind("<<TreeviewSelect>>", show_detail)
        tree.bind("<Double-1>", lambda event: edit(tree.identify_row(event.y)))
        tree.bind("<Return>", lambda _: self.selected(tree, edit))
        refresh()

    def entry_form(self, row=None):
        accounts = self.ledger.accounts()
        if not accounts:
            messagebox.showinfo("Nova transação", "Cadastre uma conta para registrar a transação.", parent=self.root)
            self.account_form()
            return
        labels = {f'{item["name"]} ({item["currency"]}) · {item["id"]}': item["id"] for item in accounts}
        by_id = {key: label for label, key in labels.items()}
        choices = ["", *labels]
        fields = [
            ("Data (AAAA-MM-DD)", row["day"] if row else date.today().isoformat(), None),
            ("Categoria", (row["category"] or "") if row else "", ["", *self.ledger.categories()]),
            ("Estabelecimento", row["payee"] if row else "", None),
            ("Observação", row["comment"] if row else "", None),
            ("Conta de saída", by_id.get(row["source"], "") if row else "", choices),
            ("Valor de saída", row["spent"] if row and row["source"] else "", None),
            ("Conta de entrada", by_id.get(row["destination"], "") if row else "", choices),
            ("Valor de entrada", row["received"] if row and row["destination"] else "", None),
        ]
        Form(self, "Editar transação" if row else "Nova transação", fields, lambda value: self.ledger.save_entry(
            row["id"] if row else None, value["Data (AAAA-MM-DD)"], value["Categoria"],
            value["Estabelecimento"], value["Observação"], labels.get(value["Conta de saída"]),
            value["Valor de saída"].strip() or "0", labels.get(value["Conta de entrada"]),
            value["Valor de entrada"].strip() or "0",
        ))

    def remove_entry(self, key):
        if messagebox.askyesno("Excluir transação", "Excluir a transação selecionada?", parent=self.root):
            self.ledger.delete_entry(key)
            self.show()

    def planning(self):
        month = self.month.get()
        budgets = {str(index): row for index, row in enumerate(self.ledger.budgets(month))}
        expenses = defaultdict(lambda: ZERO)
        for row in self.ledger.entries(month):
            if row["source"] and not row["destination"]:
                expenses[row["category"], row["source_currency"]] += Decimal(row["spent"])
        toolbar = self.toolbar()
        self.action(toolbar, "Novo limite", self.budget_form, True)
        def edit(key):
            if key in budgets:
                self.budget_form(budgets[key])

        self.action(toolbar, "Editar", lambda: self.selected(tree, edit))

        def delete(key):
            if key not in budgets:
                return
            row = budgets[key]
            if messagebox.askyesno("Excluir limite", "Excluir o limite selecionado?", parent=self.root):
                self.ledger.delete_budget(month, row["category"], row["currency"])
                self.show()

        self.action(toolbar, "Excluir", lambda: self.selected(tree, delete))
        totals = defaultdict(lambda: [ZERO, ZERO])
        for row in budgets.values():
            totals[row["currency"]][0] += Decimal(row["target"])
        for (_, currency), value in expenses.items():
            totals[currency][1] += value
        self.summary(self.body, [
            ("Limites do mês", [money(values[0], code) for code, values in sorted(totals.items())], INK),
            ("Gastos do mês", [money(values[1], code) for code, values in sorted(totals.items())], RED),
        ])
        ttk.Label(self.body, text="Limites por categoria", font=("Segoe UI", 15, "bold")).pack(
            anchor="w", pady=(2, 10)
        )
        tree = self.table([("Categoria", 175, "w"), ("Limite", 125, "e"), ("Gastos", 125, "e"),
                           ("Disponível", 125, "e"), ("Uso", 70, "e")])
        if not budgets:
            tree.insert("", "end", iid="empty", values=("Nenhum limite cadastrado", "", "", "", ""))
        for key, row in budgets.items():
            category, currency = row["category"], row["currency"]
            target, spent = Decimal(row["target"]), expenses[category, currency]
            tree.insert("", "end", iid=key, values=(
                category, money(target, currency), money(spent, currency), money(target - spent, currency),
                f"{spent / target:.0%}"
            ), tags=("negative",) if spent > target else ())
        tree.bind("<Double-1>", lambda _: self.selected(tree, edit))

    def budget_form(self, row=None):
        categories = self.ledger.categories()
        if not categories:
            messagebox.showinfo("Planejamento", "Cadastre uma categoria para definir o limite.", parent=self.root)
            self.show("Categorias")
            self.category_form()
            return
        month = self.month.get()
        fields = [("Categoria", row["category"] if row else categories[0], categories),
                  ("Moeda", row["currency"] if row else "BRL", None),
                  ("Limite de despesas", row["target"] if row else "", None)]
        previous = (month, row["category"], row["currency"]) if row else None
        Form(self, f"Limite de {month}", fields, lambda value: self.ledger.save_budget(
            month, value["Categoria"], value["Moeda"], value["Limite de despesas"], previous
        ))

    def csv_page(self):
        ttk.Label(self.body, text="Use o CSV de 13 colunas do Zenmoney para transferir transações.",
                  wraplength=600).pack(anchor="w", pady=(0, 16))
        toolbar = self.toolbar()
        self.action(toolbar, "Importar CSV", self.import_csv, True)
        self.action(toolbar, "Exportar CSV", self.export_csv)

    def import_csv(self):
        path = filedialog.askopenfilename(parent=self.root, filetypes=[("CSV", "*.csv"), ("Todos", "*.*")])
        if not path:
            return
        try:
            added, ignored = self.ledger.import_csv(path)
        except ERRORS as error:
            messagebox.showerror("Importar CSV", str(error), parent=self.root)
            return
        messagebox.showinfo("Importar CSV", f"Importadas: {added}\nDuplicatas ignoradas: {ignored}", parent=self.root)

    def export_csv(self):
        path = filedialog.asksaveasfilename(parent=self.root, defaultextension=".csv",
                                           initialfile="transacoes.csv", filetypes=[("CSV", "*.csv")])
        if not path:
            return
        try:
            self.ledger.export_csv(path)
        except ERRORS as error:
            messagebox.showerror("Exportar CSV", str(error), parent=self.root)
            return
        messagebox.showinfo("Exportar CSV", "Arquivo exportado.", parent=self.root)


def main():
    root = tk.Tk()
    root.withdraw()
    data_dir = data_directory()
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        ledger = Ledger(data_dir / "project-money.sqlite3")
    except ERRORS as error:
        messagebox.showerror("Project Money", str(error), parent=root)
        root.destroy()
        return
    App(root, ledger)
    root.deiconify()
    try:
        root.mainloop()
    finally:
        ledger.db.close()


if __name__ == "__main__":
    main()
