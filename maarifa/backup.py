"""mAARifa — AAR Insurance Kenya | Health Intelligence Platform.
Module: backup  (auto-split from monolithic app.py; bodies unchanged).
"""

import os, json, math, uuid, zipfile, html, smtplib, ssl, sqlite3, hashlib, datetime, random
import secrets, time, csv, io
from datetime import date, timedelta, datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from email.message import EmailMessage
import threading
import logging, logging.handlers

from maarifa.config import BASE, DB
from maarifa.logging_setup import log_error, log_info

def run_backup():
    """Copy DB and output folder to backups/. Called daily by background thread."""
    import shutil
    backup_root = os.path.join(BASE, 'backups')
    os.makedirs(backup_root, exist_ok=True)
    ts = datetime.now().strftime('%Y%m%d_%H%M%S')
    # Backup DB
    db_backup = os.path.join(backup_root, f'maarifa_{ts}.sqlite')
    try:
        shutil.copy2(DB, db_backup)
        log_info(f'[BACKUP] DB backed up to {db_backup}')
    except Exception as e:
        log_error(f'[BACKUP] DB backup failed: {e}')
    # Prune — keep last 30 backups
    try:
        bkps = sorted([f for f in os.listdir(backup_root) if f.endswith('.sqlite')])
        for old in bkps[:-30]:
            os.remove(os.path.join(backup_root, old))
    except: pass

def start_backup_scheduler():
    """Run backup every 24 hours in a background thread."""
    import threading
    def _loop():
        import time as _t
        _t.sleep(3600)   # wait 1 hour after startup before first backup
        while True:
            try: run_backup()
            except Exception as e: log_error(f'[BACKUP] Scheduler error: {e}')
            _t.sleep(86400)  # then every 24 hours
    t = threading.Thread(target=_loop, daemon=True, name='backup-scheduler')
    t.start()
    log_info('[BACKUP] Scheduler started — daily at 24h intervals')
