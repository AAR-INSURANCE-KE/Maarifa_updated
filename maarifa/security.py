"""mAARifa — AAR Insurance Kenya | Health Intelligence Platform.
Module: security  (auto-split from monolithic app.py; bodies unchanged).
"""

import os, json, math, uuid, zipfile, html, smtplib, ssl, sqlite3, hashlib, datetime, random
import secrets, time, csv, io
from datetime import date, timedelta, datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from email.message import EmailMessage
import threading
import logging, logging.handlers

from maarifa.logging_setup import log_warn

_rl_lock    = threading.Lock()

_rl_store   = {}   # ip -> {'count': n, 'window_start': t, 'locked_until': t}

RL_MAX      = 5    # max attempts

RL_WINDOW   = 900  # 15 minutes

RL_LOCKOUT  = 900  # 15 minutes lockout

def rl_check(ip: str) -> tuple:
    """Returns (allowed: bool, seconds_remaining: int)."""
    now = time.time()
    with _rl_lock:
        rec = _rl_store.get(ip, {})
        locked = rec.get('locked_until', 0)
        if locked and now < locked:
            return False, int(locked - now)
        ws = rec.get('window_start', now)
        cnt = rec.get('count', 0)
        if now - ws > RL_WINDOW:
            _rl_store[ip] = {'count': 0, 'window_start': now, 'locked_until': 0}
            return True, 0
        return True, 0

def rl_record_fail(ip: str):
    """Record a failed login attempt. Locks out after RL_MAX failures."""
    now = time.time()
    with _rl_lock:
        rec = _rl_store.get(ip, {'count': 0, 'window_start': now, 'locked_until': 0})
        if now - rec['window_start'] > RL_WINDOW:
            rec = {'count': 0, 'window_start': now, 'locked_until': 0}
        rec['count'] += 1
        if rec['count'] >= RL_MAX:
            rec['locked_until'] = now + RL_LOCKOUT
            log_warn(f'[SECURITY] Login lockout: {ip} after {rec["count"]} attempts')
        _rl_store[ip] = rec

def rl_clear(ip: str):
    """Clear rate limit on successful login."""
    with _rl_lock:
        _rl_store.pop(ip, None)

SECURITY_HEADERS = {
    'X-Content-Type-Options':  'nosniff',
    'X-Frame-Options':         'DENY',
    'X-XSS-Protection':        '1; mode=block',
    'Referrer-Policy':         'strict-origin-when-cross-origin',
    'Permissions-Policy':      'geolocation=(), camera=(), microphone=()',
    'Strict-Transport-Security': 'max-age=31536000; includeSubDomains',
    'Content-Security-Policy': (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' https://cdnjs.cloudflare.com; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "img-src 'self' data:; "
        "connect-src 'self'"
    ),
}

ALLOWED_UPLOAD_EXTENSIONS = {
    '.pdf','.doc','.docx','.xls','.xlsx','.ppt','.pptx',
    '.png','.jpg','.jpeg','.gif','.webp',
    '.csv','.txt','.eml','.msg',
}

MAX_UPLOAD_BYTES = 25 * 1024 * 1024  # 25MB per file

def sanitise_filename(name: str) -> str:
    """Remove path traversal and dangerous characters from uploaded filenames."""
    import re
    # Strip any path component — only keep the filename itself
    name = name.replace('\\', '/').split('/')[-1]
    # Remove non-printable characters
    name = ''.join(c for c in name if c.isprintable() and ord(c) > 0)
    # Only allow safe characters: word chars, spaces, dots, hyphens
    name = re.sub(r'[^\w\s.\-]', '_', name)
    # No leading/trailing dots or spaces
    name = name.strip('. ')
    return name[:200] if name else 'upload'

def validate_upload(filename: str, data: bytes) -> tuple:
    """Returns (ok: bool, error: str)."""
    import os as _os
    ext = _os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED_UPLOAD_EXTENSIONS:
        return False, f'File type {ext} is not permitted. Allowed: {" ".join(sorted(ALLOWED_UPLOAD_EXTENSIONS))}'
    if len(data) > MAX_UPLOAD_BYTES:
        return False, f'File exceeds 25MB limit ({len(data)//1024//1024}MB)'
    return True, ''
