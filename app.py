"""Project Money desktop application."""
import csv
import os
import sqlite3
import tkinter as tk
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from ledger import Ledger, ZERO, iso_day

BG = "#f3f5f8"
INK = "#172739"
MUTED = "#506477"
NAV = "#132738"
ACCENT = "#006b60"
ERRORS = (ValueError, OSError, csv.Error, sqlite3.Error)


def money(value, currency):
    value = Decimal(value)
    places = max(2, -value.normalize().as_tuple().exponent)
    formatted = f"{value:,.{places}f}".translate(str.maketrans(",.", ".,"))
    return f"{currency} {formatted}"


def month_offset(month, offset):
    year, number = map(int, month.split("-"))
    year, index = divmod(year * 12 + number - 1 + offset, 12)
    return f"{year:04d}-{index + 1:02d}"


class Form(tk.Toplevel):
    def __init__(self, app, title, fields, on_save):
        super().__init__(app.root)
        self.title(title)
        self.transient(app.root)
        self.resizable(False, False)
        self.values = {}
        frame = ttk.Frame(self, padding=22)
        frame.pack()
        first = None
        for index, (label, value, choices) in enumerate(fields):
            ttk.Label(frame, text=label).grid(row=index, column=0, sticky="w", padx=(0, 16), pady=5)
            variable = tk.StringVar(self, value)
            self.values[label] = variable
            if choices is None:
                control = ttk.Entry(frame, textvariable=variable, width=38)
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
    def __init__(self, root, ledger):
        self.root, self.ledger = root, ledger
        self.page = "Visão geral"
        self.month = tk.StringVar(value=date.today().isoformat()[:7])
        self.query = tk.StringVar()
        self.kind = tk.StringVar(value="Todos")
        root.title("Project Money")
        root.geometry("1160x730")
        root.minsize(900, 580)
        root.configure(bg=BG)
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure(".", font=("Segoe UI", 10))
        style.configure("TFrame", background=BG)
        style.configure("TLabel", background=BG, foreground=INK)
        style.configure("TButton", padding=(10, 6))
        style.configure("Accent.TButton", foreground="white", background=ACCENT)
        style.map("Accent.TButton", background=[("active", "#00574d")])
        style.configure("Treeview", background="white", fieldbackground="white", foreground=INK, rowheight=34)
        style.configure("Treeview.Heading", background="#e5ebf2", foreground=INK, padding=(8, 8))
        style.map("Treeview", background=[("selected", "#d1ece6")], foreground=[("selected", INK)])

        sidebar = tk.Frame(root, bg=NAV, width=186)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        tk.Label(sidebar, text="Project Money", bg=NAV, fg="white", font=("Segoe UI", 16, "bold"),
                 anchor="w", padx=18).pack(fill="x", pady=(30, 24))
        self.navigation = {}
        for page in ("Visão geral", "Transações", "Contas", "Categorias", "Planejamento", "Importar e exportar"):
            button = tk.Button(sidebar, text=page, bg=NAV, fg="#d6e1ea",
                               activebackground="#265265", activeforeground="white",
                               anchor="w", relief="flat", bd=0, padx=18, pady=10,
                               font=("Segoe UI", 10), cursor="hand2",
                               command=lambda selected=page: self.show(selected))
            button.pack(fill="x")
            self.navigation[page] = button
        self.body = ttk.Frame(root, padding=(28, 22))
        self.body.pack(side="left", expand=True, fill="both")
        self.show()

    def show(self, page=None):
        if page:
            self.page = page
        for name, button in self.navigation.items():
            button.configure(bg="#265265" if name == self.page else NAV,
                             fg="white" if name == self.page else "#d6e1ea")
        for child in self.body.winfo_children():
            child.destroy()
        header = ttk.Frame(self.body)
        header.pack(fill="x", pady=(0, 18))
        ttk.Label(header, text=self.page, font=("Segoe UI", 25, "bold")).pack(side="left")
        if self.page in ("Visão geral", "Planejamento"):
            month = ttk.Frame(header)
            month.pack(side="right")
            ttk.Button(month, text="‹", width=2, command=lambda: self.shift_month(-1)).pack(side="left")
            ttk.Label(month, textvariable=self.month, padding=(12, 0)).pack(side="left")
            ttk.Button(month, text="›", width=2, command=lambda: self.shift_month(1)).pack(side="left")
        pages = {
            "Visão geral": self.overview, "Transações": self.transactions,
            "Contas": self.accounts, "Categorias": self.categories,
            "Planejamento": self.planning, "Importar e exportar": self.csv_page,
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

    def table(self, columns):
        container = ttk.Frame(self.body)
        container.pack(fill="both", expand=True)
        tree = ttk.Treeview(container, columns=[column[0] for column in columns], show="headings", selectmode="browse")
        scroll = ttk.Scrollbar(container, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)
        for label, width, align in columns:
            tree.heading(label, text=label, anchor=align)
            tree.column(label, width=width, minwidth=55, anchor=align)
        return tree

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

        cards = ttk.Frame(self.body)
        cards.pack(fill="x", pady=(0, 24))
        for index, label in enumerate(("Saldo atual", "Receitas do mês", "Despesas do mês")):
            card = tk.Frame(cards, bg="white", padx=17, pady=15)
            card.pack(side="left", fill="both", expand=True, padx=(0, 10 if index < 2 else 0))
            tk.Label(card, text=label, bg="white", fg=MUTED, font=("Segoe UI", 10)).pack(anchor="w")
            values = [money(values[index], currency) for currency, values in sorted(totals.items())]
            summary = "\n".join(values[:4]) or money(ZERO, "BRL")
            if len(values) > 4:
                summary += f"\n+ {len(values) - 4} moedas em Contas"
            tk.Label(card, text=summary, bg="white", fg=INK, justify="left",
                     font=("Segoe UI", 15, "bold")).pack(anchor="w", pady=(4, 0))
        ttk.Label(self.body, text="Despesas por categoria", font=("Segoe UI", 14, "bold")).pack(anchor="w", pady=(0, 8))
        tree = self.table([("Categoria", 240, "w"), ("Moeda", 75, "w"), ("Total do mês", 140, "e")])
        for (category, currency), value in sorted(expenses.items(), key=lambda item: (item[0][1], -item[1])):
            tree.insert("", "end", values=(category, currency, money(value, currency)))

    def accounts(self):
        rows = {str(row["id"]): row for row in self.ledger.accounts()}
        balances = self.ledger.balances()
        toolbar = self.toolbar()
        self.action(toolbar, "Nova conta", lambda: self.account_form(), True)
        self.action(toolbar, "Editar", lambda: self.selected(tree, lambda key: self.account_form(rows[key])))
        tree = self.table([("Conta", 240, "w"), ("Moeda", 75, "w"), ("Saldo inicial", 140, "e"),
                           ("Saldo atual", 140, "e")])
        for key, row in rows.items():
            currency = row["currency"]
            tree.insert("", "end", iid=key, values=(
                row["name"], currency, money(row["opening"], currency), money(balances[row["id"]], currency)
            ))
        tree.bind("<Double-1>", lambda _: self.selected(tree, lambda key: self.account_form(rows[key])))

    def account_form(self, row=None):
        fields = [("Nome", row["name"] if row else "", None), ("Moeda", row["currency"] if row else "BRL", None),
                  ("Saldo inicial", row["opening"] if row else "0", None)]
        Form(self, "Editar conta" if row else "Nova conta", fields, lambda value: self.ledger.save_account(
            row["id"] if row else None, value["Nome"], value["Moeda"], value["Saldo inicial"]
        ))

    def categories(self):
        toolbar = self.toolbar()
        self.action(toolbar, "Nova categoria", lambda: self.category_form(), True)
        self.action(toolbar, "Editar", lambda: self.selected(tree, self.category_form))
        tree = self.table([("Categoria", 400, "w")])
        for category in self.ledger.categories():
            tree.insert("", "end", iid=category, values=(category,))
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
        toolbar = self.toolbar()
        self.action(toolbar, "Nova transação", self.entry_form, True)
        self.action(toolbar, "Editar", lambda: self.selected(tree, lambda key: self.entry_form(rows[key])))
        self.action(toolbar, "Excluir", lambda: self.selected(tree, self.remove_entry))
        filters = self.toolbar()
        ttk.Label(filters, text="Buscar").pack(side="left", padx=(0, 8))
        search = ttk.Entry(filters, textvariable=self.query, width=25)
        search.pack(side="left", padx=(0, 10))
        kinds = ttk.Combobox(filters, textvariable=self.kind,
                             values=("Todos", "Despesa", "Receita", "Transferência"),
                             width=15, state="readonly")
        kinds.pack(side="left")
        tree = self.table([("Data", 90, "w"), ("Descrição", 163, "w"), ("Categoria", 120, "w"),
                           ("Conta", 133, "w"), ("Saída", 105, "e"), ("Entrada", 105, "e")])
        rows = {str(row["id"]): row for row in self.ledger.entries()}

        def refresh(_=None):
            tree.delete(*tree.get_children())
            query = self.query.get().strip().casefold()
            kind = self.kind.get()
            for key, row in rows.items():
                accounts = " → ".join(filter(None, (row["source_name"], row["destination_name"])))
                description = " · ".join(filter(None, (row["payee"], row["comment"])))
                category = row["category"] or ""
                searchable = " ".join((row["day"], accounts, description, category)).casefold()
                if (kind != "Todos" and kind != self.entry_type(row)) or query not in searchable:
                    continue
                tree.insert("", "end", iid=key, values=(
                    row["day"], description, category, accounts,
                    money(row["spent"], row["source_currency"]) if row["source"] else "",
                    money(row["received"], row["destination_currency"]) if row["destination"] else "",
                ))

        search.bind("<KeyRelease>", refresh)
        kinds.bind("<<ComboboxSelected>>", refresh)
        tree.bind("<Double-1>", lambda _: self.selected(tree, lambda key: self.entry_form(rows[key])))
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
        self.action(toolbar, "Editar", lambda: self.selected(tree, lambda key: self.budget_form(budgets[key])))

        def delete(key):
            row = budgets[key]
            if messagebox.askyesno("Excluir limite", "Excluir o limite selecionado?", parent=self.root):
                self.ledger.delete_budget(month, row["category"], row["currency"])
                self.show()

        self.action(toolbar, "Excluir", lambda: self.selected(tree, delete))
        tree = self.table([("Categoria", 175, "w"), ("Limite", 130, "e"), ("Despesas", 130, "e"),
                           ("Disponível", 130, "e")])
        for key, row in budgets.items():
            category, currency = row["category"], row["currency"]
            target, spent = Decimal(row["target"]), expenses[category, currency]
            tree.insert("", "end", iid=key, values=(
                category, money(target, currency), money(spent, currency), money(target - spent, currency)
            ))
        tree.bind("<Double-1>", lambda _: self.selected(tree, lambda key: self.budget_form(budgets[key])))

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
    data_dir = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Project Money"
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
