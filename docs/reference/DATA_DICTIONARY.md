# ATLAS data dictionary

## Global registry

World import packages use `atlas.world-registry.v1`, a replay timestamp, an entity array and a relationship array. All IDs are stable ASCII slugs. Each record carries a domain, semantic kind, display name, verification and classification, access flag, evidence availability and source URL or an explicit null for synthetic records.

| Field | Meaning |
| --- | --- |
| `available_at` | Earliest time the record can enter a replay. |
| `observed_at` | Event or measurement observation time when supplied. |
| `valid_from`, `valid_to` | Effective interval, inclusive at the start and exclusive at the end. |
| `classification` | `public` or `synthetic`. |
| `verification`, `confidence` | Source status and confidence, reset to unverified and unknown for operator uploads. |
| `access` | `public` or `restricted`. The public workspace excludes restricted content and dependent links. |
| `supersedes` | Earlier record ID in the same kind, access and domain scope. |
| `coordinates` | Optional `[longitude, latitude]` in decimal degrees. |
| `aliases`, `attributes` | Bounded name alternatives and structured domain fields. |
| `origin_id`, `target_id`, `evidence_ids` | An edge's directed endpoints and visible supporting record IDs. |

The app assigns a SHA-256 digest to each normalized record and keeps proposal, review and outcomes in distinct append-only tables. See [Architecture](ARCHITECTURE.md) and the [example package](../../fixtures/world_registry.json).

## Manufacturing reference

The case accepts a local UTF-8 CSV with the eight columns below, in any order. The optional UTF-8 BOM is accepted. Column names are unique. Use the bundled `fixtures/inventory-upload-sample.csv` to try the same user-selected path as an unseen file.

| Column | Contract |
|---|---|
| `record_id` | Unique within this case and facility once a row is confirmed. Case-insensitive, up to 64 ASCII identifier characters, with letters, digits, dots, underscores, and hyphens. |
| `facility` | Stable ID of the selected ATLAS facility, such as `fab-a`. |
| `product` | ATLAS product ID available for that facility at the cutoff, such as `chip-x`. |
| `position_kind` | `on_hand` for stock already available at a location. `backup_capacity` for a maximum supply commitment tied to a qualified supplier. |
| `supplier` | Inventory location for `on_hand`; canonical qualified supplier for `backup_capacity`. Fab A's fictional qualified Chip X backups are Pacific Backup and Harbor Alternate. The unqualified Inland Candidate is quarantined. |
| `quantity` | A whole number from 0 to 100,000. |
| `unit` | `lots`. Convert other units before upload using a verified lot size. |
| `effective_at` | ISO 8601 timestamp with a time zone, for example `2024-04-02T23:00:00Z`. It must be no later than the chosen exercise cutoff. |

The original exercise CSV is available for reference. Its rows have no explicit position kinds or effective times and remain audit-only, including on database migration.

## Reconciliation

The validator quarantines all duplicates of a record identifier or logical position snapshot in the same file. It rejects conflicts with positions already confirmed at the selected cutoff. An existing position gets a new record ID and a later effective timestamp when the position changes. The service retains earlier snapshots for replay.

For each position kind, the workspace selects the most recent effective record per stock location or qualified supplier that was available at the chosen hour. It then sums those selected records. An import records the exercise availability hour at confirmation and the actual UTC database ingestion timestamp separately. The bytes digest identifies the uploaded file. A record digest identifies the normalized position.

Assisted mode uses confirmed quantities where available and retains visibly labeled manual assumptions for missing inputs. Manual mode records the values entered by the analyst as overrides when there are confirmed values. A reconciled total above the baseline model range requires an explicit manual value. Decision snapshots preserve the input mode, selected position identifiers, source batch digests, quantities, effective date, ingestion time, and replay availability.

Preview expires after 30 minutes and is bound to its case, site, and cutoff. Confirming the same reviewed upload again keeps one batch. If another confirmation creates a row conflict after preview, the competing batch rolls back atomically and the analyst must preview it again. Files are limited to 256 KiB and 2,000 data rows. Confirmed normalized rows and quarantine notes remain local. The digest identifies the original file bytes, which the user can retain separately.

## Case, evidence and temporal records

| Object | Identity and scope | Key fields |
|---|---|---|
| Case | `cases.id`, optionally derived from a trusted exercise template | Title, UTC origin, synthetic mode. A cloned case does not share the original’s review or inventory rows. |
| Facility, product, order | Case and stable object ID. Product and order keys include the facility. | Name, description, availability, synthetic classification, model eligibility. |
| Source | Case and source ID. Site-specific sources carry a site key. | Critical or context classification, independent observed state, last good reading, and bounded offline or public adapter provenance. |
| Observation | Case, stable record ID and source. A correction references an earlier record in the same source. | Source URL, local version, canonical content digest, effective date/time, publication date/time, ingestion timestamp, exercise availability and synthetic/observed/reported classification. |
| Business relationship | Case, site, relationship ID and evidence reference | Direction, dependency kind, effective interval, availability interval, confidence or verification, source and supersession. The selected view returns visible endpoints and distinct downstream order IDs. |
| Model record | Version ID and validated schema | Effective date, availability, source description, currency in minor USD units, demand and lot units, disruption scenarios and illustrative weights. |
| Scenario | Case, facility, scenario ID and ledger digest | Captured model record, inventory source binding, exact inputs and outputs, evidence classes, timestamps, immutable description and digests. |
| Review disposition | Case, facility, proposal and reviewer event ID | Outcome, reason, reviewer persona, actual recorded time and exercise cutoff. |
| Operational authorization | Case, facility and modeled product scope, plus an authorization event | Active proposal and approving review, prior action reference, exercise visibility. A scenario approved for comparison has no operational authority. |
| Recorded exercise outcome | Authorized proposal in the same case and facility | Synthetic observed duration, evaluator reason, as-of time and reproducible plan/no-order costs at that duration. |
| Public historical evaluation | Dated source record and named metric | Forecast vs reported outcome, scope, units, issuer, timing precision, label availability and source digest. |

Public science, company reports and claims from synthetic records may coexist in one view. Classification and timestamp provenance control what each conclusion supports. Geographic proximity has its own status and does not assign an outage assumption.

## V3 location briefings

`/api/locations` provides stable place IDs, coordinates, country-city membership and scopes. `/api/locations/briefing` adds dated sections and evidence records. Location records preserve the publisher's `scope`, the relationship to the selected place in `scope_relation`, period, units, content digest, and original source URL. `comparable_value` and `comparable_period` represent matched-denominator source periods. `change_pct` is a published change when present. Receipt and replay eligibility are distinct from the period measured.

`/api/locations/analyst` accepts one place and an explicit cutoff. It returns source-bounded claims, citations, and unavailable evidence notes. The global interpreter also records per-field origin, including explicit, derived, previous-turn and default values.
