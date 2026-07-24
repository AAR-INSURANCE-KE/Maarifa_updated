# mAARifa BQE v2.5 — deployment and test notes

## Data safety — read first

**The update does not touch your live data.** Every table is created with
`IF NOT EXISTS`, nothing is dropped or truncated, and no `DELETE` runs at
start-up. The four new master-data tables create themselves empty on first run.
This was tested against a database loaded with users, quotations and the full
provider panel: all row counts were identical before and after, and existing
quotations remained readable.

**The one real risk is copying the wrong folder.** The full package ships a
starter database for local testing, containing seeded demo users and no
quotations. If that `db\` folder is copied onto the server it will replace the
live database and every quotation, user, approval and audit record will be lost.

So:

- Deploy by replacing **individual files only** — the list is in section 2.
- **Never copy the `db\` folder** to the server.
- **Back up `C:\Business_Quotation_Engine\` before deploying.**

Two things are delivered:

1. **`mAARifa_v2_5_DEPLOY_for_IT.zip`** — the individual files that changed, to replace on the live server.
2. **`mAARifa_BQE_v2_5_FULL.zip`** — the complete platform to run on your ThinkPad and test first.

Test locally before deploying. Nothing here should go to the live server untested.

---

## 1. Test locally on the ThinkPad first

1. Unzip `mAARifa_BQE_v2_5_FULL.zip` anywhere, e.g. `C:\maarifa_test\`
2. Double-click **`RUN_LOCAL.bat`**
3. Open **http://localhost:8600** and log in as `mbomet@aar.co.ke` / `Welcome2024!`

It runs on port **8600**, not 8501, so it cannot clash with the live server.

### Run the automated checks

From a command prompt in the unzipped folder:

```
python tests\regression.py
python tests\nairobi_club.py
```

`regression.py` checks the engine against the source documents — the corporate
write-up, the micro schedule V1, and Pricing Tool V3. It should report
**274 passed, 0 failed**.

`nairobi_club.py` rebuilds the actual Minet quote (3 categories, 3 options,
mixed micro and standard) and should report **ALL PASS**.

If either fails, do not deploy. Send me the output.

### What to check by hand

- **Admin > Master Data** — add a benefit, set graduated limits, scope it to an
  industry, save, then generate a quote and confirm it appears in the Word file.
- **Quotations** (`/quotes`) — search a client, open Versions, click Revise, confirm
  the form repopulates and saving creates a new version.
- **Admin > Users** — add a user and confirm they now appear in the list.
- Generate a multi-option quote and check the Word output: a Summary of Benefits
  per option, all limits present, orange/peach tables throughout.

---

## 2. Deploying to the live server

Give `mAARifa_v2_5_DEPLOY_for_IT.zip` to IT. Deployment is a file replacement — no schema migration
is needed; the new tables create themselves on first start.

**Files to replace in `C:\Business_Quotation_Engine\`:**

| File | Destination |
|---|---|
| `pricing.py` | `maarifa\pricing.py` |
| `docx_builder.py` | `maarifa\docx_builder.py` |
| `constants.py` | `maarifa\constants.py` |
| `quotes.py` | `maarifa\quotes.py` |
| `platform_admin.py` | `maarifa\platform_admin.py` |
| `server.py` | `maarifa\server.py` |
| `db.py` | `maarifa\db.py` |
| `master_data.py` | `maarifa\master_data.py` *(new file)* |
| `master_data_page.py` | `maarifa\pages\master_data_page.py` *(new file)* |
| `quotes_browse.py` | `maarifa\pages\quotes_browse.py` *(new file)* |
| `rates.json` | `data\rates.json` |
| `benefit_schedule.json` | `data\benefit_schedule.json` *(new file)* |

**Rules:**

- Replace **whole files**. Do not paste sections — that is what corrupted
  `main_app.py` previously.
- **Do not touch `main.py`.** Server start-up code lives only there.
- **Preserve the production `db\` folder.** Do not copy the test database over it.
- Back up the folder before replacing anything.
- Restart the service, then open
  `https://business-quotation.aar-insurance.com/` and generate one test quote.

---

## 3. What changed

### Corrected pricing

- **Maternity rate table repaired.** It held two merged tables: the true maternity
  rates and Maternity Related Complications (keyed by inpatient limit). The
  complications rows had overwritten maternity at 100k, 150k, 200k, 250k and 300k,
  pricing those limits at roughly an eighth of correct. Rebuilt from Pricing Tool V3
  rows 84–94; complications now live in their own table.
- **Inpatient 110,000 at M+3** corrected from 31,111 to **31,860** by linear
  interpolation between the 100k and 150k rows.
- **Outpatient rates capped at the benefit limit.** Affects 12 cells, all at limits
  of 80,000 and below on families of M+2 and larger. This reduces premium on that
  segment — see the note below.
- **Maternity above 350,000** extrapolates to a ceiling of 500,000. Above that the
  quote is blocked with a message directing it to Pricing.
- Interpolation confirmed against Pricing Tool V3 `Base Rates` row 73. Same formula,
  same result: a 120,000 outpatient limit prices at 37,422.6 at M+0.

### Benefit schedule now data, not code

`data/benefit_schedule.json` holds every inpatient benefit and band, transcribed
from the signed write-up. The engine and the Word builder both read from it.

- Five previously missing rows added: non-accidental dental in-patient, non-accidental
  optical in-patient (incl. laser), accident-related dental and optical, external
  prosthesis and appliances, overseas treatment on referral.
- Drifted bands corrected: pre-existing, psychiatric, last expense, passive war,
  air ticket, home nursing wording.
- **A sub-limit can never exceed the inpatient limit.** That rule is enforced in one
  place, so no benefit definition can reintroduce it.

### Micro

- Benefit schedule rebuilt from Schedule V1. The 1,500,000 band removed; 100,000 band
  added with pre-existing at 50% per your instruction.
- Limits between bands round **down** (a 600,000 limit takes the 500,000 band).
- **No co-payment** applied, per guiding note 8.
- Dental and optical support both **family shared** (published M+0–M+6 rates) and
  **per person** (M+0 rate × lives).
- Maternity remains in-built and unpriced. Enhancements are handled by a loading in
  Admin > Master Data.
- The micro table in the write-up now shows the **quoted** limits, so it can no longer
  contradict the Summary of Benefits.

### Word output

- Benefit tables are built from **all options**, not just the first. A Summary of
  Benefits renders per option.
- Population and rates carry categories with population on a single family size, which
  is why CAT C was showing blank.
- Unit rates run to M+6 regardless of population; empty tiers add no premium.
- Population, rates and premium tables now use AAR orange and peach. No navy remains.
- NHIF replaced by SHIF.

### Admin > Master Data (`/admin/master-data`)

- Edit any band of the shipped schedule. Overridden cells are highlighted.
- Add your own benefits by typing the name, with graduated limits per band, scoped by
  industry and product type. They appear in the write-up automatically.
- Register rate loadings as a percentage or flat amount, per family or per life.
- Every change is recorded with who made it and when.

### Quotations (`/quotes`)

- Search saved quotations by client or broker, browse versions, load one back into the
  form, and save as a new version against the same parent.
- **Quotes no longer need a generated Word document to be visible.** The old search
  filtered on `doc_generated=1`, which is the likely reason Mitchelle could not see
  hers.

### Admin > Users

- Adding a user was failing on every attempt. When the monolithic `app.py` was split
  into modules, `platform_admin.py` lost its `bcrypt` import, so `admin_add_user`
  raised `NameError` each time — and the endpoint returned success regardless, so the
  interface reported no error. Fixed, with validation for blank names, invalid emails
  and duplicates.

### Deleting test quotations (Quotations screen, superadmin only)

After testing on the live server you will want to remove the quotations you
created. On **Quotations**, tick the ones to remove, type a reason, and click
**Delete selected**.

- Only the quotations you tick are removed, together with their category rows,
  approval queue entries and case records.
- Users, providers, platform settings and every quotation you did not tick are
  untouched.
- A reason is required and the deletion is written to the audit trail **before**
  the rows are removed, so the record survives the deletion.
- The panel and the tick boxes are only rendered for the superadmin account.
  A sales or pricing user cannot see them, and the endpoint rejects them even if
  called directly.

Tested: two test quotations deleted from a set of three, the third left intact,
audit record readable afterwards, and a sales account blocked with a 403.

### Menu links

The v2.4 package shipped the new screens but not the menu entries that reach
them, so nothing appeared to change on the live server. **Quotations** and
**Master Data** now appear in the top navigation, and both are also linked from
the Admin page. Master Data is restricted to Pricing and the superadmin.

---

## 4. Two decisions for you

**The outpatient cap is commercial, not just technical.** A 40,000 limit at M+5 moves
from 60,604 to 40,000. Charging a premium above the maximum annual payout cannot be
justified actuarially, but this is your thinnest-margin segment. Confirm before it
goes live.

**Nairobi Club needs re-quoting.** Options 2 and 3 use maternity at 100,000 and
200,000, both affected by the corrupted table. Regenerate on v2.4 before the proposal
goes any further with Minet.

Two anomalies also remain in **Pricing Tool V3** itself, not the platform: outpatient
M+5 shows a rate of exactly 70,000 against a 70,000 limit (a limit pasted into a rate
cell), and the inpatient M+3 dip that has now been interpolated in the platform. Both
should be corrected at source so the workbook and the platform agree.
