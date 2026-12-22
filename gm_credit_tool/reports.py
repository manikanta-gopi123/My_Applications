"""reports.py - balance and consumption maths, plus text / HTML renderings used by Copy and Email."""
import csv
import io
from datetime import datetime

import settings as S
import database as D


def balance_rows(brand, end):
    """Per country: [country, <consumption per component>, allocated, balance]  (all whole numbers)."""
    con = D.db()
    lim = S.BASELINE_DATE[brand].isoformat()
    rows = []
    for country in S.COUNTRIES:
        vals = []
        for comp in S.COMPONENTS[brand]:
            base = con.execute('SELECT consumed FROM baseline WHERE brand=? AND country=? AND component=?',
                               (brand, country, comp)).fetchone()[0]
            recent = con.execute('SELECT COALESCE(SUM(consumed),0) FROM daily_usage WHERE brand=? AND country=? '
                                 'AND component=? AND day>? AND day<=?',
                                 (brand, country, comp, lim, end.isoformat())).fetchone()[0]
            vals.append(int(base) + int(recent))
        allocated = con.execute('SELECT amount FROM allocations WHERE brand=? AND country=?', (brand, country)).fetchone()[0]
        rows.append([country, *vals, int(allocated), int(allocated) - sum(vals)])
    con.close()
    return rows


def country_rows(brand, start, end):
    """Consumption between two dates, summed per country (no allocation / balance)."""
    comps = S.COMPONENTS[brand]
    lim = S.BASELINE_DATE[brand].isoformat()
    con = D.db()
    data = {}
    for country, comp, q in con.execute(
            'SELECT country,component,SUM(consumed) FROM daily_usage WHERE brand=? AND day BETWEEN ? AND ? AND day>? '
            'GROUP BY country,component', (brand, start.isoformat(), end.isoformat(), lim)):
        data.setdefault(country, {})[comp] = int(q)
    con.close()
    rows = []
    for country in S.COUNTRIES:
        vals = [data.get(country, {}).get(c, 0) for c in comps]
        rows.append([country, *vals, sum(vals)])
    return rows


def build_snapshot(brand, mode, start, end, extra=''):
    """mode: 'balance' (through `end`) | 'country' (per-country consumption, start..end)."""
    import mysql_fetch
    labels = [S.LABELS[c] for c in S.COMPONENTS[brand]]
    notes = []
    if brand == 'CAD' and not any(c == 'Clubhouse' for c, _, _ in mysql_fetch.sources(brand)):
        notes.append('Clubhouse Reservation: only the baseline up to 13 Dec 2026 is included. '
                     'Add "clubhouse" phone_number_ids in config.json to capture new usage.')
    if end >= S.today():
        notes.append("Today's figures are partial (the day is still running) and are refreshed every time you click Get Credits.")
    if extra:
        notes.append(extra)
    name = S.BRAND_NAME[brand]
    if mode == 'balance':
        end = max(end, S.BASELINE_DATE[brand])
        return dict(kind='balance', brand=brand, notes=' '.join(notes), start=start, end=end,
                    title=f'{name} - Credits balance through {end:%d %b %Y}',
                    columns=['Country', *labels, 'Allocated Credits', 'Balance Credits'],
                    rows=balance_rows(brand, end))
    return dict(kind='country', brand=brand, notes=' '.join(notes), start=start, end=end,
                title=f'{name} - Country-wise consumption {start:%d %b %Y} to {end:%d %b %Y}',
                columns=['Country', *labels, 'Total'], rows=country_rows(brand, start, end))


def total_row(snap):
    rows = snap['rows']
    return ['Grand Total'] + [sum(r[i] for r in rows) for i in range(1, len(snap['columns']))]


def to_tsv(snap, sep='\t'):
    out = io.StringIO()
    w = csv.writer(out, delimiter=sep)
    w.writerow(snap['columns'])
    for r in snap['rows'] + [total_row(snap)]:
        w.writerow(r)
    return out.getvalue()


def to_html(snap):
    """Looks like your Excel sheet: yellow header, borders, negative balances in red."""
    th = ''.join(f"<th style='background:#ffeb3b;color:#000;padding:6px 12px;border:1px solid #000'>{c}</th>" for c in snap['columns'])
    body = ''
    for r in snap['rows'] + [total_row(snap)]:
        neg = snap['kind'] == 'balance' and r[-1] < 0
        st = 'background:#e53935;color:#fff;' if neg else ''
        tds = ''.join(f"<td style='padding:5px 12px;border:1px solid #000;text-align:center;{st}'>"
                      f"{S.fmt(v) if isinstance(v, int) else v}</td>" for v in r)
        body += f'<tr>{tds}</tr>'
    note = f"<p style='color:#b3123f'>{snap['notes']}</p>" if snap['notes'] else ''
    return (f"<div style='font-family:Segoe UI,Arial'><h3>{snap['title']}</h3>{note}"
            f"<table style='border-collapse:collapse;font-size:13px'><tr>{th}</tr>{body}</table>"
            f"<p style='font-size:11px;color:#555'>Generated {datetime.now():%d %b %Y %H:%M}</p></div>")
