#!/usr/bin/env python3
"""
mAARifa regression harness.

Asserts the engine's behaviour against the AUTHORITATIVE SOURCES:
  * Corporate_Write_Up.docx      -> corporate inpatient benefit bands
  * AAR MICRO ... SCHEDULE V1    -> micro benefit schedule
  * Pricing_Tool_V3.xlsx         -> base rate tables

Every expected value below is transcribed from those documents, NOT from the
engine. If someone changes a formula or a rate and it stops matching the
document, this fails loudly.

Run:  python3 tests/regression.py
Exit: 0 = all pass, 1 = failures
"""
import sys, os, json, traceback

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

PASS, FAIL = [], []

def check(name, got, want, tol=0.51):
    ok = (abs(got - want) <= tol) if isinstance(want, (int, float)) and isinstance(got, (int, float)) else (got == want)
    (PASS if ok else FAIL).append((name, got, want))
    return ok

def section(t):
    print(f"\n--- {t} ---")

# ─────────────────────────────────────────────────────────────────────
# Authoritative expectations, transcribed from the source documents
# ─────────────────────────────────────────────────────────────────────

# Corporate write-up, inpatient benefit table. Representative limit per band.
WU_BANDS = [400_000, 750_000, 1_500_000, 2_500_000, 4_000_000, 6_000_000, 8_000_000, 10_000_000]

WU = {
    # band value per Cat I..VIII. 'PCT50' = 50% of the inpatient limit.
    'pre':        ['PCT50', 'PCT50', 500_000, 600_000, 650_000, 750_000, 800_000, 1_100_000],
    'psych':      ['PCT50', 400_000, 500_000, 750_000, 800_000, 1_000_000, 1_200_000, 1_500_000],
    'con':        [100_000, 100_000, 150_000, 200_000, 200_000, 250_000, 250_000, 300_000],
    'le':         [50_000, 75_000, 75_000, 100_000, 120_000, 150_000, 200_000, 200_000],
    'war':        ['PCT50', 500_000, 1_000_000, 1_500_000, 1_500_000, 1_500_000, 1_500_000, 1_500_000],
    'rc':         [10_000, 10_000, 14_000, 15_000, 15_000, 16_000, 20_000, 25_000],
    'air':        [50_000, 50_000, 70_000, 75_000, 75_000, 75_000, 75_000, 100_000],
    'dental_ip':  [250_000, 300_000, 300_000, 400_000, 400_000, 450_000, 500_000, 600_000],
    'optical_ip': [250_000, 300_000, 300_000, 400_000, 400_000, 450_000, 500_000, 600_000],
    'prosthesis': [100_000, 120_000, 150_000, 200_000, 200_000, 250_000, 250_000, 250_000],
    'mat_comp':   [125_000, 125_000, 125_000, 150_000, 150_000, 200_000, 200_000, 200_000],
}

# Micro benefit schedule V1 (with Mark's override: 100k pre-existing = 50%)
MICRO_SCHED = {
    1_000_000: {'pre': 350_000, 'con': 100_000, 'mat': 75_000, 'le': 75_000, 'op': 100_000, 'den': 10_000, 'opt': 10_000},
    750_000:   {'pre': 300_000, 'con': 75_000,  'mat': 75_000, 'le': 75_000, 'op': 75_000,  'den': 10_000, 'opt': 10_000},
    500_000:   {'pre': 250_000, 'con': 50_000,  'mat': 75_000, 'le': 50_000, 'op': 75_000,  'den': 10_000, 'opt': 10_000},
    300_000:   {'pre': 150_000, 'con': 50_000,  'mat': 50_000, 'le': 30_000, 'op': 60_000,  'den': 5_000,  'opt': 5_000},
    200_000:   {'pre': 100_000, 'con': 50_000,  'mat': 40_000, 'le': 20_000, 'op': 50_000,  'den': 5_000,  'opt': 5_000},
    100_000:   {'pre': 50_000,  'con': 50_000,  'mat': 30_000, 'le': 20_000, 'op': 50_000,  'den': 5_000,  'opt': 5_000},
}

# Pricing Tool V3 'Base Rates' -> Maternity (rows 84-94), M+0 column
MATERNITY_M0 = {
    50_000: 1_218, 75_000: 2_438, 80_000: 2_681, 100_000: 3_654, 150_000: 5_562,
    180_000: 7_231, 200_000: 8_344, 250_000: 10_847, 300_000: 13_350, 350_000: 15_853,
}

# Micro rates schedule V1, inpatient M+0
MICRO_IP_M0 = {
    1_000_000: 19_434, 750_000: 17_518, 600_000: 16_560, 500_000: 15_602,
    300_000: 10_066, 250_000: 9_663, 200_000: 7_294, 150_000: 7_109, 100_000: 6_929,
}


def main():
    import maarifa.db as db
    db.init_db()
    from maarifa.pricing import (get_rate, get_micro_rate, micro_for, calc,
                                 std_newly, benefit_band)

    section("Corporate inpatient bands vs write-up")
    for key, vals in WU.items():
        for L, want in zip(WU_BANDS, vals):
            w = int(L * 0.5) if want == 'PCT50' else want
            got = benefit_band(key, L)
            check(f"{key} @ IP {L:,}", got, w)

    section("Sub-limits must never exceed the inpatient limit")
    for key in ['pre', 'psych', 'con', 'le', 'war', 'newly', 'dental_ip', 'optical_ip', 'prosthesis']:
        for L in [100_000, 300_000, 400_000, 500_000, 750_000, 1_000_000, 2_000_000, 10_000_000]:
            got = benefit_band(key, L)
            if isinstance(got, (int, float)):
                check(f"{key} <= IP @ {L:,}", got <= L, True)

    section("Newly diagnosed banding")
    for L, want in [(500_000, 500_000), (900_000, 900_000), (1_000_000, 1_000_000),
                    (1_900_000, 1_500_000), (3_000_000, 2_200_000), (5_000_000, 2_500_000),
                    (7_000_000, 3_000_000), (10_000_000, 3_500_000)]:
        check(f"newly @ IP {L:,}", std_newly(L), want)

    section("Maternity rate table restored from Pricing Tool V3")
    for L, want in MATERNITY_M0.items():
        check(f"maternity M+0 @ {L:,}", get_rate('maternity', L, 'M+0'), want)

    section("Maternity monotonic and capped at 500k")
    prev = 0
    for L in sorted(MATERNITY_M0):
        r = get_rate('maternity', L, 'M+0')
        check(f"maternity monotonic @ {L:,}", r >= prev, True)
        prev = r
    check("maternity 500k extrapolates", get_rate('maternity', 500_000, 'M+0') > MATERNITY_M0[350_000], True)

    section("Interpolation matches Pricing Tool row 73")
    check("OP 120,000 M+0 == 37,422.6", get_rate('outpatient', 120_000, 'M+0'), 37_422.6, tol=1.0)
    check("IP 110,000 M+3 == 31,860", get_rate('inpatient', 110_000, 'M+3'), 31_860, tol=1.0)

    section("Outpatient rate capped at benefit limit")
    for L in [40_000, 50_000, 60_000, 66_000, 75_000, 80_000]:
        for t in ['M+2', 'M+3', 'M+4', 'M+5']:
            check(f"OP rate<=limit {L:,} {t}", get_rate('outpatient', L, t) <= L, True)

    section("Micro benefit schedule")
    for L, want in MICRO_SCHED.items():
        got = micro_for(L)
        for k, v in want.items():
            check(f"micro {k} @ IP {L:,}", got.get(k), v)
    check("micro 1.5M band removed", 1_500_000 not in __import__('maarifa.constants', fromlist=['x']).MICRO_BENEFITS, True)
    check("micro 600k maps to 500k band", micro_for(600_000).get('pre'), 250_000)

    section("Micro rates")
    for L, want in MICRO_IP_M0.items():
        check(f"micro ip M+0 @ {L:,}", get_micro_rate('ip', L, 'M+0'), want)

    section("Micro has no co-payment (guiding note 8)")
    base = {'client_name': 'T', 'industry': 'Other', 'categories': [{
        'name': 'M', 'product_type': 'Micro', 'panel': 'AAR Flex',
        'ip_limit': 300_000, 'op_limit': 60_000, 'den_limit': 0, 'opt_limit': 0, 'mat_limit': 0,
        'den_basis': 'Standalone', 'opt_basis': 'Standalone', 'mat_basis': 'In-built within IP',
        'population': {'M+0': 10}}]}
    import copy
    a = calc(copy.deepcopy(base))
    b2 = copy.deepcopy(base); b2['categories'][0]['copay'] = 20
    b = calc(b2)
    check("micro ignores copay", abs(sum(a['totals'].values()) - sum(b['totals'].values())) < 1, True)

    section("Rates emitted to M+6 with zero population, premium unaffected")
    q = {'client_name': 'T', 'industry': 'Other', 'categories': [{
        'name': 'S', 'product_type': 'Standard Corporate', 'panel': 'Comprehensive',
        'ip_limit': 2_000_000, 'op_limit': 120_000, 'den_limit': 0, 'opt_limit': 0, 'mat_limit': 0,
        'den_basis': 'Standalone', 'opt_basis': 'Standalone', 'mat_basis': 'In-built within IP',
        'population': {'M+0': 10, 'M+1': 5, 'M+2': 3}}]}
    r = calc(q)
    tiers = [x['tier'] for x in r['categories'][0]['rows']]
    for t in ['M+3', 'M+4', 'M+5', 'M+6']:
        check(f"{t} rate row present", t in tiers, True)
    exp = sum((x['ip_rate'] + x['op_rate']) * x['heads'] for x in r['categories'][0]['rows'])
    check("premium ignores empty tiers", abs(sum(r['totals'].values()) - exp) < 1, True)

    # ── report ────────────────────────────────────────────────────
    print("\n" + "=" * 62)
    print(f"PASSED {len(PASS)}   FAILED {len(FAIL)}")
    if FAIL:
        print("\nFAILURES:")
        for n, got, want in FAIL[:40]:
            print(f"  {n:<44} got {got!r:>14}  want {want!r}")
        if len(FAIL) > 40:
            print(f"  ... and {len(FAIL)-40} more")
    print("=" * 62)
    return 1 if FAIL else 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(2)
