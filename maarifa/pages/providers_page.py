"""mAARifa — AAR Insurance Kenya | Health Intelligence Platform.
Module: pages.providers_page  (auto-split from monolithic app.py; bodies unchanged).
"""

import os, json, math, uuid, zipfile, html, smtplib, ssl, sqlite3, hashlib, datetime, random
import secrets, time, csv, io
from datetime import date, timedelta, datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from email.message import EmailMessage
import threading
import logging, logging.handlers

from maarifa.platform_admin import is_superadmin

def providers_page(providers, user, panel='', search='', county=''):
    counties = sorted(set(p.get('county','') for p in providers if p.get('county')))
    specs    = sorted(set(p.get('speciality','') for p in providers if p.get('speciality')))
    rows=''.join(f'''<tr>
        <td><span style="background:{'#EAF0FA' if p.get('panel')=='corporate' else '#F4EAF4'};color:{'#1A3A8A' if p.get('panel')=='corporate' else '#6A2A6A'};border-radius:4px;padding:1px 6px;font-size:10px">{p.get("panel","").title()}</span></td>
        <td>{html.escape(p.get("county",""))}</td>
        <td>{html.escape(p.get("name",""))}</td>
        <td><span style="background:#F0F4FF;color:#323E4F;border-radius:4px;padding:1px 5px;font-size:10px">{html.escape(p.get("speciality",""))}</span></td>
        <td>{html.escape(p.get("contacts",""))}</td>
        <td style="font-size:10.5px">{html.escape(p.get("location",""))}</td>
        {"<td><button onclick='editP(\""+p["id"]+"\","+json.dumps(p)+")' style='background:#ED7D31;color:#fff;border:0;border-radius:5px;padding:3px 8px;font-size:10.5px;cursor:pointer'>Edit</button> <button onclick='toggleP(\""+p["id"]+"\","+str(0 if p.get("active",1) else 1)+")' style='background:"+(  "#FFF0F0;color:#C0392B" if p.get("active",1) else "#E8F4E8;color:#2A6A2A")+";border:0;border-radius:5px;padding:3px 8px;font-size:10.5px;cursor:pointer'>"+(  "Deactivate" if p.get("active",1) else "Activate")+"</button></td>" if is_superadmin(user) else "<td></td>"}
    </tr>''' for p in providers)
    county_opts=''.join(f'<option value="{c}" {"selected" if c==county else ""}>{c}</option>' for c in counties)
    spec_counts={s:sum(1 for p in providers if p.get('speciality')==s) for s in specs[:10]}
    return f'''<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AAR BQE — Provider Panels</title>
<style>*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:'Segoe UI',system-ui,sans-serif;background:#F5F0EB;color:#231F20;font-size:13px}}
.top{{background:rgba(35,31,32,.97);color:#fff;padding:10px 24px;display:flex;align-items:center;justify-content:space-between;border-bottom:3px solid #ED7D31;position:sticky;top:0;z-index:50}}
.brand{{font-size:15px;font-weight:700}}.nav a{{color:#C0B8B3;text-decoration:none;font-size:12px;font-weight:600;margin-left:14px}}.nav a:hover{{color:#fff}}
.wrap{{max-width:1400px;margin:0 auto;padding:20px}}
.filters{{background:#fff;border:1px solid #E2D6CE;border-radius:12px;padding:14px 18px;margin-bottom:16px;display:flex;gap:12px;align-items:end;flex-wrap:wrap}}
.filters label{{display:block;font-size:10px;font-weight:700;text-transform:uppercase;color:#7A6F6A;margin-bottom:3px}}
.filters input,.filters select{{border:1px solid #E2D6CE;border-radius:8px;padding:7px 10px;font-size:12px}}
.abtn{{border:0;border-radius:8px;padding:8px 16px;font-size:12px;font-weight:700;cursor:pointer;background:#ED7D31;color:#fff}}
.card{{background:#fff;border:1px solid #E2D6CE;border-radius:12px;padding:18px;margin-bottom:16px;box-shadow:0 2px 8px rgba(35,31,32,.06)}}
table{{width:100%;border-collapse:collapse}}
th,td{{font-size:11.5px;padding:8px 9px;border-bottom:1px solid #E2D6CE;text-align:left}}
th{{background:#323E4F;color:#fff;font-weight:700;font-size:10.5px}}
tr:nth-child(even) td{{background:#FAF7F4}}tr:hover td{{background:#FFF4EC}}
.modal{{display:none;position:fixed;top:0;left:0;width:100%;height:100%;background:rgba(0,0,0,.5);z-index:1000;align-items:center;justify-content:center}}
.modal-box{{background:#fff;border-radius:16px;padding:24px;width:500px;max-width:95vw}}
.fg{{margin-bottom:12px}}.fg label{{display:block;font-size:10px;font-weight:700;text-transform:uppercase;color:#7A6F6A;margin-bottom:4px}}
.fg input,.fg select{{width:100%;border:1px solid #E2D6CE;border-radius:8px;padding:8px 10px;font-size:12px}}
</style></head><body>
<div class="top">
  <div><div class="brand">AAR BQE — Provider Panels</div></div>
  <div class="nav">
    <a href="/">← Engine</a><a href="/market">Intelligence</a>
    <a href="/providers/export?panel=corporate" style="color:#ED7D31">↓ Export Corporate</a>
    <a href="/providers/export?panel=micro" style="color:#ED7D31">↓ Export Micro</a>
    {"<a href='/admin'>⚙ Admin</a>" if is_superadmin(user) else ""}
    <a href="/logout" style="color:#F0956A">Sign out</a>
  </div>
</div>
<div class="wrap">
  <div class="filters">
    <div><label>Panel</label><select id="fPanel" onchange="filter()"><option value="">All Panels</option><option value="corporate" {"selected" if panel=="corporate" else ""}>Corporate</option><option value="micro" {"selected" if panel=="micro" else ""}>Micro / Flex</option></select></div>
    <div><label>County</label><select id="fCounty" onchange="filter()"><option value="">All Counties</option>{county_opts}</select></div>
    <div><label>Search</label><input id="fSearch" placeholder="Provider name, location..." value="{html.escape(search)}" onkeydown="if(event.key==='Enter')filter()"></div>
    <button class="abtn" onclick="filter()">Filter</button>
    {f'<button class="abtn" style="background:#323E4F" onclick="document.getElementById(\'addModal\').style.display=\'flex\'">+ Add Provider</button>' if is_superadmin(user) else ''}
  </div>
  <div class="card">
    <div style="font-size:10px;font-weight:800;text-transform:uppercase;letter-spacing:.6px;color:#7A6F6A;margin-bottom:14px">
      {len(providers)} providers shown
      {f"• <b style='color:#1A3A8A'>{sum(1 for p in providers if p.get('panel')=='corporate')}</b> Corporate" if not panel else ""}
      {f"• <b style='color:#6A2A6A'>{sum(1 for p in providers if p.get('panel')=='micro')}</b> Micro/Flex" if not panel else ""}
    </div>
    <div style="overflow-x:auto"><table>
      <tr><th>Panel</th><th>County</th><th>Provider Name</th><th>Speciality</th><th>Contacts</th><th>Location</th><th></th></tr>
      {rows or '<tr><td colspan="7" style="text-align:center;padding:24px;color:#9A8F89">No providers found. Try adjusting your filters.</td></tr>'}
    </table></div>
  </div>
</div>
<!-- Add Provider Modal -->
<div id="addModal" class="modal" style="display:none">
  <div class="modal-box">
    <div style="font-size:14px;font-weight:800;margin-bottom:16px">Add New Provider</div>
    <div class="fg"><label>Panel</label><select id="aPanel"><option value="corporate">Corporate</option><option value="micro">Micro/Flex</option></select></div>
    <div class="fg"><label>County</label><input id="aCounty" placeholder="e.g. Nairobi"></div>
    <div class="fg"><label>Provider Name *</label><input id="aName" placeholder="e.g. Nairobi Hospital"></div>
    <div class="fg"><label>Speciality</label><input id="aSpec" placeholder="e.g. IP, OP"></div>
    <div class="fg"><label>Provider Type</label><select id="aType"><option>Direct</option><option>Referral</option></select></div>
    <div class="fg"><label>Contacts</label><input id="aCont" placeholder="Phone number"></div>
    <div class="fg"><label>Location</label><input id="aLoc" placeholder="Address or area"></div>
    <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:16px">
      <button onclick="document.getElementById('addModal').style.display='none'" style="border:1px solid #E2D6CE;background:#fff;border-radius:8px;padding:8px 16px;cursor:pointer">Cancel</button>
      <button class="abtn" onclick="addProvider()">Add Provider</button>
    </div>
  </div>
</div>
<!-- Edit Provider Modal -->
<div id="editModal" class="modal" style="display:none">
  <div class="modal-box">
    <div style="font-size:14px;font-weight:800;margin-bottom:16px">Edit Provider</div>
    <input type="hidden" id="ePid">
    <div class="fg"><label>County</label><input id="eCounty"></div>
    <div class="fg"><label>Provider Name</label><input id="eName"></div>
    <div class="fg"><label>Speciality</label><input id="eSpec"></div>
    <div class="fg"><label>Provider Type</label><select id="eType"><option>Direct</option><option>Referral</option></select></div>
    <div class="fg"><label>Contacts</label><input id="eCont"></div>
    <div class="fg"><label>Location</label><input id="eLoc"></div>
    <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:16px">
      <button onclick="document.getElementById('editModal').style.display='none'" style="border:1px solid #E2D6CE;background:#fff;border-radius:8px;padding:8px 16px;cursor:pointer">Cancel</button>
      <button class="abtn" onclick="saveEdit()">Save Changes</button>
    </div>
  </div>
</div>
<script>
function filter(){{const p=document.getElementById('fPanel').value,c=document.getElementById('fCounty').value,s=document.getElementById('fSearch').value;
  location.href='/providers?panel='+encodeURIComponent(p)+'&county='+encodeURIComponent(c)+'&q='+encodeURIComponent(s);}}
async function addProvider(){{
  const data={{panel:document.getElementById('aPanel').value,county:document.getElementById('aCounty').value,
    name:document.getElementById('aName').value,speciality:document.getElementById('aSpec').value,
    provider_type:document.getElementById('aType').value,contacts:document.getElementById('aCont').value,
    location:document.getElementById('aLoc').value}};
  if(!data.name)return alert('Provider name required');
  await fetch('/api/provider/add',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(data)}});
  location.reload();
}}
function editP(id,p){{
  document.getElementById('ePid').value=id;document.getElementById('eCounty').value=p.county||'';
  document.getElementById('eName').value=p.name||'';document.getElementById('eSpec').value=p.speciality||'';
  document.getElementById('eType').value=p.provider_type||'Direct';document.getElementById('eCont').value=p.contacts||'';
  document.getElementById('eLoc').value=p.location||'';document.getElementById('editModal').style.display='flex';
}}
async function saveEdit(){{
  const id=document.getElementById('ePid').value;
  await fetch('/api/provider/'+id,{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{
    county:document.getElementById('eCounty').value,name:document.getElementById('eName').value,
    speciality:document.getElementById('eSpec').value,provider_type:document.getElementById('eType').value,
    contacts:document.getElementById('eCont').value,location:document.getElementById('eLoc').value
  }})}});
  location.reload();
}}
async function toggleP(id,active){{
  if(!confirm(active?'Activate this provider?':'Deactivate this provider?'))return;
  await fetch('/api/provider/'+id+'/toggle',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{active:!!active}})}});
  location.reload();
}}
</script></body></html>'''
