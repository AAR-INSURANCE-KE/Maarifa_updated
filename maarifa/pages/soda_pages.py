"""mAARifa — AAR Insurance Kenya | Health Intelligence Platform.
Module: pages.soda_pages  (auto-split from monolithic app.py; bodies unchanged).
"""

import os, json, math, uuid, zipfile, html, smtplib, ssl, sqlite3, hashlib, datetime, random
import secrets, time, csv, io
from datetime import date, timedelta, datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from email.message import EmailMessage
import threading
import logging, logging.handlers

from maarifa.config import APP_VERSION
from maarifa.quotes import get_soda_intel_files

def soda_queue_page(queue, user):
    STATUS_COLOR = {'pending':'#E8A040:#FFF8E8','approved':'#2A6A2A:#E8F4E8','rejected':'#C0392B:#FFF0F0'}
    REQ_LABELS   = {'SODA Approval':'🔴 SODA','Discount Request':'🟡 Discount','Benefit Enhancement':'🟠 Enhancement','Special Request':'🔵 Special'}
    rows = ''
    for q in queue:
        status  = q.get('status','pending')
        cs      = STATUS_COLOR.get(status,'#888:#fff').split(':')
        fg,bg   = cs[0], cs[1]
        req_lbl = REQ_LABELS.get(q.get('request_type','SODA Approval'), q.get('request_type','SODA Approval'))
        rev_lbl = '🔄 Revision' if q.get('is_revision') else '🆕 Initial'
        intel   = get_soda_intel_files(q['id'])
        intel_html = ''.join(
            '<a href="/soda-download/'+f["id"]+'" style="font-size:10px;color:#ED7D31;margin-right:6px;display:block">📎 '+html.escape(f["filename"])+'</a>'
            for f in intel) if intel else ''
        action_html = ''
        if status == 'pending':
            qid = q['id']
            action_html = (
                '<button class="abtn approve" onclick="act(\''+qid+'\',\'approve\')">✓ Approve</button>'
                '<button class="abtn reject" onclick="act(\''+qid+'\',\'reject\')">✕ Reject</button>'
            )
        elif q.get('actioned_by'):
            action_html = '<div style="font-size:10.5px;color:#7A6F6A">By: '+html.escape(q.get('actioned_by',''))+' '+str(q.get('actioned_at',''))[:10]+'</div>'
        tat_color = '#C0392B' if ('open' in (q.get('tat_display') or '') and 
                    (lambda s: float(s.split('h')[0]) > 24 if s and 'h' in s else False)(q.get('tat_display',''))) else '#2A6A2A'
        rows += ('<tr>'
            +'<td><div style="font-weight:700;font-size:12.5px">'+html.escape(q.get('client') or '—')+'</div>'
            +'<div style="font-size:10.5px;color:#7A6F6A">'+html.escape(q.get('broker') or '—')+'</div></td>'
            +'<td>'+html.escape(q.get('user_name') or '—')+'</td>'
            +'<td><span style="background:#EDF2FF;color:#1A3A8A;border-radius:4px;padding:1px 6px;font-size:10.5px;font-weight:700">'+rev_lbl+'</span><br>'
            +'<span style="background:#FFF4EC;color:#7A3A00;border-radius:4px;padding:1px 6px;font-size:10.5px;font-weight:700;margin-top:3px;display:inline-block">'+req_lbl+'</span></td>'
            +'<td class="nr"><b>KES '+f'{int(q.get("gross_premium",0)):,}'+'</b></td>'
            +'<td style="text-align:center"><span style="background:'+bg+';color:'+fg+';border-radius:999px;padding:2px 9px;font-size:10.5px;font-weight:700">'+status.upper()+'</span></td>'
            +'<td><span style="color:'+tat_color+';font-weight:700;font-size:11px">'+str(q.get('tat_display','—'))+'</span></td>'
            +'<td>'+(intel_html or '<span style="font-size:10.5px;color:#B8AFA9">None</span>')
            +'<div style="margin-top:6px"><span style="font-size:10px;color:#ED7D31;cursor:pointer" onclick="showUpload(\''+q['id']+'\')">+ Upload Intel</span></div></td>'
            +'<td style="white-space:nowrap">'+action_html+'</td>'
            +'</tr>')
    if not rows:
        rows = '<tr><td colspan="8" style="text-align:center;padding:24px;color:#7A6F6A">No approval requests.</td></tr>'
    total   = len(queue)
    pending = sum(1 for q in queue if q.get('status')=='pending')
    approved= sum(1 for q in queue if q.get('status')=='approved')
    rejected= sum(1 for q in queue if q.get('status')=='rejected')
    tats    = [q['tat_hours'] for q in queue if q.get('tat_hours')]
    avg_tat = f'{sum(tats)/len(tats):.1f}h' if tats else '—'
    return (
        '<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>mAARifa — Approval Queue</title>'
        '<style>'
        '*{box-sizing:border-box;margin:0;padding:0}'
        'body{font-family:"Segoe UI",system-ui,sans-serif;background:#F5F0EB;color:#231F20;font-size:13px}'
        '.top{background:rgba(35,31,32,.97);color:#fff;padding:10px 24px;display:flex;align-items:center;justify-content:space-between;border-bottom:3px solid #F0956A;position:sticky;top:0;z-index:50}'
        '.brand{font-size:15px;font-weight:700}.sub{font-size:11px;color:#C0B8B3}'
        '.nav a{color:#C0B8B3;text-decoration:none;font-size:12px;font-weight:600;margin-left:14px}.nav a:hover{color:#fff}'
        '.wrap{max-width:1400px;margin:20px auto;padding:0 16px}'
        '.kpi-row{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-bottom:16px}'
        '.kpi{background:#fff;border:1px solid #E2D6CE;border-radius:12px;padding:14px}'
        '.kpi span{display:block;font-size:9.5px;font-weight:800;text-transform:uppercase;color:#7A6F6A}'
        '.kpi b{display:block;font-size:22px;font-weight:700;margin-top:4px}'
        '.card{background:#fff;border:1px solid #E2D6CE;border-radius:12px;padding:18px;box-shadow:0 2px 12px rgba(35,31,32,.06)}'
        '.ttl{font-size:10px;font-weight:800;text-transform:uppercase;letter-spacing:.6px;color:#7A6F6A;margin-bottom:14px}'
        'table{width:100%;border-collapse:collapse}'
        'th,td{font-size:11.5px;padding:9px 10px;border-bottom:1px solid #E2D6CE;text-align:left;vertical-align:top}'
        'th{background:#323E4F;color:#fff;font-weight:700;font-size:10.5px}'
        'tr:nth-child(even) td{background:#FAF7F4}tr:hover td{background:#FFF4EC}'
        '.nr{text-align:right}'
        '.abtn{border:0;border-radius:6px;padding:5px 12px;font-size:11px;font-weight:700;cursor:pointer;margin-right:4px}'
        '.approve{background:#E8F4E8;color:#1A5A1A}.approve:hover{background:#2A6A2A;color:#fff}'
        '.reject{background:#FFF0F0;color:#9A2020}.reject:hover{background:#C0392B;color:#fff}'
        '.modal{display:none;position:fixed;inset:0;background:rgba(0,0,0,.5);z-index:100;align-items:center;justify-content:center}'
        '.modal.open{display:flex}'
        '.mbox{background:#fff;border-radius:14px;padding:24px;width:480px;max-width:95vw;box-shadow:0 8px 40px rgba(0,0,0,.2)}'
        '.mbox h3{margin-bottom:10px;font-size:14px}'
        '.mbox textarea{width:100%;border:1px solid #E2D6CE;border-radius:8px;padding:8px;font-size:12px;resize:vertical;min-height:80px;margin-bottom:12px}'
        '.mbox .btns{display:flex;gap:8px;justify-content:flex-end}'
        '.mbox button{border:0;border-radius:8px;padding:8px 16px;font-size:12px;font-weight:700;cursor:pointer}'
        '.mbox .cancel{background:#F0EBE5}.mbox .confirm{background:#E30613;color:#fff}'
        '</style></head><body>'
        '<div class="top">'
        '<div><div class="brand">mAARifa '+APP_VERSION+'</div>'
        '<div class="sub">SODA Approval Queue — Pricing &amp; Data Analytics</div></div>'
        '<div class="nav">'
        '<a href="/">← Engine</a><a href="/dashboard">Dashboard</a>'
        '<a href="/cases">Key Schemes</a><a href="/market">Intelligence</a>'
        '<a href="/logout" style="color:#F0956A">Sign out</a>'
        '</div></div>'
        '<div class="wrap">'
        '<div class="kpi-row">'
        '<div class="kpi"><span>Total Requests</span><b>'+str(total)+'</b></div>'
        '<div class="kpi"><span>Pending</span><b style="color:#E8A040">'+str(pending)+'</b></div>'
        '<div class="kpi"><span>Approved</span><b style="color:#2A6A2A">'+str(approved)+'</b></div>'
        '<div class="kpi"><span>Avg TAT</span><b>'+avg_tat+'</b></div>'
        '</div>'
        '<div class="card">'
        '<div class="ttl">All Approval Requests — '+str(total)+' total ('+str(pending)+' pending)</div>'
        '<div style="overflow-x:auto"><table>'
        '<tr><th>Client / Broker</th><th>Prepared By</th><th>Quote Type / Request</th>'
        '<th class="nr">Premium</th><th style="text-align:center">Status</th>'
        '<th>TAT</th><th>Scheme Intel</th><th>Actions</th></tr>'
        +rows+
        '</table></div></div></div>'
        '<div class="modal" id="modal">'
        '<div class="mbox"><h3>Reject Quotation</h3>'
        '<p style="font-size:12px;color:#7A6F6A;margin-bottom:10px">Reason for rejection:</p>'
        '<textarea id="rejectNote" placeholder="e.g. Rates need revision, need more scheme data..."></textarea>'
        '<div class="btns"><button class="cancel" onclick="closeModal()">Cancel</button>'
        '<button class="confirm" onclick="confirmReject()">Reject</button></div></div></div>'
        '<div class="modal" id="upModal">'
        '<div class="mbox"><h3>Upload Scheme Intelligence</h3>'
        '<p style="font-size:12px;color:#7A6F6A;margin-bottom:10px">Upload renewal terms, market intel, broker notes, screenshots — any format.</p>'
        '<form id="upForm" method="POST" enctype="multipart/form-data">'
        '<div style="margin-bottom:10px"><label style="font-size:10px;font-weight:700;text-transform:uppercase;color:#7A6F6A;display:block;margin-bottom:4px">Files (multiple OK)</label>'
        '<input type="file" name="intel_files" multiple style="width:100%"></div>'
        '<input type="text" name="description" placeholder="Brief description..." style="width:100%;border:1px solid #E2D6CE;border-radius:8px;padding:8px;font-size:12px;margin-bottom:12px">'
        '<div class="btns"><button type="button" class="cancel" onclick="document.getElementById(\'upModal\').classList.remove(\'open\')">Cancel</button>'
        '<button type="button" class="confirm" onclick="submitIntel()">Upload</button></div>'
        '</form></div></div>'
        '<script>'
        'let pendingId=null,uploadQueueId=null;'
        'function act(id,action){'
        'if(action===\'approve\'){if(!confirm(\'Approve this quotation?\'))return;'
        'fetch(\'/api/soda-approve\',{method:\'POST\',headers:{\'Content-Type\':\'application/json\'},'
        'body:JSON.stringify({queue_id:id,approved:true})}).then(()=>location.reload());'
        '}else{pendingId=id;document.getElementById(\'modal\').classList.add(\'open\');document.getElementById(\'rejectNote\').value=\'\';}}'
        'function closeModal(){document.getElementById(\'modal\').classList.remove(\'open\');pendingId=null}'
        'function confirmReject(){'
        'const note=document.getElementById(\'rejectNote\').value;'
        'fetch(\'/api/soda-approve\',{method:\'POST\',headers:{\'Content-Type\':\'application/json\'},'
        'body:JSON.stringify({queue_id:pendingId,approved:false,rejection_note:note})})'
        '.then(()=>{closeModal();location.reload();});}'
        'function showUpload(qid){uploadQueueId=qid;document.getElementById(\'upModal\').classList.add(\'open\');}'
        'async function submitIntel(){'
        'const form=document.getElementById(\'upForm\');const fd=new FormData(form);'
        'await fetch(\'/api/soda-upload/\'+uploadQueueId,{method:\'POST\',body:fd});'
        'document.getElementById(\'upModal\').classList.remove(\'open\');location.reload();}'
        '</script></body></html>'
    )

def my_queue_page(queue, user):
    rows = ''
    for q in queue:
        status = q.get('status','pending')
        badge_color = {'pending':'#E8A040','approved':'#2A6A2A','rejected':'#C0392B'}.get(status,'#888')
        rows += f'''<tr>
          <td>{(q.get('submitted_at') or '')[:16]}</td>
          <td><b>{q.get('client') or '—'}</b></td>
          <td>KES {int(q.get('gross_premium',0)):,}</td>
          <td><span style="background:{badge_color};color:#fff;border-radius:999px;padding:2px 10px;font-size:10.5px;font-weight:700">{status.upper()}</span></td>
          <td>{q.get('actioned_by') or '—'}</td>
          <td style="font-size:11px;color:#7A6F6A">{q.get('rejection_reason') or q.get('notes') or '—'}</td>
        </tr>'''
    if not rows:
        rows = '<tr><td colspan="6" style="text-align:center;padding:24px;color:#7A6F6A">No approval requests yet.</td></tr>'
    return f'''<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AAR BQE — My Approval Queue</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:'Segoe UI',system-ui,sans-serif;background:#F5F0EB;color:#231F20;font-size:13px}}
.top{{background:rgba(35,31,32,.97);color:#fff;padding:10px 24px;display:flex;align-items:center;justify-content:space-between;border-bottom:3px solid #F0956A}}
.brand{{font-size:15px;font-weight:700}}.sub{{font-size:11px;color:#C0B8B3;margin-top:1px}}
.nav{{display:flex;gap:12px;align-items:center}}
.nav a{{color:#C0B8B3;text-decoration:none;font-size:12px;font-weight:600}}.nav a:hover{{color:#fff}}
.wrap{{max-width:1000px;margin:20px auto;padding:0 16px}}
.card{{background:#fff;border:1px solid #E2D6CE;border-radius:12px;padding:18px;box-shadow:0 2px 12px rgba(35,31,32,.06)}}
.ttl{{font-size:10px;font-weight:800;text-transform:uppercase;letter-spacing:.6px;color:#7A6F6A;margin-bottom:14px}}
table{{width:100%;border-collapse:collapse}}
th,td{{font-size:12px;padding:9px 10px;border-bottom:1px solid #E2D6CE;text-align:left}}
th{{background:#E30613;color:#fff;font-weight:700;font-size:10.5px}}
tr:nth-child(even) td{{background:#FAF7F4}}
.note{{background:#FFF7E6;border:1px solid #F5D070;border-radius:8px;padding:12px 14px;font-size:12px;color:#6B4A00;margin-bottom:14px}}
</style></head><body>
<div class="top">
  <div><div class="brand">mAARifa</div><div class="sub">My Approval Requests</div></div>
  <div class="nav"><a href="/">← Back to Engine</a><a href="/logout" style="color:#F0956A">Sign out</a></div>
</div>
<div class="wrap">
  <div class="note">Quotations exceeding KES 30M require Pricing team approval before you can generate the Word document. Once approved, return to the engine, reload the same quotation, and generate.</div>
  <div class="card">
    <div class="ttl">My SODA Approval Requests</div>
    <table>
      <tr><th>Date</th><th>Client</th><th>Premium</th><th>Status</th><th>Reviewed By</th><th>Notes</th></tr>
      {rows}
    </table>
  </div>
</div>
<script>setTimeout(()=>location.reload(),30000)</script>
</body></html>'''
