"""mAARifa — AAR Insurance Kenya | Health Intelligence Platform.
Module: main  (auto-split from monolithic app.py; bodies unchanged).
"""

import os, json, math, uuid, zipfile, html, smtplib, ssl, sqlite3, hashlib, datetime, random
import secrets, time, csv, io
from datetime import date, timedelta, datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from email.message import EmailMessage
import threading
import logging, logging.handlers

from maarifa.auth import seed_users
from maarifa.backup import start_backup_scheduler
from maarifa.config import APP_VERSION, DB, SUPERADMIN_EMAIL
from maarifa.db import init_db
from maarifa.logging_setup import log_info
from maarifa.platform_admin import get_platform_setting, set_platform_setting
from maarifa.providers import seed_providers
from maarifa.seed import purge_placeholder_data
from maarifa.server import Handler
from maarifa.tenders import seed_tender_intelligence

def _check_database_restored():
    """Refuse to start if a full-folder deployment left the db folder empty.

    The deployment package ships an EMPTY db folder containing a placeholder
    file. If that placeholder is still present, the live database was never
    copied back, and starting would silently create a blank database: the
    platform would look healthy while every quotation, user and approval
    appeared to have vanished. Stopping here makes that impossible to miss.
    """
    import os, sys
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    flag = os.path.join(base, 'db', 'PLACE_LIVE_DATABASE_HERE.txt')
    live = os.path.join(base, 'db', 'bqe.sqlite')
    if os.path.exists(flag) and not os.path.exists(live):
        msg = (
            "\n" + "=" * 68 +
            "\n  DEPLOYMENT NOT COMPLETE - STARTUP STOPPED"
            "\n" + "=" * 68 +
            "\n"
            "\n  The db folder does not contain the live database."
            "\n"
            "\n  The previous installation's database was not copied across."
            "\n  Starting now would create a NEW blank database and the"
            "\n  platform would appear to have lost every quotation, user"
            "\n  account, approval and audit record."
            "\n"
            "\n  To fix this:"
            "\n    1. Locate the folder you renamed during deployment"
            "\n       (for example C:\\Business_Quotation_Engine_old)"
            "\n    2. Copy  db\\bqe.sqlite  from it into this installation's"
            "\n       db folder"
            "\n    3. Delete db\\PLACE_LIVE_DATABASE_HERE.txt"
            "\n    4. Start the application again"
            "\n"
            "\n  If this genuinely is a brand new installation with no existing"
            "\n  data, simply delete db\\PLACE_LIVE_DATABASE_HERE.txt and start"
            "\n  again. A fresh database will be created."
            "\n"
            "\n" + "=" * 68 + "\n")
        print(msg)
        sys.exit(2)


def main():
    _check_database_restored()
    init_db()
    seed_users()
    seed_providers()
    seed_tender_intelligence()
    # seed_synthetic_data()    # DISABLED: go-live — no placeholder quotes
    # seed_actuarial_samples() # DISABLED: go-live — no placeholder cases
    purge_placeholder_data()   # one-time cleanup of any pre-existing demo data

    if not get_platform_setting("platform_active"):
        set_platform_setting("platform_active","true","system")
    host = "0.0.0.0"
    port = int(os.environ.get("BQE_PORT", "8610"))
    log_info(f"mAARifa {APP_VERSION} starting on {host}:{port}")
    log_info(f"Superadmin: {SUPERADMIN_EMAIL}")
    log_info(f"Database: {DB}")
    print(f"mAARifa {APP_VERSION} — AAR Insurance Kenya | Pricing & Underwriting")
    print(f"")
    print(f"Running at http://{host}:{port}")
    print(f"Press Ctrl+C to stop.")
    start_backup_scheduler()
    ThreadingHTTPServer((host, port), Handler).serve_forever()
