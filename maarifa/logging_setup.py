"""mAARifa — AAR Insurance Kenya | Health Intelligence Platform.
Module: logging_setup  (auto-split from monolithic app.py; bodies unchanged).
"""

import os, json, math, uuid, zipfile, html, smtplib, ssl, sqlite3, hashlib, datetime, random
import secrets, time, csv, io
from datetime import date, timedelta, datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from email.message import EmailMessage
import threading
import logging, logging.handlers


_LOG_DIR = None  # set after BASE is defined

_logger  = None

def _init_logger(log_dir):
    global _logger
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, 'maarifa.log')
    _logger  = logging.getLogger('maarifa')
    _logger.setLevel(logging.DEBUG)
    if not _logger.handlers:
        fh = logging.handlers.RotatingFileHandler(
            log_path, maxBytes=5*1024*1024, backupCount=7, encoding='utf-8')
        fh.setFormatter(logging.Formatter(
            '%(asctime)s %(levelname)s %(message)s', datefmt='%Y-%m-%d %H:%M:%S'))
        fh.setLevel(logging.DEBUG)
        ch = logging.StreamHandler()
        ch.setFormatter(logging.Formatter('%(asctime)s %(levelname)-5s %(message)s', datefmt='%H:%M:%S'))
        ch.setLevel(logging.INFO)
        _logger.addHandler(fh)
        _logger.addHandler(ch)
    return _logger

def log_info(msg):
    if _logger: _logger.info(msg)
    else: print(f'[INFO] {msg}')

def log_warn(msg):
    if _logger: _logger.warning(msg)
    else: print(f'[WARN] {msg}')

def log_error(msg):
    if _logger: _logger.error(msg)
    else: print(f'[ERROR] {msg}')
