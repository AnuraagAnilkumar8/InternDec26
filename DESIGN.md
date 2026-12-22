# Design: Dynamic OCSF CRUD application

A Django app that builds its database models, relationships, admin screens, validation and API **from the official OCSF schema**. It's pinned to **OCSF 1.10.0**. No model, field, enum or admin screen is written by hand for any single OCSF entity.

Related docs:
- `SCHEMA_SUPPORT.md`: which schema features are supported, simplified or unsupported, and the ambiguous ones.
- `NEON_PROGRESS.md`: a dated build log.

---

## 1. The idea in one picture

```
 OCSF schema folder (read-only)          generate_ocsf                       Running app
 ─────────────────────────────    ──────────────────────────────    ─────────────────────────────
 dictionary.json  categories.json  1. loader.py  resolve extends,     registry.py  reads the ledger
 events/**.json   objects/*.json      $include, profiles, dictionary     │
 profiles/*.json  version.json     2. resolved_schema.json               ├─ models.py   (Django ORM)
                                   3. codegen.py  merge into ledger      ├─ admin.py    (generic admin)
                                      generated/entities.json            ├─ validation.py
                                   4. render models.py                   ├─ records.py  (nested CRUD)
                                   5. makemigrations + migrate           ├─ api.py      (JSON API)
                                   + schema_report.md (what was skipped) └─ neon/       (custom UI)
```

The schema is the source of truth. One command turns it into code, and from then on everything reads one generated file, the **ledger** (`ocsf/generated/entities.json`).

## 2. Main parts

| Part | File(s) | Job |
|---|---|---|
| Schema loader | `ocsf/schema/loader.py` | Reads the raw OCSF files. Follows `extends` chains, expands `$include`, applies only the enabled profiles, and merges each attribute over `dictionary.json`. Collects the objects the chosen classes reference. Records everything it skips (`report()`). |
| Code generator | `ocsf/schema/codegen.py` | Turns the resolved schema into the **ledger**, merges it with the previous ledger (see §4), and renders `models.py`. |
| Command | `manage.py generate_ocsf` | Runs the steps above. `--migrate` also creates and applies the migration. It prints a summary of skipped and simplified parts. |
| Registry | `ocsf/registry.py` | The single runtime view of "which entities and fields exist". Everything else asks the registry, never a hard-coded list. |
| Base models | `ocsf/base.py` | Two small hand-written base classes (`OcsfEvent`, `OcsfObject`) that every generated model inherits. `clean()` runs OCSF validation, and `save()` fills in derived values. |
| Validation | `ocsf/validation.py` | Checks required and recommended fields, types, enums, regex, max length, range, and the `at_least_one` / `just_one` constraints. Works on plain dictionaries, so forms, Admin and the API share it. |
| Records | `ocsf/records.py` | Generic create, update and export. Accepts a full OCSF JSON event with nested objects and saves it all in one transaction. |
| Admin | `ocsf/admin.py` | One loop registers every generated model with a generic `ModelAdmin` (list columns, search, required/recommended/optional sections, link pickers). |
| API | `ocsf/api.py`, `/api/…` | Discovery and CRUD for a future UI (see §6). |
| Schema check | `manage.py check_schema` | An independent, read-only comparison of the built app against the official files. |
| Custom UI | `neon/` | The frontend: light and dark theme, a log-to-OCSF reader, a picture map and a dashboard. Its pages use the same registry, validation and records layer, so browsing, forms and the map need no per-entity code. The exceptions are the reader's rules for common log types (`neon/readlog.py`) and the map's icon and grouping rules (`neon/picture.py`). |

## 3. How OCSF maps to Django

| OCSF | Django | Why |
|---|---|---|
| Event class (e.g. `authentication`) | A model inheriting `OcsfEvent`, table `ocsf_authentication` | Stable, predictable table names. |
| Object (e.g. `user`) | A model inheriting `OcsfObject`, table `ocsf_user` | |
| Scalar attribute | `TextField`, `BigIntegerField`, `FloatField` or `BooleanField` | Storage is deliberately coarse (see below). |
| Enum (`*_id`) | Integer or text field with `choices` | Gives Admin a dropdown, and validation checks the value. |
| Link to one object | `ForeignKey(..., on_delete=PROTECT)` | A User can't be deleted while a Log still points to it. |
| List of objects | `ManyToManyField` (table `ocsf_<entity>__<field>`) | |
| List of values or enums | `JSONField`, every item validated | |
| `object` / `json_t` (e.g. `unmapped`) | `JSONField`, contents not checked | OCSF doesn't define the contents. |

**Every column is nullable, and the rules live in the validation layer rather than in the database.** OCSF rules (required, regex, max length, range) are enforced in `validation.py`, not as database constraints. So when a new OCSF release tightens a rule, nothing needs a risky database migration; the new rule simply applies on the next save.

## 4. Schema changes and data safety

The **ledger** remembers every entity and field the app has ever generated. When the schema changes, `merge_ledger` compares the old and new versions:

| Change in OCSF | What happens |
|---|---|
| New entity or field | Added. Migration: add table or column. |
| Field or entity removed | **Kept** and marked `deprecated`. The column and data stay, and the generator prints a notice. |
| Field's storage type changes | Old storage is **kept** and flagged `schema_conflict`. Nothing is converted silently. |
| JSON placeholder becomes a real link | Converted only if the column holds no data. Otherwise it's kept and flagged. |
| No change | Output is byte-identical (sorted, no timestamps), so there's no new migration. |
| New OCSF version | Refused unless `--allow-version-change` is given, so an upgrade is always a deliberate choice. |

**The one safe `RemoveField`.** A field that links to an object outside the scope is stored as a JSON placeholder. If a later run brings that object into scope, the generator turns the placeholder into a real link, but only when the column is empty in every row (`_column_is_empty` in `generate_ocsf.py`). Otherwise it keeps the JSON and flags `schema_conflict`. When this happens:
- a single link becomes an `AlterField` (JSON column → ForeignKey);
- a list link becomes a `RemoveField` of the empty JSON column, plus a new link table.

That's why migration `0002_full_ocsf_scope` has 3 `RemoveField` steps: `graph.edges`, `graph.nodes` and `sbom.software_components`. No data was lost, because all three were empty. Any other `RemoveField` or `DeleteModel` in a generated migration is a bug and must not be applied.

This was tested end to end on a scratch copy: a new object and a new field appeared in Admin and the API with no code edits, a removed field kept all its stored values, and a second run said "No changes".

## 5. Validation flow

```
Admin form / neon form / API JSON
        │
        ▼
validation.derive()    fills class_uid, category_uid, type_uid and enum captions
validation.validate()  errors block saving; warnings only advise
        │
        ▼
OcsfBase.clean()       turns errors into Django ValidationErrors (shown by Admin)
records.save_record()  saves nested objects in one transaction
```

The same rules run whichever way the data comes in, so Admin can't bypass them.

## 6. Ready for a future UI (the JSON API)

| Endpoint | Purpose |
|---|---|
| `GET /api/meta/` | OCSF version, profiles, database status, counts |
| `GET /api/categories/` | Categories and their Logs |
| `GET /api/entities/` | Every entity, with field count and required fields |
| `GET /api/entities/<name>/` | Full field metadata: type, requirement, choices, link target, regex, range |
| `POST /api/entities/<name>/validate/` | Check data without saving |
| `GET/POST /api/entities/<name>/records/` | List or create entries (links can be ids or nested objects) |
| `GET/PUT/PATCH/DELETE /api/entities/<name>/records/<id>/` | Read, update, delete |
| `GET /api/graph/` | Every type and link in the schema, as nodes and links. The map page loads one type at a time from its own `/hud-api/links/<type>/` instead. |

Extras:
- `?kind=log|component` on the entity list.
- `?q=` (search) and `?limit=` on the record list.
- `?format=ocsf` on one record, which returns nested OCSF JSON.
- If you're not signed in, every endpoint returns `401`.
- Writes need an `X-CSRFToken` header.
- Full details are in `README.md` §6.

A new UI only needs this API. The `neon/` frontend is an example of a custom UI built on the same layer.

## 7. Key decisions

1. **Generate real model code, not dynamic models at runtime.** `models.py` is ordinary Django, so migrations, Admin and tooling work as normal, and changes can be reviewed in a diff.
2. **The ledger is the memory.** It's what makes "never destroy data" possible: the app knows what it generated before, even after OCSF removes something.
3. **Links are shared, not copied.** A Log links to one stored User instead of carrying its own copy, which avoids duplicates. The cost is that editing a User changes every Log that shows it (see `SCHEMA_SUPPORT.md` §4).
4. **Scope is a setting.** `OCSF_EVENT_CLASSES`, `OCSF_ALL_OBJECTS`, `OCSF_OBJECT_DEPTH` and `OCSF_PROFILES` decide what's generated. Today it's all 80 classes, all 196 objects and the `host` profile. While `OCSF_ALL_OBJECTS` is on, the depth limit no longer decides which objects are included (every object is). It only records each object's distance from the nearest Log.
5. **SQLite.** Simple for a single developer. Nothing is SQLite-specific, so moving to Postgres is a settings change.
6. **Nothing is silent.** Skipped or simplified schema parts are printed and written to `generated/schema_report.md`.

## 8. Testing

- **`python manage.py test`: 63 automated tests.** They cover:
  - the loader (inheritance, profiles, depth)
  - data safety (deprecated fields kept, repeatable output, no migration needed)
  - validation (required fields, types, enums, constraints, invalid input)
  - nested import and export
  - API add, view, edit and delete
  - all 276 entities generated
  - the schema check and schema report
  - the UI pages and security
  - the log reader and the map
- **`python manage.py check_schema`:** compares all 276 entities against the official files (279/279 pass). It's been shown to catch planted mismatches.

## 9. Known limitations

- Only the `host` profile is on, so 2,254 fields from the other 12 profiles don't exist yet. The `datetime` profile's `*_dt` fields and the Linux/macOS/Windows extensions aren't supported.
- Lists of objects (ManyToMany) don't keep their order or duplicates.
- Free-form JSON fields (`unmapped`, `data`, …) aren't validated inside.
- Admin links related records by picking an existing entry. There are no inline "create related record here" forms yet.
- The 26 deprecated Logs and Components are still generated.
- No automated tests yet for adding, editing and deleting through Admin, or for Network Activity. These were checked by a one-off script.
- The schema folder path defaults to this PC. Set `OCSF_SCHEMA_DIR` on another machine.

The full list is in `SCHEMA_SUPPORT.md`.
