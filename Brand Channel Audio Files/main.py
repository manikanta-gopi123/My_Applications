import os
import sys
import colorsys
import threading
import tempfile
import tkinter as tk
from pathlib import Path
from datetime import datetime, timedelta
from tkinter import filedialog, messagebox

import customtkinter as ctk
from tkcalendar import Calendar
from dateutil.relativedelta import relativedelta

from database import fetch_records
from audio_export import create_audio_zip
from email_service import send_audio_email

try:
    from config import TO_EMAIL
except Exception:
    TO_EMAIL = []


# ==================================================
# APPLICATION CONFIGURATION
# ==================================================

ctk.set_appearance_mode("light")
ctk.set_default_color_theme("blue")

APP_TITLE = "Brand Channels Audio Export Manager"

CHANNELS = {
    "CADILLAC": "715581484970832",
    "CHEVROLET": "443593872181677",
    "GMC": "526277400567508",
    "ONSTAR": "868128243048515",
}

# Professional light theme
BG = "#F4F7FB"
CARD = "#FFFFFF"
CARD_BORDER = "#DCE5ED"
TEXT = "#1E293B"
MUTED = "#64748B"
TEAL = "#00897B"
TEAL_DARK = "#00695C"
TEAL_LIGHT = "#E6F4F1"
TEAL_LIGHT_HOVER = "#CDEAE5"
GREEN = "#10B981"
RED = "#DC2626"
RED_DARK = "#B91C1C"
GOLD_BG = "#FFF3CD"
GOLD_TEXT = "#946200"
DISABLED = "#94A3B8"


class ExportCancelled(Exception):
    """Raised inside the export thread when the user presses Stop."""


# ==================================================
# CUSTOM DATE PICKER (calendar-only, month navigation works)
# ==================================================

class DatePicker(ctk.CTkFrame):
    """Read-only date box that opens a calendar window when clicked."""

    def __init__(self, master, initial_date, on_change=None, width=170):
        super().__init__(master, fg_color="transparent")

        self._date = initial_date
        self._on_change = on_change
        self._popup = None

        self.button = ctk.CTkButton(
            self,
            text="",
            width=width,
            height=36,
            anchor="w",
            corner_radius=6,
            border_width=1,
            border_color="#94A3B8",
            fg_color="white",
            hover_color=TEAL_LIGHT,
            text_color=TEXT,
            font=("Segoe UI", 13),
            cursor="hand2",
            command=self.open_popup
        )
        self.button.pack()
        self._refresh()

    # ---------- public API ----------

    def get_date(self):
        return self._date

    def set_date(self, value):
        self._date = value
        self._refresh()

    # ---------- internals ----------

    def _refresh(self):
        self.button.configure(text=f"{self._date:%Y-%m-%d}      \u25BE")

    def _limits(self):
        today = datetime.now().date()
        return today - relativedelta(months=3), today

    def open_popup(self):
        # Clicking again closes it
        if self._popup is not None and self._popup.winfo_exists():
            self.close_popup()
            return

        minimum, maximum = self._limits()
        current = min(max(self._date, minimum), maximum)

        popup = tk.Toplevel(self)
        popup.title("Select Date")
        popup.configure(bg=CARD)
        popup.resizable(False, False)
        popup.transient(self.winfo_toplevel())
        popup.protocol("WM_DELETE_WINDOW", self.close_popup)
        self._popup = popup

        calendar = Calendar(
            popup,
            selectmode="day",
            year=current.year,
            month=current.month,
            day=current.day,
            mindate=minimum,
            maxdate=maximum,
            date_pattern="yyyy-mm-dd",
            firstweekday="monday",
            showweeknumbers=False,
            font=("Segoe UI", 11),
            background=TEAL,
            foreground="white",
            headersbackground=TEAL_LIGHT,
            headersforeground=TEAL_DARK,
            normalbackground="white",
            normalforeground=TEXT,
            weekendbackground="#F1F5F9",
            weekendforeground=TEXT,
            othermonthbackground="#F8FAFC",
            othermonthforeground="#94A3B8",
            othermonthwebackground="#F1F5F9",
            othermonthweforeground="#94A3B8",
            selectbackground=TEAL,
            selectforeground="white",
            bordercolor=CARD_BORDER,
            cursor="hand2"
        )
        calendar.pack(padx=12, pady=(12, 6))

        calendar.bind(
            "<<CalendarSelected>>",
            lambda e: self._choose(calendar.selection_get())
        )

        footer = tk.Frame(popup, bg=CARD)
        footer.pack(fill="x", padx=12, pady=(0, 12))

        tk.Button(
            footer, text="Today", bg=TEAL_LIGHT, fg=TEAL_DARK,
            relief="flat", padx=14, pady=4, cursor="hand2",
            font=("Segoe UI", 10),
            command=lambda: self._choose(maximum)
        ).pack(side="left")

        tk.Button(
            footer, text="Cancel", bg="#F1F5F9", fg=TEXT,
            relief="flat", padx=14, pady=4, cursor="hand2",
            font=("Segoe UI", 10),
            command=self.close_popup
        ).pack(side="right")

        # Position just below the box, kept on screen
        popup.update_idletasks()
        x = self.winfo_rootx()
        y = self.winfo_rooty() + self.winfo_height() + 4
        x = max(0, min(x, popup.winfo_screenwidth() - popup.winfo_width() - 10))
        y = max(0, min(y, popup.winfo_screenheight() - popup.winfo_height() - 60))
        popup.geometry(f"+{x}+{y}")

        # Make it modal
        try:
            popup.wait_visibility()
            popup.grab_set()
            popup.focus_set()
        except tk.TclError:
            pass

    def close_popup(self):
        if self._popup is not None:
            try:
                self._popup.grab_release()
            except tk.TclError:
                pass
            try:
                self._popup.destroy()
            except tk.TclError:
                pass
            self._popup = None

    def _choose(self, chosen):
        self.close_popup()
        self._date = chosen
        self._refresh()
        if self._on_change:
            self._on_change()


# ==================================================
# MAIN APPLICATION
# ==================================================

class AudioExportApp(ctk.CTk):

    def __init__(self):
        super().__init__()

        self.title(APP_TITLE)
        self.configure(fg_color=BG)
        self.fit_to_screen()

        # Export / stop state
        self.cancel_event = threading.Event()
        self.state_lock = threading.Lock()
        self.exporting = False
        self.email_started = False

        self.channel_vars = {}
        self.build_ui()
        self.refresh_summary()

    # ==================================================
    # WINDOW SIZE (fits any screen / Windows scaling)
    # ==================================================

    def fit_to_screen(self):
        try:
            scale = self._get_window_scaling()
        except Exception:
            scale = 1.0

        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()

        width = min(1000, int((screen_w - 40) / scale))
        height = min(700, int((screen_h - 120) / scale))

        x = max(0, int((screen_w - width * scale) / 2))
        y = max(0, int((screen_h - height * scale) / 2) - 25)

        self.geometry(f"{width}x{height}+{x}+{y}")
        self.minsize(min(860, width), min(560, height))

    # ==================================================
    # UI HELPERS
    # ==================================================

    def create_card(self, parent):
        return ctk.CTkFrame(
            parent,
            fg_color=CARD,
            corner_radius=14,
            border_width=1,
            border_color=CARD_BORDER
        )

    def create_section_title(self, parent, text):
        return ctk.CTkLabel(
            parent,
            text=text,
            font=("Segoe UI", 16, "bold"),
            text_color=TEXT
        )

    # ==================================================
    # BUILD UI
    # ==================================================

    def build_ui(self):

        # ---------------- HEADER ----------------

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=25, pady=(12, 6))

        ctk.CTkLabel(
            header,
            text="🎙 General Motors Survey Audio Export Hub",
            font=("Segoe UI", 23, "bold"),
            text_color=TEXT
        ).pack(anchor="w")

        ctk.CTkLabel(
            header,
            text="🎤  Voice Feedback Exporter",
            font=("Segoe UI", 12),
            text_color=MUTED
        ).pack(anchor="w", pady=(2, 8))

        # Live date & time (top right)
        self.clock_label = ctk.CTkLabel(
            header,
            text="",
            font=("Segoe UI", 12, "bold"),
            text_color=TEAL_DARK,
            justify="right"
        )
        self.clock_label.place(relx=1.0, rely=0.0, anchor="ne")
        self.update_clock()

        # Scrolling developer banner with changing colours
        developer = ctk.CTkFrame(
            header,
            fg_color=GOLD_BG,
            corner_radius=10,
            border_width=1,
            border_color="#F4D58D"
        )
        developer.pack(fill="x")

        self.marquee_canvas = tk.Canvas(
            developer,
            height=32,
            bg=GOLD_BG,
            highlightthickness=0
        )
        self.marquee_canvas.pack(fill="x", padx=12, pady=4)

        self.marquee_item = self.marquee_canvas.create_text(
            0, 16,
            text="✦  DESIGNED & DEVELOPED BY GOPI MANIKANTA NADIKATLA ...!",
            anchor="w",
            font=("Segoe UI", 13, "bold"),
            fill=GOLD_TEXT
        )

        self.marquee_x = None
        self.marquee_hue = 0.0
        self.animate_marquee()

        # ---------------- MAIN CONTENT ----------------

        content = ctk.CTkFrame(self, fg_color="transparent")

        content.grid_columnconfigure(0, weight=1)
        content.grid_columnconfigure(1, weight=1)
        content.grid_rowconfigure(0, weight=1)

        # ---------------- CHANNEL CARD ----------------

        left = self.create_card(content)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        title_row = ctk.CTkFrame(left, fg_color="transparent")
        title_row.pack(fill="x", padx=20, pady=(18, 6))

        self.create_section_title(
            title_row,
            "🚗 Select Brand"
        ).pack(side="left")

        self.select_all_var = ctk.BooleanVar(value=False)

        ctk.CTkCheckBox(
            title_row,
            text="Select All",
            variable=self.select_all_var,
            command=self.toggle_all_channels,
            font=("Segoe UI", 13, "bold"),
            text_color=TEAL_DARK,
            fg_color=TEAL,
            hover_color=TEAL_DARK,
            checkbox_width=21,
            checkbox_height=21,
            cursor="hand2"
        ).pack(side="right")

        ctk.CTkFrame(
            left, height=1, fg_color=CARD_BORDER
        ).pack(fill="x", padx=22, pady=(0, 6))

        for name, phone_id in CHANNELS.items():

            variable = ctk.BooleanVar(value=False)
            variable.trace_add("write", self.on_channel_changed)
            self.channel_vars[phone_id] = variable

            ctk.CTkCheckBox(
                left,
                text=name,
                variable=variable,
                font=("Segoe UI", 14),
                text_color=TEXT,
                fg_color=TEAL,
                hover_color=TEAL_DARK,
                checkbox_width=21,
                checkbox_height=21,
                cursor="hand2"
            ).pack(anchor="w", padx=22, pady=6)

        self.channel_count_label = ctk.CTkLabel(
            left,
            text="No channels selected",
            font=("Segoe UI", 11),
            text_color=MUTED
        )
        self.channel_count_label.pack(anchor="w", padx=22, pady=(8, 12))

        # ---------------- DATE CARD ----------------

        right = self.create_card(content)
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

        self.create_section_title(
            right,
            "📅 Select Date Range"
        ).pack(anchor="w", padx=20, pady=(18, 10))

        # Quick range buttons (calculated at click time)
        presets = ctk.CTkFrame(right, fg_color="transparent")
        presets.pack(anchor="w", padx=22, pady=(0, 10))

        def day(offset):
            return datetime.now().date() - timedelta(days=offset)

        quick_ranges = [
            ("Today", lambda: (day(0), day(0))),
            ("Yesterday", lambda: (day(1), day(1))),
            ("7 Days", lambda: (day(6), day(0))),
            ("30 Days", lambda: (day(29), day(0))),
            ("This Month", lambda: (day(0).replace(day=1), day(0))),
        ]

        for label, get_range in quick_ranges:
            ctk.CTkButton(
                presets,
                text=label,
                width=66,
                height=26,
                font=("Segoe UI", 11),
                fg_color=TEAL_LIGHT,
                hover_color=TEAL_LIGHT_HOVER,
                text_color=TEAL_DARK,
                cursor="hand2",
                command=lambda r=get_range: self.apply_range(*r())
            ).pack(side="left", padx=(0, 5))

        # Start and End side by side
        date_row = ctk.CTkFrame(right, fg_color="transparent")
        date_row.pack(anchor="w", padx=22, pady=(0, 6))

        start_col = ctk.CTkFrame(date_row, fg_color="transparent")
        start_col.grid(row=0, column=0, padx=(0, 18))

        ctk.CTkLabel(
            start_col, text="Start Date", text_color=MUTED
        ).pack(anchor="w", pady=(0, 3))

        self.start_entry = DatePicker(
            start_col,
            day(1),
            on_change=self.on_start_changed
        )
        self.start_entry.pack(anchor="w")

        end_col = ctk.CTkFrame(date_row, fg_color="transparent")
        end_col.grid(row=0, column=1)

        ctk.CTkLabel(
            end_col, text="End Date", text_color=MUTED
        ).pack(anchor="w", pady=(0, 3))

        self.end_entry = DatePicker(
            end_col,
            day(0),
            on_change=self.on_end_changed
        )
        self.end_entry.pack(anchor="w")

        self.date_info_label = ctk.CTkLabel(
            right,
            text="",
            font=("Segoe UI", 12, "bold"),
            text_color=TEAL_DARK
        )
        self.date_info_label.pack(anchor="w", padx=22, pady=(6, 0))

        ctk.CTkLabel(
            right,
            text="Click a date box to open the calendar  |  "
                 "Maximum lookback: 3 months",
            font=("Segoe UI", 11),
            text_color=MUTED,
            wraplength=380,
            justify="left"
        ).pack(anchor="w", padx=22, pady=(4, 12))

        # ---------------- EXPORT OPTIONS ----------------

        options = self.create_card(content)
        options.grid(
            row=1, column=0, columnspan=2, sticky="ew", pady=(10, 0)
        )

        self.create_section_title(
            options,
            "Save or Send"
        ).pack(anchor="w", padx=20, pady=(10, 6))

        option_row = ctk.CTkFrame(options, fg_color="transparent")
        option_row.pack(fill="x", padx=22, pady=(0, 12))

        self.download_var = ctk.BooleanVar(value=True)
        self.email_var = ctk.BooleanVar(value=False)

        ctk.CTkCheckBox(
            option_row,
            text="💾 Download ZIP to Computer",
            variable=self.download_var,
            command=self.refresh_summary,
            font=("Segoe UI", 13),
            text_color=TEXT,
            fg_color=TEAL,
            hover_color=TEAL_DARK,
            cursor="hand2"
        ).pack(side="left", padx=(0, 35))

        ctk.CTkCheckBox(
            option_row,
            text="📧 Email ZIP to Recipients",
            variable=self.email_var,
            command=self.refresh_summary,
            font=("Segoe UI", 13),
            text_color=TEXT,
            fg_color=TEAL,
            hover_color=TEAL_DARK,
            cursor="hand2"
        ).pack(side="left")

        if TO_EMAIL:
            ctk.CTkLabel(
                option_row,
                text=f"({len(TO_EMAIL)} recipient(s) configured)",
                font=("Segoe UI", 11),
                text_color=MUTED
            ).pack(side="left", padx=(10, 0))

        # ---------------- SUMMARY ----------------

        summary_frame = ctk.CTkFrame(
            self,
            fg_color=TEAL_LIGHT,
            corner_radius=10
        )

        self.summary_label = ctk.CTkLabel(
            summary_frame,
            text="",
            font=("Segoe UI", 12),
            text_color=TEAL_DARK
        )
        self.summary_label.pack(anchor="w", padx=15, pady=7)

        # ---------------- PROGRESS ----------------

        progress_frame = ctk.CTkFrame(self, fg_color="transparent")

        self.progress = ctk.CTkProgressBar(
            progress_frame,
            height=9,
            progress_color=GREEN
        )
        self.progress.pack(fill="x")
        self.progress.set(0)

        self.status = ctk.CTkLabel(
            progress_frame,
            text="Ready to export",
            font=("Segoe UI", 12),
            text_color=MUTED
        )
        self.status.pack(anchor="w", pady=(6, 0))

        # ---------------- EXPORT / STOP BUTTON ----------------
        # One button: "GENERATE" when idle, "STOP" while exporting.

        self.export_button = ctk.CTkButton(
            self,
            text="🎧 GENERATE AUDIO EXPORT",
            height=44,
            fg_color=TEAL,
            hover_color=TEAL_DARK,
            text_color="white",
            text_color_disabled="white",
            font=("Segoe UI", 14, "bold"),
            cursor="hand2",
            command=self.on_main_button
        )

        # ---------------- PACK ORDER ----------------
        # Bottom widgets are packed first so the export button is always
        # visible, even on small screens or high display scaling.
        self.export_button.pack(side="bottom", fill="x", padx=25, pady=(7, 14))
        progress_frame.pack(side="bottom", fill="x", padx=25, pady=(8, 3))
        summary_frame.pack(side="bottom", fill="x", padx=25, pady=(8, 0))
        content.pack(side="top", fill="both", expand=True, padx=25, pady=5)

    # ==================================================
    # CHANNEL HELPERS
    # ==================================================

    def toggle_all_channels(self):
        state = self.select_all_var.get()
        for variable in self.channel_vars.values():
            variable.set(state)

    def on_channel_changed(self, *args):
        selected = sum(1 for v in self.channel_vars.values() if v.get())
        total = len(self.channel_vars)

        # Keep "Select All" in sync
        self.select_all_var.set(selected == total)

        if selected == 0:
            text = "No channels selected"
        else:
            text = f"{selected} of {total} channels selected"

        self.channel_count_label.configure(text=text)
        self.refresh_summary()

    # ==================================================
    # DATE RANGE HELPERS
    # ==================================================

    def apply_range(self, start, end):
        minimum_date = datetime.now().date() - relativedelta(months=3)
        self.start_entry.set_date(max(start, minimum_date))
        self.end_entry.set_date(end)
        self.refresh_summary()

    def on_start_changed(self, event=None):
        # If start moves past end, push end forward
        if self.start_entry.get_date() > self.end_entry.get_date():
            self.end_entry.set_date(self.start_entry.get_date())
        self.refresh_summary()

    def on_end_changed(self, event=None):
        # If end moves before start, pull start back
        if self.end_entry.get_date() < self.start_entry.get_date():
            self.start_entry.set_date(self.end_entry.get_date())
        self.refresh_summary()

    # ==================================================
    # SUMMARY LINE
    # ==================================================

    def refresh_summary(self):
        try:
            start = self.start_entry.get_date()
            end = self.end_entry.get_date()
            days = (end - start).days + 1
            day_text = "1 day" if days == 1 else f"{days} days"

            self.date_info_label.configure(
                text=f"{start:%d %b %Y}  →  {end:%d %b %Y}   ({day_text})"
            )
        except Exception:
            day_text = "-"

        selected = sum(1 for v in self.channel_vars.values() if v.get())

        outputs = []
        if self.download_var.get():
            outputs.append("Download")
        if self.email_var.get():
            outputs.append("Email")
        output_text = " + ".join(outputs) if outputs else "None selected"

        self.summary_label.configure(
            text=(
                f"Summary:   {selected} channel(s)   |   "
                f"{day_text}   |   Output: {output_text}"
            )
        )

    # ==================================================
    # LIVE CLOCK
    # ==================================================

    def update_clock(self):
        now = datetime.now()
        self.clock_label.configure(
            text=now.strftime("%A, %d %B %Y\n%I:%M:%S %p")
        )
        self.after(1000, self.update_clock)

    # ==================================================
    # SCROLLING BANNER WITH DYNAMIC COLOURS
    # ==================================================

    def animate_marquee(self):
        canvas = self.marquee_canvas
        width = canvas.winfo_width()

        # Wait until the window has been drawn
        if width <= 1:
            self.after(50, self.animate_marquee)
            return

        bbox = canvas.bbox(self.marquee_item)
        text_width = bbox[2] - bbox[0]

        # Start from the right edge
        if self.marquee_x is None:
            self.marquee_x = width

        # Move left; restart when fully off-screen
        self.marquee_x -= 2
        if self.marquee_x < -text_width:
            self.marquee_x = width

        canvas.coords(self.marquee_item, self.marquee_x, 16)

        # Cycle colour through the rainbow
        self.marquee_hue = (self.marquee_hue + 0.008) % 1.0
        r, g, b = colorsys.hsv_to_rgb(self.marquee_hue, 0.85, 0.70)
        canvas.itemconfig(
            self.marquee_item,
            fill=f"#{int(r * 255):02x}{int(g * 255):02x}{int(b * 255):02x}"
        )

        self.after(30, self.animate_marquee)

    # ==================================================
    # STATUS UPDATE
    # ==================================================

    def update_status(self, text, progress=None, color=MUTED):

        def update():
            self.status.configure(text=text, text_color=color)

            if progress is not None:
                self.progress.set(progress)

        self.after(0, update)

    # ==================================================
    # OPEN FOLDER HELPER
    # ==================================================

    def open_folder(self, folder):
        try:
            if sys.platform.startswith("win"):
                os.startfile(folder)
            elif sys.platform == "darwin":
                os.system(f'open "{folder}"')
            else:
                os.system(f'xdg-open "{folder}"')
        except Exception:
            pass

    # ==================================================
    # BUTTON MODES (Generate / Stop / Stopping / Emailing)
    # ==================================================

    def set_button_mode(self, mode):

        if mode == "ready":
            self.export_button.configure(
                state="normal",
                text="🎧 GENERATE AUDIO EXPORT",
                fg_color=TEAL,
                hover_color=TEAL_DARK
            )

        elif mode == "running":
            self.export_button.configure(
                state="normal",
                text="■  STOP EXPORT",
                fg_color=RED,
                hover_color=RED_DARK
            )

        elif mode == "stopping":
            self.export_button.configure(
                state="disabled",
                text="⏳ STOPPING...  PLEASE WAIT",
                fg_color=DISABLED
            )

        elif mode == "emailing":
            self.export_button.configure(
                state="disabled",
                text="📧 SENDING EMAIL...  CANNOT BE STOPPED",
                fg_color=DISABLED
            )

    def on_main_button(self):
        if self.exporting:
            self.stop_export()
        else:
            self.start_export()

    # ==================================================
    # STOP EXPORT
    # ==================================================

    def stop_export(self):

        if not self.exporting or self.cancel_event.is_set():
            return

        if self.email_started:
            messagebox.showinfo(
                "Cannot Stop",
                "The email is already being sent and cannot be stopped."
            )
            return

        if not messagebox.askyesno(
            "Stop Export",
            "Stop the export now?\n\n"
            "Files downloaded so far will be discarded and no email "
            "will be sent."
        ):
            return

        # The export may have reached the email step while the dialog was open
        with self.state_lock:
            too_late = self.email_started or not self.exporting

            if not too_late:
                self.cancel_event.set()

        if too_late:
            messagebox.showinfo(
                "Cannot Stop",
                "The export has already reached the email step "
                "and cannot be stopped."
            )
            return

        self.set_button_mode("stopping")
        self.status.configure(
            text="Stopping... finishing the current step",
            text_color=GOLD_TEXT
        )

    def check_cancel(self):
        if self.cancel_event.is_set():
            raise ExportCancelled()

    # ==================================================
    # START EXPORT
    # ==================================================

    def start_export(self):

        try:
            start_date = self.start_entry.get_date()
            end_date = self.end_entry.get_date()

            today = datetime.now().date()
            minimum_date = today - relativedelta(months=3)

            if not minimum_date <= start_date <= end_date <= today:
                messagebox.showerror(
                    "Invalid Date Range",
                    "Select a valid date range within the last 3 months."
                )
                return

        except Exception:
            messagebox.showerror(
                "Invalid Date",
                "Please select valid dates using the calendar."
            )
            return

        selected_ids = [
            phone_id
            for phone_id, variable in self.channel_vars.items()
            if variable.get()
        ]

        if not selected_ids:
            messagebox.showwarning(
                "Channel Required",
                "Please select at least one brand channel."
            )
            return

        download_zip = self.download_var.get()
        email_zip = self.email_var.get()

        if not download_zip and not email_zip:
            messagebox.showwarning(
                "Export Option Required",
                "Select Download ZIP or Email ZIP."
            )
            return

        if email_zip:
            count = len(TO_EMAIL)
            who = f"{count} recipient(s)" if count else "the configured recipients"

            if not messagebox.askyesno(
                "Confirm Email",
                f"The ZIP will be emailed to {who}.\n\nContinue?"
            ):
                return

        # Ask for a folder only when local download is selected
        if download_zip:
            selected_folder = filedialog.askdirectory(
                title="Select ZIP Download Folder"
            )

            if not selected_folder:
                return

            output_dir = Path(selected_folder)

        else:
            output_dir = None

        # Reset stop state and switch the button to "STOP"
        self.cancel_event.clear()
        self.email_started = False
        self.exporting = True
        self.set_button_mode("running")

        self.progress.set(0)
        self.status.configure(text="Starting export...", text_color=MUTED)

        threading.Thread(
            target=self.process_export,
            args=(
                start_date,
                end_date,
                selected_ids,
                output_dir,
                email_zip
            ),
            daemon=True
        ).start()

    # ==================================================
    # PROCESS EXPORT
    # ==================================================

    def process_export(
        self,
        start_date,
        end_date,
        selected_ids,
        output_dir,
        email_zip
    ):

        zip_path = None

        try:
            self.update_status("Fetching audio records from MySQL...")

            records = fetch_records(
                start_date,
                end_date,
                selected_ids
            )

            # The database query cannot be interrupted; check right after it
            self.check_cancel()

            if not records:
                self.update_status("No audio records found.", 0, GOLD_TEXT)
                self.after(
                    0,
                    lambda: messagebox.showinfo(
                        "No Records",
                        "No audio records were found for the selected "
                        "channels and date range."
                    )
                )
                return

            # Temporary folder for email-only exports
            with tempfile.TemporaryDirectory() as temp_dir:

                if output_dir is None:
                    export_folder = Path(temp_dir)
                else:
                    export_folder = output_dir

                export_folder.mkdir(parents=True, exist_ok=True)

                zip_path = export_folder / (
                    f"Audio_Files_{start_date}_to_{end_date}.zip"
                )

                def progress_callback(current, total, successful, failed):
                    # Called after every file: stops the export if requested
                    self.check_cancel()

                    self.update_status(
                        f"Processing {current}/{total}  |  "
                        f"Downloaded: {successful}  |  "
                        f"Failed: {failed}",
                        current / total
                    )

                result = create_audio_zip(
                    records,
                    zip_path,
                    progress_callback
                )

                self.check_cancel()

                if result["successful"] == 0:
                    self.update_status(
                        "No audio files downloaded successfully.",
                        0,
                        RED
                    )
                    return

                if email_zip:

                    # Last chance to stop; after this the email cannot be stopped
                    with self.state_lock:
                        self.check_cancel()
                        self.email_started = True

                    self.after(0, lambda: self.set_button_mode("emailing"))
                    self.update_status("Sending email...", 1)

                    send_audio_email(
                        str(zip_path),
                        start_date,
                        end_date
                    )

                summary = (
                    f"Completed! Downloaded: {result['successful']} | "
                    f"Failed: {result['failed']}"
                )

                self.update_status(summary, 1, GREEN)

                if output_dir is not None:
                    self.after(
                        0,
                        lambda: self.show_completed(
                            summary, zip_path, output_dir, email_zip
                        )
                    )
                else:
                    self.after(
                        0,
                        lambda: messagebox.showinfo(
                            "Export Completed",
                            f"{summary}\n\nEmail sent successfully"
                        )
                    )

        except ExportCancelled:
            # Remove the incomplete ZIP so nobody mistakes it for a full export
            if output_dir is not None and zip_path is not None:
                try:
                    Path(zip_path).unlink(missing_ok=True)
                except OSError:
                    pass

            self.update_status("Export stopped.", 0, GOLD_TEXT)

            self.after(
                0,
                lambda: messagebox.showinfo(
                    "Export Stopped",
                    "The export was stopped.\n\n"
                    "No file was saved and no email was sent."
                )
            )

        except Exception as error:
            error_text = str(error)
            self.update_status(f"Error: {error_text}", 0, RED)

            self.after(
                0,
                lambda: messagebox.showerror("Export Failed", error_text)
            )

        finally:
            self.after(0, self.reset_export_button)

    # ==================================================
    # COMPLETION / RESET
    # ==================================================

    def show_completed(self, summary, zip_path, output_dir, email_zip):
        extra = "\nEmail sent successfully." if email_zip else ""

        open_it = messagebox.askyesno(
            "Export Completed",
            f"{summary}\n\nSaved to:\n{zip_path}{extra}\n\n"
            "Open the folder now?"
        )

        if open_it:
            self.open_folder(output_dir)

    def reset_export_button(self):
        self.exporting = False
        self.email_started = False
        self.cancel_event.clear()
        self.set_button_mode("ready")


# ==================================================
# ENTRY POINT
# ==================================================

if __name__ == "__main__":
    app = AudioExportApp()
    app.mainloop()