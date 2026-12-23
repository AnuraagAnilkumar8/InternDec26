# Dynamic OCSF CRUD Application

A Django web app that turns the official **OCSF schema** (Open Cybersecurity Schema Framework) into a working database, Admin, validation and JSON API automatically, with an interactive interface on top: paste a log and watch it become OCSF, explore the schema as a picture, and level up as you go.

- **Pinned schema:** OCSF **1.10.0**. All 80 event classes ("Logs") and 196 objects ("Components") are covered.
- **Nothing is written by hand per entity.** One command reads the schema JSON files and generates the models, links, Admin screens and validation rules.
- **Friendly names:** event classes are **Logs**, objects are **Components**, and what you save is a **record**. The real OCSF name is always shown next to the friendly one.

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

The frontend needs no Node and no build step. Alpine.js and the fonts (Atkinson Hyperlegible) are bundled in `neon/static/neon/`, and everything else is plain CSS and JavaScript, so the app also works offline.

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

- **Every Log type and every Component type** gets entries: roughly 1,000 in all.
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
| Home | `/` | Paste a log and see it turned into OCSF (below) |
| Dashboard | `/hud/` | Your level, how many Log types you have explored, a next goal, and a tile per category that opens to show its types and newest records |
| Logs / Components | `/logs/`, `/components/` | Browse every type, then its records |
| New record | `/entry/<type>/new/` | Step-by-step form that shows what is still required |
| Map | `/map/` | What each type is made of, as a picture you zoom into (below) |
| Recent activity | `/quests/` | Everything done in the app, newest first |
| Achievements | `/achievements/` | Milestones for learning OCSF |
| Admin | `/admin/` | Generic Django Admin for every type |

**Ctrl+K** opens a search that jumps anywhere. Under **Settings** in the menu:
- **Theme:** light, dark, or the same as your system.
- **Effects:** Full (all motion), Less (short fades only) or Off (nothing moves). It starts on Off when the system's "reduce motion" setting is on.
- **Sounds:** off by default.

### Home: turn a log into OCSF

Pick one of the sample logs, or choose **Paste your own**. The log is on the left, and the same log as an OCSF picture is on the right.

- **Formats it reads:** JSON, XML (such as Windows events), CEF, `key=value`, web server and syslog lines.
- **Log types it recognises by itself:** Authentication, Network Activity, HTTP Activity, DNS Activity and Process Activity. For any other log, choose the type from the list.
- **What it cannot place, it shows you.** Drag or click a leftover piece, or select any text in the log, then click the part it belongs to. Wrong values can be taken out again in the table below the picture.
- **The check is the real one.** "Valid OCSF" comes from the same validation as the API. Nothing is stored until you press **Save as a record**.

Try this made-up log:

```json
{"timestamp":"2026-12-22T22:41:09Z","event":"login","outcome":"failure","username":"maya.r","src_ip":"198.51.100.77","src_port":50122,"dest_host":"vpn-gw-02","app":"CorpVPN","reason":"Wrong one-time code","mfa":"yes","laptop":"MAYA-LT-14","country":"Iceland"}
```

It reads as "maya.r failed to sign in to vpn-gw-02 from 198.51.100.77 at 22:41:09." Two pieces are left over: drag `MAYA-LT-14` onto **Device** and choose **Hostname**. The country stays unplaced, because OCSF keeps it inside a nested Location component that this page cannot fill yet.

How it works: a fixed set of rules in `neon/readlog.py`, so the same log always gives the same result. To add a new name for a field, add it to `ALIASES` in that file. One log at a time, up to 10,000 characters.

> Do not paste real client or company logs unless you are allowed to. Saved records keep the original text in `raw_data`.

### Map: what a type is made of

The type you picked is in the middle, with its main parts around it. The colours mean the same here and on the home page, and each kind has its own place: **who** on the left, **where** on the right, **what** at the top and **proof** at the bottom. When all the parts are of one kind, they form a ring instead. On the home page a part moves to another side when its own is full.

- **Filled circles** are required parts. (On the home page, filled means the log has a value for it.)
- **Click a part** to zoom into it. **Zoom out**, or the browser's Back button, goes back.
- **List** shows every link in both directions, including the smaller parts the picture leaves out.

OCSF does not define who / where / what / proof. That grouping is this app's own, set by the rules in `neon/picture.py`.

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

Note on depth: while `OCSF_ALL_OBJECTS = True` (today's setting), every Component is generated anyway, so the depth limit no longer decides which objects are included. Each object still records its real distance from the nearest Log. To make depth matter again, run with `--no-all-objects` or set `OCSF_ALL_OBJECTS = False`.

### Upgrading to a new OCSF release

Do this in steps, so you can check the migration before it touches the database. Back up `db.sqlite3` first.

1. Point `OCSF_SCHEMA_DIR` at the new schema and set `OCSF_VERSION` in `config/settings.py` to its version. Without that, the generator refuses the new version.
2. Optionally run `check_schema --only-problems` to see what differs.
3. Regenerate the files:
   ```powershell
   .venv\Scripts\python manage.py generate_ocsf
   ```
   Read the `!` notes it prints. They list fields kept as deprecated, type changes kept as `schema_conflict`, and placeholders that became links.
4. Create the migration, but don't apply it yet:
   ```powershell
   .venv\Scripts\python manage.py makemigrations ocsf
   ```
5. Review the new file in `ocsf/migrations/`:
   - `AddField` and `CreateModel` are normal.
   - `AlterField` is normal when only the choices or labels changed.
   - There should be no `DeleteModel` and no `RemoveField`. The one safe exception is a JSON placeholder that has become a list link (see `DESIGN.md` §4). It only happens when the generator printed "is now a real link" for that field.
   - `sqlmigrate ocsf <number>` shows the exact SQL.
6. Apply it with `.venv\Scripts\python manage.py migrate`, then run the tests and `check_schema`.

Shortcut: `generate_ocsf --migrate` runs steps 3, 4 and 6 in one go, with no chance to review. Use it only when you already know what the schema change is.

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
| `GET /api/entities/` | Every Log and Component type. `?kind=log` or `?kind=component` filters. |
| `GET /api/entities/<name>/` | One type's fields: type, requirement, enum options, links |
| `POST /api/entities/<name>/validate/` | Checks a JSON body against OCSF rules without saving |
| `GET` / `POST /api/entities/<name>/records/` | List entries (`?q=` searches text fields and id, `?limit=` up to 500, default 50) / create one (nested OCSF JSON is accepted) |
| `GET /api/entities/<name>/records/<id>/` | One entry. Links are shown as ids. `?format=ocsf` returns it as a nested OCSF JSON document instead. |
| `PUT` / `PATCH /api/entities/<name>/records/<id>/` | Update. Both behave the same: send only the fields to change, and the rest are kept. |
| `DELETE /api/entities/<name>/records/<id>/` | Delete. Refused with `409` while another entry still links to it. |
| `GET /api/graph/` | Every type and link in the schema, as nodes and links |

- **Not signed in:** every endpoint answers `401` with `{"ok": false, "error": "Sign in required."}`. It never redirects to the sign-in page.
- **Writes need a CSRF token** (Django's standard check). `POST`, `PUT`, `PATCH` and `DELETE` must send an `X-CSRFToken` header, or they get `403`. The app's pages read the token from `<meta name="csrf-token">`.
- **Errors** are `{"ok": false, "error": "..."}`, plus an `issues` list when validation fails (`400`).

## 7. Tests

```powershell
.venv\Scripts\python manage.py test
```

There are 63 tests, covering the schema loader, generation (including "no new migration when nothing changed"), validation, the API, sign-in and security, the demo data, the log reader and the map. A full run takes about 1–2 minutes.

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
  neon/                      the frontend
    views.py  urls.py        pages, and the small JSON endpoints they use (/hud-api/)
    readlog.py               reads a pasted log into OCSF fields (home page)
    samples.py               the made-up sample logs
    picture.py               icon and place of each type (map and home page)
    achievements.py          achievements and explored Log types
    templates/  static/      HTML, CSS, JavaScript, fonts, Alpine.js
```

## 10. Troubleshooting

| Problem | Fix |
|---|---|
| `pip` is blocked on Windows | Use `python -m pip ...` |
| The page has no styles when debug is off | The app serves its own static files in that case, so hard-refresh with Ctrl+F5 |
| "Setup needed" on another computer | The first account can only be created on the machine running the app |
| `generate_ocsf` refuses the schema | It is a different OCSF version. Check `version.json`, or pass `--allow-version-change` on purpose. |
| Demo says "already loaded" | That is expected. Use `--reset` for fresh timestamps. |
