"""mAARifa — AAR Insurance Kenya | Health Intelligence Platform.
Module: pages.main_app  (auto-split from monolithic app.py; bodies unchanged).
"""

import os, json, math, uuid, zipfile, html, smtplib, ssl, sqlite3, hashlib, datetime, random
import secrets, time, csv, io
from datetime import date, timedelta, datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from email.message import EmailMessage
import threading
import logging, logging.handlers

from maarifa.constants import DASHBOARD_ROLES, ROLE_ACTUARIAL, ROLE_CEO, ROLE_CFO, ROLE_PRICING, ROLE_SALES, ROLE_SALES_LDR, ROLE_VIEWER
from maarifa.platform_admin import is_superadmin

def main_app_html(user):
    role         = user.get('role', 'sales')
    is_pricing   = (role == ROLE_PRICING)
    is_sales     = (role in (ROLE_SALES, ROLE_SALES_LDR))

    # Build nav links — ordered to mirror the pricing process flow:
    # Quote (this page) -> Approvals (>30M) -> Key Schemes (>80M) -> Dashboard -> Intelligence -> Providers -> Admin
    nav_links = []
    if role == ROLE_PRICING:
        nav_links.append('<a href="/soda-queue" style="color:#F0956A;font-size:12px;text-decoration:none;font-weight:700">⏳ Approvals</a>')
    elif role in (ROLE_SALES, ROLE_SALES_LDR):
        nav_links.append('<a href="/my-queue" style="color:#C0B8B3;font-size:12px;text-decoration:none;font-weight:600">📋 My Queue</a>')
    if role in (ROLE_PRICING, ROLE_ACTUARIAL, ROLE_CFO, ROLE_CEO, ROLE_VIEWER):
        nav_links.append('<a href="/cases" style="color:#C0B8B3;font-size:12px;text-decoration:none;font-weight:600">🏛 Key Schemes</a>')
    if role in DASHBOARD_ROLES:
        nav_links.append('<a href="/dashboard" style="color:#C0B8B3;font-size:12px;text-decoration:none;font-weight:600">📊 Dashboard</a>')
    if role in (ROLE_PRICING, ROLE_SALES_LDR, ROLE_CFO, ROLE_CEO):
        nav_links.append('<a href="/market" style="color:#C0B8B3;font-size:12px;text-decoration:none;font-weight:600">🌍 Intelligence</a>')
    nav_links.append('<a href="/providers" style="color:#C0B8B3;font-size:12px;text-decoration:none;font-weight:600">🏥 Providers</a>')
    # Saved quotations: search, view versions, load one back in to revise
    nav_links.append('<a href="/quotes" style="color:#C0B8B3;font-size:12px;text-decoration:none;font-weight:600">🗂 Quotations</a>')
    # Master data: benefits, bands and loadings, editable without code changes
    if role == ROLE_PRICING or is_superadmin(user):
        nav_links.append('<a href="/admin/master-data" style="color:#F0956A;font-size:12px;text-decoration:none;font-weight:700">🧰 Master Data</a>')
    if is_superadmin(user):
        nav_links.append('<a href="/admin" style="color:#F0956A;font-size:12px;text-decoration:none;font-weight:700">⚙ Admin</a>')
    nav_str = ''.join(nav_links)

    # Keep legacy vars for backward compat with HTML template below
    dashboard_link = next((l for l in nav_links if '/dashboard' in l), '')
    queue_link     = next((l for l in nav_links if 'queue' in l.lower()), '')

    return '''<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>mAARifa — AAR Insurance Kenya</title>
<style>
:root{--red:#E30613;--orange:#F0956A;--char:#231F20;--bg:#F5F0EB;--panel:#FFFFFF;--soft:#FBF8F5;--soft2:#FFF4EC;--line:#E2D6CE;--muted:#7A6F6A;--shadow:0 4px 24px rgba(35,31,32,.07)}
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:'Segoe UI',system-ui,sans-serif;background:var(--bg);color:var(--char);font-size:13px;line-height:1.5}
.topbar{position:sticky;top:0;z-index:50;background:rgba(35,31,32,.97);color:#fff;padding:10px 24px;display:flex;align-items:center;justify-content:space-between;border-bottom:3px solid var(--orange);backdrop-filter:blur(6px)}
.brand-name{font-size:15px;font-weight:700;letter-spacing:.3px}.brand-sub{font-size:11px;color:#C0B8B3;margin-top:1px}
.top-right{display:flex;gap:12px;align-items:center}
.user-chip{font-size:11.5px;color:#C0B8B3}
.top-actions{display:flex;gap:8px}
.btn{border:0;border-radius:8px;padding:8px 16px;font-size:12px;font-weight:700;cursor:pointer;transition:.15s;letter-spacing:.2px}
.btn-ghost{background:rgba(255,255,255,.12);color:#fff;border:1px solid rgba(255,255,255,.2)}.btn-ghost:hover{background:rgba(255,255,255,.2)}
.btn-red{background:var(--red);color:#fff}.btn-red:hover{filter:brightness(1.1)}
.btn-blocked{background:#999!important;cursor:not-allowed!important;filter:none!important}
.btn-logout{background:transparent;border:0;color:#9A8F89;font-size:12px;cursor:pointer;padding:4px 8px}.btn-logout:hover{color:#fff}
.layout{max-width:1700px;margin:0 auto;padding:16px;display:grid;grid-template-columns:1fr 380px;gap:16px;align-items:start}
.card{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:18px;box-shadow:var(--shadow);margin-bottom:14px}
.card-title{font-size:10px;font-weight:800;text-transform:uppercase;letter-spacing:.6px;color:var(--muted);margin-bottom:14px;display:flex;align-items:center;gap:6px}
.card-title .num{background:var(--orange);color:#fff;border-radius:6px;font-size:10px;font-weight:800;padding:2px 7px;letter-spacing:.2px}
.g2{display:grid;grid-template-columns:1fr 1fr;gap:10px}.g3{display:grid;grid-template-columns:1fr 1fr 1fr;gap:10px}
.g4{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}.g5{display:grid;grid-template-columns:repeat(5,1fr);gap:10px}
label.lbl{display:block;font-size:10px;font-weight:700;color:var(--muted);margin-bottom:4px;text-transform:uppercase;letter-spacing:.3px}
input[type=text],input[type=number],input[type=email],select{width:100%;border:1px solid var(--line);background:#fff;border-radius:8px;padding:8px 10px;font-size:12.5px;color:var(--char);outline:0;transition:.12s;-webkit-appearance:none}
input:focus,select:focus{border-color:var(--orange);box-shadow:0 0 0 3px rgba(240,149,106,.2)}
input::placeholder{color:#B8AFA9;font-size:12px}
.cat-shell{display:grid;grid-template-columns:180px 1fr;gap:14px;align-items:start}
.cat-nav{background:var(--soft);border:1px solid var(--line);border-radius:12px;padding:14px}
.pill-row{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}
.pill{border:1px solid var(--line);background:#fff;color:#6B6360;padding:6px 12px;border-radius:999px;font-size:11.5px;font-weight:700;cursor:pointer;transition:.12s;white-space:nowrap}
.pill.active{background:var(--red);color:#fff;border-color:var(--red)}.pill:hover:not(.active){background:var(--soft2);border-color:var(--orange)}
.tab-row{display:flex;gap:6px;margin-bottom:12px;flex-wrap:wrap}
.tab{border:1px solid var(--line);background:#fff;color:#6B6360;padding:6px 14px;border-radius:999px;font-size:11.5px;font-weight:700;cursor:pointer;transition:.12s}
.tab.active{background:var(--orange);color:var(--char);border-color:var(--orange)}.tab:hover:not(.active){border-color:var(--orange)}
.catpane{display:none}.catpane.on{display:block}.tabpane{display:none}.tabpane.on{display:block}
.sec{background:var(--soft);border:1px solid var(--line);border-radius:12px;padding:14px;margin-bottom:10px}
.sec-title{font-size:10px;font-weight:800;color:var(--red);text-transform:uppercase;letter-spacing:.5px;margin-bottom:10px}
.micro-note{background:#FFF4E8;border:1px solid #F5C8A0;border-radius:10px;padding:10px 12px;font-size:11.5px;color:#6B3A1A;margin-top:8px;display:none}
.pop-grid{display:grid;grid-template-columns:repeat(5,1fr);gap:7px}
.pop-grid input{text-align:right;padding:7px 8px;font-size:12px}
.live-chips{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}
.chip{background:#fff;border:1px solid var(--line);border-radius:999px;padding:6px 12px;font-size:11.5px}
.chip b{color:var(--red)}
.enh-grid{display:grid;grid-template-columns:repeat(2,1fr);gap:10px}
.enh-box{background:#fff;border:1px solid var(--line);border-radius:10px;padding:11px;min-width:0}
.enh-box label.lbl{margin-bottom:2px}
.enh-std{font-size:10.5px;color:#9E8F87;margin-bottom:7px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.enh-box select,.enh-box input[type=number]{font-size:11.5px}
.extra-ben-row select,.extra-ben-row input{font-size:11.5px}
.disabled{opacity:.45;pointer-events:none}
.side{position:sticky;top:72px;height:calc(100vh - 88px);overflow:auto}
.kpi-grid{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:12px}
.kpi{background:#fff;border:1px solid var(--line);border-radius:12px;padding:13px;box-shadow:var(--shadow)}
.kpi span{display:block;font-size:9.5px;font-weight:800;text-transform:uppercase;letter-spacing:.3px;color:var(--muted)}
.kpi b{display:block;font-size:22px;font-weight:700;line-height:1.15;margin-top:3px}
.stbl{width:100%;border-collapse:collapse}
.stbl th,.stbl td{font-size:11.5px;padding:7px 9px;border-bottom:1px solid var(--line);text-align:left}
.stbl th{background:var(--red);color:#fff;font-weight:700;font-size:10.5px;letter-spacing:.2px}
.stbl tr:nth-child(even) td{background:var(--soft)}.stbl tr.tot td{background:#EDE5DF!important;font-weight:800}
.num-r{text-align:right!important}
.soda-notice{display:none;border:1.5px solid #E8A040;background:#FFF7E6;color:#6B3C00;border-radius:10px;padding:12px 14px;margin-bottom:12px;font-size:12px;font-weight:600}
.soda-notice.show{display:block}.soda-notice strong{display:block;margin-bottom:3px;font-size:12.5px}
.soda-ok{border-color:#5A9A5A;background:#F0FAF0;color:#2A6A2A}
.empty-msg{font-size:11.5px;color:var(--muted);padding:10px;background:var(--soft);border:1px dashed var(--line);border-radius:8px}
.fnote{font-size:10.5px;color:var(--muted);margin-top:8px;line-height:1.45}
.search-panel{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:16px;margin-bottom:14px;box-shadow:var(--shadow)}
.search-row{display:flex;gap:8px;margin-bottom:10px}
.search-row input{flex:1}
.search-results{max-height:280px;overflow:auto}
.search-item{padding:10px 12px;border:1px solid var(--line);border-radius:10px;margin-bottom:6px;cursor:pointer;transition:.12s;background:#fff}
.search-item:hover{border-color:var(--orange);background:var(--soft2)}
.si-client{font-weight:700;font-size:13px;display:flex;gap:6px;align-items:center}
.si-meta{font-size:11px;color:var(--muted);margin-top:2px}
.si-user{font-size:10.5px;color:#9A8F89;margin-top:1px}
.si-ver{background:#EDF2FF;color:#2A3FAA;border-radius:4px;padding:1px 5px;font-size:10px;font-weight:700}
.si-status{border-radius:999px;padding:1px 8px;font-size:10px;font-weight:700}
.si-status.active{background:#E8F4E8;color:#2A6A2A}
.si-status.won{background:#E8F4E8;color:#1A5A1A}
.si-status.lost{background:#FFF0F0;color:#9A2020}
.rev-banner{display:none;background:#FFF8E8;border:1px solid #F5D070;border-radius:10px;padding:10px 14px;margin-bottom:12px;align-items:center;justify-content:space-between;font-size:12px;color:#6B4A00}
.rev-banner button{background:transparent;border:0;cursor:pointer;color:#9A7A30;font-size:18px;line-height:1}
@media(max-width:1200px){.layout{grid-template-columns:1fr}.side{position:static;height:auto}.g4,.g5{grid-template-columns:1fr 1fr}}
@media(max-width:700px){.layout{padding:10px}.g2,.g3,.g4,.g5,.cat-shell{grid-template-columns:1fr}.pop-grid{grid-template-columns:1fr 1fr}}
</style></head><body>
<div class="topbar">
  <div><div class="brand-name">mAARifa</div><div class="brand-sub">Pricing &amp; Underwriting &mdash; AAR Insurance Kenya</div></div>
  <div class="top-right">
    <span class="user-chip">''' + user['name'] + ''' &nbsp;&middot;&nbsp; ''' + role.replace('_',' ').title() + '''</span>
    ''' + nav_str + '''
    <div class="top-actions">
      <button class="btn btn-ghost" onclick="document.getElementById(\'searchPanel\').style.display=\'block\';document.getElementById(\'searchQ\').focus()">&#x1F4CB; Revise</button>
      <button class="btn btn-ghost" onclick="priceNow()">&#x21BB; Refresh</button>
      <button class="btn btn-ghost" onclick="newQuote()">&#x1F195; New Quote</button>
      <button class="btn btn-red" id="genBtn" onclick="downloadDocx()">&#x2B07; Generate Word Quote</button>
    </div>''' + ('''
    <button class="btn" style="background:#1A3A9A;color:#fff;margin-left:8px" onclick="openApprovalModal()">&#x1F4E4; Request Pricing Approval</button>''' if is_sales else '') + '''
    <form method="POST" action="/logout" style="display:inline"><button class="btn-logout" type="submit">Sign out</button></form>
  </div>
</div>
<div class="layout"><main>
<div class="rev-banner" id="revisionBanner">
  <span>&#x1F4CB; <b id="revisionNote"></b> &mdash; Adjust and generate a new version.</span>
  <button onclick="dismissRevision()">&#x00D7;</button>
</div>
<div class="search-panel" id="searchPanel" style="display:none">
  <div class="card-title">&#x1F50D; Load Previous Quotation for Revision</div>
  <div class="search-row">
    <input type="text" id="searchQ" placeholder="Type client or broker name and press Enter&hellip;" onkeydown="if(event.key===\'Enter\')searchQuotes()">
    <button class="btn btn-ghost" onclick="searchQuotes()">Search</button>
    <button class="btn btn-ghost" onclick="document.getElementById(\'searchPanel\').style.display=\'none\'">&#x2715;</button>
  </div>
  <div id="searchResults" class="search-results"></div>
</div>
<div class="card">
  <div class="card-title"><span class="num">1</span> Quote Details</div>
  <div class="g3" style="margin-bottom:10px">
    <div><label class="lbl">Client / Insured</label><input type="text" id="client" placeholder="e.g. Mavoko Water and Sewerage Company"></div>
    <div><label class="lbl">Broker / Intermediary</label><input type="text" id="broker" placeholder="e.g. MINET Insurance Brokers Ltd"></div>
    <div><label class="lbl">Industry</label><select id="industry" onchange="priceNow()"><option value="">Select industry&hellip;</option></select></div>
  </div>
  <div class="g3" style="margin-bottom:10px">
    <div><label class="lbl">Scheme / Reference Name</label><input type="text" id="scheme_name" placeholder="e.g. Staff Medical Scheme 2026/27"></div>
    <div><label class="lbl">Prepared By</label><input type="text" id="prepared_by" value="''' + user['name'] + '''" placeholder="Full name"></div>
    <div><label class="lbl">Job Title</label><input type="text" id="job_title" placeholder="e.g. Relationship Manager"></div>
  </div>
  <div class="g3">
    <div><label class="lbl">''' + ('Loading / Discount %' if is_pricing else 'Loading %') + '''</label>
      <input type="number" id="loading_pct" step="0.5" placeholder="''' + ('50&ndash;200 (pricing full range)' if is_pricing else '95&ndash;105 (max 5% discount)') + '''" oninput="priceNow()"></div>
  </div>
</div>
<div class="card">
  <div class="card-title"><span class="num">2</span> Categories &amp; Benefits</div>
  <div style="display:flex;align-items:center;gap:10px;margin-bottom:12px;flex-wrap:wrap;border-bottom:1px solid #E8E0D8;padding-bottom:10px">
    <span style="font-size:11px;font-weight:800;color:#52616f;letter-spacing:.08em;text-transform:uppercase">Pricing Options</span>
    <div id="optTabs" style="display:flex;gap:5px;flex-wrap:wrap"></div>
    <button onclick="addOption()" style="font-size:11px;padding:3px 10px;border-radius:8px;border:1px dashed #B0AABA;background:transparent;color:#52616f;cursor:pointer;font-weight:700" title="Add a new pricing option (different benefit combinations for the same population)">+ Option</button>
    <button onclick="removeOption()" id="btnRemoveOpt" style="font-size:11px;padding:3px 10px;border-radius:8px;border:1px dashed #E0B0B0;background:transparent;color:#A04040;cursor:pointer;font-weight:700;display:none" title="Remove current option">✕ Remove</button>
    <div style="margin-left:auto;display:flex;align-items:center;gap:6px">
      <label class="lbl" style="margin:0;font-size:10.5px">Categories</label>
      <select id="catCount" onchange="makeCats()" style="width:60px;font-size:12px">
        <option>1</option><option>2</option><option>3</option><option>4</option>
        <option>5</option><option>6</option><option>7</option><option>8</option>
      </select>
    </div>
  </div>
  <div class="cat-shell">
    <div class="cat-nav">
      <div class="pill-row" id="pills"></div>
    </div>
    <div>
      <div class="tab-row">
        <button class="tab active" onclick="setPane(\'benefits\',this)">Benefits</button>
        <button class="tab" onclick="setPane(\'membership\',this)">Membership Lives</button>
        <button class="tab" onclick="setPane(\'enhancements\',this)">Enhancements &amp; Copay</button>
      </div>
      <div id="cats"></div>
    </div>
  </div>
</div>
</main>
<aside class="side">
  <div class="soda-notice" id="sodaBox"><strong id="sodaTitle">&#x26A0; SODA Approval Required</strong><span id="sodaMsg"></span></div>
  <div class="kpi-grid">
    <div class="kpi"><span>Total Premium</span><b id="kGross">KES 0</b></div>
    <div class="kpi"><span>Total Lives</span><b id="kLives">0</b></div>
    <div class="kpi"><span>Total Families</span><b id="kFam">0</b></div>
    <div class="kpi"><span>Per Member</span><b id="kPM">KES 0</b></div>
  </div>
  <div class="card" style="margin-bottom:12px"><div class="card-title">Membership Summary</div><div id="popSum" class="empty-msg">Enter membership lives to see summary.</div></div>
  <div class="card"><div class="card-title">Premium Summary</div><div id="premSum" class="empty-msg">Select benefits and lives to see pricing.</div><div class="fnote" id="premNote" style="display:none">Enhancement premiums are embedded within the relevant major benefit.</div></div>
  <div class="card" style="margin-top:12px">
    <div class="card-title">Provider Panel</div>
    <div style="display:flex;flex-direction:column;gap:6px;margin-top:4px">
      <a href="/providers/export?panel=corporate" class="btn btn-ghost" style="text-align:center;font-size:11.5px;text-decoration:none;display:block;padding:7px">↓ Corporate Panel (CSV)</a>
      <a href="/providers/export?panel=micro" class="btn btn-ghost" style="text-align:center;font-size:11.5px;text-decoration:none;display:block;padding:7px">↓ Micro/Flex Panel (CSV)</a>
      <button class="btn btn-ghost" style="font-size:11.5px;padding:7px;border:1px solid #ED7D31;color:#ED7D31" onclick="openPanelCustomiser()">Customise for Client</button>
    </div>
  </div>
</aside></div>

<!-- Provider Panel Customiser — Side Drawer -->
<div id="panelDrawer" style="display:none;position:fixed;inset:0;z-index:200">
  <div onclick="closePanelDrawer()" style="position:absolute;inset:0;background:rgba(0,0,0,.4)"></div>
  <div style="position:absolute;right:0;top:0;bottom:0;width:520px;background:#fff;
    box-shadow:-4px 0 24px rgba(0,0,0,.15);display:flex;flex-direction:column;overflow:hidden">
    <!-- Header -->
    <div style="background:#323E4F;color:#fff;padding:16px 20px;display:flex;align-items:center;justify-content:space-between;flex-shrink:0">
      <div>
        <div style="font-size:14px;font-weight:700">Customise Provider Panel</div>
        <div style="font-size:11px;color:#C0B8B3;margin-top:2px">Select panel type then exclude providers not relevant to this client</div>
      </div>
      <button onclick="closePanelDrawer()" style="border:0;background:rgba(255,255,255,.15);color:#fff;border-radius:6px;padding:4px 10px;cursor:pointer;font-size:14px">✕</button>
    </div>
    <!-- Controls -->
    <div style="padding:14px 20px;border-bottom:1px solid #E2D6CE;flex-shrink:0">
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:10px">
        <div>
          <label style="font-size:10px;font-weight:700;text-transform:uppercase;color:#7A6F6A;display:block;margin-bottom:4px">Client Name (for file label)</label>
          <input id="pcClient" style="width:100%;border:1px solid #E2D6CE;border-radius:8px;padding:7px 10px;font-size:12px" placeholder="e.g. Kenya Power">
        </div>
        <div>
          <label style="font-size:10px;font-weight:700;text-transform:uppercase;color:#7A6F6A;display:block;margin-bottom:4px">Panel Type</label>
          <select id="pcPanel" onchange="loadPanelForCustomise()" style="width:100%;border:1px solid #E2D6CE;border-radius:8px;padding:7px 10px;font-size:12px">
            <option value="corporate">Corporate Panel</option>
            <option value="micro">Micro/Flex Panel</option>
          </select>
        </div>
      </div>
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px">
        <div>
          <label style="font-size:10px;font-weight:700;text-transform:uppercase;color:#7A6F6A;display:block;margin-bottom:4px">Filter by County</label>
          <input id="pcCounty" placeholder="All counties" oninput="filterPanelList()" style="width:100%;border:1px solid #E2D6CE;border-radius:8px;padding:7px 10px;font-size:12px">
        </div>
        <div>
          <label style="font-size:10px;font-weight:700;text-transform:uppercase;color:#7A6F6A;display:block;margin-bottom:4px">Search Provider</label>
          <input id="pcSearch" placeholder="Provider name..." oninput="filterPanelList()" style="width:100%;border:1px solid #E2D6CE;border-radius:8px;padding:7px 10px;font-size:12px">
        </div>
      </div>
      <div style="margin-top:10px;display:flex;align-items:center;justify-content:space-between;font-size:11.5px">
        <span style="color:#7A6F6A"><span id="pcCount" style="font-weight:700">0</span> providers shown &nbsp;|&nbsp; <span id="pcExcluded" style="color:#C0392B;font-weight:700">0</span> excluded</span>
        <button onclick="clearExclusions()" style="border:0;background:none;color:#ED7D31;cursor:pointer;font-size:11px;text-decoration:underline">Clear exclusions</button>
      </div>
    </div>
    <!-- List -->
    <div id="pcList" style="flex:1;overflow-y:auto;padding:8px 20px"></div>
    <!-- Footer -->
    <div style="padding:14px 20px;border-top:1px solid #E2D6CE;display:flex;gap:10px;flex-shrink:0">
      <button onclick="closePanelDrawer()" style="flex:1;border:1px solid #E2D6CE;background:#fff;border-radius:8px;padding:9px;font-size:12.5px;cursor:pointer">Cancel</button>
      <button onclick="downloadCustomPanel()" style="flex:2;background:#ED7D31;color:#fff;border:0;border-radius:8px;padding:9px;font-weight:700;font-size:12.5px;cursor:pointer">↓ Download Custom Panel</button>
    </div>
  </div>
</div>
<script>
const INDUSTRIES=__INDUSTRIES__;
const IS_PRICING=''' + ('true' if is_pricing else 'false') + ''';
const MAX_LOADING=IS_PRICING?200:105;
const MIN_LOADING=IS_PRICING?50:95;
const TIERS=['M+0','M+1','M+2','M+3','M+4','M+5','M+6','M+7','M+8','M+9'];
const IP_LIMITS=[0,200000,300000,500000,600000,750000,1000000,1500000,1750000,2000000,2500000,3000000,3500000,4000000,4500000,5000000,6000000,7000000,7500000,8000000,9000000,10000000];
const OP_LIMITS=[0,40000,50000,60000,75000,100000,150000,175000,200000,250000,300000];
const ANC_LIMITS=[0,5000,7500,10000,15000,20000,30000,40000,50000];
const MAT_LIMITS=[0,40000,50000,75000,100000,150000,200000,250000,300000];
const PE_LIMITS=[0,100000,150000,200000,250000,300000,500000,600000,650000,700000,750000,800000,1000000,1100000];
const RC_LIMITS=[0,10000,12000,13000,14000,15000,16000,18000,20000,25000,30000];
const CON_LIMITS=[0,50000,100000,150000,200000,250000,300000,400000,500000];
const LE_LIMITS=[0,20000,30000,50000,75000,100000,120000,150000,200000];
const STATE_KEY='bqe_state_v11';
let activeCat=0,activePane='benefits',lastResult=null;

function saveState(){try{const n=+document.getElementById('catCount').value;const state={catCount:n,client:document.getElementById('client').value,scheme_name:(document.getElementById('scheme_name')?document.getElementById('scheme_name').value:''),broker:document.getElementById('broker').value,industry:document.getElementById('industry').value,prepared_by:document.getElementById('prepared_by').value,job_title:document.getElementById('job_title').value,loading_pct:document.getElementById('loading_pct').value,activeCat,activePane,cats:[...Array(n)].map((_,i)=>({name:val('name'+i),prod:val('prod'+i),panel:val('panel'+i),restr:val('restr'+i),ip:val('ip'+i),op:val('op'+i),den:val('den'+i),opt:val('opt'+i),mat:val('mat'+i),denb:val('denb'+i),optb:val('optb'+i),matb:val('matb'+i),pee:val('pee'+i),rce:val('rce'+i),cone:val('cone'+i),lee:val('lee'+i),ct1:val('ct1'+i),co:val('co'+i),pop:TIERS.reduce((a,t)=>{a[t]=+(document.getElementById('pop'+i+'_'+t.replace('+','p'))||{}).value||0;return a},{})}))};localStorage.setItem(STATE_KEY,JSON.stringify(state));}catch(e){}}

function loadState(){try{const raw=localStorage.getItem(STATE_KEY);if(!raw)return false;const s=JSON.parse(raw);if(document.getElementById('scheme_name'))document.getElementById('scheme_name').value=s.scheme_name||'';
document.getElementById('client').value=s.client||'';document.getElementById('broker').value=s.broker||'';document.getElementById('industry').value=s.industry||'';document.getElementById('prepared_by').value=s.prepared_by||'';document.getElementById('job_title').value=s.job_title||'';document.getElementById('loading_pct').value=s.loading_pct||'';document.getElementById('catCount').value=s.catCount||1;activeCat=s.activeCat||0;activePane=s.activePane||'benefits';makeCats(false);(s.cats||[]).forEach((c,i)=>{const set=(id,v)=>{const el=document.getElementById(id);if(el)el.value=v||''};set('name'+i,c.name);set('prod'+i,c.prod);set('panel'+i,c.panel);set('restr'+i,c.restr);set('ip'+i,c.ip);set('op'+i,c.op);set('den'+i,c.den);set('opt'+i,c.opt);set('mat'+i,c.mat);set('denb'+i,c.denb);set('optb'+i,c.optb);set('matb'+i,c.matb);set('pee'+i,c.pee);set('rce'+i,c.rce);set('cone'+i,c.cone);set('lee'+i,c.lee);set('ct1'+i,c.ct1);set('co'+i,c.co);TIERS.forEach(t=>{const el=document.getElementById('pop'+i+'_'+t.replace('+','p'));if(el&&c.pop)el.value=c.pop[t]||0;});});return true;}catch(e){return false;}}

function stdPe(x){x=+x||0;if(x<1e6)return x*.5;if(x<2e6)return 5e5;if(x==2e6)return 6e5;if(x<5e6)return 5e5;if(x<7e6)return 65e4;if(x<1e7)return 75e4;return 11e5}
function stdRc(x){x=+x||0;if(x<1e6)return 1e4;if(x<2e6)return 14e3;if(x<5e6)return 15e3;if(x<7e6)return 16e3;if(x<1e7)return 2e4;return 25e3}
function stdCon(x){x=+x||0;if(x<1e6)return 1e5;if(x<2e6)return 15e4;if(x<5e6)return 2e5;if(x<1e7)return 25e4;return 3e5}
function stdLe(x){x=+x||0;if(x<=1e6)return 75e3;if(x<3e6)return 1e5;if(x<5e6)return 12e4;if(x<7e6)return 15e4;return 2e5}
function fmt(n){return Number(n||0).toLocaleString(undefined,{maximumFractionDigits:0})}
function money(n){return 'KES '+fmt(n)}
function sel(arr){return arr.map(x=>`<option value="${x}">${x?fmt(x):'Select&hellip;'}</option>`).join('')}
function selAbove(arr,base){return `<option value="${base}">Standard &mdash; ${fmt(base)}</option>`+arr.filter(x=>x>base).map(x=>`<option value="${x}">${fmt(x)}</option>`).join('')}
function val(id){return(document.getElementById(id)||{}).value||''}
function isMicro(i){return val('prod'+i)==='Micro'}

function catHTML(i){
  const tPop=TIERS.map(t=>`<div><label class="lbl">${t}</label><input type="number" id="pop${i}_${t.replace('+','p')}" min="0" placeholder="0" oninput="stats(${i});priceNow()"></div>`).join('');
  const enhInputs=(lblId,ctrlId,arr)=>IS_PRICING
    ?`<input type="number" id="${ctrlId}${i}" min="0" step="50000" placeholder="Enter amount" oninput="priceNow()" style="font-size:11.5px;width:100%">`
    :`<select id="${ctrlId}${i}" onchange="priceNow()">${sel(arr)}</select>`;
  const EXTRA_BENS=`<option value="">&#x2014; Select benefit &#x2014;</option><option value="Pre-existing / Chronic Conditions (enhanced limit)">Pre-existing / Chronic Conditions (enhanced limit)</option><option value="Organ Transplant">Organ Transplant</option><option value="Newly Diagnosed Chronic Illnesses">Newly Diagnosed Chronic Illnesses</option><option value="Psychiatric &amp; Psychological Illnesses">Psychiatric &amp; Psychological Illnesses</option><option value="Congenital Conditions">Congenital Conditions</option><option value="Neo-natal &amp; Prematurity">Neo-natal &amp; Prematurity</option><option value="First Ever Emergency Caesarean Section">First Ever Emergency Caesarean Section</option><option value="Maternity Related Complications">Maternity Related Complications</option><option value="Non-accidental Dental (Inpatient)">Non-accidental Dental (Inpatient)</option><option value="Non-accidental Optical (Inpatient)">Non-accidental Optical (Inpatient)</option><option value="External Prosthesis / Medical Appliances">External Prosthesis / Medical Appliances</option><option value="Last Expense (enhanced)">Last Expense (enhanced)</option><option value="Passive War / Terrorism / Political Violence">Passive War / Terrorism / Political Violence</option><option value="Post-Hospitalisation (28 days)">Post-Hospitalisation (28 days)</option><option value="Home Nursing">Home Nursing</option><option value="Overseas Treatment on Referral">Overseas Treatment on Referral</option><option value="Air Ticket &amp; Accommodation (Overseas Referral)">Air Ticket &amp; Accommodation (Overseas Referral)</option><option value="Renal Dialysis">Renal Dialysis</option><option value="Oncology / Cancer Treatment">Oncology / Cancer Treatment</option><option value="Spinal Injury">Spinal Injury</option><option value="HIV/ARV Treatment">HIV/ARV Treatment</option><option value="Physiotherapy (Outpatient)">Physiotherapy (Outpatient)</option><option value="Group Excess of Loss">Group Excess of Loss</option><option value="Wellness / Medical Check-ups">Wellness / Medical Check-ups</option><option value="Occupational Therapy">Occupational Therapy</option><option value="Dental &#8212; Orthodontics">Dental &#8212; Orthodontics</option><option value="Dental &#8212; Root Canal">Dental &#8212; Root Canal</option><option value="Dental &#8212; Dentures">Dental &#8212; Dentures</option><option value="Other (specify)">Other (specify)</option>`;
  const BASIS_OPTS=`<option>Per person p.a.</option><option>Per family p.a.</option><option>Sub-limit of IP</option><option>Sub-limit of OP</option><option>Included</option>`;
  const extraBensHTML=IS_PRICING?`
    <div class="sec">
      <div class="sec-title">Additional benefit enhancements (pricing team)</div>
      <div class="fnote" style="margin-bottom:10px">Select any benefit from the master schedule to add or override for this category.</div>
      ${[0,1,2].map(j=>`<div class="extra-ben-row g3" style="margin-bottom:8px">
        <div><select id="xb${j}_${i}" onchange="xbOther(${j},${i});priceNow()">${EXTRA_BENS}</select><input type="text" id="xbo${j}_${i}" placeholder="Type benefit name, e.g. IVF" style="display:none;width:100%;margin-top:5px" oninput="priceNow()"></div>
        <div><input type="text" id="xbv${j}_${i}" placeholder="e.g. 500,000 or Full IP Limit" oninput="priceNow()"></div>
        <div><select id="xbb${j}_${i}">${BASIS_OPTS}</select></div>
      </div>`).join('')}
    </div>`:'';
  return `<div class="catpane" id="cat${i}">
  <div class="tabpane benefits on">
    <div class="sec"><div class="sec-title">Category setup</div>
      <div class="g4" style="margin-bottom:10px">
        <div><label class="lbl">Category label</label><input type="text" id="name${i}" placeholder="e.g. Staff / Managers / Cat A" oninput="refreshNav();priceNow()"></div>
        <div><label class="lbl">Product type</label><select id="prod${i}" onchange="microToggle(${i});refreshEnhStd(${i});priceNow()"><option>Standard Corporate</option><option>Micro</option></select></div>
        <div id="panelWrap${i}"><label class="lbl">Provider panel</label><select id="panel${i}" onchange="priceNow()"><option>Open Panel</option><option>Restricted Panel</option></select></div>
        <div id="tierWrap${i}"><label class="lbl">Exclude Tier 1?</label><select id="restr${i}" onchange="priceNow()"><option value="false">No</option><option value="true">Yes</option></select></div>
      </div>
      <div id="microNote${i}" class="micro-note">
        Micro uses the Micro benefit schedule and rate tables. Tier 1 exclusion and sub-limit enhancements are not applicable. Copay remains active.
      </div>
      <div id="perpWrap${i}" style="margin-top:8px;padding:10px 12px;border-radius:10px;border:1px solid #C0CAEE;background:#F0F4FF;display:flex;align-items:center;gap:10px">
        <input type="checkbox" id="perp${i}" onchange="stats(${i});priceNow()" style="width:auto;cursor:pointer;accent-color:#323E4F">
        <div>
          <label for="perp${i}" id="perpLabel${i}" style="font-size:11.5px;font-weight:700;cursor:pointer;color:#1A2A6A">Per-person cover (M+0 rate × lives)</label>
          <div id="perpSub${i}" style="font-size:10.5px;color:#5A6A9A;margin-top:2px">When ticked: flat per-head premium using M+0 rate × total lives. Untick for standard family shared cover.</div>
        </div>
      </div>
    </div>
    <div class="sec"><div class="sec-title">Main benefits</div>
      <div class="g5">
        <div><label class="lbl">Inpatient limit</label><select id="ip${i}" onchange="refreshEnhStd(${i});microToggle(${i});priceNow()">${sel(IP_LIMITS)}</select></div>
        <div><label class="lbl">Outpatient limit</label><select id="op${i}" onchange="priceNow()">${sel(OP_LIMITS)}</select></div>
        <div><label class="lbl">Dental limit</label><select id="den${i}" onchange="priceNow()">${sel(ANC_LIMITS)}</select></div>
        <div><label class="lbl">Optical limit</label><select id="opt${i}" onchange="priceNow()">${sel(ANC_LIMITS)}</select></div>
        <div><label class="lbl">Maternity limit</label><select id="mat${i}" onchange="priceNow()">${sel(MAT_LIMITS)}</select></div>
      </div>
      <div class="g3" style="margin-top:10px" id="basisRow${i}">
        <div><label class="lbl">Dental basis</label><select id="denb${i}" onchange="priceNow()"><option>Standalone</option><option>In-Built</option></select></div>
        <div><label class="lbl">Optical basis</label><select id="optb${i}" onchange="priceNow()"><option>Standalone</option><option>In-Built</option></select></div>
        <div><label class="lbl">Maternity basis</label><select id="matb${i}" onchange="priceNow()"><option>In-built within IP</option><option>Standalone</option></select></div>
      </div>
    </div>
  </div>
  <div class="tabpane membership">
    <div class="sec"><div class="sec-title">Membership lives &mdash; enter by family tier</div>
      <div class="pop-grid">${tPop}</div>
      <div class="live-chips" style="margin-top:12px">
        <span class="chip">Employees / Families: <b id="fam${i}">0</b></span>
        <span class="chip">Total lives: <b id="liv${i}">0</b></span>
      </div>
    </div>
  </div>
  <div class="tabpane enhancements">
    <div class="sec" id="enhWrap${i}"><div class="sec-title">Sub-limit enhancements</div>
      <div class="enh-grid">
        <div class="enh-box"><label class="lbl">Pre-existing / Chronic</label><div class="enh-std" id="sPe${i}">Select IP limit first</div>${enhInputs('sPe','pee',PE_LIMITS)}</div>
        <div class="enh-box"><label class="lbl">Room charge / night</label><div class="enh-std" id="sRc${i}">Select IP limit first</div>${enhInputs('sRc','rce',RC_LIMITS)}</div>
        <div class="enh-box"><label class="lbl">Congenital</label><div class="enh-std" id="sCon${i}">Select IP limit first</div>${enhInputs('sCon','cone',CON_LIMITS)}</div>
        <div class="enh-box"><label class="lbl">Last expense</label><div class="enh-std" id="sLe${i}">Select IP limit first</div>${enhInputs('sLe','lee',LE_LIMITS)}</div>
      </div>
    </div>
    <div class="sec"><div class="sec-title">Outpatient copay (absolute KES amounts)</div>
      <div class="g2">
        <div><label class="lbl">Tier 1 provider copay</label><select id="ct1${i}" onchange="priceNow()"><option value="0">None</option><option>300</option><option>500</option><option>1000</option><option>1500</option></select></div>
        <div><label class="lbl">Other provider copay</label><select id="co${i}" onchange="priceNow()"><option value="0">None</option><option>300</option><option>500</option></select></div>
      </div>
      <div class="fnote" style="margin-top:8px">Copay affects outpatient premiums only. Amounts are in absolute KES per visit.</div>
    </div>
    ${extraBensHTML}
  </div>
</div>`;}

function refreshNav(){const n=+document.getElementById('catCount').value;document.getElementById('pills').innerHTML=[...Array(n)].map((_,i)=>`<button class="pill ${i===activeCat?'active':''}" onclick="showCat(${i})">${catName(i)}</button>`).join('');}
function catName(i){const el=document.getElementById('name'+i);return(el&&el.value.trim())||`Category ${i+1}`}
function showCat(i){activeCat=i;document.querySelectorAll('.catpane').forEach((el,j)=>el.classList.toggle('on',j===i));setPane(activePane);refreshNav();}
function setPane(pane,btn){activePane=pane;if(btn){document.querySelectorAll('.tab').forEach(x=>x.classList.remove('active'));btn.classList.add('active');}document.querySelectorAll('.catpane.on .tabpane').forEach(x=>x.classList.remove('on'));document.querySelectorAll('.catpane.on .'+pane).forEach(x=>x.classList.add('on'));}
function makeCats(doRefresh=true){const n=+document.getElementById('catCount').value;document.getElementById('cats').innerHTML=[...Array(n)].map((_,i)=>catHTML(i)).join('');activeCat=Math.min(activeCat,n-1);refreshNav();showCat(activeCat);[...Array(n)].forEach((_,i)=>{refreshEnhStd(i);microToggle(i);});if(doRefresh)priceNow();}

// ── Option management ─────────────────────────────────────────────────────────
let _options=[{name:'Option 1',state:{}}];
let _activeOpt=0;
function _renderOptTabs(){const ct=document.getElementById('optTabs');const rm=document.getElementById('btnRemoveOpt');if(!ct)return;ct.innerHTML=_options.map((o,i)=>`<button onclick="switchOption(${i})" style="font-size:11px;padding:3px 12px;border-radius:8px;border:1px solid ${i===_activeOpt?'#323E4F':'#D0CAC4'};background:${i===_activeOpt?'#323E4F':'transparent'};color:${i===_activeOpt?'white':'#52616f'};cursor:pointer;font-weight:800">${o.name}</button>`).join('');if(rm)rm.style.display=_options.length>1?'':'none';}
function _saveCurrentOptionState(){const n=+document.getElementById('catCount').value;const cats=[];for(let i=0;i<n;i++){cats.push(catPayload(i));}_options[_activeOpt].state={catCount:n,categories:cats};}
function _restoreOptionState(idx){const s=_options[idx].state||{};const cc=document.getElementById('catCount');if(cc&&s.catCount){cc.value=s.catCount;}makeCats(false);if(s.categories&&s.categories.length){s.categories.forEach((cat,i)=>{const setEl=(id,val)=>{const el=document.getElementById(id+i);if(el&&val!==undefined&&val!==null)el.value=val;};setEl('name',cat.name);setEl('prod',cat.product_type);setEl('panel',cat.panel);setEl('restr',cat.tier1_restricted?'true':'false');setEl('ip',cat.ip_limit||0);setEl('op',cat.op_limit||0);setEl('den',cat.den_limit||0);setEl('opt',cat.opt_limit||0);setEl('mat',cat.mat_limit||0);setEl('denb',cat.den_basis);setEl('optb',cat.opt_basis);setEl('matb',cat.mat_basis);setEl('pee',cat.pe_enh_limit||0);setEl('rce',cat.rc_enh_limit||0);setEl('cone',cat.con_enh_limit||0);setEl('lee',cat.le_enh_limit||0);setEl('ct1',cat.copay_tier1||0);setEl('co',cat.copay_other||0);const perp=document.getElementById('perp'+i);if(perp)perp.checked=!!cat.per_person;(cat.extra_benefits||[]).forEach((xb,j)=>{const sx=(id,v)=>{const el=document.getElementById(id+j+'_'+i);if(el&&v!==undefined&&v!==null)el.value=v;};const known=document.getElementById('xb'+j+'_'+i);const isKnown=known&&Array.from(known.options).some(o=>o.value===xb.benefit);if(isKnown){sx('xb',xb.benefit);}else{sx('xb','Other (specify)');sx('xbo',xb.benefit);const bx=document.getElementById('xbo'+j+'_'+i);if(bx)bx.style.display='block';}sx('xbv',xb.value);sx('xbb',xb.basis);});if(cat.population){Object.entries(cat.population).forEach(([t,v])=>{const el=document.getElementById('pop'+i+'_'+t.replace('+','p'));if(el)el.value=v||0;});}refreshEnhStd(i);microToggle(i);stats(i);});}}
function switchOption(idx){if(idx===_activeOpt)return;_saveCurrentOptionState();_activeOpt=idx;_renderOptTabs();_restoreOptionState(idx);priceNow();}
function addOption(){_saveCurrentOptionState();const newIdx=_options.length;_options.push({name:'Option '+(newIdx+1),state:{}});_activeOpt=newIdx;_renderOptTabs();document.getElementById('catCount').value=1;makeCats(false);priceNow();}
function removeOption(){if(_options.length<=1)return;_options.splice(_activeOpt,1);_activeOpt=Math.max(0,_activeOpt-1);_renderOptTabs();_restoreOptionState(_activeOpt);priceNow();}

function microToggle(i){const m=isMicro(i);['panelWrap','tierWrap','enhWrap'].forEach(p=>{const el=document.getElementById(p+i);if(!el)return;el.classList.toggle('disabled',m);});
  const mn=document.getElementById('microNote'+i);if(mn)mn.style.display=m?'block':'none';
  const pw=document.getElementById('perpWrap'+i);
  if(pw){pw.style.background=m?'#FFF8F0':'#F0F4FF';pw.style.borderColor=m?'#F5C8A0':'#C0CAEE';}
  const pl=document.getElementById('perpLabel'+i);
  if(pl){pl.style.color=m?'#6B3A1A':'#1A2A6A';}
  const ps=document.getElementById('perpSub'+i);
  if(ps){ps.style.color=m?'#9A7A5A':'#5A6A9A';}
  const cb=document.getElementById('perp'+i);
  if(cb)cb.style.accentColor=m?'#ED7D31':'#323E4F';
}
function refreshEnhStd(i){const ip=+(document.getElementById('ip'+i)||{}).value||0;const spe=stdPe(ip),src=stdRc(ip),scon=stdCon(ip),sle=stdLe(ip);[['sPe','pee',PE_LIMITS,spe,'KES '+fmt(spe)],['sRc','rce',RC_LIMITS,src,'KES '+fmt(src)+'/night'],['sCon','cone',CON_LIMITS,scon,'KES '+fmt(scon)],['sLe','lee',LE_LIMITS,sle,'KES '+fmt(sle)]].forEach(([lblId,ctrlId,arr,base,label])=>{const lbl=document.getElementById(lblId+i);if(lbl)lbl.textContent=ip?'Standard: '+label:'Select IP limit first';const ctrl=document.getElementById(ctrlId+i);if(!ctrl)return;if(ctrl.tagName==='SELECT'){const prev=+ctrl.value;ctrl.innerHTML=ip?selAbove(arr,base):'<option value="0">Select IP first</option>';if(ip&&prev>base&&arr.includes(prev))ctrl.value=prev;else ctrl.value=ip?base:0;}else{ctrl.placeholder=ip?'Standard: '+fmt(base)+' — enter to enhance':'Select IP limit first';if(!ctrl.value&&ip)ctrl.value=base;}});}
function stats(i){let f=0,l=0;TIERS.forEach((t,j)=>{const v=+(document.getElementById('pop'+i+'_'+t.replace('+','p'))||{}).value||0;f+=v;l+=v*(j+1);});const fEl=document.getElementById('fam'+i);const lEl=document.getElementById('liv'+i);if(fEl)fEl.textContent=fmt(f);if(lEl)lEl.textContent=fmt(l);}
function xbOther(j,i){const sel=document.getElementById('xb'+j+'_'+i);const box=document.getElementById('xbo'+j+'_'+i);if(!sel||!box)return;const on=(sel.value==='Other (specify)');box.style.display=on?'block':'none';if(!on)box.value='';}
function catPayload(i){const pop={};TIERS.forEach(t=>pop[t]=+(document.getElementById('pop'+i+'_'+t.replace('+','p'))||{}).value||0);const extraBenefits=[];if(IS_PRICING){for(let j=0;j<3;j++){let ben=val('xb'+j+'_'+i);const v=val('xbv'+j+'_'+i);const basis=val('xbb'+j+'_'+i);if(ben==='Other (specify)'){ben=(val('xbo'+j+'_'+i)||'').trim();}if(ben&&v)extraBenefits.push({benefit:ben,value:v,basis:basis});}}return{name:catName(i),product_type:val('prod'+i),panel:val('panel'+i),tier1_restricted:val('restr'+i)==='true',ip_limit:+val('ip'+i),op_limit:+val('op'+i),den_limit:+val('den'+i),opt_limit:+val('opt'+i),mat_limit:+val('mat'+i),den_basis:val('denb'+i),opt_basis:val('optb'+i),mat_basis:val('matb'+i),pe_enh_limit:+val('pee'+i),rc_enh_limit:+val('rce'+i),con_enh_limit:+val('cone'+i),le_enh_limit:+val('lee'+i),copay_tier1:+val('ct1'+i),copay_other:+val('co'+i),per_person:document.getElementById('perp'+i)?document.getElementById('perp'+i).checked:false,extra_benefits:extraBenefits,population:pop};}
function getPayload(){
  const n=+document.getElementById('catCount').value;
  const meta={client:document.getElementById('client').value,
    broker:document.getElementById('broker').value,
    scheme_name:(document.getElementById('scheme_name')?document.getElementById('scheme_name').value:document.getElementById('client').value),
    industry:document.getElementById('industry').value,
    prepared_by:document.getElementById('prepared_by').value,
    job_title:document.getElementById('job_title').value,
    loading_pct:document.getElementById('loading_pct').value};
  // Single option — read live DOM directly for instant reactivity
  if(_options.length===1){
    return{...meta,categories:[...Array(n)].map((_,i)=>catPayload(i))};
  }
  // Multi-option — save current option live state then collect all options
  _saveCurrentOptionState();
  return{...meta,options:_options.map(o=>({name:o.name,categories:(o.state.categories||[])}))};}

function render(r){lastResult=r;document.getElementById('kGross').textContent=(r.options&&r.options.length>1)?'See options below':money(r.gross);document.getElementById('kLives').textContent=fmt(r.total_lives);document.getElementById('kFam').textContent=fmt(r.total_families);document.getElementById('kPM').textContent=money(r.per_member);
const sodaBox=document.getElementById('sodaBox'),sodaMsg=document.getElementById('sodaMsg'),sodaTitle=document.getElementById('sodaTitle'),genBtn=document.getElementById('genBtn');
if(r.soda_breach){sodaBox.classList.add('show');if(IS_PRICING){sodaBox.classList.add('soda-ok');sodaTitle.textContent='Pricing override active';sodaMsg.textContent='SODA limit does not restrict Pricing users.';genBtn.disabled=false;genBtn.classList.remove('btn-blocked');}else{sodaBox.classList.remove('soda-ok');sodaTitle.textContent='SODA Approval Required';sodaMsg.textContent=r.approval_notice;genBtn.disabled=true;genBtn.classList.add('btn-blocked');}}else{sodaBox.classList.remove('show');genBtn.disabled=false;genBtn.classList.remove('btn-blocked');}
const popSum=document.getElementById('popSum');if(!r.categories||!r.categories.length||!r.total_families){popSum.className='empty-msg';popSum.innerHTML='Enter membership lives to see summary.';}else{popSum.className='';popSum.innerHTML=`<table class="stbl"><tr><th>Category</th><th class="num-r">Families</th><th class="num-r">Lives</th></tr>${r.categories.map(c=>`<tr><td>${c.name}</td><td class="num-r">${fmt(c.families)}</td><td class="num-r">${fmt(c.lives)}</td></tr>`).join('')}<tr class="tot"><td>Total</td><td class="num-r">${fmt(r.total_families)}</td><td class="num-r">${fmt(r.total_lives)}</td></tr></table>`;}
const premSum=document.getElementById('premSum'),premNote=document.getElementById('premNote');
const _premTable=(rr)=>{const t=rr.totals||{};const rows=[['Inpatient',t.ip||0],['Outpatient',t.op||0],['Dental',t.den||0],['Optical',t.opt||0],['Maternity',t.mat||0],['Training Levy',rr.levy||0],['P.H.C.F',rr.phcf||0],['Stamp Duty',rr.stamp||0]].filter(x=>x[1]>0);if(!rows.length)return '';return `<table class="stbl"><tr><th>Benefit</th><th class="num-r">KES</th></tr>${rows.map(x=>`<tr><td>${x[0]}</td><td class="num-r">${fmt(x[1])}</td></tr>`).join('')}<tr class="tot"><td>Total Premium</td><td class="num-r">${fmt(rr.gross||0)}</td></tr></table>`;};
if(r.options&&r.options.length>1){const html=r.options.map((o,i)=>{const tbl=_premTable(o);return tbl?`<div style="font-weight:800;font-size:11.5px;color:#1A2A6A;margin:8px 0 3px">${o.option_name||('Option '+(i+1))}</div>${tbl}`:'';}).join('');if(!html){premSum.className='empty-msg';premSum.innerHTML='Select benefits and lives to see pricing.';premNote.style.display='none';}else{premSum.className='';premSum.innerHTML=html;premNote.style.display='block';}}else{const tbl=_premTable(r);if(!tbl){premSum.className='empty-msg';premSum.innerHTML='Select benefits and lives to see pricing.';premNote.style.display='none';}else{premSum.className='';premSum.innerHTML=tbl;premNote.style.display='block';}}}

async function downloadDocx(){try{const res=await fetch('/api/generate-docx',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(getPayload())});const ct=res.headers.get('Content-Type')||'';if(ct.includes('application/json')){const data=await res.json();if(data.blocked){alert(data.message);return;}}const blob=await res.blob();const url=URL.createObjectURL(blob);const cd=res.headers.get('Content-Disposition')||'';let fname='';const m=cd.match(/filename="?([^"]+)"?/i);if(m){fname=m[1];}else{const cl=(document.getElementById('client').value||'Quotation').trim().replace(/[^a-zA-Z0-9 _-]/g,'_');fname='AAR_'+cl+'.docx';}const a=document.createElement('a');a.href=url;a.download=fname;a.click();URL.revokeObjectURL(url);try{localStorage.removeItem(STATE_KEY);}catch(_e){}const gb=document.getElementById('genBtn');if(gb){gb.textContent='Generated - loading new quote...';}setTimeout(function(){location.href=location.pathname;},1300);}catch(e){alert('Error generating quotation. Please try again.');console.error(e);}}

async function priceNow(){
  const n=+document.getElementById('catCount').value;
  [...Array(n)].forEach((_,i)=>{refreshEnhStd(i);stats(i);microToggle(i);});
  const lpEl=document.getElementById('loading_pct');
  if(lpEl&&lpEl.value!==''){const v=parseFloat(lpEl.value);if(v<MIN_LOADING)lpEl.value=MIN_LOADING;if(v>MAX_LOADING)lpEl.value=MAX_LOADING;}
  saveState();
  const refBtn=document.querySelector('[onclick="priceNow()"]');
  if(refBtn){refBtn.disabled=true;refBtn.textContent='Calculating...';}
  const premSum=document.getElementById('premSum');
  try{
    const res=await fetch('/api/price',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(getPayload())});
    const ct=res.headers.get('Content-Type')||'';
    if(!res.ok){
      const txt=await res.text();console.error('Price API error:',res.status,txt);
      if(premSum){premSum.className='empty-msg';premSum.innerHTML='Pricing failed ('+res.status+'). Please Refresh, or contact Pricing Admin.';}
      return;
    }
    if(!ct.includes('application/json')){
      const txt=await res.text();console.error('Price API non-JSON:',txt);
      if(premSum){premSum.className='empty-msg';premSum.innerHTML='Pricing returned an invalid response. Contact Pricing Admin.';}
      return;
    }
    const data=await res.json();
    if(data.error){
      console.error('Pricing error:',data);
      if(premSum){premSum.className='empty-msg';premSum.innerHTML=data.message||data.error;}
      return;
    }
    render(data);
  }catch(e){
    console.error('priceNow error:',e);
    if(premSum){premSum.className='empty-msg';premSum.innerHTML='Pricing calculation failed: '+e.message;}
  }finally{
    if(refBtn){refBtn.disabled=false;refBtn.textContent='\u21BB Refresh';}
  }
}

async function searchQuotes(){const q=document.getElementById('searchQ').value.trim();if(!q)return;const res=await fetch('/api/search-quotes',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({query:q})});const data=await res.json();const list=document.getElementById('searchResults');if(!data.results||!data.results.length){list.innerHTML='<div class="empty-msg">No quotes found.</div>';return;}list.innerHTML=data.results.map(r=>`<div class="search-item" onclick='loadQuote(${JSON.stringify(JSON.stringify(r))})'><div class="si-client">${r.client||'&#x2014;'} <span class="si-ver">v${r.version||1}</span> <span class="si-status ${r.status||'active'}">${r.status||'active'}</span></div><div class="si-meta">${r.broker||'&#x2014;'} &middot; ${r.industry||'&#x2014;'} &middot; KES ${Number(r.gross_premium||0).toLocaleString()} &middot; ${(r.created_at||'').slice(0,10)}</div><div class="si-user">By ${r.user_name||'&#x2014;'} &middot; ${r.total_lives||0} lives</div></div>`).join('');}

function loadQuote(rJson){try{const r=JSON.parse(rJson);if(!r.payload_json)return;const payload=JSON.parse(r.payload_json);document.getElementById('client').value=payload.client||'';document.getElementById('broker').value=payload.broker||'';document.getElementById('industry').value=payload.industry||'';document.getElementById('prepared_by').value=payload.prepared_by||'';document.getElementById('job_title').value=payload.job_title||'';document.getElementById('loading_pct').value=payload.loading_pct||'';const cats=payload.categories||[];document.getElementById('catCount').value=cats.length;makeCats(false);cats.forEach((c,i)=>{const set=(id,v)=>{const el=document.getElementById(id);if(el)el.value=v||'';};set('name'+i,c.name);set('prod'+i,c.product_type);set('panel'+i,c.panel);set('restr'+i,c.tier1_restricted?'true':'false');set('ip'+i,c.ip_limit);set('op'+i,c.op_limit);set('den'+i,c.den_limit);set('opt'+i,c.opt_limit);set('mat'+i,c.mat_limit);set('denb'+i,c.den_basis);set('optb'+i,c.opt_basis);set('matb'+i,c.mat_basis);set('pee'+i,c.pe_enh_limit);set('rce'+i,c.rc_enh_limit);set('cone'+i,c.con_enh_limit);set('lee'+i,c.le_enh_limit);set('ct1'+i,c.copay_tier1);set('co'+i,c.copay_other);TIERS.forEach(t=>{const el=document.getElementById('pop'+i+'_'+t.replace('+','p'));if(el)el.value=(c.population||{})[t]||0;});refreshEnhStd(i);microToggle(i);stats(i);});document.getElementById('searchPanel').style.display='none';document.getElementById('revisionNote').textContent=`Revision of: ${r.client} v${r.version||1} (${(r.created_at||'').slice(0,10)})`;document.getElementById('revisionBanner').style.display='flex';priceNow();}catch(e){console.error('Load quote error',e);}}

function dismissRevision(){document.getElementById('revisionBanner').style.display='none';document.getElementById('revisionNote').textContent='';}

function newQuote(){if(confirm('Start a NEW blank quotation? This clears the current form. Make sure you have generated or saved anything you need first.')){try{localStorage.removeItem(STATE_KEY);}catch(e){}location.href=location.pathname;}}
function init(){_renderOptTabs();const ind=document.getElementById('industry');INDUSTRIES.forEach(x=>ind.insertAdjacentHTML('beforeend',`<option>${x}</option>`));const restored=loadState();if(!restored){makeCats(true);}else{[...Array(+document.getElementById('catCount').value)].forEach((_,i)=>{refreshEnhStd(i);microToggle(i);stats(i);});showCat(activeCat);setPane(activePane);priceNow();}}

// ── Provider Panel Customiser ────────────────────────────────────────────
let _panelData=[];let _excluded=new Set();
function openPanelCustomiser(){
  document.getElementById('panelDrawer').style.display='block';
  document.getElementById('pcClient').value=document.getElementById('client').value||'';
  loadPanelForCustomise();
}
function closePanelDrawer(){
  document.getElementById('panelDrawer').style.display='none';
}
async function loadPanelForCustomise(){
  const panel=document.getElementById('pcPanel').value;
  const r=await fetch('/providers?panel='+panel+'&q=&county=',{headers:{'X-Fetch':'json'}});
  // Fall back: fetch providers via API
  const res=await fetch('/api/providers?panel='+panel);
  if(res.ok){const d=await res.json();_panelData=d;renderPanelList();}
  else{document.getElementById('pcList').innerHTML='<div style="padding:16px;color:#9A8F89;font-size:12px">Unable to load providers. Try again.</div>';}
}
function filterPanelList(){renderPanelList();}
function renderPanelList(){
  const county=(document.getElementById('pcCounty').value||'').toLowerCase();
  const search=(document.getElementById('pcSearch').value||'').toLowerCase();
  const filtered=_panelData.filter(p=>
    (!county||p.county.toLowerCase().includes(county))&&
    (!search||p.name.toLowerCase().includes(search)||p.location.toLowerCase().includes(search))
  );
  document.getElementById('pcCount').textContent=filtered.length;
  document.getElementById('pcExcluded').textContent=_excluded.size;
  document.getElementById('pcList').innerHTML=filtered.map(p=>`
    <div style="display:flex;align-items:center;padding:7px 10px;border-bottom:1px solid #F0EBE5;gap:10px;font-size:11.5px;${_excluded.has(p.id)?'background:#FFF0F0;':''}">
      <input type="checkbox" ${_excluded.has(p.id)?'':'checked'} onchange="toggleProv('${p.id}')" style="accent-color:#ED7D31">
      <div style="flex:1"><b>${p.name}</b><span style="color:#9A8F89;margin-left:8px">${p.county}</span></div>
      <span style="color:#7A6F6A;font-size:10.5px">${p.speciality||''}</span>
    </div>`).join('');
}
function toggleProv(id){if(_excluded.has(id))_excluded.delete(id);else _excluded.add(id);renderPanelList();}
function clearExclusions(){_excluded.clear();renderPanelList();}
async function downloadCustomPanel(){
  const btn=event.currentTarget||document.querySelector('[onclick="downloadCustomPanel()"]');
  const orig=btn?btn.textContent:'';
  if(btn){btn.disabled=true;btn.textContent='Downloading...';}
  try{
    const client=document.getElementById('pcClient').value.trim();
    const panel=document.getElementById('pcPanel').value;
    const body=JSON.stringify({panel,client,exclude_ids:[..._excluded]});
    const r=await fetch('/providers/export-custom',{method:'POST',headers:{'Content-Type':'application/json'},body});
    if(!r.ok){alert('Download failed: '+r.status+' '+r.statusText);return;}
    const blob=await r.blob();
    const url=URL.createObjectURL(blob);
    const a=document.createElement('a');
    a.href=url;a.download=`AAR_Panel_${client||'Custom'}_${panel}.xlsx`;a.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  }catch(e){
    alert('Download error: '+e.message);
  }finally{
    if(btn){btn.disabled=false;btn.textContent=orig;}
  }
}
init();
function openApprovalModal(){const c=(document.getElementById('client').value||'').trim();if(!c){alert('Enter the Client / Insured name first.');return;}document.getElementById('apClient').textContent=c;document.getElementById('apModal').style.display='flex';}
function closeApprovalModal(){document.getElementById('apModal').style.display='none';document.getElementById('apMsg').textContent='';}
async function submitApproval(){
  const just=document.getElementById('apJust').value.trim();
  const type=document.getElementById('apType').value;
  const msg=document.getElementById('apMsg');
  if(!just){msg.style.color='#C0392B';msg.textContent='A short justification is required.';return;}
  const btn=document.getElementById('apSubmit');btn.disabled=true;btn.textContent='Submitting...';msg.style.color='#7A6F6A';msg.textContent='Submitting request...';
  try{
    const res=await fetch('/api/request-approval',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({payload:getPayload(),request_type:type,justification:just})});
    const d=await res.json();
    if(!res.ok||d.error){msg.style.color='#C0392B';msg.textContent=d.message||d.error||'Request failed.';btn.disabled=false;btn.textContent='Submit Request';return;}
    const files=document.getElementById('apFiles').files;
    if(files&&files.length){msg.textContent='Uploading intel...';const fd=new FormData();for(const f of files)fd.append('files',f);try{await fetch('/api/soda-upload/'+d.queue_id,{method:'POST',body:fd});}catch(e){console.error('intel upload',e);}}
    msg.style.color='#2A6A2A';msg.textContent='✓ Request submitted to Pricing. Track it in My Queue.';
    btn.textContent='Submitted';setTimeout(()=>{location.href='/my-queue';},1200);
  }catch(e){msg.style.color='#C0392B';msg.textContent='Error: '+e.message;btn.disabled=false;btn.textContent='Submit Request';}
}
</script>''' + ('''
<div id="apModal" style="display:none;position:fixed;inset:0;background:rgba(0,0,0,.45);z-index:1000;align-items:center;justify-content:center">
  <div style="background:#fff;border-radius:14px;padding:22px;width:min(540px,92vw);box-shadow:0 12px 40px rgba(0,0,0,.3)">
    <div style="font-size:15px;font-weight:800;margin-bottom:4px">Request Pricing Approval</div>
    <div style="font-size:12px;color:#7A6F6A;margin-bottom:14px">For <b id="apClient"></b>. Use this for a discount, special benefits, or a SODA breach &mdash; any time you need Pricing sign-off.</div>
    <label style="font-size:10px;font-weight:800;text-transform:uppercase;color:#7A6F6A;display:block;margin-bottom:3px">Reason for request</label>
    <select id="apType" style="width:100%;border:1px solid #E2D6CE;border-radius:8px;padding:9px;font-size:12px;margin-bottom:12px">
      <option value="Discount Request">Discount request</option>
      <option value="Benefit Enhancement">Special / enhanced benefits</option>
      <option value="SODA Approval">SODA breach (&gt;30M authority)</option>
      <option value="Special Request">Other</option>
    </select>
    <label style="font-size:10px;font-weight:800;text-transform:uppercase;color:#7A6F6A;display:block;margin-bottom:3px">Justification *</label>
    <textarea id="apJust" placeholder="Why is this discount / benefit warranted? Competitor pricing, broker pressure, renewal retention, client relationship, etc." style="width:100%;border:1px solid #E2D6CE;border-radius:8px;padding:10px;font-size:12px;min-height:84px;resize:vertical;margin-bottom:12px"></textarea>
    <label style="font-size:10px;font-weight:800;text-transform:uppercase;color:#7A6F6A;display:block;margin-bottom:3px">Supporting intel (optional)</label>
    <input type="file" id="apFiles" multiple style="width:100%;margin-bottom:4px">
    <div style="font-size:10.5px;color:#9A8F89;margin-bottom:12px">Any format &mdash; PDF, Word, Excel, PowerPoint, images. Not required.</div>
    <div id="apMsg" style="font-size:12px;min-height:18px;margin-bottom:10px"></div>
    <div style="display:flex;gap:10px;justify-content:flex-end">
      <button onclick="closeApprovalModal()" style="background:#fff;border:1px solid #E2D6CE;border-radius:8px;padding:9px 16px;font-size:12px;font-weight:700;cursor:pointer">Cancel</button>
      <button id="apSubmit" onclick="submitApproval()" style="background:#1A3A9A;color:#fff;border:0;border-radius:8px;padding:9px 18px;font-size:12px;font-weight:700;cursor:pointer">Submit Request</button>
    </div>
  </div>
</div>''' if is_sales else '') + '''
</body></html>'''
