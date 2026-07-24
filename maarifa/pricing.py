"""mAARifa — AAR Insurance Kenya | Health Intelligence Platform.
Module: pricing  (auto-split from monolithic app.py; bodies unchanged).
"""

import os, json, math, uuid, zipfile, html, smtplib, ssl, sqlite3, hashlib, datetime, random
import secrets, time, csv, io
from datetime import date, timedelta, datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from email.message import EmailMessage
import threading
import logging, logging.handlers

from maarifa.config import INDUSTRY_FACTORS, MICRO_RATES, MICRO_SUBLIMS, RATES
from maarifa.constants import COPAY_FACTORS, LEVY, MICRO_BENEFITS, PHCF, STAMP, TIERS
from maarifa.db import get_db
from maarifa.logging_setup import log_info
from maarifa.platform_admin import get_pricing_soda_limit, get_soda_limit
from maarifa.utils import closest, nflt, nint, stable_quote_id, tier_weight

def _interp_rate(table, limit, tier):
    """Linear interpolation / extrapolation of a rate across the limit curve.

    The rate tables only carry standard limits (100k, 150k, 200k ...). Sales
    routinely need non-standard limits (120k OP, 1.75M IP). The old behaviour
    snapped to the NEAREST standard limit, which silently mis-priced the risk
    (a 120k OP limit was charged at the 100k rate).

    We now fit the rate between the two bracketing standard limits:
      * limit sits between two rows  -> interpolate linearly
      * limit below the lowest row   -> scale down pro-rata from the lowest row
      * limit above the highest row  -> extrapolate on the slope of the top two rows
    """
    if not table:
        return 0.0
    pts = []
    for k, row in table.items():
        try:
            lim = int(k)
        except (TypeError, ValueError):
            continue
        r = float(row.get(tier, 0) or 0)
        pts.append((lim, r))
    if not pts:
        return 0.0
    pts.sort()
    limit = int(limit)

    # exact hit
    for lim, r in pts:
        if lim == limit:
            return r

    lo_lim, lo_r = pts[0]
    hi_lim, hi_r = pts[-1]

    # below the table: pro-rata on the lowest point (rate -> 0 at zero limit)
    if limit < lo_lim:
        if lo_lim <= 0:
            return lo_r
        return max(0.0, lo_r * (limit / lo_lim))

    # above the table: extrapolate along the slope of the last two points
    if limit > hi_lim:
        if len(pts) < 2:
            return hi_r
        p_lim, p_r = pts[-2]
        span = hi_lim - p_lim
        if span <= 0:
            return hi_r
        slope = (hi_r - p_r) / span
        return max(0.0, hi_r + slope * (limit - hi_lim))

    # between two points: straight-line interpolation
    for i in range(len(pts) - 1):
        a_lim, a_r = pts[i]
        b_lim, b_r = pts[i + 1]
        if a_lim <= limit <= b_lim:
            span = b_lim - a_lim
            if span <= 0:
                return a_r
            frac = (limit - a_lim) / span
            return max(0.0, a_r + frac * (b_r - a_r))
    return hi_r

# Benefits whose rate must never exceed the benefit limit itself. Charging a
# premium above the maximum annual payout can never be justified.
_CAP_AT_LIMIT = {'outpatient'}

# Benefits where extrapolation beyond the last table row is bounded. Above the
# ceiling the quote must be referred to Pricing rather than silently priced.
_EXTRAP_CEILING = {'maternity': 500_000}

class LimitOutOfRange(ValueError):
    """Requested limit is beyond what the rate table supports."""
    def __init__(self, benefit, limit, ceiling):
        self.benefit, self.limit, self.ceiling = benefit, limit, ceiling
        super().__init__(
            f"{benefit.replace('_',' ').title()} limit of KES {int(limit):,} exceeds the "
            f"maximum supported limit of KES {int(ceiling):,}. Refer this to Pricing for a manual rate.")

def get_rate(benefit, limit, tier):
    if not limit: return 0.0
    table = RATES.get(benefit, {})
    if not table: return 0.0
    limit = int(limit)

    ceiling = _EXTRAP_CEILING.get(benefit)
    if ceiling and limit > ceiling:
        raise LimitOutOfRange(benefit, limit, ceiling)

    r = _interp_rate(table, limit, tier)

    if benefit in _CAP_AT_LIMIT:
        r = min(r, float(limit))
    return r

def delta_rate(benefit, hi, lo, tier):
    return max(0.0, get_rate(benefit, hi, tier) - get_rate(benefit, lo, tier))

def micro_for(ip):
    """Micro benefit set for an inpatient limit.

    Rounds DOWN to the defined band (a 600k limit takes the 500k band, per
    Mark Bomet), never up — rounding up would grant sub-limits the client has
    not paid for. Below the lowest band, the lowest band applies.
    """
    ip = int(ip or 500000)
    keys = sorted(MICRO_BENEFITS.keys())
    band = keys[0]
    for k in keys:
        if ip >= k:
            band = k
    return MICRO_BENEFITS[band]

# ─────────────────────────────────────────────────────────────────────────
#  BENEFIT SCHEDULE — data driven (data/benefit_schedule.json)
#  Bands key on the OVERALL INPATIENT LIMIT. Nothing here is hardcoded, so
#  the schedule is edited in the JSON / Admin screen, never in Python.
# ─────────────────────────────────────────────────────────────────────────
_SCHED = None

def _load_schedule():
    global _SCHED
    if _SCHED is None:
        import os
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            'data', 'benefit_schedule.json')
        with open(path) as fh:
            _SCHED = json.load(fh)
    return _SCHED

def reload_schedule():
    """Drop the cache so Admin edits take effect without a restart."""
    global _SCHED
    _SCHED = None
    return _load_schedule()

def band_index(ip_limit):
    """Index of the schedule band a given inpatient limit falls into."""
    ip = int(ip_limit or 0)
    bands = _load_schedule()['bands']
    for i, b in enumerate(bands):
        if b['min'] <= ip < b['max']:
            return i
    return len(bands) - 1

def custom_benefits_for(industry=None, product_type=None):
    """Admin-defined benefits (Admin > Master Data). Returns schedule-shaped dicts."""
    try:
        from maarifa.master_data import get_active_custom_benefits
        return get_active_custom_benefits(industry, product_type)
    except Exception:
        return []

def benefit_band(key, ip_limit, industry=None, product_type=None):
    """Resolve one benefit's value for a given inpatient limit.

    Returns a number (KES), or a string where the schedule carries wording.
    Numeric sub-limits are ALWAYS capped at the inpatient limit: a sub-limit
    can never exceed the overall cover. That rule lives here so no individual
    benefit definition can reintroduce it.
    """
    ip = int(ip_limit or 0)
    idx = band_index(ip)
    defs = list(_load_schedule()['benefits']) + list(custom_benefits_for(industry, product_type))
    for b in defs:
        if b.get('key') != key:
            continue
        vals = b.get('values') or []
        if idx >= len(vals):
            return 0
        v = vals[idx]
        # Admin override of a shipped schedule band (Admin > Master Data)
        try:
            from maarifa.master_data import get_overrides
            ov = get_overrides().get(key, {})
            if idx in ov:
                v = ov[idx]
        except Exception:
            pass
        if isinstance(v, dict) and 'pct' in v:
            v = int(round(ip * float(v['pct']) / 100.0))
        if isinstance(v, (int, float)):
            return min(int(v), ip) if ip else int(v)
        return v
    return 0

def schedule_rows(section='inpatient', industry=None, product_type=None):
    """Ordered benefit definitions for a write-up section."""
    defs = list(_load_schedule()['benefits']) + list(custom_benefits_for(industry, product_type))
    rows = [b for b in defs if b.get('section') == section]
    return sorted(rows, key=lambda b: b.get('order', 9999))

def std_newly(ip):

    """Newly Diagnosed Chronic sub-limit for a given inpatient limit.

    Banded per the underwriting table, then HARD-CAPPED at the inpatient limit
    (a sub-limit can never exceed the overall IP limit). Any IP limit below the
    first band therefore gets the full inpatient limit.
        < 1.0M      -> full IP limit
        1.0M - 2.9M -> 1.5M   (capped at IP)
        3.0M - 4.9M -> 2.2M
        5.0M - 6.9M -> 2.5M
        7.0M - 9.9M -> 3.0M
        >= 10M      -> 3.5M
    """
    ip = int(ip or 0)
    if ip <= 0:
        return 0
    if   ip <  1_000_000: band = ip
    elif ip <  3_000_000: band = 1_500_000
    elif ip <  5_000_000: band = 2_200_000
    elif ip <  7_000_000: band = 2_500_000
    elif ip < 10_000_000: band = 3_000_000
    else:                 band = 3_500_000
    return min(band, ip)

def std_pe(ip):
    ip=int(ip or 0)
    if ip<1_000_000: return int(ip*0.5)
    if ip<2_000_000: return 500_000
    if ip==2_000_000: return 600_000
    if ip<5_000_000: return 500_000
    if ip<7_000_000: return 650_000
    if ip<10_000_000: return 750_000
    return 1_100_000

def std_rc(ip):
    ip=int(ip or 0)
    if ip<1_000_000: return 10_000
    if ip<2_000_000: return 14_000
    if ip<5_000_000: return 15_000
    if ip<7_000_000: return 16_000
    if ip<10_000_000: return 20_000
    return 25_000

def std_con(ip):
    ip=int(ip or 0)
    if ip<1_000_000: return 100_000
    if ip<2_000_000: return 150_000
    if ip<5_000_000: return 200_000
    if ip<10_000_000: return 250_000
    return 300_000

def std_le(ip):
    ip=int(ip or 0)
    if ip<=1_000_000: return 75_000
    if ip<3_000_000: return 100_000
    if ip<5_000_000: return 120_000
    if ip<7_000_000: return 150_000
    return 200_000

def panel_factors(panel, tier1):
    if panel == 'Restricted Panel' or tier1: return 0.85, 0.88
    return 1.0, 1.0

def calc(payload):
    cats=[];totals={k:0.0 for k in ['ip','op','den','opt','mat']}
    family_total=0;lives_total=0
    industry=payload.get('industry') or 'Private'
    industry_factor=float(INDUSTRY_FACTORS.get(industry,1.0))
    loading=nflt(payload.get('loading_pct'),100)/100.0

    for idx,raw in enumerate(payload.get('categories',[])):
        product=raw.get('product_type') or 'Standard Corporate'
        micro=(product=='Micro')
        name=(raw.get('name') or f"Category {chr(65+idx)}").strip()
        ip=nint(raw.get('ip_limit'));op=nint(raw.get('op_limit'))
        den=nint(raw.get('den_limit'));opt=nint(raw.get('opt_limit'));mat=nint(raw.get('mat_limit'))
        panel=raw.get('panel') or 'Open Panel'
        tier1=bool(raw.get('tier1_restricted')) and not micro
        den_basis=raw.get('den_basis') or 'Standalone'
        opt_basis=raw.get('opt_basis') or 'Standalone'
        mat_basis=raw.get('mat_basis') or 'In-built within IP'
        cop1=nint(raw.get('copay_tier1'));copo=nint(raw.get('copay_other'))
        copay_factor=COPAY_FACTORS.get((cop1,copo),max(0.78,1-(cop1*0.00008+copo*0.0001)))
        if micro:
            panel_label='Micro Panel';ip_mult=1.0;op_mult=1.0
        else:
            panel_label='Restricted Panel' if (panel=='Restricted Panel' or tier1) else 'Open Panel'
            ip_f,op_f=panel_factors(panel,tier1)
            ip_mult=ip_f*industry_factor;op_mult=op_f*industry_factor
        ip_mult*=loading;op_mult*=loading
        pe_enh=nint(raw.get('pe_enh_limit')) or std_pe(ip)
        rc_enh=nint(raw.get('rc_enh_limit')) or std_rc(ip)
        con_enh=nint(raw.get('con_enh_limit')) or std_con(ip)
        le_enh=nint(raw.get('le_enh_limit')) or std_le(ip)
        pop={t:nint(raw.get('population',{}).get(t)) for t in TIERS}
        families=sum(pop.values());lives=sum(pop[t]*tier_weight(t) for t in TIERS)
        rows=[];subtot={k:0.0 for k in totals}
        for t,h in pop.items():
            # Always emit a rate row for M+0..M+6, even where there is no population
            # on that family size. Sales/clients need the full rate ladder to project
            # premiums if a bigger family joins later. Premium accrues on heads only
            # (subtot += rate*h), so a zero-population tier adds nothing to the totals.
            if not h and int(t.split('+')[1]) > 6: continue
            per_person = bool(raw.get('per_person'))
            rate_tier  = 'M+0' if per_person else t   # per-person always uses M+0 rate
            if micro:
                # Micro: free limit selection, rates from MICRO_RATES.
                # Guiding note 8 of the Micro schedule: THERE ARE NO CO-PAYMENTS
                # under this option, so copay_factor is deliberately not applied.
                mt = 'M+0' if per_person else t   # per-person cover uses the M+0 rate
                ip_rate = get_micro_rate('ip', ip, mt)*loading if ip else 0
                op_rate = get_micro_rate('op', op, mt)*loading if op else 0

                # Dental / Optical on Micro carry published family-shared rates
                # (M+0..M+6) as well as a per-person basis:
                #   Family Shared -> tier rate, charged per family
                #   Per Person    -> M+0 rate, multiplied by lives in the family
                # In-Built folds the benefit into outpatient at the same 0.95
                # factor used on Standard Corporate.
                dp = bool(raw.get('den_per_person'))
                op_pp = bool(raw.get('opt_per_person'))
                w = tier_weight(t)   # lives represented by this family size

                if den:
                    d_raw = get_micro_rate('dental', den, 'M+0')*w if dp else get_micro_rate('dental', den, mt)
                    if den_basis == 'In-Built':
                        den_rate = 0; op_rate += d_raw*0.95*loading
                    else:
                        den_rate = d_raw*loading
                else:
                    den_rate = 0

                if opt:
                    o_raw = get_micro_rate('optical', opt, 'M+0')*w if op_pp else get_micro_rate('optical', opt, mt)
                    if opt_basis == 'In-Built':
                        opt_rate = 0; op_rate += o_raw*0.95*loading
                    else:
                        opt_rate = o_raw*loading
                else:
                    opt_rate = 0

                # Maternity is in-built within the Micro IP rate and is NOT repriced.
                # An enhancement above the schedule limit is referred to Pricing, who
                # apply a loading via the master-data loading registry.
                mat_rate = 0
            else:
                ip_rate=get_rate('inpatient',ip,rate_tier)*ip_mult if ip else 0
                op_rate=get_rate('outpatient',op,rate_tier)*op_mult*copay_factor if op else 0
                # Apply admin-configured rate adjustments by industry
                ip_rate = apply_rate_adjustment(ip_rate, industry, 'inpatient')
                op_rate = apply_rate_adjustment(op_rate, industry, 'outpatient')
                ip_rate+=(delta_rate('pre_existing',pe_enh,std_pe(ip),rate_tier)*ip_mult if pe_enh>std_pe(ip) else 0)
                ip_rate+=(delta_rate('room_charge',rc_enh,std_rc(ip),rate_tier)*ip_mult if rc_enh>std_rc(ip) else 0)
                ip_rate+=(delta_rate('congenital',con_enh,std_con(ip),rate_tier)*ip_mult if con_enh>std_con(ip) else 0)
                ip_rate+=(delta_rate('last_expense',le_enh,std_le(ip),rate_tier)*ip_mult if le_enh>std_le(ip) else 0)
                if den and den_basis=='Standalone': den_rate=apply_rate_adjustment(get_rate('dental',den,rate_tier)*op_mult, industry, 'dental')
                elif den and den_basis=='In-Built': den_rate=0;op_rate+=apply_rate_adjustment(get_rate('dental',den,rate_tier)*0.95*op_mult*copay_factor, industry, 'dental')
                else: den_rate=0
                if opt and opt_basis=='Standalone': opt_rate=apply_rate_adjustment(get_rate('optical',opt,rate_tier)*op_mult, industry, 'optical')
                elif opt and opt_basis=='In-Built': opt_rate=0;op_rate+=apply_rate_adjustment(get_rate('optical',opt,rate_tier)*0.95*op_mult*copay_factor, industry, 'optical')
                else: opt_rate=0
                if mat and mat_basis=='Standalone': mat_rate=apply_rate_adjustment(get_rate('maternity',mat,rate_tier)*ip_mult, industry, 'maternity')
                elif mat and mat_basis=='In-built within IP': mat_rate=0;ip_rate+=apply_rate_adjustment(get_rate('maternity',mat,rate_tier)*ip_mult*0.9, industry, 'maternity')
                else: mat_rate=0
            vals={'ip':ip_rate,'op':op_rate,'den':den_rate,'opt':opt_rate,'mat':mat_rate}
            for k,v in vals.items(): subtot[k]+=v*h;totals[k]+=v*h
            rows.append({'tier':t,'heads':h,**{k+'_rate':v for k,v in vals.items()}})
        result_cat={'name':name,'product_type':product,'panel':panel_label,
            'tier1_restricted':tier1,'ip_limit':ip,'op_limit':op,'den_limit':den,
            'opt_limit':opt,'mat_limit':mat,'den_basis':den_basis,'opt_basis':opt_basis,
            'mat_basis':mat_basis,'pe_enh_limit':pe_enh,'rc_enh_limit':rc_enh,
            'con_enh_limit':con_enh,'le_enh_limit':le_enh,'copay_tier1':cop1,
            'copay_other':copo,'families':families,'lives':lives,'rows':rows,'population':pop,
            'extra_benefits': raw.get('extra_benefits') or [],
            **subtot}
        if micro:
            mb=micro_for(ip)
            result_cat.update({'micro_pre':mb['pre'],'micro_con':mb['con'],'micro_mat':mb['mat'],'micro_le':mb['le'],'micro_op':mb['op'],'micro_den':mb['den']})
        cats.append(result_cat);family_total+=families;lives_total+=lives

    net=sum(totals.values())
    if net<=0: levy=phcf=stamp=gross=0
    else: levy=round(net*LEVY);phcf=round(net*PHCF);stamp=STAMP;gross=round(net+levy+phcf+stamp)
    panels=sorted(set(c['panel'] for c in cats)) if cats else []
    panel_summary=panels[0] if len(panels)==1 else ('Mixed by category' if panels else '—')
    _soda_lim           = get_soda_limit()
    _psoda_lim          = get_pricing_soda_limit()
    soda_breach         = gross >= _soda_lim
    pricing_soda_breach = gross >= _psoda_lim
    return {'id':stable_quote_id(payload),'config':payload,'industry':industry,'categories':cats,
        'totals':totals,'net':net,'levy':levy,'phcf':phcf,'stamp':stamp,'gross':gross,
        'total_families':family_total,'total_lives':lives_total,
        'per_member':gross/lives_total if lives_total else 0,'panel_summary':panel_summary,
        'soda_limit':_soda_lim,'pricing_soda_limit':_psoda_lim,
        'soda_breach':soda_breach,'pricing_soda_breach':pricing_soda_breach,
        'approval_notice':(f"This quotation exceeds the SODA limit of KES 30,000,000. An approval request has been sent to the Pricing team.") if soda_breach else '',
        'actuarial_notice':(f"This quotation exceeds KES 80,000,000 and requires an Actuarial pricing recommendation.") if pricing_soda_breach else ''}

def calc_with_options(payload):
    """
    Multi-option pricing wrapper.
    If payload contains 'options': list of {name, categories}, prices each option separately.
    If payload has only 'categories' (legacy single-option), wraps it in a single option.
    Returns the standard calc() result with an added 'options' key containing per-option results.
    The top-level result reflects the FIRST option (for SODA / docx compatibility).
    """
    options_raw = payload.get('options') or []

    # Legacy single-option payload — promote to options structure
    if not options_raw and payload.get('categories'):
        options_raw = [{'name': 'Option 1', 'categories': payload.get('categories', [])}]

    if not options_raw:
        # Nothing — return empty result
        return calc(payload)

    option_results = []
    for opt in options_raw:
        opt_payload = dict(payload)
        opt_payload['categories'] = opt.get('categories', [])
        opt_r = calc(opt_payload)
        opt_r['option_name'] = opt.get('name') or f"Option {len(option_results)+1}"
        option_results.append(opt_r)

    # Primary result = first option (for SODA threshold, docx generation, save_quote).
    # IMPORTANT: copy it into a new dict before attaching 'options'. If we attached
    # 'options' to option_results[0] itself, then primary['options'][0] would be primary
    # — a circular reference that makes json.dumps() raise "Circular reference detected",
    # which silently 500s /api/price and leaves the UI premium pane at KES 0.
    primary = dict(option_results[0]) if option_results else calc(payload)
    primary['options'] = option_results
    primary['has_multiple_options'] = len(option_results) > 1
    return primary

def micro_ip_sublimits(ip_limit):
    brackets = sorted([int(k) for k in MICRO_SUBLIMS.keys()])
    matched = None
    for b in brackets:
        if ip_limit >= b: matched = b
    if matched is None: matched = brackets[0]
    return MICRO_SUBLIMS.get(str(matched), {})

def get_micro_rate(benefit_type, limit, tier):
    rates_section = MICRO_RATES.get(benefit_type, {})
    if not rates_section:
        return 0.0
    return _interp_rate(rates_section, int(limit or 0), tier)

def get_rate_adjustments():
    """Return all rate adjustments as dict: {(industry, benefit): pct}."""
    conn = get_db()
    rows = conn.execute('SELECT industry,benefit,adjustment_pct FROM rate_adjustments').fetchall()
    conn.close()
    return {(r['industry'], r['benefit']): r['adjustment_pct'] for r in rows}

def get_rate_adjustment(industry, benefit):
    """Get adjustment % for a specific industry+benefit combination."""
    conn = get_db()
    row  = conn.execute(
        'SELECT adjustment_pct FROM rate_adjustments WHERE industry=? AND benefit=?',
        (industry, benefit)
    ).fetchone()
    conn.close()
    return float(row['adjustment_pct']) if row else 0.0

def set_rate_adjustment(industry, benefit, pct, updated_by):
    """Set or update a rate adjustment. pct is a percentage e.g. 10 = +10%, -5 = -5%."""
    conn = get_db()
    existing = conn.execute(
        'SELECT id FROM rate_adjustments WHERE industry=? AND benefit=?',
        (industry, benefit)
    ).fetchone()
    if existing:
        conn.execute(
            "UPDATE rate_adjustments SET adjustment_pct=?,updated_by=?,updated_at=datetime('now') WHERE id=?",
            (float(pct), updated_by, existing['id'])
        )
    else:
        conn.execute(
            'INSERT INTO rate_adjustments (id,industry,benefit,adjustment_pct,updated_by) VALUES (?,?,?,?,?)',
            (uuid.uuid4().hex, industry, benefit, float(pct), updated_by)
        )
    conn.commit(); conn.close()
    log_info(f'[RATES] Adjustment set: {industry}/{benefit} = {pct:+.1f}% by {updated_by}')

def delete_rate_adjustment(adj_id):
    conn = get_db()
    conn.execute('DELETE FROM rate_adjustments WHERE id=?', (adj_id,))
    conn.commit(); conn.close()

def get_all_rate_adjustments_display():
    """Return all adjustments with id for admin display."""
    conn = get_db()
    rows = conn.execute(
        'SELECT * FROM rate_adjustments ORDER BY industry,benefit'
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def apply_rate_adjustment(base_rate, industry, benefit):
    """Apply industry/benefit adjustment to a base rate. Returns adjusted rate."""
    if not industry: return base_rate
    # Check specific industry+benefit first, then industry+ALL, then global
    pct = 0.0
    conn = get_db()
    # Most specific: industry + benefit
    row = conn.execute(
        'SELECT adjustment_pct FROM rate_adjustments WHERE industry=? AND benefit=?',
        (industry, benefit)
    ).fetchone()
    if row:
        pct = float(row['adjustment_pct'])
    else:
        # Industry-wide adjustment (benefit = ALL)
        row2 = conn.execute(
            "SELECT adjustment_pct FROM rate_adjustments WHERE industry=? AND benefit='ALL'",
            (industry,)
        ).fetchone()
        if row2: pct = float(row2['adjustment_pct'])
    conn.close()
    if pct == 0: return base_rate
    return base_rate * (1 + pct / 100.0)
