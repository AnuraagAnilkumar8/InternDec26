# OCSF schema support: what is supported, simplified or not supported

Task 02 of the assignment asks to "identify unsupported or ambiguous schema features". This is the answer for **OCSF 1.10.0**, with the `host` profile switched on.

- **This file** explains each feature and why it was handled that way.
- **The exact list** (every field and entity) is written automatically by the generator to `ocsf/generated/schema_report.md` each time it runs:
  ```
  python manage.py generate_ocsf                  # prints a summary
  python manage.py generate_ocsf --show-skipped   # prints every item
  ```
  The generator never skips anything silently. Anything it leaves out or simplifies appears in that summary.

## 1. Supported

| OCSF feature | How the app handles it |
|---|---|
| `dictionary.json` attributes | Each class or object attribute is merged on top of its dictionary definition, which supplies the type, caption and array flag. |
| `extends` inheritance | Followed through the whole chain (for example `device` → `endpoint` → `_entity` → `object`). Child definitions win, and allowed values are merged. |
| Child overrides | A class can change an attribute's requirement, allowed values, type (16 cases, e.g. `user.name` → `username_t`) or array flag. |
| `$include` | Includes are expanded. Profile attributes are tagged with their profile. |
| Profiles | Only those listed in `OCSF_PROFILES` are applied. Today that's `host`. |
| Types (`*_t`) | Reduced to their basic type, keeping the type's `regex`, `max_len` and `range` checks. |
| Enums | Become dropdown `choices` and are validated. |
| Object links | A link to one object becomes a ForeignKey. A list of objects becomes a ManyToMany. |
| Arrays of values or enums | Stored as JSON, and every item is validated. |
| `requirement` | Required fields block saving. Recommended fields give a warning. |
| Constraints | Both kinds in 1.10.0 are enforced: `at_least_one` (54 uses) and `just_one` (3 uses). |
| Derived values | `category_uid`, `class_uid` and `type_uid`, plus enum caption "siblings" (e.g. `type_id` 1 → `type` "Server"), are filled in automatically. |
| Deprecated fields | Fields OCSF has deprecated are left out of new models. Fields that disappear from the schema later are **kept** and marked deprecated, so no data is lost. |

## 2. Simplified (works, but with less checking than OCSF intends)

| Feature | Count | What happens |
|---|---|---|
| Generic type `object` (mostly `unmapped`) | 82 fields | Stored as free JSON. The contents aren't checked, because OCSF doesn't define them. |
| Free-form `json_t` fields (e.g. `data`) | 18 fields | Stored as free JSON, contents not checked. |
| Links beyond the depth limit | 0 today | With all objects on, every link is a real link. With a smaller scope, such links are stored as JSON and listed in the report. |

## 3. Not supported

| Feature | Uses in 1.10.0 | Why / effect |
|---|---|---|
| **12 other profiles** (`security_control`, `cloud`, `ai_operation`, `network_proxy`, `osint`, …) | 2,254 fields | They're switched off, so their fields don't exist in the app. They can be switched on in `OCSF_PROFILES` and regenerated. The biggest is `security_control`, with 1,460 fields. |
| **`datetime` profile** | applies to all timestamps | In OCSF this profile automatically adds a readable `*_dt` date field next to each timestamp. The app doesn't generate those, and timestamps are stored as numbers (milliseconds). |
| **Extensions** (`extensions/linux`, `macos`, `windows`) | 3 extensions | Not read. Their extra classes and fields aren't available. |
| `observable` | 46 | Not generated. OCSF uses these to build an `observables` list for searching. |
| `associations` | 4 | Hints such as "`user` goes with `dst_endpoint`". Not enforced. |
| `references`, `source`, `suppress_checks` | 248, 9, 4 | Documentation links and notes for the official validator. Not used. |

## 4. Ambiguous points and the decision made

1. **Deprecated Logs and Components (26).** OCSF marks some whole classes and objects as deprecated, for example `security_finding`, `account_change` and the `*_query` classes. They're still generated so that older data can be stored, and the report names the replacement for each. *Question for the lead: should they be hidden?*
2. **A list of objects loses its order.** OCSF arrays are ordered lists, but a ManyToMany link is an unordered set, so the order and any duplicates in, say, a list of `evidences` aren't kept.
3. **Linked records are shared, not copied.** In OCSF each event carries its own copy of `user`, `device` and so on. Here a Log *links* to one stored User, so editing that User changes what every linked Log shows. A User that's still linked can't be deleted.
4. **Required fields inside a linked object.** Each object's own required fields are checked when that object is saved, whether it's saved on its own or nested inside a Log.
5. **"Unknown" (0) and "Other" (99).** Choosing 0 (Unknown) counts as filling a required enum. Choosing 99 (Other) gives a warning unless the matching text field (for example `type`) explains it.
6. **Templates aren't real objects.** `_entity`, `_resource` and the base `object` exist only to be inherited from, so they aren't generated. That's why 196 of the 199 object files become Components.
7. **Version.** The app is pinned to **1.10.0**. GitHub `main` is now 1.11.0-dev. To upgrade on purpose, run `generate_ocsf --allow-version-change`.
8. **Scope.** All 80 event classes and all 196 objects are generated (`OCSF_EVENT_CLASSES = 'all'`, `OCSF_ALL_OBJECTS = True`). The assignment says to agree on coverage with the supervisor.
