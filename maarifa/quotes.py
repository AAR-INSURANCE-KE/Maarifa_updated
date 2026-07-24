"""mAARifa — AAR Insurance Kenya | Health Intelligence Platform.
Module: quotes  (auto-split from monolithic app.py; bodies unchanged).
"""

import os, json, math, uuid, zipfile, html, smtplib, ssl, sqlite3, hashlib, datetime, random
import secrets, time, csv, io
from datetime import date, timedelta, datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from email.message import EmailMessage
import threading
import logging, logging.handlers

from maarifa.db import get_db
from maarifa.logging_setup import log_error
from maarifa.utils import compute_payload_hash

def save_quote(result, payload, user, doc_generated=False, parent_id=None, version=1):
    conn = get_db()
    c    = conn.cursor()
    # ── Version control: never overwrite a prior quotation for the same insured ──
    # Same stable id (identical content) => idempotent update of that version.
    # New id for an insured that already has quotes => a NEW version; old rows kept.
    qid    = result['id']
    client = (payload.get('client') or '').strip()
    existing = c.execute('SELECT version, parent_id FROM quotes WHERE id=?', (qid,)).fetchone()
    if existing:
        version   = existing['version']
        parent_id = existing['parent_id']
    else:
        fam = c.execute(
            'SELECT id, version, parent_id FROM quotes '
            'WHERE lower(trim(client))=lower(trim(?)) ORDER BY version ASC',
            (client,)
        ).fetchall()
        if fam:
            parent_id = fam[0]['parent_id'] or fam[0]['id']   # family root
            version   = max(row['version'] for row in fam) + 1
        else:
            version = 1; parent_id = None
    try:
        c.execute('''INSERT OR REPLACE INTO quotes
            (id,version,parent_id,user_id,user_name,user_email,user_role,
             client,broker,industry,loading_pct,total_families,total_lives,
             net_premium,levy,phcf,stamp,gross_premium,per_member,
             soda_breach,doc_generated,status,categories_json,payload_json,updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,datetime('now'))''', (
            result['id'], version, parent_id,
            user.get('user_id'), user.get('name'), user.get('email'), user.get('role'),
            payload.get('client',''), payload.get('broker',''), payload.get('industry',''),
            float(payload.get('loading_pct') or 100),
            result['total_families'], result['total_lives'],
            result['net'], result['levy'], result['phcf'], result['stamp'],
            result['gross'], result['per_member'],
            1 if result['soda_breach'] else 0,
            1 if doc_generated else 0,
            'active',
            json.dumps(result['categories'], default=str),
            json.dumps(payload, default=str),
        ))
        # Clear any prior category rows for this quote id before re-inserting,
        # so re-saves (revisions, repeated draft saves) don't accumulate duplicates.
        c.execute('DELETE FROM quote_categories WHERE quote_id=?', (result['id'],))
        for cat in result['categories']:
            c.execute('''INSERT INTO quote_categories
                (quote_id,category_name,product_type,ip_limit,op_limit,den_limit,
                 opt_limit,mat_limit,panel,families,lives,ip_premium,op_premium,
                 den_premium,opt_premium,mat_premium)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', (
                result['id'], cat['name'], cat['product_type'],
                cat['ip_limit'], cat['op_limit'], cat['den_limit'],
                cat['opt_limit'], cat['mat_limit'], cat['panel'],
                cat['families'], cat['lives'],
                cat['ip'], cat['op'], cat['den'], cat['opt'], cat['mat'],
            ))
        conn.commit()
    except Exception as e:
        # Do not fail silently. Callers get None and can surface it; the error
        # is logged with the quote id so it can be traced.
        log_error(f'[QUOTE_SAVE] DB save error for quote {result.get("id")}: {e}')
        conn.close()
        return None
    finally:
        try: conn.close()
        except Exception: pass
    return result['id']

def queue_soda_approval(result, payload, user):
    """Add a quote to the SODA approval queue."""
    qid = uuid.uuid4().hex
    conn = get_db()
    conn.execute('''INSERT OR REPLACE INTO soda_queue
        (id,quote_id,user_id,user_name,user_email,client,broker,
         gross_premium,total_lives,payload_json,status)
        VALUES (?,?,?,?,?,?,?,?,?,?,?)''', (
        qid, result['id'],
        user.get('user_id'), user.get('name'), user.get('email'),
        payload.get('client',''), payload.get('broker',''),
        result['gross'], result['total_lives'],
        json.dumps(payload, default=str),
        'pending'
    ))

    conn.commit()
    conn.close()
    return qid

def get_soda_queue(status='pending'):
    conn = get_db()
    rows = conn.execute('''
        SELECT sq.*, q.categories_json
        FROM soda_queue sq
        LEFT JOIN quotes q ON q.id = sq.quote_id
        WHERE sq.status=? ORDER BY sq.submitted_at DESC
    ''', (status,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_user_soda_queue(user_email):
    """Get SODA queue entries for a specific sales user."""
    conn = get_db()
    rows = conn.execute('''
        SELECT * FROM soda_queue
        WHERE user_email=?
        ORDER BY submitted_at DESC LIMIT 20
    ''', (user_email,)).fetchall()
    conn.close()
    result = []
    for r in rows:
        d = dict(r)
        try:
            import datetime as dt
            sub = dt.datetime.fromisoformat(d.get('submitted_at','') or '')
            if d.get('actioned_at'):
                act = dt.datetime.fromisoformat(d['actioned_at'])
                d['tat_display'] = f"{(act-sub).total_seconds()/3600:.1f}h"
            else:
                d['tat_display'] = f"{(dt.datetime.now()-sub).total_seconds()/3600:.1f}h (open)"
        except:
            d['tat_display'] = '—'
        result.append(d)
    return result

def approve_soda(queue_id, approver_name, approved=True, rejection_note=''):
    status = 'approved' if approved else 'rejected'
    conn = get_db()
    row  = conn.execute('SELECT submitted_at FROM soda_queue WHERE id=?',(queue_id,)).fetchone()
    tat  = None
    if row and row['submitted_at']:
        try:
            import datetime as dt
            sub = dt.datetime.fromisoformat(row['submitted_at'])
            tat = (dt.datetime.now()-sub).total_seconds()/3600
        except: pass
    conn.execute("""UPDATE soda_queue
        SET status=?, actioned_by=?, actioned_at=datetime('now'),
            rejection_reason=?, tat_hours=?
        WHERE id=?""", (status, approver_name, rejection_note, tat, queue_id))
    conn.commit()
    conn.close()

def soda_queue_stats():
    conn = get_db()
    row = conn.execute('''
        SELECT
            COUNT(*) as total,
            SUM(CASE WHEN status='pending'  THEN 1 ELSE 0 END) as pending,
            SUM(CASE WHEN status='approved' THEN 1 ELSE 0 END) as approved,
            SUM(CASE WHEN status='rejected' THEN 1 ELSE 0 END) as rejected
        FROM soda_queue
    ''').fetchone()
    conn.close()
    return dict(row) if row else {}

def get_quote_approval_status(quote_id):
    """Check if a quote has been approved in the SODA queue."""
    conn = get_db()
    row = conn.execute(
        'SELECT status, actioned_by FROM soda_queue WHERE quote_id=? ORDER BY submitted_at DESC LIMIT 1',
        (quote_id,)
    ).fetchone()
    conn.close()
    return dict(row) if row else None

def update_quote_outcome(quote_id, outcome, winning_premium=None, winning_insurer=None,
                         lost_reason=None, tender_notes=None, tender_file=None):
    conn = get_db()
    conn.execute('''UPDATE quotes SET outcome=?,winning_premium=?,winning_insurer=?,
        lost_reason=?,tender_notes=?,tender_file=?,status=?,updated_at=datetime('now')
        WHERE id=?''',
        (outcome, winning_premium, winning_insurer, lost_reason,
         tender_notes, tender_file,
         'won' if outcome=='won' else ('lost' if outcome=='lost' else 'closed'),
         quote_id))
    conn.commit()
    conn.close()

def get_quote_versions(client_name):
    """Get all quotes for a client, grouped for revision selection."""
    conn = get_db()
    rows = conn.execute('''
        SELECT id,version,parent_id,client,broker,industry,gross_premium,
               total_lives,doc_generated,status,created_at,user_name,payload_json
        FROM quotes
        WHERE client LIKE ? AND doc_generated=1
        ORDER BY client, created_at DESC
    ''', (f'%{client_name}%',)).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def search_quotes(query, limit=30):
    """Search quotes by client or broker name."""
    conn = get_db()
    rows = conn.execute('''
        SELECT id,version,parent_id,client,broker,industry,gross_premium,
               total_lives,status,created_at,user_name,payload_json,doc_generated
        FROM quotes
        WHERE (client LIKE ? OR broker LIKE ?)
        ORDER BY created_at DESC LIMIT ?
    ''', (f'%{query}%', f'%{query}%', limit)).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_next_version(parent_id):
    conn = get_db()
    row = conn.execute(
        'SELECT MAX(version) FROM quotes WHERE parent_id=? OR id=?',
        (parent_id, parent_id)
    ).fetchone()
    conn.close()
    return (row[0] or 1) + 1

def analytics_summary():
    conn = get_db()
    c    = conn.cursor()

    per_day = c.execute('''
        SELECT date(created_at) as day, COUNT(*) as cnt, SUM(gross_premium) as total
        FROM quotes WHERE doc_generated=1 AND created_at >= date('now','-30 days')
        GROUP BY day ORDER BY day
    ''').fetchall()

    per_user = c.execute('''
        SELECT user_name, user_role, COUNT(*) as quotes,
               SUM(gross_premium) as total_premium,
               AVG(gross_premium) as avg_premium,
               SUM(CASE WHEN outcome='won' THEN 1 ELSE 0 END) as won,
               SUM(CASE WHEN outcome='lost' THEN 1 ELSE 0 END) as lost
        FROM quotes WHERE doc_generated=1
        GROUP BY user_email ORDER BY quotes DESC
    ''').fetchall()

    per_industry = c.execute('''
        SELECT industry, COUNT(*) as quotes,
               AVG(gross_premium) as avg_premium,
               SUM(gross_premium) as total_premium,
               AVG(per_member) as avg_per_member,
               AVG(gross_premium / NULLIF(total_lives,0)) as avg_per_life,
               SUM(CASE WHEN outcome='won' THEN 1 ELSE 0 END) as won,
               SUM(CASE WHEN outcome='lost' THEN 1 ELSE 0 END) as lost
        FROM quotes WHERE doc_generated=1 AND industry != ''
        GROUP BY industry ORDER BY quotes DESC
    ''').fetchall()

    top_clients = c.execute('''
        SELECT client, broker, COUNT(*) as quotes,
               MAX(gross_premium) as max_premium,
               SUM(gross_premium) as total_premium,
               MAX(version) as latest_version,
               status, outcome
        FROM quotes WHERE doc_generated=1 AND client != ''
        GROUP BY client ORDER BY total_premium DESC LIMIT 20
    ''').fetchall()

    soda = c.execute('''
        SELECT COUNT(*) as total,
               SUM(CASE WHEN soda_breach=1 THEN 1 ELSE 0 END) as breaches,
               SUM(CASE WHEN outcome='won' THEN 1 ELSE 0 END) as won,
               SUM(CASE WHEN outcome='lost' THEN 1 ELSE 0 END) as lost,
               AVG(gross_premium) as avg_premium,
               AVG(per_member) as avg_per_member
        FROM quotes WHERE doc_generated=1
    ''').fetchone()

    ip_dist = c.execute('''
        SELECT ip_limit, COUNT(*) as cnt, AVG(ip_premium/NULLIF(families,0)) as avg_rate
        FROM quote_categories WHERE ip_limit > 0
        GROUP BY ip_limit ORDER BY cnt DESC LIMIT 12
    ''').fetchall()

    # Win/loss intelligence
    lost_to = c.execute('''
        SELECT winning_insurer, COUNT(*) as cnt,
               AVG(winning_premium) as avg_winning_premium,
               AVG(gross_premium) as avg_aar_premium
        FROM quotes WHERE outcome='lost' AND winning_insurer IS NOT NULL AND winning_insurer != ''
        GROUP BY winning_insurer ORDER BY cnt DESC LIMIT 10
    ''').fetchall()

    # Premium per life by industry
    ppl_industry = c.execute('''
        SELECT industry,
               AVG(gross_premium / NULLIF(total_lives,0)) as avg_ppl,
               AVG(gross_premium / NULLIF(total_families,0)) as avg_ppf,
               COUNT(*) as n
        FROM quotes WHERE doc_generated=1 AND industry != '' AND total_lives > 0
        GROUP BY industry ORDER BY avg_ppl DESC
    ''').fetchall()

    recent = c.execute('''
        SELECT q.id, q.created_at, q.user_name, q.client, q.industry,
               q.gross_premium, q.total_lives, q.soda_breach,
               q.status, q.outcome, q.version, q.parent_id
        FROM quotes q WHERE q.doc_generated=1
        ORDER BY q.created_at DESC LIMIT 50
    ''').fetchall()

    conn.close()
    return {
        'per_day':      [dict(r) for r in per_day],
        'per_user':     [dict(r) for r in per_user],
        'per_industry': [dict(r) for r in per_industry],
        'top_clients':  [dict(r) for r in top_clients],
        'soda':         dict(soda) if soda else {},
        'soda_queue':   soda_queue_stats(),
        'ip_dist':      [dict(r) for r in ip_dist],
        'lost_to':      [dict(r) for r in lost_to],
        'ppl_industry': [dict(r) for r in ppl_industry],
        'recent':       [dict(r) for r in recent],
    }

def export_csv():
    conn = get_db()
    rows = conn.execute('''
        SELECT q.created_at, q.user_name, q.user_role, q.client, q.broker,
               q.industry, q.loading_pct, q.total_families, q.total_lives,
               q.gross_premium, q.per_member, q.soda_breach,
               qc.category_name, qc.product_type, qc.ip_limit, qc.op_limit,
               qc.den_limit, qc.opt_limit, qc.mat_limit, qc.panel,
               qc.families as cat_families, qc.lives as cat_lives
        FROM quotes q
        LEFT JOIN quote_categories qc ON q.id=qc.quote_id
        WHERE q.doc_generated=1
        ORDER BY q.created_at DESC
    ''').fetchall()
    conn.close()
    buf = io.StringIO()
    w   = csv.writer(buf)
    w.writerow(['Date','Prepared By','Role','Client','Broker','Industry',
                'Loading %','Total Families','Total Lives','Gross Premium (KES)',
                'Per Member (KES)','SODA Breach','Category','Product Type',
                'IP Limit','OP Limit','Dental','Optical','Maternity','Panel',
                'Cat Families','Cat Lives'])
    for r in rows:
        w.writerow(list(r))
    return buf.getvalue()

def save_draft(user_email, payload):
    conn = get_db()
    conn.execute("INSERT OR REPLACE INTO draft_quotes (id,user_email,payload_json,updated_at) VALUES (?,?,?,datetime('now'))",
                 (uuid.uuid4().hex, user_email, json.dumps(payload, default=str)))
    conn.commit(); conn.close()

def load_draft(user_email):
    conn = get_db()
    row  = conn.execute('SELECT payload_json,updated_at FROM draft_quotes WHERE user_email=?',(user_email,)).fetchone()
    conn.close()
    if row:
        try: return json.loads(row['payload_json']), row['updated_at']
        except: pass
    return None, None

def clear_draft(user_email):
    conn = get_db()
    conn.execute('DELETE FROM draft_quotes WHERE user_email=?',(user_email,))
    conn.commit(); conn.close()

def queue_soda_v14(result, payload, user, request_type='SODA Approval', is_revision=False, parent_quote_id=None, notes=''):
    conn = get_db()
    phash = compute_payload_hash(payload)
    existing = conn.execute(
        'SELECT id FROM soda_queue WHERE user_email=? AND payload_hash=? AND status IN (?,?)',
        (user.get('email'), phash, 'pending', 'approved')
    ).fetchone()
    if existing:
        conn.close()
        return existing['id']
    qid = uuid.uuid4().hex
    conn.execute("""INSERT INTO soda_queue
        (id,quote_id,user_id,user_email,user_name,client,broker,gross_premium,
         request_type,is_revision,parent_quote_id,status,payload_hash,notes,submitted_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,datetime('now'))""",
        (qid, result['id'], user.get('user_id'), user.get('email'), user.get('name'),
         payload.get('client',''), payload.get('broker',''), result['gross'],
         request_type, 1 if is_revision else 0, parent_quote_id, 'pending', phash, notes))
    conn.commit(); conn.close()
    return qid

def get_soda_queue_v14(status='all'):
    conn = get_db()
    if status == 'all':
        rows = conn.execute('SELECT * FROM soda_queue ORDER BY submitted_at DESC').fetchall()
    else:
        rows = conn.execute('SELECT * FROM soda_queue WHERE status=? ORDER BY submitted_at DESC',(status,)).fetchall()
    conn.close()
    results = []
    for r in rows:
        d = dict(r)
        try:
            sub = datetime.fromisoformat(d.get('submitted_at','') or '')
            if d.get('actioned_at'):
                act = datetime.fromisoformat(d['actioned_at'])
                d['tat_display'] = f"{(act-sub).total_seconds()/3600:.1f}h"
            else:
                d['tat_display'] = f"{(datetime.now()-sub).total_seconds()/3600:.1f}h (open)"
        except:
            d['tat_display'] = '—'
        results.append(d)
    return results

def get_soda_intel_files(soda_queue_id):
    conn = get_db()
    rows = conn.execute('SELECT * FROM soda_intel_files WHERE soda_queue_id=? ORDER BY created_at',(soda_queue_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def add_soda_intel_file(soda_queue_id, user, filename, filepath, file_type, file_size, description=''):
    conn = get_db()
    conn.execute('INSERT INTO soda_intel_files (id,soda_queue_id,uploaded_by,filename,filepath,file_type,file_size,description) VALUES (?,?,?,?,?,?,?,?)',
                 (uuid.uuid4().hex, soda_queue_id, user.get('email'), filename, filepath, file_type, file_size, description))
    conn.commit(); conn.close()

def approve_soda_v14(queue_id, approver, approved=True, notes=''):
    conn = get_db()
    status = 'approved' if approved else 'rejected'
    row = conn.execute('SELECT submitted_at FROM soda_queue WHERE id=?',(queue_id,)).fetchone()
    tat = None
    if row and row['submitted_at']:
        try:
            sub = datetime.fromisoformat(row['submitted_at'])
            tat = (datetime.now() - sub).total_seconds() / 3600
        except: pass
    conn.execute("UPDATE soda_queue SET status=?,actioned_by=?,actioned_at=datetime('now'),notes=?,tat_hours=? WHERE id=?",
        (status, approver.get('name',''), notes, tat, queue_id))
    conn.commit(); conn.close()


def return_soda_v14(queue_id, user, note=''):
    """Pricing returns a SODA request to Sales for more information (e.g. market
    intelligence). Sales can then upload supporting files and re-submit."""
    conn = get_db()
    try:
        conn.execute(
            "UPDATE soda_queue SET status='returned', actioned_at=datetime('now'), "
            "actioned_by=?, pricing_notes=? WHERE id=?",
            (user.get('email'), note, queue_id))
        conn.commit()
    finally:
        conn.close()


def dashboard_metrics():
    """Extended dashboard metrics: portfolio totals, revisions, key-scheme
    governance, and SODA turnaround — reads the v1.8 governance substrate."""
    conn = get_db(); c = conn.cursor()
    tot = c.execute('''SELECT COUNT(*) quotes, COUNT(DISTINCT lower(trim(client))) insureds,
        COALESCE(SUM(gross_premium),0) gwp, COALESCE(AVG(gross_premium),0) avg_prem,
        COALESCE(AVG(gross_premium/NULLIF(total_lives,0)),0) avg_per_life,
        SUM(CASE WHEN version>1 THEN 1 ELSE 0 END) revisions,
        SUM(CASE WHEN soda_breach=1 THEN 1 ELSE 0 END) breaches
        FROM quotes WHERE doc_generated=1''').fetchone()
    gov = c.execute('''SELECT COUNT(*) total,
        SUM(CASE WHEN status='released' THEN 1 ELSE 0 END) released,
        SUM(CASE WHEN status IN ('exec_approved','exec_approved_conditional') THEN 1 ELSE 0 END) approved,
        SUM(CASE WHEN status='exec_approved_conditional' THEN 1 ELSE 0 END) conditional,
        SUM(CASE WHEN status='exec_declined' THEN 1 ELSE 0 END) declined,
        SUM(CASE WHEN status='forwarded_to_exec' THEN 1 ELSE 0 END) with_exec,
        COALESCE(SUM(final_premium),0) released_premium
        FROM actuarial_cases''').fetchone()
    tat = c.execute('''SELECT COALESCE(AVG(tat_hours),0) avg_tat,
        SUM(CASE WHEN status='approved' THEN 1 ELSE 0 END) approved,
        SUM(CASE WHEN status='rejected' THEN 1 ELSE 0 END) rejected,
        SUM(CASE WHEN status='returned' THEN 1 ELSE 0 END) returned,
        SUM(CASE WHEN status='pending' THEN 1 ELSE 0 END) pending,
        COUNT(*) total FROM soda_queue''').fetchone()
    conn.close()
    return {'totals': dict(tot) if tot else {}, 'governance': dict(gov) if gov else {},
            'tat': dict(tat) if tat else {}}


def portfolio_intelligence():
    """Actuarial/data-science portfolio view: GWP concentration by industry,
    scheme-size bands, large-scheme governance exposure, and a simple risk-flag
    heuristic (large schemes that breached SODA / are conditionally approved)."""
    conn = get_db(); c = conn.cursor()
    by_industry = c.execute('''SELECT industry,
        COUNT(*) quotes, COALESCE(SUM(gross_premium),0) gwp,
        COALESCE(AVG(gross_premium/NULLIF(total_lives,0)),0) per_life
        FROM quotes WHERE doc_generated=1 AND industry!='' GROUP BY industry
        ORDER BY gwp DESC''').fetchall()
    total_gwp = sum(r['gwp'] for r in by_industry) or 1
    industry = [{**dict(r), 'share': round(100*r['gwp']/total_gwp, 1)} for r in by_industry]
    bands = c.execute('''SELECT
        SUM(CASE WHEN gross_premium<30000000 THEN 1 ELSE 0 END) b_u30,
        SUM(CASE WHEN gross_premium>=30000000 AND gross_premium<80000000 THEN 1 ELSE 0 END) b_30_80,
        SUM(CASE WHEN gross_premium>=80000000 AND gross_premium<500000000 THEN 1 ELSE 0 END) b_80_500,
        SUM(CASE WHEN gross_premium>=500000000 THEN 1 ELSE 0 END) b_500p
        FROM quotes WHERE doc_generated=1''').fetchone()
    large = c.execute('''SELECT client, industry, gross_premium, total_lives, soda_breach, version
        FROM quotes WHERE doc_generated=1 AND gross_premium>=80000000
        ORDER BY gross_premium DESC LIMIT 15''').fetchall()
    conn.close()
    return {'industry': industry, 'total_gwp': total_gwp,
            'bands': dict(bands) if bands else {}, 'large_schemes': [dict(r) for r in large]}


def reopen_soda(queue_id, user):
    """Admin reversal: reopen an actioned SODA request back to pending."""
    conn = get_db()
    try:
        conn.execute("UPDATE soda_queue SET status='pending', actioned_at=NULL, actioned_by=NULL WHERE id=?", (queue_id,))
        conn.execute('INSERT INTO audit_log (id,entity_type,entity_id,action,actor_email,actor_name,actor_role,detail) VALUES (?,?,?,?,?,?,?,?)',
                     (uuid.uuid4().hex,'soda',queue_id,'reopen',user.get('email'),user.get('name'),user.get('role'),''))
        conn.commit()
    finally:
        conn.close()

def list_recent_quotes(limit=50):
    """Most recent quotes for the revise/browse screen."""
    conn = get_db()
    rows = conn.execute(
        'SELECT id,version,parent_id,client,broker,industry,gross_premium,total_lives,'
        'status,created_at,user_name,doc_generated FROM quotes '
        'ORDER BY created_at DESC LIMIT ?', (limit,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_quote_for_edit(quote_id):
    """Full stored payload for a quote so the form can be repopulated."""
    conn = get_db()
    row = conn.execute(
        'SELECT id,version,parent_id,client,broker,industry,gross_premium,total_lives,'
        'status,created_at,user_name,payload_json FROM quotes WHERE id=?', (quote_id,)).fetchone()
    conn.close()
    if not row:
        return None
    d = dict(row)
    try:
        d['payload'] = json.loads(d.get('payload_json') or '{}')
    except Exception:
        d['payload'] = {}
    return d

def quote_family(quote_id):
    """All versions of the quote this id belongs to, oldest first."""
    conn = get_db()
    row = conn.execute('SELECT id,parent_id FROM quotes WHERE id=?', (quote_id,)).fetchone()
    if not row:
        conn.close(); return []
    root = row['parent_id'] or row['id']
    rows = conn.execute(
        'SELECT id,version,parent_id,client,broker,gross_premium,status,created_at,user_name '
        'FROM quotes WHERE id=? OR parent_id=? ORDER BY version ASC, created_at ASC',
        (root, root)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def quote_delete_preview(quote_ids):
    """What would be removed if these quotes were purged. Read-only."""
    if not quote_ids:
        return []
    conn = get_db()
    marks = ','.join('?' * len(quote_ids))
    rows = conn.execute(
        f'SELECT id,version,parent_id,client,broker,gross_premium,total_lives,status,'
        f'created_at,user_name FROM quotes WHERE id IN ({marks})', tuple(quote_ids)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d['related'] = {}
        for tbl in ('quote_categories', 'soda_queue', 'actuarial_cases', 'case_documents'):
            try:
                n = conn.execute(f'SELECT COUNT(*) c FROM {tbl} WHERE quote_id=?', (r['id'],)).fetchone()['c']
            except Exception:
                n = 0
            if n:
                d['related'][tbl] = n
        out.append(d)
    conn.close()
    return out


def purge_quotes(quote_ids, actor_user=None, reason=''):
    """Permanently remove specific quotations and every row that references them.

    Intended for clearing test quotations created while validating a release on
    the live server. It NEVER touches users, providers, platform settings or any
    quote not explicitly listed.

    Returns a dict of what was deleted. The full detail is written to the audit
    log first, so there is a record even though the rows themselves are gone.
    """
    actor_user = actor_user or {}
    quote_ids = [q for q in (quote_ids or []) if q]
    if not quote_ids:
        raise ValueError('Select at least one quotation to delete')
    if not (reason or '').strip():
        raise ValueError('A reason is required and is kept in the audit trail')

    preview = quote_delete_preview(quote_ids)
    if not preview:
        raise ValueError('None of the selected quotations were found')

    # Record BEFORE deleting, so the audit survives the rows.
    try:
        from maarifa.workflow import audit
        for p in preview:
            audit('quote', p['id'], 'PURGE_QUOTE', actor_user,
                  f"{p.get('client','?')} v{p.get('version',1)} "
                  f"premium={p.get('gross_premium') or 0:.0f} | reason: {reason.strip()}")
    except Exception:
        log_error('[PURGE] audit write failed; continuing with deletion record')

    conn = get_db()
    deleted = {}
    try:
        marks = ','.join('?' * len(quote_ids))
        args = tuple(quote_ids)
        for tbl in ('case_documents', 'actuarial_cases', 'soda_queue', 'quote_categories'):
            try:
                cur = conn.execute(f'DELETE FROM {tbl} WHERE quote_id IN ({marks})', args)
                if cur.rowcount:
                    deleted[tbl] = cur.rowcount
            except Exception as e:
                log_error(f'[PURGE] {tbl}: {e}')
        cur = conn.execute(f'DELETE FROM quotes WHERE id IN ({marks})', args)
        deleted['quotes'] = cur.rowcount
        conn.commit()
    except Exception as e:
        conn.rollback()
        conn.close()
        raise RuntimeError(f'Purge failed and was rolled back: {e}')
    finally:
        try: conn.close()
        except Exception: pass

    return {'deleted': deleted, 'quotes': [p['id'] for p in preview]}
