"""mAARifa — AAR Insurance Kenya | Health Intelligence Platform.
Module: tenders  (auto-split from monolithic app.py; bodies unchanged).
"""

import os, json, math, uuid, zipfile, html, smtplib, ssl, sqlite3, hashlib, datetime, random
import secrets, time, csv, io
from datetime import date, timedelta, datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from email.message import EmailMessage
import threading
import logging, logging.handlers

from maarifa.config import DATA
from maarifa.db import get_db

def seed_tender_intelligence():
    conn = get_db()
    if conn.execute('SELECT COUNT(*) FROM tender_results').fetchone()[0] > 0:
        conn.close(); return
    conn.close()
    tpath = os.path.join(DATA, 'tender_intelligence.json')
    if not os.path.exists(tpath): return
    try:
        with open(tpath) as f: tenders = json.load(f)
        conn = get_db()
        for t in tenders:
            tid = uuid.uuid4().hex
            wp  = float(t.get('winning_premium') or 0)
            ap  = float(t.get('aar_premium') or 0) if t.get('aar_premium') else None
            gap = float(ap-wp) if (wp and ap) else None
            gp  = float((ap-wp)/wp*100) if (wp and ap) else None
            outcome = 'won' if (t.get('winner') and 'AAR' in t['winner'].upper()) else ('lost' if t.get('winner') else None)
            conn.execute('INSERT OR IGNORE INTO tender_results (id,submission_date,scheme,sector,winner,winning_premium,aar_premium,aar_participated,aar_rank,field_size,gap_to_winner,gap_pct,outcome,source) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                (tid, str(t.get('date',''))[:10], t.get('scheme'), t.get('sector'),
                 t.get('winner'), wp or None, ap, 1 if t.get('aar_participated') else 0,
                 t.get('aar_rank'), t.get('field_size'), gap, gp, outcome, 'import'))
            for rank, bid in enumerate(sorted([b for b in t.get('bids',[]) if b.get('premium')], key=lambda x: x['premium']), 1):
                conn.execute('INSERT OR IGNORE INTO tender_bids (id,tender_id,insurer,premium,rank,is_aar) VALUES (?,?,?,?,?,?)',
                    (uuid.uuid4().hex, tid, bid['insurer'], float(bid['premium']), rank,
                     1 if 'AAR' in (bid.get('insurer') or '').upper() else 0))
        conn.commit(); conn.close()
        print(f'Seeded {len(tenders)} tenders')
    except Exception as e:
        print(f'Tender seed error: {e}')

def get_tender_summary():
    conn = get_db()

    # ── 1. Scheme-level analysis using actual bid data ─────────────────────
    all_tenders = [dict(r) for r in conn.execute('SELECT * FROM tender_results ORDER BY submission_date DESC').fetchall()]
    all_bids    = [dict(r) for r in conn.execute('SELECT * FROM tender_bids').fetchall()]

    # Group bids by tender
    bids_by_tender = {}
    for b in all_bids:
        bids_by_tender.setdefault(b['tender_id'], []).append(dict(b))

    scheme_results = []   # one entry per tender where AAR had a premium
    for t in all_tenders:
        td   = dict(t)
        bids = bids_by_tender.get(td['id'], [])
        valid = [(b['insurer'], b['premium']) for b in bids if b.get('premium') and b['premium'] > 0]
        if len(valid) < 2:
            continue
        valid.sort(key=lambda x: x[1])
        n = len(valid)

        # Find AAR
        aar_bid = None; aar_rank = None
        for rank, (ins, prem) in enumerate(valid, 1):
            if 'AAR' in (ins or '').upper():
                aar_bid = prem; aar_rank = rank; break

        if aar_bid is None:
            continue

        cheapest      = valid[0][1]
        avg           = sum(p for _, p in valid) / n
        percentile    = round((aar_rank - 1) / (n - 1) * 100, 1) if n > 1 else 0.0
        vs_cheapest   = round((aar_bid - cheapest) / cheapest * 100, 1)
        vs_avg        = round((aar_bid - avg) / avg * 100, 1)

        scheme_results.append({
            'id':               td['id'],
            'scheme':           td['scheme'],
            'sector':           td.get('sector') or 'Unknown',
            'submission_date':  td.get('submission_date') or '',
            'winner':           td.get('winner') or '',
            'winning_premium':  cheapest,
            'cheapest_insurer': valid[0][0],
            'aar_premium':      aar_bid,
            'aar_rank':         aar_rank,
            'n_bidders':        n,
            'market_avg':       round(avg),
            'percentile':       percentile,
            'vs_cheapest_pct':  vs_cheapest,
            'vs_avg_pct':       vs_avg,
            'notes':            td.get('notes') or '',
        })

    # ── 2. Accurate KPI summary ────────────────────────────────────────────
    aar_participated = scheme_results
    pub  = [r for r in aar_participated if (r['sector'] or '').lower() == 'public']
    priv = [r for r in aar_participated if (r['sector'] or '').lower() == 'private']

    def sector_stats(subset):
        if not subset: return {}
        return {
            'schemes':       len(subset),
            'avg_rank':      round(sum(r['aar_rank'] for r in subset) / len(subset), 1),
            'avg_n':         round(sum(r['n_bidders'] for r in subset) / len(subset), 1),
            'avg_percentile':round(sum(r['percentile'] for r in subset) / len(subset), 1),
            'avg_vs_cheapest':round(sum(r['vs_cheapest_pct'] for r in subset) / len(subset), 1),
            'avg_vs_avg':    round(sum(r['vs_avg_pct'] for r in subset) / len(subset), 1),
            'times_cheapest':sum(1 for r in subset if r['aar_rank'] == 1),
            'times_last':    sum(1 for r in subset if r['aar_rank'] == r['n_bidders']),
        }

    all_stats  = sector_stats(aar_participated)
    pub_stats  = sector_stats(pub)
    priv_stats = sector_stats(priv)

    summary = {
        'total_tenders':  len(all_tenders),
        'aar_in':         len(aar_participated),
        'won':            sum(1 for r in aar_participated if r['aar_rank'] == 1),
        'lost':           sum(1 for r in aar_participated if r['aar_rank'] > 1),
        'avg_rank':       all_stats.get('avg_rank'),
        'avg_n':          all_stats.get('avg_n'),
        'avg_gap_pct':    all_stats.get('avg_vs_cheapest'),
        'avg_percentile': all_stats.get('avg_percentile'),
        'times_last':     all_stats.get('times_last'),
    }

    # ── 3. Insurer league table — percentile-based ─────────────────────────
    insurer_stats = {}
    for b in all_bids:
        ins = (b.get('insurer') or '').strip()
        if not ins or 'AAR' in ins.upper(): continue
        key = ins.upper()
        if key not in insurer_stats:
            insurer_stats[key] = {'insurer': ins, 'appearances': 0, 'wins': 0,
                                   'premiums': [], 'percentiles': []}
        insurer_stats[key]['appearances'] += 1
        if b.get('rank') == 1:
            insurer_stats[key]['wins'] += 1
        if b.get('premium'):
            insurer_stats[key]['premiums'].append(b['premium'])

    # Compute percentile per insurer per tender
    for t in all_tenders:
        bids = bids_by_tender.get(t['id'], [])
        valid = [(b['insurer'], b['premium']) for b in bids if b.get('premium') and b['premium'] > 0]
        if len(valid) < 2: continue
        valid.sort(key=lambda x: x[1])
        n = len(valid)
        for rank, (ins, prem) in enumerate(valid, 1):
            key = (ins or '').upper().strip()
            if key in insurer_stats:
                p = (rank - 1) / (n - 1) * 100 if n > 1 else 0
                insurer_stats[key]['percentiles'].append(p)

    competitors = []
    for key, stats in insurer_stats.items():
        if stats['appearances'] < 2: continue
        avg_p = round(sum(stats['percentiles']) / len(stats['percentiles']), 1) if stats['percentiles'] else 50.0
        avg_prem = round(sum(stats['premiums']) / len(stats['premiums'])) if stats['premiums'] else 0
        competitors.append({
            'insurer':     stats['insurer'],
            'appearances': stats['appearances'],
            'wins':        stats['wins'],
            'avg_premium': avg_prem,
            'avg_percentile': avg_p,
        })
    competitors.sort(key=lambda x: x['avg_percentile'])  # cheapest first

    # ── 4. Gap distribution using actual percentile ────────────────────────
    below_market  = sum(1 for r in aar_participated if r['vs_cheapest_pct'] < 0)
    within_10     = sum(1 for r in aar_participated if 0 <= r['vs_cheapest_pct'] < 10)
    between_10_30 = sum(1 for r in aar_participated if 10 <= r['vs_cheapest_pct'] < 30)
    above_30      = sum(1 for r in aar_participated if r['vs_cheapest_pct'] >= 30)

    # ── 5. By sector ──────────────────────────────────────────────────────
    by_sector = []
    sectors_seen = sorted(set(r['sector'] for r in aar_participated if r['sector']))
    for sec in sectors_seen:
        sub = [r for r in aar_participated if r['sector'] == sec]
        by_sector.append({
            'sector':   sec,
            'n':        len(sub),
            'avg_percentile': round(sum(r['percentile'] for r in sub)/len(sub), 1),
            'avg_gap':  round(sum(r['vs_cheapest_pct'] for r in sub)/len(sub), 1),
            'avg_rank': round(sum(r['aar_rank'] for r in sub)/len(sub), 1),
        })

    conn.close()
    return {
        'summary':      summary,
        'pub_stats':    pub_stats,
        'priv_stats':   priv_stats,
        'competitors':  competitors,
        'recent':       sorted(scheme_results, key=lambda x: x['submission_date'], reverse=True)[:30],
        'scheme_results': scheme_results,   # full list for scheme table
        'by_sector':    by_sector,
        'gap_dist':     {
            'below_market':  below_market,
            'within_10':     within_10,
            'between_10_30': between_10_30,
            'above_30':      above_30,
        },
    }

def add_tender_result(data, user):
    tid = uuid.uuid4().hex
    wp  = float(data.get('winning_premium') or 0)
    ap  = float(data.get('aar_premium') or 0) if data.get('aar_premium') else None
    conn = get_db()
    conn.execute("""INSERT INTO tender_results
        (id,submission_date,scheme,sector,industry,winner,winning_premium,aar_premium,
         aar_participated,field_size,gap_to_winner,gap_pct,outcome,notes,added_by,source)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (tid, data.get('date'), data.get('scheme'), data.get('sector'), data.get('industry'),
         data.get('winner'), wp or None, ap, 1 if ap else 0, data.get('field_size'),
         float(ap-wp) if (wp and ap) else None, float((ap-wp)/wp*100) if (wp and ap) else None,
         data.get('outcome'), data.get('notes'), user.get('email'), 'manual'))
    for bid in data.get('bids',[]):
        conn.execute('INSERT INTO tender_bids (id,tender_id,insurer,premium,is_aar) VALUES (?,?,?,?,?)',
            (uuid.uuid4().hex, tid, bid.get('insurer'), bid.get('premium'),
             1 if 'AAR' in (bid.get('insurer') or '').upper() else 0))
    conn.commit(); conn.close()
    return tid
