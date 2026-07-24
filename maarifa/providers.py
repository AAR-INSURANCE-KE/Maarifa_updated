"""mAARifa — AAR Insurance Kenya | Health Intelligence Platform.
Module: providers  (auto-split from monolithic app.py; bodies unchanged).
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

def seed_providers():
    conn = get_db()
    if conn.execute('SELECT COUNT(*) FROM providers').fetchone()[0] > 0:
        conn.close(); return
    conn.close()
    count = 0
    for fname, panel in [('providers_corporate.json','corporate'), ('providers_micro.json','micro')]:
        path = os.path.join(DATA, fname)
        if not os.path.exists(path): continue
        try:
            with open(path) as f: providers = json.load(f)
            conn = get_db()
            for p in providers:
                conn.execute('INSERT OR IGNORE INTO providers (id,panel,county,provider_type,speciality,name,contacts,location,added_by) VALUES (?,?,?,?,?,?,?,?,?)',
                    (uuid.uuid4().hex, panel, p.get('county',''), p.get('provider_type','Direct'),
                     p.get('speciality',''), p.get('name',''), p.get('contacts',''),
                     p.get('location',''), 'system'))
                count += 1
            conn.commit(); conn.close()
        except Exception as e:
            print(f'Provider seed error {fname}: {e}')
    print(f'Seeded {count} providers')

def get_providers(panel=None, county=None, search=None, active_only=True):
    conn = get_db()
    q = 'SELECT * FROM providers WHERE 1=1'
    params = []
    if panel:  q += ' AND panel=?'; params.append(panel)
    if county: q += ' AND LOWER(county)=?'; params.append(county.lower())
    if active_only: q += ' AND active=1'
    if search:
        q += ' AND (name LIKE ? OR county LIKE ? OR speciality LIKE ? OR location LIKE ?)'
        s = f'%{search}%'; params.extend([s,s,s,s])
    q += ' ORDER BY county, name'
    rows = conn.execute(q, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def add_provider(data, user):
    conn = get_db()
    pid = uuid.uuid4().hex
    conn.execute('INSERT INTO providers (id,panel,county,provider_type,speciality,name,contacts,location,added_by) VALUES (?,?,?,?,?,?,?,?,?)',
        (pid, data.get('panel','corporate'), data.get('county',''), data.get('provider_type','Direct'),
         data.get('speciality',''), data.get('name',''), data.get('contacts',''),
         data.get('location',''), user.get('email')))
    conn.commit(); conn.close()
    return pid

def update_provider(pid, data):
    conn = get_db()
    conn.execute("UPDATE providers SET county=?,provider_type=?,speciality=?,name=?,contacts=?,location=?,updated_at=datetime('now') WHERE id=?",
        (data.get('county'), data.get('provider_type'), data.get('speciality'),
         data.get('name'), data.get('contacts'), data.get('location'), pid))
    conn.commit(); conn.close()

def toggle_provider(pid, active):
    conn = get_db()
    conn.execute('UPDATE providers SET active=? WHERE id=?',(1 if active else 0, pid))
    conn.commit(); conn.close()

def build_provider_panel_excel(providers_corporate, providers_micro=None, client_name='', panel_label='Corporate'):
    """
    Build a professionally formatted 3-sheet Excel provider panel.
    Sheet 1: Cover page with summary
    Sheet 2: Main panel (corporate or micro) — formatted, filtered, auto-filter
    Sheet 3: Micro panel (if both provided) or second panel type
    """
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    import datetime as _dt

    providers_micro = providers_micro or []
    AAR_RED      = 'C0392B'
    AAR_CHARCOAL = '2C3E50'
    AAR_ORANGE   = 'E67E22'
    WHITE        = 'FFFFFF'
    BORDER_GREY  = 'BDC3C7'

    def _font(size=9, bold=False, color='000000'): return Font(name='Arial', size=size, bold=bold, color=color)
    def _hfont(size=9, color=WHITE): return Font(name='Arial', size=size, bold=True, color=color)
    def _fill(color): return PatternFill('solid', fgColor=color)
    def _border(): s=Side(style='thin', color=BORDER_GREY); return Border(left=s,right=s,top=s,bottom=s)
    def _centre(): return Alignment(horizontal='center', vertical='center', wrap_text=True)
    def _left(): return Alignment(horizontal='left', vertical='center', wrap_text=False)

    wb = Workbook()

    # ── Cover sheet ────────────────────────────────────────────────────────
    cov = wb.active; cov.title = 'Cover'
    cov.sheet_view.showGridLines = False
    cov.column_dimensions['A'].width = 5
    cov.column_dimensions['B'].width = 50
    cov.column_dimensions['C'].width = 30

    cov.merge_cells('B2:C2'); cov['B2'] = 'AAR INSURANCE KENYA LIMITED'
    cov['B2'].font = Font(name='Arial', size=20, bold=True, color=AAR_RED); cov['B2'].alignment = _centre(); cov.row_dimensions[2].height = 32
    cov.merge_cells('B3:C3'); cov['B3'] = 'APPROVED MEDICAL PROVIDER PANEL'
    cov['B3'].font = Font(name='Arial', size=13, bold=True, color=AAR_CHARCOAL); cov['B3'].alignment = _centre()
    if client_name:
        cov.merge_cells('B4:C4'); cov['B4'] = f'Prepared for: {client_name}'
        cov['B4'].font = Font(name='Arial', size=11, bold=True, color=AAR_ORANGE); cov['B4'].alignment = _centre()
    cov.merge_cells('B5:C5'); cov['B5'] = f'Document Date: {_dt.date.today().strftime("%B %Y")}'
    cov['B5'].font = _font(10); cov['B5'].alignment = _centre()

    for col, header in [('B','Sheet'), ('C','Contents')]:
        cov[f'{col}8'] = header; cov[f'{col}8'].font = _hfont(); cov[f'{col}8'].fill = _fill(AAR_CHARCOAL)
        cov[f'{col}8'].alignment = _centre(); cov[f'{col}8'].border = _border()
    sheets_info = [('AAR Corporate Panel', f'{len(providers_corporate):,} providers — Kenya & International')]
    if providers_micro: sheets_info.append(('Micro Health Panel', f'{len(providers_micro):,} providers — micro health plans'))
    for idx, (sname, desc) in enumerate(sheets_info, 9):
        cov[f'B{idx}'] = sname; cov[f'C{idx}'] = desc
        for col in ('B','C'):
            cov[f'{col}{idx}'].font = _font(9); cov[f'{col}{idx}'].alignment = _left()
            cov[f'{col}{idx}'].border = _border()
            if idx % 2 == 0: cov[f'{col}{idx}'].fill = _fill('F2F3F4')

    # ── Provider sheet writer ──────────────────────────────────────────────
    def _write_sheet(providers, title, sname):
        ws = wb.create_sheet(title=sname)
        ws.sheet_view.showGridLines = False
        ws.freeze_panes = 'A3'
        # Row 1: title
        ws.merge_cells('A1:F1')
        ws['A1'] = title; ws['A1'].font = Font(name='Arial', size=12, bold=True, color=WHITE)
        ws['A1'].fill = _fill(AAR_CHARCOAL); ws['A1'].alignment = _centre(); ws.row_dimensions[1].height = 26
        # Row 2: headers
        headers = ['County', 'Provider Type', 'Speciality', 'Provider Name', 'Contact', 'Location']
        widths  = [18, 16, 22, 42, 18, 42]
        for col, (h, w) in enumerate(zip(headers, widths), 1):
            cell = ws.cell(row=2, column=col)
            cell.value = h; cell.font = _hfont(9); cell.fill = _fill(AAR_RED)
            cell.alignment = _centre(); cell.border = _border()
            ws.column_dimensions[get_column_letter(col)].width = w
        ws.row_dimensions[2].height = 20
        # Data
        last_county = None
        for ridx, p in enumerate(providers, 3):
            county = str(p.get('county','') or '').strip()
            row_data = [county, str(p.get('provider_type','') or p.get('panel','') or ''),
                        str(p.get('speciality','') or ''), str(p.get('name','') or ''),
                        str(p.get('contacts','') or p.get('contact','') or ''), str(p.get('location','') or '')]
            bg = 'EBF5FB' if county != last_county else (WHITE if ridx % 2 == 1 else 'F8F9FA')
            last_county = county
            for col, val in enumerate(row_data, 1):
                cell = ws.cell(row=ridx, column=col)
                cell.value = val; cell.font = _font(9, bold=(col == 4))
                cell.alignment = _left(); cell.border = _border()
                cell.fill = _fill(bg)
            ws.row_dimensions[ridx].height = 14
        # Total row
        tr = len(providers) + 3
        ws.merge_cells(f'A{tr}:C{tr}')
        ws[f'A{tr}'] = f'Total: {len(providers):,} providers'
        ws[f'A{tr}'].font = _hfont(9); ws[f'A{tr}'].fill = _fill(AAR_CHARCOAL)
        ws[f'A{tr}'].alignment = _left()
        ws.auto_filter.ref = f'A2:F{len(providers)+2}'

    cl = client_name or ''
    corp_title = f'AAR Insurance Kenya — Corporate Medical Provider Panel{" — "+cl if cl else ""}'
    _write_sheet(providers_corporate, corp_title, 'AAR Corporate Panel')
    if providers_micro:
        micro_title = f'AAR Insurance Kenya — Micro Health Provider Panel{" — "+cl if cl else ""}'
        _write_sheet(providers_micro, micro_title, 'Micro Health Panel')

    # Reorder: Cover first
    wb.move_sheet('Cover', offset=-(len(wb.sheetnames)-1))
    bio = BytesIO(); wb.save(bio); bio.seek(0); return bio.getvalue()
