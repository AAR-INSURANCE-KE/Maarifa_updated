"""mAARifa — AAR Insurance Kenya | Health Intelligence Platform.
Module: notifications  (auto-split from monolithic app.py; bodies unchanged).
"""

import os, json, math, uuid, zipfile, html, smtplib, ssl, sqlite3, hashlib, datetime, random
import secrets, time, csv, io
from datetime import date, timedelta, datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from email.message import EmailMessage
import threading
import logging, logging.handlers

from maarifa.config import APPROVAL_RECIPIENT, OUT, SETTINGS, SODA_LIMIT, _ENV_SMTP_HOST, _ENV_SMTP_PASS, _ENV_SMTP_PORT, _ENV_SMTP_SENDER, _ENV_SMTP_USER
from maarifa.logging_setup import log_error, log_info
from maarifa.platform_admin import get_platform_setting
from maarifa.utils import fmt

def send_approval(payload, result, user):
    os.makedirs(OUT, exist_ok=True)
    body=(f"AAR BQE — SODA Approval Request\n\nClient: {payload.get('client')}\n"
          f"Broker: {payload.get('broker')}\nPrepared by: {user.get('name')} ({user.get('email')})\n"
          f"Total premium: KES {fmt(result.get('gross',0))}\nSODA limit: KES {fmt(SODA_LIMIT)}\n\n"
          f"Please review and advise on approval.")
    rec={'id':result.get('id'),'client':payload.get('client'),'gross':result.get('gross'),
         'user':user.get('email'),'sent':False,'message':'Logged. SMTP not configured.'}
    smtp=SETTINGS.get('smtp',{})
    if smtp.get('host') and smtp.get('sender'):
        try:
            msg=EmailMessage();msg['Subject']=f"BQE SODA Approval — {payload.get('client') or 'Client'}"
            msg['From']=smtp['sender'];msg['To']=APPROVAL_RECIPIENT;msg.set_content(body)
            with smtplib.SMTP(smtp['host'],int(smtp.get('port',587)),timeout=15) as s:
                if smtp.get('starttls',True): s.starttls(context=ssl.create_default_context())
                if smtp.get('username'): s.login(smtp['username'],smtp.get('password',''))
                s.send_message(msg)
            rec['sent']=True;rec['message']='Emailed to Pricing & Data Analytics.'
        except Exception as e:
            rec['message']=f'Email failed; logged locally. {e}'
    with open(os.path.join(OUT,'approval_requests.jsonl'),'a',encoding='utf-8') as f:
        f.write(json.dumps(rec)+'\n')
    return rec

def send_notification_email(to_email, subject, body):
    # Build SMTP config — env vars override DB settings
    host   = _ENV_SMTP_HOST   or get_platform_setting('smtp_host','')
    port   = int(_ENV_SMTP_PORT or get_platform_setting('smtp_port','587') or 587)
    user   = _ENV_SMTP_USER   or get_platform_setting('smtp_user','')
    pw     = _ENV_SMTP_PASS   or get_platform_setting('smtp_password','')
    sender = _ENV_SMTP_SENDER or get_platform_setting('smtp_sender','')
    if not host:
        log_info(f'[EMAIL] No SMTP configured — skipping: {to_email}: {subject}')
        return False
    try:
        from email.message import EmailMessage
        msg = EmailMessage()
        msg['Subject'] = subject
        msg['From']    = sender or user
        msg['To']      = to_email
        msg.set_content(body)
        with smtplib.SMTP(host, port, timeout=15) as s:
            s.starttls(context=ssl.create_default_context())
            if user and pw: s.login(user, pw)
            s.send_message(msg)
        log_info(f'[EMAIL] Sent to {to_email}: {subject}')
        return True
    except Exception as e:
        log_error(f'[EMAIL] Failed to {to_email}: {e}')
        return False
