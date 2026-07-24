"""mAARifa — master data.

Lets the Pricing team define benefits, bands and rate loadings from the Admin
screen instead of editing Python. Everything here is read by
maarifa.pricing.benefit_band() and rendered into the Word write-up
automatically, so a new benefit needs no code change and no redeploy.

Three tables:
  custom_benefits        one row per admin-defined benefit
  benefit_overrides      edits to bands of the SHIPPED schedule
  rate_loadings          percentage / flat loadings applied at pricing time

Every write is stamped with the user and time. Nothing is hard-deleted.
"""
import json
import datetime as _dt

from maarifa.db import get_db

SECTIONS = ['inpatient', 'outpatient', 'dental', 'optical', 'maternity']
PRODUCT_TYPES = ['Standard Corporate', 'Micro', 'Both']
BASIS = ['Fixed amount', 'Percent of inpatient limit', 'Wording only']


# ─────────────────────────────────────────────────────────────────────
#  Schema
# ─────────────────────────────────────────────────────────────────────
def init_master_data():
    conn = get_db()
    conn.executescript('''
    CREATE TABLE IF NOT EXISTS custom_benefits (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        key TEXT NOT NULL UNIQUE,
        label TEXT NOT NULL,
        section TEXT NOT NULL DEFAULT 'inpatient',
        product_type TEXT NOT NULL DEFAULT 'Both',
        industries TEXT DEFAULT '',          -- '' = all industries, else CSV
        basis TEXT NOT NULL DEFAULT 'Fixed amount',
        values_json TEXT NOT NULL DEFAULT '[]',
        sort_order INTEGER DEFAULT 500,
        active INTEGER NOT NULL DEFAULT 1,
        created_by TEXT, created_at TEXT DEFAULT (datetime('now')),
        updated_by TEXT, updated_at TEXT
    );
    CREATE TABLE IF NOT EXISTS benefit_overrides (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        key TEXT NOT NULL,
        band_index INTEGER NOT NULL,
        value_json TEXT NOT NULL,
        note TEXT,
        active INTEGER NOT NULL DEFAULT 1,
        created_by TEXT, created_at TEXT DEFAULT (datetime('now')),
        UNIQUE(key, band_index)
    );
    CREATE TABLE IF NOT EXISTS rate_loadings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        benefit TEXT NOT NULL DEFAULT 'inpatient',
        product_type TEXT NOT NULL DEFAULT 'Both',
        industries TEXT DEFAULT '',
        pct REAL NOT NULL DEFAULT 0,
        flat REAL NOT NULL DEFAULT 0,
        flat_basis TEXT NOT NULL DEFAULT 'per family',
        reason TEXT,
        active INTEGER NOT NULL DEFAULT 1,
        created_by TEXT, created_at TEXT DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS master_data_audit (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        actor TEXT, action TEXT, target TEXT, detail TEXT,
        at TEXT DEFAULT (datetime('now'))
    );
    ''')
    conn.commit()
    conn.close()


def _audit(actor, action, target, detail=''):
    conn = get_db()
    conn.execute('INSERT INTO master_data_audit (actor,action,target,detail) VALUES (?,?,?,?)',
                 (actor or 'system', action, target, detail))
    conn.commit(); conn.close()


def get_master_audit(limit=100):
    conn = get_db()
    rows = conn.execute('SELECT * FROM master_data_audit ORDER BY id DESC LIMIT ?', (limit,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ─────────────────────────────────────────────────────────────────────
#  Bands (mirrors data/benefit_schedule.json so the UI can label them)
# ─────────────────────────────────────────────────────────────────────
def band_labels():
    from maarifa.pricing import _load_schedule
    out = []
    for b in _load_schedule()['bands']:
        hi = b['max']
        lo_s = f"{b['min']:,}"
        hi_s = 'and above' if hi > 10 ** 11 else f"< {hi:,}"
        out.append(f"{lo_s} {hi_s}")
    return out


def band_count():
    return len(band_labels())


# ─────────────────────────────────────────────────────────────────────
#  Custom benefits
# ─────────────────────────────────────────────────────────────────────
def _slug(label):
    s = ''.join(ch.lower() if ch.isalnum() else '_' for ch in (label or '').strip())
    while '__' in s:
        s = s.replace('__', '_')
    return s.strip('_')[:48] or 'benefit'


def save_custom_benefit(label, values, section='inpatient', product_type='Both',
                        industries='', basis='Fixed amount', sort_order=500,
                        actor='', key=None, active=True):
    """Create or update an admin-defined benefit.

    values: list, one entry per band. Numbers for a fixed amount, {'pct': n}
    for a percentage of the inpatient limit, or a string for wording.
    """
    label = (label or '').strip()
    if not label:
        raise ValueError('Benefit name is required')
    if section not in SECTIONS:
        raise ValueError(f'Section must be one of: {", ".join(SECTIONS)}')
    if product_type not in PRODUCT_TYPES:
        raise ValueError(f'Product type must be one of: {", ".join(PRODUCT_TYPES)}')

    n = band_count()
    values = list(values or [])
    if len(values) < n:
        values += [0] * (n - len(values))
    values = values[:n]

    # Normalise: numeric strings -> numbers, blank -> 0
    norm = []
    for v in values:
        if isinstance(v, str):
            t = v.replace(',', '').strip()
            if t == '':
                norm.append(0); continue
            if t.endswith('%'):
                try: norm.append({'pct': float(t[:-1])}); continue
                except ValueError: pass
            try:
                norm.append(int(float(t))); continue
            except ValueError:
                norm.append(v); continue
        norm.append(v)

    key = key or _slug(label)
    conn = get_db()
    try:
        existing = conn.execute('SELECT id FROM custom_benefits WHERE key=?', (key,)).fetchone()
        if existing:
            conn.execute(
                'UPDATE custom_benefits SET label=?,section=?,product_type=?,industries=?,'
                'basis=?,values_json=?,sort_order=?,active=?,updated_by=?,updated_at=? WHERE key=?',
                (label, section, product_type, industries or '', basis, json.dumps(norm),
                 int(sort_order or 500), 1 if active else 0, actor,
                 _dt.datetime.now().isoformat(timespec='seconds'), key))
            act = 'update_benefit'
        else:
            conn.execute(
                'INSERT INTO custom_benefits (key,label,section,product_type,industries,basis,'
                'values_json,sort_order,active,created_by) VALUES (?,?,?,?,?,?,?,?,?,?)',
                (key, label, section, product_type, industries or '', basis, json.dumps(norm),
                 int(sort_order or 500), 1 if active else 0, actor))
            act = 'create_benefit'
        conn.commit()
    finally:
        conn.close()
    _audit(actor, act, key, json.dumps(norm))
    _invalidate()
    return key


def list_custom_benefits(include_inactive=True):
    conn = get_db()
    q = 'SELECT * FROM custom_benefits'
    if not include_inactive:
        q += ' WHERE active=1'
    q += ' ORDER BY sort_order, label'
    rows = conn.execute(q).fetchall()
    conn.close()
    out = []
    for r in rows:
        d = dict(r)
        try: d['values'] = json.loads(d.get('values_json') or '[]')
        except Exception: d['values'] = []
        out.append(d)
    return out


def set_benefit_active(key, active, actor=''):
    conn = get_db()
    conn.execute('UPDATE custom_benefits SET active=?,updated_by=?,updated_at=? WHERE key=?',
                 (1 if active else 0, actor, _dt.datetime.now().isoformat(timespec='seconds'), key))
    conn.commit(); conn.close()
    _audit(actor, 'activate' if active else 'deactivate', key)
    _invalidate()


def delete_custom_benefit(key, actor=''):
    conn = get_db()
    conn.execute('DELETE FROM custom_benefits WHERE key=?', (key,))
    conn.commit(); conn.close()
    _audit(actor, 'delete_benefit', key)
    _invalidate()


def _matches(industries, industry):
    if not industries:
        return True
    if not industry:
        return False
    want = [x.strip().lower() for x in industries.split(',') if x.strip()]
    return (industry or '').strip().lower() in want


def get_active_custom_benefits(industry=None, product_type=None):
    """Schedule-shaped dicts for pricing.benefit_band() / schedule_rows()."""
    out = []
    for b in list_custom_benefits(include_inactive=False):
        if not _matches(b.get('industries'), industry):
            continue
        pt = b.get('product_type') or 'Both'
        if product_type and pt != 'Both' and pt != product_type:
            continue
        out.append({'key': b['key'], 'label': b['label'], 'section': b['section'],
                    'order': b.get('sort_order', 500), 'values': b.get('values', [])})
    return out


# ─────────────────────────────────────────────────────────────────────
#  Overrides to the shipped schedule
# ─────────────────────────────────────────────────────────────────────
def set_override(key, band_index, value, note='', actor=''):
    if isinstance(value, str):
        t = value.replace(',', '').strip()
        if t.endswith('%'):
            try: value = {'pct': float(t[:-1])}
            except ValueError: pass
        else:
            try: value = int(float(t))
            except ValueError: value = value
    conn = get_db()
    conn.execute(
        'INSERT INTO benefit_overrides (key,band_index,value_json,note,created_by) VALUES (?,?,?,?,?) '
        'ON CONFLICT(key,band_index) DO UPDATE SET value_json=excluded.value_json,'
        'note=excluded.note,created_by=excluded.created_by,active=1',
        (key, int(band_index), json.dumps(value), note, actor))
    conn.commit(); conn.close()
    _audit(actor, 'override', f'{key}[{band_index}]', json.dumps(value))
    _invalidate()


def clear_override(key, band_index, actor=''):
    conn = get_db()
    conn.execute('DELETE FROM benefit_overrides WHERE key=? AND band_index=?', (key, int(band_index)))
    conn.commit(); conn.close()
    _audit(actor, 'clear_override', f'{key}[{band_index}]')
    _invalidate()


def get_overrides():
    conn = get_db()
    try:
        rows = conn.execute('SELECT key,band_index,value_json FROM benefit_overrides WHERE active=1').fetchall()
    except Exception:
        conn.close(); return {}
    conn.close()
    out = {}
    for r in rows:
        try: out.setdefault(r['key'], {})[int(r['band_index'])] = json.loads(r['value_json'])
        except Exception: pass
    return out


# ─────────────────────────────────────────────────────────────────────
#  Rate loadings
# ─────────────────────────────────────────────────────────────────────
def save_loading(name, benefit='inpatient', pct=0, flat=0, flat_basis='per family',
                 product_type='Both', industries='', reason='', actor=''):
    if not (name or '').strip():
        raise ValueError('Loading name is required')
    conn = get_db()
    conn.execute(
        'INSERT INTO rate_loadings (name,benefit,product_type,industries,pct,flat,flat_basis,reason,created_by) '
        'VALUES (?,?,?,?,?,?,?,?,?)',
        (name.strip(), benefit, product_type, industries or '', float(pct or 0),
         float(flat or 0), flat_basis, reason, actor))
    conn.commit(); conn.close()
    _audit(actor, 'create_loading', name, f'{pct}% / {flat} {flat_basis}')
    _invalidate()


def list_loadings(include_inactive=True):
    conn = get_db()
    q = 'SELECT * FROM rate_loadings'
    if not include_inactive:
        q += ' WHERE active=1'
    rows = conn.execute(q + ' ORDER BY id DESC').fetchall()
    conn.close()
    return [dict(r) for r in rows]


def set_loading_active(lid, active, actor=''):
    conn = get_db()
    conn.execute('UPDATE rate_loadings SET active=? WHERE id=?', (1 if active else 0, lid))
    conn.commit(); conn.close()
    _audit(actor, 'activate_loading' if active else 'deactivate_loading', str(lid))
    _invalidate()


def loading_factor(benefit, industry=None, product_type=None):
    """Multiplier and flat addition to apply to a benefit's rate."""
    pct_total, flat_family, flat_life = 0.0, 0.0, 0.0
    for l in list_loadings(include_inactive=False):
        if l['benefit'] not in (benefit, 'all'):
            continue
        if not _matches(l.get('industries'), industry):
            continue
        pt = l.get('product_type') or 'Both'
        if product_type and pt != 'Both' and pt != product_type:
            continue
        pct_total += float(l.get('pct') or 0)
        if (l.get('flat_basis') or 'per family') == 'per life':
            flat_life += float(l.get('flat') or 0)
        else:
            flat_family += float(l.get('flat') or 0)
    return (1.0 + pct_total / 100.0), flat_family, flat_life


# ─────────────────────────────────────────────────────────────────────
def _invalidate():
    try:
        from maarifa.pricing import reload_schedule
        reload_schedule()
    except Exception:
        pass
