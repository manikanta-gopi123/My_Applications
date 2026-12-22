"""widgets.py - look & feel: rounded cards, pill buttons, highlighted toggle, Excel-style grid."""
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

# ---- palette (same family as the Audio Export Hub screenshot)
BG, CARD, BORDER = '#f3f6fb', '#ffffff', '#d9e1ee'
TEAL, TEAL_D, MINT, MINT_FG = '#0f8a78', '#0b6f60', '#d9f0ea', '#0b5d4f'
SUMMARY, BANNER, CRIMSON = '#e3f3ee', '#fff1c9', '#b3123f'
TXT, MUTED, NAVY, BLUE, ORANGE, RED = '#1b2a3a', '#5b6b7c', '#1f2a6b', '#1e4e8c', '#e07b00', '#d32f2f'
# light colours for the three result cards: (fill, border, caption, value)
KPI_BLUE = ('#e3efff', '#c3dafc', '#3a5f94', '#173e73')
KPI_ORANGE = ('#fff0d9', '#fbd9a5', '#9a6212', '#7a4a06')
KPI_GREEN = ('#dff5e6', '#b7e4c5', '#2f7a4a', '#14532d')
KPI_RED = ('#fde4e4', '#f6bcbc', '#a33a3a', '#8c1d1d')
F = 'Segoe UI'


def shade(color, f):
    h = color.lstrip('#')
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    if f < 0:
        r, g, b = (int(c * (1 + f)) for c in (r, g, b))
    else:
        r, g, b = (int(c + (255 - c) * f) for c in (r, g, b))
    return f'#{r:02x}{g:02x}{b:02x}'


def round_rect(c, x1, y1, x2, y2, r, **kw):
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2,
           x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return c.create_polygon(pts, smooth=True, **kw)


def apply_styles(root):
    s = ttk.Style(root)
    s.theme_use('clam')
    s.configure('Teal.Horizontal.TProgressbar', troughcolor='#cfd6e2', background=TEAL, bordercolor='#cfd6e2',
                lightcolor=TEAL, darkcolor=TEAL, thickness=8)
    s.configure('DateEntry', fieldbackground='white', background='white', foreground=TXT, bordercolor='white',
                lightcolor='white', darkcolor='white', arrowcolor=TEAL, padding=4, borderwidth=0)
    s.map('DateEntry', fieldbackground=[('readonly', 'white'), ('disabled', '#eef1f6')],
          foreground=[('disabled', '#8b97a6'), ('readonly', TXT)], background=[('readonly', 'white')])
    s.configure('TCombobox', fieldbackground='white', background='white', arrowcolor=TEAL, bordercolor=BORDER,
                lightcolor='white', darkcolor='white', padding=4)
    s.map('TCombobox', fieldbackground=[('readonly', 'white')], foreground=[('readonly', TXT)])
    s.configure('Treeview', rowheight=26, font=(F, 10), background='white', fieldbackground='white', borderwidth=0)
    s.configure('Treeview.Heading', font=(F, 10, 'bold'), background='#ffeb3b', foreground='black', relief='flat', padding=5)
    s.map('Treeview.Heading', background=[('active', '#ffe44d')])


class RoundCard(tk.Canvas):
    """A white card with rounded corners. Put your widgets in .body"""

    def __init__(self, parent, radius=18, pad=16, fill=CARD, border=BORDER, auto_width=False, **kw):
        if auto_width:
            kw['width'] = 10
        super().__init__(parent, highlightthickness=0, bg=parent.cget('bg'), height=20, **kw)
        self.radius, self.pad, self.fill, self.border, self.auto_width = radius, pad, fill, border, auto_width
        self.body = tk.Frame(self, bg=fill)
        self._win = self.create_window(pad, pad, window=self.body, anchor='nw')
        self.bind('<Configure>', self._on_canvas)
        self.body.bind('<Configure>', self._on_body)

    def _on_body(self, _e):
        h = self.body.winfo_reqheight() + 2 * self.pad
        if int(float(self['height'])) != h:
            self.configure(height=h)
        if self.auto_width:
            wd = self.body.winfo_reqwidth() + 2 * self.pad
            if int(float(self['width'])) != wd:
                self.configure(width=wd)

    def _on_canvas(self, e):
        self.itemconfigure(self._win, width=max(e.width - 2 * self.pad, 10))
        self._draw(e.width, e.height)

    def _draw(self, w, h):
        self.delete('bg')
        round_rect(self, 1, 1, w - 1, h - 1, self.radius, fill=self.fill, outline=self.border, width=1, tags='bg')
        self.tag_lower('bg')

    def set_fill(self, fill, border):
        self.fill, self.border = fill, border
        self.body.configure(bg=fill)
        self._draw(self.winfo_width(), self.winfo_height())


class RoundButton(tk.Canvas):
    """Pill-shaped button. Stretches when packed with fill='x'."""

    def __init__(self, parent, text, command, fill=TEAL, fg='white', font=(F, 11), padx=18, pady=8, outline=None):
        self._font = tkfont.Font(family=font[0], size=font[1], weight=font[2] if len(font) > 2 else 'normal')
        w = self._font.measure(text) + 2 * padx
        h = self._font.metrics('linespace') + 2 * pady
        super().__init__(parent, width=w, height=h, highlightthickness=0, bg=parent.cget('bg'), cursor='hand2')
        self.text, self.cmd, self.fill, self.fg, self.outline = text, command, fill, fg, outline
        self.enabled, self._hover = True, False
        self.bind('<Configure>', lambda e: self._draw())
        self.bind('<Enter>', lambda e: self._set_hover(True))
        self.bind('<Leave>', lambda e: self._set_hover(False))
        self.bind('<Button-1>', self._click)

    def _set_hover(self, on):
        self._hover = on
        self._draw()

    def _click(self, _e):
        if self.enabled and self.cmd:
            self.cmd()

    def _draw(self):
        self.delete('all')
        w, h = self.winfo_width(), self.winfo_height()
        if w < 4:
            w, h = int(float(self['width'])), int(float(self['height']))
        fill, fg, line = self.fill, self.fg, self.outline or self.fill
        if not self.enabled:
            fill, fg, line = '#dfe5ee', '#8b97a6', '#dfe5ee'
        elif self._hover:
            fill = shade(fill, -0.07) if not self.outline else '#eef7f5'
        round_rect(self, 1, 1, w - 1, h - 1, h / 2, fill=fill, outline=line, width=2 if self.outline else 1)
        self.create_text(w / 2, h / 2, text=self.text, fill=fg, font=self._font)

    def recolor(self, fill, fg, outline=None):
        self.fill, self.fg, self.outline = fill, fg, outline
        self._draw()

    def set_enabled(self, on):
        self.enabled = on
        self.configure(cursor='hand2' if on else 'arrow')
        self._draw()


class Segmented(tk.Frame):
    """Toggle group where the chosen option is highlighted (replaces radio buttons)."""

    def __init__(self, parent, options, variable, command=None, vertical=False, font=(F, 11), padx=18, pady=8):
        super().__init__(parent, bg=parent.cget('bg'))
        self.var, self.cmd, self.enabled, self.btns = variable, command, True, {}
        for text, val in options:
            b = RoundButton(self, text, lambda v=val: self._pick(v), MINT, MINT_FG, font=font, padx=padx, pady=pady)
            if vertical:
                b.pack(fill='x', pady=4)
            else:
                b.pack(side='left', padx=(0, 8))
            self.btns[val] = b
        self.refresh()

    def _pick(self, v):
        if not self.enabled:
            return
        self.var.set(v)
        self.refresh()
        if self.cmd:
            self.cmd()

    def refresh(self):
        for v, b in self.btns.items():
            on = self.var.get() == v
            b.recolor(TEAL if on else MINT, 'white' if on else MINT_FG)

    def set_enabled(self, on):
        self.enabled = on
        for b in self.btns.values():
            b.set_enabled(on)
        if on:
            self.refresh()


class GridTable(tk.Frame):
    """Excel-style grid: thin cell borders, yellow header, red rows for negative balances, scrollable."""

    LINE = '#444444'

    def __init__(self, parent):
        super().__init__(parent, bg='white')
        self.canvas = tk.Canvas(self, bg='white', highlightthickness=0)
        self.vsb = ttk.Scrollbar(self, orient='vertical', command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vsb.set)
        self.canvas.pack(side='left', fill='both', expand=True)
        self.inner = tk.Frame(self.canvas, bg=self.LINE)
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor='nw')
        self.inner.bind('<Configure>', lambda e: self.canvas.configure(scrollregion=self.canvas.bbox('all')))
        self.canvas.bind('<Configure>', lambda e: self.canvas.itemconfigure(self._win, width=e.width))
        self.canvas.bind_all('<MouseWheel>', self._wheel, add='+')

    def _wheel(self, e):
        w = self.winfo_containing(e.x_root, e.y_root)
        if w is not None and str(w).startswith(str(self)):
            self.canvas.yview_scroll(int(-e.delta / 120), 'units')

    def _cell(self, r, c, text, bg, fg, bold=False):
        tk.Label(self.inner, text=text, bg=bg, fg=fg, font=(F, 11, 'bold' if bold else 'normal'), padx=8, pady=6,
                 anchor='center').grid(row=r, column=c, sticky='nsew', padx=(1 if c == 0 else 0, 1), pady=(1 if r == 0 else 0, 1))

    def show(self, columns, rows, neg, total, total_neg):
        for w in self.inner.winfo_children():
            w.destroy()
        for c in range(len(columns)):
            self.inner.columnconfigure(c, weight=1, uniform='col', minsize=110)
        for c, name in enumerate(columns):
            self._cell(0, c, name, '#ffeb3b', 'black', bold=True)
        for r, (row, bad) in enumerate(zip(rows, neg), start=1):
            bg, fg = ('#e53935', 'white') if bad else ('white', 'black')
            for c, v in enumerate(row):
                self._cell(r, c, v, bg, fg)
        r = len(rows) + 1
        bg, fg = ('#e53935', 'white') if total_neg else ('#eef1f6', 'black')
        for c, v in enumerate(total):
            self._cell(r, c, v, bg, fg, bold=True)
        self.inner.update_idletasks()
        limit = max(220, min(470, self.winfo_screenheight() - 360))     # shorter screens -> shorter grid, scrolls inside
        need = self.inner.winfo_reqheight() + 2
        self.canvas.configure(height=min(need, limit))
        if need > limit:
            self.vsb.pack(side='right', fill='y', before=self.canvas)
        else:
            self.vsb.pack_forget()
        self.canvas.yview_moveto(0)