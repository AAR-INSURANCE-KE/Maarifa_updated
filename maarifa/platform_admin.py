"""mAARifa — AAR Insurance Kenya | Health Intelligence Platform.
Module: platform_admin  (auto-split from monolithic app.py; bodies unchanged).
"""

import os, json, math, uuid, zipfile, html, smtplib, ssl, sqlite3, hashlib, datetime, random
import secrets, time, csv, io
from datetime import date, timedelta, datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from email.message import EmailMessage
import threading
import logging, logging.handlers

from maarifa.config import PRICING_SODA_LIMIT, SODA_LIMIT, SUPERADMIN_EMAIL
from maarifa.db import get_db

def get_soda_limit():
    """Read SODA limit dynamically from DB — admin can change without restart."""
    try: return float(get_platform_setting('soda_limit', str(SODA_LIMIT)))
    except: return SODA_LIMIT

def get_pricing_soda_limit():
    """Read pricing SODA limit dynamically from DB."""
    try: return float(get_platform_setting('pricing_soda_limit', str(PRICING_SODA_LIMIT)))
    except: return PRICING_SODA_LIMIT

def get_sales_loading_range():
    """Read sales loading min/max from DB."""
    try:
        lo = float(get_platform_setting('sales_loading_min', '95'))
        hi = float(get_platform_setting('sales_loading_max', '105'))
        return lo, hi
    except: return 95.0, 105.0

def is_superadmin(user):
    return user and user.get('email','').lower() == SUPERADMIN_EMAIL.lower()

def get_platform_setting(key, default=None):
    conn = get_db()
    row  = conn.execute('SELECT value FROM platform_settings WHERE key=?',(key,)).fetchone()
    conn.close()
    return row['value'] if row else default

def set_platform_setting(key, value, updated_by='system'):
    conn = get_db()
    conn.execute("INSERT OR REPLACE INTO platform_settings (key,value,updated_by,updated_at) VALUES (?,?,?,datetime('now'))",
                 (key, str(value), updated_by))
    conn.commit(); conn.close()

def platform_is_active():
    return get_platform_setting('platform_active','true').lower() == 'true'

def get_all_users_admin():
    conn = get_db()
    rows = conn.execute('SELECT id,name,email,role,active,must_change,last_login,created_at FROM users ORDER BY role,name').fetchall()
    conn.close()
    return [dict(r) for r in rows]

def admin_update_user(uid, name=None, role=None, active=None, reset_pw=False):
    conn = get_db()
    if name:   conn.execute('UPDATE users SET name=? WHERE id=?',(name,uid))
    if role:   conn.execute('UPDATE users SET role=? WHERE id=?',(role,uid))
    if active is not None: conn.execute('UPDATE users SET active=? WHERE id=?',(1 if active else 0,uid))
    if reset_pw:
        from maarifa.auth import hash_password   # lazy: avoids circular import
        pw = hash_password('Welcome2024!')
        conn.execute('UPDATE users SET password_hash=?,must_change=1 WHERE id=?',(pw,uid))
    conn.commit(); conn.close()

def admin_add_user(name, email, role):
    """Create a user. Raises ValueError with a usable message on bad input or
    duplicate email, instead of silently doing nothing (INSERT OR IGNORE)."""
    name  = (name or '').strip()
    email = (email or '').strip().lower()
    if not name:  raise ValueError('Name is required')
    if not email or '@' not in email: raise ValueError('A valid email address is required')
    from maarifa.auth import hash_password   # lazy: avoids circular import
    conn = get_db()
    try:
        existing = conn.execute('SELECT id FROM users WHERE LOWER(email)=?', (email,)).fetchone()
        if existing:
            raise ValueError(f'A user with the email {email} already exists')
        conn.execute('INSERT INTO users (name,email,password_hash,role,active,must_change) '
                     'VALUES (?,?,?,?,1,1)',
                     (name, email, hash_password('Welcome2024!'), role or 'sales'))
        conn.commit()
    finally:
        conn.close()

def admin_delete_user(uid):
    conn = get_db()
    conn.execute('DELETE FROM users WHERE id=? AND email!=?',(uid, SUPERADMIN_EMAIL))
    conn.commit(); conn.close()
