"""mAARifa — AAR Insurance Kenya | Health Intelligence Platform.
Module: constants  (auto-split from monolithic app.py; bodies unchanged).
"""

import os, json, math, uuid, zipfile, html, smtplib, ssl, sqlite3, hashlib, datetime, random
import secrets, time, csv, io
from datetime import date, timedelta, datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from email.message import EmailMessage
import threading
import logging, logging.handlers


ADDITIONAL_BENEFITS = [
    'Pre-existing / Chronic Conditions (enhanced limit)',
    'Organ Transplant',
    'Newly Diagnosed Chronic Illnesses',
    'Psychiatric & Psychological Illnesses',
    'Congenital Conditions',
    'Neo-natal & Prematurity',
    'First Ever Emergency Caesarean Section',
    'Maternity Related Complications',
    'Non-accidental Dental (Inpatient)',
    'Non-accidental Optical (Inpatient)',
    'External Prosthesis / Medical Appliances',
    'Last Expense (enhanced)',
    'Passive War / Terrorism / Political Violence',
    'Post-Hospitalisation (28 days)',
    'Home Nursing',
    'Overseas Treatment on Referral',
    'Air Ticket & Accommodation (Overseas Referral)',
    'Renal Dialysis',
    'Oncology / Cancer Treatment',
    'Spinal Injury',
    'HIV/ARV Treatment',
    'Physiotherapy (Outpatient)',
    'Group Excess of Loss',
    'Wellness / Medical Check-ups',
    'Occupational Therapy',
    'Dental — Orthodontics',
    'Dental — Root Canal',
    'Dental — Dentures',
    'Other (specify)',
]

ROLE_PRICING   = 'pricing'

ROLE_SALES_LDR = 'sales_lead'

ROLE_SALES     = 'sales'

ROLE_ACTUARIAL = 'actuarial'

ROLE_CFO       = 'cfo'

ROLE_CEO       = 'ceo'

ROLE_VIEWER    = 'viewer'

ALL_ROLES      = [ROLE_PRICING, ROLE_SALES_LDR, ROLE_SALES, ROLE_ACTUARIAL, ROLE_CFO, ROLE_CEO, ROLE_VIEWER]

DASHBOARD_ROLES= {ROLE_PRICING, ROLE_SALES_LDR, ROLE_CFO, ROLE_CEO}

SESSIONS = {}   # token → {user_id, email, name, role, expires}

SESSION_TTL = 8 * 3600  # 8 hours

TIERS = [f'M+{i}' for i in range(10)]

LEVY  = 0.002

PHCF  = 0.0025

STAMP = 40

AAR_ORANGE = 'ED7D31'   # primary header fill (exact from doc)

AAR_ORANGE2= 'F3A671'   # secondary / alternating

AAR_PEACH  = 'FCE4D6'   # light alternating rows

AAR_NAVY   = '323E4F'   # dark header alternative

AAR_CHAR   = '3B3838'   # body text

AAR_GREY   = 'D9D9D9'   # light grey rows

AAR_MUTED  = '767171'   # muted text

AAR_WHITE  = 'FFFFFF'

LINE       = 'D9D9D9'

AAR_RED    = 'E30613'

COPAY_FACTORS = {
    (0,0):1.00,(300,0):0.97,(500,0):0.95,(1000,0):0.92,(1500,0):0.88,
    (0,300):0.96,(0,500):0.94,(300,300):0.95,(500,300):0.94,(500,500):0.89,
    (1000,300):0.90,(1000,500):0.86,(1500,300):0.85,(1500,500):0.82,
}

MICRO_BENEFITS = {
    # AAR Micro Health Option — Rates & Benefits Schedule V1.
    # Bands key on the micro inpatient limit. 100k pre-existing is 50% of the
    # limit per Mark Bomet's instruction (schedule shows 100,000; 50% adopted).
    1000000:{'op':100000,'den':10000,'opt':10000,'pre':350000,'con':100000,'mat':75000,'le':75000},
    750000: {'op':75000, 'den':10000,'opt':10000,'pre':300000,'con':75000, 'mat':75000,'le':75000},
    500000: {'op':75000, 'den':10000,'opt':10000,'pre':250000,'con':50000, 'mat':75000,'le':50000},
    300000: {'op':60000, 'den':5000, 'opt':5000, 'pre':150000,'con':50000, 'mat':50000,'le':30000},
    200000: {'op':50000, 'den':5000, 'opt':5000, 'pre':100000,'con':50000, 'mat':40000,'le':20000},
    100000: {'op':50000, 'den':5000, 'opt':5000, 'pre':50000, 'con':50000, 'mat':30000,'le':20000},
}

# Micro inpatient sub-limits that are expressed as wording or as a percentage.
MICRO_EXTRA = {
    'psych_pct': 20,          # Psychiatry = 20% of the micro IP limit
    'lodger':    '8 years',
    'ward':      'General Ward Bed',
    'dental_ip': {1000000:100000, 750000:100000, 500000:100000, 300000:50000, 200000:30000, 100000:30000},
    'optical_ip':{1000000:100000, 750000:100000, 500000:100000, 300000:50000, 200000:30000, 100000:30000},
    'accident_dent_opt': 'Covered to the full limit',
    'panel':     'AAR Flex',
}
