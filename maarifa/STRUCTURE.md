# mAARifa package structure

Entry point: ../app.py  ->  maarifa.main.main()
Run: `python app.py` (or run.bat). Monolith preserved as ../app_monolith_backup.py.

Layering (imports only ever point downward — no cycles):

  config.py          paths, rates.json/settings load, SODA limit fallbacks, env secrets
  constants.py       AAR colours, tiers, levies, roles, copay/micro dicts, SESSIONS store
  utils.py           nint/nflt/fmt/esc, closest, tier_weight, payload hashes
  logging_setup.py   logger init + log_info/warn/error
  security.py        login rate limiter, upload validation, filename sanitising
  db.py              get_db (WAL), db_write decorator, init_db (schema)
  auth.py            passwords, login/session/tokens, MFA/TOTP, login-attempt log
  platform_admin.py  superadmin, platform settings, user admin, live SODA/loading getters
  pricing.py         rate lookups, std_* enhancers, calc, calc_with_options, rate adjustments
  quotes.py          save/search/versions/outcome, SODA queue (+v14), drafts, analytics
  workflow.py        actuarial case workflow
  notifications.py   SMTP: approval + case notification email
  docx_builder.py    Word proposal builder + all docx helpers
  providers.py       provider CRUD + multi-sheet Excel panel export (AAR only)
  tenders.py         tender intelligence
  ai.py              AI analyst (get key, ai_query, market context)
  seed.py            synthetic/sample seeding + placeholder purge
  backup.py          daily DB backup scheduler
  pages/             HTML builders: dashboard, main_app, soda_pages, superadmin,
                     market, cases, providers_page, maintenance, static_pages
  server.py          Handler — do_GET / do_POST routing
  main.py            bootstrap: init_db, seed, start scheduler, serve
