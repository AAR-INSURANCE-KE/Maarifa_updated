"""mAARifa — AAR Insurance Kenya | Health Intelligence Platform.
Module: pages.market  (auto-split from monolithic app.py; bodies unchanged).
"""

import os, json, math, uuid, zipfile, html, smtplib, ssl, sqlite3, hashlib, datetime, random
import secrets, time, csv, io
from datetime import date, timedelta, datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from email.message import EmailMessage
import threading
import logging, logging.handlers

from maarifa.ai import get_ai_api_key
from maarifa.config import APP_VERSION
from maarifa.platform_admin import is_superadmin
from maarifa.quotes import portfolio_intelligence
from maarifa.utils import fmt


def _intel_section(user):
    pf = portfolio_intelligence()
    inds = pf.get('industry', [])[:8]; b = pf.get('bands', {}) or {}
    maxshare = max((i['share'] for i in inds), default=1) or 1
    bars = ''.join(
        '<div style="margin-bottom:7px"><div style="display:flex;justify-content:space-between;font-size:11.5px"><b>'
        + html.escape(i.get('industry','—') or '—') + '</b><span>' + str(i['share']) + '% · KES ' + fmt(i['gwp']) + '</span></div>'
        '<div style="background:#F0EBE5;border-radius:6px;height:9px;margin-top:3px"><div style="height:9px;border-radius:6px;background:#ED7D31;width:'
        + str(round(100*i['share']/maxshare,1)) + '%"></div></div></div>'
        for i in inds) or '<div style="color:#9A8F89;font-size:12px">No portfolio data yet.</div>'
    band = ('<div style="display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin-top:6px">'
        + ''.join('<div style="background:#F8F4F0;border:1px solid #E2D6CE;border-radius:8px;padding:8px;text-align:center">'
            '<div style="font-size:18px;font-weight:800">' + fmt(b.get(k) or 0) + '</div>'
            '<div style="font-size:9.5px;color:#7A6F6A;text-transform:uppercase;font-weight:700">' + l + '</div></div>'
            for l,k in [('< 30M','b_u30'),('30–80M','b_30_80'),('80–500M','b_80_500'),('> 500M','b_500p')]) + '</div>')
    large = ''.join(
        '<tr><td><b>' + html.escape(s.get('client','—') or '—') + '</b></td><td>' + html.escape(s.get('industry','—') or '—') + '</td>'
        '<td style="text-align:right">KES ' + fmt(s.get('gross_premium',0)) + '</td>'
        '<td style="text-align:center">' + ('🚩 SODA' if s.get('soda_breach') else '·') + '</td></tr>'
        for s in pf.get('large_schemes', [])) or '<tr><td colspan="4" style="text-align:center;color:#9A8F89;padding:14px">No large schemes yet.</td></tr>'
    return (
      '<div class="card" style="background:#fff;border:1px solid #E2D6CE;border-radius:12px;padding:16px;margin-bottom:14px">'
      '<div style="font-size:10px;font-weight:800;text-transform:uppercase;letter-spacing:.5px;color:#7A6F6A;margin-bottom:10px">Portfolio Intelligence — GWP Concentration by Industry</div>'
      + bars + band +
      '<div style="font-size:10px;font-weight:800;text-transform:uppercase;color:#7A6F6A;margin:14px 0 6px">Large Schemes (>80M) — Governance Exposure</div>'
      '<table style="width:100%;border-collapse:collapse"><tr style="font-size:10px;text-transform:uppercase;color:#7A6F6A"><th style="text-align:left;padding:6px">Insured</th><th style="text-align:left">Industry</th><th style="text-align:right">Premium</th><th style="text-align:center">Flag</th></tr>'
      + large + '</table></div>'
      '<div class="card" style="background:linear-gradient(135deg,#1A2A6A,#2A3FAA);color:#fff;border-radius:12px;padding:16px;margin-bottom:14px">'
      '<div style="font-size:10px;font-weight:800;text-transform:uppercase;letter-spacing:.5px;opacity:.85;margin-bottom:8px">🤖 AI Pricing Analyst</div>'
      '<div style="font-size:12px;opacity:.9;margin-bottom:10px">Ask the analyst about the portfolio, a scheme, loss-ratio strategy, or competitive positioning. It reads the live portfolio context.</div>'
      '<textarea id="aiAsk" placeholder="e.g. Where is our portfolio risk concentrated, and which industries should we be cautious about?" style="width:100%;border:0;border-radius:8px;padding:10px;font-size:12px;min-height:64px;resize:vertical;margin-bottom:8px;color:#231F20"></textarea>'
      '<button onclick="aiBrief()" id="aiBtn" style="background:#ED7D31;color:#fff;border:0;border-radius:8px;padding:9px 18px;font-size:12px;font-weight:700;cursor:pointer">Generate Brief</button>'
      '<div id="aiOut" style="margin-top:12px;font-size:12.5px;line-height:1.6;white-space:pre-wrap"></div></div>'
      '<script>'
      'const PCTX=' + json.dumps("AAR Kenya portfolio snapshot. Industry GWP concentration: " + "; ".join((i.get("industry","?")+" "+str(i["share"])+"% (KES "+fmt(i["gwp"])+")") for i in inds) + ". Scheme size bands: <30M="+str(b.get("b_u30") or 0)+", 30-80M="+str(b.get("b_30_80") or 0)+", 80-500M="+str(b.get("b_80_500") or 0)+", >500M="+str(b.get("b_500p") or 0)+".") + ';'
      'async function aiBrief(){const q=document.getElementById("aiAsk").value.trim();const out=document.getElementById("aiOut"),btn=document.getElementById("aiBtn");if(!q){out.textContent="Type a question first.";return;}btn.disabled=true;btn.textContent="Analysing...";out.textContent="";try{const r=await fetch("/api/ai-query",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({prompt:q,context:PCTX})});const d=await r.json();out.textContent=d.response||d.error||"No response.";}catch(e){out.textContent="Error: "+e.message;}finally{btn.disabled=false;btn.textContent="Generate Brief";}}'
      '</script>')

def market_intelligence_page(td, user):
    s          = td.get('summary', {})
    comps      = td.get('competitors', [])
    schemes    = td.get('scheme_results', td.get('recent', []))
    gd         = td.get('gap_dist', {})
    sec_data   = td.get('by_sector', [])
    pub_stats  = td.get('pub_stats', {})
    priv_stats = td.get('priv_stats', {})
    api_set    = bool(get_ai_api_key())

    # Chart data — insurer league table (cheapest first = lowest percentile)
    top_comps     = comps[:12]
    comp_labels   = json.dumps([c['insurer'].title()[:20] for c in top_comps])
    comp_pctile   = json.dumps([c['avg_percentile'] for c in top_comps])
    comp_wins     = json.dumps([c['wins'] for c in top_comps])
    comp_apps     = json.dumps([c['appearances'] for c in top_comps])

    # Sector gap chart
    sec_labels = json.dumps([r['sector'] for r in sec_data])
    sec_gaps   = json.dumps([r.get('avg_gap', 0) for r in sec_data])

    # Position distribution
    gap_data = json.dumps([
        gd.get('below_market', 0), gd.get('within_10', 0),
        gd.get('between_10_30', 0), gd.get('above_30', 0)
    ])

    # Scheme table rows — sorted by percentile ascending (best first)
    sorted_schemes = sorted(schemes, key=lambda x: x.get('percentile', 99))

    def pctile_color(p):
        if p < 30:   return '#1A5A1A:#E8F4E8'
        if p < 60:   return '#7A5A00:#FFF8E0'
        if p < 85:   return '#C06010:#FFF0E0'
        return '#C0392B:#FFF0F0'

    scheme_rows = ''
    for r in sorted_schemes:
        fg, bg    = pctile_color(r.get('percentile', 100)).split(':')
        rank_str  = f"{r['aar_rank']}/{r['n_bidders']}"
        vs_pct    = r.get('vs_cheapest_pct', 0)
        vs_str    = f"+{vs_pct:.1f}%" if vs_pct >= 0 else f"{vs_pct:.1f}%"
        pctile    = r.get('percentile', 0)
        aar_prem  = f"KES {int(r.get('aar_premium', 0) or 0):,}"
        win_prem  = f"KES {int(r.get('winning_premium', 0) or 0):,}"
        gap_color = "#C0392B" if vs_pct > 10 else "#2A6A2A"
        tid       = r["id"]
        scheme    = html.escape(r["scheme"])
        sector    = r.get("sector","")
        sub_date  = r.get("submission_date","")[:10]
        cheapest  = html.escape(r.get("cheapest_insurer",""))
        scheme_rows += (
            f'<tr style="cursor:pointer" onclick="viewTender(\'{tid}\')" title="Click to see all bidder premiums">'
            f'<td><b style="font-size:11.5px">{scheme}</b>'
            f'<div style="font-size:10px;color:#9A8F89">{sub_date}</div></td>'
            f'<td><span style="background:#EAF0FA;color:#1A3A8A;border-radius:4px;padding:1px 6px;font-size:10px">{sector}</span></td>'
            f'<td style="text-align:center;font-weight:700">{rank_str}</td>'
            f'<td style="text-align:center">'
            f'<span style="background:{bg};color:{fg};border-radius:999px;padding:2px 8px;font-size:10.5px;font-weight:700">{pctile:.0f}%</span>'
            f'</td>'
            f'<td style="text-align:right">{aar_prem}</td>'
            f'<td style="text-align:right">{win_prem}</td>'
            f'<td style="text-align:right;color:{gap_color};font-weight:700">{vs_str}</td>'
            f'<td style="font-size:10.5px;color:#7A6F6A">{cheapest}</td>'
            f'<td style="text-align:center"><span style="font-size:11px;color:#7A6F6A">→</span></td>'
            f'</tr>'
        )
    # Insurer league table rows
    league_rows = ''
    for i, c in enumerate(comps[:20], 1):
        p = c.get('avg_percentile', 50)
        bar_w = max(4, int(p))
        bar_col = '#2A6A2A' if p < 30 else '#E8A040' if p < 60 else '#C0392B'
        league_rows += (
            f'<tr>'
            f'<td style="font-weight:700;text-align:center;color:#7A6F6A">{i}</td>'
            f'<td><b>{html.escape(c["insurer"].title())}</b></td>'
            f'<td style="text-align:center">{c["appearances"]}</td>'
            f'<td style="text-align:center;color:#2A6A2A;font-weight:700">{c["wins"]}</td>'
            f'<td>'
            f'<div style="display:flex;align-items:center;gap:8px">'
            f'<div style="flex:1;background:#F0EBE5;border-radius:4px;height:14px">'
            f'<div style="width:{bar_w}%;background:{bar_col};border-radius:4px;height:14px"></div></div>'
            f'<span style="font-size:11px;font-weight:700;color:{bar_col};width:38px">{p:.0f}%</span>'
            f'</div></td>'
            f'</tr>'
        )

    return (
        '<!doctype html><html><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>mAARifa — Market Intelligence</title>'
        '<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js"></script>'
        '<style>'
        '*{box-sizing:border-box;margin:0;padding:0}'
        'body{font-family:"Segoe UI",system-ui,sans-serif;background:#F5F0EB;color:#231F20;font-size:13px}'
        '.top{background:rgba(35,31,32,.97);color:#fff;padding:10px 24px;display:flex;align-items:center;justify-content:space-between;border-bottom:3px solid #ED7D31;position:sticky;top:0;z-index:50}'
        '.brand{font-size:15px;font-weight:700}.sub{font-size:11px;color:#C0B8B3}'
        '.nav a{color:#C0B8B3;text-decoration:none;font-size:12px;font-weight:600;margin-left:14px}.nav a:hover{color:#fff}'
        '.wrap{max-width:1500px;margin:0 auto;padding:20px}'
        '.kpi-row{display:grid;grid-template-columns:repeat(5,1fr);gap:10px;margin-bottom:16px}'
        '.kpi{background:#fff;border:1px solid #E2D6CE;border-radius:12px;padding:14px 16px;box-shadow:0 2px 8px rgba(35,31,32,.06)}'
        '.kpi span{display:block;font-size:9.5px;font-weight:800;text-transform:uppercase;letter-spacing:.3px;color:#7A6F6A}'
        '.kpi b{display:block;font-size:22px;font-weight:700;margin-top:4px}'
        '.kpi small{display:block;font-size:10px;color:#9A8F89;margin-top:2px}'
        '.sector-row{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:16px}'
        '.scard{background:#fff;border:1px solid #E2D6CE;border-radius:12px;padding:14px 18px}'
        '.scard-title{font-size:10px;font-weight:800;text-transform:uppercase;letter-spacing:.5px;margin-bottom:10px}'
        '.scard-metric{display:flex;justify-content:space-between;padding:5px 0;border-bottom:1px solid #F0EBE5;font-size:12px}'
        '.scard-metric:last-child{border-bottom:0}'
        '.grid2{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-bottom:14px}'
        '.grid3{display:grid;grid-template-columns:1fr 1fr 1fr;gap:14px;margin-bottom:14px}'
        '.card{background:#fff;border:1px solid #E2D6CE;border-radius:12px;padding:18px;box-shadow:0 2px 8px rgba(35,31,32,.06);margin-bottom:14px}'
        '.ct{font-size:10px;font-weight:800;text-transform:uppercase;letter-spacing:.6px;color:#7A6F6A;margin-bottom:14px}'
        'table{width:100%;border-collapse:collapse}'
        'th,td{font-size:11.5px;padding:8px 10px;border-bottom:1px solid #E2D6CE;text-align:left;vertical-align:middle}'
        'th{background:#323E4F;color:#fff;font-weight:700;font-size:10.5px}'
        'tr:nth-child(even) td{background:#FAF7F4}tr:hover td{background:#FFF4EC}'
        'canvas{max-height:200px}'
        '.ai-panel{background:#FFF8E8;border:1.5px solid #ED7D31;border-radius:12px;padding:16px;margin-bottom:14px}'
        'textarea{width:100%;border:1px solid #E2D6CE;border-radius:8px;padding:10px;font-size:12.5px;min-height:80px;resize:vertical;margin-bottom:8px}'
        '.abtn{border:0;border-radius:8px;padding:8px 16px;font-size:12px;font-weight:700;cursor:pointer;background:#ED7D31;color:#fff}'
        '.abtn:disabled{background:#ccc;cursor:default}'
        '.ghost{background:#fff;color:#ED7D31;border:1.5px solid #ED7D31;font-size:11px;padding:5px 10px;margin-right:4px;margin-bottom:4px}'
        '.ai-resp{background:#fff;border:1px solid #E2D6CE;border-radius:8px;padding:14px;font-size:12.5px;line-height:1.6;white-space:pre-wrap;margin-top:10px;display:none}'
        '.taf{display:grid;grid-template-columns:1fr 1fr 1fr 1fr;gap:8px;margin-top:10px}'
        '.taf label{display:block;font-size:10px;font-weight:700;text-transform:uppercase;color:#7A6F6A;margin-bottom:3px}'
        '.taf input,.taf select{width:100%;border:1px solid #E2D6CE;border-radius:8px;padding:7px 9px;font-size:12px}'
        '@media(max-width:1000px){.kpi-row{grid-template-columns:repeat(3,1fr)}.grid2,.grid3,.sector-row{grid-template-columns:1fr}.taf{grid-template-columns:1fr 1fr}}'
        '</style></head><body>'
        '<div class="top">'
        f'<div><div class="brand">mAARifa {APP_VERSION}</div>'
        '<div class="sub">Market Intelligence &amp; Competitive Analysis — AAR Insurance Kenya</div></div>'
        '<div class="nav">'
        '<a href="/">← Engine</a><a href="/dashboard">Dashboard</a>'
        '<a href="/cases">Key Schemes</a><a href="/providers">Providers</a>'
        + (f"<a href='/admin'>⚙ Admin</a>" if is_superadmin(user) else '') +
        '<a href="/logout" style="color:#F0956A">Sign out</a>'
        '</div></div>'
        '<div class="wrap">'
        + _intel_section(user) +

        # ── KPI strip ──
        '<div class="kpi-row">'
        f'<div class="kpi"><span>Tenders Tracked (AAR)</span><b>{s.get("aar_in",0)}</b><small>of {s.get("total_tenders",0)} total in DB</small></div>'
        f'<div class="kpi"><span>AAR Wins (Cheapest Bid)</span><b style="color:#2A6A2A">{s.get("won",0)}</b><small>out of {s.get("aar_in",0)} participations</small></div>'
        f'<div class="kpi"><span>Avg AAR Rank</span><b style="color:#C0392B">{s.get("avg_rank","—")}/{s.get("avg_n","—")}</b><small>1 = cheapest bidder</small></div>'
        f'<div class="kpi"><span>Avg Price Percentile</span><b style="color:#C0392B">{s.get("avg_percentile","—")}%</b><small>0% = always cheapest</small></div>'
        f'<div class="kpi"><span>Times Last / Most Expensive</span><b style="color:#C0392B">{s.get("times_last",0)}x</b><small>out of {s.get("aar_in",0)} tenders</small></div>'
        '</div>'

        # ── Sector split cards ──
        '<div class="sector-row">'
        f'<div class="scard"><div class="scard-title" style="color:#1A3A8A">🏛 Public Sector — {pub_stats.get("schemes",0)} schemes</div>'
        f'<div class="scard-metric"><span>Avg rank</span><b>{pub_stats.get("avg_rank","—")} of {pub_stats.get("avg_n","—")}</b></div>'
        f'<div class="scard-metric"><span>Avg price percentile</span><b style="color:#C06010">{pub_stats.get("avg_percentile","—")}%</b></div>'
        f'<div class="scard-metric"><span>Avg premium vs cheapest</span><b style="color:#C0392B">+{pub_stats.get("avg_vs_cheapest","—")}%</b></div>'
        f'<div class="scard-metric"><span>Times cheapest</span><b style="color:#2A6A2A">{pub_stats.get("times_cheapest",0)}x</b></div>'
        f'<div class="scard-metric"><span>Times last / most expensive</span><b style="color:#C0392B">{pub_stats.get("times_last",0)}x</b></div>'
        '</div>'
        f'<div class="scard"><div class="scard-title" style="color:#6A1A6A">🏢 Private Sector — {priv_stats.get("schemes",0)} schemes</div>'
        f'<div class="scard-metric"><span>Avg rank</span><b>{priv_stats.get("avg_rank","—")} of {priv_stats.get("avg_n","—")}</b></div>'
        f'<div class="scard-metric"><span>Avg price percentile</span><b style="color:#C0392B">{priv_stats.get("avg_percentile","—")}%</b></div>'
        f'<div class="scard-metric"><span>Avg premium vs cheapest</span><b style="color:#C0392B">+{priv_stats.get("avg_vs_cheapest","—")}%</b></div>'
        f'<div class="scard-metric"><span>Times cheapest</span><b style="color:#2A6A2A">{priv_stats.get("times_cheapest",0)}x</b></div>'
        f'<div class="scard-metric"><span>Times last / most expensive</span><b style="color:#C0392B">{priv_stats.get("times_last",0)}x</b></div>'
        '</div>'
        '</div>'

        # ── Charts row ──
        '<div class="grid2">'
        '<div class="card"><div class="ct">Insurer League Table — Average Price Percentile (lower = cheaper)</div>'
        '<canvas id="cLeague"></canvas>'
        '<div style="font-size:10.5px;color:#7A6F6A;margin-top:8px">0% = always cheapest bidder · 100% = always most expensive · Only insurers with 2+ appearances shown</div>'
        '</div>'
        '<div class="card"><div class="ct">AAR Pricing Position Distribution</div>'
        '<canvas id="cGap"></canvas>'
        '<div style="display:flex;gap:12px;margin-top:10px;font-size:10.5px;flex-wrap:wrap">'
        f'<span>🟢 Below market: {gd.get("below_market",0)}</span>'
        f'<span>🟡 Within 10%: {gd.get("within_10",0)}</span>'
        f'<span>🟠 10–30% above: {gd.get("between_10_30",0)}</span>'
        f'<span>🔴 30%+ above: {gd.get("above_30",0)}</span>'
        '</div></div>'
        '</div>'
        '<div class="grid2">'
        '<div class="card"><div class="ct">AAR Gap to Cheapest by Sector (%)</div><canvas id="cSec"></canvas></div>'
        '<div class="card"><div class="ct">Competitor Win Count</div><canvas id="cWins"></canvas></div>'
        '</div>'

        # ── AI Panel ──
        '<div class="ai-panel">'
        f'<div style="font-size:13px;font-weight:800;color:#ED7D31;margin-bottom:8px">🤖 AI Market Intelligence Assistant '
        + (f'<span style="background:#E8F4E8;color:#2A6A2A;border-radius:4px;padding:1px 7px;font-size:10px;font-weight:700">Connected</span>'
           if api_set else
           f'<span style="background:#FFF0F0;color:#C0392B;border-radius:4px;padding:1px 7px;font-size:10px;font-weight:700">Configure API key in Admin</span>') +
        '</div>'
        f'<div style="font-size:11.5px;color:#767171;margin-bottom:10px">The AI has full context of all {s.get("aar_in",0)} tenders. Ask about competitive position, pricing strategy, win opportunities, or sector patterns.</div>'
        '<div style="margin-bottom:8px">'
        '<button class="abtn ghost" onclick="setQ(\'Why is AAR consistently losing tenders? What pattern do you see across the data?\')">Why are we losing?</button>'
        '<button class="abtn ghost" onclick="setQ(\'Which competitors are pricing most aggressively and in which sectors?\')">Competitor strategy</button>'
        '<button class="abtn ghost" onclick="setQ(\'In which tenders was AAR most competitive? What do these have in common?\')">Best opportunities</button>'
        '<button class="abtn ghost" onclick="setQ(\'What specific loading adjustments by sector would most improve our win rate?\')">Pricing recommendations</button>'
        '<button class="abtn ghost" onclick="setQ(\'Compare our public vs private sector performance and explain the difference.\')">Sector comparison</button>'
        '</div>'
        '<textarea id="aiQ" placeholder="Ask anything about competitive position, pricing gaps, win opportunities, or sector strategy..."></textarea>'
        '<button class="abtn" id="aiBtn" onclick="runAI()">🤖 Analyse with AI</button>'
        '<div class="ai-resp" id="aiR"></div>'
        '</div>'

        # ── Insurer League Table (full) ──
        '<div class="card">'
        '<div class="ct">Insurer League Table — All Competitors (2+ appearances, ranked cheapest to most expensive)</div>'
        '<div style="overflow-x:auto"><table>'
        '<tr><th>#</th><th>Insurer</th><th style="text-align:center">Appearances</th>'
        '<th style="text-align:center">Wins</th><th>Avg Price Percentile</th></tr>'
        + league_rows +
        '</table></div></div>'

        # ── Scheme breakdown ──
        '<div class="card">'
        '<div class="ct">All Tenders Where AAR Participated — Ranked Best to Worst Position'
        '<span style="font-size:10px;font-weight:400;color:#9A8F89;margin-left:8px">Click any row to see all bidder premiums</span></div>'
        '<div style="overflow-x:auto"><table>'
        '<tr><th>Scheme</th><th>Sector</th><th style="text-align:center">AAR Rank</th>'
        '<th style="text-align:center">Percentile</th>'
        '<th style="text-align:right">AAR Premium</th>'
        '<th style="text-align:right">Cheapest Bid</th>'
        '<th style="text-align:right">Gap %</th>'
        '<th>Cheapest Insurer</th><th></th></tr>'
        + (scheme_rows or '<tr><td colspan="9" style="text-align:center;padding:20px;color:#9A8F89">No tender data yet. Add results below.</td></tr>') +
        '</table></div></div>'

        # ── Add Tender ──
        '<div class="card">'
        '<div class="ct">Add New Tender Result</div>'
        '<div class="taf">'
        '<div><label>Scheme Name *</label><input id="tS" placeholder="e.g. EACC Group Medical"></div>'
        '<div><label>Sector</label><select id="tSec"><option value="Public">Public</option><option value="Private">Private</option></select></div>'
        '<div><label>Date</label><input type="date" id="tD"></div>'
        '<div><label>Winner</label><input id="tW" placeholder="Winning insurer"></div>'
        '<div><label>Winning Premium (KES)</label><input type="number" id="tWP"></div>'
        '<div><label>AAR Premium (KES)</label><input type="number" id="tAP"></div>'
        '<div><label>Field Size</label><input type="number" id="tF" placeholder="Total bidders"></div>'
        '<div><label>Notes</label><input id="tN" placeholder="Optional context"></div>'
        '</div>'
        '<div style="margin-top:12px;font-size:11px;color:#7A6F6A;margin-bottom:6px">Add individual insurer bids (optional but recommended for accurate analysis):</div>'
        '<div id="bidsWrap"></div>'
        '<div style="display:flex;gap:8px;margin-top:10px">'
        '<button class="abtn ghost" onclick="addBidRow()" style="font-size:11px;padding:6px 12px">+ Add Insurer Bid</button>'
        '<button id="saveTenderBtn" class="abtn" onclick="addTender()">Save Tender</button>'
        '<button class="abtn ghost" onclick="location.reload()" style="font-size:11px;padding:6px 14px;margin-left:auto">↻ Refresh Page</button>'
        '</div>'
        '</div>'

        '</div>'  # end wrap

        '<script>'
        f'const CL={comp_labels},CP={comp_pctile},CW2={comp_wins},CA={comp_apps},SL={sec_labels},SG={sec_gaps},GD={gap_data};'
        'new Chart(document.getElementById("cLeague"),{type:"bar",data:{labels:CL,'
        'datasets:[{label:"Avg percentile (0%=cheapest)",data:CP,'
        'backgroundColor:CP.map(v=>v<30?"#2A6A2A":v<60?"#E8A040":v<85?"#E06010":"#C0392B"),borderRadius:4}]},'
        'options:{indexAxis:"y",responsive:true,plugins:{legend:{display:false}},'
        'scales:{x:{beginAtZero:true,max:100,title:{display:true,text:"Price percentile (%)"}},y:{ticks:{font:{size:10}}}}}});'

        'new Chart(document.getElementById("cGap"),{type:"doughnut",data:{labels:["Below market","Within 10%","10-30% above","30%+ above"],'
        'datasets:[{data:GD,backgroundColor:["#2A6A2A","#5A9A5A","#E8A040","#C0392B"]}]},'
        'options:{responsive:true,plugins:{legend:{position:"right"}}}});'

        'new Chart(document.getElementById("cSec"),{type:"bar",data:{labels:SL,'
        'datasets:[{label:"Avg gap to cheapest %",data:SG,'
        'backgroundColor:SG.map(v=>v<10?"#2A6A2A":v<30?"#E8A040":"#C0392B"),borderRadius:4}]},'
        'options:{responsive:true,plugins:{legend:{display:false}},scales:{y:{beginAtZero:true,title:{display:true,text:"% above cheapest"}}}}});'

        'new Chart(document.getElementById("cWins"),{type:"bar",data:{labels:CL,'
        'datasets:[{label:"Wins",data:CW2,backgroundColor:"#323E4F",borderRadius:4},'
        '{label:"Appearances",data:CA,backgroundColor:"#E2D6CE",borderRadius:4}]},'
        'options:{responsive:true,plugins:{legend:{display:true}},scales:{y:{beginAtZero:true}}}});'

        'function setQ(q){document.getElementById("aiQ").value=q;}'
        'async function runAI(){'
        'const q=document.getElementById("aiQ").value.trim();if(!q)return;'
        'const btn=document.getElementById("aiBtn"),r=document.getElementById("aiR");'
        'btn.disabled=true;btn.textContent="Analysing...";r.style.display="block";r.textContent="Thinking...";'
        'try{'
        'const res=await fetch("/api/ai-market",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({prompt:q})});'
        'const text=await res.text();'
        'let d;try{d=JSON.parse(text);}catch(e){r.textContent="Server error — check Admin logs. Raw: "+text.substring(0,200);btn.disabled=false;btn.textContent="🤖 Analyse with AI";return;}'
        'r.textContent=d.response||(d.error?"Error: "+d.error:"No response received");'
        '}catch(e){r.textContent="Network error: "+e.message;}'
        'btn.disabled=false;btn.textContent="🤖 Analyse with AI";}'

        'let bidCount=0;'
        'function addBidRow(){'
        'const w=document.getElementById("bidsWrap");const i=bidCount++;'
        'const d=document.createElement("div");d.style.cssText="display:flex;gap:8px;margin-bottom:6px;";'
        'd.innerHTML=`<input placeholder="Insurer name" id="bI${i}" style="flex:1;border:1px solid #E2D6CE;border-radius:8px;padding:7px;font-size:12px">`'
        '             +`<input type="number" placeholder="Premium (KES)" id="bP${i}" style="flex:1;border:1px solid #E2D6CE;border-radius:8px;padding:7px;font-size:12px">`'
        '             +`<button onclick="this.parentNode.remove()" style="border:0;background:#FFF0F0;color:#C0392B;border-radius:6px;padding:4px 10px;cursor:pointer">✕</button>`;'
        'w.appendChild(d);}'

        'async function addTender(){'
        'const bids=[];for(let i=0;i<bidCount;i++){'
        'const ins=document.getElementById("bI"+i),pr=document.getElementById("bP"+i);'
        'if(ins&&pr&&ins.value&&pr.value)bids.push({insurer:ins.value.trim(),premium:parseFloat(pr.value)});}'
        'const data={scheme:document.getElementById("tS").value.trim(),'
        'sector:document.getElementById("tSec").value,date:document.getElementById("tD").value,'
        'winner:document.getElementById("tW").value.trim(),'
        'winning_premium:parseFloat(document.getElementById("tWP").value)||null,'
        'aar_premium:parseFloat(document.getElementById("tAP").value)||null,'
        'field_size:parseInt(document.getElementById("tF").value)||null,'
        'notes:document.getElementById("tN").value,bids:bids};'
        'if(!data.scheme)return alert("Scheme name required");'
        'const btn=document.getElementById("saveTenderBtn");'
        'btn.disabled=true;btn.textContent="Saving...";'
        'try{'
        'const res=await fetch("/api/add-tender",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});'
        'const d=await res.json();'
        'if(res.ok&&d.ok){alert("Tender saved successfully.");location.reload();}'
        'else{alert("Save failed: "+(d.error||"Unknown error"));btn.disabled=false;btn.textContent="Save Tender";}'
        '}catch(e){alert("Network error: "+e.message);btn.disabled=false;btn.textContent="Save Tender";}}'

        'async function viewTender(id){'
        'const res=await fetch("/api/tender-detail/"+id);'
        'const d=await res.json();'
        'if(d.error){alert("Could not load: "+d.error);return;}'
        'const t=d.tender,bids=d.bids;'
        'document.getElementById("tdTitle").textContent=t.scheme+" — Full Bidder Breakdown";'
        'document.getElementById("tdMeta").textContent='
        '(t.sector||"")+" | Date: "+(t.submission_date||"").slice(0,10)+" | Winner: "+(t.winner||"—")+" | Field: "+(bids.length)+" insurers";'
        'let rows="<tr><th style=\'text-align:center\'>#</th><th>Insurer</th><th style=\'text-align:right\'>Premium (KES)</th><th style=\'text-align:right\'>vs Cheapest</th><th>Status</th></tr>";'
        'const cheapest=bids.length?bids[0].premium:0;'
        'bids.forEach((b,i)=>{'
        'const isAAR=b.insurer&&b.insurer.toUpperCase().includes("AAR");'
        'const gap=cheapest&&b.premium?(((b.premium-cheapest)/cheapest)*100).toFixed(1):"—";'
        'const gStr=gap!=="—"?(parseFloat(gap)<=0?"Cheapest":`+${gap}%`):"—";'
        'const gCol=gap==="—"?"#231F20":parseFloat(gap)<=0?"#1A5A1A":parseFloat(gap)<=15?"#E8A040":"#C0392B";'
        'rows+=`<tr style="${isAAR?"background:#FFF4E8;font-weight:700":""}">`'
        '+`<td style="text-align:center;color:#7A6F6A;font-weight:600">${b.rank||i+1}</td>`'
        '+`<td style="font-size:12px">${b.insurer||"Unknown"}${isAAR?" <span style=\'background:#ED7D31;color:#fff;border-radius:3px;padding:1px 5px;font-size:9px\'>AAR</span>":""}${b.rank===1?" <span style=\'background:#2A6A2A;color:#fff;border-radius:3px;padding:1px 5px;font-size:9px\'>Winner</span>":""}</td>`'
        '+`<td style="text-align:right;font-variant-numeric:tabular-nums">KES ${Math.round(b.premium||0).toLocaleString()}</td>`'
        '+`<td style="text-align:right;color:${gCol};font-weight:700">${gStr}</td>`'
        '+`<td style="font-size:10.5px;color:#7A6F6A">${b.rank===1?"Winner":isAAR?"AAR":""}</td>`'
        '+"</tr>";});'
        'document.getElementById("tdBids").innerHTML=rows;'
        'document.getElementById("tenderModal").style.display="flex";}'

        'document.addEventListener("keydown",function(e){if(e.key==="Escape")document.getElementById("tenderModal").style.display="none";});'
        '</script>'

        '<!-- Tender Detail Modal -->'
        '<div id="tenderModal" style="display:none;position:fixed;inset:0;background:rgba(0,0,0,.5);z-index:300;align-items:center;justify-content:center" onclick="if(event.target===this)this.style.display=\'none\'">'
        '<div style="background:#fff;border-radius:14px;padding:24px;width:660px;max-width:96vw;max-height:88vh;overflow:auto;box-shadow:0 8px 40px rgba(0,0,0,.25)">'
        '<div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:8px">'
        '<div style="font-size:14px;font-weight:700;color:#231F20" id="tdTitle">Bidder Breakdown</div>'
        '<button onclick="document.getElementById(\'tenderModal\').style.display=\'none\'" style="border:0;background:#F5F0EB;border-radius:8px;padding:5px 12px;cursor:pointer;font-size:13px">✕ Close</button>'
        '</div>'
        '<div style="font-size:11.5px;color:#7A6F6A;margin-bottom:14px;padding:8px 12px;background:#F5F0EB;border-radius:8px" id="tdMeta"></div>'
        '<div style="overflow-x:auto"><table style="width:100%;border-collapse:collapse" id="tdBids"></table></div>'
        '<div style="margin-top:14px;font-size:11px;color:#9A8F89">KES amounts are nominal bid prices. AAR highlighted in orange. Winner highlighted in green.</div>'
        '</div></div>'

        '</body></html>'
    )
