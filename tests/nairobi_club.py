#!/usr/bin/env python3
"""
End-to-end test: the Nairobi Club quote from Minet.

This is the exact shape that broke in production — 3 categories, 3 options,
mixed Micro and Standard Corporate, and a category (CAT C) with population on
M+0 only. It exercises every defect Mitchelle and Kelvin reported.
"""
import sys, os, json
sys.path.insert(0, os.environ.get('BQE_APP', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')))

import maarifa.db as db
db.init_db()
from maarifa.pricing import calc_with_options
from maarifa.docx_builder import build_docx, all_categories, ip_limits, micro_limit_rows

POP = {
    'CAT A': {'M+0': 4,  'M+1': 2,  'M+2': 1,  'M+3': 11, 'M+4': 2,  'M+5': 1, 'M+6': 2},
    'CAT B': {'M+0': 22, 'M+1': 15, 'M+2': 15, 'M+3': 32, 'M+4': 20, 'M+5': 4, 'M+6': 7},
    'CAT C': {'M+0': 20},
}

# Minet's three options
OPTS = [
    ('Option 1', {
        'CAT A': dict(ip=1_000_000, mat=75_000,  op=100_000, den=10_000, opt=10_000, prod='Standard Corporate', panel='Open'),
        'CAT B': dict(ip=500_000,   mat=50_000,  op=50_000,  den=5_000,  opt=5_000,  prod='Standard Corporate', panel='Tier 1 Restricted'),
        'CAT C': dict(ip=300_000,   mat=30_000,  op=30_000,  den=5_000,  opt=5_000,  prod='Micro',              panel='AAR Flex'),
    }),
    ('Option 2', {
        'CAT A': dict(ip=1_000_000, mat=100_000, op=150_000, den=15_000, opt=15_000, prod='Standard Corporate', panel='Open'),
        'CAT B': dict(ip=750_000,   mat=75_000,  op=75_000,  den=7_500,  opt=7_500,  prod='Standard Corporate', panel='Tier 1 Restricted'),
        'CAT C': dict(ip=300_000,   mat=50_000,  op=30_000,  den=5_000,  opt=5_000,  prod='Micro',              panel='AAR Flex'),
    }),
    ('Option 3', {
        'CAT A': dict(ip=1_000_000, mat=200_000, op=200_000, den=20_000, opt=20_000, prod='Standard Corporate', panel='Open'),
        'CAT B': dict(ip=750_000,   mat=100_000, op=100_000, den=10_000, opt=10_000, prod='Standard Corporate', panel='Tier 1 Restricted'),
        'CAT C': dict(ip=300_000,   mat=50_000,  op=30_000,  den=5_000,  opt=5_000,  prod='Micro',              panel='AAR Flex'),
    }),
]


def cat(name, d):
    return {
        'name': name, 'product_type': d['prod'], 'panel': d['panel'],
        'ip_limit': d['ip'], 'op_limit': d['op'],
        'den_limit': d['den'], 'opt_limit': d['opt'], 'mat_limit': d['mat'],
        'den_basis': 'Standalone', 'opt_basis': 'Standalone',
        'mat_basis': 'In-built within IP',
        'population': POP[name],
    }


payload = {
    'client': 'Nairobi Club', 'scheme_name': 'Nairobi Club', 'broker': 'Minet Kenya',
    'industry': 'Private', 'prepared_by': 'Mitchelle Kiprono', 'job_title': 'Assistant BDM',
    'options': [{'name': n, 'categories': [cat(c, d) for c, d in cs.items()]} for n, cs in OPTS],
}

r = calc_with_options(payload)

FAIL = []
def ck(name, cond, detail=''):
    (print(f"  PASS  {name}") if cond else FAIL.append(name) or print(f"  FAIL  {name}  {detail}"))

print("\n=== Nairobi Club end-to-end ===\n")

opts = r.get('options') or []
ck("3 options priced", len(opts) == 3, f"got {len(opts)}")

# CAT C population must not be zero (Mitchelle #4)
for i, o in enumerate(opts, 1):
    cc = [c for c in o['categories'] if c['name'] == 'CAT C']
    if cc:
        fam = sum(cc[0].get('population', {}).values()) if isinstance(cc[0].get('population'), dict) else 0
        rows = cc[0].get('rows') or []
        heads = sum(x['heads'] for x in rows)
        ck(f"Opt{i} CAT C population carried", heads == 20, f"heads={heads}")
        ck(f"Opt{i} CAT C micro rates present", any(x.get('ip_rate') for x in rows), "no rates")

# All option limits present in the benefit tables (Mitchelle #1, #3)
lims = ip_limits(r)
ck("IP table covers 500k, 750k, 1M", set(lims) == {500_000, 750_000, 1_000_000}, f"got {lims}")

allc = all_categories(r)
op_lims = sorted(set(c['op_limit'] for c in allc if c['product_type'] != 'Micro'))
ck("OP table covers all option limits",
   set(op_lims) == {50_000, 75_000, 100_000, 150_000, 200_000}, f"got {op_lims}")

mr = micro_limit_rows(r)
ck("Micro schedule present", len(mr) == 1, f"got {len(mr)}")
if mr:
    ck("Micro OP shows the QUOTED 30,000 not schedule 60,000", mr[0]['op'] == 30_000, f"got {mr[0]['op']}")

# Premium per option must differ and be non-zero
tot = []
for i, o in enumerate(opts, 1):
    t = sum(o['totals'].values()) if o.get('totals') else 0
    tot.append(t)
    print(f"      Option {i} risk premium: KES {t:,.0f}")
ck("each option priced separately", len(set(round(x) for x in tot)) == 3, f"{tot}")
ck("option premiums ascending", tot[0] < tot[1] < tot[2], f"{tot}")

# Render the document
out = '/tmp/nairobi_club_out.docx'
r['config'] = {'client': 'Nairobi Club', 'scheme_name': 'Nairobi Club', 'broker': 'Minet Kenya',
               'industry': 'Private', 'prepared_by': 'Mitchelle Kiprono', 'job_title': 'Assistant BDM'}
build_docx(r, out)
ck("docx generated", os.path.exists(out) and os.path.getsize(out) > 10_000,
   f"{os.path.getsize(out) if os.path.exists(out) else 0} bytes")

print(f"\n{'ALL PASS' if not FAIL else 'FAILURES: ' + ', '.join(FAIL)}")
sys.exit(1 if FAIL else 0)
