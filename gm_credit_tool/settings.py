"""
settings.py - constants, paths and small helpers. No network, no UI.

HOW THE NUMBERS WORK
  Balance = Allocated - (Baseline consumption + MySQL consumption AFTER the baseline date)
  * GM (Chevrolet & GMC): baseline is hard-coded up to 21 Dec 2026, so the date picker starts at 22 Dec 2026.
  * CAD (Cadillac Arabia): baseline is still up to 13 Dec 2026 (send the new figures to extend it).
  * Today is included. Today's number is partial (the day is still running), so it is re-read on every click.
"""
import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
if getattr(sys, 'frozen', False):
    APP_DIR = Path(sys.executable).resolve().parent
CONFIG = APP_DIR / 'config.json'
DATA_DIR = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'GM_Credit_Manager'
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / 'credits.sqlite3'          # local history (SQLite). MySQL is never written to.

# ---- last day already included in the hard-coded baseline, per brand
BASELINE_DATE = {'GM': date(2026, 12, 21), 'CAD': date(2026, 12, 21)}
BASELINE_TAG = {'GM': 'GM-2026-12-21', 'CAD': 'CAD-2026-12-21'}   # change the tag when you change the numbers below
RECHECK_DAYS = 3        # today + the last 3 days are always re-read from MySQL

COUNTRIES = ['UAE', 'KSA', 'KWT', 'Oman', 'QAT', 'BAH', 'JORDAN', 'LEBANON', 'other countries']
PREFIXES = [('971', 'UAE'), ('966', 'KSA'), ('965', 'KWT'), ('968', 'Oman'),
            ('974', 'QAT'), ('973', 'BAH'), ('962', 'JORDAN'), ('961', 'LEBANON')]

# ---- consumption already used, in the same order as COUNTRIES
BASELINE = {
    'GM': {'GMC':       [241051, 425885, 72961, 24964, 58880, 3083, 4077, 1500, 0],     # 1 Nov 2025 -> 21 Dec 2026
           'Chevrolet': [346038, 695580, 170087, 12589, 33329, 6750, 5341, 2862, 0]},
    'CAD': {'Cadillac': [195459, 384236, 74813, 7215, 39918, 3015, 3522, 1574, 0],      # 3 Jul 2025 -> 21 Dec 2026
            'Clubhouse': [10192, 130, 0, 0, 1, 2, 1, 0, 0]},
}
ALLOC = {'GM':  [677932, 1155000, 265311, 69567, 96900, 49406, 44701, 36504, 0],
         'CAD': [206000, 354642, 66340, 9631, 30000, 6684, 6105, 5598, 0]}
COMPONENTS = {'GM': ['GMC', 'Chevrolet'], 'CAD': ['Cadillac', 'Clubhouse']}
LABELS = {'GMC': 'GMC Consumption', 'Chevrolet': 'Chev Consumption',
          'Cadillac': 'Cadillac Arabia', 'Clubhouse': 'Clubhouse Reservation'}
BRAND_NAME = {'GM': 'Chevrolet & GMC', 'CAD': 'Cadillac Arabia'}
IDS = {'Chevrolet': '443593872181677', 'GMC': '526277400567508', 'Cadillac': '715581484970832'}
MODULES = ('WACAMPAIGN', 'HTTP', 'MOENGAGE', 'WAINSTANTCAMPAIGN', 'WAALERTCAMPAIGN',
           'FILEALERTCAMPAIGN', 'AUTOFILECAMPAIGN')

# No '%' characters here: with query parameters a literal % (LIKE '971%') breaks the MySQL driver.
COUNTRY_SQL = ("CASE LEFT(TRIM(LEADING '+' FROM CAST(w.mobile_no AS CHAR)),3) "
               + ' '.join(f"WHEN '{p}' THEN '{c}'" for p, c in PREFIXES) + " ELSE 'other countries' END")


def today():
    return date.today()


def first_day(brand):
    """First date the pickers allow = the day after the hard-coded baseline."""
    return BASELINE_DATE[brand] + timedelta(days=1)


def load_config():
    if not CONFIG.exists():
        raise RuntimeError(f'Missing configuration file: {CONFIG}')
    return json.loads(CONFIG.read_text(encoding='utf-8'))


def fmt(n):
    """Indian digit grouping: 1234567 -> 12,34,567"""
    n = int(n)
    s = str(abs(n))
    if len(s) > 3:
        head, tail, parts = s[:-3], s[-3:], []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ','.join(parts + [tail])
    return ('-' if n < 0 else '') + s
