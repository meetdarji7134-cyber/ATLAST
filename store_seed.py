"""Bundled evidence summaries and fictional business records for offline replay."""
from datetime import timedelta, timezone
from sqlite3 import Connection

from evidence import ORIGIN, RECORDS, digest

CASE_ID = "taiwan-2024"
DEFAULT_SITE = "fab-a"
ORIGIN_UTC = ORIGIN.astimezone(timezone.utc)


def replay_stamp(hour: int) -> str:
    return (ORIGIN_UTC + timedelta(hours=hour)).isoformat().replace("+00:00", "Z")


def seed(db: Connection) -> None:
    db.execute(
        "INSERT INTO cases VALUES (?, ?, ?, ?)",
        (CASE_ID, "Taiwan earthquake replay", replay_stamp(0), 1),
    )
    db.executemany(
        "INSERT INTO facilities VALUES (?, ?, ?, ?, 0, 1, ?)",
        [
            (CASE_ID, DEFAULT_SITE, "Fab A", "Fictional primary supplier in eastern Taiwan.", 1),
            (CASE_ID, "fab-b", "Fab B", "Fictional site in western Taiwan with independent products.", 0),
        ],
    )
    db.executemany(
        "INSERT INTO products VALUES (?, ?, ?, ?, ?, 0, 1)",
        [
            (CASE_ID, DEFAULT_SITE, "chip-x", "Chip X", "Modeled semiconductor inventory, measured in lots."),
            (CASE_ID, "fab-b", "chip-y", "Chip Y", "Separate semiconductor product, measured in lots."),
        ],
    )
    db.executemany(
        "INSERT INTO orders VALUES (?, ?, ?, ?, ?, 0, 1)",
        [
            (CASE_ID, DEFAULT_SITE, "order-17", "Order 17", "Fictional demand allocated to Chip X."),
            (CASE_ID, "fab-b", "order-42", "Order 42", "Fictional demand allocated to Chip Y."),
        ],
    )
    db.executemany(
        "INSERT INTO sources VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            (CASE_ID, "exercise", None, "Exercise control", 0, 0, 1),
            (CASE_ID, "usgs", None, "USGS", 24, 0, 0),
            (CASE_ID, "tsmc", None, "TSMC investor relations", 384, 0, 0),
            (CASE_ID, "operations-a", DEFAULT_SITE, "Fab A shift desk", 0, 1, 1),
            (CASE_ID, "registry-b", "fab-b", "Fab B supplier registry", 0, 0, 1),
            (CASE_ID, "operations-b", "fab-b", "Fab B shift desk", 0, 1, 1),
        ],
    )
    versions = [
        ("exercise-alert", "exercise", 0, replay_stamp(0), None, None),
        ("usgs-report", "usgs", 24, replay_stamp(0), None, "2024-04-03"),
        ("tsmc-call", "tsmc", 384, "2024-04-18T06:00:00Z", "2024-04-18", None),
    ]
    for record, (id_, source_id, hour, effective_at, effective_date, publication_date) in zip(
        RECORDS, versions
    ):
        add_observation(
            db, id_, source_id, record["title"], record["detail"], record["kind"], hour,
            effective_at=effective_at, effective_date=effective_date,
            publication_date=publication_date, url=record["url"],
        )

    add_observation(
        db, "fab-a-intake", "operations-a", "Fab A planning intake",
        "The fictional registry maps Fab A to Chip X and Order 17. The shift desk "
        "has opened a planning exercise. Supplier production status is unknown.",
        "synthetic", 0, effective_at=replay_stamp(0),
    )
    add_observation(
        db, "fab-a-shift-24", "operations-a", "Fab A shift desk check-in",
        "The fictional analyst confirms the planning inputs are ready for review. "
        "Supplier downtime and duration remain unknown.",
        "synthetic", 24, effective_at=replay_stamp(24), supersedes="fab-a-intake",
    )
    add_observation(
        db, "fab-a-shift-384", "operations-a", "Fab A shift desk restored",
        "The fictional analyst confirms the planning inputs again. Supplier downtime, "
        "shipments and recovery duration remain unknown.",
        "synthetic", 384, effective_at=replay_stamp(384), supersedes="fab-a-shift-24",
    )
    add_observation(
        db, "fab-b-registry", "registry-b", "Fab B supplier registry",
        "This fictional registry maps Fab B to Chip Y and Order 42. The shift desk "
        "has provided no operational update for this exercise.",
        "synthetic", 0, effective_at=replay_stamp(0),
    )
    db.executemany(
        "INSERT INTO source_checks VALUES (?, ?, ?, ?, ?)",
        [
            (CASE_ID, "exercise", 0, "reference", "Bundled exercise alert"),
            (CASE_ID, "usgs", 24, "reference", "Bundled public report summary"),
            (CASE_ID, "tsmc", 384, "reference", "Bundled public earnings call summary"),
            (CASE_ID, "operations-a", 0, "received", "Simulated planning intake"),
            (CASE_ID, "operations-a", 24, "received", "Simulated shift desk check-in"),
            (CASE_ID, "operations-a", 48, "offline", "Simulated 503. Last good update was at T+24h."),
            (CASE_ID, "operations-a", 384, "received", "Simulated shift desk restoration"),
            (CASE_ID, "registry-b", 0, "reference", "Bundled fictional dependency registry"),
            (CASE_ID, "operations-b", 0, "offline", "Simulated feed failure. No update received."),
        ],
    )
    db.executemany(
        "INSERT INTO relationships VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, 0, NULL, 'declared', 1)",
        [
            (CASE_ID, DEFAULT_SITE, "fab-a-chip-x", "chip-x", None, "manufactures", "fab-a-intake", replay_stamp(0)),
            (CASE_ID, DEFAULT_SITE, "chip-x-order-17", "chip-x", "order-17", "allocated to", "fab-a-intake", replay_stamp(0)),
            (CASE_ID, "fab-b", "fab-b-chip-y", "chip-y", None, "manufactures", "fab-b-registry", replay_stamp(0)),
            (CASE_ID, "fab-b", "chip-y-order-42", "chip-y", "order-42", "allocated to", "fab-b-registry", replay_stamp(0)),
        ],
    )


def add_observation(
    db: Connection, id_: str, source_id: str, title: str, detail: str, kind: str,
    hour: int, *, effective_at: str | None = None, effective_date: str | None = None,
    publication_date: str | None = None, url: str | None = None,
    supersedes: str | None = None,
) -> None:
    synthetic = kind == "synthetic"
    record = {
        "id": id_, "source_id": source_id, "title": title, "detail": detail, "url": url,
        "kind": kind, "synthetic": synthetic, "version": "fixture-v1",
        "effective_at": effective_at, "effective_date": effective_date,
        "published_at": None, "publication_date": publication_date,
        "ingested_at": replay_stamp(hour) if synthetic else None,
        "available_at": replay_stamp(hour), "available_hour": hour, "supersedes": supersedes,
    }
    db.execute(
        """INSERT INTO observations (
            case_id, id, source_id, title, detail, url, kind, synthetic, version,
            content_digest, effective_at, effective_date, published_at, publication_date,
            ingested_at, available_at, available_hour, supersedes
        ) VALUES (
            :case_id, :id, :source_id, :title, :detail, :url, :kind, :synthetic, :version,
            :content_digest, :effective_at, :effective_date, :published_at, :publication_date,
            :ingested_at, :available_at, :available_hour, :supersedes
        )""",
        {**record, "case_id": CASE_ID, "content_digest": digest(record)},
    )


def seed_business_registry(db: Connection) -> None:
    """Independent declared relationships for the synthetic enterprise."""
    db.execute("INSERT INTO sources VALUES (?,?,?,?,?,?,?)",
               (CASE_ID, "enterprise-intake", DEFAULT_SITE, "Synthetic enterprise registry", 0, 0, 1))
    add_observation(
        db, "enterprise-relationships", "enterprise-intake", "Exercise enterprise relationship registry",
        "Atlas Semiconductor depends on the fictional Fab A, operated by Formosa Foundry. Fab A "
        "manufactures Chip X, which requires Substrate X. Pacific Backup is an alternate source "
        "for the substrate and can use the exercise air cargo route to replenish the Chip X "
        "inventory position. Chip X and its inventory position cover Order 17 for Nova Electronics. "
        "The Fab A marker is an illustrative site in Taiwan.",
        "synthetic", 0, effective_at=replay_stamp(0),
    )
    db.execute("INSERT INTO source_checks VALUES (?,?,?,?,?)",
               (CASE_ID, "enterprise-intake", 0, "reference", "Bundled synthetic business registry"))
