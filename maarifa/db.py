"""mAARifa — AAR Insurance Kenya | Health Intelligence Platform.
Module: db  (auto-split from monolithic app.py; bodies unchanged).
"""

import os, json, math, uuid, zipfile, html, smtplib, ssl, sqlite3, hashlib, datetime, random
import secrets, time, csv, io
from datetime import date, timedelta, datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from email.message import EmailMessage
import threading
import logging, logging.handlers

from maarifa.config import DB

def get_db(timeout=30, retries=5):
    """
    Production SQLite connection with WAL mode for concurrent read/write,
    busy timeout, retry logic, and foreign key enforcement.
    """
    import time
    for attempt in range(retries):
        try:
            conn = sqlite3.connect(DB, timeout=timeout, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            # WAL mode: readers don't block writers, writers don't block readers
            conn.execute("PRAGMA journal_mode=WAL")
            # NORMAL sync: safe and fast (WAL makes this safe)
            conn.execute("PRAGMA synchronous=NORMAL")
            # Keep WAL file small
            conn.execute("PRAGMA wal_autocheckpoint=1000")
            # Cache size: 8MB — reduces disk I/O under load
            conn.execute("PRAGMA cache_size=-8000")
            # Enforce foreign keys
            conn.execute("PRAGMA foreign_keys=ON")
            return conn
        except sqlite3.OperationalError as e:
            if attempt < retries - 1 and 'locked' in str(e).lower():
                time.sleep(0.1 * (attempt + 1))
                continue
            raise

def db_write(fn):
    """
    Decorator for functions that write to the DB.
    Wraps in explicit transaction with rollback on failure.
    """
    import functools
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        conn = get_db()
        try:
            result = fn(*args, conn=conn, **kwargs)
            conn.commit()
            return result
        except Exception as e:
            conn.rollback()
            print(f"[DB ERROR] {fn.__name__}: {e}")
            raise
        finally:
            conn.close()
    return wrapper

def init_db():
    conn = get_db(); c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'sales',
        active INTEGER NOT NULL DEFAULT 1, must_change INTEGER NOT NULL DEFAULT 1,
        last_login TEXT, created_at TEXT DEFAULT (datetime('now'))
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS quotes (
        id TEXT PRIMARY KEY, version INTEGER DEFAULT 1, parent_id TEXT,
        user_id INTEGER, user_name TEXT, user_email TEXT, user_role TEXT,
        client TEXT, broker TEXT, industry TEXT, loading_pct REAL,
        total_families INTEGER, total_lives INTEGER,
        net_premium REAL, levy REAL, phcf REAL, stamp REAL, gross_premium REAL,
        per_member REAL, soda_breach INTEGER DEFAULT 0, doc_generated INTEGER DEFAULT 0,
        status TEXT DEFAULT 'active', outcome TEXT, winning_premium REAL,
        winning_insurer TEXT, lost_reason TEXT, tender_notes TEXT, tender_file TEXT,
        categories_json TEXT, payload_json TEXT,
        created_at TEXT DEFAULT (datetime('now')), updated_at TEXT DEFAULT (datetime('now'))
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS quote_categories (
        id INTEGER PRIMARY KEY AUTOINCREMENT, quote_id TEXT,
        category_name TEXT, product_type TEXT, ip_limit REAL, op_limit REAL,
        den_limit REAL, opt_limit REAL, mat_limit REAL, panel TEXT,
        families INTEGER, lives INTEGER,
        ip_premium REAL, op_premium REAL, den_premium REAL, opt_premium REAL, mat_premium REAL
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS soda_queue (
        id TEXT PRIMARY KEY, quote_id TEXT, user_id INTEGER, user_email TEXT,
        user_name TEXT, client TEXT, broker TEXT,
        gross_premium REAL, request_type TEXT DEFAULT 'SODA Approval',
        is_revision INTEGER DEFAULT 0, parent_quote_id TEXT,
        status TEXT DEFAULT 'pending',
        submitted_at TEXT DEFAULT (datetime('now')),
        actioned_at TEXT, actioned_by TEXT, notes TEXT,
        pricing_notes TEXT, rejection_reason TEXT, tat_hours REAL, payload_hash TEXT
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS soda_intel_files (
        id TEXT PRIMARY KEY, soda_queue_id TEXT, uploaded_by TEXT,
        filename TEXT, filepath TEXT, file_type TEXT, file_size INTEGER,
        description TEXT, created_at TEXT DEFAULT (datetime('now'))
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS actuarial_cases (
        id TEXT PRIMARY KEY, quote_id TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'awaiting_pricing_report',
        created_by TEXT, created_at TEXT DEFAULT (datetime('now')),
        updated_at TEXT DEFAULT (datetime('now')),
        mark_comments TEXT, final_sent_at TEXT,
        cfo_recommendation TEXT, ceo_recommendation TEXT,
        cfo_actioned_at TEXT, ceo_actioned_at TEXT
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS case_documents (
        id TEXT PRIMARY KEY, case_id TEXT, quote_id TEXT,
        uploaded_by TEXT, uploader_name TEXT, uploader_role TEXT,
        doc_type TEXT, filename TEXT, filepath TEXT, visible_to TEXT DEFAULT 'all',
        created_at TEXT DEFAULT (datetime('now'))
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS case_comments (
        id TEXT PRIMARY KEY, case_id TEXT,
        user_email TEXT, user_name TEXT, user_role TEXT,
        comment TEXT, mentions TEXT, created_at TEXT DEFAULT (datetime('now'))
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS draft_quotes (
        id TEXT PRIMARY KEY, user_email TEXT NOT NULL UNIQUE,
        payload_json TEXT NOT NULL, updated_at TEXT DEFAULT (datetime('now'))
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS tender_results (
        id TEXT PRIMARY KEY, submission_date TEXT,
        scheme TEXT NOT NULL, sector TEXT, industry TEXT,
        winner TEXT, winning_premium REAL, aar_premium REAL,
        aar_participated INTEGER DEFAULT 0, aar_rank INTEGER, field_size INTEGER,
        gap_to_winner REAL, gap_pct REAL, outcome TEXT, notes TEXT, ai_insights TEXT,
        added_by TEXT, source TEXT DEFAULT 'manual',
        created_at TEXT DEFAULT (datetime('now')), updated_at TEXT DEFAULT (datetime('now'))
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS tender_bids (
        id TEXT PRIMARY KEY, tender_id TEXT,
        insurer TEXT, premium REAL, rank INTEGER, is_aar INTEGER DEFAULT 0
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS providers (
        id TEXT PRIMARY KEY, panel TEXT NOT NULL,
        county TEXT, provider_type TEXT, speciality TEXT,
        name TEXT NOT NULL, contacts TEXT, location TEXT,
        active INTEGER DEFAULT 1, added_by TEXT,
        created_at TEXT DEFAULT (datetime('now')),
        updated_at TEXT DEFAULT (datetime('now'))
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS ai_interactions (
        id TEXT PRIMARY KEY, user_email TEXT, user_name TEXT,
        context TEXT, prompt TEXT, response TEXT, tokens_used INTEGER,
        created_at TEXT DEFAULT (datetime('now'))
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS platform_settings (
        key TEXT PRIMARY KEY, value TEXT, updated_by TEXT,
        updated_at TEXT DEFAULT (datetime('now'))
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS login_attempts (
        id TEXT PRIMARY KEY,
        email TEXT, ip TEXT, success INTEGER DEFAULT 0,
        user_agent TEXT,
        attempted_at TEXT DEFAULT (datetime('now'))
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS user_mfa (
        user_id INTEGER PRIMARY KEY,
        totp_secret TEXT,
        enabled INTEGER DEFAULT 0,
        enrolled_at TEXT DEFAULT (datetime('now'))
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS rate_adjustments (
        id TEXT PRIMARY KEY,
        industry TEXT,
        benefit TEXT,
        adjustment_pct REAL DEFAULT 0,
        note TEXT,
        updated_by TEXT,
        updated_at TEXT DEFAULT (datetime('now'))
    )''')
    # Migration: add payload_hash column to soda_queue for idempotent SODA matching
    try: c.execute('ALTER TABLE soda_queue ADD COLUMN payload_hash TEXT')
    except Exception: pass

    # ── Governance audit trail (reversals, recalls, approvals, releases) ──
    c.execute('''CREATE TABLE IF NOT EXISTS audit_log (
        id TEXT PRIMARY KEY, entity_type TEXT, entity_id TEXT,
        action TEXT, actor_email TEXT, actor_name TEXT, actor_role TEXT,
        detail TEXT, created_at TEXT DEFAULT (datetime('now'))
    )''')
    # Migration: conditional approval + release tracking on key-scheme cases
    for col, decl in [
        ('cfo_decision','TEXT'), ('ceo_decision','TEXT'),
        ('cfo_conditions','TEXT'), ('ceo_conditions','TEXT'),
        ('final_premium','REAL'), ('released_at','TEXT'), ('released_by','TEXT'),
    ]:
        try: c.execute(f'ALTER TABLE actuarial_cases ADD COLUMN {col} {decl}')
        except Exception: pass

    conn.commit(); conn.close()
    try:
        from maarifa.master_data import init_master_data
        init_master_data()
    except Exception:
        pass
