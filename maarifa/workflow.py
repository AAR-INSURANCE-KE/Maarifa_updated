"""mAARifa — AAR Insurance Kenya | Health Intelligence Platform.
Module: workflow  (auto-split from monolithic app.py; bodies unchanged).
"""

import os, json, math, uuid, zipfile, html, smtplib, ssl, sqlite3, hashlib, datetime, random
import secrets, time, csv, io
from datetime import date, timedelta, datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from email.message import EmailMessage
import threading
import logging, logging.handlers

from maarifa.constants import ROLE_ACTUARIAL, ROLE_CEO, ROLE_CFO, ROLE_SALES_LDR, ROLE_VIEWER
from maarifa.db import get_db

def create_actuarial_case(quote_id, created_by):
    case_id = uuid.uuid4().hex
    conn = get_db()
    conn.execute('INSERT OR IGNORE INTO actuarial_cases (id,quote_id,status,created_by) VALUES (?,?,?,?)',
                 (case_id, quote_id, 'awaiting_pricing_report', created_by))
    conn.commit(); conn.close()
    return case_id

def get_case(case_id):
    conn = get_db()
    row  = conn.execute('SELECT * FROM actuarial_cases WHERE id=?',(case_id,)).fetchone()
    conn.close()
    return dict(row) if row else None

def get_case_by_quote(quote_id):
    conn = get_db()
    row  = conn.execute('SELECT * FROM actuarial_cases WHERE quote_id=?',(quote_id,)).fetchone()
    conn.close()
    return dict(row) if row else None

def update_case_status(case_id, status, **kwargs):
    conn = get_db()
    sets = ['status=?',"updated_at=datetime('now')"]; vals = [status]
    for k,v in kwargs.items(): sets.append(f'{k}=?'); vals.append(v)
    vals.append(case_id)
    conn.execute(f'UPDATE actuarial_cases SET {",".join(sets)} WHERE id=?', vals)
    conn.commit(); conn.close()

def get_all_cases(role, user_email):
    conn = get_db()
    if role == ROLE_ACTUARIAL:
        rows = conn.execute("""SELECT ac.*,q.client,q.broker,q.gross_premium,q.total_lives
            FROM actuarial_cases ac JOIN quotes q ON q.id=ac.quote_id
            WHERE ac.status IN ('awaiting_actuarial_report','actuarial_complete','mark_review','forwarded_to_exec','exec_approved','exec_approved_conditional','exec_declined','released')
            ORDER BY ac.updated_at DESC""").fetchall()
    elif role in (ROLE_CFO, ROLE_CEO, ROLE_VIEWER):
        rows = conn.execute("""SELECT ac.*,q.client,q.broker,q.gross_premium,q.total_lives
            FROM actuarial_cases ac JOIN quotes q ON q.id=ac.quote_id
            WHERE ac.status IN ('forwarded_to_exec','exec_approved','exec_approved_conditional','exec_declined','released') ORDER BY ac.updated_at DESC""").fetchall()
    else:
        rows = conn.execute("""SELECT ac.*,q.client,q.broker,q.gross_premium,q.total_lives
            FROM actuarial_cases ac JOIN quotes q ON q.id=ac.quote_id
            ORDER BY ac.updated_at DESC""").fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_case_documents(case_id, viewer_role):
    conn = get_db()
    if viewer_role == ROLE_ACTUARIAL:
        rows = conn.execute("SELECT * FROM case_documents WHERE case_id=? AND visible_to IN ('all','actuarial') ORDER BY created_at",(case_id,)).fetchall()
    elif viewer_role in (ROLE_CFO,ROLE_CEO,ROLE_VIEWER,ROLE_SALES_LDR):
        rows = conn.execute("SELECT * FROM case_documents WHERE case_id=? AND visible_to IN ('all','exec') ORDER BY created_at",(case_id,)).fetchall()
    else:
        rows = conn.execute('SELECT * FROM case_documents WHERE case_id=? ORDER BY created_at',(case_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def add_case_document(case_id, quote_id, user, doc_type, filename, filepath, visible_to='all'):
    conn = get_db()
    conn.execute('INSERT INTO case_documents (id,case_id,quote_id,uploaded_by,uploader_name,uploader_role,doc_type,filename,filepath,visible_to) VALUES (?,?,?,?,?,?,?,?,?,?)',
        (uuid.uuid4().hex, case_id, quote_id, user.get('email'), user.get('name'), user.get('role',''), doc_type, filename, filepath, visible_to))
    conn.commit(); conn.close()

def add_case_comment(case_id, user, comment):
    import re
    mentions = ','.join(re.findall(r'@(\S+)', comment))
    conn = get_db()
    conn.execute('INSERT INTO case_comments (id,case_id,user_email,user_name,user_role,comment,mentions) VALUES (?,?,?,?,?,?,?)',
        (uuid.uuid4().hex, case_id, user.get('email'), user.get('name'), user.get('role',''), comment, mentions))
    conn.commit(); conn.close()

def get_case_comments(case_id):
    conn = get_db()
    rows = conn.execute('SELECT * FROM case_comments WHERE case_id=? ORDER BY created_at',(case_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ════════════════════════════════════════════════════════════════════════════
#  Governance: audit trail, conditional executive decisions, release & recall
# ════════════════════════════════════════════════════════════════════════════

def audit(entity_type, entity_id, action, user, detail=''):
    """Append-only governance trail. Every approval/recall/release is recorded."""
    conn = get_db()
    try:
        conn.execute(
            'INSERT INTO audit_log (id,entity_type,entity_id,action,actor_email,actor_name,actor_role,detail) '
            'VALUES (?,?,?,?,?,?,?,?)',
            (uuid.uuid4().hex, entity_type, entity_id, action,
             (user or {}).get('email'), (user or {}).get('name'), (user or {}).get('role'), detail))
        conn.commit()
    finally:
        conn.close()

def get_audit(entity_type, entity_id):
    conn = get_db()
    rows = conn.execute(
        'SELECT * FROM audit_log WHERE entity_type=? AND entity_id=? ORDER BY created_at ASC',
        (entity_type, entity_id)).fetchall()
    conn.close()
    return [dict(r) for r in rows]

# Executive decision values
EXEC_APPROVE      = 'approve'
EXEC_CONDITIONAL  = 'approve_conditional'
EXEC_DECLINE      = 'decline'
EXEC_RETURN       = 'return_for_info'

def record_exec_decision(case_id, user, decision, conditions='', comment=''):
    """A CFO or CEO records a decision on a >80M key scheme.
    Conditional approval captures the condition text (e.g. 'proceed on premium but
    add loss-ratio protection clause'). When the required executive(s) have approved,
    the case routes back to Pricing for finalisation. Return-for-info sends it back
    to the Pricing/Actuarial review stage."""
    is_cfo = user.get('role') == ROLE_CFO
    pfx    = 'cfo' if is_cfo else 'ceo'
    label  = {EXEC_APPROVE:'Approved', EXEC_CONDITIONAL:'Approved with conditions',
              EXEC_DECLINE:'Declined', EXEC_RETURN:'Returned for more information'}.get(decision, decision)
    kwargs = {
        f'{pfx}_decision':       decision,
        f'{pfx}_conditions':     conditions,
        f'{pfx}_recommendation': f'{label}' + (f' — {comment}' if comment else ''),
        f'{pfx}_actioned_at':    str(datetime.now())[:19],
    }
    # Resolve the new case status from both executives' decisions so far
    case = get_case(case_id) or {}
    cfo_dec = decision if is_cfo else case.get('cfo_decision')
    ceo_dec = decision if not is_cfo else case.get('ceo_decision')
    decisions = [d for d in (cfo_dec, ceo_dec) if d]
    if EXEC_RETURN in (cfo_dec, ceo_dec):
        new_status = 'mark_review'           # back to Pricing/Actuarial for more info
    elif EXEC_DECLINE in (cfo_dec, ceo_dec):
        new_status = 'exec_declined'
    elif decisions and all(d in (EXEC_APPROVE, EXEC_CONDITIONAL) for d in decisions):
        new_status = 'exec_approved_conditional' if EXEC_CONDITIONAL in decisions else 'exec_approved'
    else:
        new_status = 'forwarded_to_exec'     # still awaiting the other executive
    update_case_status(case_id, new_status, **kwargs)
    add_case_comment(case_id, user, f'Executive decision: {label}'
                     + (f'\nConditions: {conditions}' if conditions else '')
                     + (f'\n{comment}' if comment else ''))
    audit('case', case_id, f'exec_{decision}', user,
          f'{user.get("role","").upper()}: {label}' + (f' | Conditions: {conditions}' if conditions else ''))
    return new_status

def release_case(case_id, user, final_premium=None):
    """Pricing finalises an exec-approved case and releases it for tender."""
    kwargs = {'released_at': str(datetime.now())[:19], 'released_by': user.get('email')}
    if final_premium not in (None, ''):
        try: kwargs['final_premium'] = float(final_premium)
        except Exception: pass
    update_case_status(case_id, 'released', **kwargs)
    add_case_comment(case_id, user, 'Case finalised and released for tender submission by Pricing.'
                     + (f' Final premium: KES {kwargs.get("final_premium"):,.0f}' if 'final_premium' in kwargs else ''))
    audit('case', case_id, 'released', user, detail=str(kwargs.get('final_premium','')))

def recall_case_decision(case_id, user, reason=''):
    """Reverse/recall a recorded executive decision (e.g. CFO recalls an approval).
    Clears both executive decisions and sends the case back to the executive stage."""
    update_case_status(case_id, 'forwarded_to_exec',
        cfo_decision=None, ceo_decision=None, cfo_conditions=None, ceo_conditions=None,
        cfo_recommendation=None, ceo_recommendation=None,
        cfo_actioned_at=None, ceo_actioned_at=None, released_at=None, released_by=None)
    add_case_comment(case_id, user, f'⤺ Decision recalled by {user.get("name")} ({user.get("role","").upper()}).'
                     + (f' Reason: {reason}' if reason else ''))
    audit('case', case_id, 'recall', user, detail=reason)


def get_recent_audit(limit=100):
    conn = get_db()
    rows = conn.execute('SELECT * FROM audit_log ORDER BY created_at DESC LIMIT ?', (limit,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]
