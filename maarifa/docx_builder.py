"""mAARifa — AAR Insurance Kenya | Health Intelligence Platform.
Module: docx_builder  (auto-split from monolithic app.py; bodies unchanged).
"""

import os, json, math, uuid, zipfile, html, smtplib, ssl, sqlite3, hashlib, datetime, random
import secrets, time, csv, io
from datetime import date, timedelta, datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from email.message import EmailMessage
import threading
import logging, logging.handlers

from maarifa.config import ASSETS
from maarifa.constants import AAR_CHAR, AAR_GREY, AAR_MUTED, AAR_NAVY, AAR_ORANGE, AAR_PEACH, AAR_WHITE, LINE, TIERS
from maarifa.pricing import micro_for, std_newly, benefit_band, schedule_rows
from maarifa.utils import esc, fmt

NS_W='http://schemas.openxmlformats.org/wordprocessingml/2006/main'

NS_R='http://schemas.openxmlformats.org/officeDocument/2006/relationships'

ARIAL = '<w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:cs="Arial"/>'

def p(text='',bold=False,size=19,color=AAR_CHAR,align=None,spacing_after=120):
    jc=f'<w:jc w:val="{align}"/>' if align else ''
    sp=f'<w:spacing w:after="{spacing_after}"/>'
    b='<w:b/>' if bold else ''
    return (f'<w:p><w:pPr>{sp}{jc}</w:pPr><w:r><w:rPr>{b}<w:color w:val="{color}"/>'
            f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>{ARIAL}'
            f'</w:rPr><w:t xml:space="preserve">{esc(text)}</w:t></w:r></w:p>')

def bullet_p(text):
    return (f'<w:p><w:pPr><w:spacing w:after="80"/><w:ind w:left="360" w:hanging="180"/></w:pPr>'
            f'<w:r><w:rPr><w:sz w:val="18"/><w:szCs w:val="18"/>{ARIAL}</w:rPr>'
            f'<w:t xml:space="preserve">• {esc(text)}</w:t></w:r></w:p>')

def page_break(): return '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'

def section_heading(text):
    """Orange banner heading matching corporate doc style."""
    return (f'<w:tbl><w:tblPr><w:tblW w:w="0" w:type="auto"/>'
            f'<w:tblBorders>'
            f'<w:top w:val="none" w:sz="0" w:color="auto"/>'
            f'<w:left w:val="none" w:sz="0" w:color="auto"/>'
            f'<w:bottom w:val="none" w:sz="0" w:color="auto"/>'
            f'<w:right w:val="none" w:sz="0" w:color="auto"/>'
            f'</w:tblBorders></w:tblPr>'
            f'<w:tblGrid><w:gridCol w:w="9500"/></w:tblGrid>'
            f'<w:tr><w:trPr><w:trHeight w:val="480"/></w:trPr>'
            f'<w:tc><w:tcPr><w:tcW w:w="9500" w:type="dxa"/>'
            f'<w:shd w:val="clear" w:color="auto" w:fill="{AAR_ORANGE}"/>'
            f'<w:vAlign w:val="center"/></w:tcPr>'
            f'<w:p><w:pPr><w:spacing w:after="0"/><w:ind w:left="120"/></w:pPr>'
            f'<w:r><w:rPr><w:b/><w:color w:val="{AAR_WHITE}"/>'
            f'<w:sz w:val="22"/><w:szCs w:val="22"/>{ARIAL}</w:rPr>'
            f'<w:t>{esc(text)}</w:t></w:r></w:p>'
            f'</w:tc></w:tr></w:tbl>'
            f'<w:p><w:pPr><w:spacing w:after="80"/></w:pPr></w:p>')

def image_para(rid,name,w_px,h_px,max_emu=6_200_000):
    cx=int(max_emu);cy=int(max_emu*h_px/w_px)
    return (f'<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:after="180"/></w:pPr><w:r><w:drawing>'
            f'<wp:inline xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" distT="0" distB="0" distL="0" distR="0">'
            f'<wp:extent cx="{cx}" cy="{cy}"/><wp:docPr id="1" name="{esc(name)}"/>'
            f'<wp:cNvGraphicFramePr><a:graphicFrameLocks xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" noChangeAspect="1"/></wp:cNvGraphicFramePr>'
            f'<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            f'<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            f'<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            f'<pic:nvPicPr><pic:cNvPr id="0" name="{esc(name)}"/><pic:cNvPicPr/></pic:nvPicPr>'
            f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
            f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
            f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>'
            f'</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>')

def cell_xml(text,fill=None,color=AAR_CHAR,bold=False,width=None,align='left',size=17):
    shd=f'<w:shd w:val="clear" w:color="auto" w:fill="{fill}"/>' if fill else ''
    tcw=f'<w:tcW w:w="{width}" w:type="dxa"/>' if width else ''
    jc=f'<w:jc w:val="{align}"/>'
    b='<w:b/>' if bold else ''
    return (f'<w:tc><w:tcPr>{tcw}{shd}<w:vAlign w:val="center"/></w:tcPr>'
            f'<w:p><w:pPr><w:spacing w:after="60" w:before="60"/>{jc}</w:pPr>'
            f'<w:r><w:rPr>{b}<w:color w:val="{color}"/>'
            f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>{ARIAL}'
            f'</w:rPr><w:t xml:space="preserve">{esc(text)}</w:t></w:r></w:p></w:tc>')

def build_table(rows, header_fill=AAR_ORANGE, alt_fill=AAR_PEACH, widths=None, size=17):
    if not rows: return ''
    n_cols=len(rows[0])
    if widths is None: widths=[max(800,int(9500/n_cols))]*n_cols
    grid=''.join(f'<w:gridCol w:w="{w}"/>' for w in widths)
    trs=[]
    for i,row in enumerate(rows):
        cells=[]
        for j,v in enumerate(row):
            if i==0:
                fill=header_fill; color=AAR_WHITE; bold=True; align='center'
            else:
                fill=alt_fill if i%2==0 else AAR_WHITE
                color=AAR_CHAR; bold=(j==0)
                align='right' if (isinstance(v,(int,float)) and j>0) else 'left'
            cells.append(cell_xml(str(v),fill=fill,color=color,bold=bold,
                                  width=widths[j],align=align,size=size))
        trs.append(f'<w:tr><w:trPr><w:cantSplit/></w:trPr>{"".join(cells)}</w:tr>')
    border=(f'<w:tblBorders>'
            f'<w:top w:val="single" w:sz="4" w:color="{LINE}"/>'
            f'<w:left w:val="single" w:sz="4" w:color="{LINE}"/>'
            f'<w:bottom w:val="single" w:sz="4" w:color="{LINE}"/>'
            f'<w:right w:val="single" w:sz="4" w:color="{LINE}"/>'
            f'<w:insideH w:val="single" w:sz="4" w:color="{LINE}"/>'
            f'<w:insideV w:val="single" w:sz="4" w:color="{LINE}"/>'
            f'</w:tblBorders>')
    return (f'<w:tbl><w:tblPr><w:tblW w:w="0" w:type="auto"/>'
            f'<w:tblLayout w:type="autofit"/>{border}</w:tblPr>'
            f'<w:tblGrid>{grid}</w:tblGrid>{"".join(trs)}</w:tbl>'
            f'<w:p><w:pPr><w:spacing w:after="120"/></w:pPr></w:p>')

def lim(v): return f'KES {fmt(v)}' if v else '–'

def all_categories(r):
    """Every category across EVERY option.

    A multi-option quote must document the limits offered in all options, not
    just the first. Previously these helpers read r['categories'] (option 1
    only), so options 2 and 3 were missing from every benefit table.
    """
    cats = []
    for o in (r.get('options') or []):
        cats.extend(o.get('categories') or [])
    if not cats:
        cats = list(r.get('categories') or [])
    return cats

def _enh(cats, L, key, default=0):
    """Highest pricing-team enhancement across categories on this limit."""
    vals = [c.get(key) or 0 for c in cats if c.get('ip_limit') == L]
    return max(vals) if vals else default

def ip_limits(r):
    return sorted(set(c['ip_limit'] for c in all_categories(r)
                      if c.get('product_type') != 'Micro' and c.get('ip_limit')))

def op_limit_rows(r):
    limits=sorted(set(c['op_limit'] for c in all_categories(r)
                      if c.get('product_type')!='Micro' and c.get('op_limit')))
    return [{'limit':L,'check':10_000 if L<=100_000 else (15_000 if L<200_000 else 20_000),
             'appl':30_000 if L<=100_000 else (40_000 if L<200_000 else 50_000)} for L in limits]

def micro_limit_rows(r):
    """Micro benefit rows. Uses the limits actually QUOTED for outpatient,
    dental and optical rather than the schedule defaults, so the micro table
    can no longer contradict the Summary of Benefits."""
    cats=[c for c in all_categories(r) if c.get('product_type')=='Micro' and c.get('ip_limit')]
    limits=sorted(set(c['ip_limit'] for c in cats))
    out=[]
    for L in limits:
        base=dict(micro_for(L)); base['limit']=L
        mine=[c for c in cats if c['ip_limit']==L]
        for src,key in [('op_limit','op'),('den_limit','den'),('opt_limit','opt'),('mat_limit','mat')]:
            vals=[c.get(src) or 0 for c in mine]
            if any(vals): base[key]=max(vals)
        out.append(base)
    return out

def ip_benefit_table(r, industry=None):
    """Inpatient benefit table rendered from data/benefit_schedule.json.

    Every row and every band comes from the schedule file, so the write-up can
    no longer drift from the signed document, and Admin-defined benefits appear
    automatically.
    """
    limits = ip_limits(r)
    if not limits: return []
    cats = [c for c in all_categories(r) if c.get('product_type')!='Micro']
    rows = [['Cover'] + [lim(L) for L in limits]]
    ENH = {'rc':'rc_enh_limit','pre':'pe_enh_limit','con':'con_enh_limit','le':'le_enh_limit'}
    for b in schedule_rows('inpatient', industry, 'Standard Corporate'):
        key = b.get('key')
        if key in ('cover','ward'): continue
        cells=[]
        for L in limits:
            v = benefit_band(key, L, industry, 'Standard Corporate')
            if key in ENH:
                v = max(int(v or 0), int(_enh(cats, L, ENH[key]) or 0)) if isinstance(v,(int,float)) else v
                if isinstance(v,(int,float)): v = min(v, L)
            if key == 'rc':
                ward = benefit_band('ward', L, industry, 'Standard Corporate')
                cells.append(f"{ward}, max KES {fmt(v)}/night")
            elif isinstance(v,(int,float)):
                cells.append(lim(v))
            else:
                cells.append(str(v))
        rows.append([b['label']] + cells)
    return rows

def build_docx(r, path):
    """
    Generate the AAR quotation Word document.
    If r['options'] contains multiple options, each is rendered as a separate
    pricing section with its own summary table, benefit table, and premium.
    Single-option quotes render exactly as before.
    """
    cfg  = r['config']
    # Resolve the categories for the primary option display
    options = r.get('options') or [r]  # multi-option or single
    cats = r['categories']  # primary option categories for the opening letter scope
    body = []
    client      = (cfg.get('client') or 'Client / Insured').strip()
    scheme_name = (cfg.get('scheme_name') or cfg.get('client') or 'Group Medical Scheme').strip()
    broker      = (cfg.get('broker') or 'Broker / Intermediary').strip()
    qdate       = cfg.get('date_str') or str(date.today())
    valid       = cfg.get('valid_until') or str(date.today()+timedelta(days=60))
    preparer    = cfg.get('prepared_by') or '[Name]'
    jobtitle    = cfg.get('job_title') or '[Job Title]'

    # ── Opening letter ─────────────────────────────────────────────────────
    # Clean addressee block: date, then The Management / Insured / Nairobi, then salutation.
    body.append(p(qdate, size=18, spacing_after=160))
    body.append(p('The Management,', bold=True, size=18, spacing_after=20))
    body.append(p(f'{client},', bold=True, size=18, spacing_after=20))
    body.append(p('Nairobi.', size=18, spacing_after=160))
    body.append(p('Dear Sir/Madam,', size=18, spacing_after=120))

    # ── RE: banner ──
    body.append(build_table(
        [[f'RE: PROPOSAL FOR GROUP MEDICAL INSURANCE — {client.upper()}']],
        header_fill=AAR_ORANGE, widths=[9500], size=22
    ))

    body.append(p(f"Scheme: {scheme_name}", bold=True, size=19, spacing_after=40))
    body.append(p("We are glad to provide a quotation customized out of our AAR Corporate & Group Health Insurance Solution.",size=19,spacing_after=80))
    body.append(p("The AAR Corporate and Health Insurance Solution is a comprehensive package which offers all-time enhancements beyond your specifications of cover.",size=19,spacing_after=120))

    # ── Why AAR ──
    body.append(build_table([
        ['Wellness & Check-ups','We value wellness, and have ensured that Health Check-ups is part of your cover, both inpatient and outpatient. Chronic Conditions covers are enhanced to guarantee quality treatment.'],
        ['Flexibility & Customisation','We work with you to design the cover to match the unique needs of your organisation. The proposal comes with standard high limits for Chronic Conditions and Transplants.'],
        ['Dedicated Relationship Manager & 24/7 Availability','We are relationship-centred, with a dedicated Relationship Manager and availability via Contact Centre; web, social media and telephone.'],
        ['Comprehensive, Wide & Flexible Provider Panel','Countrywide, and across East Africa. We continuously update our panel to ensure convenience and welcome client recommendations.'],
        ['Overseas Referral + Air Ticket & Accommodation','We ensure clients referred for overseas treatment receive the necessary support to focus on recuperation.'],
    ], header_fill=AAR_ORANGE, alt_fill=AAR_PEACH, widths=[2800,6700], size=17))

    body.append(p("We are glad and available to discuss this proposal further with you. Do not hesitate to contact the undersigned for any clarifications.", size=18, spacing_after=200))

    # ── Cover Scope ──
    body.append(section_heading('Cover Scope & Structure'))
    def _scope_table(cs):
        rows=[['Benefit']+[c['name'] for c in cs],
              ['Product Type']+[c['product_type'] for c in cs],
              ['Overall Inpatient Limit']+[lim(c['ip_limit']) for c in cs],
              ['Outpatient']+[lim(c['op_limit']) for c in cs],
              ['Maternity']+[(lim(c['mat_limit'])+('*' if c['mat_basis']=='In-built within IP' and c['mat_limit'] else '')) for c in cs],
              ['Dental']+[lim(c['den_limit']) for c in cs],
              ['Optical']+[lim(c['opt_limit']) for c in cs],
              ['Provider Panel']+[c['panel'] for c in cs]]
        if any(c.get('copay_tier1') or c.get('copay_other') for c in cs):
            rows.append(['OP Copay']+[(f"Tier 1: KES {fmt(c['copay_tier1'])}, Other: KES {fmt(c['copay_other'])}" if c.get('copay_tier1') or c.get('copay_other') else 'None') for c in cs])
        return rows

    _multi = bool(r.get('options')) and len(r.get('options') or []) > 1
    if _multi:
        # One Summary of Benefits per option. Previously only option 1 printed,
        # so options 2 and 3 were invisible to the client.
        for oi, o in enumerate(r['options'], 1):
            ocs = o.get('categories') or []
            if not ocs: continue
            body.append(section_heading(f"Summary of Benefits — {o.get('name') or f'Option {oi}'}"))
            body.append(build_table(_scope_table(ocs), header_fill=AAR_ORANGE, alt_fill=AAR_PEACH, size=16))
    else:
        body.append(section_heading('Summary of Benefits'))
        body.append(build_table(_scope_table(cats), header_fill=AAR_ORANGE, alt_fill=AAR_PEACH, size=16))
    if any(c.get('mat_basis')=='In-built within IP' and c.get('mat_limit') for c in all_categories(r)):
        body.append(p('* Maternity is priced in-built within the Inpatient benefit.',size=16,color=AAR_MUTED,spacing_after=80))

    # ── Inpatient ──
    ipr = ip_limits(r)
    if ipr:
        body.append(section_heading('Inpatient Cover'))
        body.append(p('We offer this as the primary scope of cover. Benefits such as outpatient, dental, optical and maternity are optional. The inpatient cover caters for general services including hospital accommodation, doctor\'s fees, ICU/HDU, theatre, drugs, diagnostics, physiotherapy, road and air ambulance, and emergency evacuation within East Africa.',size=18,spacing_after=120))
        body.append(section_heading('Inpatient Cover Limits'))
        ip_rows = ip_benefit_table(r, cfg.get('industry'))
        # Pricing-team ad-hoc enhancements per category (incl. free-text benefits)
        all_extra = {}
        for c in all_categories(r):
            for eb in (c.get('extra_benefits') or []):
                ben = (eb.get('benefit') or '').strip()
                if not ben: continue
                all_extra.setdefault(ben, {})[c.get('name','')] = f"{eb.get('value','')} ({eb.get('basis','')})"
        for ben, cat_vals in all_extra.items():
            row_vals = []
            for L in ipr:
                match = [c for c in all_categories(r) if c.get('ip_limit') == L and c.get('name') in cat_vals]
                row_vals.append(cat_vals.get(match[0]['name'], '—') if match else '—')
            ip_rows.append([ben] + row_vals)
        body.append(build_table(ip_rows, header_fill=AAR_ORANGE, alt_fill=AAR_PEACH, size=14))

    # ── Micro ──
    mr=micro_limit_rows(r)
    if mr:
        body.append(section_heading('Micro Health Option — Benefit Schedule'))
        from maarifa.constants import MICRO_EXTRA
        # round DOWN to the defined band: take the LARGEST band <= L
        _mx = lambda k, L: MICRO_EXTRA[k].get(max([b for b in MICRO_EXTRA[k] if b <= L] or [min(MICRO_EXTRA[k])]))
        body.append(build_table([['Benefit']+[lim(x['limit']) for x in mr],
                                  ['Provider Panel']+[MICRO_EXTRA['panel'] for _ in mr],
                                  ['Hospital Accommodation']+[MICRO_EXTRA['ward'] for _ in mr],
                                  ['Pre-existing / Chronic']+[lim(x['pre']) for x in mr],
                                  ['Pre-terms & Congenital']+[lim(x['con']) for x in mr],
                                  ['Inpatient Dental Ailments']+[lim(_mx('dental_ip', x['limit'])) for x in mr],
                                  ['Inpatient Optical Ailments']+[lim(_mx('optical_ip', x['limit'])) for x in mr],
                                  ['Accident Related Dental & Optical']+[MICRO_EXTRA['accident_dent_opt'] for _ in mr],
                                  ['Maternity (in-built)']+[lim(x['mat']) for x in mr],
                                  ['Psychiatry']+[lim(int(x['limit']*MICRO_EXTRA['psych_pct']/100)) for x in mr],
                                  ['Lodger Fees']+[MICRO_EXTRA['lodger'] for _ in mr],
                                  ['Last Expense']+[lim(x['le'])+' per family' for x in mr],
                                  ['Outpatient']+[lim(x['op']) for x in mr],
                                  ['Dental']+[lim(x['den']) for x in mr],
                                  ['Optical']+[lim(x['opt']) for x in mr]],
                                 header_fill=AAR_ORANGE, alt_fill=AAR_PEACH, size=15))

    # ── Outpatient ──
    opr=op_limit_rows(r)
    if opr:
        body.append(section_heading('Outpatient Cover'))
        body.append(p('Outpatient cover provides for all non-hospitalisation medical needs including GP and specialist consultations, laboratory investigations, diagnostic tests, prescribed medication, physiotherapy, and day-care surgery under local anaesthesia.',size=18,spacing_after=120))
        body.append(section_heading('Outpatient Benefit Limits'))
        op_tbl=[['Cover']+[lim(x['limit']) for x in opr],
                ['General Outpatient Services']+['Covered' for _ in opr],
                ['Medical Check-ups (Staff & Spouse)']+[lim(x['check']) for x in opr],
                ['PAP Smear / PSA / Mammogram']+['Covered, once per year' for _ in opr],
                ['Pre-existing & Chronic Conditions']+['Covered' for _ in opr],
                ['Vaccines (KEPI & Baby Friendly)']+['Up to KES 10,000' for _ in opr],
                ['Routine Antenatal & Post-natal']+['Covered' for _ in opr],
                ['General Counselling']+['Covered' for _ in opr],
                ['Day Care Surgery (local anaesthesia)']+['Covered' for _ in opr],
                ['Supplements (pre-approved)']+['Covered, on Pre-Approval' for _ in opr],
                ['Emergency Ambulance']+['Covered' for _ in opr],
                ['External Appliances (pre-approved)']+[lim(x['appl'])+' on Pre-Approval' for x in opr]]
        body.append(build_table(op_tbl, header_fill=AAR_ORANGE, alt_fill=AAR_PEACH, size=14))

    # ── Ancillary ──
    den_limits=sorted(set(c['den_limit'] for c in cats if c.get('den_limit') and c['product_type']!='Micro'))
    opt_limits=sorted(set(c['opt_limit'] for c in cats if c.get('opt_limit') and c['product_type']!='Micro'))
    mat_limits=sorted(set(c['mat_limit'] for c in cats if c.get('mat_limit') and c['product_type']!='Micro'))

    if den_limits:
        body.append(section_heading('Dental Cover'))
        body.append(p('General scope: dental consultation, anaesthetist fees, X-ray, root canal, fillings, extractions, dentures, scaling and dental emergency.',size=17,spacing_after=100))
        body.append(section_heading('Dental Benefit Limits'))
        body.append(build_table([['Dental Limit']+[lim(x) for x in den_limits],
                                  ['Overall Limit']+[lim(x) for x in den_limits],
                                  ['Basis']+['Standalone / Within OP' for _ in den_limits]],
                                 header_fill=AAR_ORANGE, alt_fill=AAR_PEACH, size=15))

    if opt_limits:
        body.append(section_heading('Optical Cover'))
        body.append(p('General scope: eye treatment, lens and frames including replacements, optical prescriptions and consultations.',size=17,spacing_after=100))
        body.append(section_heading('Optical Benefit Limits'))
        body.append(build_table([['Optical Limit']+[lim(x) for x in opt_limits],
                                  ['Overall Limit']+[lim(x) for x in opt_limits],
                                  ['Frames Limit']+[lim(7_500 if x<=10_000 else (10_000 if x<=15_000 else (15_000 if x<=20_000 else 17_500))) for x in opt_limits],
                                  ['Basis']+['Standalone / Within OP' for _ in opt_limits]],
                                 header_fill=AAR_ORANGE, alt_fill=AAR_PEACH, size=15))

    if mat_limits:
        body.append(section_heading('Maternity Cover'))
        body.append(p('Caters for normal delivery, elective and subsequent caesarean sections, and maternity related complications. Maternity and first-ever emergency C-Section benefits are mutually exclusive.',size=17,spacing_after=100))
        body.append(section_heading('Maternity Benefit Limits'))
        body.append(build_table([['Cover Limit']+[lim(x) for x in mat_limits],
                                  ['First Ever Emergency C-Section']+[lim(x+50_000) for x in mat_limits],
                                  ['Maternity Complications']+['By IP limit band' for _ in mat_limits],
                                  ['Basis']+['Standalone / In-built within IP' for _ in mat_limits]],
                                 header_fill=AAR_ORANGE, alt_fill=AAR_PEACH, size=15))

    # ── Population Summary ──
    body.append(section_heading('1. Population Summary'))
    used_tiers=[t for t in TIERS if any(c['population'].get(t,0) for c in cats)] or ['M+0']
    pop_rows=[['Category']+used_tiers+['Families','Lives']]
    tots={t:0 for t in used_tiers}
    for c in cats:
        row=[c['name']]
        for t in used_tiers:
            v=c['population'].get(t,0);tots[t]+=v;row.append(fmt(v) if v else '–')
        row+=[fmt(c['families']),fmt(c['lives'])];pop_rows.append(row)
    pop_rows.append(['TOTAL']+[fmt(tots[t]) if tots[t] else '–' for t in used_tiers]+[fmt(r['total_families']),fmt(r['total_lives'])])
    body.append(build_table(pop_rows, header_fill=AAR_ORANGE, alt_fill=AAR_PEACH, size=15))

    # ── Unit Rates ──
    body.append(section_heading('2. Final Unit Rates (Annual Premium per Family, KES)'))
    ur_rows=[['Category','Benefit','Limit']+['M+0','M+1','M+2','M+3','M+4','M+5','M+6']]
    for c in cats:
        by={row['tier']:row for row in c['rows']}
        for label,lk,rk in [('Inpatient','ip_limit','ip_rate'),('Outpatient','op_limit','op_rate'),('Dental','den_limit','den_rate'),('Optical','opt_limit','opt_rate')]:
            if c.get(lk):
                ur_rows.append([c['name'],label,fmt(c[lk])]+[fmt(by.get(t,{}).get(rk,0)) if by.get(t,{}).get(rk,0) else '–' for t in ['M+0','M+1','M+2','M+3','M+4','M+5','M+6']])
        if c.get('mat_limit') and c.get('mat_basis')=='Standalone':
            ur_rows.append([c['name'],'Maternity',fmt(c['mat_limit'])]+[fmt(by.get(t,{}).get('mat_rate',0)) if by.get(t,{}).get('mat_rate',0) else '–' for t in ['M+0','M+1','M+2','M+3','M+4','M+5','M+6']])
    body.append(build_table(ur_rows, header_fill=AAR_ORANGE, alt_fill=AAR_PEACH, size=13))

    # ── Premium Summary — per option ──────────────────────────────────────────
    if r.get('has_multiple_options') and len(options) > 1:
        body.append(section_heading('3. Summary of Premiums by Option'))
        for opt_r in options:
            opt_name = opt_r.get('option_name', 'Option')
            opt_cats = opt_r.get('categories', [])
            body.append(p(opt_name, bold=True, size=17, spacing_after=40))
            opt_rows = [['Benefit', 'Cover Type', f'{opt_name} Premium (KES)']]
            if opt_r['totals'].get('ip'):  opt_rows.append(['Inpatient','Insured',fmt(opt_r['totals']['ip'])])
            if opt_r['totals'].get('op'):  opt_rows.append(['Outpatient','Insured',fmt(opt_r['totals']['op'])])
            if any(c.get('den_limit') and c.get('den_basis')=='Standalone' for c in opt_cats):
                if opt_r['totals'].get('den'): opt_rows.append(['Dental','Insured',fmt(opt_r['totals']['den'])])
            if any(c.get('opt_limit') and c.get('opt_basis')=='Standalone' for c in opt_cats):
                if opt_r['totals'].get('opt'): opt_rows.append(['Optical','Insured',fmt(opt_r['totals']['opt'])])
            if any(c.get('mat_limit') and c.get('mat_basis')=='Standalone' for c in opt_cats):
                if opt_r['totals'].get('mat'): opt_rows.append(['Maternity','Insured',fmt(opt_r['totals']['mat'])])
            opt_rows += [['Training Levy','',fmt(opt_r['levy'])],
                         ['P.H.C.F','',fmt(opt_r['phcf'])],
                         ['Stamp Duty','',fmt(opt_r['stamp'])],
                         [f'TOTAL — {opt_name} (KES)','',fmt(opt_r['gross'])]]
            body.append(build_table(opt_rows, header_fill=AAR_ORANGE, alt_fill=AAR_PEACH, size=16))
    else:
        body.append(section_heading('3. Summary of Premiums'))
        prem_rows = [['Benefit', 'Cover Type', 'Quoted Premium (KES)']]
        if r['totals'].get('ip'):  prem_rows.append(['Inpatient','Insured',fmt(r['totals']['ip'])])
        if r['totals'].get('op'):  prem_rows.append(['Outpatient','Insured',fmt(r['totals']['op'])])
        if any(c.get('den_limit') and c.get('den_basis')=='Standalone' for c in cats):
            if r['totals'].get('den'): prem_rows.append(['Dental','Insured',fmt(r['totals']['den'])])
        if any(c.get('opt_limit') and c.get('opt_basis')=='Standalone' for c in cats):
            if r['totals'].get('opt'): prem_rows.append(['Optical','Insured',fmt(r['totals']['opt'])])
        if any(c.get('mat_limit') and c.get('mat_basis')=='Standalone' for c in cats):
            if r['totals'].get('mat'): prem_rows.append(['Maternity','Insured',fmt(r['totals']['mat'])])
        prem_rows += [['Training Levy','',fmt(r['levy'])],['P.H.C.F','',fmt(r['phcf'])],
                      ['Stamp Duty','',fmt(r['stamp'])],['TOTAL PREMIUM (KES)','',fmt(r['gross'])]]
        body.append(build_table(prem_rows, header_fill=AAR_ORANGE, alt_fill=AAR_PEACH, size=16))
    body.append(p(f"This proposal is valid for 60 days from {qdate}. Premiums are predicated on the group size, cover structure and limits detailed above. Any change will result in revised premiums.",size=18,spacing_after=160))

    # ── Sign-Off ──
    body.append(section_heading('Sign-Off'))
    body.append(p('Thank you for considering AAR Insurance as your medical insurance provider. We look forward to providing exceptional healthcare coverage for your group. Please do not hesitate to contact us for any clarifications.',size=18,spacing_after=160))
    body.append(p('Yours faithfully,',size=18,spacing_after=280))
    body.append(p(preparer,bold=True,size=19,spacing_after=0))
    body.append(p(jobtitle,size=18,spacing_after=0))
    body.append(p('AAR Insurance Kenya Limited',size=18,spacing_after=280))
    body.append(p('____________________________',size=18,color=AAR_MUTED,spacing_after=0))
    body.append(p('Signature',size=16,color=AAR_MUTED,spacing_after=0))

    # ── T&Cs ──
    body.append(page_break())
    body.append(section_heading('General Terms & Conditions'))
    body.append(build_table([['Item','Description'],
        ['Eligibility','Members aged birth to 64 years. Existing members remain up to age 70. Dependents include spouse and eligible children.'],
        ['Waiting Periods','All waiting periods have been waived unless otherwise stated.'],
        ['SHIF','All eligible members must hold valid SHIF membership. Bills are settled net of applicable rebates.'],
        ['Premium Payment','Premiums are payable upfront unless otherwise approved by AAR Insurance.'],
        ['Territorial Limit','Kenya, Uganda, Rwanda and South Sudan. Emergency claims outside this scope may be submitted for reimbursement subject to policy terms.'],
        ['Provider Panel',r.get('panel_summary','Open Panel')+'. Members are restricted to AAR-appointed service providers unless otherwise agreed.'],
        ['Reimbursements','Allowed in genuine emergencies where no panel provider is available. Inpatient reimbursements are limited to 80% of total cost unless agreed otherwise.'],
        ['Policy Validity','12 months unless cancelled by either party giving one month notice.']],
        header_fill=AAR_ORANGE, alt_fill=AAR_PEACH, size=16))

    body.append(section_heading('General Exclusions'))
    for e in ['Cosmetic or beauty treatment and surgery.','Claims from non-accredited facilities or unauthorised referrals.','Pandemics and epidemics except as specifically provided, and natural disasters.','Weight management treatments and drugs.','Professional and hazardous sports participation.','Family planning except where specifically covered.','Self-prescribed or self-referred treatment.','Experimental or unproven treatment.','Dental: crowns, bridges, orthodontics and replacement of existing dentures unless due to accident.','Optical: broken or lost spectacles, designer frames and non-medically indicated specialty lenses.']:
        body.append(bullet_p(e))

    # ── About AAR ──
    body.append(section_heading('About AAR Insurance Kenya'))
    body.append(image_para('rId21','About AAR',1407,721))
    body.append(image_para('rId22','Part of a Stronger Brand',1396,736))
    body.append(image_para('rId23','Wellness Focused',1264,778))

    # ── Assemble ──
    body_xml=''.join(body)
    # ── Assemble DOCX — no header image, clean orange rule on all pages ──
    body_xml = ''.join(body)

    # Single header: orange bottom rule, no image, works reliably everywhere
    header_xml = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:hdr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
        f' xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<w:p>'
        f'<w:pPr>'
        f'<w:spacing w:before="0" w:after="60"/>'
        f'<w:pBdr>'
        f'<w:bottom w:val="single" w:sz="12" w:space="4" w:color="{AAR_ORANGE}"/>'
        f'</w:pBdr>'
        f'</w:pPr>'
        f'<w:r><w:rPr>'
        f'<w:color w:val="{AAR_ORANGE}"/>'
        f'<w:sz w:val="16"/><w:szCs w:val="16"/>'
        f'<w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:cs="Arial"/>'
        f'</w:rPr>'
        f'<w:t>AAR Insurance Kenya Limited</w:t></w:r>'
        f'</w:p>'
        f'</w:hdr>'
    )

    hdr_rels = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"/>'
    )

    sect = (
        f'<w:sectPr>'
        f'<w:headerReference w:type="default" r:id="rIdHdr"/>'
        f'<w:pgSz w:w="11906" w:h="16838"/>'
        f'<w:pgMar w:top="1100" w:right="900" w:bottom="900" w:left="900"'
        f' w:header="500" w:footer="400" w:gutter="0"/>'
        f'</w:sectPr>'
    )

    document = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{NS_W}" xmlns:r="{NS_R}">'
        f'<w:body>{body_xml}{sect}</w:body></w:document>'
    )
    styles = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:styles xmlns:w="{NS_W}">'
        f'<w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
        f'<w:name w:val="Normal"/>'
        f'<w:rPr><w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:cs="Arial"/>'
        f'<w:sz w:val="19"/></w:rPr></w:style></w:styles>'
    )
    rels = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'<Relationship Id="rId1"'
        f' Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"'
        f' Target="word/document.xml"/>'
        f'</Relationships>'
    )
    docrels = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'<Relationship Id="rIdHdr"'
        f' Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header"'
        f' Target="header1.xml"/>'
        f'<Relationship Id="rId21"'
        f' Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"'
        f' Target="media/about_aar.png"/>'
        f'<Relationship Id="rId22"'
        f' Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"'
        f' Target="media/brand_stronger.png"/>'
        f'<Relationship Id="rId23"'
        f' Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"'
        f' Target="media/wellness.png"/>'
        f'</Relationships>'
    )
    types = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        f'<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        f'<Default Extension="xml"  ContentType="application/xml"/>'
        f'<Default Extension="png"  ContentType="image/png"/>'
        f'<Override PartName="/word/document.xml"'
        f' ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        f'<Override PartName="/word/styles.xml"'
        f' ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
        f'<Override PartName="/word/header1.xml"'
        f' ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>'
        f'</Types>'
    )

    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml',          types)
        z.writestr('_rels/.rels',                  rels)
        z.writestr('word/_rels/document.xml.rels', docrels)
        z.writestr('word/_rels/header1.xml.rels',  hdr_rels)
        z.writestr('word/document.xml',            document)
        z.writestr('word/styles.xml',              styles)
        z.writestr('word/header1.xml',             header_xml)
        z.write(os.path.join(ASSETS,'about_aar.png'),      'word/media/about_aar.png')
        z.write(os.path.join(ASSETS,'brand_stronger.png'), 'word/media/brand_stronger.png')
        z.write(os.path.join(ASSETS,'wellness.png'),       'word/media/wellness.png')
    return path
    # Exact dimensions used in the official letterhead: cx=7445703 cy=1181152 EMU
    # = 8.14in wide x 1.29in tall — full-width AAR header bar (logo + brand strip)
    # Placed top-left on first page only via w:type="first" header
    LH_CX = 7445703
    LH_CY = 1181152
