"""mAARifa — AAR Insurance Kenya | Health Intelligence Platform.
Module: ai  (auto-split from monolithic app.py; bodies unchanged).
"""

import os, json, math, uuid, zipfile, html, smtplib, ssl, sqlite3, hashlib, datetime, random
import secrets, time, csv, io
from datetime import date, timedelta, datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from email.message import EmailMessage
import threading
import logging, logging.handlers

from maarifa.config import _ENV_AI_KEY
from maarifa.db import get_db
from maarifa.logging_setup import log_error, log_info
from maarifa.platform_admin import get_platform_setting
from maarifa.tenders import get_tender_summary

def get_ai_api_key():
    # Environment variable takes precedence over database setting
    if _ENV_AI_KEY: return _ENV_AI_KEY
    return get_platform_setting('anthropic_api_key','')

def ai_query(prompt, context='', user=None, system_prompt=None):
    api_key = get_ai_api_key()
    if not api_key:
        return {'response': None, 'error': 'API key not configured. Add your Anthropic API key in Admin → AI Integration.'}
    model = get_platform_setting('ai_model', 'claude-sonnet-4-6') or 'claude-sonnet-4-6'
    # Validate model string — correct common mistakes
    model_map = {
        'claude-opus-4-5':   'claude-opus-4-5-20251101',
        'claude-sonnet-4-5': 'claude-sonnet-4-5-20251022',
        'claude-haiku-4-5':  'claude-haiku-4-5-20251001',
    }
    model = model_map.get(model, model)
    if not system_prompt:
        system_prompt = ('You are an expert insurance pricing analyst for AAR Insurance Kenya, '
            'specialising in East African medical insurance. Provide concise, actionable, data-driven insights. '
            'Use KES for currency. Be direct and specific.')
    import urllib.request, urllib.error
    body = json.dumps({
        'model':      model,
        'max_tokens': 2000,
        'system':     system_prompt,
        'messages':   [{'role': 'user', 'content': ((context + '\n\n' + prompt).strip() if context else prompt)}]
    }).encode('utf-8')
    req = urllib.request.Request(
        'https://api.anthropic.com/v1/messages',
        data    = body,
        headers = {
            'Content-Type':      'application/json',
            'x-api-key':         api_key,
            'anthropic-version': '2023-06-01',
        },
        method = 'POST'
    )
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            data     = json.loads(resp.read().decode('utf-8'))
            response = data['content'][0]['text'] if data.get('content') else ''
            tokens   = data.get('usage', {}).get('output_tokens', 0)
            if user:
                try:
                    conn = get_db()
                    conn.execute(
                        'INSERT INTO ai_interactions (id,user_email,user_name,context,prompt,response,tokens_used) VALUES (?,?,?,?,?,?,?)',
                        (uuid.uuid4().hex, user.get('email'), user.get('name'),
                         (context or '')[:500], prompt[:1000], response, tokens))
                    conn.commit(); conn.close()
                except Exception as db_e:
                    log_error(f'[AI] Failed to log interaction: {db_e}')
            log_info(f'[AI] Query by {(user or {}).get("email","?")} — model={model} tokens={tokens}')
            return {'response': response, 'tokens': tokens, 'error': None}
    except urllib.error.HTTPError as e:
        body_text = e.read().decode('utf-8', errors='replace')
        log_error(f'[AI] HTTP {e.code}: {body_text[:300]}')
        if e.code == 401:
            return {'response': None, 'error': 'Invalid API key. Check Admin → AI Integration.'}
        if e.code == 404:
            return {'response': None, 'error': f'Model not found: {model}. Update model in Admin → AI Integration.'}
        if e.code == 429:
            return {'response': None, 'error': 'Rate limit reached. Wait a moment and try again.'}
        return {'response': None, 'error': f'API error {e.code}: {body_text[:200]}'}
    except urllib.error.URLError as e:
        log_error(f'[AI] Connection error: {e.reason}')
        return {'response': None, 'error': f'Cannot reach Anthropic API. Check server internet connectivity. ({e.reason})'}
    except Exception as e:
        log_error(f'[AI] Unexpected error: {e}')
        return {'response': None, 'error': f'AI request failed: {e}'}

def build_market_context():
    td  = get_tender_summary()
    s   = td.get('summary', {})
    pub = td.get('pub_stats', {})
    pri = td.get('priv_stats', {})
    ctx = (
        f"mAARifa MARKET INTELLIGENCE — {date.today()}\n"
        f"Tenders tracked (AAR participated): {s.get('aar_in',0)} | Wins: {s.get('won',0)} | "
        f"Avg rank: {(s.get('avg_rank') or 0):.1f}/{(s.get('avg_n') or 0):.1f} | "
        f"Avg price percentile: {(s.get('avg_percentile') or 0):.1f}% | "
        f"Avg gap to cheapest: +{(s.get('avg_gap_pct') or 0):.1f}%\n\n"
        f"PUBLIC SECTOR ({pub.get('schemes',0)} schemes): "
        f"avg rank {pub.get('avg_rank','?')}/{pub.get('avg_n','?')} | "
        f"avg percentile {pub.get('avg_percentile','?')}% | "
        f"avg gap +{pub.get('avg_vs_cheapest','?')}%\n"
        f"PRIVATE SECTOR ({pri.get('schemes',0)} schemes): "
        f"avg rank {pri.get('avg_rank','?')}/{pri.get('avg_n','?')} | "
        f"avg percentile {pri.get('avg_percentile','?')}% | "
        f"avg gap +{pri.get('avg_vs_cheapest','?')}%\n\n"
    )
    ctx += "COMPETITOR LEAGUE TABLE (cheapest to most expensive):\n"
    ctx += '\n'.join(
        f"- {c['insurer']}: avg percentile {c['avg_percentile']:.0f}%, "
        f"{c['wins']} wins from {c['appearances']} appearances"
        for c in td.get('competitors', [])[:8]
    )
    ctx += "\n\nRECENT SCHEME RESULTS (where AAR participated):\n"
    ctx += '\n'.join(
        f"- {r['scheme']} ({r['sector']}): AAR rank {r['aar_rank']}/{r['n_bidders']}, "
        f"percentile {r['percentile']:.0f}%, "
        f"gap to cheapest +{r['vs_cheapest_pct']:.1f}%, "
        f"cheapest bidder: {r.get('cheapest_insurer','?')}"
        for r in td.get('scheme_results', [])[:10] if r.get('aar_premium')
    )
    by_sector = td.get('by_sector', [])
    if by_sector:
        ctx += "\n\nPERFORMANCE BY SECTOR:\n"
        ctx += '\n'.join(
            f"- {s['sector']}: avg gap +{s['avg_gap']:.1f}%, avg rank {s['avg_rank']:.1f}, {s['n']} schemes"
            for s in by_sector
        )
    return ctx
