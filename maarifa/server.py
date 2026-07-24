"""mAARifa — AAR Insurance Kenya | Health Intelligence Platform.
Module: server  (auto-split from monolithic app.py; bodies unchanged).
"""

import os, json, math, uuid, zipfile, html, smtplib, ssl, sqlite3, hashlib, datetime, random
import secrets, time, csv, io
from datetime import date, timedelta, datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from email.message import EmailMessage
import threading
import logging, logging.handlers

from maarifa.ai import ai_query, build_market_context
from maarifa.auth import change_password, get_session, get_token_from_headers, log_login_attempt, login_user, logout, mfa_disable
from maarifa.config import INDUSTRY_FACTORS, OUT
from maarifa.constants import ROLE_CEO, ROLE_CFO, ROLE_PRICING, ROLE_SALES_LDR, ROLE_VIEWER
from maarifa.db import get_db
from maarifa.docx_builder import build_docx
from maarifa.logging_setup import log_error, log_info, log_warn
from maarifa.notifications import send_approval, send_notification_email
from maarifa.pages.cases import actuarial_case_page, cases_list_page
from maarifa.pages.dashboard import dashboard_page
from maarifa.pages.main_app import main_app_html
from maarifa.pages.maintenance import maintenance_page
from maarifa.pages.market import market_intelligence_page
from maarifa.pages.providers_page import providers_page
from maarifa.pages.soda_pages import my_queue_page, soda_queue_page
from maarifa.pages.static_pages import CHANGE_PW_PAGE, LOGIN_PAGE
from maarifa.pages.superadmin import superadmin_page, admin_audit_page
from maarifa.pages.master_data_page import master_data_page
from maarifa.pages.quotes_browse import quotes_browse_page
from maarifa.quotes import list_recent_quotes, get_quote_for_edit, quote_family, purge_quotes, quote_delete_preview
import maarifa.master_data as MD
from maarifa.platform_admin import admin_add_user, admin_delete_user, admin_update_user, get_all_users_admin, get_platform_setting, is_superadmin, platform_is_active, set_platform_setting
from maarifa.pricing import calc_with_options, delete_rate_adjustment, set_rate_adjustment
from maarifa.providers import add_provider, build_provider_panel_excel, get_providers, toggle_provider, update_provider
from maarifa.seed import reset_transactional_data
from maarifa.quotes import add_soda_intel_file, analytics_summary, approve_soda_v14, clear_draft, export_csv, get_quote_approval_status, get_soda_queue_v14, get_user_soda_queue, load_draft, queue_soda_v14, save_draft, save_quote, search_quotes, update_quote_outcome, return_soda_v14, reopen_soda
from maarifa.security import SECURITY_HEADERS, rl_check, rl_clear, rl_record_fail
from maarifa.tenders import add_tender_result, get_tender_summary
from maarifa.utils import compute_payload_hash
from maarifa.workflow import get_recent_audit, add_case_comment, add_case_document, create_actuarial_case, get_all_cases, get_case, get_case_by_quote, get_case_comments, get_case_documents, update_case_status, record_exec_decision, release_case, recall_case_decision, get_audit

class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args): pass

    def send_html(self, html_text, code=200, extra_headers=None):
        data = html_text.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type',   'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        for k, v in SECURITY_HEADERS.items():
            self.send_header(k, v)
        if extra_headers:
            for k, v in extra_headers.items(): self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, obj, code=200):
        data = json.dumps(obj, default=str).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type',   'application/json')
        self.send_header('Content-Length', str(len(data)))
        for k, v in SECURITY_HEADERS.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def redirect(self, loc):
        self.send_response(302)
        self.send_header('Location', loc)
        self.end_headers()

    def get_body(self):
        ln = int(self.headers.get('Content-Length', '0') or 0)
        return self.rfile.read(ln) if ln else b''

    def get_body_str(self):
        return self.get_body().decode('utf-8', errors='replace')

    def get_json(self):
        try: return json.loads(self.get_body() or b'{}')
        except: return {}

    def get_form(self):
        """Parse URL-encoded form body. Handles special chars, newlines, textarea content."""
        from urllib.parse import parse_qs
        body = self.get_body_str()
        parsed = parse_qs(body, keep_blank_values=True)
        # parse_qs returns lists — take first value for each key
        return {k: v[0] for k, v in parsed.items()}

    def parse_multipart(self):
        """Parse multipart/form-data without cgi module (removed in Python 3.13).
        Returns dict: field_name -> str value, or
                      {filename, data:bytes, content_type} for file fields.
        """
        import re
        ct  = self.headers.get('Content-Type', '')
        m   = re.search(r'boundary=([^\s;]+)', ct)
        if not m: return {}
        boundary = ('--' + m.group(1)).encode()
        length   = int(self.headers.get('Content-Length', 0) or 0)
        body     = self.rfile.read(length)
        fields   = {}
        for part in body.split(boundary):
            if part in (b'', b'--\r\n', b'--\r\n--', b'\r\n'): continue
            if part.startswith(b'--'): continue
            if part.startswith(b'\r\n'): part = part[2:]
            if part.endswith(b'\r\n--'): part = part[:-4]
            elif part.endswith(b'--'): part = part[:-2]
            if b'\r\n\r\n' not in part: continue
            header_block, _, value = part.partition(b'\r\n\r\n')
            hdrs = header_block.decode('utf-8', errors='replace')
            name_m  = re.search(r'name="([^"]+)"', hdrs)
            if not name_m: continue
            name    = name_m.group(1)
            fname_m = re.search(r'filename="([^"]*)"', hdrs)
            if fname_m:
                ctype_m = re.search(r'Content-Type:\s*(\S+)', hdrs, re.I)
                fields[name] = {
                    'filename':     fname_m.group(1),
                    'data':         value.rstrip(b'\r\n'),
                    'content_type': ctype_m.group(1) if ctype_m else 'application/octet-stream',
                }
            else:
                fields[name] = value.rstrip(b'\r\n').decode('utf-8', errors='replace')
        return fields

    def current_user(self):
        token = get_token_from_headers(self)
        return get_session(token)

    def require_auth(self):
        user = self.current_user()
        if not user:
            self.redirect('/login')
            return None
        return user

    def require_dashboard(self):
        """Pricing team + sales_lead can access dashboard."""
        user = self.require_auth()
        if not user: return None
        if user.get('role') not in ('pricing', 'sales_lead'):
            self.send_html('<h2 style="font-family:sans-serif;padding:40px">Access denied. Dashboard is restricted.</h2>', 403)
            return None
        return user

    def require_pricing(self):
        user = self.require_auth()
        if not user: return None
        if user.get('role') != 'pricing':
            self.send_html('<h2 style="font-family:sans-serif;padding:40px">Access denied. Pricing & Data Analytics team only.</h2>', 403)
            return None
        return user

    def do_GET(self):
        parsed = urlparse(self.path)
        path   = parsed.path

        if path in ('/', '/index.html'):
            # Maintenance mode — only superadmin can access
            if not platform_is_active():
                peek = self.current_user()
                if not peek or not is_superadmin(peek):
                    self.send_html(maintenance_page(), 503)
                    return
            user = self.require_auth()
            if not user: return
            if user.get('must_change'):
                self.redirect('/change-password')
                return
            html = main_app_html(user).replace('__INDUSTRIES__', json.dumps(list(INDUSTRY_FACTORS.keys())))
            self.send_html(html)
            return

        elif path == '/login':
            self.send_html(LOGIN_PAGE.replace('__ERROR__', '').replace(' class="err show"', ' class="err"'))
            return

        elif path == '/change-password':
            user = self.require_auth()
            if not user: return
            self.send_html(CHANGE_PW_PAGE.replace('__ECLS__', '').replace('__ERROR__', ''))
            return

        elif path == '/logout':
            token = get_token_from_headers(self)
            logout(token)
            self.send_response(302)
            self.send_header('Set-Cookie', 'bqe_session=; Path=/; HttpOnly; Max-Age=0')
            self.send_header('Location', '/login')
            self.end_headers()

        elif path == '/dashboard':
            user = self.require_dashboard()
            if not user: return
            data = analytics_summary()
            self.send_html(dashboard_page(data, user))
            return

        elif path == '/dashboard/export':
            user = self.require_dashboard()
            if not user: return
            csv_data = export_csv().encode('utf-8-sig')
            self.send_response(200)
            self.send_header('Content-Type', 'text/csv; charset=utf-8')
            self.send_header('Content-Disposition', f'attachment; filename="BQE_Export_{date.today()}.csv"')
            self.send_header('Content-Length', str(len(csv_data)))
            self.end_headers()
            self.wfile.write(csv_data)
            return

        elif path == '/soda-queue':
            user = self.require_pricing()
            if not user: return
            queue = get_soda_queue_v14('all')
            self.send_html(soda_queue_page(queue, user))
            return

        elif path == '/my-queue':
            user = self.require_auth()
            if not user: return
            queue = get_user_soda_queue(user['email'])
            self.send_html(my_queue_page(queue, user))
            return

        elif path == '/admin/master-data':
            user = self.require_auth()
            if not user: return
            if user.get('role') not in ('pricing','admin') and not is_superadmin(user):
                self.send_html('<h2 style="padding:40px;color:#C0392B">Access denied.</h2>', 403); return
            self.send_html(master_data_page(user))
            return

        elif path == '/quotes':
            user = self.require_auth()
            if not user: return
            can_purge = is_superadmin(user) or user.get('role') == 'admin'
            self.send_html(quotes_browse_page(user, can_purge=can_purge))
            return

        elif path == '/api/recent-quotes':
            user = self.current_user()
            if not user: self.send_json({'error':'Not authenticated'},401); return
            self.send_json({'quotes': list_recent_quotes(50)})
            return

        elif path == '/api/quote-for-edit':
            user = self.current_user()
            if not user: self.send_json({'error':'Not authenticated'},401); return
            from urllib.parse import parse_qs as _pq, urlparse as _up
            qid = (_pq(_up(self.path).query).get('id') or [''])[0]
            d = get_quote_for_edit(qid)
            if not d: self.send_json({'error':'Quotation not found'},404); return
            self.send_json(d)
            return

        elif path == '/api/quote-versions':
            user = self.current_user()
            if not user: self.send_json({'error':'Not authenticated'},401); return
            from urllib.parse import parse_qs as _pq, urlparse as _up
            qid = (_pq(_up(self.path).query).get('id') or [''])[0]
            self.send_json({'quotes': quote_family(qid)})
            return

        elif path == '/api/search-quotes' and self.command == 'GET':
            user = self.current_user()
            if not user: self.send_json({'error':'Not authenticated'},401); return
            from urllib.parse import parse_qs as _pq, urlparse as _up
            q = (_pq(_up(self.path).query).get('q') or [''])[0]
            self.send_json({'quotes': search_quotes(q)})
            return

        elif path == '/admin/audit':
            user = self.require_auth()
            if not user: return
            if not is_superadmin(user):
                self.send_html('<h2 style="padding:40px;color:#C0392B">Access denied.</h2>', 403); return
            conn_a = get_db()
            cases = [dict(r) for r in conn_a.execute(
                "SELECT ac.id, ac.status, q.client FROM actuarial_cases ac "
                "LEFT JOIN quotes q ON q.id=ac.quote_id ORDER BY ac.updated_at DESC LIMIT 40").fetchall()]
            conn_a.close()
            self.send_html(admin_audit_page(get_recent_audit(120), get_soda_queue_v14('all'), cases, user))
            return

        elif path == '/admin':
            user = self.require_auth()
            if not user: return
            if not is_superadmin(user):
                self.send_html('<h2 style="font-family:sans-serif;padding:40px;color:#C0392B">Access denied. Superadmin only.</h2>', 403)
                return
            users_list = get_all_users_admin()
            _keys = ['platform_active','anthropic_api_key','platform_name',
                     'soda_limit','pricing_soda_limit','sales_loading_min','sales_loading_max',
                     'maintenance_message','session_hours','smtp_host','smtp_port',
                     'smtp_user','smtp_sender','ai_model','mfa_required']
            settings = {k: get_platform_setting(k, '') for k in _keys}
            settings.setdefault('platform_active', 'true')
            self.send_html(superadmin_page(users_list, settings, user))
            return

        elif path == '/market':
            user = self.require_auth()
            if not user: return
            if user.get('role') not in {ROLE_PRICING, ROLE_SALES_LDR, ROLE_CFO, ROLE_CEO}:
                self.send_html('<h2 style="font-family:sans-serif;padding:40px">Access denied.</h2>', 403)
                return
            self.send_html(market_intelligence_page(get_tender_summary(), user))
            return

        elif path == '/cases':
            user = self.require_auth()
            if not user: return
            self.send_html(cases_list_page(get_all_cases(user['role'], user['email']), user))
            return

        elif path.startswith('/case/') and len(path.split('/')) == 3:
            user = self.require_auth()
            if not user: return
            case_id = path.split('/')[2]
            case = get_case(case_id)
            if not case: self.send_html('<h2 style="padding:40px">Case not found.</h2>',404); return
            conn2   = get_db()
            quote   = conn2.execute('SELECT * FROM quotes WHERE id=?',(case['quote_id'],)).fetchone()
            all_usr = conn2.execute('SELECT name,email FROM users WHERE active=1').fetchall()
            conn2.close()
            if not quote: self.send_html('<h2 style="padding:40px">Quote not found.</h2>',404); return
            docs  = get_case_documents(case_id, user['role'])
            comms = get_case_comments(case_id)
            self.send_html(actuarial_case_page(case, docs, comms, dict(quote), user, [dict(u) for u in all_usr]))
            return

        elif path == '/providers':
            user = self.require_auth()
            if not user: return
            from urllib.parse import parse_qs, urlparse as up
            qs   = parse_qs(urlparse(self.path).query)
            panel  = qs.get('panel',[''])[0]
            search = qs.get('q',[''])[0]
            county = qs.get('county',[''])[0]
            providers = get_providers(panel=panel or None, search=search or None, county=county or None)
            self.send_html(providers_page(providers, user, panel, search, county))
            return

        elif path.startswith('/api/providers'):
            user = self.require_auth()
            if not user: return
            from urllib.parse import parse_qs
            qs     = parse_qs(urlparse(self.path).query)
            panel  = qs.get('panel',[''])[0]
            search = qs.get('q',[''])[0]
            county = qs.get('county',[''])[0]
            provs  = get_providers(panel=panel or None, search=search or None, county=county or None)
            self.send_json([{
                'id':   p['id'], 'name': p['name'],
                'county': p['county'], 'speciality': p.get('speciality',''),
                'location': p.get('location',''), 'panel': p['panel'],
            } for p in provs])
            return

        elif path == '/api/load-draft':
            user = self.current_user()
            if not user: self.send_json({'draft': None}); return
            payload, updated = load_draft(user['email'])
            self.send_json({'draft': payload, 'updated': updated})
            return
        elif path.startswith('/case-download/'):
            user = self.require_auth()
            if not user: return
            doc_id = path.split('/')[-1]
            conn2  = get_db()
            doc    = conn2.execute('SELECT * FROM case_documents WHERE id=?',(doc_id,)).fetchone()
            conn2.close()
            if not doc: self.send_error(404); return
            filepath = doc['filepath']
            if not os.path.exists(filepath): self.send_error(404); return
            with open(filepath,'rb') as f: fdata = f.read()
            import mimetypes
            ct = mimetypes.guess_type(filepath)[0] or 'application/octet-stream'
            self.send_response(200)
            self.send_header('Content-Type', ct)
            self.send_header('Content-Disposition', f'attachment; filename="{doc["filename"]}"')
            self.send_header('Content-Length', str(len(fdata)))
            self.end_headers()
            self.wfile.write(fdata)
            return

        elif path.startswith('/soda-download/'):
            user = self.require_auth()
            if not user: return
            file_id = path.split('/')[-1]
            conn2   = get_db()
            f       = conn2.execute('SELECT * FROM soda_intel_files WHERE id=?',(file_id,)).fetchone()
            conn2.close()
            if not f or not os.path.exists(f['filepath']): self.send_error(404); return
            with open(f['filepath'],'rb') as fh: fdata = fh.read()
            import mimetypes
            ct = mimetypes.guess_type(f['filepath'])[0] or 'application/octet-stream'
            self.send_response(200)
            self.send_header('Content-Type', ct)
            self.send_header('Content-Disposition', f'attachment; filename="{f["filename"]}"')
            self.send_header('Content-Length', str(len(fdata)))
            self.end_headers()
            self.wfile.write(fdata)
            return

        elif path == '/providers/export':
            user = self.require_auth()
            if not user: return
            from urllib.parse import parse_qs
            qs       = parse_qs(urlparse(self.path).query)
            panel    = qs.get('panel',[''])[0]
            client   = qs.get('client',[''])[0]
            exclude  = qs.get('exclude',[''])[0]
            excl_ids = set(e.strip() for e in exclude.split(',') if e.strip())
            # Load both panels for the Excel workbook
            corp_all  = get_providers(panel='corporate')
            micro_all = get_providers(panel='micro')
            if excl_ids:
                corp_all  = [p for p in corp_all  if p.get('id') not in excl_ids]
                micro_all = [p for p in micro_all if p.get('id') not in excl_ids]
            # Filter to requested panel for primary sheet ordering
            if panel == 'micro':
                primary = micro_all; secondary = corp_all
            else:
                primary = corp_all; secondary = micro_all
            excel_bytes = build_provider_panel_excel(primary, secondary, client_name=client)
            safe_client = ''.join(c if c.isalnum() or c in ' _-' else '' for c in client)[:40]
            panel_label = {'corporate':'Corporate','micro':'Micro'}.get(panel,'Panel')
            fname = f'AAR_{panel_label}_Panel{"_"+safe_client if safe_client else ""}_{date.today()}.xlsx'
            self.send_response(200)
            self.send_header('Content-Type', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
            safe_fname = fname.encode('ascii', 'replace').decode('ascii').replace('?','_')
            self.send_header('Content-Disposition', f'attachment; filename="{safe_fname}"')
            self.send_header('Content-Length', str(len(excel_bytes)))
            self.end_headers()
            self.wfile.write(excel_bytes)
            return

        elif path.startswith('/api/tender-detail/'):
            user = self.current_user()
            if not user: self.send_json({'error':'Not authenticated'},401); return
            tid  = path[len('/api/tender-detail/'):]
            conn = get_db()
            row  = conn.execute('SELECT * FROM tender_results WHERE id=?', (tid,)).fetchone()
            bids = conn.execute(
                'SELECT insurer, premium, rank, is_aar FROM tender_bids '
                'WHERE tender_id=? ORDER BY premium ASC', (tid,)
            ).fetchall()
            conn.close()
            if not row:
                self.send_json({'error': 'Tender not found'}, 404); return
            tender = dict(row)
            bids_list = []
            for rank_i, b in enumerate(bids, 1):
                bd = dict(b)
                if not bd.get('rank'):
                    bd['rank'] = rank_i
                bids_list.append(bd)
            self.send_json({'tender': tender, 'bids': bids_list})

        else:
            self.send_error(404)

    def do_POST(self):
        parsed = urlparse(self.path)
        path   = parsed.path

        if path == '/login':
            # Rate limit check
            ip = self.client_address[0]
            allowed, wait = rl_check(ip)
            if not allowed:
                mins = wait // 60
                page = LOGIN_PAGE.replace('__ERROR__',
                    f'Too many failed login attempts. Please wait {mins} minute(s) before trying again.'
                ).replace('class="err"', 'class="err show"')
                log_warn(f'[AUTH] Blocked login attempt from {ip} — rate limited ({wait}s remaining)')
                self.send_html(page, 429)
                return
            form     = self.get_form()
            email    = form.get('email', '').strip().lower()[:254]  # max email length
            password = form.get('password', '')[:256]               # max password length
            if not email or not password:
                self.send_html(LOGIN_PAGE.replace('__ERROR__','Email and password are required.').replace('class="err"','class="err show"'))
                return
            token, err = login_user(email, password)
            if err:
                rl_record_fail(ip)
                log_login_attempt(email, ip, False,
                    self.headers.get('User-Agent','')[:500])
                log_warn(f'[AUTH] Failed login: {email} from {ip}')
                page = LOGIN_PAGE.replace('__ERROR__', err).replace('class="err"', 'class="err show"')
                self.send_html(page)
                return
            rl_clear(ip)
            log_info(f'[AUTH] Login: {email} from {ip}')
            log_login_attempt(email, ip, True,
                self.headers.get('User-Agent','')[:500])
            sess_hours = int(get_platform_setting('session_hours', '8') or '8')
            max_age    = sess_hours * 3600
            self.send_response(302)
            self.send_header('Set-Cookie',
                f'bqe_session={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={max_age}')
            for k, v in SECURITY_HEADERS.items():
                self.send_header(k, v)
            self.send_header('Location', '/')
            self.end_headers()
            return

        elif path == '/change-password':
            user = self.current_user()
            if not user: self.redirect('/login'); return
            form    = self.get_form()
            new_pw  = form.get('new_password', '')
            conf_pw = form.get('confirm_password', '')
            if len(new_pw) < 8:
                page = CHANGE_PW_PAGE.replace('__ECLS__', 'show').replace('__ERROR__', 'Password must be at least 8 characters.')
                self.send_html(page); return
            if new_pw != conf_pw:
                page = CHANGE_PW_PAGE.replace('__ECLS__', 'show').replace('__ERROR__', 'Passwords do not match.')
                self.send_html(page); return
            change_password(user['user_id'], new_pw)
            user['must_change'] = False
            self.redirect('/')
            return

        elif path == '/api/soda-approve':
            user = self.require_pricing()
            if not user: return None
            payload = self.get_json()
            if payload.get('action') == 'return':
                return_soda_v14(payload.get('queue_id'), user, note=payload.get('rejection_note',''))
                log_info(f'[SODA] Returned-for-info queue_id={payload.get("queue_id","")} by {user["email"]}')
                self.send_json({'ok': True}); return
            approve_soda_v14(
                payload.get('queue_id'),
                user,
                approved=payload.get('approved', True),
                notes=payload.get('rejection_note','')
            )
            log_info(f'[SODA] {"Approved" if payload.get("approved",True) else "Rejected"} queue_id={payload.get("queue_id","")} by {user["email"]}')
            self.send_json({'ok': True})
            return

        elif path == '/api/soda-status':
            user = self.current_user()
            if not user: self.send_json({'error':'Not authenticated'},401); return
            payload = self.get_json()
            status  = get_quote_approval_status(payload.get('quote_id',''))
            self.send_json({'status': status})
            return

        elif path == '/logout':
            token = get_token_from_headers(self)
            logout(token)
            self.send_response(302)
            self.send_header('Set-Cookie', 'bqe_session=; Path=/; HttpOnly; Max-Age=0')
            self.send_header('Location', '/login')
            self.end_headers()
            return

        elif path == '/api/request-approval':
            user = self.current_user()
            if not user: self.send_json({'error':'Not authenticated'},401); return
            try:
                body         = self.get_json()
                payload      = body.get('payload', {})
                request_type = body.get('request_type','Special Request')
                justification= (body.get('justification','') or '').strip()
                r = calc_with_options(payload)
                save_quote(r, payload, user, doc_generated=False)
                qid = queue_soda_v14(r, payload, user, request_type=request_type, notes=justification)
                log_info(f'[REQUEST] {request_type} by {user.get("email")} client={payload.get("client")} qid={qid}')
                self.send_json({'ok': True, 'queue_id': qid})
            except Exception as e:
                import traceback as _tb, uuid as _u
                eid=_u.uuid4().hex[:8]; log_error(f'[REQUEST:{eid}] {e}\n{_tb.format_exc()}')
                self.send_json({'error':'request_failed','message':f'Could not submit request (ref {eid}).'},500)
            return

        elif path == '/api/price':
            user = self.current_user()
            if not user: self.send_json({'error': 'Not authenticated'}, 401); return
            try:
                payload = self.get_json()
                r = calc_with_options(payload)
                r['pricing_override'] = (user.get('role') == 'pricing')
                # /api/price is a live calculator, hit on every input change.
                # Do NOT persist here — it pollutes the quotes table and duplicates
                # category rows. Persistence happens on draft save and Word generation.
                self.send_json(r)
            except Exception as e:
                import traceback as _tb
                eid = uuid.uuid4().hex[:8]
                log_error(f"[PRICE:{eid}] pricing failed for {user.get('email')}: {e}\n{_tb.format_exc()}")
                self.send_json({'error': 'pricing_failed',
                                'message': f'Pricing calculation failed (ref {eid}). Contact Pricing Admin.',
                                'detail': str(e)}, 500)
            return

        elif path == '/api/generate-docx':
            user = self.current_user()
            if not user: self.send_json({'error': 'Not authenticated'}, 401); return
            payload        = self.get_json()
            r              = calc_with_options(payload)
            is_pricing_usr = (user.get('role') == 'pricing')

            if r['soda_breach'] and not is_pricing_usr:
                conn_tmp = get_db()
                phash = compute_payload_hash(payload)
                appr = conn_tmp.execute(
                    """SELECT id FROM soda_queue
                       WHERE user_email=? AND payload_hash=? AND status='approved'
                       ORDER BY submitted_at DESC LIMIT 1""",
                    (user['email'], phash)
                ).fetchone()
                conn_tmp.close()
                if not appr:
                    save_quote(r, payload, user, doc_generated=False)
                    queue_soda_v14(r, payload, user)
                    send_approval(payload, r, user)
                    self.send_json({'blocked': True, 'queued': True, 'message': (
                        'Quotation exceeds the Corporate Sales authority limit. '
                        'An approval request has been queued for the Pricing team. '
                        'Your work is saved — you can continue other quotations while you await approval. '
                        'Check "My Queue" to track your approval status.'
                    )})
                    return
                # Approved — fall through to generate docx below

            # Pricing user or approved sales user — generate the document
            if r['soda_breach'] and is_pricing_usr:
                send_approval(payload, r, user)
            save_quote(r, payload, user, doc_generated=True)
            # Filename: scheme_name (or client) + version
            client_raw   = (payload.get('client') or 'Quotation').strip()
            scheme_raw   = (payload.get('scheme_name') or client_raw).strip()
            # Get the version number for this quote from DB
            conn_v = get_db()
            ver_row = conn_v.execute(
                'SELECT version FROM quotes WHERE id=? LIMIT 1', (r['id'],)
            ).fetchone()
            conn_v.close()
            version = ver_row['version'] if ver_row else 1
            def safe_name(s): return ''.join(ch if ch.isalnum() or ch in ' _-' else '_' for ch in s).strip('_')[:50]
            fname_base = f"AAR_{safe_name(client_raw)}_v{version}"
            path_out   = os.path.join(OUT, f'{fname_base}.docx')
            build_docx(r, path_out)
            data = open(path_out, 'rb').read()
            self.send_response(200)
            self.send_header('Content-Type', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document')
            self.send_header('Content-Disposition', f'attachment; filename="{fname_base}.docx"')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        elif path == '/api/purge-quotes':
            user = self.current_user()
            if not user: self.send_json({'error':'Not authenticated'},401); return
            if not (is_superadmin(user) or user.get('role') == 'admin'):
                self.send_json({'error':'Only a superadmin can delete quotations'},403); return
            body = self.get_json() or {}
            try:
                res = purge_quotes(body.get('ids') or [], actor_user=user,
                                   reason=body.get('reason',''))
            except ValueError as e:
                self.send_json({'error': str(e)},400); return
            except Exception as e:
                logging.getLogger('maarifa').exception('purge_quotes failed')
                self.send_json({'error': f'Could not delete: {e}'},500); return
            self.send_json(res)
            return

        elif path.startswith('/admin/master-data/'):
            user = self.current_user()
            if not user: self.send_json({'error':'Not authenticated'},401); return
            if user.get('role') not in ('pricing','admin') and not is_superadmin(user):
                self.send_json({'error':'Pricing or admin only'},403); return
            actor = user.get('email','')
            body = self.get_json() or {}
            action = path.rsplit('/',1)[-1]
            try:
                if action == 'benefit':
                    MD.save_custom_benefit(
                        body.get('label',''), body.get('values') or [],
                        section=body.get('section','inpatient'),
                        product_type=body.get('product_type','Both'),
                        industries=body.get('industries',''),
                        sort_order=body.get('sort_order',500), actor=actor)
                elif action == 'benefit-active':
                    MD.set_benefit_active(body.get('key'), bool(int(body.get('active',1))), actor)
                elif action == 'benefit-delete':
                    MD.delete_custom_benefit(body.get('key'), actor)
                elif action == 'overrides':
                    from maarifa.pricing import _load_schedule
                    shipped = {b['key']: (b.get('values') or []) for b in _load_schedule()['benefits']}
                    for e in (body.get('edits') or []):
                        k = e.get('key'); bi = int(e.get('band',0)); raw = (e.get('value') or '').strip()
                        base = shipped.get(k, [])
                        orig = base[bi] if bi < len(base) else None
                        def _norm(x):
                            if isinstance(x, dict) and 'pct' in x: return f"{x['pct']:g}%"
                            if isinstance(x, (int,float)): return f"{int(x):,}"
                            return str(x)
                        if orig is not None and raw == _norm(orig):
                            MD.clear_override(k, bi, actor)      # back to shipped value
                        else:
                            MD.set_override(k, bi, raw, actor=actor)
                elif action == 'loading':
                    MD.save_loading(body.get('name',''), benefit=body.get('benefit','inpatient'),
                                    pct=body.get('pct',0), flat=body.get('flat',0),
                                    flat_basis=body.get('flat_basis','per family'),
                                    product_type=body.get('product_type','Both'),
                                    industries=body.get('industries',''),
                                    reason=body.get('reason',''), actor=actor)
                elif action == 'loading-active':
                    MD.set_loading_active(int(body.get('id')), bool(int(body.get('active',1))), actor)
                else:
                    self.send_json({'error':'Unknown action'},404); return
            except ValueError as e:
                self.send_json({'error': str(e)},400); return
            except Exception as e:
                logging.getLogger('maarifa').exception('master-data %s failed', action)
                self.send_json({'error': f'Could not save: {e}'},500); return
            self.send_json({'ok': True})
            return

        elif path == '/api/search-quotes':
            user = self.current_user()
            if not user: self.send_json({'error':'Not authenticated'},401); return
            payload = self.get_json()
            results = search_quotes(payload.get('query','').strip())
            self.send_json({'results': results})
            return

        elif path == '/api/quote-outcome':
            user = self.current_user()
            if not user: self.send_json({'error':'Not authenticated'},401); return
            if user.get('role') != ROLE_PRICING:
                self.send_json({'error':'Pricing team only'},403); return
            payload = self.get_json()
            update_quote_outcome(
                payload.get('quote_id'), payload.get('outcome'),
                payload.get('winning_premium'), payload.get('winning_insurer'),
                payload.get('lost_reason'), payload.get('tender_notes'),
            )
            self.send_json({'ok': True})
            return

        elif path == '/admin/reset-data':
            user = self.current_user()
            if not user or not is_superadmin(user):
                self.send_html('<h2 style="padding:40px;color:#C0392B">Access denied.</h2>', 403); return
            cleared = reset_transactional_data()
            log_info(f'[RESET] Transactional data cleared by {user.get("email")}: {cleared}')
            self.redirect('/admin/audit')
            return

        elif path.startswith('/admin/reopen-soda/'):
            user = self.current_user()
            if not user or not is_superadmin(user):
                self.send_html('<h2 style="padding:40px;color:#C0392B">Access denied.</h2>', 403); return
            reopen_soda(path.split('/')[-1], user)
            self.redirect('/admin/audit')
            return

        elif path == '/admin/platform':
            user = self.current_user()
            if not user or not is_superadmin(user):
                self.send_json({'error':'Superadmin only'},403); return
            payload = self.get_json()
            set_platform_setting('platform_active','true' if payload.get('active') else 'false', user['email'])
            self.send_json({'ok': True})
            return

        elif path == '/admin/api-key':
            user = self.current_user()
            if not user or not is_superadmin(user):
                self.send_json({'error':'Superadmin only'},403); return
            payload = self.get_json()
            key = (payload.get('key') or '').strip()
            if key: set_platform_setting('anthropic_api_key', key, user['email'])
            self.send_json({'ok': True})
            return

        elif path == '/admin/setting':
            user = self.current_user()
            if not user or not is_superadmin(user):
                self.send_json({'error':'Superadmin only'},403); return
            payload = self.get_json()
            key = (payload.get('key') or '').strip()
            val = payload.get('value','')
            if key: set_platform_setting(key, str(val), user['email'])
            log_info(f'[ADMIN] Setting changed: {key} by {user["email"]}')
            self.send_json({'ok': True})
            return

        elif path.startswith('/admin/mfa-reset/'):
            user = self.current_user()
            if not user or not is_superadmin(user):
                self.send_json({'error':'Superadmin only'},403); return
            uid = path.split('/')[-1]
            mfa_disable(uid)
            log_info(f'[ADMIN] MFA reset for user_id={uid} by {user["email"]}')
            self.send_json({'ok': True})
            return

        elif path == '/admin/test-email':
            user = self.current_user()
            if not user or not is_superadmin(user):
                self.send_json({'error':'Superadmin only'},403); return
            ok = send_notification_email(
                user['email'],
                'mAARifa — Email Test',
                f'This is a test email from mAARifa. If you received this, your SMTP settings are configured correctly.\n\nSent to: {user["email"]}'
            )
            self.send_json({'ok': ok, 'error': None if ok else 'Email delivery failed — check SMTP settings'})
            return

        elif path.startswith('/admin/user/') and path.endswith('/delete'):
            user = self.current_user()
            if not user or not is_superadmin(user):
                self.send_json({'error':'Superadmin only'},403); return
            admin_delete_user(path.split('/')[-2])
            self.send_json({'ok': True})
            return

        elif path.startswith('/admin/user/') and not path.endswith('/delete') and path != '/admin/user/add':
            user = self.current_user()
            if not user or not is_superadmin(user):
                self.send_json({'error':'Superadmin only'},403); return
            uid = path.split('/')[-1]
            payload = self.get_json()
            admin_update_user(uid, name=payload.get('name'), role=payload.get('role'),
                              active=payload.get('active'), reset_pw=payload.get('reset_pw',False))
            self.send_json({'ok': True})
            return

        elif path == '/admin/user/add':
            user = self.current_user()
            if not user or not is_superadmin(user):
                self.send_json({'error':'Superadmin only'},403); return
            payload = self.get_json()
            try:
                admin_add_user(payload.get('name',''), payload.get('email',''), payload.get('role',ROLE_VIEWER))
            except ValueError as e:
                self.send_json({'error': str(e)}, 400); return
            except Exception as e:
                logging.getLogger('maarifa').exception('admin_add_user failed')
                self.send_json({'error': f'Could not create user: {e}'}, 500); return
            self.send_json({'ok': True})
            return

        elif path == '/api/ai-market':
            user = self.current_user()
            if not user: self.send_json({'error':'Not authenticated'},401); return
            try:
                payload = self.get_json()
                prompt  = payload.get('prompt','').strip()
                if not prompt: self.send_json({'error':'Empty prompt'},400); return
                context = build_market_context()
                result  = ai_query(prompt, context=context, user=user)
                self.send_json(result)
                return
            except Exception as e:
                log_error(f'[AI-MARKET] Unhandled error: {e}')
                self.send_json({'response': None, 'error': f'Internal error: {e}'})
                return

        elif path == '/api/ai-query':
            user = self.current_user()
            if not user: self.send_json({'error':'Not authenticated'},401); return
            payload = self.get_json()
            result  = ai_query(payload.get('prompt',''), context=payload.get('context',''), user=user)
            self.send_json(result)
            return

        elif path == '/api/add-tender':
            user = self.current_user()
            if not user: self.send_json({'error':'Not authenticated'},401); return
            payload = self.get_json()
            tid = add_tender_result(payload, user)
            self.send_json({'ok': True, 'id': tid})
            return
        elif path == '/api/save-draft':
            user = self.current_user()
            if not user: self.send_json({'ok':False}); return
            save_draft(user['email'], self.get_json())
            self.send_json({'ok': True})
            return

        elif path == '/api/clear-draft':
            user = self.current_user()
            if not user: self.send_json({'ok':False}); return
            clear_draft(user['email'])
            self.send_json({'ok': True})
            return

        elif path == '/api/create-actuarial-case':
            user = self.require_pricing()
            if not user: return
            payload  = self.get_json()
            quote_id = payload.get('quote_id')
            if not quote_id: self.send_json({'error':'Missing quote_id'},400); return
            existing = get_case_by_quote(quote_id)
            if existing:
                self.send_json({'case_id': existing['id'], 'existing': True})
                return
            else:
                case_id = create_actuarial_case(quote_id, user['email'])
                self.send_json({'case_id': case_id, 'existing': False})
                return
        elif path == '/providers/export-custom':
            # POST — JSON body: {panel, client, exclude_ids: []}
            user = self.require_auth()
            if not user: return
            payload   = self.get_json()
            panel     = payload.get('panel','')
            client    = payload.get('client','')
            excl_ids  = set(payload.get('exclude_ids', []))
            corp_all  = get_providers(panel='corporate')
            micro_all = get_providers(panel='micro')
            if excl_ids:
                corp_all  = [p for p in corp_all  if p.get('id') not in excl_ids]
                micro_all = [p for p in micro_all if p.get('id') not in excl_ids]
            if panel == 'micro':
                primary = micro_all; secondary = corp_all
            else:
                primary = corp_all; secondary = micro_all
            excel_bytes = build_provider_panel_excel(primary, secondary, client_name=client)
            safe_client = ''.join(c if c.isalnum() or c in ' _-' else '' for c in client)[:40]
            fname = f'AAR_Panel_{safe_client or "Custom"}_{date.today()}.xlsx'
            self.send_response(200)
            self.send_header('Content-Type', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
            safe_fname2 = fname.encode('ascii', 'replace').decode('ascii').replace('?','_')
            self.send_header('Content-Disposition', f'attachment; filename="{safe_fname2}"')
            self.send_header('Content-Length', str(len(excel_bytes)))
            self.end_headers()
            self.wfile.write(excel_bytes)
            return

        elif path.startswith('/case-comment/'):
            user = self.current_user()
            if not user: self.send_json({'error':'Not authenticated'},401); return
            case_id = path.split('/')[-1]
            payload = self.get_json()
            comment = (payload.get('comment') or '').strip()
            if not comment: self.send_json({'error':'Empty comment'},400); return
            add_case_comment(case_id, user, comment)
            self.send_json({'ok': True})
            return

        elif path.startswith('/case-forward/'):
            user = self.require_pricing()
            if not user: return
            case_id  = path.split('/')[-1]
            form     = self.get_form()
            comments = form.get('mark_comments','').strip()
            update_case_status(case_id, 'forwarded_to_exec', mark_comments=comments,
                               final_sent_at=str(datetime.now())[:19])
            self.redirect('/cases')
            return

        elif path.startswith('/case-recommend/'):
            user = self.current_user()
            if not user: return
            if user.get('role') not in (ROLE_CFO, ROLE_CEO):
                self.send_html('<h2 style="padding:40px">Access denied.</h2>', 403); return
            case_id    = path.split('/')[-1]
            form       = self.get_form()
            decision   = form.get('decision','')
            conditions = form.get('conditions','').strip()
            comment    = form.get('comment','').strip()
            record_exec_decision(case_id, user, decision, conditions=conditions, comment=comment)
            self.redirect(f'/case/{case_id}')
            return

        elif path.startswith('/case-release/'):
            user = self.require_pricing()
            if not user: return
            case_id = path.split('/')[-1]
            form    = self.get_form()
            release_case(case_id, user, final_premium=form.get('final_premium',''))
            self.redirect(f'/case/{case_id}')
            return

        elif path.startswith('/case-recall/'):
            user = self.current_user()
            if not user: return
            if user.get('role') not in (ROLE_CFO, ROLE_CEO) and not is_superadmin(user):
                self.send_html('<h2 style="padding:40px">Access denied.</h2>', 403); return
            case_id = path.split('/')[-1]
            form    = self.get_form()
            recall_case_decision(case_id, user, reason=form.get('reason','').strip())
            self.redirect(f'/case/{case_id}')
            return

        elif path.startswith('/case-upload/'):
            user = self.current_user()
            if not user: self.send_json({'error':'Not authenticated'},401); return
            case_id = path.split('/')[-1]
            case    = get_case(case_id)
            if not case: self.send_html('<h2>Case not found</h2>',404); return
            ct = self.headers.get('Content-Type','')
            if 'multipart/form-data' not in ct:
                self.send_json({'error':'Expected multipart'},400); return
            fs         = self.parse_multipart()
            doc_type   = fs.get('doc_type','support') if isinstance(fs.get('doc_type'), str) else 'support'
            visible_to = fs.get('visible_to','all')   if isinstance(fs.get('visible_to'), str) else 'all'
            upload_dir = os.path.join(OUT, 'cases', case_id)
            os.makedirs(upload_dir, exist_ok=True)
            for field in ['doc_file','tender_file']:
                fi = fs.get(field)
                if fi and isinstance(fi, dict) and fi.get('filename'):
                    safe  = ''.join(c if c.isalnum() or c in '._- ' else '_' for c in fi['filename'])
                    fpath = os.path.join(upload_dir, safe)
                    with open(fpath,'wb') as fh: fh.write(fi['data'])
                    vt = 'actuarial' if field=='tender_file' else visible_to
                    dt = 'tender'    if field=='tender_file' else doc_type
                    add_case_document(case_id, case['quote_id'], user, dt, safe, fpath, vt)
            support_files = fs.get('support_files')
            if support_files:
                items = support_files if isinstance(support_files, list) else [support_files]
                for fi in items:
                    if isinstance(fi, dict) and fi.get('filename'):
                        safe  = ''.join(c if c.isalnum() or c in '._- ' else '_' for c in fi['filename'])
                        fpath = os.path.join(upload_dir, safe)
                        with open(fpath,'wb') as fh: fh.write(fi['data'])
                        add_case_document(case_id, case['quote_id'], user, 'support', safe, fpath, 'all')
            if doc_type == 'pricing_report' and case['status'] == 'awaiting_pricing_report':
                update_case_status(case_id, 'awaiting_actuarial_report')
                conn2 = get_db()
                acts  = conn2.execute("SELECT email,name FROM users WHERE role='actuarial'").fetchall()
                q2    = conn2.execute('SELECT client FROM quotes WHERE id=?',(case['quote_id'],)).fetchone()
                conn2.close()
                client_name = q2['client'] if q2 else 'Client'
                for a in acts:
                    send_notification_email(a['email'],
                        f'AAR BQE — Actuarial Report Required: {client_name}',
                        f'Dear {a["name"]},\n\nThe Pricing team has submitted their report for {client_name}. '
                        f'Please log in and upload your independent actuarial pricing recommendation.\n\n'
                        f'Note: The pricing team\'s report is NOT visible to you — independence is required.\n\n'
                        f'Login: https://business-quotation.aar-insurance.com/case/{case_id}')
            elif doc_type == 'actuarial_report' and case['status'] == 'awaiting_actuarial_report':
                update_case_status(case_id, 'actuarial_complete')
                send_notification_email('mbomet@aar.co.ke',
                    'AAR BQE — Actuarial Report Submitted',
                    f'The Actuarial team has submitted their pricing recommendation. '
                    f'Both reports are now available for your review.\n\n'
                    f'https://business-quotation.aar-insurance.com/case/{case_id}')
            self.redirect(f'/case/{case_id}')
            return
        elif path.startswith('/api/soda-upload/'):
            user = self.current_user()
            if not user: self.send_json({'error':'Not authenticated'},401); return
            queue_id = path.split('/')[-1]
            ct = self.headers.get('Content-Type','')
            if 'multipart/form-data' not in ct:
                self.send_json({'error':'Expected multipart'},400); return
            fs          = self.parse_multipart()
            description = fs.get('description','') if isinstance(fs.get('description'), str) else ''
            upload_dir = os.path.join(OUT, 'soda_intel', queue_id)
            os.makedirs(upload_dir, exist_ok=True)
            intel_files = fs.get('intel_files')
            if intel_files:
                items = intel_files if isinstance(intel_files, list) else [intel_files]
                for fi in items:
                    if isinstance(fi, dict) and fi.get('filename'):
                        safe  = ''.join(c if c.isalnum() or c in '._- ' else '_' for c in fi['filename'])
                        fpath = os.path.join(upload_dir, safe)
                        with open(fpath,'wb') as fh: fh.write(fi['data'])
                        import mimetypes
                        ct2 = mimetypes.guess_type(fpath)[0] or 'application/octet-stream'
                        add_soda_intel_file(queue_id, user, safe, fpath, ct2,
                                            os.path.getsize(fpath), description)
            self.send_json({'ok': True})
            return

        elif path == '/api/provider/add':
            user = self.current_user()
            if not user or not is_superadmin(user):
                self.send_json({'error':'Superadmin only'},403); return
            payload = self.get_json()
            pid = add_provider(payload, user)
            self.send_json({'ok': True, 'id': pid})
            return

        elif path.startswith('/api/provider/') and path.endswith('/toggle'):
            user = self.current_user()
            if not user or not is_superadmin(user):
                self.send_json({'error':'Superadmin only'},403); return
            pid     = path.split('/')[-2]
            payload = self.get_json()
            toggle_provider(pid, payload.get('active', True))
            self.send_json({'ok': True})
            return

        elif path.startswith('/api/provider/') and not path.endswith('/toggle'):
            user = self.current_user()
            if not user or not is_superadmin(user):
                self.send_json({'error':'Superadmin only'},403); return
            pid     = path.split('/')[-1]
            payload = self.get_json()
            update_provider(pid, payload)
            self.send_json({'ok': True})

        elif path == '/admin/rate-adj/add':
            user = self.current_user()
            if not user or not is_superadmin(user):
                self.send_json({'error':'Superadmin only'},403); return
            payload = self.get_json()
            set_rate_adjustment(
                payload.get('industry','ALL'),
                payload.get('benefit','ALL'),
                float(payload.get('pct', 0)),
                user['email']
            )
            self.send_json({'ok': True})

        elif path == '/admin/rate-adj/delete':
            user = self.current_user()
            if not user or not is_superadmin(user):
                self.send_json({'error':'Superadmin only'},403); return
            payload = self.get_json()
            delete_rate_adjustment(payload.get('id',''))
            self.send_json({'ok': True})

        else:
            self.send_error(404)
