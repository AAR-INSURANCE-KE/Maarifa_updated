"""mAARifa — AAR Insurance Kenya | Health Intelligence Platform.
Module: auth  (auto-split from monolithic app.py; bodies unchanged).
"""

import os, json, math, uuid, zipfile, html, smtplib, ssl, sqlite3, hashlib, datetime, random
import secrets, time, csv, io
from datetime import date, timedelta, datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from email.message import EmailMessage
import threading
import logging, logging.handlers

try:
    import bcrypt
    BCRYPT_OK = True
except ImportError:
    BCRYPT_OK = False

try:
    import hmac as _hmac, base64 as _b64, struct as _struct, hashlib as _hl
    import qrcode, io as _io
    TOTP_OK = True
except ImportError:
    TOTP_OK = False
from maarifa.config import BASE
from maarifa.constants import SESSIONS, SESSION_TTL
from maarifa.db import get_db
from maarifa.logging_setup import log_error, log_info, log_warn
from maarifa.platform_admin import get_platform_setting

def seed_users():
    conn = get_db(); c = conn.cursor()
    if c.execute('SELECT COUNT(*) FROM users').fetchone()[0] > 0:
        conn.close(); return
    default_pw = 'Welcome2024!'
    try:
        import bcrypt
        pw = bcrypt.hashpw(default_pw.encode(), bcrypt.gensalt()).decode()
    except:
        import hashlib
        pw = hashlib.sha256(default_pw.encode()).hexdigest()
    users = [
        ('Mark Bomet',        'mbomet@aar.co.ke',       'pricing'),
        ('Benjamin Kaloki',   'bkaloki@aar.co.ke',      'pricing'),
        ('Malachi Osoro',     'mosoro@aar.co.ke',       'pricing'),
        ('Micah Koris',       'mkorir@aar.co.ke',       'pricing'),
        ('Shadrack Korir',    'skorir@aar.co.ke',       'pricing'),
        ('Lynn Lokoth',       'lokoth@aar.co.ke',       'pricing'),
        ('Collins Ochieng',   'cochieng@aar.co.ke',     'sales_lead'),
        ('Mitchelle Kiprono', 'mkiprono@aar.co.ke',     'sales'),
        ('Kelvin Munyeki',    'kmunyeki@aar.co.ke',     'sales'),
        ('Kenneth Machira',   'mkenneth@aar.co.ke',     'sales'),
        ('Alvine Korir',      'akorir@aar.co.ke',       'actuarial'),
        ('Jason Wekesa',      'jason.wekesa@aar.co.ke', 'actuarial'),
        ('Hosea Kiprop',      'hkiprop@aar.co.ke',      'cfo'),
        ('Justine Kosgei',    'jkosgei@aar.co.ke',      'ceo'),
        ('James Kamau',       'jkamau@aar.co.ke',       'viewer'),
    ]
    for name, email, role in users:
        c.execute('INSERT OR IGNORE INTO users (name,email,password_hash,role,must_change) VALUES (?,?,?,?,1)',
                  (name, email, pw, role))
    conn.commit(); conn.close()
    print(f'Seeded {len(users)} users. Default: {default_pw}')

def verify_password(plain, hashed):
    if BCRYPT_OK:
        try:
            return bcrypt.checkpw(plain.encode(), hashed.encode())
        except Exception:
            pass
    return hashlib.sha256(plain.encode()).hexdigest() == hashed

def hash_password(plain):
    if BCRYPT_OK:
        return bcrypt.hashpw(plain.encode(), bcrypt.gensalt()).decode()
    return hashlib.sha256(plain.encode()).hexdigest()

def login_user(email, password):
    conn = get_db()
    row  = conn.execute(
        'SELECT * FROM users WHERE LOWER(email)=? AND active=1',
        (email.strip().lower(),)
    ).fetchone()
    conn.close()
    if not row:
        log_warn(f'[AUTH] Login failed — no user: {email}')
        return None, 'Invalid email or password.'
    if not verify_password(password, row['password_hash']):
        log_warn(f'[AUTH] Login failed — bad password: {email}')
        return None, 'Invalid email or password.'
    # Create session with dynamic TTL
    try:
        sess_hours = int(get_platform_setting('session_hours', '8') or '8')
    except: sess_hours = 8
    ttl   = sess_hours * 3600
    token = secrets.token_hex(32)
    SESSIONS[token] = {
        'user_id':     row['id'],
        'name':        row['name'],
        'email':       row['email'],
        'role':        row['role'],
        'must_change': bool(row['must_change']),
        'expires':     time.time() + ttl,
    }
    # Update last_login
    conn = get_db()
    conn.execute("UPDATE users SET last_login=datetime('now') WHERE id=?", (row['id'],))
    conn.commit()
    conn.close()
    log_info(f'[AUTH] Login OK: {email} role={row["role"]}')
    return token, None

def get_session(token):
    if not token:
        return None
    s = SESSIONS.get(token)
    if not s:
        return None
    if time.time() > s['expires']:
        del SESSIONS[token]
        return None
    s['expires'] = time.time() + SESSION_TTL  # rolling
    return s

def logout(token):
    SESSIONS.pop(token, None)

def change_password(user_id, new_password):
    h = hash_password(new_password)
    conn = get_db()
    conn.execute('UPDATE users SET password_hash=?,must_change=0 WHERE id=?', (h, user_id))
    conn.commit()
    conn.close()

def get_token_from_headers(handler):
    cookie = handler.headers.get('Cookie', '')
    for part in cookie.split(';'):
        part = part.strip()
        if part.startswith('bqe_session='):
            return part[len('bqe_session='):]
    return None

def _totp_generate_secret():
    import os, base64
    return base64.b32encode(os.urandom(20)).decode()

def _totp_hotp(secret, counter):
    import hmac, hashlib, struct, base64
    key = base64.b32decode(secret.upper())
    msg = struct.pack('>Q', counter)
    h   = hmac.new(key, msg, hashlib.sha1).digest()
    off = h[-1] & 0x0F
    code = struct.unpack('>I', h[off:off+4])[0] & 0x7FFFFFFF
    return str(code % 1_000_000).zfill(6)

def _totp_current(secret, window=1):
    import time
    t = int(time.time()) // 30
    return [_totp_hotp(secret, t+i) for i in range(-window, window+1)]

def mfa_verify(user_id, code):
    conn = get_db()
    row  = conn.execute('SELECT totp_secret, enabled FROM user_mfa WHERE user_id=?',(user_id,)).fetchone()
    conn.close()
    if not row or not row['enabled'] or not row['totp_secret']:
        return True  # MFA not enrolled — allow through
    valid = _totp_current(row['totp_secret'])
    return str(code).strip() in valid

def mfa_get_setup(user_id, email):
    conn = get_db()
    row  = conn.execute('SELECT totp_secret, enabled FROM user_mfa WHERE user_id=?',(user_id,)).fetchone()
    if row and row['enabled']:
        conn.close()
        return None, True  # already enrolled
    # Generate new secret
    secret = _totp_generate_secret()
    conn.execute(
        'INSERT OR REPLACE INTO user_mfa (user_id, totp_secret, enabled) VALUES (?,?,0)',
        (user_id, secret))
    conn.commit(); conn.close()
    issuer  = 'mAARifa'
    uri     = (f'otpauth://totp/{issuer}:{email}'
               f'?secret={secret}&issuer={issuer}&algorithm=SHA1&digits=6&period=30')
    return uri, False

def mfa_enable(user_id, code):
    conn = get_db()
    row  = conn.execute('SELECT totp_secret FROM user_mfa WHERE user_id=?',(user_id,)).fetchone()
    conn.close()
    if not row: return False
    if str(code).strip() not in _totp_current(row['totp_secret']):
        return False
    conn = get_db()
    conn.execute('UPDATE user_mfa SET enabled=1 WHERE user_id=?',(user_id,))
    conn.commit(); conn.close()
    return True

def mfa_disable(user_id):
    conn = get_db()
    conn.execute('DELETE FROM user_mfa WHERE user_id=?',(user_id,))
    conn.commit(); conn.close()

def mfa_is_required():
    return get_platform_setting('mfa_required','false').lower() == 'true'

def mfa_is_enrolled(user_id):
    conn = get_db()
    row  = conn.execute('SELECT enabled FROM user_mfa WHERE user_id=?',(user_id,)).fetchone()
    conn.close()
    return bool(row and row['enabled'])

def log_login_attempt(email, ip, success, user_agent=''):
    try:
        conn = get_db()
        conn.execute(
            'INSERT INTO login_attempts (id,email,ip,success,user_agent) VALUES (?,?,?,?,?)',
            (uuid.uuid4().hex, email[:254], ip[:45], 1 if success else 0, user_agent[:500]))
        conn.commit(); conn.close()
    except Exception as e:
        log_error(f'[LOG] login_attempt write failed: {e}')

def get_log_tail(n=200):
    import os
    log_path = os.path.join(BASE, 'logs', 'maarifa.log')
    if not os.path.exists(log_path):
        return []
    with open(log_path, 'r', errors='replace') as f:
        lines = f.readlines()
    return [l.rstrip() for l in lines[-n:]]
