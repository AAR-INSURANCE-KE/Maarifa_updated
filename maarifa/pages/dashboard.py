"""mAARifa — Pricing Intelligence Dashboard (charted)."""
import json, html
from maarifa.utils import fmt
from maarifa.quotes import dashboard_metrics, portfolio_intelligence

def _kpi(label, value, sub=''):
    return (f'<div style="background:#fff;border:1px solid #E2D6CE;border-radius:12px;padding:14px 16px">'
            f'<div style="font-size:10px;font-weight:800;text-transform:uppercase;letter-spacing:.5px;color:#7A6F6A">{label}</div>'
            f'<div style="font-size:22px;font-weight:800;color:#231F20;margin-top:4px">{value}</div>'
            f'<div style="font-size:10.5px;color:#9A8F89;margin-top:2px">{sub}</div></div>')

def dashboard_page(data, user):
    m   = dashboard_metrics()
    pf  = portfolio_intelligence()
    tot = m.get('totals', {}); gov = m.get('governance', {}); tat = m.get('tat', {})
    per_day      = data.get('per_day', [])
    per_industry = data.get('per_industry', [])
    ppl          = data.get('ppl_industry', []) or per_industry
    top_clients  = data.get('top_clients', [])[:10]

    gwp = tot.get('gwp') or 0
    kpis = ''.join([
        _kpi('Quotes Generated', fmt(tot.get('quotes',0)), f"{fmt(tot.get('insureds',0))} unique insureds"),
        _kpi('Total GWP Quoted', f"KES {fmt(gwp)}", 'across all schemes'),
        _kpi('Avg Premium / Life', f"KES {fmt(round(tot.get('avg_per_life') or 0))}", 'portfolio mean'),
        _kpi('Revisions Tracked', fmt(tot.get('revisions',0)), 'version-controlled re-quotes'),
        _kpi('SODA Breaches', fmt(tot.get('breaches',0)), f"{fmt(tat.get('total',0))} approval requests"),
        _kpi('Key Schemes (>80M)', fmt(gov.get('total',0)), f"KES {fmt(gov.get('released_premium') or 0)} released"),
    ])

    # governance band cards
    b = pf.get('bands', {})
    bandcards = ''.join(_kpi(l, fmt((b.get(k) or 0))) for l,k in
        [('Under 30M','b_u30'),('30M – 80M','b_30_80'),('80M – 500M','b_80_500'),('Over 500M','b_500p')])

    most_quoted = per_industry[0]['industry'] if per_industry else '—'

    # chart datasets
    vol_labels = [r['day'][5:] for r in per_day]
    vol_counts = [r['cnt'] for r in per_day]
    ind_labels = [ (r['industry'] or 'Other')[:18] for r in per_industry[:8] ]
    ind_gwp    = [ round((r.get('total_premium') or 0)/1e6,2) for r in per_industry[:8] ]
    ppl_labels = [ (r['industry'] or 'Other')[:18] for r in ppl[:8] ]
    ppl_vals   = [ round(r.get('avg_per_life') or 0) for r in ppl[:8] ]
    soda_vals  = [ tat.get('pending',0) or 0, tat.get('approved',0) or 0, tat.get('rejected',0) or 0, tat.get('returned',0) or 0 ]

    top_rows = ''.join(
        f'<tr><td><b>{html.escape(c.get("client","—") or "—")}</b></td>'
        f'<td>{html.escape(c.get("broker","—") or "—")}</td>'
        f'<td style="text-align:right">KES {fmt(c.get("total_premium",0))}</td>'
        f'<td style="text-align:center">v{c.get("latest_version",1)}</td></tr>'
        for c in top_clients) or '<tr><td colspan="4" style="text-align:center;color:#9A8F89;padding:18px">No quotes yet.</td></tr>'

    chart_data = json.dumps({
        'vol_labels':vol_labels,'vol_counts':vol_counts,
        'ind_labels':ind_labels,'ind_gwp':ind_gwp,
        'ppl_labels':ppl_labels,'ppl_vals':ppl_vals,
        'soda_vals':soda_vals,
    })

    gov_summary = (
        f'<div style="display:grid;grid-template-columns:repeat(4,1fr);gap:10px">'
        f'{_kpi("With Executive", fmt(gov.get("with_exec",0)))}'
        f'{_kpi("Approved", fmt(gov.get("approved",0)))}'
        f'{_kpi("Conditional", fmt(gov.get("conditional",0)))}'
        f'{_kpi("Released", fmt(gov.get("released",0)))}</div>')

    avg_tat = round(tat.get('avg_tat') or 0, 1)

    return '''<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>mAARifa — Dashboard</title>
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.0/chart.umd.min.js"></script>
<style>*{box-sizing:border-box;margin:0;padding:0}body{font-family:'Segoe UI',system-ui,sans-serif;background:#F5F0EB;color:#231F20;font-size:13px}
.top{background:rgba(35,31,32,.97);color:#fff;padding:10px 24px;display:flex;align-items:center;justify-content:space-between;border-bottom:3px solid #ED7D31}
.brand{font-size:15px;font-weight:700}.nav a{color:#C0B8B3;text-decoration:none;font-size:12px;font-weight:600;margin-left:14px}.nav a:hover{color:#fff}
.wrap{max-width:1240px;margin:18px auto;padding:0 16px}
.card{background:#fff;border:1px solid #E2D6CE;border-radius:12px;padding:16px;margin-bottom:14px;box-shadow:0 2px 8px rgba(35,31,32,.05)}
.ct{font-size:10px;font-weight:800;text-transform:uppercase;letter-spacing:.5px;color:#7A6F6A;margin-bottom:12px}
.grid6{display:grid;grid-template-columns:repeat(6,1fr);gap:10px;margin-bottom:14px}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:14px}
table{width:100%;border-collapse:collapse}th,td{padding:8px 10px;font-size:12px;border-bottom:1px solid #F0EBE5;text-align:left}th{font-size:10px;text-transform:uppercase;color:#7A6F6A}
@media(max-width:900px){.grid6{grid-template-columns:repeat(2,1fr)}.grid2{grid-template-columns:1fr}}
</style></head><body>
<div class="top"><div class="brand">mAARifa — Dashboard</div>
<div class="nav"><a href="/">← Engine</a><a href="/cases">Key Schemes</a><a href="/market">Intelligence</a><a href="/logout" style="color:#F0956A">Sign out</a></div></div>
<div class="wrap">
  <div class="grid6">''' + kpis + '''</div>
  <div class="grid2">
    <div class="card"><div class="ct">Quote Volume — last 30 days</div><canvas id="volChart" height="150"></canvas></div>
    <div class="card"><div class="ct">GWP by Industry (KES M)</div><canvas id="indChart" height="150"></canvas></div>
  </div>
  <div class="grid2">
    <div class="card"><div class="ct">Premium per Life by Industry (KES)</div><canvas id="pplChart" height="150"></canvas></div>
    <div class="card"><div class="ct">SODA Approval Funnel &nbsp;·&nbsp; avg TAT ''' + str(avg_tat) + '''h</div><canvas id="sodaChart" height="150"></canvas></div>
  </div>
  <div class="card"><div class="ct">Key-Scheme Governance (>80M)</div>''' + gov_summary + '''</div>
  <div class="card"><div class="ct">Scheme Size Distribution &nbsp;·&nbsp; Most-quoted: <b>''' + html.escape(most_quoted) + '''</b></div>
    <div class="grid6" style="margin-bottom:0">''' + bandcards + '''</div></div>
  <div class="card"><div class="ct">Top Insureds by GWP</div>
    <table><tr><th>Insured</th><th>Broker</th><th style="text-align:right">Total GWP</th><th style="text-align:center">Latest</th></tr>''' + top_rows + '''</table></div>
</div>
<script>
const D = ''' + chart_data + ''';
const AAR='#ED7D31', NAVY='#323E4F';
new Chart(document.getElementById('volChart'),{type:'line',data:{labels:D.vol_labels,datasets:[{label:'Quotes',data:D.vol_counts,borderColor:AAR,backgroundColor:'rgba(237,125,49,.12)',fill:true,tension:.3}]},options:{plugins:{legend:{display:false}},scales:{y:{beginAtZero:true,ticks:{precision:0}}}}});
new Chart(document.getElementById('indChart'),{type:'bar',data:{labels:D.ind_labels,datasets:[{label:'KES M',data:D.ind_gwp,backgroundColor:AAR}]},options:{plugins:{legend:{display:false}},scales:{y:{beginAtZero:true}}}});
new Chart(document.getElementById('pplChart'),{type:'bar',data:{labels:D.ppl_labels,datasets:[{label:'KES/life',data:D.ppl_vals,backgroundColor:NAVY}]},options:{indexAxis:'y',plugins:{legend:{display:false}},scales:{x:{beginAtZero:true}}}});
new Chart(document.getElementById('sodaChart'),{type:'doughnut',data:{labels:['Pending','Approved','Rejected','Returned'],datasets:[{data:D.soda_vals,backgroundColor:['#E6B800','#2A8A2A','#C0392B','#7A6F6A']}]},options:{plugins:{legend:{position:'right'}}}});
</script></body></html>'''
