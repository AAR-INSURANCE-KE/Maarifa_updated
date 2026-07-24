"""mAARifa — AAR Insurance Kenya | Health Intelligence Platform.
Module: utils  (auto-split from monolithic app.py; bodies unchanged).
"""

import os, json, math, uuid, zipfile, html, smtplib, ssl, sqlite3, hashlib, datetime, random
import secrets, time, csv, io
from datetime import date, timedelta, datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from email.message import EmailMessage
import threading
import logging, logging.handlers


def nint(v, default=0):
    try:
        if v is None or v == '': return default
        return int(float(str(v).replace(',', '')))
    except: return default

def nflt(v, default=100.0):
    try:
        if v is None or v == '': return default
        return float(str(v).replace(',', ''))
    except: return default

def fmt(n):
    try: return f"{int(round(float(n))):,}"
    except: return '0'

def esc(s): return html.escape(str(s), quote=False)

def closest(limit, table):
    keys = list(table.keys())
    if not keys: return 0
    return min(keys, key=lambda x: abs(x - limit))

def tier_weight(t): return int(t.split('+')[1]) + 1

def _pricing_structure(payload):
    """The structure that defines a quote's identity. Multi-option payloads carry
    'options'; legacy single-option payloads carry 'categories'. Hashing only
    'categories' would collide across different multi-option quotes."""
    if payload.get('options'):
        return payload.get('options')
    return payload.get('categories', [])

def stable_quote_id(payload):
    """Deterministic quote ID from stable payload fields.
    Same client+broker+industry+loading+structure = same ID.
    Prevents duplicate saves on every price refresh.
    """
    key = {
        'client':    (payload.get('client') or '').strip().lower(),
        'broker':    (payload.get('broker') or '').strip().lower(),
        'industry':  payload.get('industry',''),
        'loading':   payload.get('loading_pct'),
        'structure': _pricing_structure(payload),
    }
    raw = json.dumps(key, sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()[:32]

def compute_payload_hash(payload):
    """Short hash for SODA idempotency matching."""
    key = {
        'client':    (payload.get('client') or '').strip().lower(),
        'broker':    (payload.get('broker') or '').strip().lower(),
        'industry':  payload.get('industry',''),
        'loading':   payload.get('loading_pct'),
        'structure': _pricing_structure(payload),
    }
    raw = json.dumps(key, sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]
