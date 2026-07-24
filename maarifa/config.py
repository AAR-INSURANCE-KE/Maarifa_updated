"""mAARifa — AAR Insurance Kenya | Health Intelligence Platform.
Module: config  (auto-split from monolithic app.py; bodies unchanged).
"""
import os, json, math, uuid, zipfile, html, smtplib, ssl, sqlite3, hashlib, datetime, random
import secrets, time, csv, io
from datetime import date, timedelta, datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from email.message import EmailMessage
import threading
import logging, logging.handlers
from maarifa.logging_setup import _init_logger

BASE   = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA   = os.path.join(BASE, 'data')
OUT    = os.path.join(BASE, 'output')
ASSETS = os.path.join(BASE, 'assets')
CONFIG = os.path.join(BASE, 'config', 'settings.json')
DB     = os.path.join(BASE, 'db', 'bqe.sqlite')
os.makedirs(OUT,                        exist_ok=True)
os.makedirs(os.path.join(BASE, 'db'),   exist_ok=True)
os.makedirs(os.path.join(BASE, 'logs'), exist_ok=True)
_init_logger(os.path.join(BASE, 'logs'))

# ── rates ───────────────────────────────────────────────────────────────────
with open(os.path.join(DATA, 'rates.json'), 'r', encoding='utf-8') as f:
    _raw = json.load(f)
RATES = {benefit: {int(k): v for k, v in table.items()} for benefit, table in _raw.items()}

# ── settings ────────────────────────────────────────────────────────────────
try:
    SETTINGS = json.load(open(CONFIG, 'r', encoding='utf-8'))
except Exception:
    SETTINGS = {}

SODA_LIMIT          = float(SETTINGS.get('soda_limit', 30_000_000))
PRICING_SODA_LIMIT  = float(SETTINGS.get('pricing_soda_limit', 80_000_000))

APPROVAL_RECIPIENT  = SETTINGS.get('approval_recipient', 'quotations@aar.co.ke')
SUPERADMIN_EMAIL    = os.environ.get('MAARIFA_SUPERADMIN', 'mbomet@aar.co.ke')
APP_VERSION         = 'v17'

# Environment variable overrides for secrets — set on server, never hardcode
_ENV_SMTP_HOST      = os.environ.get('MAARIFA_SMTP_HOST', '')
_ENV_SMTP_PORT      = os.environ.get('MAARIFA_SMTP_PORT', '587')
_ENV_SMTP_USER      = os.environ.get('MAARIFA_SMTP_USER', '')
_ENV_SMTP_PASS      = os.environ.get('MAARIFA_SMTP_PASS', '')
_ENV_SMTP_SENDER    = os.environ.get('MAARIFA_SMTP_SENDER', '')
_ENV_AI_KEY         = os.environ.get('MAARIFA_AI_KEY', '')

# Load micro health rates
def _load_json(filename, default=None):
    path = os.path.join(DATA, filename)
    if os.path.exists(path):
        with open(path) as f: return json.load(f)
    return default or {}

MICRO_RATES    = _load_json('micro_rates.json')
MICRO_SUBLIMS  = _load_json('micro_sublimits.json')

INDUSTRY_FACTORS   = SETTINGS.get('industry_factors', {
    'Private': 1.00, 'Public Sector / Government': 1.15,
    'County Government': 1.15, 'Education': 1.10,
    'NGO / Development': 1.05, 'Financial Services': 1.00,
    'Manufacturing': 1.10, 'Transport / Logistics': 1.12, 'Other': 1.10
})
