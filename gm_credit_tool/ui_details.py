"""ui_details.py - View Details window: country-wise grid (like your Excel sheet) + Copy / Email."""
import tkinter as tk

import settings as S
import reports as R
import widgets as W
from ui_email import open_email_dialog


def open_details(app, snap):
    win = tk.Toplevel(app.root)
    win.title('Country-wise Details')
    win.configure(bg=W.BG)
    win.transient(app.root)
    wrap = tk.Frame(win, bg=W.BG)
    wrap.pack(fill='both', expand=True, padx=22, pady=18)
    tk.Label(wrap, text=snap['title'], font=(W.F, 15, 'bold'), bg=W.BG, fg=W.TXT, anchor='w').pack(fill='x', pady=(0, 10))

    card = W.RoundCard(wrap, radius=16, pad=12)
    card.pack(fill='both', expand=True)
    grid = W.GridTable(card.body)
    grid.pack(fill='both', expand=True)
    show = lambda r: [S.fmt(v) if isinstance(v, int) else v for v in r]
    bal = snap['kind'] == 'balance'
    t = R.total_row(snap)
    grid.show(snap['columns'], [show(r) for r in snap['rows']], [bal and r[-1] < 0 for r in snap['rows']],
              show(t), bal and t[-1] < 0)
    card.body.pack_propagate(True)

    msg = tk.Label(wrap, text=snap['notes'], font=(W.F, 9), bg=W.BG, fg=W.MUTED, anchor='w', justify='left', wraplength=860)
    msg.pack(fill='x', pady=(8, 0))
    bar = tk.Frame(wrap, bg=W.BG)
    bar.pack(fill='x', pady=(12, 0))

    def do_copy():
        win.clipboard_clear()
        win.clipboard_append(R.to_tsv(snap))
        msg.config(text='Report copied - paste it into Excel or an email.', fg=W.TEAL_D)

    W.RoundButton(bar, '📋  Copy Report', do_copy, W.BLUE, padx=22, pady=9).pack(side='left')
    W.RoundButton(bar, '✉  Send Email', lambda: open_email_dialog(app, snap, win), W.CRIMSON, padx=22, pady=9).pack(side='left', padx=10)
    W.RoundButton(bar, 'Close', win.destroy, '#7b8794', padx=26, pady=9).pack(side='right')
    win.update()
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    ww = min(max(win.winfo_reqwidth(), 900), sw - 20)
    wh = min(win.winfo_reqheight() + 20, sh - 90)
    win.geometry(f'{ww}x{wh}+{max((sw - ww) // 2, 0)}+{max((sh - wh - 60) // 2, 0)}')
    return win