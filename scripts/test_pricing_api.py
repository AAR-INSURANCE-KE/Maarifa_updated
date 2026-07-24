"""
Pricing contract test for mAARifa.

Run from the BQE_v11 directory:   python scripts/test_pricing_api.py

Guards the bug that left the premium pane at KES 0: calc_with_options() must
return correct figures AND the result must be JSON-serialisable (no circular
reference), because /api/price serialises it before the browser can render it.
"""
import os, sys, json

# allow running from scripts/ or from BQE_v11/
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import maarifa.db as db
from maarifa.pricing import calc_with_options

PAYLOAD = {
    "client": "Test Client", "broker": "Test Broker", "industry": "Private",
    "loading_pct": "",
    "categories": [{
        "name": "Staff", "product_type": "Standard Corporate", "panel": "Open Panel",
        "tier1_restricted": False, "ip_limit": 500000, "op_limit": 50000,
        "den_limit": 0, "opt_limit": 0, "mat_limit": 0,
        "den_basis": "Standalone", "opt_basis": "Standalone", "mat_basis": "In-built within IP",
        "copay_tier1": 0, "copay_other": 0,
        "population": {"M+0": 8, "M+1": 7, "M+2": 6, "M+3": 5, "M+4": 5,
                       "M+5": 0, "M+6": 4, "M+7": 0, "M+8": 0, "M+9": 0},
    }],
}

EXPECT_LIVES = 113
EXPECT_FAMILIES = 35


def main():
    db.init_db()
    r = calc_with_options(PAYLOAD)
    checks = []

    def chk(name, cond, got):
        checks.append((name, bool(cond), got))

    chk("gross > 0",            r.get('gross', 0) > 0,            r.get('gross'))
    chk("total_lives == 113",  r.get('total_lives') == EXPECT_LIVES,    r.get('total_lives'))
    chk("total_families == 35",r.get('total_families') == EXPECT_FAMILIES, r.get('total_families'))
    chk("per_member > 0",      r.get('per_member', 0) > 0,        r.get('per_member'))
    chk("has totals dict",     isinstance(r.get('totals'), dict), type(r.get('totals')).__name__)

    # The critical one: the API serialises with default=str. Must not raise.
    json_ok, json_err = True, ''
    try:
        s = json.dumps(r, default=str)
        chk("JSON-serialisable",   len(s) > 0, f"{len(s)} chars")
    except Exception as e:
        json_ok = False; json_err = str(e)
        chk("JSON-serialisable",   False, json_err)

    print("mAARifa pricing contract test")
    print("-" * 48)
    allok = True
    for name, ok, got in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name:<22} got={got}")
        allok = allok and ok
    print("-" * 48)
    print("RESULT:", "ALL PASS" if allok else "FAILURES PRESENT")
    sys.exit(0 if allok else 1)


if __name__ == "__main__":
    main()
