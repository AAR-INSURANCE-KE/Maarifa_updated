"""mAARifa — Admin > Master Data.

Lets Pricing define benefits, edit shipped schedule bands, and register rate
loadings without touching code. Rendered server-side to match the rest of the
platform; all writes go through /admin/master-data/* endpoints.
"""
import html as _h

from maarifa.constants import AAR_ORANGE
from maarifa.master_data import (band_labels, list_custom_benefits, list_loadings,
                                 get_overrides, get_master_audit, SECTIONS,
                                 PRODUCT_TYPES)
from maarifa.pricing import schedule_rows

INDUSTRIES = ['Private', 'Government', 'Parastatal', 'NGO', 'Education',
              'Manufacturing', 'Financial Services', 'Agriculture', 'Other']


def _esc(v):
    return _h.escape(str(v if v is not None else ''))


def _fmt(v):
    if isinstance(v, dict) and 'pct' in v:
        return f"{v['pct']:g}%"
    if isinstance(v, (int, float)):
        return f"{int(v):,}"
    return _esc(v)


def master_data_page(user):
    bands = band_labels()
    nb = len(bands)
    customs = list_custom_benefits()
    overrides = get_overrides()
    loadings = list_loadings()
    shipped = schedule_rows('inpatient')

    band_th = ''.join(f'<th>{_esc(b)}</th>' for b in bands)

    # ── shipped schedule, editable ──
    shipped_rows = []
    for b in shipped:
        if b.get('key') == 'ward':
            continue
        cells = []
        for i in range(nb):
            vals = b.get('values') or []
            v = vals[i] if i < len(vals) else 0
            ov = overrides.get(b['key'], {}).get(i)
            shown = ov if ov is not None else v
            edited = ' style="background:#FFF3CD;font-weight:600"' if ov is not None else ''
            cells.append(
                f'<td{edited}><input data-key="{_esc(b["key"])}" data-band="{i}" '
                f'class="ovin" value="{_fmt(shown)}" style="width:100%;border:1px solid #ddd;'
                f'padding:4px;font-size:12px;border-radius:3px"></td>')
        shipped_rows.append(
            f'<tr><td style="font-weight:600;font-size:12px">{_esc(b["label"])}'
            f'<div style="font-size:10px;color:#888">{_esc(b["key"])}</div></td>{"".join(cells)}</tr>')

    # ── custom benefits ──
    custom_rows = []
    for c in customs:
        vals = ''.join(f'<td style="font-size:12px">{_fmt(v)}</td>'
                       for v in (c.get('values') or [])[:nb])
        vals += '<td></td>' * max(0, nb - len(c.get('values') or []))
        scope = c.get('industries') or 'All industries'
        badge = ('#2E7D32' if c.get('active') else '#999')
        custom_rows.append(
            f'<tr><td style="font-weight:600;font-size:12px">{_esc(c["label"])}'
            f'<div style="font-size:10px;color:#888">{_esc(c["section"])} &middot; {_esc(c["product_type"])} '
            f'&middot; {_esc(scope)}</div></td>{vals}'
            f'<td><span style="color:{badge};font-size:11px;font-weight:600">'
            f'{"ACTIVE" if c.get("active") else "OFF"}</span><br>'
            f'<button class="mini" onclick="toggleBen(\'{_esc(c["key"])}\',{0 if c.get("active") else 1})">'
            f'{"Disable" if c.get("active") else "Enable"}</button> '
            f'<button class="mini" onclick="delBen(\'{_esc(c["key"])}\')">Delete</button></td></tr>')
    if not custom_rows:
        custom_rows = [f'<tr><td colspan="{nb+2}" style="color:#888;font-size:12px;padding:14px">'
                       'No custom benefits yet. Add one below.</td></tr>']

    # ── new benefit form ──
    new_inputs = ''.join(
        f'<td><input id="nb{i}" placeholder="0" style="width:100%;border:1px solid #ddd;'
        f'padding:5px;font-size:12px;border-radius:3px"></td>' for i in range(nb))
    sect_opts = ''.join(f'<option>{s}</option>' for s in SECTIONS)
    prod_opts = ''.join(f'<option>{p}</option>' for p in PRODUCT_TYPES)
    ind_opts = ''.join(f'<option value="{i}">{i}</option>' for i in INDUSTRIES)

    # ── loadings ──
    load_rows = []
    for l in loadings:
        load_rows.append(
            f'<tr><td style="font-size:12px;font-weight:600">{_esc(l["name"])}</td>'
            f'<td style="font-size:12px">{_esc(l["benefit"])}</td>'
            f'<td style="font-size:12px">{_esc(l["product_type"])}</td>'
            f'<td style="font-size:12px">{_esc(l["industries"] or "All")}</td>'
            f'<td style="font-size:12px">{l["pct"]:g}%</td>'
            f'<td style="font-size:12px">{l["flat"]:,.0f} {_esc(l["flat_basis"])}</td>'
            f'<td><button class="mini" onclick="toggleLoad({l["id"]},{0 if l["active"] else 1})">'
            f'{"Disable" if l["active"] else "Enable"}</button></td></tr>')
    if not load_rows:
        load_rows = ['<tr><td colspan="7" style="color:#888;font-size:12px;padding:14px">'
                     'No loadings registered.</td></tr>']

    audit = get_master_audit(20)
    audit_rows = ''.join(
        f'<tr><td style="font-size:11px">{_esc(a["at"])}</td>'
        f'<td style="font-size:11px">{_esc(a["actor"])}</td>'
        f'<td style="font-size:11px">{_esc(a["action"])}</td>'
        f'<td style="font-size:11px">{_esc(a["target"])}</td></tr>' for a in audit)

    return f'''<!DOCTYPE html><html><head><meta charset="utf-8">
<title>Master Data — mAARifa</title>
<style>
 body{{font-family:Segoe UI,Arial,sans-serif;margin:0;background:#F4F5F7;color:#3B3838}}
 .hdr{{background:{AAR_ORANGE};color:#fff;padding:14px 22px;font-size:17px;font-weight:600}}
 .wrap{{padding:18px 22px;max-width:100%}}
 .card{{background:#fff;border-radius:6px;padding:16px;margin-bottom:18px;box-shadow:0 1px 3px rgba(0,0,0,.08)}}
 h3{{margin:0 0 4px;font-size:15px}}
 .sub{{font-size:12px;color:#777;margin-bottom:12px}}
 table{{border-collapse:collapse;width:100%}}
 th{{background:{AAR_ORANGE};color:#fff;font-size:11px;padding:7px 5px;text-align:left;font-weight:600}}
 td{{border-bottom:1px solid #eee;padding:5px;vertical-align:top}}
 tr:nth-child(even) td{{background:#FCE4D6}}
 .btn{{background:{AAR_ORANGE};color:#fff;border:0;padding:8px 16px;border-radius:4px;
       cursor:pointer;font-size:13px;font-weight:600}}
 .mini{{background:#fff;border:1px solid #ccc;padding:2px 7px;border-radius:3px;
        cursor:pointer;font-size:10px;margin-top:3px}}
 input,select{{font-family:inherit}}
 .row{{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:10px}}
 .row>div{{flex:1;min-width:150px}}
 label{{font-size:11px;color:#666;display:block;margin-bottom:3px}}
 .in{{width:100%;border:1px solid #ddd;padding:7px;border-radius:4px;font-size:13px}}
 .note{{background:#FFF8E1;border-left:3px solid {AAR_ORANGE};padding:9px 12px;
        font-size:12px;margin-bottom:14px;border-radius:0 4px 4px 0}}
</style></head><body>
<div class="hdr" style="display:flex;justify-content:space-between;align-items:center">
  <span>Master Data &nbsp;·&nbsp; Benefits, Bands &amp; Loadings</span>
  <span style="font-size:13px">
    <a href="/" style="color:#fff;text-decoration:none;opacity:.9">&larr; Quote engine</a>
    &nbsp;&nbsp;<a href="/admin" style="color:#fff;text-decoration:none;opacity:.9">Admin</a>
  </span>
</div>
<div class="wrap">

<div class="note">Changes here take effect immediately on new quotations and appear in the Word
write-up automatically. Quotes already saved keep the values they were priced on.
Sub-limits are always capped at the inpatient limit, so a band can never exceed the cover.</div>

<div class="card">
  <h3>Shipped benefit schedule</h3>
  <div class="sub">From the signed corporate write-up. Edit any cell to override it —
  overridden cells are highlighted. Type a number, a percentage like <b>50%</b>, or wording.</div>
  <div style="overflow-x:auto"><table>
   <tr><th style="min-width:180px">Benefit</th>{band_th}</tr>
   {''.join(shipped_rows)}
  </table></div>
  <div style="margin-top:12px">
    <button class="btn" onclick="saveOverrides()">Save overrides</button>
    <span id="ovmsg" style="font-size:12px;margin-left:10px;color:#2E7D32"></span>
  </div>
</div>

<div class="card">
  <h3>Custom benefits</h3>
  <div class="sub">Benefits you have defined. These render in the write-up alongside the
  standard rows, for the industries and product types you scope them to.</div>
  <div style="overflow-x:auto"><table>
   <tr><th style="min-width:180px">Benefit</th>{band_th}<th>Status</th></tr>
   {''.join(custom_rows)}
  </table></div>
</div>

<div class="card">
  <h3>Add a benefit</h3>
  <div class="sub">Type the benefit name and a limit for each inpatient band. Use a
  percentage like <b>50%</b> for a share of the inpatient limit, or free text for wording.</div>
  <div class="row">
    <div style="flex:2"><label>Benefit name</label>
      <input id="nbLabel" class="in" placeholder="e.g. Male Circumcision"></div>
    <div><label>Section</label><select id="nbSection" class="in">{sect_opts}</select></div>
    <div><label>Product type</label><select id="nbProduct" class="in">{prod_opts}</select></div>
    <div><label>Order</label><input id="nbOrder" class="in" value="500"></div>
  </div>
  <div class="row">
    <div style="flex:2"><label>Industries (leave empty for all — ctrl-click to multi-select)</label>
      <select id="nbInd" class="in" multiple size="4">{ind_opts}</select></div>
  </div>
  <div style="overflow-x:auto"><table>
    <tr>{band_th}</tr><tr>{new_inputs}</tr>
  </table></div>
  <div style="margin-top:12px">
    <button class="btn" onclick="addBenefit()">Add benefit</button>
    <span id="nbmsg" style="font-size:12px;margin-left:10px"></span>
  </div>
</div>

<div class="card">
  <h3>Rate loadings</h3>
  <div class="sub">Adjust base rates without editing rate tables. Used for benefit
  enhancements such as micro maternity above the in-built schedule limit.</div>
  <div style="overflow-x:auto"><table>
   <tr><th>Name</th><th>Benefit</th><th>Product</th><th>Industries</th><th>%</th><th>Flat</th><th></th></tr>
   {''.join(load_rows)}
  </table></div>
  <div class="row" style="margin-top:14px">
    <div style="flex:2"><label>Name</label><input id="ldName" class="in" placeholder="e.g. Micro maternity enhancement"></div>
    <div><label>Benefit</label><select id="ldBen" class="in">
      <option>inpatient</option><option>outpatient</option><option>dental</option>
      <option>optical</option><option>maternity</option><option>all</option></select></div>
    <div><label>Product</label><select id="ldProd" class="in">{prod_opts}</select></div>
    <div><label>Loading %</label><input id="ldPct" class="in" value="0"></div>
    <div><label>Flat</label><input id="ldFlat" class="in" value="0"></div>
    <div><label>Flat basis</label><select id="ldBasis" class="in">
      <option>per family</option><option>per life</option></select></div>
  </div>
  <div class="row">
    <div style="flex:3"><label>Reason (recorded in the audit trail)</label>
      <input id="ldReason" class="in" placeholder="why this loading applies"></div>
  </div>
  <button class="btn" onclick="addLoading()">Add loading</button>
  <span id="ldmsg" style="font-size:12px;margin-left:10px"></span>
</div>

<div class="card">
  <h3>Change history</h3>
  <div class="sub">Every master-data change, with who made it.</div>
  <table><tr><th>When</th><th>Who</th><th>Action</th><th>Target</th></tr>{audit_rows}</table>
</div>

</div>
<script>
const NB = {nb};
async function post(url, body){{
  const res = await fetch(url, {{method:'POST', headers:{{'Content-Type':'application/json'}},
                               body: JSON.stringify(body)}});
  let d={{}}; try{{ d = await res.json(); }}catch(e){{}}
  if(!res.ok || d.error) throw new Error(d.error || ('HTTP '+res.status));
  return d;
}}
async function saveOverrides(){{
  const edits=[];
  document.querySelectorAll('.ovin').forEach(el=>{{
    edits.push({{key:el.dataset.key, band:parseInt(el.dataset.band), value:el.value}});
  }});
  const m=document.getElementById('ovmsg'); m.textContent='Saving...'; m.style.color='#666';
  try{{ await post('/admin/master-data/overrides', {{edits}});
        m.style.color='#2E7D32'; m.textContent='Saved. Reloading...';
        setTimeout(()=>location.reload(), 700); }}
  catch(e){{ m.style.color='#C62828'; m.textContent=e.message; }}
}}
async function addBenefit(){{
  const vals=[]; for(let i=0;i<NB;i++) vals.push(document.getElementById('nb'+i).value);
  const inds=[...document.getElementById('nbInd').selectedOptions].map(o=>o.value).join(',');
  const m=document.getElementById('nbmsg'); m.textContent='Saving...'; m.style.color='#666';
  try{{
    await post('/admin/master-data/benefit', {{
      label: document.getElementById('nbLabel').value,
      section: document.getElementById('nbSection').value,
      product_type: document.getElementById('nbProduct').value,
      sort_order: document.getElementById('nbOrder').value,
      industries: inds, values: vals }});
    m.style.color='#2E7D32'; m.textContent='Added. Reloading...';
    setTimeout(()=>location.reload(), 700);
  }} catch(e){{ m.style.color='#C62828'; m.textContent=e.message; }}
}}
async function toggleBen(key, active){{
  try{{ await post('/admin/master-data/benefit-active', {{key, active}}); location.reload(); }}
  catch(e){{ alert(e.message); }}
}}
async function delBen(key){{
  if(!confirm('Delete "'+key+'"? It will stop appearing on new quotations.')) return;
  try{{ await post('/admin/master-data/benefit-delete', {{key}}); location.reload(); }}
  catch(e){{ alert(e.message); }}
}}
async function addLoading(){{
  const m=document.getElementById('ldmsg'); m.textContent='Saving...'; m.style.color='#666';
  try{{
    await post('/admin/master-data/loading', {{
      name: document.getElementById('ldName').value,
      benefit: document.getElementById('ldBen').value,
      product_type: document.getElementById('ldProd').value,
      pct: document.getElementById('ldPct').value,
      flat: document.getElementById('ldFlat').value,
      flat_basis: document.getElementById('ldBasis').value,
      reason: document.getElementById('ldReason').value }});
    m.style.color='#2E7D32'; m.textContent='Added. Reloading...';
    setTimeout(()=>location.reload(), 700);
  }} catch(e){{ m.style.color='#C62828'; m.textContent=e.message; }}
}}
async function toggleLoad(id, active){{
  try{{ await post('/admin/master-data/loading-active', {{id, active}}); location.reload(); }}
  catch(e){{ alert(e.message); }}
}}
</script></body></html>'''
