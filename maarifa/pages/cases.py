"""mAARifa — AAR Insurance Kenya | Health Intelligence Platform.
Module: pages.cases  (auto-split from monolithic app.py; bodies unchanged).
"""

import os, json, math, uuid, zipfile, html, smtplib, ssl, sqlite3, hashlib, datetime, random
import secrets, time, csv, io
from datetime import date, timedelta, datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from email.message import EmailMessage
import threading
import logging, logging.handlers

from maarifa.constants import ROLE_ACTUARIAL, ROLE_CEO, ROLE_CFO, ROLE_PRICING
from maarifa.utils import fmt

def cases_list_page(cases, user):
    STATUS = {'awaiting_pricing_report':'🟡 Pricing Report','awaiting_actuarial_report':'🟠 Actuarial',
        'actuarial_complete':'🔵 Complete','mark_review':'🔵 In Review','forwarded_to_exec':'🟣 With Exec',
        'exec_approved':'🟢 Approved','exec_approved_conditional':'🟢 Approved (Cond.)','exec_declined':'🔴 Declined',
        'released':'✅ Released','closed':'✅ Closed'}
    rows=''.join(f'<tr onclick="location.href=\'/case/{c["id"]}\'" style="cursor:pointer">'
        f'<td><b>{html.escape(c.get("client","—"))}</b><br><span style="font-size:10.5px;color:#767171">{html.escape(c.get("broker","—"))}</span></td>'
        f'<td style="text-align:right">KES {fmt(c.get("gross_premium",0))}</td>'
        f'<td style="text-align:right">{fmt(c.get("total_lives",0))}</td>'
        f'<td>{STATUS.get(c.get("status",""),"—")}</td>'
        f'<td>{(c.get("updated_at",""))[:10]}</td></tr>' for c in cases) or \
        '<tr><td colspan="5" style="text-align:center;padding:24px;color:#9A8F89">No actuarial cases yet.</td></tr>'
    return f'''<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>mAARifa — Key Schemes</title>
<style>*{{box-sizing:border-box;margin:0;padding:0}}body{{font-family:'Segoe UI',system-ui,sans-serif;background:#F5F0EB;color:#231F20;font-size:13px}}
.top{{background:rgba(35,31,32,.97);color:#fff;padding:10px 24px;display:flex;align-items:center;justify-content:space-between;border-bottom:3px solid #ED7D31}}
.brand{{font-size:15px;font-weight:700}}.nav a{{color:#C0B8B3;text-decoration:none;font-size:12px;font-weight:600;margin-left:14px}}
.wrap{{max-width:1100px;margin:20px auto;padding:0 16px}}
.card{{background:#fff;border:1px solid #E2D6CE;border-radius:12px;padding:18px;box-shadow:0 2px 8px rgba(35,31,32,.06)}}
.ct{{font-size:10px;font-weight:800;text-transform:uppercase;letter-spacing:.6px;color:#7A6F6A;margin-bottom:14px}}
table{{width:100%;border-collapse:collapse}}
th,td{{font-size:12px;padding:10px;border-bottom:1px solid #E2D6CE;text-align:left}}
th{{background:#323E4F;color:#fff;font-weight:700;font-size:10.5px}}tr:hover td{{background:#FFF4EC}}
</style></head><body>
<div class="top">
  <div><div class="brand">mAARifa — Key Schemes</div></div>
  <div class="nav"><a href="/">← Engine</a><a href="/logout" style="color:#F0956A">Sign out</a></div>
</div>
<div class="wrap"><div class="card">
  <div class="ct">Cases ({len(cases)})</div>
  <table><tr><th>Client / Broker</th><th style="text-align:right">Premium</th><th style="text-align:right">Lives</th><th>Status</th><th>Updated</th></tr>
  {rows}</table>
</div></div></body></html>'''

def actuarial_case_page(case, docs, comments, quote, user, all_users):
    role=user.get('role',''); case_id=case['id']; status=case.get('status','')
    client=html.escape(quote.get('client','—')); gross=int(quote.get('gross_premium') or 0)
    STATUS={'awaiting_pricing_report':'🟡 Awaiting Pricing Report','awaiting_actuarial_report':'🟠 Awaiting Actuarial',
        'actuarial_complete':'🔵 Actuarial Complete','mark_review':'🔵 Under Review',
        'forwarded_to_exec':'🟣 With Executive','exec_approved':'🟢 Exec Approved','exec_approved_conditional':'🟢 Approved (Conditions)',
        'exec_declined':'🔴 Declined','released':'✅ Released for Tender','closed':'✅ Closed'}
    def dcard(d):
        return (f'<div style="display:flex;align-items:center;gap:10px;padding:10px;background:#F8F4F0;border:1px solid #E2D6CE;border-radius:10px;margin-bottom:6px">'
                f'<div style="flex:1"><div style="font-weight:700;font-size:12px">{html.escape(d["filename"])}</div>'
                f'<div style="font-size:10.5px;color:#767171">{d["doc_type"].replace("_"," ").title()} · {html.escape(d.get("uploader_name",""))} · {(d.get("created_at") or "")[:16]}</div></div>'
                f'<a href="/case-download/{d["id"]}" style="background:#ED7D31;color:#fff;border-radius:6px;padding:5px 12px;font-size:11px;font-weight:700;text-decoration:none">↓ Download</a></div>')
    pricing_docs=[d for d in docs if d['doc_type'] in ('pricing_report','pricing_adequacy')]
    actuarial_docs=[d for d in docs if d['doc_type']=='actuarial_report']
    support_docs=[d for d in docs if d['doc_type'] in ('tender','support')]
    show_pricing = role not in (ROLE_ACTUARIAL,)
    # Action panels
    action = ''
    if role==ROLE_PRICING and status=='awaiting_pricing_report':
        action=(f'<div style="background:#F0FAF0;border:1.5px solid #5A9A5A;border-radius:12px;padding:16px;margin-bottom:14px">'
            f'<div style="font-weight:800;font-size:12.5px;color:#2A6A2A;margin-bottom:8px">Upload Pricing Adequacy Report</div>'
            f'<form method="POST" action="/case-upload/{case_id}" enctype="multipart/form-data">'
            f'<input type="hidden" name="doc_type" value="pricing_report"><input type="hidden" name="visible_to" value="pricing_mark">'
            f'<div style="margin-bottom:8px"><label style="font-size:10px;font-weight:700;text-transform:uppercase;color:#767171;display:block;margin-bottom:3px">Tender Document (visible to Actuarial)</label>'
            f'<input type="file" name="tender_file" style="width:100%"></div>'
            f'<div style="margin-bottom:10px"><label style="font-size:10px;font-weight:700;text-transform:uppercase;color:#767171;display:block;margin-bottom:3px">Pricing Adequacy Report *</label>'
            f'<input type="file" name="doc_file" required style="width:100%"></div>'
            f'<button type="submit" style="background:#ED7D31;color:#fff;border:0;border-radius:8px;padding:9px 18px;font-size:12px;font-weight:700;cursor:pointer">Submit &amp; Notify Actuarial Team</button>'
            f'</form></div>')
    elif role==ROLE_ACTUARIAL and status=='awaiting_actuarial_report':
        action=(f'<div style="background:#F0FAF0;border:1.5px solid #5A9A5A;border-radius:12px;padding:16px;margin-bottom:14px">'
            f'<div style="font-weight:800;font-size:12.5px;color:#2A6A2A;margin-bottom:8px">Upload Actuarial Pricing Recommendation</div>'
            f'<p style="font-size:12px;color:#767171;margin-bottom:10px">Upload your independent recommendation. The Pricing team\'s report is NOT visible to you.</p>'
            f'<form method="POST" action="/case-upload/{case_id}" enctype="multipart/form-data">'
            f'<input type="hidden" name="doc_type" value="actuarial_report"><input type="hidden" name="visible_to" value="all">'
            f'<div style="margin-bottom:10px"><input type="file" name="doc_file" required style="width:100%"></div>'
            f'<button type="submit" style="background:#ED7D31;color:#fff;border:0;border-radius:8px;padding:9px 18px;font-size:12px;font-weight:700;cursor:pointer">Submit Report &amp; Notify Mark</button>'
            f'</form></div>')
    elif role==ROLE_PRICING and status=='actuarial_complete':
        action=(f'<div style="background:#F0FAF0;border:1.5px solid #5A9A5A;border-radius:12px;padding:16px;margin-bottom:14px">'
            f'<div style="font-weight:800;font-size:12.5px;color:#2A6A2A;margin-bottom:8px">Review &amp; Forward to Executive</div>'
            f'<form method="POST" action="/case-forward/{case_id}">'
            f'<textarea name="mark_comments" placeholder="Your review comments (required before forwarding to CFO/CEO)..." style="width:100%;border:1px solid #E2D6CE;border-radius:8px;padding:10px;font-size:12px;min-height:80px;resize:vertical;margin-bottom:10px"></textarea>'
            f'<button type="submit" style="background:#ED7D31;color:#fff;border:0;border-radius:8px;padding:9px 18px;font-size:12px;font-weight:700;cursor:pointer">Forward to CFO &amp; CEO</button>'
            f'</form></div>')
    elif role in (ROLE_CFO,ROLE_CEO) and status in ('forwarded_to_exec','exec_approved','exec_approved_conditional','exec_declined'):
        pfx = 'cfo' if role==ROLE_CFO else 'ceo'
        my_dec = case.get(f'{pfx}_decision')
        if my_dec:
            mine = html.escape(case.get(f'{pfx}_recommendation','') or '')
            cond = html.escape(case.get(f'{pfx}_conditions','') or '')
            action=(f'<div style="background:#EAF4EA;border:1px solid #5A9A5A;border-radius:10px;padding:12px 16px;margin-bottom:14px;font-size:12px;color:#2A6A2A">'
                    f'<b>✓ Your decision recorded:</b> {mine}'
                    + (f'<div style="margin-top:6px;padding:8px;background:#FFF8E8;border:1px solid #F5D070;border-radius:6px;color:#6A5A00"><b>Conditions:</b> {cond}</div>' if cond else '')
                    + f'<form method="POST" action="/case-recall/{case_id}" style="margin-top:10px" onsubmit="return confirm(\'Recall this decision? It will return the case to the executive stage.\')">'
                    f'<input name="reason" placeholder="Reason for recall (optional)" style="width:100%;border:1px solid #E2D6CE;border-radius:6px;padding:7px;font-size:11px;margin-bottom:6px">'
                    f'<button type="submit" style="background:#fff;color:#C0392B;border:1px solid #C0392B;border-radius:6px;padding:6px 12px;font-size:11px;font-weight:700;cursor:pointer">⤺ Recall my decision</button>'
                    f'</form></div>')
        else:
            action=(f'<div style="background:#F0FAF0;border:1.5px solid #5A9A5A;border-radius:12px;padding:16px;margin-bottom:14px">'
                f'<div style="font-weight:800;font-size:12.5px;color:#2A6A2A;margin-bottom:8px">Executive Decision ({role.upper()})</div>'
                f'<form method="POST" action="/case-recommend/{case_id}">'
                f'<select name="decision" onchange="document.getElementById(\'condWrap\').style.display=this.value===\'approve_conditional\'?\'block\':\'none\'" style="width:100%;border:1px solid #E2D6CE;border-radius:8px;padding:9px;font-size:12px;margin-bottom:10px" required>'
                f'<option value="">Select decision...</option>'
                f'<option value="approve">Approve — proceed as quoted</option>'
                f'<option value="approve_conditional">Approve with conditions</option>'
                f'<option value="return_for_info">Return for more information</option>'
                f'<option value="decline">Decline</option></select>'
                f'<div id="condWrap" style="display:none;margin-bottom:10px"><textarea name="conditions" placeholder="State the conditions (e.g. proceed on premium but add a loss-ratio protection clause; first instalment within 1 month of signing)..." style="width:100%;border:1px solid #F5D070;background:#FFFDF5;border-radius:8px;padding:10px;font-size:12px;min-height:64px;resize:vertical"></textarea></div>'
                f'<textarea name="comment" placeholder="Rationale / comments..." style="width:100%;border:1px solid #E2D6CE;border-radius:8px;padding:10px;font-size:12px;min-height:70px;resize:vertical;margin-bottom:10px"></textarea>'
                f'<button type="submit" style="background:#ED7D31;color:#fff;border:0;border-radius:8px;padding:9px 18px;font-size:12px;font-weight:700;cursor:pointer">Submit Decision</button>'
                f'</form></div>')
    elif role==ROLE_PRICING and status in ('exec_approved','exec_approved_conditional'):
        cond_note=''
        for lbl,key in [('CFO','cfo_conditions'),('CEO','ceo_conditions')]:
            if case.get(key): cond_note += f'<div style="margin-bottom:6px;padding:8px;background:#FFF8E8;border:1px solid #F5D070;border-radius:6px;font-size:11.5px;color:#6A5A00"><b>{lbl} conditions:</b> {html.escape(case.get(key))}</div>'
        action=(f'<div style="background:#F0FAF0;border:1.5px solid #5A9A5A;border-radius:12px;padding:16px;margin-bottom:14px">'
            f'<div style="font-weight:800;font-size:12.5px;color:#2A6A2A;margin-bottom:8px">✅ Executive approval received — finalise &amp; release</div>'
            f'{cond_note}'
            f'<form method="POST" action="/case-release/{case_id}">'
            f'<label style="font-size:10px;font-weight:700;text-transform:uppercase;color:#767171;display:block;margin-bottom:3px">Final premium (KES, optional)</label>'
            f'<input name="final_premium" type="number" step="any" placeholder="e.g. 784774262" style="width:100%;border:1px solid #E2D6CE;border-radius:8px;padding:9px;font-size:12px;margin-bottom:10px">'
            f'<button type="submit" style="background:#2A6A2A;color:#fff;border:0;border-radius:8px;padding:9px 18px;font-size:12px;font-weight:700;cursor:pointer">Finalise &amp; Release for Tender</button>'
            f'</form></div>')
    import re
    def chtml(c):
        txt = re.sub(r'@(\S+)', r'<span style="background:#EDF2FF;color:#2A3FAA;border-radius:4px;padding:1px 5px;font-weight:700">@\1</span>', html.escape(c.get('comment','')))
        rb  = {'pricing':'#ED7D31:#FFF4EC','actuarial':'#1A3A9A:#EAF0FA','cfo':'#6A2A6A:#F4EAF4','ceo':'#C0392B:#FFF0F0','sales_lead':'#6A5A00:#FFF8E0'}.get(c.get('user_role',''),'#5A5A5A:#F0F0F0')
        fg,bg = rb.split(':')
        return (f'<div style="margin-bottom:10px;padding:12px;background:#fff;border:1px solid #E2D6CE;border-radius:10px">'
                f'<div style="display:flex;align-items:center;gap:8px;margin-bottom:6px">'
                f'<b style="font-size:12px">{html.escape(c.get("user_name",""))}</b>'
                f'<span style="background:{bg};color:{fg};border-radius:999px;padding:1px 7px;font-size:10px">{c.get("user_role","").replace("_"," ").title()}</span>'
                f'<span style="font-size:10.5px;color:#9A8F89;margin-left:auto">{(c.get("created_at") or "")[:16]}</span></div>'
                f'<div style="font-size:12.5px;line-height:1.5">{txt}</div></div>')
    comments_html=''.join(chtml(c) for c in comments) or '<div style="color:#9A8F89;font-size:12px;padding:10px">No comments yet.</div>'
    mention_list=json.dumps([{'name':u['name'],'email':u['email']} for u in all_users])
    return f'''<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AAR BQE — Case: {client}</title>
<style>*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:'Segoe UI',system-ui,sans-serif;background:#F5F0EB;color:#231F20;font-size:13px}}
.top{{background:rgba(35,31,32,.97);color:#fff;padding:10px 24px;display:flex;align-items:center;justify-content:space-between;border-bottom:3px solid #ED7D31}}
.brand{{font-size:15px;font-weight:700}}.nav a{{color:#C0B8B3;text-decoration:none;font-size:12px;font-weight:600;margin-left:14px}}.nav a:hover{{color:#fff}}
.wrap{{max-width:1200px;margin:20px auto;padding:0 16px;display:grid;grid-template-columns:1fr 360px;gap:16px}}
.card{{background:#fff;border:1px solid #E2D6CE;border-radius:12px;padding:16px;margin-bottom:14px;box-shadow:0 2px 8px rgba(35,31,32,.06)}}
.mbox{{position:relative}}
.mdrop{{position:absolute;background:#fff;border:1px solid #E2D6CE;border-radius:8px;box-shadow:0 4px 16px rgba(0,0,0,.12);z-index:100;max-height:180px;overflow:auto;display:none;width:100%}}
.mi{{padding:8px 12px;cursor:pointer;font-size:12px}}.mi:hover{{background:#FFF4EC}}
@media(max-width:900px){{.wrap{{grid-template-columns:1fr}}}}
</style></head><body>
<div class="top">
  <div><div class="brand">AAR BQE — Actuarial Review</div><div style="font-size:11px;color:#C0B8B3">{client} · {STATUS.get(status,status)}</div></div>
  <div class="nav"><a href="/">← Engine</a><a href="/cases">All Key Schemes</a><a href="/logout" style="color:#F0956A">Sign out</a></div>
</div>
<div style="max-width:1200px;margin:12px auto;padding:0 16px">
  <div style="background:#FFF8E8;border:1px solid #F5D070;border-radius:10px;padding:12px 16px;display:flex;align-items:center;justify-content:space-between">
    <div><b style="font-size:13px">{client}</b> &nbsp;·&nbsp; KES {fmt(gross)} &nbsp;·&nbsp; Quote #{quote.get("id","")[:8]}</div>
    <div style="font-size:12px;font-weight:700">{STATUS.get(status,status)}</div>
  </div>
</div>
<div class="wrap"><main>
  {action}
  <div class="card">
    <div style="font-size:10px;font-weight:800;text-transform:uppercase;letter-spacing:.5px;color:#7A6F6A;margin-bottom:12px">Documents</div>
    {f'<div style="margin-bottom:12px"><div style="font-size:10px;font-weight:700;color:#7A6F6A;margin-bottom:6px">📊 Pricing Report</div>{"".join(dcard(d) for d in pricing_docs) or "<div style=\'color:#9A8F89;font-size:12px\'>Not yet uploaded.</div>"}</div>' if show_pricing else ''}
    <div style="margin-bottom:12px"><div style="font-size:10px;font-weight:700;color:#7A6F6A;margin-bottom:6px">📋 Actuarial Report</div>{"".join(dcard(d) for d in actuarial_docs) or "<div style='color:#9A8F89;font-size:12px'>Not yet uploaded.</div>"}</div>
    <div><div style="font-size:10px;font-weight:700;color:#7A6F6A;margin-bottom:6px">📎 Supporting Documents</div>{"".join(dcard(d) for d in support_docs) or "<div style='color:#9A8F89;font-size:12px'>None uploaded.</div>"}</div>
  </div>
</main>
<aside>
  <div class="card">
    <div style="font-size:10px;font-weight:800;text-transform:uppercase;letter-spacing:.5px;color:#7A6F6A;margin-bottom:10px">Discussion Thread</div>
    <div style="max-height:380px;overflow:auto;margin-bottom:12px">{comments_html}</div>
    <div class="mbox">
      <textarea id="ct" placeholder="Add a comment... Use @Name to tag someone"
        style="width:100%;border:1px solid #E2D6CE;border-radius:8px;padding:10px;font-size:12px;min-height:70px;resize:vertical;margin-bottom:8px"
        oninput="hm(this)"></textarea>
      <div id="md" class="mdrop"></div>
      <button onclick="postC()" style="background:#ED7D31;color:#fff;border:0;border-radius:8px;padding:9px 16px;font-size:12px;font-weight:700;cursor:pointer;width:100%">Post Comment</button>
    </div>
  </div>
  <div class="card">
    <div style="font-size:10px;font-weight:800;text-transform:uppercase;letter-spacing:.5px;color:#7A6F6A;margin-bottom:10px">Case Summary</div>
    <div style="font-size:11.5px;line-height:2">
      <div><b>Client:</b> {client}</div><div><b>Broker:</b> {html.escape(quote.get("broker","—"))}</div>
      <div><b>Premium:</b> KES {fmt(gross)}</div><div><b>Lives:</b> {fmt(quote.get("total_lives",0))}</div>
      <div><b>Status:</b> {STATUS.get(status,status)}</div>
      <div><b>Opened:</b> {(case.get("created_at",""))[:10]}</div>
      {f'<div style="margin-top:8px;padding:8px;background:#E8F4E8;border-radius:6px;font-size:11px"><b>CFO:</b> {html.escape(case.get("cfo_recommendation","—") or "—")}</div>' if case.get("cfo_recommendation") else ""}
      {f'<div style="margin-top:6px;padding:8px;background:#EAF0FA;border-radius:6px;font-size:11px"><b>CEO:</b> {html.escape(case.get("ceo_recommendation","—") or "—")}</div>' if case.get("ceo_recommendation") else ""}
    </div>
  </div>
</aside></div>
<script>
const CASE_ID='{case_id}';const USERS={mention_list};let ms=-1;
function hm(el){{const v=el.value,p=el.selectionStart,b=v.slice(0,p),ai=b.lastIndexOf('@'),md=document.getElementById('md');
  if(ai>=0&&!b.slice(ai+1).includes(' ')){{ms=ai;const q=b.slice(ai+1).toLowerCase();
    const m=USERS.filter(u=>u.name.toLowerCase().includes(q)||u.email.toLowerCase().includes(q));
    if(m.length){{md.innerHTML=m.map(u=>`<div class="mi" onclick="ins('${{u.name}}')">${{u.name}}</div>`).join('');md.style.display='block';return;}}
  }}md.style.display='none';}}
function ins(n){{const el=document.getElementById('ct'),v=el.value,p=el.selectionStart;
  el.value=v.slice(0,ms)+'@'+n.replace(/ /g,'.')+' '+v.slice(p);document.getElementById('md').style.display='none';el.focus();}}
async function postC(){{const t=document.getElementById('ct').value.trim();if(!t)return;
  const r=await fetch('/case-comment/'+CASE_ID,{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{comment:t}})}});
  if(r.ok){{document.getElementById('ct').value='';location.reload();}}else alert('Failed to post');}}
document.addEventListener('click',e=>{{if(!e.target.closest('.mbox'))document.getElementById('md').style.display='none';}});
</script></body></html>'''
