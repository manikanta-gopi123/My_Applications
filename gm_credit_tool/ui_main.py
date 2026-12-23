"""ui_main.py - main window (brand, date range, report type, summary cards, Get Credits / View Details)."""
import queue
import threading
import tkinter as tk
from datetime import datetime, timedelta
from tkinter import messagebox

from tkcalendar import DateEntry

import settings as S
import database as D
import mysql_fetch as M
import reports as R
import widgets as W
from ui_allocations import open_allocations
from ui_details import open_details


def label(parent, text='', size=10, color=W.TXT, bold=False, **kw):
    return tk.Label(parent, text=text, font=(W.F, size, 'bold' if bold else 'normal'), bg=parent.cget('bg'), fg=color, **kw)


class Cancelled(BaseException):
    """Raised when the user clicks Stop. BaseException, so 'except Exception' won't swallow it."""


class App:
    def __init__(self, root):
        self.root = root
        root.title('GM Credit Management')
        root.configure(bg=W.BG)
        W.apply_styles(root)
        self.brand, self.snap, self.busy = 'GM', None, False
        self.q = queue.Queue()
        self.stop_event = threading.Event()
        self.brand_var = tk.StringVar(value='GM')
        self.mode = tk.StringVar(value='balance')
        self._build()
        self._apply_limits(reset=True)
        self._poll()
        self._tick()
        self.refresh_local()
        self._fit_window()

    # ---------------------------------------------------------------- layout
    def _fit_window(self):
        """Size the window to the screen: never taller than the screen, scrollbar appears only if still needed."""
        self.root.update()
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        w = min(1180, sw - 20)
        h = min(self.body.winfo_reqheight(), sh - 90)          # 90 = title bar + taskbar
        self.root.geometry(f'{w}x{h}+{max((sw - w) // 2, 0)}+{max((sh - h - 60) // 2, 0)}')
        self.root.minsize(min(900, w), min(480, h))
        self._fit_scroll()

    def _fit_scroll(self):
        need, have = self.body.winfo_reqheight(), self.canvas.winfo_height()
        self.canvas.configure(scrollregion=(0, 0, self.canvas.winfo_width(), max(need, have)))
        if need > have + 1:
            if not self.vsb.winfo_ismapped():
                self.vsb.pack(side='right', fill='y', before=self.canvas)
        elif self.vsb.winfo_ismapped():
            self.vsb.pack_forget()

    def _wheel(self, e):
        w = self.root.winfo_containing(e.x_root, e.y_root)
        if w is not None and w.winfo_toplevel() is self.root and self.vsb.winfo_ismapped():
            self.canvas.yview_scroll(int(-e.delta / 120), 'units')

    def _build(self):
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        c = self.compact = sh < 900                      # short screens (laptops) get a tighter layout
        gap = 6 if c else 10
        wrap = min(1000, sw - 140)

        # ---- scrollable page
        outer = tk.Frame(self.root, bg=W.BG)
        outer.pack(fill='both', expand=True)
        self.canvas = tk.Canvas(outer, bg=W.BG, highlightthickness=0)
        self.vsb = W.ttk.Scrollbar(outer, orient='vertical', command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vsb.set)
        self.canvas.pack(side='left', fill='both', expand=True)
        body = self.body = tk.Frame(self.canvas, bg=W.BG, padx=20 if c else 28, pady=8 if c else 14)
        self._win = self.canvas.create_window((0, 0), window=body, anchor='nw')
        body.bind('<Configure>', lambda e: self._fit_scroll())
        self.canvas.bind('<Configure>', lambda e: (self.canvas.itemconfigure(self._win, width=e.width), self._fit_scroll()))
        self.root.bind_all('<MouseWheel>', self._wheel, add='+')

        h = tk.Frame(body, bg=W.BG)
        h.pack(fill='x')
        label(h, 'General Motors Credits Management App', 18 if c else 22, W.TXT, True).pack(side='left')
        self.clock = label(h, '', 10 if c else 11, W.TEAL_D, True, justify='right')
        self.clock.pack(side='right')
        if not c:
            label(body, 'Allocations, consumption and balances', 11, W.MUTED).pack(anchor='w', pady=(0, 8))

        top = tk.Frame(body, bg=W.BG)
        top.pack(fill='x')
        top.columnconfigure(0, weight=2, uniform='t')
        top.columnconfigure(1, weight=3, uniform='t')

        # ---- Select Brand
        cp = 12 if c else 18
        bc = W.RoundCard(top, pad=cp)
        bc.grid(row=0, column=0, sticky='nsew', padx=(0, 10))
        label(bc.body, 'Select Brand', 14 if c else 15, W.TXT, True).pack(anchor='w', pady=(0, 6))
        self.seg_brand = W.Segmented(bc.body, [(S.BRAND_NAME['GM'], 'GM'), (S.BRAND_NAME['CAD'], 'CAD')], self.brand_var,
                                     self.switch, vertical=True, font=(W.F, 11 if c else 12), pady=6 if c else 9)
        self.seg_brand.pack(fill='x')
        self.hint_brand = label(bc.body, '', 9, W.MUTED, wraplength=360, justify='left')
        self.hint_brand.pack(anchor='w', pady=(6, 0))

        # ---- Select Date Range (quick buttons share the title row to save height)
        dc = W.RoundCard(top, pad=cp)
        dc.grid(row=0, column=1, sticky='nsew')
        tr = tk.Frame(dc.body, bg='white')
        tr.pack(fill='x', pady=(0, 6))
        label(tr, 'Select Date Range', 14 if c else 15, W.TXT, True).pack(side='left')
        self.quick = []
        for txt, key in reversed([('Today', 't'), ('7 Days', 7), ('30 Days', 30), ('This Month', 'm')]):
            b = W.RoundButton(tr, txt, lambda k=key: self._quick(k), W.MINT, W.MINT_FG, font=(W.F, 9 if c else 10),
                              padx=12 if c else 16, pady=4 if c else 5)
            b.pack(side='right', padx=(6, 0))
            self.quick.append(b)
        row = tk.Frame(dc.body, bg='white')
        row.pack(anchor='w', pady=(4, 0))
        common = dict(width=12, date_pattern='yyyy-mm-dd', state='readonly', font=(W.F, 11 if c else 12), background=W.TEAL,
                      foreground='white', headersbackground=W.TEAL_D, headersforeground='white', selectbackground=W.CRIMSON,
                      normalbackground='white', weekendbackground='#fff3e0', borderwidth=0)
        for i, (lbl, attr) in enumerate([('Start Date', 'd_from'), ('End Date', 'd_to')]):
            f = tk.Frame(row, bg='white')
            f.grid(row=0, column=i, padx=(0, 22))
            label(f, lbl, 10 if c else 11, W.MUTED).pack(anchor='w', pady=(0, 2))
            box = W.RoundCard(f, radius=12, pad=3 if c else 4, border='#c6d0de', auto_width=True)
            box.pack()
            w = DateEntry(box.body, **common)
            w.pack(ipady=2 if c else 3)
            w.bind('<<DateEntrySelected>>', lambda e: self._dates_changed())
            setattr(self, attr, w)
        self.range_lbl = label(dc.body, '', 11 if c else 12, W.TEAL_D, True)
        self.range_lbl.pack(anchor='w', pady=(8, 1))
        self.hint_date = label(dc.body, '', 9, W.MUTED, wraplength=620, justify='left')
        self.hint_date.pack(anchor='w')

        # ---- Report Type
        rc = W.RoundCard(body, pad=9 if c else 14)
        rc.pack(fill='x', pady=(gap, 0))
        rrow = tk.Frame(rc.body, bg='white')
        rrow.pack(fill='x')
        label(rrow, 'Report View', 14 if c else 15, W.TXT, True).pack(side='left', padx=(0, 16))
        self.seg_mode = W.Segmented(rrow, [('Credit Balance Report', 'balance'), ('Credit Usage Report', 'range')], self.mode,
                                    self._mode_changed, pady=5 if c else 7, font=(W.F, 10 if c else 11))
        self.seg_mode.pack(side='left')
        self.btn_rebuild = W.RoundButton(rrow, 'Rebuild Usage Data', self.rebuild, 'white', W.ORANGE, font=(W.F, 10),
                                         pady=5 if c else 6, outline=W.ORANGE)
        self.btn_rebuild.pack(side='right')
        self.btn_manage = W.RoundButton(rrow, 'Manage Credit Allocations', self.manage, 'white', W.TEAL_D, font=(W.F, 10),
                                        pady=5 if c else 6, outline=W.TEAL)
        self.btn_manage.pack(side='right', padx=(0, 8))
        self.mode_hint = label(rc.body, '', 9, W.MUTED)
        if not c:
            self.mode_hint.pack(anchor='w', pady=(6, 0))

        # ---- Summary bar
        sc = W.RoundCard(body, radius=14, pad=6 if c else 9, fill=W.SUMMARY, border='#cfe8df')
        sc.pack(fill='x', pady=(gap, 0))
        self.summary = tk.Label(sc.body, text='', font=(W.F, 10 if c else 11), bg=W.SUMMARY, fg=W.TEAL_D)
        self.summary.pack(anchor='w')

        # ---- Allocated / Consumed / Balance cards (light colours)
        kp = tk.Frame(body, bg=W.BG)
        kp.pack(fill='x', pady=(gap, 0))
        self.kpi = []
        for i in range(3):
            card = W.RoundCard(kp, radius=16, pad=9 if c else 14)
            card.pack(side='left', fill='x', expand=True, padx=(0 if i == 0 else 10, 0))
            cap = tk.Label(card.body, font=(W.F, 9 if c else 10, 'bold'), bg='white', anchor='w')
            cap.pack(fill='x')
            val = tk.Label(card.body, font=(W.F, 20 if c else 24, 'bold'), bg='white', anchor='w')
            val.pack(fill='x')
            self.kpi.append((card, cap, val))

        # ---- Progress bar (fills left to right as days are read)
        self.progress = W.ttk.Progressbar(body, style='Teal.Horizontal.TProgressbar', mode='determinate', maximum=100)
        self.progress.pack(fill='x', pady=(8 if c else 12, 3))
        self.status = label(body, 'Ready.', 10 if c else 11, '#a05a00', anchor='w')
        self.status.pack(fill='x')
        self.note = label(body, '', 8 if c else 9, W.MUTED, anchor='nw', justify='left', wraplength=wrap, height=2)
        self.note.pack(fill='x', pady=(0, 4))

        # ---- Big action buttons
        bb = self.action_bar = tk.Frame(body, bg=W.BG)
        bb.pack(fill='x')
        bb.columnconfigure((0, 1), weight=1, uniform='b')
        self.btn_get = W.RoundButton(bb, 'Refresh Credit Usage', self.get, W.TEAL,
                                     font=(W.F, 13 if c else 14, 'bold'), pady=9 if c else 14)
        self.btn_get.grid(row=0, column=0, sticky='ew', padx=(0, 8))
        self.btn_details = W.RoundButton(bb, 'View Usage Details', self.details, W.BLUE,
                                         font=(W.F, 13 if c else 14, 'bold'), pady=9 if c else 14)
        self.btn_details.grid(row=0, column=1, sticky='ew', padx=(8, 0))

        # ---- Full-width Stop button, shown in place of the two buttons while fetching
        self.btn_stop = W.RoundButton(body, '■  STOP FETCH', self.stop, W.RED,
                                      font=(W.F, 13 if c else 14, 'bold'), pady=9 if c else 14)

    # ---------------------------------------------------------------- helpers
    def _tick(self):
        self.clock.config(text=datetime.now().strftime('%A, %d %B %Y\n%I:%M:%S %p'))
        self.root.after(1000, self._tick)

    def set_status(self, msg, color='#a05a00'):
        self.status.config(text=msg, fg=color)

    @staticmethod
    def _set(widget, d):
        """DateEntry.set_date does nothing while disabled, so unlock it for a moment."""
        st = str(widget.cget('state'))
        widget.configure(state='readonly')
        widget.set_date(d)
        widget.configure(state=st)

    def _limits(self):
        lo = S.first_day(self.brand)
        return lo, max(S.today(), lo)

    def _apply_limits(self, reset=False):
        lo, hi = self._limits()
        for w in (self.d_from, self.d_to):
            w.configure(mindate=lo, maxdate=hi)
            d = w.get_date()
            if reset:
                d = hi if w is self.d_to else max(lo, hi.replace(day=1))
            self._set(w, min(max(d, lo), hi))
        self._mode_changed(refresh=False)

    # ---------------------------------------------------------------- events
    def switch(self):
        if self.busy:
            self.brand_var.set(self.brand)
            self.seg_brand.refresh()
            return
        self.brand = self.brand_var.get()
        self._apply_limits()
        self.refresh_local()

    def _mode_changed(self, refresh=True):
        self.d_from.configure(state='readonly' if self.mode.get() == 'range' else 'disabled')
        self.mode_hint.config(text='Balance report: allocated - consumed, counted through the End Date.'
                              if self.mode.get() == 'balance' else
                              'Consumption only: usage between Start and End Date, no balance shown.')
        if refresh:
            self.refresh_local()

    def _dates_changed(self):
        if self.mode.get() == 'range' and self.d_from.get_date() > self.d_to.get_date():
            self._labels()
            self.set_status('Start date is after End date - pick again from the calendar.')
            return
        self.refresh_local()

    def _quick(self, k):
        if self.busy:
            return
        lo, hi = self._limits()
        t = S.today()
        s = t if k == 't' else (t.replace(day=1) if k == 'm' else t - timedelta(days=k - 1))
        self.mode.set('range')
        self.seg_mode.refresh()
        self._mode_changed(refresh=False)
        self._set(self.d_from, min(max(s, lo), hi))
        self._set(self.d_to, hi)
        self._labels()
        self.get()

    def _labels(self):
        s, e = self.d_from.get_date(), self.d_to.get_date()
        name = S.BRAND_NAME[self.brand]
        if self.mode.get() == 'range':
            days = (e - s).days + 1 if e >= s else 0
            self.range_lbl.config(text=f'{s:%d %b %Y}  →  {e:%d %b %Y}   ({days} day{"s" if days != 1 else ""})')
            self.summary.config(text=f'Summary:   {name}   |   {days} day(s)   |   Consumption only')
        else:
            e2 = max(e, S.BASELINE_DATE[self.brand])
            self.range_lbl.config(text=f'Balance through  {e2:%d %b %Y}')
            self.summary.config(text=f'Summary:   {name}   |   Balance through {e2:%d %b %Y}   |   Allocated - Consumed')

    def refresh_local(self):
        """Show the totals that are already stored on this PC (no MySQL call)."""
        try:
            self._labels()
            s, e = self.d_from.get_date(), self.d_to.get_date()
            if self.mode.get() == 'range' and s > e:
                return
            self.render(R.build_snapshot(self.brand, 'balance' if self.mode.get() == 'balance' else 'country', s, e))
            last = D.last_captured(self.brand)
            if not last:
                self.set_status('No MySQL data stored yet - click Refresh Credit Usage.')
            elif last < S.today().isoformat():
                self.set_status(f'Stored data runs to {last} - click Refresh Credit Usage for the latest.')
            else:
                self.set_status(f'Stored data includes today ({last}). Click Refresh Credit Usage to update.', W.TEAL_D)
        except Exception as exc:
            self.set_status(f'Error: {exc}', W.RED)

    def render(self, snap):
        """Main screen = only the three summary cards. The country grid is in View Details."""
        self.snap = snap
        t = R.total_row(snap)
        if snap['kind'] == 'balance':
            alloc, bal = t[-2], t[-1]
            data = [('Total Allocated Credits', S.fmt(alloc), W.KPI_BLUE),
                    ('Total Credits Used', S.fmt(alloc - bal), W.KPI_ORANGE),
                    ('Available Credit Balance', S.fmt(bal), W.KPI_RED if bal < 0 else W.KPI_GREEN)]
        else:
            days = (snap['end'] - snap['start']).days + 1
            data = [('TOTAL CONSUMPTION', S.fmt(t[-1]), W.KPI_BLUE), ('DAYS SELECTED', str(days), W.KPI_ORANGE),
                    ('PERIOD', f"{snap['start']:%d %b} → {snap['end']:%d %b}", W.KPI_GREEN)]
        for (card, cap, val), (c, v, (fill, border, fcap, fval)) in zip(self.kpi, data):
            card.set_fill(fill, border)
            cap.config(text=c, bg=fill, fg=fcap)
            val.config(text=v, bg=fill, fg=fval)
        self.note.config(text=('Note: ' + snap['notes']) if snap['notes'] else '')

    # ---------------------------------------------------------------- background jobs (UI never freezes)
    def set_busy(self, on, msg=''):
        self.busy = on
        for b in (self.btn_get, self.btn_details, self.btn_rebuild, self.btn_manage, *self.quick):
            b.set_enabled(not on)
        self.seg_brand.set_enabled(not on)
        self.seg_mode.set_enabled(not on)
        if on:
            self.progress['value'] = 0
        elif self.btn_stop.winfo_manager():          # Stop is showing: bring the normal buttons back
            self.btn_stop.pack_forget()
            self.action_bar.pack(fill='x')
        if msg:
            self.set_status(msg, W.BLUE)

    def run_bg(self, fn, done, busy_msg=None):
        if busy_msg:
            self.set_busy(True, busy_msg)

        def worker():
            try:
                self.q.put((done, fn()))
            except Cancelled:
                self.q.put((self._on_cancel, None))
            except Exception as exc:
                self.q.put((self._on_error, exc))
        threading.Thread(target=worker, daemon=True).start()

    def _poll(self):
        try:
            while True:
                cb, arg = self.q.get_nowait()
                cb(arg)
        except queue.Empty:
            pass
        self.root.after(150, self._poll)

    def _on_error(self, exc):
        self.set_busy(False)
        self.set_status('Failed: ' + str(exc).splitlines()[0], W.RED)
        messagebox.showerror('Error', str(exc))

    def _on_progress(self, p):
        if not self.stop_event.is_set():
            i, n = p
            pct = min(100, i * 100 // max(n, 1))
            self.progress['value'] = pct
            self.set_status(f'Processing day {i}/{n}  |  {pct}%', W.BLUE)

    def stop(self):
        if not self.busy or not messagebox.askyesno(
                'Stop Fetch', 'Stop fetching now?\n\nThe remaining days will not be read.'):
            return
        if not self.busy:            # the fetch finished while the question was open
            return
        self.stop_event.set()
        self.btn_stop.set_enabled(False)
        self.set_status('Stopping...', W.ORANGE)

    def _on_cancel(self, _):
        self.set_busy(False)
        self.progress['value'] = 0
        self.refresh_local()
        self.set_status('Fetch stopped by user.', W.ORANGE)

    def _fetch(self, done):
        mode, s, e, brand = self.mode.get(), self.d_from.get_date(), self.d_to.get_date(), self.brand
        if mode == 'range' and s > e:
            return messagebox.showwarning('Dates', 'Start date is after End date.')
        start = s if mode == 'range' else S.first_day(brand)
        snap_mode = 'balance' if mode == 'balance' else 'country'

        def check():
            if self.stop_event.is_set():
                raise Cancelled

        def progress(i, n):
            check()
            self.q.put((self._on_progress, (i, n)))

        def job():
            _n, warn = M.capture(brand, start, e, progress)
            check()
            return R.build_snapshot(brand, snap_mode, s, e, extra=warn)

        self.stop_event.clear()
        self.run_bg(job, done, 'Connecting to MySQL...')
        self.action_bar.pack_forget()
        self.btn_stop.set_enabled(True)
        self.btn_stop.pack(fill='x')

    def get(self):
        if self.busy:
            return

        def done(snap):
            self.set_busy(False)
            self.progress['value'] = 100
            self._labels()
            self.render(snap)
            self.set_status('Credits updated - ' + snap['title'], W.TEAL_D)
        self._fetch(done)

    def details(self):
        if self.busy:
            return

        def done(snap):
            self.set_busy(False)
            self.progress['value'] = 100
            self._labels()
            self.render(snap)
            self.set_status('Credits updated - ' + snap['title'], W.TEAL_D)
            open_details(self, snap)
        self._fetch(done)

    def rebuild(self):
        if self.busy:
            return
        if messagebox.askyesno('Rebuild', f'Delete stored MySQL days for {S.BRAND_NAME[self.brand]} and read them again?\n'
                                          '(Hard-coded baseline and allocations are NOT touched.)'):
            D.clear_daily(self.brand)
            self.get()

    def manage(self):
        if not self.busy:
            open_allocations(self)


if __name__ == '__main__':
    root = tk.Tk()
    App(root)
    root.mainloop()