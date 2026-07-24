"""mAARifa — Quotations browser.

Search saved quotations, see every version, and load one back into the quote
form to revise it. Revising saves a NEW version against the same parent, so
history is preserved.
"""
import html as _h

from maarifa.constants import AAR_ORANGE


def _esc(v):
    return _h.escape(str(v if v is not None else ''))


def quotes_browse_page(user, can_purge=False):
    purge_ui = '''
<div class="card" id="purgeCard" style="border-left:4px solid #C62828">
  <h3 style="margin:0 0 4px;font-size:15px;color:#C62828">Delete test quotations</h3>
  <div class="sub">For clearing quotations created while testing a release on the live
  server. Tick the quotations above, give a reason, then delete. Only the quotations you
  tick are removed, along with their category, approval and case records. Users, providers
  and settings are never touched. The deletion itself is kept in the audit trail.</div>
  <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap">
    <input id="purgeReason" class="in" style="flex:2;min-width:240px"
           placeholder="Reason, e.g. post-deployment verification on live server">
    <button class="btn" style="background:#C62828" onclick="purgeSelected()">Delete selected</button>
    <span id="purgeMsg" style="font-size:12px"></span>
  </div>
</div>''' if can_purge else ''
    return f'''<!DOCTYPE html><html><head><meta charset="utf-8">
<title>Quotations — mAARifa</title>
<style>
 body{{font-family:Segoe UI,Arial,sans-serif;margin:0;background:#F4F5F7;color:#3B3838}}
 .hdr{{background:{AAR_ORANGE};color:#fff;padding:14px 22px;font-size:17px;font-weight:600;
       display:flex;justify-content:space-between;align-items:center}}
 .hdr a{{color:#fff;font-size:13px;text-decoration:none;opacity:.9}}
 .wrap{{padding:18px 22px}}
 .card{{background:#fff;border-radius:6px;padding:16px;margin-bottom:16px;
        box-shadow:0 1px 3px rgba(0,0,0,.08)}}
 .sub{{font-size:12px;color:#777;margin-bottom:12px}}
 table{{border-collapse:collapse;width:100%}}
 th{{background:{AAR_ORANGE};color:#fff;font-size:11px;padding:8px 6px;text-align:left}}
 td{{border-bottom:1px solid #eee;padding:7px 6px;font-size:12.5px}}
 tr:nth-child(even) td{{background:#FCE4D6}}
 .in{{width:100%;border:1px solid #ddd;padding:9px;border-radius:4px;font-size:14px}}
 .btn{{background:{AAR_ORANGE};color:#fff;border:0;padding:9px 18px;border-radius:4px;
       cursor:pointer;font-size:13px;font-weight:600}}
 .mini{{background:#fff;border:1px solid {AAR_ORANGE};color:{AAR_ORANGE};padding:4px 11px;
        border-radius:3px;cursor:pointer;font-size:11px;font-weight:600}}
 .vtag{{background:#eee;border-radius:10px;padding:1px 8px;font-size:11px;font-weight:600}}
 .muted{{color:#888;font-size:12px;padding:16px}}
</style></head><body>
<div class="hdr"><span>Quotations</span><a href="/">&larr; Back to quote engine</a></div>
<div class="wrap">

<div class="card">
  <div class="sub">Search by client or broker, then load any version back into the
  quote engine to revise it. Revising creates a new version and keeps the original.</div>
  <div style="display:flex;gap:10px">
    <input id="q" class="in" placeholder="Client or broker name, e.g. Nairobi Club"
           onkeydown="if(event.key==='Enter')search()">
    <button class="btn" onclick="search()">Search</button>
    <button class="btn" style="background:#666" onclick="loadRecent()">Recent</button>
  </div>
</div>

<div class="card">
  <div id="results"><div class="muted">Loading recent quotations...</div></div>
</div>

{purge_ui}

</div>
<script>
function money(v){{ return v ? 'KES ' + Number(v).toLocaleString(undefined,{{maximumFractionDigits:0}}) : '–'; }}

function render(rows){{
  const el = document.getElementById('results');
  if(!rows || !rows.length){{
    el.innerHTML = '<div class="muted">No quotations found.</div>'; return;
  }}
  const sel = {'true' if can_purge else 'false'};
  let h = '<table><tr>' + (sel ? '<th style="width:26px"><input type="checkbox" onclick="tickAll(this)"></th>' : '')
        + '<th>Client</th><th>Broker</th><th>Ver</th><th>Premium</th>'
        + '<th>Lives</th><th>Status</th><th>Prepared by</th><th>Created</th><th></th></tr>';
  rows.forEach(r=>{{
    h += '<tr>'
      + (sel ? '<td><input type="checkbox" class="qsel" value="' + r.id + '"></td>' : '')
      + '<td style="font-weight:600">' + (r.client||'–') + '</td>'
      + '<td>' + (r.broker||'–') + '</td>'
      + '<td><span class="vtag">v' + (r.version||1) + '</span></td>'
      + '<td>' + money(r.gross_premium) + '</td>'
      + '<td>' + (r.total_lives||'–') + '</td>'
      + '<td>' + (r.status||'–') + '</td>'
      + '<td>' + (r.user_name||'–') + '</td>'
      + '<td>' + (r.created_at||'').replace('T',' ').slice(0,16) + '</td>'
      + '<td><button class="mini" onclick="reviseQuote(' + r.id + ')">Revise</button> '
      + '<button class="mini" onclick="showVersions(' + r.id + ')">Versions</button></td>'
      + '</tr>';
  }});
  el.innerHTML = h + '</table>';
}}

async function search(){{
  const q = document.getElementById('q').value.trim();
  if(!q) return loadRecent();
  document.getElementById('results').innerHTML = '<div class="muted">Searching...</div>';
  const res = await fetch('/api/search-quotes?q=' + encodeURIComponent(q));
  const d = await res.json();
  render(d.quotes || d.results || d);
}}

async function loadRecent(){{
  document.getElementById('results').innerHTML = '<div class="muted">Loading...</div>';
  const res = await fetch('/api/recent-quotes');
  const d = await res.json();
  render(d.quotes || []);
}}

async function showVersions(id){{
  const res = await fetch('/api/quote-versions?id=' + id);
  const d = await res.json();
  render(d.quotes || []);
}}

async function reviseQuote(id){{
  const res = await fetch('/api/quote-for-edit?id=' + id);
  const d = await res.json();
  if(d.error){{ alert(d.error); return; }}
  // Hand the stored payload to the quote engine, flagged as a revision so the
  // save path writes a new version against the same parent.
  localStorage.setItem('bqe_state_v11', JSON.stringify(d.payload || {{}}));
  localStorage.setItem('bqe_revision_of', String(id));
  window.location = '/?revising=' + id;
}}

function tickAll(cb){{
  document.querySelectorAll('.qsel').forEach(x=>x.checked=cb.checked);
}}

async function purgeSelected(){{
  const ids=[...document.querySelectorAll('.qsel:checked')].map(x=>x.value);
  const m=document.getElementById('purgeMsg');
  if(!ids.length){{ m.style.color='#C62828'; m.textContent='Tick at least one quotation.'; return; }}
  const reason=document.getElementById('purgeReason').value.trim();
  if(!reason){{ m.style.color='#C62828'; m.textContent='A reason is required.'; return; }}
  if(!confirm('Permanently delete '+ids.length+' quotation(s)?\n\nThis cannot be undone. '
              +'Only the ticked quotations are removed.')) return;
  m.style.color='#666'; m.textContent='Deleting...';
  try{{
    const res=await fetch('/api/purge-quotes',{{method:'POST',
      headers:{{'Content-Type':'application/json'}},
      body:JSON.stringify({{ids, reason}})}});
    const d=await res.json();
    if(!res.ok||d.error) throw new Error(d.error||('HTTP '+res.status));
    const n=(d.deleted&&d.deleted.quotes)||0;
    m.style.color='#2E7D32'; m.textContent='Deleted '+n+' quotation(s).';
    document.getElementById('purgeReason').value='';
    setTimeout(loadRecent, 600);
  }}catch(e){{ m.style.color='#C62828'; m.textContent=e.message; }}
}}

loadRecent();
</script></body></html>'''
