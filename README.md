# Dynamic OCSF CRUD Applicationocsf-neon

A Django web app that turns the official **OCSF schema** (Open Cybersecurity Schema Framework) into a working database, Admin, validation and JSON API automatically, with a cyberpunk-style, game-like interface on top.

- **Pinned schema:** OCSF **1.10.0**. All 80 event classes ("Logs") and 196 objects ("Components") are covered.
- **Nothing is written by hand per entity.** One command reads the schema JSON files and generates the models, links, Admin screens and validation rules.
- **Friendly names:** event classes are **Logs**, objects are **Components**, and records are **Entries**. The real OCSF name is always shown next to the friendly one.

More detail:
- [`DESIGN.md`](DESIGN.md): how it is built and why.
- [`SCHEMA_SUPPORT.md`](SCHEMA_SUPPORT.md): which schema features are supported, simplified or left out.
- [`NEON_PROGRESS.md`](NEON_PROGRESS.md): a dated build log.

---

## 1. Requirements

| What | Version | Notes |
|---|---|---|
| Python | 3.12 | On Windows, always run `python -m pip`, not `pip.exe`, because Smart App Control blocks `pip.exe`. |
| Python packages | see `requirements.txt` | Only Django and its small helpers. |
| OCSF schema folder | 1.10.0 | Needed **only** to regenerate the models (section 5). The app itself runs from the generated files in `ocsf/generated/`. |

The frontend needs no Node and no build step. Tailwind, Alpine.js, GSAP, Cytoscape.js and the fonts are bundled in `neon/static/neon/`, so the app also works offline.

## 2. Set up and run

Run these from the `ocsf-neon` folder. The commands are for Windows; on macOS or Linux use `.venv/bin/python` instead.

```powershell
# 1. Create a virtual environment and install the packages
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt

# 2. Create the database tables (SQLite, stored in db.sqlite3)
.venv\Scripts\python manage.py migrate

# 3. Start the app
.venv\Scripts\python manage.py runserver
```

Open **http://127.0.0.1:8000/**.

### First sign-in

Every page needs a sign-in. The first time, the app sends you to **Create your account** (`/signin/setup/`).

- This page only works while there are **no accounts yet**, and only from the computer running the app, so nobody on the network can claim it first.
- That first account is the owner, and it can also use the Django Admin at `/admin/`.

Add more accounts later in Admin, under **Users**.

### Port

By default the app runs on port 8000. If you run the sister app `ocsf-ops` at the same time, give it another port, for example `runserver 8001`.

## 3. Demo data

The app starts empty. To fill it with realistic sample data:

```powershell
.venv\Scripts\python manage.py seed_demo           # add the demo (does nothing if it is already loaded)
.venv\Scripts\python manage.py seed_demo --clear   # remove exactly what the demo added
.venv\Scripts\python manage.py seed_demo --reset   # remove, then add again with fresh timestamps
```

The demo is a fictional company network, "Kestrel-Voss", using only `example` domains and documentation IP ranges.

- **Every Log type and every Component type** gets entries: about 1,050 in all.
- **The Components are linked to each other** wherever the schema has a relationship, so the relationship map and the "used by" panels have connections to show.
- **Log entries are spread over the last 24 hours.** Authentication and Network Activity tell a small story, including a password-spraying burst.
- **Everything is built from the schema** (`ocsf/demo.py`), so the demo keeps working when the schema changes.
- **Every entry passes OCSF validation.** At the end the command prints how many entries it made per type, and any type it had to skip and why.

| Option | Default | What it sets |
|---|---|---|
| `--count N` | 24 | Authentication and Network Activity entries |
| `--per-type N` | 3 | Entries per Component type |
| `--per-log N` | 4 | Entries per other Log type |

Your own entries are never touched: `--clear` removes only records listed in the demo's own ledger table. Demo data never counts toward achievements.

## 4. What you can do in the app

| Screen | URL | What it is for |
|---|---|---|
| Loading screen | `/` | Boots the app ("system integrity low" → healed). A skip button appears after the first visit. |
| HUD dashboard | `/hud/` | Category tiles with entry counts, database status, schema version, total entries |
| Logs / Components | `/logs/`, `/components/` | Browse every type, then its entries |
| New entry ("mission") | `/entry/<type>/new/` | Step-by-step form with an integrity bar that fills as required fields are done |
| Relationship map | `/map/` | A skill-tree style graph of how types link. Click a node to jump to that type. |
| Quest log | `/quests/` | Recent activity |
| Achievements | `/achievements/` | Badges such as "First entry" |
| Admin | `/admin/` | Generic Django Admin for every type |

**Ctrl+K** opens a command search that jumps anywhere. An **effects level** setting has three choices:
- **Full:** the city, glitches and transitions.
- **Calm:** gentle transitions, with no glitches or flashes.
- **Off:** nothing moves.

It starts on Off when the system's "reduce motion" setting is on. UI sounds are off by default.

## 5. Regenerating from the OCSF schema

The models come from the schema. The schema folder is read, never written.

```powershell
# Check the schema files for problems first (optional)
.venv\Scripts\python manage.py check_schema --only-problems

# Regenerate the models, then create and apply the migration
.venv\Scripts\python manage.py generate_ocsf --schema C:\path\to\ocsf-schema --migrate
```

What `generate_ocsf` does:
1. Loads `dictionary.json`, `categories.json`, `events/` and `objects/`.
2. Resolves `extends` inheritance, `$include` profiles and child overrides.
3. Writes `ocsf/resolved_schema.json`, then `ocsf/models.py` and the ledger `ocsf/generated/entities.json`.
4. Prints what it skipped or simplified. The full list is in `ocsf/generated/schema_report.md`.

Safety rules:
- **No data is lost.** A field removed from the schema is kept and marked deprecated instead of being dropped.
- **Nothing changes needlessly.** Running it again with no schema change creates no new migration.
- **The version is pinned.** A schema whose version differs from the pinned 1.10.0 is refused unless you pass `--allow-version-change`.

Useful options: `--classes authentication,network_activity` (narrow the scope), `--depth N`, `--profiles host,cloud`, `--show-skipped`. The defaults come from the `OCSF_*` settings in `config/settings.py`.

How types are mapped:

| OCSF | Django |
|---|---|
| enum | field with `choices` |
| object | `ForeignKey` |
| array of objects | `ManyToManyField` |
| array of primitives or enums | validated `JSONField` |
| table name | `ocsf_<name>` |

## 6. JSON API

The API needs a signed-in session, like every page. A frontend can discover everything from it.

| Endpoint | Returns |
|---|---|
| `GET /api/meta/` | Schema version, counts |
| `GET /api/categories/` | OCSF categories with their Logs |
| `GET /api/entities/` | Every Log and Component type |
| `GET /api/entities/<name>/` | One type's fields: type, requirement, enum options, links |
| `POST /api/entities/<name>/validate/` | Checks a JSON body against OCSF rules without saving |
| `GET` / `POST /api/entities/<name>/records/` | List entries / create one (nested OCSF JSON is accepted) |
| `GET` / `PUT` / `DELETE /api/entities/<name>/records/<id>/` | One entry |
| `GET /api/graph/` | Nodes and links for the relationship map |

## 7. Tests

```powershell
.venv\Scripts\python manage.py test
```

There are 48 tests, covering the schema loader, generation (including "no new migration when nothing changed"), validation, the API, sign-in and security, and the demo data. A full run takes about 1–2 minutes.

## 8. Settings

The app is safe by default. Change it with environment variables:

| Variable | Default | What it does |
|---|---|---|
| `NEON_DEBUG` | off | `1` shows Django's debug pages. Local development only. |
| `NEON_SECRET_KEY` | random, saved in `.secret_key` | Set your own key. Keep `.secret_key` private. |
| `NEON_ALLOWED_HOSTS` | localhost only | Comma-separated extra host names or IPs, for example to share on your network |
| `NEON_CSRF_TRUSTED_ORIGINS` | none | Needed when serving from another origin |
| `NEON_HTTPS` | off | `1` when behind HTTPS: secure cookies, HTTPS redirect, HSTS |
| `OCSF_SCHEMA_DIR` | `C:\Users\User\work\ocsf-schema` | Where `generate_ocsf` and `check_schema` look for the schema |

Other built-in protections:
- **Sign-in lockout:** 5 wrong passwords from one address locks it out for 15 minutes.
- **Session length:** sessions end 12 hours after sign-in.
- **Request size limit:** request bodies are capped at 1 MB.

## 9. Folder map

```
ocsf-neon/
  manage.py
  requirements.txt
  db.sqlite3                 the database (this app only, not shared with ocsf-ops)
  config/                    Django settings and top-level URLs
  ocsf/                      the schema-driven backend
    schema/                  loader.py (reads OCSF), codegen.py (writes models)
    generated/               entities.json (the "ledger"), info.json, schema_report.md
    models.py                generated, do not edit by hand
    base.py                  the two hand-written base model classes
    registry.py              runtime view of which types and fields exist
    validation.py            OCSF rules: required, types, enums, constraints
    records.py               generic create / update / delete / export
    demo.py                  schema-driven demo data
    admin.py  api.py         generic Admin and JSON API
    management/commands/     generate_ocsf, check_schema, seed_demo
  neon/                      the cyberpunk frontend: views, templates, static files, gamification
```

## 10. Troubleshooting

| Problem | Fix |
|---|---|
| `pip` is blocked on Windows | Use `python -m pip ...` |
| The page has no styles when debug is off | The app serves its own static files in that case, so hard-refresh with Ctrl+F5 |
| "Setup needed" on another computer | The first account can only be created on the machine running the app |
| `generate_ocsf` refuses the schema | It is a different OCSF version. Check `version.json`, or pass `--allow-version-change` on purpose. |
| Demo says "already loaded" | That is expected. Use `--reset` for fresh timestamps. |
