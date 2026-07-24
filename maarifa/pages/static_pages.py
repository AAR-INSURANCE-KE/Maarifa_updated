"""mAARifa — AAR Insurance Kenya | Health Intelligence Platform.
Module: pages.static_pages  (auto-split from monolithic app.py; bodies unchanged).
"""

import os, json, math, uuid, zipfile, html, smtplib, ssl, sqlite3, hashlib, datetime, random
import secrets, time, csv, io
from datetime import date, timedelta, datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from email.message import EmailMessage
import threading
import logging, logging.handlers


LOGIN_PAGE = '''<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>mAARifa — Sign In</title>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:'Segoe UI',system-ui,sans-serif;background:#F0EBE5;display:flex;align-items:center;justify-content:center;min-height:100vh;color:#231F20}
.box{background:#fff;border-radius:16px;padding:40px 36px;width:100%;max-width:400px;box-shadow:0 8px 40px rgba(35,31,32,.12)}
.logo-name{font-size:20px;font-weight:800;color:#231F20;letter-spacing:.3px}
.logo-sub{font-size:12px;color:#9A8F89;margin-top:3px;margin-bottom:24px}
.bar{height:3px;background:#F0956A;border-radius:2px;margin-bottom:28px}
h2{font-size:17px;font-weight:700;margin-bottom:4px}
.sub{font-size:12px;color:#9A8F89;margin-bottom:24px}
label{display:block;font-size:10.5px;font-weight:700;color:#7A6F6A;text-transform:uppercase;letter-spacing:.3px;margin-bottom:4px}
input{width:100%;border:1px solid #E2D6CE;border-radius:8px;padding:10px 12px;font-size:13px;outline:0;margin-bottom:14px;transition:.12s}
input:focus{border-color:#F0956A;box-shadow:0 0 0 3px rgba(240,149,106,.18)}
.btn{width:100%;background:#E30613;color:#fff;border:0;border-radius:8px;padding:11px;font-size:13px;font-weight:700;cursor:pointer;margin-top:4px}
.btn:hover{filter:brightness(1.1)}
.err{background:#FFF0F0;border:1px solid #F5C0C0;border-radius:8px;padding:10px 12px;font-size:12px;color:#C0392B;margin-bottom:14px;display:none}
.err.show{display:block}
.note{font-size:11px;color:#9A8F89;text-align:center;margin-top:18px}
</style></head><body>
<div class="box">
  <div class="logo-name">mAARifa</div>
  <div class="logo-sub">AAR Insurance Kenya</div>
  <div class="bar"></div>
  <h2>Sign in</h2>
  <p class="sub">Use your work email and password</p>
  <div class="err __ECLS__">__ERROR__</div>
  <form method="POST" action="/login">
    <label>Email address</label>
    <input type="email" name="email" placeholder="yourname@aar.co.ke" required autofocus>
    <label>Password</label>
    <input type="password" name="password" placeholder="Password" required>
    <button class="btn" type="submit">Sign in &rarr;</button>
  </form>
  <p class="note">First-time login: use the temporary password shared by your administrator.</p>
</div>
</body></html>'''

CHANGE_PW_PAGE = '''<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>mAARifa — Change Password</title>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:'Segoe UI',system-ui,sans-serif;background:#F0EBE5;display:flex;align-items:center;justify-content:center;min-height:100vh;color:#231F20}
.box{background:#fff;border-radius:16px;padding:40px 36px;width:100%;max-width:400px;box-shadow:0 8px 40px rgba(35,31,32,.12)}
.logo-name{font-size:18px;font-weight:800;margin-bottom:4px}
.logo-sub{font-size:12px;color:#9A8F89;margin-bottom:20px}
.bar{height:3px;background:#F0956A;border-radius:2px;margin-bottom:24px}
h2{font-size:17px;font-weight:700;margin-bottom:4px}
.sub{font-size:12px;color:#9A8F89;margin-bottom:22px}
label{display:block;font-size:10.5px;font-weight:700;color:#7A6F6A;text-transform:uppercase;letter-spacing:.3px;margin-bottom:4px}
input{width:100%;border:1px solid #E2D6CE;border-radius:8px;padding:10px 12px;font-size:13px;outline:0;margin-bottom:14px;transition:.12s}
input:focus{border-color:#F0956A;box-shadow:0 0 0 3px rgba(240,149,106,.18)}
.btn{width:100%;background:#E30613;color:#fff;border:0;border-radius:8px;padding:11px;font-size:13px;font-weight:700;cursor:pointer}
.err{background:#FFF0F0;border:1px solid #F5C0C0;border-radius:8px;padding:10px 12px;font-size:12px;color:#C0392B;margin-bottom:14px;display:none}
.err.show{display:block}
</style></head><body>
<div class="box">
  <div class="logo-name">mAARifa</div>
  <div class="logo-sub">AAR Insurance Kenya</div>
  <div class="bar"></div>
  <h2>Set your password</h2>
  <p class="sub">You are required to change your password before continuing.</p>
  <div class="err __ECLS__">__ERROR__</div>
  <form method="POST" action="/change-password">
    <label>New password</label>
    <input type="password" name="new_password" placeholder="Min. 8 characters" required minlength="8">
    <label>Confirm password</label>
    <input type="password" name="confirm_password" placeholder="Repeat new password" required>
    <button class="btn" type="submit">Set password &rarr;</button>
  </form>
</div>
</body></html>'''
