"""ui_main.py - main window (brand, date range, report type, summary cards, Get Credits / View Details)."""
import queue
import threading
import tkinter as tk
from tkinter import font as tkfont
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


# ---- look of the main screen (change colours and font here)
FONT = 'Segoe UI'
NAVY, PAGE, CARD, INK, GREY = '#1d3a6e', '#ffffff', '#ffffff', '#172033', '#667085'
BLUE, BLUE_DK, SOFT, SOFT_DK, RED, RED_DK = '#2f6fdb', '#255bb8', '#eef4ff', '#dbe7fd', '#d64545', '#b93636'
# light tints for the three figure cards
TEAL, TEAL_DK, TEAL_OFF = '#00897b', '#00736a', '#9fccc6'
TINT_BLUE, TINT_AMBER, TINT_GREEN, TINT_RED = '#eaf2ff', '#fff4e0', '#e8f7ee', '#fdecec'


def text(parent, value='', size=10, color=INK, bold=False, **kw):
    return tk.Label(parent, text=value, font=(FONT, size, 'bold' if bold else 'normal'), bg=parent.cget('bg'), fg=color, **kw)


class Btn(tk.Canvas):
    """Button with rounded corners and a hover colour."""

    def __init__(self, parent, value, command, bg=SOFT, fg=INK, hover=SOFT_DK, size=10, padx=14, pady=6):
        f = tkfont.Font(family=FONT, size=size, weight='bold')
        w, h = f.measure(value) + 2 * padx, f.metrics('linespace') + 2 * pady
        super().__init__(parent, width=w, height=h, bg=parent.cget('bg'), highlightthickness=0, bd=0, cursor='hand2')
        self.value, self.command, self.font, self.radius = value, command, f, min(12, h // 2)
        self.base, self.fg, self.hover, self.enabled, self.over = bg, fg, hover, True, False
        self.bind('<Configure>', lambda e: self._draw())
        self.bind('<Enter>', lambda e: self._hover(True))
        self.bind('<Leave>', lambda e: self._hover(False))
        self.bind('<ButtonRelease-1>', self._click)

    def _draw(self):
        self.delete('all')
        w, h = self.winfo_width(), self.winfo_height()
        if w <= 1:                                    # not on screen yet
            w, h = int(self['width']), int(self['height'])
        r = self.radius
        fill = self.hover if self.over and self.enabled else self.base
        text_colour = self.fg if self.enabled else '#a7b0be'
        if not self.enabled and self.base == TEAL:
            fill, text_colour = TEAL_OFF, 'white'
        for x, y in ((0, 0), (w - 2 * r - 1, 0), (0, h - 2 * r - 1), (w - 2 * r - 1, h - 2 * r - 1)):
            self.create_oval(x, y, x + 2 * r, y + 2 * r, fill=fill, outline=fill)
        self.create_rectangle(r, 0, w - r, h, fill=fill, outline='')
        self.create_rectangle(0, r, w, h - r, fill=fill, outline='')
        self.create_text(w / 2, h / 2, text=self.value, font=self.font,
                         fill=text_colour)

    def _hover(self, over):
        self.over = over
        self._draw()

    def _click(self, e):
        inside = 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height()
        if self.enabled and inside:
            self.command()

    def paint(self, bg, fg, hover):
        self.base, self.fg, self.hover = bg, fg, hover
        self._draw()

    def set_enabled(self, on):
        self.enabled = on
        self.config(cursor='hand2' if on else 'arrow')
        self._draw()


class Toggle(tk.Frame):
    """A row of choices where the selected one is filled."""

    def __init__(self, parent, options, var, command, big=False):
        super().__init__(parent, bg=PAGE)
        self.var, self.command, self.buttons, self.big = var, command, {}, big
        for i, (value_text, value) in enumerate(options):
            if big:
                b = Btn(self, value_text, lambda v=value: self._pick(v), size=13, pady=14)
                self.columnconfigure(i, weight=1, uniform='m')
                b.grid(row=0, column=i, sticky='ew', padx=(0 if i == 0 else 7, 7 if i == 0 else 0))
            else:
                b = Btn(self, value_text, lambda v=value: self._pick(v), pady=5)
                b.pack(side='left', padx=(0, 4))
            self.buttons[value] = b
        var.trace_add('write', lambda *_: self.refresh())
        self.refresh()

    def _pick(self, value):
        self.var.set(value)
        self.command()

    def refresh(self):
        for value, b in self.buttons.items():
            if value == self.var.get():
                b.paint(*((TEAL, 'white', TEAL_DK) if self.big else (BLUE, 'white', BLUE_DK)))
            elif self.big:
                b.paint('#e6f4f0', TEAL_DK, '#d3ece5')
            else:
                b.paint(SOFT, NAVY, SOFT_DK)

    def set_enabled(self, on):
        for b in self.buttons.values():
            b.set_enabled(on)


class Cancelled(BaseException):
    """Raised when the user clicks Stop. BaseException, so 'except Exception' won't swallow it."""


class App:
    def __init__(self, root):
        self.root = root
        root.title('GM Credit Management')
        root.configure(bg=PAGE)
        W.apply_styles(root)
        self.brand, self.snap, self.busy = 'CAD', None, False     # brand shown at start: 'CAD' or 'GM'
        self.q = queue.Queue()
        self.stop_event = threading.Event()
        self.brand_var = tk.StringVar(value=self.brand)
        self.mode = tk.StringVar(value='balance')
        self._build()
        self._apply_limits(reset=True)
        self._poll()
        self._tick()
        self.refresh_local()
        self._fit_window()

    # ---------------------------------------------------------------- layout
    def _fit_window(self):
        """Centre the window; it is big enough for the full report view."""
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        w, h = min(1100, sw - 20), min(750, sh - 90)
        self.root.geometry(f'{w}x{h}+{max((sw - w) // 2, 0)}+{max((sh - h - 60) // 2, 0)}')
        self.root.minsize(min(980, w), min(680, h))

    def _build(self):
        frame = tk.Frame(self.root, bg=PAGE, highlightthickness=3, highlightbackground=TEAL, highlightcolor=TEAL)
        frame.pack(fill='both', expand=True)

        # ---- header (no background colour)
        head = tk.Frame(frame, bg=PAGE, padx=28, pady=12)
        head.pack(fill='x')
        text(head, 'GM Credit Management', 17, NAVY, True).pack(side='left')
        self.clock = text(head, '', 10, GREY)
        self.clock.pack(side='right')

        body = tk.Frame(frame, bg=PAGE, padx=28)
        body.pack(fill='both', expand=True)

        # ---- step 1: report type
        bar = tk.Frame(body, bg=PAGE)
        bar.pack(fill='x', pady=(4, 0))
        self.seg_mode = Toggle(bar, [('Credit Balance', 'balance'), ('Credit Usage', 'range')], self.mode,
                               self._mode_changed, big=True)
        self.seg_mode.pack(fill='x')

        # ---- step 2: brand (shown after a report type is chosen)
        self.brand_row = tk.Frame(body, bg=PAGE)
        text(self.brand_row, 'Brand', 10, GREY).pack(side='left', padx=(0, 10))
        self.seg_brand = Toggle(self.brand_row, [(S.BRAND_NAME['GM'], 'GM'), (S.BRAND_NAME['CAD'], 'CAD')],
                                self.brand_var, self.switch)
        self.seg_brand.pack(side='left')

        # ---- step 3: results (shown after a brand is chosen)
        self.results = tk.Frame(body, bg=PAGE)
        top = tk.Frame(self.results, bg=PAGE)
        top.pack(fill='x')
        top.columnconfigure(0, weight=3, uniform='t')
        top.columnconfigure(1, weight=2, uniform='t')

        dc = W.RoundCard(top, pad=16)
        dc.grid(row=0, column=0, sticky='nsew', padx=(0, 14))
        self.date_title = text(dc.body, '', 14, INK, True)
        self.date_title.pack(anchor='w')
        self.quick_row = tk.Frame(dc.body, bg='white')
        self.quick = []
        for caption, key in [('Today', 't'), ('Yesterday', 'y'), ('7 Days', 7), ('30 Days', 30), ('This Month', 'm')]:
            b = Btn(self.quick_row, caption, lambda k=key: self._quick(k), '#e6f4f0', TEAL_DK, '#d3ece5', size=9)
            b.pack(side='left', padx=(0, 6))
            self.quick.append(b)
        self.date_row = tk.Frame(dc.body, bg='white')
        self.date_row.pack(anchor='w', pady=(10, 0))
        common = dict(width=12, date_pattern='yyyy-mm-dd', state='readonly', font=(FONT, 11), background=TEAL,
                      foreground='white', headersbackground=TEAL_DK, headersforeground='white', selectbackground=BLUE,
                      normalbackground='white', weekendbackground='white', borderwidth=0)
        frames, captions = [], []
        for i, attr in enumerate(['d_from', 'd_to']):
            f = tk.Frame(self.date_row, bg='white')
            f.grid(row=0, column=i, padx=(0, 22), sticky='w')
            frames.append(f)
            cap = text(f, '', 10, GREY)
            cap.pack(anchor='w', pady=(0, 2))
            captions.append(cap)
            box = W.RoundCard(f, radius=12, pad=4, border='#c6d0de', auto_width=True)
            box.pack()
            w = DateEntry(box.body, **common)
            w.pack(ipady=3)
            w.bind('<<DateEntrySelected>>', lambda e: self._dates_changed())
            setattr(self, attr, w)
        self.from_frame = frames[0]
        self.from_caption, self.to_caption = captions
        self.range_lbl = text(dc.body, '', 11, TEAL_DK, True)
        self.range_lbl.pack(anchor='w', pady=(10, 2))
        text(dc.body, 'Click a date box to open the calendar', 9, GREY).pack(anchor='w')

        kp = tk.Frame(top, bg=PAGE)
        kp.grid(row=0, column=1, sticky='nsew')
        kp.columnconfigure(0, weight=1)
        self.kpi = []
        for i in range(3):
            kp.rowconfigure(i, weight=1, uniform='k')
            card = tk.Frame(kp, bg=(TINT_BLUE, TINT_AMBER, TINT_GREEN)[i], padx=16, pady=8)
            card.grid(row=i, column=0, sticky='nsew', pady=(0 if i == 0 else 8, 0))
            cap = text(card, '', 10, GREY)
            cap.pack(side='left')
            val = text(card, '', 18, INK, True)
            val.pack(side='right')
            self.kpi.append((card, cap, val))

        # ---- fixed-height area: status text, or the progress panel while fetching
        area = tk.Frame(self.results, bg=PAGE, height=76)
        area.pack(fill='x', pady=(10, 0))
        area.pack_propagate(False)
        self.status = text(area, 'Ready.', 10, GREY, anchor='w')
        self.status.pack(fill='x')
        self.panel = tk.Frame(area, bg=SOFT, padx=16, pady=8)
        self.percent = text(self.panel, '0%', 18, BLUE, True, width=5, anchor='w')
        self.percent.pack(side='left')
        self.btn_stop = Btn(self.panel, 'Stop', self.stop, RED, 'white', RED_DK, padx=22)
        self.btn_stop.pack(side='right', padx=(16, 0))
        mid = tk.Frame(self.panel, bg=SOFT)
        mid.pack(side='left', fill='x', expand=True)
        self.progress_text = text(mid, '', 10, GREY, anchor='w')
        self.progress_text.pack(fill='x', pady=(0, 4))
        self.progress = tk.Canvas(mid, height=10, bg='white', highlightthickness=0)
        self.progress.pack(fill='x')
        self.fill = self.progress.create_rectangle(0, 0, 0, 10, fill=BLUE, width=0)
        self.pct = 0
        self.progress.bind('<Configure>', lambda e: self._set_progress(self.pct))

        # ---- actions (compact)
        bb = tk.Frame(self.results, bg=PAGE)
        bb.pack(fill='x', pady=(6, 0))
        self.btn_get = Btn(bb, 'Refresh Credit Usage', self.get, TEAL, 'white', TEAL_DK, size=12, padx=32, pady=13)
        self.btn_get.pack(side='right')
        self.btn_details = Btn(bb, 'View Usage Details', self.details, TEAL, 'white', TEAL_DK, size=12, padx=32, pady=13)
        self.btn_details.pack(side='right', padx=(0, 10))
        self.btn_manage = Btn(bb, 'Manage Allocations', self.manage, PAGE, BLUE, padx=8)
        self.btn_manage.pack(side='left')
        self.btn_rebuild = Btn(bb, 'Rebuild Usage Data', self.rebuild, PAGE, GREY, padx=8)
        self.btn_rebuild.pack(side='left', padx=(8, 0))
        self.note = text(self.results, '', 9, GREY, anchor='nw', justify='left', wraplength=900, height=2)
        self.note.pack(fill='x', pady=(6, 0))

    def _show(self):
        """Reveal the screen step by step: report type, then brand, then results."""
        if self.mode.get():
            self.brand_row.pack(fill='x', pady=(12, 0))
            if self.brand_var.get():
                self.results.pack(fill='both', expand=True, pady=(14, 0))

    def _set_progress(self, pct):
        self.pct = pct
        self.percent.config(text=f'{pct}%')
        self.progress.coords(self.fill, 0, 0, self.progress.winfo_width() * pct / 100, 10)

    # ---------------------------------------------------------------- helpers
    def _tick(self):
        self.clock.config(text=datetime.now().strftime('%d %B %Y,  %I:%M %p'))
        self.root.after(1000, self._tick)

    def set_status(self, msg, color=GREY):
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
        self._show()
        self.refresh_local()

    def _mode_changed(self, refresh=True):
        usage = self.mode.get() == 'range'
        self.d_from.configure(state='readonly' if usage else 'disabled')
        if usage:
            self.date_title.config(text='📅 Reporting Period')
            self.quick_row.pack(anchor='w', pady=(8, 0), before=self.date_row)
            self.from_frame.grid()
            self.from_caption.config(text='Start Date')
            self.to_caption.config(text='End Date')
        else:
            self.date_title.config(text='📅 Reporting Date')
            self.quick_row.pack_forget()
            self.from_frame.grid_remove()
            self.to_caption.config(text='As of Date')
        self._show()
        if refresh and self.brand_var.get():
            self.refresh_local()

    def _dates_changed(self):
        if self.mode.get() == 'range' and self.d_from.get_date() > self.d_to.get_date():
            self._labels()
            self.set_status('The From date is after the To date. Please pick again.', RED)
            return
        self.refresh_local()

    def _quick(self, k):
        if self.busy:
            return
        lo, hi = self._limits()
        t = S.today()
        s = t if k in ('t', 'y') else (t.replace(day=1) if k == 'm' else t - timedelta(days=k - 1))
        self.mode.set('range')
        self.seg_mode.refresh()
        self._mode_changed(refresh=False)
        end = max(t - timedelta(days=1), lo) if k == 'y' else hi
        if k == 'y':
            s = end
        self._set(self.d_from, min(max(s, lo), hi))
        self._set(self.d_to, end)
        self._labels()
        self.get()

    def _labels(self):
        s, e = self.d_from.get_date(), self.d_to.get_date()
        if self.mode.get() == 'range':
            days = (e - s).days + 1 if e >= s else 0
            self.range_lbl.config(text=f'{s:%d %b %Y}  →  {e:%d %b %Y}   ({days} day{"s" if days != 1 else ""})')
        else:
            e2 = max(e, S.BASELINE_DATE[self.brand])
            self.range_lbl.config(text=f'Balance as of {e2:%d %b %Y}')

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
                self.set_status('No data yet. Click Refresh Credit Usage.')
            elif last < S.today().isoformat():
                self.set_status(f'Data available up to {last}. Click Refresh Credit Usage for the latest.')
            else:
                self.set_status(f'Data current as of {last}.')
        except Exception as exc:
            self.set_status(f'Error: {exc}', RED)

    def render(self, snap):
        """Main screen = only the three summary cards. The country grid is in View Details."""
        self.snap = snap
        t = R.total_row(snap)
        if snap['kind'] == 'balance':
            alloc, bal = t[-2], t[-1]
            data = [('Total Allocated Credits', S.fmt(alloc), INK), ('Credits Used', S.fmt(alloc - bal), INK),
                    ('Available Credit Balance', S.fmt(bal), RED if bal < 0 else '#137a4b')]
        else:
            days = (snap['end'] - snap['start']).days + 1
            data = [('Total consumption', S.fmt(t[-1]), INK), ('Days selected', str(days), INK),
                    ('Average per day', S.fmt(round(t[-1] / max(days, 1))), INK)]
        tints = [TINT_BLUE, TINT_AMBER, TINT_GREEN]
        if snap['kind'] == 'balance' and bal < 0:
            tints[2] = TINT_RED
        for (card, cap, val), (c, v, colour), tint in zip(self.kpi, data, tints):
            for widget in (card, cap, val):
                widget.config(bg=tint)
            cap.config(text=c)
            val.config(text=v, fg=colour)
        self.note.config(text=('Note: ' + snap['notes']) if snap['notes'] else '')

    # ---------------------------------------------------------------- background jobs (UI never freezes)
    def set_busy(self, on, msg=''):
        self.busy = on
        for b in (self.btn_get, self.btn_details, self.btn_rebuild, self.btn_manage, *self.quick):
            b.set_enabled(not on)
        self.seg_brand.set_enabled(not on)
        self.seg_mode.set_enabled(not on)
        if not on:                                   # hide the progress panel, show status again
            self.panel.pack_forget()
            self.status.pack(fill='x')
        if msg:
            self.set_status(msg, BLUE)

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
        self.set_status('Failed: ' + str(exc).splitlines()[0], RED)
        messagebox.showerror('Error', str(exc))

    def _on_progress(self, p):
        if not self.stop_event.is_set():
            i, n = p
            pct = min(100, i * 100 // max(n, 1))
            self._set_progress(pct)
            self.progress_text.config(text=f'Fetching day {i} of {n}')

    def stop(self):
        if not self.busy or not messagebox.askyesno(
                'Stop Fetch', 'Stop fetching now?\n\nThe remaining days will not be read.'):
            return
        if not self.busy:            # the fetch finished while the question was open
            return
        self.stop_event.set()
        self.btn_stop.set_enabled(False)
        self.progress_text.config(text='Stopping...')

    def _on_cancel(self, _):
        self.set_busy(False)
        self.refresh_local()
        self.set_status('Fetch stopped.')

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
        self._set_progress(0)
        self.progress_text.config(text='Connecting...')
        self.status.pack_forget()
        self.panel.pack(fill='x')
        self.btn_stop.set_enabled(True)

    def get(self):
        if self.busy:
            return

        def done(snap):
            self.set_busy(False)
            self._labels()
            self.render(snap)
            self.set_status('Updated: ' + snap['title'], '#137a4b')
        self._fetch(done)

    def details(self):
        if self.busy:
            return

        def done(snap):
            self.set_busy(False)
            self._labels()
            self.render(snap)
            self.set_status('Updated: ' + snap['title'], '#137a4b')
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