"""ui_email.py - the 'Send Email' dialog."""
import tkinter as tk
from email.utils import parseaddr
from tkinter import messagebox

import settings as S
import widgets as W
from emailer import send_mail


def open_email_dialog(app, snap, parent):
    try:
        default = ', '.join(S.load_config()['smtp'].get('recipients', []))
    except Exception as exc:
        return messagebox.showerror('Config', str(exc), parent=parent)
    w = tk.Toplevel(parent)
    w.title('Send report by email')
    w.configure(bg=W.BG, padx=26, pady=22)
    w.transient(parent)
    w.grab_set()
    tk.Label(w, text='✉  Send Report', font=(W.F, 16, 'bold'), bg=W.BG, fg=W.CRIMSON).pack(anchor='w')
    tk.Label(w, text='Recipients (separate with commas)', font=(W.F, 10), bg=W.BG, fg=W.MUTED).pack(anchor='w', pady=(12, 4))
    box = W.RoundCard(w, radius=12, pad=6, border='#c6d0de')
    box.pack(fill='x')
    v = tk.StringVar(value=default)
    tk.Entry(box.body, textvariable=v, width=62, font=(W.F, 11), relief='flat', bd=0, bg='white').pack(ipady=5, fill='x')

    def send():
        addrs = [a.strip() for a in v.get().split(',') if a.strip()]
        bad = [a for a in addrs if parseaddr(a)[1] != a or '@' not in a or '.' not in a.split('@')[-1]]
        if not addrs or bad:
            return messagebox.showerror('Invalid email', f'Check: {", ".join(bad) or "no recipients"}', parent=w)
        w.destroy()

        def done(res):
            app.set_busy(False)
            app.set_status('Email sent to ' + res, W.TEAL_D)
            messagebox.showinfo('Email sent', 'Report sent to ' + res)
        app.run_bg(lambda: (send_mail(snap, addrs), ', '.join(addrs))[1], done, 'Sending email...')

    W.RoundButton(w, 'Send', send, W.CRIMSON, padx=30, pady=9, font=(W.F, 12, 'bold')).pack(anchor='e', pady=(16, 0))
