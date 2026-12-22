"""ui_allocations.py - Manage Allocations window: Add / Update / Revoke / Remove with confirmation and history."""
import tkinter as tk
from tkinter import ttk, messagebox

import settings as S
import database as D
import widgets as W


def open_allocations(app):
    win = tk.Toplevel(app.root)
    win.title('Manage Allocated Credits')
    sh = win.winfo_screenheight()
    win.geometry(f'780x{min(660, sh - 90)}+{max((win.winfo_screenwidth() - 780) // 2, 0)}+10')
    win.configure(bg=W.BG)
    win.transient(app.root)
    names = {S.BRAND_NAME[k]: k for k in S.BRAND_NAME}
    brand = tk.StringVar(value=S.BRAND_NAME[app.brand])
    country = tk.StringVar(value=S.COUNTRIES[0])
    amount = tk.StringVar()
    cur = tk.StringVar()

    tk.Label(win, text='⚙  Allocation Management', font=(W.F, 17, 'bold'), bg=W.BG, fg=W.TXT).pack(anchor='w', padx=24, pady=(18, 8))
    card = W.RoundCard(win, radius=16, pad=18)
    card.pack(fill='x', padx=22)
    b = card.body
    g = tk.Frame(b, bg='white')
    g.pack(fill='x')
    for i, (lbl, var, vals) in enumerate([('Brand', brand, list(names)), ('Country', country, S.COUNTRIES)]):
        tk.Label(g, text=lbl, font=(W.F, 10), bg='white', fg=W.MUTED).grid(row=0, column=i, sticky='w', padx=(0, 24))
        ttk.Combobox(g, textvariable=var, values=vals, state='readonly', width=26).grid(row=1, column=i, padx=(0, 24), ipady=3)
    tk.Label(b, textvariable=cur, font=(W.F, 17, 'bold'), bg='white', fg=W.BLUE).pack(anchor='w', pady=12)
    tk.Label(b, text='Credit amount (whole number)', font=(W.F, 10), bg='white', fg=W.MUTED).pack(anchor='w')
    ebox = W.RoundCard(b, radius=10, pad=4, border='#c6d0de', auto_width=True)
    ebox.pack(anchor='w')
    tk.Entry(ebox.body, textvariable=amount, font=(W.F, 13), width=24, relief='flat', bd=0).pack(ipady=4)

    hist = ttk.Treeview(win, columns=('When', 'Brand', 'Country', 'Action', 'Old', 'New'), show='headings', height=5 if sh < 900 else 9)
    for c, w_ in zip(hist['columns'], (160, 70, 120, 90, 110, 110)):
        hist.heading(c, text=c)
        hist.column(c, width=w_, anchor='center')

    def refresh():
        n = D.get_allocation(names[brand.get()], country.get())
        cur.set(f'Current allocated credits: {S.fmt(n)}')
        hist.delete(*hist.get_children())
        for r in D.audit_log():
            hist.insert('', 'end', values=(r[0], r[1], r[2], r[3], S.fmt(r[4]), S.fmt(r[5])))

    brand.trace_add('write', lambda *a: refresh())
    country.trace_add('write', lambda *a: refresh())

    def change(action):
        try:
            old, new = D.preview_allocation(names[brand.get()], country.get(), action, amount.get())
            if not messagebox.askyesno('Confirm', f'{action}: {brand.get()} / {country.get()}\nOld: {S.fmt(old)}\nNew: {S.fmt(new)}', parent=win):
                return
            D.apply_allocation(names[brand.get()], country.get(), action, amount.get())
            amount.set('')
            refresh()
            app.refresh_local()
        except Exception as exc:
            messagebox.showerror('Allocation error', str(exc), parent=win)

    bar = tk.Frame(b, bg='white')
    bar.pack(anchor='w', pady=(14, 0))
    for a, col in [('Add', '#2e7d32'), ('Update', W.BLUE), ('Revoke', W.ORANGE), ('Remove', W.RED)]:
        W.RoundButton(bar, a, lambda x=a: change(x), col, padx=22, pady=7, font=(W.F, 11, 'bold')).pack(side='left', padx=(0, 8))
    tk.Label(win, text='Change history', font=(W.F, 12, 'bold'), bg=W.BG, fg=W.TXT).pack(anchor='w', padx=24, pady=(14, 0))
    hist.pack(fill='both', expand=True, padx=22, pady=(4, 18))
    refresh()