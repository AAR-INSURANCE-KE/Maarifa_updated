"""mAARifa — AAR Insurance Kenya | Health Intelligence Platform.
Module: seed  (auto-split from monolithic app.py; bodies unchanged).
"""

import os, json, math, uuid, zipfile, html, smtplib, ssl, sqlite3, hashlib, datetime, random
import secrets, time, csv, io
from datetime import date, timedelta, datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from email.message import EmailMessage
import threading
import logging, logging.handlers

from maarifa.config import DATA
from maarifa.db import get_db
from maarifa.logging_setup import log_error, log_info

def seed_synthetic_data():
    conn = get_db()
    if conn.execute('SELECT COUNT(*) FROM quotes').fetchone()[0] > 5:
        conn.close(); return
    conn.close()
    spath = os.path.join(DATA, 'synthetic_quotes.json')
    if not os.path.exists(spath): return
    try:
        with open(spath) as f: data = json.load(f)
        quotes = data.get('quotes', [])
        soda_q = data.get('soda_q', [])
        conn = get_db()
        users = {r['email']: r['id'] for r in conn.execute('SELECT id,email FROM users').fetchall()}
        for q in quotes:
            qid = uuid.uuid4().hex
            gross = q['gross']
            conn.execute("""INSERT OR IGNORE INTO quotes
                (id,user_id,user_email,user_role,client,broker,industry,loading_pct,
                 total_families,total_lives,net_premium,levy,phcf,stamp,gross_premium,per_member,
                 soda_breach,doc_generated,status,outcome,winning_insurer,created_at,updated_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (qid, users.get(q['user']), q['user'], q['role'],
                 q['client'], q['broker'], q['industry'], 100,
                 q['families'], q['lives'],
                 round(gross/1.005, 0), round(gross*0.0025, 0),
                 round(gross*0.0025, 0), 40, gross,
                 round(gross/max(q['lives'],1), 0),
                 1 if q['soda_breach'] else 0,
                 1 if q['doc_generated'] else 0,
                 'active', q.get('outcome'), q.get('winning_insurer'),
                 q['date'], q['date']))
        for sq in soda_q[:30]:
            conn.execute("""INSERT OR IGNORE INTO soda_queue
                (id,quote_id,user_email,user_name,client,broker,gross_premium,
                 request_type,status,submitted_at,actioned_at,actioned_by,tat_hours)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (uuid.uuid4().hex, uuid.uuid4().hex, sq['user'],
                 sq['user'].split('@')[0].title(),
                 sq['client'], sq['broker'], sq['gross'], 'SODA Approval',
                 sq['status'], sq['date'],
                 sq['date'] if sq['status'] != 'pending' else None,
                 'mbomet@aar.co.ke' if sq['status'] != 'pending' else None,
                 random.uniform(2, 48) if sq['status'] != 'pending' else None))
        conn.commit(); conn.close()
        print(f'Seeded {len(quotes)} synthetic quotes')
    except Exception as e:
        print(f'Synthetic data error: {e}')

def seed_actuarial_samples():
    conn = get_db()
    if conn.execute('SELECT COUNT(*) FROM actuarial_cases').fetchone()[0] > 0:
        conn.close(); return
    sample_quotes = []
    for client, gross in [
        ('Kenya Power Staff Medical Scheme', 142500000),
        ('National Hospital Insurance Fund', 98700000),
        ('Kenya Ports Authority Group Medical', 167300000),
    ]:
        qid = uuid.uuid4().hex
        conn.execute("""INSERT OR IGNORE INTO quotes
            (id,user_email,user_role,client,broker,industry,loading_pct,
             total_families,total_lives,net_premium,levy,phcf,stamp,gross_premium,per_member,
             soda_breach,doc_generated,status,created_at,updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (qid,'mbomet@aar.co.ke','pricing',client,
             'Minet Insurance Brokers','Government',105,
             2500, 7200, round(gross/1.005,0), round(gross*0.0025,0),
             round(gross*0.0025,0), 40, gross, round(gross/7200,0),
             1,1,'active','2026-04-15','2026-04-15'))
        sample_quotes.append({'id':qid,'client':client,'gross_premium':gross})
    statuses = ['forwarded_to_exec', 'actuarial_complete', 'awaiting_actuarial_report']
    for i, q in enumerate(sample_quotes[:3]):
        case_id = uuid.uuid4().hex
        status  = statuses[i]
        conn.execute("""INSERT OR IGNORE INTO actuarial_cases
            (id,quote_id,status,created_by,mark_comments,cfo_recommendation,ceo_recommendation,
             cfo_actioned_at,ceo_actioned_at)
            VALUES (?,?,?,?,?,?,?,?,?)""",
            (case_id, q['id'], status, 'mbomet@aar.co.ke',
             'Reviewed both reports. Pricing is adequate. Recommend proceeding with 15% loading above technical rate.' if status == 'forwarded_to_exec' else None,
             'Proceed — approve as quoted' if status == 'forwarded_to_exec' else None,
             'Proceed with conditions' if status == 'forwarded_to_exec' else None,
             '2026-04-20' if status == 'forwarded_to_exec' else None,
             '2026-04-21' if status == 'forwarded_to_exec' else None))
        for email, name, role, comment in [
            ('mbomet@aar.co.ke','Mark Bomet','pricing',f'Uploaded pricing adequacy report for {q["client"]}. @Alvine.Korir please review the age distribution — there is significant concentration in the 45-55 band.'),
            ('akorir@aar.co.ke','Alvine Korir','actuarial','Noted Mark. Age distribution is indeed skewed. Our independent recommendation aligns with 12-15% loading. Report uploaded.'),
            ('hkiprop@aar.co.ke','Hosea Kiprop','cfo','Reviewed both reports. The gap is within acceptable range. My recommendation: proceed subject to quarterly claims monitoring.'),
        ]:
            conn.execute('INSERT INTO case_comments (id,case_id,user_email,user_name,user_role,comment) VALUES (?,?,?,?,?,?)',
                (uuid.uuid4().hex, case_id, email, name, role, comment))
    conn.commit(); conn.close()
    print('Seeded sample actuarial cases')

def purge_placeholder_data():
    """
    Go-live cleanup. Removes all placeholder/demo data injected by
    seed_synthetic_data() and seed_actuarial_samples().
    Keeps: users, providers, tender_intelligence, platform_settings,
           rate_adjustments, any real quotes/cases created after go-live.
    Idempotent — safe to run repeatedly.
    """
    conn = get_db()
    try:
        # Remove synthetic quotes (seeded from synthetic_quotes.json)
        # They were inserted with status='active' and created_at='2026-04-15'
        # which is a known placeholder date. Remove all quotes created before
        # the go-live date to clear the demo slate.
        go_live = '2026-06-01'
        deleted_quotes = conn.execute(
            "DELETE FROM quotes WHERE created_at < ?", (go_live,)
        ).rowcount
        # Remove soda_queue entries for deleted quotes
        conn.execute(
            "DELETE FROM soda_queue WHERE submitted_at < ?", (go_live,)
        )
        # Remove actuarial cases for the sample clients
        deleted_cases = conn.execute(
            "DELETE FROM actuarial_cases WHERE created_at < ?", (go_live,)
        ).rowcount
        # Remove case comments for deleted cases
        conn.execute(
            "DELETE FROM case_comments WHERE created_at < ?", (go_live,)
        )
        conn.commit()
        if deleted_quotes > 0 or deleted_cases > 0:
            log_info(f'[GO-LIVE] Purged {deleted_quotes} placeholder quotes, '
                     f'{deleted_cases} placeholder cases (pre {go_live})')
    except Exception as e:
        log_error(f'[GO-LIVE] Purge error: {e}')
    finally:
        conn.close()


def reset_transactional_data():
    """Go-live reset: clear ALL transactional/test data so TATs and metrics start
    clean. Keeps reference data: users, providers, tender_intelligence,
    platform_settings, rate_adjustments, user_mfa. Returns rows cleared per table."""
    conn = get_db()
    cleared = {}
    try:
        for tbl in ['quotes','quote_categories','soda_queue','soda_intel_files',
                    'actuarial_cases','case_documents','case_comments','draft_quotes',
                    'audit_log','ai_interactions','login_attempts']:
            try:
                cleared[tbl] = conn.execute(f'DELETE FROM {tbl}').rowcount
            except Exception:
                cleared[tbl] = 0
        conn.commit()
    finally:
        conn.close()
    return cleared
