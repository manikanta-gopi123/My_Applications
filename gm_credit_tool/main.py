"""main.py - start the application:  python main.py"""
import sys
import tkinter as tk
from tkinter import messagebox


def run():
    try:
        import tkcalendar  # noqa: F401
    except ImportError:
        tk.Tk().withdraw()
        messagebox.showerror('Missing package', 'Run:  pip install tkcalendar mysql-connector-python pywin32')
        sys.exit(1)
    import database
    from ui_main import App
    database.init_db()
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == '__main__':
    run()
