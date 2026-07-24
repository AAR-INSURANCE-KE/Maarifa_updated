"""mAARifa — AAR Insurance Kenya | Health Intelligence Platform.
Module: pages.maintenance  (auto-split from monolithic app.py; bodies unchanged).
"""

import os, json, math, uuid, zipfile, html, smtplib, ssl, sqlite3, hashlib, datetime, random
import secrets, time, csv, io
from datetime import date, timedelta, datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from email.message import EmailMessage
import threading
import logging, logging.handlers

from maarifa.platform_admin import get_platform_setting

def maintenance_page():
    msg = get_platform_setting('maintenance_message',
        'The platform is currently undergoing scheduled maintenance. Please check back shortly.')
    return (
        '<!doctype html><html><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>mAARifa — Scheduled Maintenance</title>'
        '<style>'
        '*{box-sizing:border-box;margin:0;padding:0}'
        'body{font-family:"Segoe UI",system-ui,sans-serif;background:#0A0A0F;'
        'color:#fff;min-height:100vh;display:flex;align-items:center;justify-content:center;text-align:center;padding:32px}'
        '.logo{width:48px;height:48px;background:#ED7D31;border-radius:14px;display:flex;align-items:center;'
        'justify-content:center;margin:0 auto 24px;font-size:22px}'
        'h1{font-size:28px;font-weight:600;margin-bottom:12px}'
        'p{font-size:15px;color:rgba(255,255,255,.55);max-width:400px;line-height:1.6}'
        '.dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:#ED7D31;'
        'margin-right:8px;animation:pulse 2s ease-in-out infinite}'
        '@keyframes pulse{0%,100%{opacity:1}50%{opacity:.3}}'
        '</style></head><body>'
        '<div><div class="logo">⚙</div>'
        f'<h1><span class="dot"></span>Scheduled Maintenance</h1>'
        f'<p>{html.escape(msg)}</p>'
        '</div></body></html>'
    )
