from __future__ import annotations

import tkinter as tk
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from tkinter import messagebox, ttk

from bill_splitter import BillStore, cents_from_text, format_money
from exchange_rate import latest_rate
from storage import migrate_legacy_database

CURRENCIES = ("CNY", "HKD", "USD", "EUR", "JPY")


class SplitBillApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("自动 AA 分账")
        self.geometry("980x680")
        self.minsize(820, 560)
        database = migrate_legacy_database(Path(__file__).resolve().parent)
        self.store = BillStore(database)
        self.current_group_id: int | None = None
        self.current_event_id: int | None = None
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self._style()
        self.show_groups()

    def _style(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Title.TLabel", font=("Arial", 24, "bold"), foreground="#17324d")
        style.configure("Sub.TLabel", font=("Arial", 12), foreground="#617184")
        style.configure("Accent.TButton", font=("Arial", 11, "bold"), padding=(14, 9))
        style.configure("Treeview", rowheight=34, font=("Arial", 11))
        style.configure("Treeview.Heading", font=("Arial", 11, "bold"))

    def clear(self) -> ttk.Frame:
        for child in self.winfo_children():
            child.destroy()
        frame = ttk.Frame(self, padding=28)
        frame.pack(fill="both", expand=True)
        return frame

    def header(self, parent, title: str, subtitle: str = "", back=None):
        bar = ttk.Frame(parent)
        bar.pack(fill="x", pady=(0, 22))
        if back:
            ttk.Button(bar, text="← 返回", command=back).pack(side="left", padx=(0, 18))
        text = ttk.Frame(bar)
        text.pack(side="left")
        ttk.Label(text, text=title, style="Title.TLabel").pack(anchor="w")
        if subtitle:
            ttk.Label(text, text=subtitle, style="Sub.TLabel").pack(anchor="w", pady=(4, 0))
        return bar

    def show_groups(self) -> None:
        frame = self.clear()
        bar = self.header(frame, "我的分账单", "选择已有账单，或建立一个新的分账群组")
        ttk.Button(bar, text="＋ 新建分账单", style="Accent.TButton", command=self.new_group).pack(side="right")
        tree = ttk.Treeview(frame, columns=("people", "events"), show="tree headings")
        tree.heading("#0", text="分账单名称")
        tree.heading("people", text="人数")
        tree.heading("events", text="日期项目数")
        tree.column("#0", width=480)
        tree.column("people", width=120, anchor="center")
        tree.column("events", width=140, anchor="center")
        for row in self.store.groups():
            tree.insert("", "end", iid=str(row["id"]), text=row["name"], values=(row["people_count"], row["event_count"]))
        tree.pack(fill="both", expand=True)
        tree.bind("<Double-1>", lambda _: self.open_selected_group(tree))
        actions = ttk.Frame(frame); actions.pack(fill="x", pady=(14, 0))
        def delete_group():
            selected = tree.selection()
            if not selected:
                messagebox.showinfo("删除分账单", "请先选择一个分账单。")
                return
            name = tree.item(selected[0], "text")
            if messagebox.askyesno("删除分账单", f"确定删除“{name}”吗？\n其中的日期项目和全部消费也会被删除。"):
                self.store.delete_group(int(selected[0]))
                self.show_groups()
        ttk.Button(actions, text="删除选中的分账单", command=delete_group).pack(side="left")
        ttk.Button(actions, text="打开选中的分账单", command=lambda: self.open_selected_group(tree)).pack(side="right")

    def open_selected_group(self, tree) -> None:
        selected = tree.selection()
        if selected:
            self.current_group_id = int(selected[0])
            self.show_events()

    def new_group(self) -> None:
        dialog = tk.Toplevel(self)
        dialog.title("新建分账单")
        dialog.geometry("450x500")
        dialog.transient(self)
        dialog.grab_set()
        body = ttk.Frame(dialog, padding=24)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="分账单名称（例如：周末旅行）").pack(anchor="w")
        name = ttk.Entry(body)
        name.pack(fill="x", pady=(6, 18))
        ttk.Label(body, text="参与人（每行一个名字，至少两人）").pack(anchor="w")
        people = tk.Text(body, height=14, font=("Arial", 12))
        people.pack(fill="both", expand=True, pady=(6, 18))
        def save():
            try:
                self.store.create_group(name.get(), people.get("1.0", "end").splitlines())
                dialog.destroy()
                self.show_groups()
            except ValueError as error:
                messagebox.showerror("无法保存", str(error), parent=dialog)
        ttk.Button(body, text="创建分账单", style="Accent.TButton", command=save).pack(anchor="e")
        name.focus_set()

    def show_events(self) -> None:
        group = self.store.group(self.current_group_id)
        frame = self.clear()
        bar = self.header(frame, group["name"], "双击查看以前的日期项目，或新建项目", self.show_groups)
        ttk.Button(bar, text="＋ 新建日期项目", style="Accent.TButton", command=self.new_event).pack(side="right")
        people_text = "参与人：" + "、".join(row["name"] for row in self.store.people(self.current_group_id))
        ttk.Label(frame, text=people_text, style="Sub.TLabel").pack(anchor="w", pady=(0, 14))
        tree = ttk.Treeview(frame, columns=("date", "currency", "items", "total"), show="tree headings")
        for column, label, width in [("#0", "项目", 330), ("date", "日期", 130), ("currency", "货币", 90), ("items", "条目", 90), ("total", "总金额", 140)]:
            tree.heading(column, text=label)
            tree.column(column, width=width, anchor="w" if column == "#0" else "center")
        for row in self.store.events(self.current_group_id):
            mixed = row["currency_count"] > 1
            currency_text = "多币种" if mixed else row["currency"]
            total_text = "进入查看" if mixed else format_money(row["total_cents"], row["currency"])
            tree.insert("", "end", iid=str(row["id"]), text=row["name"], values=(row["event_date"], currency_text, row["item_count"], total_text))
        tree.pack(fill="both", expand=True)
        tree.bind("<Double-1>", lambda _: self.open_selected_event(tree))
        actions = ttk.Frame(frame); actions.pack(fill="x", pady=(14, 0))
        def delete_event():
            selected = tree.selection()
            if not selected:
                messagebox.showinfo("删除日期项目", "请先选择一个日期项目。")
                return
            name = tree.item(selected[0], "text")
            if messagebox.askyesno("删除日期项目", f"确定删除“{name}”吗？\n其中的全部消费记录也会被删除。"):
                self.store.delete_event(int(selected[0]))
                self.show_events()
        ttk.Button(actions, text="删除选中的项目", command=delete_event).pack(side="left")
        ttk.Button(actions, text="打开选中的项目", command=lambda: self.open_selected_event(tree)).pack(side="right")

    def open_selected_event(self, tree) -> None:
        selected = tree.selection()
        if selected:
            self.current_event_id = int(selected[0])
            self.show_event()

    def new_event(self) -> None:
        dialog = tk.Toplevel(self)
        dialog.title("新建日期项目")
        dialog.geometry("420x330")
        dialog.transient(self); dialog.grab_set()
        body = ttk.Frame(dialog, padding=24); body.pack(fill="both", expand=True)
        ttk.Label(body, text="项目名称").pack(anchor="w")
        name = ttk.Entry(body); name.pack(fill="x", pady=(5, 14))
        ttk.Label(body, text="日期（YYYY-MM-DD）").pack(anchor="w")
        date_entry = ttk.Entry(body); date_entry.insert(0, date.today().isoformat()); date_entry.pack(fill="x", pady=(5, 14))
        ttk.Label(body, text="货币").pack(anchor="w")
        currency = ttk.Combobox(body, values=CURRENCIES, state="readonly")
        currency.set("CNY"); currency.pack(fill="x", pady=(5, 20))
        def save():
            try:
                date.fromisoformat(date_entry.get())
                self.current_event_id = self.store.create_event(self.current_group_id, name.get(), date_entry.get(), currency.get())
                dialog.destroy(); self.show_event()
            except ValueError as error:
                messagebox.showerror("无法保存", f"请检查名称和日期格式。\n{error}", parent=dialog)
        ttk.Button(body, text="创建并开始录入", style="Accent.TButton", command=save).pack(anchor="e")

    def show_event(self) -> None:
        event = self.store.event(self.current_event_id)
        frame = self.clear()
        bar = self.header(frame, event["name"], event["event_date"], self.show_events)
        ttk.Button(bar, text="查看最终账单", style="Accent.TButton", command=self.show_summary).pack(side="right")
        form = ttk.LabelFrame(frame, text="录入一笔消费", padding=16)
        form.pack(fill="x", pady=(0, 18))
        top = ttk.Frame(form); top.pack(fill="x")
        ttk.Label(top, text="物品 / 消费名称").grid(row=0, column=0, sticky="w")
        ttk.Label(top, text="金额").grid(row=0, column=1, sticky="w", padx=(12, 0))
        ttk.Label(top, text="货币").grid(row=0, column=2, sticky="w", padx=(12, 0))
        item_name = ttk.Entry(top, width=42); item_name.grid(row=1, column=0, sticky="ew", pady=(4, 12))
        amount = ttk.Entry(top, width=18); amount.grid(row=1, column=1, padx=(12, 0), pady=(4, 12))
        item_currency = ttk.Combobox(top, values=CURRENCIES, state="readonly", width=10)
        item_currency.set(event["currency"]); item_currency.grid(row=1, column=2, padx=(12, 0), pady=(4, 12))
        top.columnconfigure(0, weight=1)
        ttk.Label(form, text="使用人（再次点击已勾选的人即可取消）").pack(anchor="w")
        checks = ttk.Frame(form); checks.pack(fill="x", pady=(6, 12))
        variables = {}
        for index, person in enumerate(self.store.people(event["group_id"])):
            variable = tk.BooleanVar()
            variables[person["id"]] = variable
            ttk.Checkbutton(checks, text=person["name"], variable=variable).grid(row=index // 6, column=index % 6, sticky="w", padx=(0, 16), pady=3)
        actions = ttk.Frame(form); actions.pack(fill="x")
        ttk.Button(actions, text="全选", command=lambda: [v.set(True) for v in variables.values()]).pack(side="left")
        ttk.Button(actions, text="清除选择", command=lambda: [v.set(False) for v in variables.values()]).pack(side="left", padx=8)
        editing_item_id = tk.IntVar(value=0)
        batch_item_ids: list[int] = []
        save_button = ttk.Button(actions, text="添加这笔消费", style="Accent.TButton")
        cancel_button = ttk.Button(actions, text="取消编辑")
        def reset_form():
            batch_item_ids.clear()
            editing_item_id.set(0)
            item_name.delete(0, "end"); amount.delete(0, "end")
            for variable in variables.values(): variable.set(False)
            item_currency.set(event["currency"])
            save_button.configure(text="添加这笔消费")
            cancel_button.pack_forget()
            item_name.focus_set()
        def add_or_update():
            try:
                selected = [person_id for person_id, variable in variables.items() if variable.get()]
                if batch_item_ids:
                    replacement_name = item_name.get().strip()
                    replacement_amount = cents_from_text(amount.get()) if amount.get().strip() else None
                    replacement_currency = item_currency.get().strip()
                    for item_id in batch_item_ids:
                        original = self.store.item(item_id)
                        original_people = [int(value) for value in original["person_ids"].split(",")]
                        self.store.update_item(
                            item_id,
                            replacement_name or original["name"],
                            replacement_amount if replacement_amount is not None else original["amount_cents"],
                            selected or original_people,
                            replacement_currency or original["currency"],
                        )
                elif editing_item_id.get():
                    amount_cents = cents_from_text(amount.get())
                    self.store.update_item(editing_item_id.get(), item_name.get(), amount_cents, selected, item_currency.get())
                else:
                    amount_cents = cents_from_text(amount.get())
                    self.store.add_item(self.current_event_id, item_name.get(), amount_cents, selected, item_currency.get())
                self.show_event()
            except (ValueError, ArithmeticError):
                messagebox.showerror("无法保存", "请检查名称、金额和使用人。批量编辑时，留空字段会保持原值。")
        save_button.configure(command=add_or_update)
        save_button.pack(side="right")
        cancel_button.configure(command=reset_form)
        items = self.store.items(self.current_event_id)
        tree = ttk.Treeview(frame, columns=("currency", "amount", "people"), show="tree headings", selectmode="extended")
        tree.heading("#0", text="物品 / 消费"); tree.heading("currency", text="货币"); tree.heading("amount", text="金额"); tree.heading("people", text="使用人")
        tree.column("#0", width=260); tree.column("currency", width=80, anchor="center"); tree.column("amount", width=130, anchor="center"); tree.column("people", width=390)
        for row in items:
            tree.insert("", "end", iid=str(row["id"]), text=row["name"], values=(row["currency"], format_money(row["amount_cents"], row["currency"]), row["people_names"]))
        tree.pack(fill="both", expand=True)
        def load_selected_for_edit(_event=None):
            selected = tree.selection()
            if not selected:
                return
            if len(selected) > 1:
                batch_item_ids[:] = [int(value) for value in selected]
                editing_item_id.set(0)
                item_name.delete(0, "end")
                amount.delete(0, "end")
                item_currency.set("")
                for variable in variables.values(): variable.set(False)
                save_button.configure(text=f"保存对 {len(selected)} 条记录的修改")
                cancel_button.pack(side="right", padx=(0, 8))
                return
            batch_item_ids.clear()
            row = self.store.item(int(selected[0]))
            editing_item_id.set(row["id"])
            item_name.delete(0, "end"); item_name.insert(0, row["name"])
            amount.delete(0, "end"); amount.insert(0, f'{row["amount_cents"] / 100:.2f}')
            item_currency.set(row["currency"])
            chosen = {int(value) for value in row["person_ids"].split(",")}
            for person_id, variable in variables.items(): variable.set(person_id in chosen)
            save_button.configure(text="保存修改")
            cancel_button.pack(side="right", padx=(0, 8))
        tree.bind("<<TreeviewSelect>>", load_selected_for_edit)
        def delete_selected():
            selected = tree.selection()
            if selected and messagebox.askyesno("删除", f"确定删除选中的 {len(selected)} 条消费吗？"):
                for item_id in selected:
                    self.store.delete_item(int(item_id))
                self.show_event()
        bottom_actions = ttk.Frame(frame); bottom_actions.pack(fill="x", pady=(10, 0))
        ttk.Label(bottom_actions, text="提示：按住 Command/Ctrl 或 Shift 可多选").pack(side="left")
        ttk.Button(bottom_actions, text="删除选中消费", command=delete_selected).pack(side="right")
        item_name.focus_set()

    def show_summary(self) -> None:
        event = self.store.event(self.current_event_id)
        rows = self.store.summary(self.current_event_id)
        frame = self.clear()
        self.header(frame, "最终账单", f'{event["name"]} · {event["event_date"]}', self.show_event)
        total_bar = ttk.Frame(frame); total_bar.pack(fill="x", pady=(0, 18))
        total_label = ttk.Label(total_bar, text="请选择输出货币并生成", font=("Arial", 20, "bold"), foreground="#167354"); total_label.pack(side="left")
        controls = ttk.Frame(frame); controls.pack(fill="x", pady=(0, 16))
        ttk.Label(controls, text="最终输出货币：").pack(side="left")
        output_currency = ttk.Combobox(controls, values=CURRENCIES, state="readonly", width=10); output_currency.set("CNY"); output_currency.pack(side="left")
        ttk.Label(controls, text="汇率方式：").pack(side="left", padx=(18, 0))
        rate_mode = tk.StringVar(value="自动")
        mode_selector = ttk.Combobox(controls, values=("自动", "手动"), textvariable=rate_mode, state="readonly", width=8)
        mode_selector.pack(side="left")
        rate_area = ttk.LabelFrame(frame, text="本次使用的汇率（点击可编辑）", padding=10)
        rate_area.pack(fill="x", pady=(0, 14))
        tree = ttk.Treeview(frame, columns=("total", "details"), show="tree headings")
        tree.heading("#0", text="参与人"); tree.heading("total", text="应承担"); tree.heading("details", text="消费明细")
        tree.column("#0", width=160)
        tree.column("total", width=180, anchor="center")
        tree.column("details", width=500, anchor="center")
        rate_note = tk.StringVar(value="不同币种将使用最新公开参考汇率换算。")
        person_details: dict[str, list[str]] = {}
        current_rates: dict[str, Decimal] = {}

        def enter_manual_rates(initial_left=None, initial_right=None):
            rate_mode.set("手动")
            target = output_currency.get()
            sources = sorted({row.currency for row in rows if row.currency != target})
            dialog = tk.Toplevel(self)
            dialog.title("输入或修改汇率")
            dialog.geometry("590x260")
            dialog.transient(self); dialog.grab_set()
            body = ttk.Frame(dialog, padding=24); body.pack(fill="both", expand=True)
            ttk.Label(body, text="设置通用货币等价关系", font=("Arial", 14, "bold")).pack(anchor="w", pady=(0, 14))
            equation = ttk.Frame(body); equation.pack(fill="x")
            left_amount = ttk.Entry(equation, width=12); left_amount.insert(0, "1"); left_amount.pack(side="left")
            left_currency = ttk.Combobox(equation, values=CURRENCIES, state="readonly", width=8)
            left_currency.set(initial_left or (sources[0] if sources else "CNY")); left_currency.pack(side="left", padx=(6, 12))
            ttk.Label(equation, text="=").pack(side="left", padx=8)
            right_amount = ttk.Entry(equation, width=12); right_amount.pack(side="left", padx=(12, 0))
            right_currency = ttk.Combobox(equation, values=CURRENCIES, state="readonly", width=8)
            right_currency.set(initial_right or target); right_currency.pack(side="left", padx=(6, 0))
            def load_existing(_event=None):
                left, right = left_currency.get(), right_currency.get()
                existing = self.store.resolve_global_exchange_rate(left, right)
                right_amount.delete(0, "end")
                if existing is not None:
                    right_amount.insert(0, str(existing))
            left_currency.bind("<<ComboboxSelected>>", load_existing)
            right_currency.bind("<<ComboboxSelected>>", load_existing)
            load_existing()
            ttk.Label(body, text="左右币种和金额都可自由填写。系统会保存双向汇率，并用于所有账单及输出货币。", style="Sub.TLabel").pack(anchor="w", pady=(16, 12))
            def save_manual():
                try:
                    self.store.save_global_exchange_rate(
                        left_currency.get(), left_amount.get(), right_currency.get(), right_amount.get()
                    )
                    dialog.destroy()
                    generate_summary()
                except Exception:
                    messagebox.showerror("无法保存", "请选择两种不同货币，并填写大于 0 的有效金额。", parent=dialog)
            ttk.Button(body, text="保存并立即刷新", style="Accent.TButton", command=save_manual).pack(anchor="e")

        def show_rate_buttons(target: str, rates: dict[str, Decimal], origins: dict[str, str]):
            for child in rate_area.winfo_children(): child.destroy()
            sources = sorted(source for source in rates if source != target)
            if not sources:
                ttk.Label(rate_area, text="无需换汇").pack(side="left")
                return
            for source in sources:
                suffix = origins.get(source, "联网参考")
                button = ttk.Button(
                    rate_area,
                    text=f"1 {source} = {rates[source]} {target}（{suffix}）",
                    command=lambda source=source: enter_manual_rates(source, target),
                )
                button.pack(side="left", padx=(0, 8))

        def generate_summary():
            target = output_currency.get()
            legacy_saved = self.store.saved_exchange_rates(self.current_event_id, target)
            current_rates.clear()
            try:
                currencies = {row.currency for row in rows}
                rates = {}
                origins = {}
                for source in currencies:
                    if source == target:
                        rates[source] = Decimal("1")
                    elif rate_mode.get() == "自动":
                        rates[source] = latest_rate(source, target)[0]
                        origins[source] = "自动联网"
                    else:
                        global_rate = self.store.resolve_global_exchange_rate(source, target)
                        if global_rate is not None:
                            rates[source] = global_rate
                            origins[source] = "已保存"
                        elif source in legacy_saved:
                            rates[source] = legacy_saved[source]
                            origins[source] = "已保存"
                        else:
                            rate_note.set(f"手动模式缺少 {source} → {target} 的汇率。")
                            if messagebox.askyesno("缺少手动汇率", f"尚未保存 {source} → {target} 的换算关系。\n现在输入吗？"):
                                enter_manual_rates(source, target)
                            return
            except Exception as error:
                rate_note.set("自动获取汇率失败，可以切换到手动模式。")
                if messagebox.askyesno("自动汇率不可用", f"无法取得 {source} → {target} 的在线汇率。\n是否切换到手动模式？\n\n{error}"):
                    rate_mode.set("手动")
                    generate_summary()
                return
            current_rates.update(rates)
            totals, details = {}, {}
            for row in rows:
                converted = int((Decimal(row.share_cents) * rates[row.currency]).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
                totals[row.person_name] = totals.get(row.person_name, 0) + converted
                original = format_money(row.share_cents, row.currency)
                details.setdefault(row.person_name, []).append(f"{row.item_name} {original} → {format_money(converted, target)}")
            person_details.clear(); person_details.update(details)
            converted_total = sum(totals.values())
            total_label.configure(text=f"换算后总计：{format_money(converted_total, target)}")
            for child in tree.get_children(): tree.delete(child)
            for person in self.store.people(event["group_id"]):
                name = person["name"]
                count = len(details.get(name, []))
                detail_text = f"点击查看全部明细（{count} 项）" if count else "无消费"
                tree.insert("", "end", iid=f"person_{person['id']}", text=name, values=(format_money(totals.get(name, 0), target), detail_text))
            used = "，".join(f"1 {source} = {rates[source]} {target}" for source in sorted(rates) if source != target)
            prefix = "当前汇率："
            rate_note.set(prefix + (used or "无需换算"))
            show_rate_buttons(target, rates, origins)

        def show_person_details(mouse_event):
            if tree.identify_column(mouse_event.x) != "#2": return
            item_id = tree.identify_row(mouse_event.y)
            if not item_id: return
            name = tree.item(item_id, "text")
            lines = person_details.get(name, [])
            if not lines: return
            dialog = tk.Toplevel(self); dialog.title(f"{name} 的完整消费明细"); dialog.geometry("720x480"); dialog.transient(self)
            body = ttk.Frame(dialog, padding=20); body.pack(fill="both", expand=True)
            ttk.Label(body, text=f"{name} 的消费明细", font=("Arial", 18, "bold")).pack(anchor="w", pady=(0, 12))
            text_box = tk.Text(body, wrap="word", font=("Arial", 12), padx=10, pady=10)
            scroll = ttk.Scrollbar(body, orient="vertical", command=text_box.yview)
            text_box.configure(yscrollcommand=scroll.set)
            text_box.pack(side="left", fill="both", expand=True); scroll.pack(side="right", fill="y")
            text_box.insert("1.0", "\n\n".join(f"{index}. {line}" for index, line in enumerate(lines, 1)))
            text_box.configure(state="disabled")
        tree.bind("<ButtonRelease-1>", show_person_details)
        ttk.Button(controls, text="设置手动汇率", command=enter_manual_rates).pack(side="left", padx=(10, 0))
        output_currency.bind("<<ComboboxSelected>>", lambda _event: generate_summary())
        mode_selector.bind("<<ComboboxSelected>>", lambda _event: generate_summary())
        footer = ttk.Frame(frame)
        footer.pack(side="bottom", fill="x", pady=(10, 0))
        ttk.Label(footer, textvariable=rate_note, style="Sub.TLabel").pack(anchor="w")
        ttk.Label(
            footer,
            text="注：自动汇率仅供参考，不等于微信最终结算价；以微信支付账单实际扣款为准。无法整除的分币会依参与人顺序分配。",
            style="Sub.TLabel",
        ).pack(anchor="w", pady=(4, 0))
        tree.pack(fill="both", expand=True)
        generate_summary()

    def on_close(self) -> None:
        self.store.close()
        self.destroy()


if __name__ == "__main__":
    SplitBillApp().mainloop()
