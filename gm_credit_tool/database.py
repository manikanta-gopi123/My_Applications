"""database.py - local SQLite ledger: baseline, daily usage, allocations (add / update / revoke / remove) and audit."""
import sqlite3

import settings as S


def db():
    return sqlite3.connect(S.DB_PATH, timeout=30)


def init_db():
    con = db()
    with con:
        con.execute('CREATE TABLE IF NOT EXISTS baseline (brand TEXT, country TEXT, component TEXT, consumed INTEGER, PRIMARY KEY(brand,country,component))')
        con.execute('CREATE TABLE IF NOT EXISTS allocations (brand TEXT, country TEXT, amount INTEGER NOT NULL, PRIMARY KEY(brand,country))')
        con.execute('CREATE TABLE IF NOT EXISTS allocation_audit (id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT DEFAULT CURRENT_TIMESTAMP, brand TEXT, country TEXT, action TEXT, old_amount INTEGER, new_amount INTEGER)')
        con.execute('CREATE TABLE IF NOT EXISTS daily_usage (day TEXT, brand TEXT, country TEXT, component TEXT, consumed INTEGER, PRIMARY KEY(day,brand,country,component))')
        con.execute('CREATE TABLE IF NOT EXISTS captured (day TEXT, brand TEXT, component TEXT, PRIMARY KEY(day,brand,component))')
        con.execute('CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)')
        for brand, comps in S.BASELINE.items():
            tag = S.BASELINE_TAG[brand]
            row = con.execute('SELECT v FROM meta WHERE k=?', (f'baseline_{brand}',)).fetchone()
            if not row or row[0] != tag:
                # new hard-coded figures: overwrite the baseline and drop stored days the baseline now already covers
                for comp, vals in comps.items():
                    for country, v in zip(S.COUNTRIES, vals):
                        con.execute('INSERT OR REPLACE INTO baseline VALUES (?,?,?,?)', (brand, country, comp, v))
                lim = S.BASELINE_DATE[brand].isoformat()
                con.execute('DELETE FROM daily_usage WHERE brand=? AND day<=?', (brand, lim))
                con.execute('DELETE FROM captured WHERE brand=? AND day<=?', (brand, lim))
                con.execute('INSERT OR REPLACE INTO meta VALUES (?,?)', (f'baseline_{brand}', tag))
            for country, a in zip(S.COUNTRIES, S.ALLOC[brand]):          # your own allocation edits are never overwritten
                con.execute('INSERT OR IGNORE INTO allocations VALUES (?,?,?)', (brand, country, a))
    con.close()


def last_captured(brand):
    con = db()
    v = con.execute('SELECT MAX(day) FROM captured WHERE brand=?', (brand,)).fetchone()[0]
    con.close()
    return v


def clear_daily(brand):
    con = db()
    with con:
        con.execute('DELETE FROM daily_usage WHERE brand=?', (brand,))
        con.execute('DELETE FROM captured WHERE brand=?', (brand,))
    con.close()


# ------------------------------------------------------------ allocations
def get_allocation(brand, country):
    con = db()
    n = con.execute('SELECT amount FROM allocations WHERE brand=? AND country=?', (brand, country)).fetchone()[0]
    con.close()
    return int(n)


def preview_allocation(brand, country, action, raw):
    """Validates allocation changes and returns (old, new)."""

    raw = (raw or '').strip().replace(',', '')

    if not raw.isdigit():
        raise ValueError('Enter a non-negative whole number.')

    n = int(raw)

    if n > 10 ** 12:
        raise ValueError('Amount is too large.')

    old = get_allocation(brand, country)

    if action == 'Add':
        new = old + n

    elif action == 'Remove':
        new = old - n

    else:
        raise ValueError('Invalid allocation action.')

    if new < 0:
        raise ValueError(
            'Cannot remove more than the allocated credits.'
        )

    return old, new


def apply_allocation(brand, country, action, raw):
    old, new = preview_allocation(brand, country, action, raw)
    con = db()
    with con:
        con.execute('UPDATE allocations SET amount=? WHERE brand=? AND country=?', (new, brand, country))
        con.execute('INSERT INTO allocation_audit(brand,country,action,old_amount,new_amount) VALUES (?,?,?,?,?)',
                    (brand, country, action, old, new))
    con.close()
    return old, new


def audit_log(limit=60):
    con = db()
    rows = con.execute('SELECT timestamp,brand,country,action,old_amount,new_amount FROM allocation_audit '
                       'ORDER BY id DESC LIMIT ?', (limit,)).fetchall()
    con.close()
    return rows
