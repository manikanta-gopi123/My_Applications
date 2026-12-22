"""
mysql_fetch.py - READ-ONLY queries on MySQL (SELECT only, nothing is created or changed there).

* wa_message_cdr keeps only 7 days. Older rows live in wa_message_cdr_bkp (same structure). BOTH are read.
  Per country the LARGER of the two counts is used, so a day that exists in both tables is never counted twice.
* We never connect INTO a database (a read-only user gets error 1044 for the 'mysql' schema).
  The database that holds wa_message_cdr is found automatically (or set "table_main"/"table_backup" in config.json).
"""
from datetime import timedelta

import settings as S
import database as D


def _s(x):
    return x.decode() if isinstance(x, (bytes, bytearray)) else str(x)


def _q(name):
    parts = name.replace('`', '').split('.')
    if not all(p and all(ch.isalnum() or ch in '_$' for ch in p) for p in parts):
        raise RuntimeError(f'Unsafe table name in config.json: {name}')
    return '.'.join(f'`{p}`' for p in parts)


def sources(brand):
    """[(component, phone_number_ids, module_types)] that can be fetched for this brand."""
    out = []
    for comp in S.COMPONENTS[brand]:
        if comp in S.IDS:
            out.append((comp, [S.IDS[comp]], list(S.MODULES)))
        elif comp == 'Clubhouse':
            try:
                ch = S.load_config().get('clubhouse') or {}
            except Exception:
                ch = {}
            if ch.get('phone_number_ids'):
                out.append((comp, [str(x) for x in ch['phone_number_ids']], ch.get('module_types') or list(S.MODULES)))
    return out


def find_tables(cur, preferred_schema=None):
    """Returns ([('M', main_table), ('B', backup_table)], warning)."""
    cfg = S.load_config()
    if cfg.get('table_main'):
        t = [('M', _q(cfg['table_main']))]
        if cfg.get('table_backup'):
            t.append(('B', _q(cfg['table_backup'])))
        return t, ''
    cur.execute("SELECT table_schema, table_name FROM information_schema.tables "
                "WHERE table_name IN ('wa_message_cdr','wa_message_cdr_bkp')")
    found = {}
    for sch, tn in cur.fetchall():
        found.setdefault(_s(sch), {})[_s(tn).lower()] = _s(tn)
    mains = [sc for sc, t in found.items() if 'wa_message_cdr' in t]
    if not mains:
        raise RuntimeError('Table wa_message_cdr was not found in any database this MySQL user can see.\n'
                           'Add  "table_main": "yourdb.wa_message_cdr"  (and "table_backup") to config.json.')
    pick = preferred_schema if preferred_schema in mains else max(mains, key=lambda sc: (len(found[sc]), sc))
    tables = [('M', _q(f"{pick}.{found[pick]['wa_message_cdr']}"))]
    bkp = pick if 'wa_message_cdr_bkp' in found[pick] else next((sc for sc, t in found.items() if 'wa_message_cdr_bkp' in t), None)
    warn = ''
    if bkp:
        tables.append(('B', _q(f"{bkp}.{found[bkp]['wa_message_cdr_bkp']}")))
    else:
        warn = 'wa_message_cdr_bkp is not visible to this user - days older than 7 days may be incomplete.'
    return tables, warn


def fetch_day(cursor, tables, ids, modules, day):
    where = (f"w.phone_number_id IN ({','.join(['%s'] * len(ids))}) "
            f"AND w.module_type IN ({','.join(['%s'] * len(modules))}) "
            "AND (w.template_name IS NULL OR w.template_name NOT LIKE '%feedback%') "
            "AND w.received_date >= %s AND w.received_date < %s")

    parts = [f"SELECT '{tag}' AS src, {S.COUNTRY_SQL} AS ctry, COUNT(*) AS qty FROM {tbl} w WHERE {where} GROUP BY ctry"
             for tag, tbl in tables]
    one = tuple(ids) + tuple(modules) + (day.isoformat(), (day + timedelta(days=1)).isoformat())
    cursor.execute(' UNION ALL '.join(parts), one * len(tables))
    best = {}
    for _src, ctry, qty in cursor.fetchall():
        country = _s(ctry)
        best[country] = max(best.get(country, 0), int(qty))
        other_count = best.pop('other countries', 0)
        best['KSA'] = best.get('KSA', 0) + other_count
    return list(best.items())


def capture(brand, start, end, progress=None):
    """Reads every day from `start` to `end` (today included) into the local ledger. Returns (days_read, warning)."""
    today = S.today()
    end = min(end, today)
    start = max(start, S.first_day(brand))          # days inside the hard-coded baseline are never read again
    if end < start:
        return 0, ''
    srcs = sources(brand)
    con = D.db()
    try:
        done = {(r[0], r[1]) for r in con.execute('SELECT day,component FROM captured WHERE brand=?', (brand,))}
        recheck_from = today - timedelta(days=S.RECHECK_DAYS)
        todo = []
        for n in range((end - start).days + 1):
            d = start + timedelta(days=n)
            if d >= recheck_from or any((d.isoformat(), c) not in done for c, _, _ in srcs):
                todo.append(d)
        if not todo:
            return 0, ''
        import mysql.connector
        cfg = dict(S.load_config()['mysql'])
        pref = cfg.pop('database', None)
        if pref in ('', 'mysql', 'information_schema', 'sys', 'performance_schema'):
            pref = None
        my = mysql.connector.connect(connection_timeout=20, **cfg)
        try:
            cur = my.cursor()
            tables, warn = find_tables(cur, pref)
            for i, day in enumerate(todo, 1):
                results = [(c, fetch_day(cur, tables, ids, mods, day)) for c, ids, mods in srcs]
                key = day.isoformat()
                with con:        # one day = one atomic write (local SQLite only)
                    for comp, rows in results:
                        con.execute('DELETE FROM daily_usage WHERE day=? AND brand=? AND component=?', (key, brand, comp))
                        con.executemany('INSERT INTO daily_usage VALUES (?,?,?,?,?)',
                                        [(key, brand, c, comp, int(q)) for c, q in rows])
                        con.execute('INSERT OR REPLACE INTO captured VALUES (?,?,?)', (key, brand, comp))
                if progress:
                    progress(i, len(todo))
        finally:
            my.close()
        return len(todo), warn
    finally:
        con.close()
