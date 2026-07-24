"""mAARifa — AAR Insurance Kenya | Health Intelligence Platform.
Module: pages.superadmin  (auto-split from monolithic app.py; bodies unchanged).
"""

import os, json, math, uuid, zipfile, html, smtplib, ssl, sqlite3, hashlib, datetime, random
import secrets, time, csv, io
from datetime import date, timedelta, datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from email.message import EmailMessage
import threading
import logging, logging.handlers

from maarifa.auth import get_log_tail
from maarifa.config import APP_VERSION, SUPERADMIN_EMAIL
from maarifa.db import get_db
from maarifa.pricing import get_all_rate_adjustments_display

def superadmin_page(users, settings, user):
    ROLES = ['pricing','sales_lead','sales','actuarial','cfo','ceo','viewer']
    active      = settings.get('platform_active','true') == 'true'
    api_set     = bool(settings.get('anthropic_api_key',''))
    plat_name   = settings.get('platform_name', 'mAARifa')
    soda_lim    = settings.get('soda_limit', '30000000')
    psoda_lim   = settings.get('pricing_soda_limit', '80000000')
    sales_min   = settings.get('sales_loading_min', '95')
    sales_max   = settings.get('sales_loading_max', '105')
    maint_msg   = settings.get('maintenance_message',
        'The platform is currently undergoing scheduled maintenance. Please check back shortly.')
    sess_hrs    = settings.get('session_hours', '8')
    smtp_host   = settings.get('smtp_host', '')
    smtp_port   = settings.get('smtp_port', '587')
    smtp_user   = settings.get('smtp_user', '')
    smtp_sender = settings.get('smtp_sender', '')
    ai_model    = settings.get('ai_model', 'claude-opus-4-5')
    mfa_req     = settings.get('mfa_required', 'false') == 'true'

    # Rate adjustments
    adj_list = get_all_rate_adjustments_display()
    if adj_list:
        adj_rows = ''.join(
            f'<tr><td style="font-size:11.5px;font-weight:600">{r["industry"]}</td>'
            f'<td style="font-size:11.5px">{r["benefit"]}</td>'
            f'<td style="text-align:right;font-weight:700;color:{"#2A6A2A" if r["adjustment_pct"]<=0 else "#C0392B"}">'
            f'{r["adjustment_pct"]:+.1f}%</td>'
            f'<td style="font-size:10.5px;color:#7A6F6A">{r.get("note","")}</td>'
            f'<td style="font-size:10.5px;color:#9A8F89">{(r.get("updated_at",""))[:10]}</td>'
            f'<td><button onclick="delAdj(\'{r["id"]}\')" class="ub d">Remove</button></td></tr>'
            for r in adj_list
        )
        rate_adj_table = (
            '<div style="overflow-x:auto"><table>'
            '<tr><th>Industry</th><th>Benefit</th><th style="text-align:right">Adjustment</th>'
            '<th>Note</th><th>Updated</th><th></th></tr>'
            + adj_rows + '</table></div>'
        )
    else:
        rate_adj_table = '<div style="color:#9A8F89;font-size:12px;padding:10px">No adjustments configured. Base rates are used as-is.</div>'

    conn2 = get_db()
    try:
        audit = conn2.execute(
            "SELECT key,value,updated_by,updated_at FROM platform_settings "
            "WHERE key NOT LIKE '_loginFail_%' AND key != 'anthropic_api_key' "
            "ORDER BY updated_at DESC LIMIT 30"
        ).fetchall()
        ai_log = conn2.execute(
            "SELECT user_name,prompt,tokens_used,created_at FROM ai_interactions ORDER BY created_at DESC LIMIT 20"
        ).fetchall()
        login_log = conn2.execute(
            "SELECT email,ip,success,attempted_at FROM login_attempts ORDER BY attempted_at DESC LIMIT 30"
        ).fetchall()
        user_logins = conn2.execute(
            "SELECT name,email,role,last_login FROM users WHERE last_login IS NOT NULL ORDER BY last_login DESC LIMIT 15"
        ).fetchall()
    finally:
        conn2.close()

    # Server log tail
    log_lines = get_log_tail(100)
    log_html  = '\n'.join(
        f'<div style="font-size:10.5px;font-family:monospace;padding:2px 0;color:'
        f'{"#C0392B" if " ERROR" in l else "#E8A040" if " WARN" in l else "rgba(255,255,255,.7)"}">'
        f'{html.escape(l)}</div>'
        for l in reversed(log_lines)
    ) or '<div style="color:rgba(255,255,255,.3);font-size:12px">No log entries yet.</div>'

    audit_rows = ''.join(
        f'<tr><td style="font-family:monospace;font-size:10.5px">{html.escape(r["key"])}</td>'
        f'<td style="font-size:10.5px;max-width:200px">{html.escape(str(r["value"] or "")[:60])}</td>'
        f'<td style="font-size:10.5px;color:#7A6F6A">{r["updated_by"] or ""}</td>'
        f'<td style="font-size:10px;color:#9A8F89">{(r["updated_at"] or "")[:16]}</td></tr>'
        for r in audit
    ) or '<tr><td colspan="4" style="color:#9A8F89;text-align:center;padding:12px">No changes logged yet</td></tr>'

    login_attempt_rows = ''.join(
        f'<tr>'
        f'<td style="font-size:11px">{html.escape(r["email"] or "")}</td>'
        f'<td style="font-size:10.5px;color:#7A6F6A">{r["ip"] or ""}</td>'
        f'<td style="text-align:center">'
        f'<span style="background:{"#E8F4E8;color:#1A5A1A" if r["success"] else "#FFF0F0;color:#C0392B"};border-radius:4px;padding:1px 7px;font-size:10px">'
        f'{"✓ OK" if r["success"] else "✗ Fail"}</span></td>'
        f'<td style="font-size:10px;color:#9A8F89">{(r["attempted_at"] or "")[:16]}</td></tr>'
        for r in login_log
    ) or '<tr><td colspan="4" style="color:#9A8F89;text-align:center;padding:12px">No login attempts recorded</td></tr>'

    ai_rows = ''.join(
        f'<tr><td style="font-size:11px">{r["user_name"] or ""}</td>'
        f'<td style="font-size:10.5px;max-width:280px">{html.escape((r["prompt"] or "")[:80])}</td>'
        f'<td style="font-size:10.5px;text-align:right">{r["tokens_used"] or 0}</td>'
        f'<td style="font-size:10px;color:#9A8F89">{(r["created_at"] or "")[:16]}</td></tr>'
        for r in ai_log
    ) or '<tr><td colspan="4" style="color:#9A8F89;text-align:center;padding:12px">No AI queries yet</td></tr>'

    user_login_rows = ''.join(
        f'<tr><td style="font-size:11.5px;font-weight:600">{r["name"]}</td>'
        f'<td style="font-size:10.5px;color:#7A6F6A">{r["email"]}</td>'
        f'<td><span style="background:#EAF0FA;color:#1A3A8A;border-radius:4px;padding:1px 6px;font-size:10px">{r["role"].replace("_"," ").title()}</span></td>'
        f'<td style="font-size:10.5px;color:#9A8F89">{(r["last_login"] or "")[:16]}</td></tr>'
        for r in user_logins
    ) or '<tr><td colspan="4" style="color:#9A8F89;text-align:center;padding:12px">No logins yet</td></tr>'

    user_rows = ''.join(f'''<tr id="row{u["id"]}">
        <td><input id="nm_{u["id"]}" value="{html.escape(u['name'])}" style="width:150px;border:1px solid #E2D6CE;border-radius:6px;padding:4px 8px;font-size:11.5px"></td>
        <td style="font-size:11px;color:#767171">{u['email']}</td>
        <td><select id="rl_{u["id"]}" style="border:1px solid #E2D6CE;border-radius:6px;padding:4px 6px;font-size:11.5px">
            {''.join(f'<option value="{r}" {"selected" if r==u["role"] else ""}>{r.replace("_"," ").title()}</option>' for r in ROLES)}
        </select></td>
        <td style="text-align:center"><input type="checkbox" id="ac_{u["id"]}" {"checked" if u['active'] else ""}></td>
        <td style="font-size:10px;color:#9A8F89">{(u.get('last_login') or 'Never')[:16]}</td>
        <td style="white-space:nowrap">
            <button onclick="saveU('{u["id"]}')" class="ub s">Save</button>
            <button onclick="resetPw('{u["id"]}')" class="ub r">Reset PW</button>
            <button onclick="resetMFA('{u["id"]}')" class="ub r" title="Disable MFA for this user">MFA Off</button>
            {"" if u['email']==SUPERADMIN_EMAIL else f'<button onclick="delU(\'{u["id"]}\',\'{html.escape(u["name"])}\')" class="ub d">Remove</button>'}
        </td></tr>''' for u in users)

    return f'''<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>mAARifa — Admin Console</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:'Segoe UI',system-ui,sans-serif;background:#F5F0EB;color:#231F20;font-size:13px}}
.top{{background:rgba(35,31,32,.97);color:#fff;padding:10px 24px;display:flex;align-items:center;justify-content:space-between;border-bottom:3px solid #ED7D31;position:sticky;top:0;z-index:50}}
.brand{{font-size:15px;font-weight:700}}.sub{{font-size:11px;color:#C0B8B3}}
.nav a{{color:#C0B8B3;text-decoration:none;font-size:12px;font-weight:600;margin-left:14px}}.nav a:hover{{color:#fff}}
.wrap{{max-width:1300px;margin:20px auto;padding:0 16px}}
.tabs{{display:flex;gap:2px;background:#E8E0D8;border-radius:12px;padding:4px;margin-bottom:20px;overflow-x:auto}}
.tab{{border:0;background:transparent;border-radius:9px;padding:8px 18px;font-size:12.5px;font-weight:600;cursor:pointer;color:#7A6F6A;white-space:nowrap;transition:all .2s}}
.tab.active{{background:#fff;color:#231F20;box-shadow:0 1px 4px rgba(0,0,0,.1)}}
.panel{{display:none}}.panel.active{{display:block}}
.card{{background:#fff;border:1px solid #E2D6CE;border-radius:12px;padding:18px;margin-bottom:14px;box-shadow:0 2px 8px rgba(35,31,32,.06)}}
.ct{{font-size:10px;font-weight:800;text-transform:uppercase;letter-spacing:.6px;color:#7A6F6A;margin-bottom:14px;display:flex;align-items:center;gap:8px}}
.bb{{border:0;border-radius:8px;padding:9px 20px;font-size:12.5px;font-weight:700;cursor:pointer}}
.status-pill{{display:inline-flex;align-items:center;gap:6px;border-radius:999px;padding:4px 12px;font-size:11px;font-weight:600}}
.pill-on{{background:#E8F4E8;color:#1A5A1A}}.pill-off{{background:#F0F0F0;color:#7A7A7A}}
table{{width:100%;border-collapse:collapse}}
th,td{{font-size:11.5px;padding:7px 9px;border-bottom:1px solid #E2D6CE;text-align:left;vertical-align:middle}}
th{{background:#323E4F;color:#fff;font-weight:700;font-size:10.5px}}
tr:nth-child(even) td{{background:#FAF7F4}}
.ub{{border:0;border-radius:5px;padding:4px 9px;font-size:10.5px;font-weight:700;cursor:pointer;margin-right:3px}}
.ub.s{{background:#ED7D31;color:#fff}}.ub.r{{background:#E8F4E8;color:#2A6A2A}}.ub.d{{background:#FFF0F0;color:#C0392B}}
.form-grid{{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:12px}}
.form-grid-3{{display:grid;grid-template-columns:1fr 1fr 1fr;gap:12px;margin-top:12px}}
.form-grid-4{{display:grid;grid-template-columns:1fr 1fr 1fr auto;gap:10px;align-items:end;margin-top:14px;padding-top:14px;border-top:1px solid #E2D6CE}}
.fg{{display:flex;flex-direction:column;gap:4px}}
.fg label{{font-size:10px;font-weight:700;text-transform:uppercase;color:#7A6F6A}}
.fg input,.fg select,.fg textarea{{border:1px solid #E2D6CE;border-radius:8px;padding:8px 10px;font-size:12px;font-family:inherit}}
.fg textarea{{resize:vertical;min-height:70px}}
.save-row{{display:flex;justify-content:flex-end;margin-top:14px;padding-top:14px;border-top:1px solid #E2D6CE}}
.badge{{border-radius:4px;padding:1px 7px;font-size:10px;font-weight:700}}
.badge-ok{{background:#E8F4E8;color:#1A5A1A}}.badge-warn{{background:#FFF0F0;color:#C0392B}}
.danger-zone{{background:#FFF8F8;border:1px solid #F0C0C0;border-radius:12px;padding:18px;margin-top:14px}}
.danger-zone .ct{{color:#C0392B}}
.section-note{{font-size:11.5px;color:#7A6F6A;margin-bottom:12px;line-height:1.6}}
@media(max-width:900px){{.form-grid,.form-grid-3{{grid-template-columns:1fr}}.tabs{{flex-wrap:wrap}}}}
</style></head><body>
<div class="top">
  <div><div class="brand">mAARifa — Admin Console</div>
  <div class="sub">AAR Insurance Kenya · Superadmin: {user["name"]} · {APP_VERSION}</div></div>
  <div class="nav">
    <a href="/">← Platform</a><a href="/dashboard">Dashboard</a>
    <a href="/market">Intelligence</a><a href="/providers">Providers</a>
    <a href="/admin/master-data" style="color:#F0956A;text-decoration:none;font-size:12px;font-weight:700;margin-left:14px">🧰 Master Data</a>
    <a href="/quotes" style="color:#C0B8B3;text-decoration:none;font-size:12px;font-weight:600;margin-left:14px">🗂 Quotations</a>
    <a href="/admin/audit" style="color:#C0B8B3;text-decoration:none;font-size:12px;font-weight:600;margin-left:14px">🛡 Audit &amp; Reversals</a><a href="/logout" style="color:#F0956A">Sign out</a>
  </div>
</div>

<div class="wrap">
  <div class="tabs">
    <button class="tab active" onclick="showTab('users')">👥 Users</button>
    <button class="tab" onclick="showTab('pricing')">⚙ Pricing Rules</button>
    <button class="tab" onclick="showTab('ai')">🤖 AI Integration</button>
    <button class="tab" onclick="showTab('security')">🔐 Security</button>
    <button class="tab" onclick="showTab('branding')">🎨 Branding</button>
    <button class="tab" onclick="showTab('comms')">📧 Communications</button>
    <button class="tab" onclick="showTab('activity')">📊 Activity Log</button>
    <button class="tab" onclick="showTab('system')">🔧 System</button>
  </div>

  <!-- ── USERS TAB ─────────────────────────────────────────────── -->
  <div id="panel-users" class="panel active">
    <div class="card">
      <div class="ct">All Users — {len(users)} accounts</div>
      <div style="overflow-x:auto"><table>
        <tr><th>Name</th><th>Email</th><th>Role</th><th style="text-align:center">Active</th><th>Last Login</th><th>Actions</th></tr>
        {user_rows}
      </table></div>
      <div class="form-grid-4">
        <div class="fg"><label>Full Name</label><input id="nN" placeholder="Full name"></div>
        <div class="fg"><label>Email Address</label><input type="email" id="nE" placeholder="user@domain.com"></div>
        <div class="fg"><label>Role</label><select id="nR">{''.join(f'<option value="{r}">{r.replace("_"," ").title()}</option>' for r in ROLES)}</select></div>
        <button class="bb" style="background:#ED7D31;color:#fff;height:38px" onclick="addU()">Add User</button>
      </div>
    </div>
    <div class="card">
      <div class="ct">Recent Login Activity</div>
      <table><tr><th>Name</th><th>Email</th><th>Role</th><th>Last Login</th></tr>
      {user_login_rows}</table>
    </div>
  </div>

  <!-- ── PRICING RULES TAB ────────────────────────────────────── -->
  <div id="panel-pricing" class="panel">
    <div class="card">
      <div class="ct">Pricing Authority Thresholds</div>
      <div class="section-note">These thresholds govern when quotations require approval and when actuarial review is triggered. Changes take effect immediately for all new quotations.</div>
      <div class="form-grid">
        <div class="fg"><label>Sales Authority Limit (KES)</label>
          <input type="number" id="sodaLim" value="{soda_lim}" placeholder="30000000">
          <span style="font-size:10.5px;color:#9A8F89;margin-top:3px">Sales users cannot generate documents above this amount without approval</span>
        </div>
        <div class="fg"><label>Senior Review Trigger (KES)</label>
          <input type="number" id="psodaLim" value="{psoda_lim}" placeholder="80000000">
          <span style="font-size:10.5px;color:#9A8F89;margin-top:3px">Quotations above this amount trigger the actuarial review workflow</span>
        </div>
      </div>
      <div class="form-grid" style="margin-top:12px">
        <div class="fg"><label>Sales Loading — Minimum (%)</label>
          <input type="number" id="salesMin" value="{sales_min}" placeholder="95">
        </div>
        <div class="fg"><label>Sales Loading — Maximum (%)</label>
          <input type="number" id="salesMax" value="{sales_max}" placeholder="105">
        </div>
      </div>
      <div class="save-row">
        <button class="bb" style="background:#ED7D31;color:#fff" onclick="savePricing()">Save Pricing Rules</button>
      </div>
    </div>
    <div class="card">
      <div class="ct">Base Rate Adjustments by Industry</div>
      <div class="section-note">Apply a percentage adjustment to the base rates for specific industries and benefit types. A positive value increases the base rate; negative decreases it. These adjustments are applied automatically to all quotations for the selected industry. Use "ALL" as the benefit to apply a blanket adjustment across all benefits for that industry.</div>
      {rate_adj_table}
      <div style="display:grid;grid-template-columns:1fr 1fr 1fr 1fr auto;gap:8px;margin-top:14px;padding-top:14px;border-top:1px solid #E2D6CE;align-items:end">
        <div class="fg"><label>Industry</label>
          <select id="raInd">
            <option value="ALL">All Industries (Global)</option>
            {''.join(f'<option value="{i}">{i}</option>' for i in ['Government','NGO/Non-Profit','Banking & Finance','Manufacturing','Education','Healthcare','Retail & Trade','Hospitality','Technology','Agriculture','Parastatals'])}
          </select>
        </div>
        <div class="fg"><label>Benefit</label>
          <select id="raBen">
            <option value="ALL">All Benefits</option>
            <option value="inpatient">Inpatient</option>
            <option value="outpatient">Outpatient</option>
            <option value="dental">Dental</option>
            <option value="optical">Optical</option>
            <option value="maternity">Maternity</option>
          </select>
        </div>
        <div class="fg"><label>Adjustment (%)</label>
          <input type="number" id="raPct" placeholder="e.g. 10 or -5" step="0.1">
        </div>
        <div class="fg"><label>Note (optional)</label>
          <input id="raNote" placeholder="Reason for adjustment">
        </div>
        <button class="bb" style="background:#ED7D31;color:#fff;height:38px" onclick="addRateAdj()">Add</button>
      </div>
    </div>
  </div>

  <!-- ── AI INTEGRATION TAB ──────────────────────────────────── -->
  <div id="panel-ai" class="panel">
    <div class="card">
      <div class="ct">Anthropic API Key
        <span class="badge {'badge-ok' if api_set else 'badge-warn'}">{'✓ Configured' if api_set else '✗ Not configured'}</span>
      </div>
      <div class="section-note">The AI analyst in the Market Intelligence module requires an Anthropic API key. Without it, all other platform functions work normally. The key is stored securely in the database and never exposed to other users.</div>
      <div class="fg"><label>API Key</label>
        <input type="password" id="apiK" placeholder="sk-ant-api03-..." style="font-family:monospace">
      </div>
      <div class="fg" style="margin-top:10px"><label>AI Model</label>
        <select id="aiModel">
          <option value="claude-sonnet-4-6" {"selected" if ai_model in ("claude-sonnet-4-6","") else ""}>Claude Sonnet 4.6 — Recommended (fast, capable)</option>
          <option value="claude-opus-4-7" {"selected" if ai_model=="claude-opus-4-7" else ""}>Claude Opus 4.7 — Most capable (slower, higher cost)</option>
          <option value="claude-opus-4-6" {"selected" if ai_model=="claude-opus-4-6" else ""}>Claude Opus 4.6</option>
          <option value="claude-opus-4-5-20251101" {"selected" if ai_model in ("claude-opus-4-5","claude-opus-4-5-20251101") else ""}>Claude Opus 4.5</option>
          <option value="claude-haiku-4-5-20251001" {"selected" if ai_model=="claude-haiku-4-5-20251001" else ""}>Claude Haiku 4.5 — Fastest, lowest cost</option>
        </select>
      </div>
      <div class="save-row">
        <button class="bb" style="background:#ED7D31;color:#fff" onclick="saveAI()">Save AI Settings</button>
      </div>
    </div>
    <div class="card">
      <div class="ct">Recent AI Queries — last 15</div>
      <div style="overflow-x:auto"><table>
        <tr><th>User</th><th>Query</th><th style="text-align:right">Tokens</th><th>Time</th></tr>
        {ai_rows}
      </table></div>
    </div>
  </div>

  <!-- ── BRANDING TAB ────────────────────────────────────────── -->
  <div id="panel-branding" class="panel">
    <div class="card">
      <div class="ct">Platform Identity</div>
      <div class="section-note">Controls how the platform identifies itself across all pages. Changes take effect immediately on next page load.</div>
      <div class="form-grid">
        <div class="fg"><label>Platform Name</label>
          <input id="platName" value="{html.escape(plat_name)}" placeholder="mAARifa">
        </div>
        <div class="fg"><label>App Version Label</label>
          <input id="appVer" value="{APP_VERSION}" placeholder="v15" disabled style="background:#F5F0EB;color:#7A6F6A">
          <span style="font-size:10.5px;color:#9A8F89;margin-top:3px">Version label is set in configuration. Contact Axion to update.</span>
        </div>
      </div>
      <div class="save-row">
        <button class="bb" style="background:#ED7D31;color:#fff" onclick="saveBranding()">Save Branding</button>
      </div>
    </div>
  </div>

  <!-- ── COMMUNICATIONS TAB ──────────────────────────────────── -->
  <div id="panel-comms" class="panel">
    <div class="card">
      <div class="ct">SMTP Email Settings</div>
      <div class="section-note">Configure outbound email for approval notifications, actuarial workflow alerts, and system messages. If not configured, notifications will be logged to the server console only.</div>
      <div class="form-grid">
        <div class="fg"><label>SMTP Host</label><input id="smtpHost" value="{html.escape(smtp_host)}" placeholder="smtp.gmail.com"></div>
        <div class="fg"><label>SMTP Port</label><input type="number" id="smtpPort" value="{smtp_port}" placeholder="587"></div>
        <div class="fg"><label>Username</label><input id="smtpUser" value="{html.escape(smtp_user)}" placeholder="notifications@aar.co.ke"></div>
        <div class="fg"><label>Sender Name / Email</label><input id="smtpSender" value="{html.escape(smtp_sender)}" placeholder="mAARifa Notifications &lt;no-reply@aar.co.ke&gt;"></div>
        <div class="fg"><label>Password</label><input type="password" id="smtpPass" placeholder="Leave blank to keep existing"></div>
      </div>
      <div class="save-row">
        <button class="bb" style="background:#323E4F;color:#fff" onclick="testEmail()">Send Test Email</button>
        <button class="bb" style="background:#ED7D31;color:#fff;margin-left:8px" onclick="saveComms()">Save Settings</button>
      </div>
    </div>
    <div class="card">
      <div class="ct">Session Settings</div>
      <div class="form-grid">
        <div class="fg"><label>Session Duration (hours)</label>
          <input type="number" id="sessHrs" value="{sess_hrs}" placeholder="12">
          <span style="font-size:10.5px;color:#9A8F89;margin-top:3px">Users will be logged out after this period of inactivity</span>
        </div>
      </div>
      <div class="save-row">
        <button class="bb" style="background:#ED7D31;color:#fff" onclick="saveSession()">Save Session Settings</button>
      </div>
    </div>
  </div>

  <!-- ── SECURITY TAB ────────────────────────────────────────── -->
  <div id="panel-security" class="panel">
    <div class="card">
      <div class="ct">Multi-Factor Authentication (MFA)</div>
      <div class="section-note">When required MFA is on, users without TOTP enrolled cannot log in. They are prompted to set up MFA on next login attempt.</div>
      <div style="display:flex;align-items:center;gap:16px;padding:14px;background:#F8F4F0;border-radius:10px;margin-bottom:12px">
        <div><div style="font-size:13px;font-weight:600">Require MFA for all users</div>
        <div style="font-size:11.5px;color:#7A6F6A;margin-top:3px">When on, unenrolled users are blocked after login</div></div>
        <label style="margin-left:auto;display:flex;align-items:center;gap:8px;cursor:pointer">
          <input type="checkbox" id="mfaReq" onchange="saveMFAReq()" style="width:auto;cursor:pointer;accent-color:#ED7D31">
          <span style="font-size:12px;font-weight:600" id="mfaLabel">Optional</span>
        </label>
      </div>
    </div>
    <div class="card">
      <div class="ct">Login Attempts — last 30</div>
      <div style="overflow-x:auto"><table>
        <tr><th>Email</th><th>IP Address</th><th style="text-align:center">Result</th><th>Time</th></tr>
        {login_attempt_rows}
      </table></div>
    </div>
  </div>

  <!-- ── ACTIVITY LOG TAB ────────────────────────────────────── -->
  <div id="panel-activity" class="panel">
    <div class="card">
      <div class="ct">Settings Change Log — last 30</div>
      <div style="overflow-x:auto"><table>
        <tr><th>Setting</th><th>Value</th><th>Changed By</th><th>When</th></tr>
        {audit_rows}
      </table></div>
    </div>
    <div class="card">
      <div class="ct">AI Query Log — last 20</div>
      <div style="overflow-x:auto"><table>
        <tr><th>User</th><th>Query</th><th style="text-align:right">Tokens</th><th>Time</th></tr>
        {ai_rows}
      </table></div>
    </div>
    <div class="card">
      <div class="ct">Recent User Logins</div>
      <table><tr><th>Name</th><th>Email</th><th>Role</th><th>Last Login</th></tr>
      {user_login_rows}</table>
    </div>
    <div class="card" style="background:#0A0A0F">
      <div class="ct" style="color:#C0B8B3">Server Log — last 100 lines (newest first)</div>
      <div style="max-height:400px;overflow:auto;padding:4px">
        {log_html}
      </div>
    </div>
  </div>

  <!-- ── SYSTEM TAB ──────────────────────────────────────────── -->
  <div id="panel-system" class="panel">
    <div class="card">
      <div class="ct">Platform Information</div>
      <table style="width:auto">
        <tr><td style="color:#7A6F6A;padding-right:32px;font-size:12px">Platform</td><td style="font-weight:600">{html.escape(plat_name)}</td></tr>
        <tr><td style="color:#7A6F6A;font-size:12px">Version</td><td style="font-weight:600">{APP_VERSION}</td></tr>
        <tr><td style="color:#7A6F6A;font-size:12px">Total Users</td><td style="font-weight:600">{len(users)}</td></tr>
        <tr><td style="color:#7A6F6A;font-size:12px">AI Configured</td><td><span class="badge {'badge-ok' if api_set else 'badge-warn'}">{'Yes' if api_set else 'No'}</span></td></tr>
        <tr><td style="color:#7A6F6A;font-size:12px">Status</td><td><span class="status-pill {'pill-on' if active else 'pill-off'}">{'● Operational' if active else '○ Maintenance'}</span></td></tr>
      </table>
    </div>
    <div class="card">
      <div class="ct">Maintenance Message</div>
      <div class="section-note">This message is shown to all users when the platform is in maintenance mode. Set it before activating maintenance.</div>
      <div class="fg"><label>Message</label>
        <textarea id="maintMsg" rows="3">{html.escape(maint_msg)}</textarea>
      </div>
      <div class="save-row">
        <button class="bb" style="background:#ED7D31;color:#fff" onclick="saveMaintMsg()">Save Message</button>
      </div>
    </div>
    <div class="danger-zone">
      <div class="ct">Platform Availability</div>
      <div class="section-note">Use this to take the platform offline for maintenance or updates. All users will see the maintenance message above. Only you can still log in.</div>
      <div style="display:flex;align-items:center;gap:16px;flex-wrap:wrap">
        <div>
          <div style="font-size:12px;color:#7A6F6A">Current status:</div>
          <div style="font-size:14px;font-weight:700;color:{'#1A5A1A' if active else '#7A7A7A'};margin-top:2px">
            {'● Operational — all users have access' if active else '○ Maintenance mode — users see maintenance page'}
          </div>
        </div>
        <div style="margin-left:auto">
          {'<button class="bb" style="background:#F5F0EB;color:#7A6F6A;border:1px solid #E2D6CE" onclick="toggleP(false)">Set to Maintenance</button>' if active else
           '<button class="bb" style="background:#ED7D31;color:#fff" onclick="toggleP(true)">Restore to Operational</button>'}
        </div>
      </div>
    </div>
  </div>

</div><!-- end wrap -->

<script>
function showTab(id) {{
  document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
  document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
  event.target.classList.add('active');
  document.getElementById('panel-'+id).classList.add('active');
}}
const api = (url, body) => fetch(url, {{method:'POST', headers:{{'Content-Type':'application/json'}}, body:JSON.stringify(body)}});
const setting = (key, val) => api('/admin/setting', {{key, value: String(val)}});
const ok = msg => alert(msg || 'Saved successfully');

async function toggleP(a) {{
  if(!confirm((a ? 'Restore platform to operational?' : 'Set platform to maintenance mode? Users will be redirected to the maintenance page.'))) return;
  await api('/admin/platform', {{active:a}});
  location.reload();
}}
async function saveKey() {{
  const k = document.getElementById('apiK').value.trim();
  if(!k) return alert('Enter a key');
  await api('/admin/api-key', {{key:k}});
  ok('API key saved');
  location.reload();
}}
async function saveAI() {{
  const k = document.getElementById('apiK').value.trim();
  const m = document.getElementById('aiModel').value;
  if(k) await api('/admin/api-key', {{key:k}});
  await setting('ai_model', m);
  ok('AI settings saved'); location.reload();
}}
async function savePricing() {{
  await setting('soda_limit', document.getElementById('sodaLim').value);
  await setting('pricing_soda_limit', document.getElementById('psodaLim').value);
  await setting('sales_loading_min', document.getElementById('salesMin').value);
  await setting('sales_loading_max', document.getElementById('salesMax').value);
  ok('Pricing rules updated. Effective immediately for new quotations.');
}}
async function saveBranding() {{
  await setting('platform_name', document.getElementById('platName').value.trim());
  ok('Branding updated');
}}
async function saveComms() {{
  await setting('smtp_host',   document.getElementById('smtpHost').value.trim());
  await setting('smtp_port',   document.getElementById('smtpPort').value);
  await setting('smtp_user',   document.getElementById('smtpUser').value.trim());
  await setting('smtp_sender', document.getElementById('smtpSender').value.trim());
  const pw = document.getElementById('smtpPass').value;
  if(pw) await setting('smtp_password', pw);
  ok('Email settings saved');
}}
async function testEmail() {{
  const res = await api('/admin/test-email', {{}});
  const d = await res.json();
  alert(d.ok ? 'Test email sent successfully' : 'Failed: ' + d.error);
}}
async function saveSession() {{
  await setting('session_hours', document.getElementById('sessHrs').value);
  ok('Session settings saved');
}}
async function saveMaintMsg() {{
  await setting('maintenance_message', document.getElementById('maintMsg').value.trim());
  ok('Maintenance message saved');
}}
async function saveU(id) {{
  const r = await api('/admin/user/'+id, {{
    name: document.getElementById('nm_'+id).value,
    role: document.getElementById('rl_'+id).value,
    active: document.getElementById('ac_'+id).checked
  }});
  ok('User updated');
}}
async function resetPw(id) {{
  if(!confirm('Reset this user to the default password?')) return;
  await api('/admin/user/'+id, {{reset_pw:true}});
  ok('Password reset. User will be prompted to change on next login.');
}}
async function delU(id, name) {{
  if(!confirm('Remove ' + name + '? Their historical data will be preserved.')) return;
  await api('/admin/user/'+id+'/delete', {{}});
  document.getElementById('row'+id).remove();
}}
async function addU() {{
  const n = document.getElementById('nN').value.trim();
  const e = document.getElementById('nE').value.trim();
  const r = document.getElementById('nR').value;
  if(!n || !e) return alert('Name and email are required');
  if(!e.includes('@')) return alert('Enter a valid email address');
  await api('/admin/user/add', {{name:n, email:e, role:r}});
  ok('User added. Default password will be set. Share credentials securely.');
  location.reload();
}}
async function resetMFA(id) {{
  if(!confirm('Disable MFA for this user? They will need to re-enrol.')) return;
  await api('/admin/mfa-reset/'+id, {{}});
  ok('MFA disabled');
}}
async function saveMFAReq() {{
  const on = document.getElementById('mfaReq').checked;
  await setting('mfa_required', on ? 'true' : 'false');
  document.getElementById('mfaLabel').textContent = on ? 'Required' : 'Optional';
  ok('MFA requirement updated');
}}
async function addRateAdj() {{
  const ind  = document.getElementById('raInd').value;
  const ben  = document.getElementById('raBen').value;
  const pct  = parseFloat(document.getElementById('raPct').value);
  const note = document.getElementById('raNote').value;
  if(isNaN(pct)) return alert('Enter a valid adjustment percentage');
  await api('/admin/rate-adj/add', {{industry:ind, benefit:ben, pct, note}});
  ok('Rate adjustment saved'); location.reload();
}}
async function delAdj(id) {{
  if(!confirm('Remove this rate adjustment?')) return;
  await api('/admin/rate-adj/delete', {{id}});
  location.reload();
}}
// Set MFA checkbox state on load
document.addEventListener('DOMContentLoaded', () => {{
  const mfaReq = document.getElementById('mfaReq');
  if(mfaReq) mfaReq.checked = {'true' if mfa_req else 'false'};
}});
</script></body></html>'''


def admin_audit_page(audit_rows, soda_rows, case_rows, user):
    import html as _h
    def _badge(a):
        col={'recall':'#C0392B','reopen':'#C0392B','released':'#2A6A2A','exec_approve':'#2A6A2A',
             'exec_approve_conditional':'#6A5A00','exec_decline':'#C0392B','exec_return_for_info':'#7A6F6A'}.get(a,'#5A5A5A')
        return f'<span style="background:{col};color:#fff;border-radius:999px;padding:1px 8px;font-size:10px;font-weight:700">{_h.escape(a)}</span>'
    arows=''.join(
        f'<tr><td style="font-size:11px;color:#7A6F6A">{(r.get("created_at") or "")[:19]}</td>'
        f'<td>{_badge(r.get("action",""))}</td>'
        f'<td style="font-size:11.5px">{_h.escape(r.get("actor_name","") or "")} <span style="color:#9A8F89">({_h.escape(r.get("actor_role","") or "")})</span></td>'
        f'<td style="font-size:11px;color:#7A6F6A">{_h.escape(r.get("entity_type",""))}:{(r.get("entity_id","") or "")[:8]}</td>'
        f'<td style="font-size:11.5px">{_h.escape(r.get("detail","") or "")}</td></tr>'
        for r in audit_rows) or '<tr><td colspan="5" style="text-align:center;color:#9A8F89;padding:16px">No audit entries yet.</td></tr>'
    srows=''.join(
        f'<tr><td><b>{_h.escape(r.get("client","—") or "—")}</b></td>'
        f'<td style="text-align:right">KES {int(r.get("gross_premium") or 0):,}</td>'
        f'<td>{_h.escape(r.get("status","") or "")}</td>'
        f'<td style="text-align:right"><form method="POST" action="/admin/reopen-soda/{r.get("id")}" style="display:inline" '
        f'onsubmit="return confirm(\'Reopen this SODA request to pending?\')">'
        f'<button style="background:#fff;color:#C0392B;border:1px solid #C0392B;border-radius:6px;padding:4px 10px;font-size:11px;font-weight:700;cursor:pointer">⤺ Reopen</button></form></td></tr>'
        for r in soda_rows if r.get('status') in ('approved','rejected','returned')) or '<tr><td colspan="4" style="text-align:center;color:#9A8F89;padding:16px">No actioned SODA requests.</td></tr>'
    crows=''.join(
        f'<tr><td><b>{_h.escape(r.get("client","—") or "—")}</b></td>'
        f'<td>{_h.escape(r.get("status","") or "")}</td>'
        f'<td style="text-align:right"><form method="POST" action="/case-recall/{r.get("id")}" style="display:inline" '
        f'onsubmit="return confirm(\'Recall this key-scheme decision back to the executive stage?\')">'
        f'<input type="hidden" name="reason" value="Admin reversal">'
        f'<button style="background:#fff;color:#C0392B;border:1px solid #C0392B;border-radius:6px;padding:4px 10px;font-size:11px;font-weight:700;cursor:pointer">⤺ Recall</button></form></td></tr>'
        for r in case_rows if r.get('status') in ('exec_approved','exec_approved_conditional','exec_declined','released')) \
        or '<tr><td colspan="3" style="text-align:center;color:#9A8F89;padding:16px">No decided cases to recall.</td></tr>'
    return '''<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>mAARifa — Audit & Reversals</title>
<style>*{box-sizing:border-box;margin:0;padding:0}body{font-family:'Segoe UI',system-ui,sans-serif;background:#F5F0EB;color:#231F20;font-size:13px}
.top{background:rgba(35,31,32,.97);color:#fff;padding:10px 24px;display:flex;align-items:center;justify-content:space-between;border-bottom:3px solid #ED7D31}
.nav a{color:#C0B8B3;text-decoration:none;font-size:12px;font-weight:600;margin-left:14px}
.wrap{max-width:1100px;margin:18px auto;padding:0 16px}
.card{background:#fff;border:1px solid #E2D6CE;border-radius:12px;padding:16px;margin-bottom:14px}
.ct{font-size:10px;font-weight:800;text-transform:uppercase;letter-spacing:.5px;color:#7A6F6A;margin-bottom:10px}
table{width:100%;border-collapse:collapse}th,td{padding:7px 9px;border-bottom:1px solid #F0EBE5;text-align:left}th{font-size:10px;text-transform:uppercase;color:#7A6F6A}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:14px}@media(max-width:900px){.grid2{grid-template-columns:1fr}}
</style></head><body>
<div class="top"><div style="font-size:15px;font-weight:700">mAARifa — Audit &amp; Reversals</div>
<div class="nav"><a href="/admin">← Admin</a><a href="/">Engine</a><a href="/logout" style="color:#F0956A">Sign out</a></div></div>
<div class="wrap">
  <div class="grid2">
    <div class="card"><div class="ct">⤺ Reopen SODA Requests</div>
      <table><tr><th>Insured</th><th style="text-align:right">Premium</th><th>Status</th><th></th></tr>''' + srows + '''</table></div>
    <div class="card"><div class="ct">⤺ Recall Key-Scheme Decisions</div>
      <table><tr><th>Insured</th><th>Status</th><th></th></tr>''' + crows + '''</table></div>
  </div>
  <div class="card"><div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px"><div class="ct" style="margin:0">Governance Audit Trail</div><form method="POST" action="/admin/reset-data" onsubmit="return confirm('GO-LIVE RESET: permanently delete ALL quotes, approval requests, key-scheme cases, intel files and audit history? Users, providers, tenders, settings and rates are kept. This cannot be undone.')"><button style="background:#fff;color:#C0392B;border:1px solid #C0392B;border-radius:7px;padding:6px 13px;font-size:11px;font-weight:700;cursor:pointer">⚠ Reset Transactional Data (go-live)</button></form></div>
    <table><tr><th>When</th><th>Action</th><th>Actor</th><th>Entity</th><th>Detail</th></tr>''' + arows + '''</table></div>
</div></body></html>'''
