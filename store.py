"""Case-scoped SQLite replay and append-only simulated decisions."""
from collections.abc import Mapping
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import sqlite3
from uuid import uuid4

from engine import simulate
from evidence import canonical_json, capture_records, digest, legacy_replay, verify_observations
from finance import DEFAULT_MODEL_VERSION, model_record, reproduce_plan
from store_seed import CASE_ID, DEFAULT_SITE, seed, seed_business_registry

MODEL_VERSION = DEFAULT_MODEL_VERSION
SCHEMA_VERSION = 3
FRESH_FOR_HOURS = 12
ACTORS = {"analyst": "Demo analyst", "reviewer": "Demo reviewer"}
UNITS = {
    "outage": "days", "stock": "lots", "capacity": "lots", "order": "lots",
    "cost": "incremental USD", "demand": "lots/day", "margin": "USD/lot",
    "premium": "USD/lot", "fixed": "USD per nonempty order",
}


class StoreError(ValueError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class Store:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        with self._transaction(write=True) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise RuntimeError("This ATLAS database requires a newer application.")
            if version == 0:
                self._migrate_v1(db)
            if version < 2:
                self._apply_schema(db, "store_v2.sql")
                db.execute("""CREATE TABLE case_creation (
                           case_id TEXT PRIMARY KEY REFERENCES cases(id), template_id TEXT NOT NULL REFERENCES cases(id),
                           request_id TEXT NOT NULL UNIQUE, recorded_at TEXT NOT NULL
                       )""")
                seed_business_registry(db)
                # V1 accepted scenarios did not have a separate authorization event.
                db.execute("PRAGMA user_version = 2")
            if version < 3:
                self._apply_schema(db, "store_v3.sql")
                db.execute("PRAGMA user_version = 3")
        from inventory import initialize
        initialize(self)

    def connect(self) -> sqlite3.Connection:
        """Open an independent connection. Callers own its lifetime."""
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    @staticmethod
    def _migrate_v1(db: sqlite3.Connection) -> None:
        Store._apply_schema(db, "store_schema.sql")
        seed(db)
        db.execute("PRAGMA user_version = 1")

    @staticmethod
    def _apply_schema(db: sqlite3.Connection, filename: str) -> None:
        # executescript() can commit the transaction before executing a script.
        # Applying complete statements keeps schema and seed in one transaction.
        schema = Path(__file__).with_name(filename).read_text(encoding="utf-8")
        statement = ""
        for line in schema.splitlines(keepends=True):
            statement += line
            if sqlite3.complete_statement(statement):
                db.execute(statement)
                statement = ""
        if re.sub(r"/\*.*?\*/|--[^\r\n]*", "", statement, flags=re.S).strip():
            raise RuntimeError(f"Incomplete SQLite migration statement in {filename}.")

    @contextmanager
    def _transaction(self, *, write: bool = False):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db

    def view(self, case_id: str, hours: int, site: str | None = None, *,
             model_inputs=None, mode="manual") -> dict:
        self._validate_hours(hours)
        with self._transaction() as db:
            state = self._context(db, case_id, hours, site)
            state["decisions"] = self._decisions(
                db, state,
            )
            selected = state["site"]["id"]
            scope = state["decision_scope"]
            state["operational_decision"] = self._authorization(
                db, case_id, selected, hours, scope_id=scope["id"] if scope else None)
            state["outcomes"] = self._outcomes(db, state)
            if model_inputs is not None:
                from inventory import confirmed, reconcile
                state["inventory"] = confirmed(self, case_id, selected, hours, db=db)
                if scope:
                    state["inventory_binding"] = reconcile(
                        self, case_id, selected, hours, scope["product_id"], model_inputs, mode, db=db, state=state,
                    )
        return state

    def replay(self, case_id, hours, site=None):
        return legacy_replay(hours, state=self.view(case_id, hours, site))

    def cases(self):
        with self._transaction() as db:
            return [dict(row) for row in db.execute("SELECT * FROM cases ORDER BY id")]

    def create_case(self, case_id, title, role, request_id):
        """Open a separate exercise from the audited incident template."""
        title = self._validate_action(0, role, "analyst", request_id, title)
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,47}", case_id) or len(title) > 90:
            raise StoreError(400, "Use a case ID of 3 to 48 letters, numbers or hyphens and a short title.")
        with self._transaction(write=True) as db:
            prior = db.execute(
                "SELECT c.id, c.title FROM case_creation a JOIN cases c ON c.id=a.case_id WHERE a.request_id=?",
                (request_id,),
            ).fetchone()
            if prior is not None and prior["id"] == case_id and prior["title"] == title:
                return case_id
            if prior is not None or db.execute("SELECT 1 FROM cases WHERE id=?", (case_id,)).fetchone():
                raise StoreError(409, "This case ID or request has already been used.")
            db.execute("INSERT INTO cases SELECT ?, ?, origin_utc, synthetic FROM cases WHERE id=?",
                       (case_id, title, CASE_ID))
            # All names are internal schema constants. No operational history is copied.
            for table in ("facilities", "products", "orders", "sources", "observations", "source_checks", "relationships"):
                fields = ", ".join(row["name"] for row in db.execute(f"PRAGMA table_info({table})")
                                   if row["name"] != "case_id")
                order = " ORDER BY available_hour, rowid" if table == "observations" else ""
                db.execute(f"INSERT INTO {table} (case_id, {fields}) "
                           f"SELECT ?, {fields} FROM {table} WHERE case_id=?{order}", (case_id, CASE_ID))
            db.execute("INSERT INTO case_creation VALUES (?,?,?,?)",
                       (case_id, CASE_ID, request_id, datetime.now(timezone.utc).isoformat()))
        return case_id

    @staticmethod
    def _validate_hours(hours: int) -> None:
        if type(hours) is not int or not 0 <= hours <= 8760:
            raise StoreError(400, "Evidence hour must be an integer from 0 through 8760.")

    def _context(self, db: sqlite3.Connection, case_id: str, hours: int, site: str | None) -> dict:
        case = db.execute(
            """SELECT c.*, t.template_id FROM cases c LEFT JOIN case_creation t ON t.case_id=c.id
               WHERE c.id=?""", (case_id,),
        ).fetchone()
        if case is None:
            raise StoreError(404, "Case not found.")
        sites = [
            self._booleans(dict(row), "synthetic", "model_enabled")
            for row in db.execute(
                """SELECT id, name, description, synthetic, model_enabled, available_hour
                   FROM facilities WHERE case_id = ? AND available_hour <= ? ORDER BY id""",
                (case_id, hours),
            )
        ]
        site_id = site if site is not None else (sites[0]["id"] if sites else None)
        selected = next((row for row in sites if row["id"] == site_id), None)
        if selected is None:
            raise StoreError(404, "Site not available at this cutoff.")

        observations = [
            self._booleans(dict(row), "synthetic")
            for row in db.execute(
                """SELECT o.id, o.source_id, s.name AS source_name, o.title, o.detail, o.url,
                          o.kind, o.synthetic, o.version, o.content_digest, o.effective_at,
                          o.effective_date, o.published_at, o.publication_date, o.ingested_at,
                          o.available_at, o.available_hour, o.supersedes
                   FROM observations AS o
                   JOIN sources AS s ON s.case_id = o.case_id AND s.id = o.source_id
                   WHERE o.case_id = ? AND o.available_hour <= ? AND s.available_hour <= ?
                        AND (s.facility_id IS NULL OR s.facility_id = ?)
                   ORDER BY o.available_hour, o.id""",
                (case_id, hours, hours, site_id),
            )
        ]
        try:
            verify_observations(observations)
        except (TypeError, ValueError) as exc:
            raise StoreError(500, "Evidence integrity verification failed. Inspect the case database.") from exc
        superseded = {row["supersedes"] for row in observations}
        for observation in observations:
            observation["active"] = observation["id"] not in superseded
            observation["digest_scope"] = "Canonical ATLAS fixture record, SHA-256"

        sources = self._sources(db, case_id, site_id, hours, observations)
        products = self._entities(db, "products", case_id, site_id, hours)
        orders = self._entities(db, "orders", case_id, site_id, hours)
        origin = datetime.fromisoformat(case["origin_utc"].replace("Z", "+00:00"))
        cutoff = origin + timedelta(hours=hours)
        relationships = self._relationships(
            db, case_id, selected, hours, cutoff, products, orders, observations,
        )
        return {
            "schema_version": SCHEMA_VERSION,
            "case": self._booleans(dict(case), "synthetic"),
            "hours": hours,
            "as_of": cutoff.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
            "site": selected, "sites": sites,
            "observations": observations, "sources": sources,
            "products": products, "orders": orders, "relationships": relationships,
            "approval": self._approval(selected, sources),
            "decision_scope": {
                "id": "expedite-" + products[0]["id"],
                "product_id": products[0]["id"], "facility_id": site_id,
            } if selected["model_enabled"] and products else None,
        }

    @staticmethod
    def _booleans(row: dict, *fields: str) -> dict:
        for field in fields:
            row[field] = bool(row[field])
        return row

    def _sources(self, db, case_id, site_id, hours, observations) -> list[dict]:
        latest_by_source = {
            record["source_id"]: record for record in observations if record["active"]
        }
        sources = []
        for row in db.execute(
            """SELECT s.id, s.name, s.critical, s.synthetic, c.receipt_state,
                      c.detail, c.available_hour AS checked_hour
               FROM sources AS s
               LEFT JOIN source_checks AS c ON c.case_id = s.case_id AND c.source_id = s.id
                    AND c.available_hour = (
                        SELECT max(h.available_hour) FROM source_checks AS h
                        WHERE h.case_id = s.case_id AND h.source_id = s.id
                            AND h.available_hour <= ?
                    )
               WHERE s.case_id = ? AND s.available_hour <= ?
                    AND (s.facility_id IS NULL OR s.facility_id = ?)
               ORDER BY s.critical DESC, s.id""",
            (hours, case_id, hours, site_id),
        ):
            source = self._booleans(dict(row), "critical", "synthetic")
            record = latest_by_source.get(source["id"])
            last_good_hour = record["available_hour"] if record else None
            receipt = source["receipt_state"]
            if receipt == "reference":
                status = "reference"
            elif last_good_hour is None or receipt is None:
                status = "missing"
            elif receipt == "offline" and hours - last_good_hour <= FRESH_FOR_HOURS:
                status = "offline"
            elif hours - last_good_hour > FRESH_FOR_HOURS:
                status = "stale"
            else:
                status = "fresh"
            source.update(
                state=status, last_good_hour=last_good_hour,
                observation_id=record["id"] if record else None,
            )
            sources.append(source)
        return sources

    @staticmethod
    def _approval(site: dict, sources: list[dict]) -> dict:
        critical = [source for source in sources if source["critical"]]
        evidence_ids = [source["observation_id"] for source in critical if source["observation_id"]]
        if not site["model_enabled"]:
            reason = "This site has dependency records only."
        elif not critical or any(source["state"] == "missing" for source in critical):
            reason = "A critical planning update is missing."
        elif any(source["state"] == "stale" for source in critical):
            reason = "A critical planning update is more than 12 hours old."
        elif any(source["state"] != "fresh" for source in critical):
            reason = "A critical planning source is unavailable."
        else:
            reason = None
        return {"allowed": reason is None, "reason": reason, "critical_evidence_ids": evidence_ids}

    def _entities(self, db, table, case_id, site_id, hours) -> list[dict]:
        return [
            self._booleans(dict(row), "synthetic")
            for row in db.execute(
                f"""SELECT id, name, description, synthetic FROM {table}
                    WHERE case_id = ? AND facility_id = ? AND available_hour <= ? ORDER BY id""",
                (case_id, site_id, hours),
            )
        ]

    def _relationships(self, db, case_id, site, hours, cutoff, products, orders, observations) -> list[dict]:
        names = {site["id"]: site["name"], **{row["id"]: row["name"] for row in products + orders}}
        visible_evidence = {record["id"] for record in observations}
        links = []
        for row in db.execute(
            """SELECT id, product_id, order_id, kind, evidence_id, synthetic, available_hour,
                      effective_at, effective_until, status
               FROM relationships WHERE case_id = ? AND facility_id = ? AND available_hour <= ?
                    AND (known_until_hour IS NULL OR known_until_hour > ?)
               ORDER BY kind DESC, id""",
            (case_id, site["id"], hours, hours),
        ):
            source_id = row["product_id"] if row["order_id"] else site["id"]
            target_id = row["order_id"] or row["product_id"]
            if source_id not in names or target_id not in names or row["evidence_id"] not in visible_evidence:
                continue
            try:
                effective = datetime.fromisoformat(row["effective_at"].replace("Z", "+00:00"))
                until = (datetime.fromisoformat(row["effective_until"].replace("Z", "+00:00"))
                         if row["effective_until"] else None)
                if effective > cutoff or (until is not None and cutoff >= until):
                    continue
            except (ValueError, TypeError) as exc:
                raise StoreError(500, "Stored relationship has an invalid effective interval.") from exc
            links.append({
                "id": row["id"], "source_id": source_id, "source_name": names[source_id],
                "target_id": target_id, "target_name": names[target_id], "kind": row["kind"],
                "evidence_id": row["evidence_id"], "synthetic": bool(row["synthetic"]),
                "available_hour": row["available_hour"], "status": row["status"],
                "effective_at": row["effective_at"], "effective_until": row["effective_until"],
            })
        return links

    @staticmethod
    def _validate_action(hours: int, role: str, expected: str, request_id: str, reason: str) -> str:
        Store._validate_hours(hours)
        if role != expected:
            raise StoreError(403, f"Use the demo {expected} persona for this action.")
        if not isinstance(request_id, str) or re.fullmatch(r"[A-Za-z0-9_-]{1,128}", request_id) is None:
            raise StoreError(400, "Invalid request ID.")
        if not isinstance(reason, str) or not reason.strip() or len(reason) > 500:
            raise StoreError(400, "Enter a reason from 1 through 500 characters.")
        return reason.strip()

    def propose(
        self, case_id: str, hours: int, site: str, inputs: Mapping[str, int], role: str,
        request_id: str, reason: str, supersedes: str | None = None, *,
        model_version=MODEL_VERSION, mode="manual",
    ) -> dict:
        reason = self._validate_action(hours, role, "analyst", request_id, reason)
        if not isinstance(site, str):
            raise StoreError(400, "Select a site before saving a proposal.")
        if not isinstance(inputs, Mapping) or set(inputs) != {"days", "stock", "capacity"}:
            raise StoreError(400, "Provide outage days, stock and backup capacity.")
        from inventory import reconcile

        identity = ["propose", case_id, hours, site, dict(inputs), reason, supersedes]
        if model_version != MODEL_VERSION or mode != "manual":
            identity.extend((model_version, mode))
        request_digest = digest(identity)
        with self._transaction(write=True) as db:
            state = self._context(db, case_id, hours, site)
            if not state["site"]["model_enabled"]:
                raise StoreError(409, "This site has dependency records only.")
            duplicate = self._duplicate(db, case_id, request_id, request_digest, hours)
            if duplicate:
                return duplicate
            if supersedes is not None:
                proposal = self._proposal(db, case_id, hours, supersedes)
                if proposal["facility_id"] != site:
                    raise StoreError(404, "Decision not available at this cutoff.")
                self._ensure_action_available(db, proposal, hours, allow_reviewed=True)
            if state["decision_scope"] is None:
                raise StoreError(409, "This facility has no modeled product.")
            binding = reconcile(self, case_id, site, hours, state["decision_scope"]["product_id"],
                                inputs, mode, db=db, state=state)
            try:
                assumptions = model_record(model_version, cutoff=state["as_of"])
                plan = reproduce_plan(binding["inputs"], assumptions)
            except (TypeError, ValueError) as exc:
                raise StoreError(400, str(exc)) from exc
            snapshot = self._snapshot(state, binding, plan, assumptions)
            scenario_id = uuid4().hex
            db.execute(
                "INSERT INTO scenarios VALUES (?, ?, ?, ?, ?, ?, ?)",
                (case_id, site, scenario_id, hours, model_version, digest(snapshot), canonical_json(snapshot)),
            )
            inserted = self._record(
                db, case_id, site, scenario_id, hours, "proposed", role, reason,
                request_id, request_digest, supersedes=supersedes,
            )
            return self._result(db, inserted)

    def review(
        self, case_id: str, hours: int, decision_id: str, role: str,
        request_id: str, outcome: str, reason: str, *, authorization="operational",
    ) -> dict:
        reason = self._validate_action(hours, role, "reviewer", request_id, reason)
        if outcome not in ("accepted", "rejected") or authorization not in ("operational", "scenario"):
            raise StoreError(400, "Choose accepted or rejected.")
        request_digest = digest(["review", case_id, hours, decision_id, outcome, reason, authorization])
        with self._transaction(write=True) as db:
            proposal = self._proposal(db, case_id, hours, decision_id)
            duplicate = self._duplicate(db, case_id, request_id, request_digest, hours)
            if duplicate:
                return duplicate
            self._ensure_action_available(db, proposal, hours, allow_reviewed=False)
            state = self._context(db, case_id, hours, proposal["facility_id"])
            snapshot, _ = self._verified_snapshot(proposal, state["observations"])
            blocked = self._acceptance_reason(state["approval"], snapshot)
            if outcome == "accepted" and blocked:
                raise StoreError(409, blocked)
            binding = snapshot.get("inventory_binding")
            if outcome == "accepted" and binding and binding["mode"] == "inventory":
                from inventory import reconcile
                latest = reconcile(self, case_id, proposal["facility_id"], hours, binding["product"],
                                   snapshot["inputs"], "inventory", db=db, state=state)
                if latest["fields"] != binding["fields"]:
                    raise StoreError(409, "Inventory positions changed. Save a new proposal with current inventory.")
            activate = outcome == "accepted" and authorization == "operational"
            current = self._check_authorization(db, state, proposal) if activate else None
            inserted = self._record(
                db, case_id, proposal["facility_id"], proposal["scenario_id"], hours, outcome,
                role, reason, request_id, request_digest, proposal_id=decision_id,
            )
            if activate:
                db.execute(
                    "INSERT INTO operational_authorizations VALUES (?,?,?,?,?,?,?)",
                    (inserted["seq"], case_id, proposal["facility_id"], state["decision_scope"]["id"],
                     decision_id, current["proposal_id"] if current else None, hours),
                )
            return self._result(db, inserted)

    @staticmethod
    def _authorization(db, case_id, site, hours, max_seq=9223372036854775807, *, scope_id=None):
        row = db.execute(
            """SELECT a.*, d.id AS review_id, d.actor, d.reason, d.recorded_at
               FROM operational_authorizations a JOIN decisions d ON d.seq=a.review_seq
               WHERE a.case_id=? AND a.facility_id=? AND a.available_hour<=? AND a.review_seq<=?
                     AND (? IS NULL OR a.scope_id=?)
               ORDER BY a.available_hour DESC, a.review_seq DESC LIMIT 1""",
            (case_id, site, hours, max_seq, scope_id, scope_id),
        ).fetchone()
        return dict(row) if row else None

    def _check_authorization(self, db, state, proposal):
        if state["decision_scope"] is None:
            raise StoreError(409, "This facility has no operational decision scope.")
        current = self._authorization(db, state["case"]["id"], state["site"]["id"], 8760,
                                      scope_id=state["decision_scope"]["id"])
        if not current:
            return None
        if current["available_hour"] <= state["hours"]:
            ancestor = proposal["supersedes"]
            while ancestor:
                if ancestor == current["proposal_id"]:
                    return current
                row = db.execute(
                    "SELECT supersedes FROM decisions WHERE case_id=? AND facility_id=? AND id=?",
                    (current["case_id"], current["facility_id"], ancestor),
                ).fetchone()
                ancestor = row["supersedes"] if row else None
        raise StoreError(409, "Operational authorization conflicts with this scope. "
                         "Approve the scenario only or propose a correction to the active decision.")

    def record_outcome(self, case_id, hours, site, proposal_id, role, request_id, days, reason):
        reason = self._validate_action(hours, role, "reviewer", request_id, reason)
        if type(days) is not int or not 0 <= days <= 90:
            raise StoreError(400, "Enter an observed exercise duration from 0 through 90 days.")
        if hours < days * 24:
            raise StoreError(409, "The reported exercise duration extends past the selected replay cutoff.")
        key = digest([case_id, hours, site, proposal_id, days, reason])
        with self._transaction(write=True) as db:
            duplicate = db.execute(
                "SELECT id, request_digest FROM recorded_outcomes WHERE case_id=? AND request_id=?",
                (case_id, request_id),
            ).fetchone()
            if duplicate is not None:
                if duplicate["request_digest"] != key:
                    raise StoreError(409, "This outcome request ID has already been used.")
                return duplicate["id"]
            active = self._authorization(db, case_id, site, hours)
            if not active or active["proposal_id"] != proposal_id:
                raise StoreError(409, "Record follow-up against the active simulated decision.")
            proposal = self._proposal(db, case_id, hours, proposal_id)
            state = self._context(db, case_id, hours, site)
            self._verified_snapshot(proposal, state["observations"])
            if db.execute("SELECT 1 FROM recorded_outcomes WHERE case_id=? AND proposal_id=?",
                          (case_id, proposal_id)).fetchone():
                raise StoreError(409, "A follow-up is already recorded for this decision.")
            identifier = uuid4().hex
            db.execute(
                """INSERT INTO recorded_outcomes (id, case_id, facility_id, proposal_id, available_hour,
                       recorded_at, resulting_days, reason, request_id, request_digest)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (identifier, case_id, site, proposal_id, hours,
                 datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"), days, reason, request_id, key),
            )
            return identifier

    @staticmethod
    def _outcomes(db, state):
        plans = {item["id"]: item["snapshot"]["plan"] for item in state["decisions"]}
        results = []
        for row in db.execute(
            """SELECT id, proposal_id, available_hour, recorded_at, resulting_days, reason
               FROM recorded_outcomes WHERE case_id=? AND facility_id=? AND available_hour<=?
               ORDER BY available_hour DESC, seq DESC""",
            (state["case"]["id"], state["site"]["id"], state["hours"]),
        ):
            plan = plans.get(row["proposal_id"])
            if plan is None:
                continue
            model = plan["assumptions"]
            shortage = max(0, row["resulting_days"] * model["demand"] - plan["stock"])
            q = plan["order"]
            baseline = shortage * model["margin"]
            plan_cost = (model["fixed"] if q else 0) + q * model["premium"] + (
                max(0, shortage - q) * model["margin"])
            results.append(dict(row) | {"synthetic": True, "shortage_lots": shortage,
                                       "evaluated_cost_usd": plan_cost, "no_order_cost_usd": baseline,
                                       "evaluated_saving_usd": baseline - plan_cost})
        return results

    @staticmethod
    def _acceptance_reason(eligibility: dict, snapshot: dict) -> str | None:
        if not eligibility["allowed"]:
            return eligibility["reason"]
        if not snapshot["approval"]["allowed"]:
            return "This proposal used stale or missing evidence. Save a new proposal at a fresh checkpoint."
        if snapshot["approval"]["critical_evidence_ids"] != eligibility["critical_evidence_ids"]:
            return "Critical evidence changed. Save a new proposal with the current evidence."
        return None

    @staticmethod
    def _snapshot(state: dict, binding: dict, plan: dict, assumptions: dict) -> dict:
        return {
            "format": "atlas.scenario.v2", "decision_scope": state["decision_scope"],
            "case_id": state["case"]["id"], "site_id": state["site"]["id"],
            "hours": state["hours"], "as_of": state["as_of"],
            "inputs": binding["inputs"], "plan": plan, "model_version": assumptions["version"],
            "model_record": assumptions, "inventory_binding": binding,
            "units": dict(UNITS), "approval": state["approval"],
            "evidence_ids": [record["id"] for record in state["observations"]],
            "evidence_digests": {
                record["id"]: record["content_digest"] for record in state["observations"]
            },
            "evidence_records": capture_records(
                state["observations"], state["approval"]["critical_evidence_ids"]),
            "supplier_operating_status": "unknown", "synthetic": True,
        }

    @staticmethod
    def _proposal(db: sqlite3.Connection, case_id: str, hours: int, decision_id: str) -> sqlite3.Row:
        row = db.execute(
            """SELECT d.*, s.snapshot, s.content_digest, s.model_version FROM decisions AS d
               JOIN scenarios AS s ON s.case_id = d.case_id AND s.facility_id = d.facility_id
                    AND s.id = d.scenario_id
               WHERE d.case_id = ? AND d.id = ? AND d.action = 'proposed'
                    AND d.available_hour <= ? AND s.available_hour <= ?""",
            (case_id, decision_id, hours, hours),
        ).fetchone()
        if not row:
            raise StoreError(404, "Decision not available at this cutoff.")
        return row

    @staticmethod
    def _verified_snapshot(row, observations):
        try:
            snapshot = json.loads(row["snapshot"])
            if snapshot.get("format", "atlas.scenario.v1") not in {"atlas.scenario.v1", "atlas.scenario.v2"}:
                raise ValueError("Unsupported scenario version")
            if (digest(snapshot) != row["content_digest"] or
                    snapshot["case_id"] != row["case_id"] or snapshot["site_id"] != row["facility_id"] or
                    snapshot["hours"] != row["available_hour"] or snapshot["model_version"] != row["model_version"]):
                raise ValueError("Scenario identity or digest differs")
            visible = {item["id"]: item for item in observations
                       if item["available_hour"] <= row["available_hour"]}
            ids = snapshot["evidence_ids"]
            if not isinstance(ids, list) or set(ids) != set(snapshot["evidence_digests"]):
                raise ValueError("Incomplete evidence references")
            linked = [visible[record_id] for record_id in ids]
            if any(row["content_digest"] != snapshot["evidence_digests"][row["id"]] for row in linked):
                raise ValueError("Evidence version differs")
            captured = capture_records(linked, snapshot["approval"]["critical_evidence_ids"])
            if snapshot.get("format") == "atlas.scenario.v2":
                if captured != snapshot["evidence_records"]:
                    raise ValueError("Evidence snapshot differs")
                record = snapshot["model_record"]
                if (record["version"] != snapshot["model_version"] or
                        reproduce_plan(snapshot["inputs"], record) != snapshot["plan"]):
                    raise ValueError("Recorded model does not reproduce the snapshot")
            elif snapshot["model_version"] != MODEL_VERSION or simulate(**snapshot["inputs"]) != snapshot["plan"]:
                raise ValueError("Legacy snapshot is not reproducible")
            return snapshot, captured
        except (AttributeError, KeyError, ValueError, TypeError) as exc:
            raise StoreError(500, "Decision integrity verification failed. Inspect the saved scenario.") from exc

    @staticmethod
    def _ensure_action_available(db, proposal, hours, *, allow_reviewed) -> None:
        # A historical view can add an independent scenario. A recorded chain only
        # advances, so a new action cannot invalidate a decision recorded later.
        conflict = db.execute(
            """SELECT 1 FROM decisions WHERE case_id = ? AND facility_id = ?
                 AND (supersedes = ? OR (proposal_id = ? AND (? = 0 OR available_hour > ?)))
               LIMIT 1""",
            (proposal["case_id"], proposal["facility_id"], proposal["id"], proposal["id"],
             allow_reviewed, hours),
        ).fetchone()
        if conflict:
            raise StoreError(409, "This decision cannot be changed at this checkpoint.")

    def _duplicate(self, db, case_id, request_id, request_digest, hours) -> dict | None:
        row = db.execute(
            "SELECT * FROM decisions WHERE case_id = ? AND request_id = ? AND available_hour <= ?",
            (case_id, request_id, hours),
        ).fetchone()
        if row is not None:
            if row["request_digest"] != request_digest:
                raise StoreError(409, "This request ID has already been used.")
            return self._result(db, row)
        return None

    @staticmethod
    def _record(
        db, case_id, site_id, scenario_id, hours, action, role, reason, request_id,
        request_digest, *, proposal_id=None, supersedes=None,
    ) -> sqlite3.Row:
        recorded = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        try:
            cursor = db.execute(
                """INSERT INTO decisions (
                       id, case_id, facility_id, scenario_id, available_hour,
                       recorded_at, action, actor, role, reason, proposal_id, supersedes,
                       request_id, request_digest
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (uuid4().hex, case_id, site_id, scenario_id, hours, recorded, action,
                 ACTORS[role], role, reason, proposal_id, supersedes, request_id, request_digest),
            )
        except sqlite3.IntegrityError as exc:
            if "decisions.case_id, decisions.request_id" in str(exc):
                raise StoreError(409, "This request ID has already been used.") from exc
            raise
        return db.execute(
            "SELECT * FROM decisions WHERE seq = ? AND case_id = ? AND available_hour = ?",
            (cursor.lastrowid, case_id, hours),
        ).fetchone()

    def _result(self, db: sqlite3.Connection, event: sqlite3.Row) -> dict:
        proposal_id = event["proposal_id"] or event["id"]
        state = self._context(db, event["case_id"], event["available_hour"], event["facility_id"])
        decisions = self._decisions(db, state, event["seq"])
        return next(decision for decision in decisions if decision["id"] == proposal_id)

    @staticmethod
    def _decisions(db, state, max_seq=9223372036854775807) -> list[dict]:
        case_id, site_id, hours = state["case"]["id"], state["site"]["id"], state["hours"]
        eligibility = state["approval"]
        scope = state["decision_scope"]
        current = Store._authorization(db, case_id, site_id, hours, max_seq,
                                       scope_id=scope["id"] if scope else None)
        active_id = current["proposal_id"] if current else None
        authorized = {item["proposal_id"]: item["review_seq"] for item in db.execute(
            """SELECT proposal_id, review_seq FROM operational_authorizations
               WHERE case_id=? AND facility_id=? AND available_hour<=? AND review_seq<=?""",
            (case_id, site_id, hours, max_seq),
        )}
        entries = list(db.execute(
            """SELECT d.*, s.snapshot, s.content_digest, s.model_version FROM decisions AS d
               JOIN scenarios AS s ON s.case_id = d.case_id AND s.facility_id = d.facility_id
                    AND s.id = d.scenario_id
               WHERE d.case_id = ? AND d.facility_id = ? AND d.available_hour <= ?
                    AND s.available_hour <= ? AND d.seq <= ?
               ORDER BY d.available_hour DESC, d.seq DESC""",
            (case_id, site_id, hours, hours, max_seq),
        ))
        reviews = {row["proposal_id"]: row for row in entries if row["proposal_id"]}
        corrections = {row["supersedes"]: row["id"] for row in entries if row["supersedes"]}
        parents = {row["id"]: row["supersedes"] for row in entries if row["action"] == "proposed"}
        accepted = {proposal_id for proposal_id, row in reviews.items() if row["action"] == "accepted"}
        accepted_replacements = {}
        summaries = []
        for row in entries:
            if row["action"] != "proposed":
                continue
            proposal_id = row["id"]
            review_event = reviews.get(proposal_id)
            review = None
            if review_event:
                review = {
                    "id": review_event["id"], "status": review_event["action"],
                    "role": review_event["role"], "actor": review_event["actor"],
                    "reason": review_event["reason"], "hour": review_event["available_hour"],
                    "recorded_at": review_event["recorded_at"],
                }
            correction_id = corrections.get(proposal_id)
            # Entries arrive newest first. Follow an accepted correction back
            # through intervening pending or rejected versions in the chain.
            if correction_id in accepted:
                accepted_replacements[proposal_id] = correction_id
            elif correction_id in accepted_replacements:
                accepted_replacements[proposal_id] = accepted_replacements[correction_id]
            superseded_by = accepted_replacements.get(proposal_id) if proposal_id in accepted else correction_id
            if proposal_id == active_id:
                superseded_by = None
            status = "superseded" if superseded_by else (review["status"] if review else "proposed")
            snapshot, attached = Store._verified_snapshot(row, state["observations"])
            acceptance_reason = Store._acceptance_reason(eligibility, snapshot) if status == "proposed" else None
            ancestor = row["supersedes"]
            while ancestor and ancestor != active_id:
                ancestor = parents.get(ancestor)
            operational_conflict = bool(active_id and ancestor != active_id and status == "proposed")
            summaries.append({
                "id": proposal_id, "scenario_id": row["scenario_id"], "status": status,
                "role": row["role"], "actor": row["actor"], "reason": row["reason"],
                "hour": row["available_hour"], "recorded_at": row["recorded_at"],
                "supersedes": row["supersedes"], "superseded_by": superseded_by,
                "correction_id": correction_id, "correctable": correction_id is None,
                "review": review, "actionable": status == "proposed",
                "authorization": "operational" if proposal_id in authorized else "scenario" if review and review["status"] == "accepted" else None,
                "operational_status": "active" if proposal_id == active_id else "replaced" if proposal_id in authorized else None,
                "attached_evidence": attached,
                "can_accept": status == "proposed" and acceptance_reason is None,
                "can_authorize": status == "proposed" and acceptance_reason is None and not operational_conflict,
                "operational_conflict": operational_conflict,
                "acceptance_reason": acceptance_reason,
                "snapshot": snapshot, "snapshot_digest": row["content_digest"],
            })
        return summaries
