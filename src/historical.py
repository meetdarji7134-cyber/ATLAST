"""Cutoff-filtered outcome review for dated public disclosures."""

from dataclasses import dataclass
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit
import argparse
import json


FIXTURE = Path(__file__).resolve().parents[1].joinpath("fixtures") / "historical_recovery.json"
FORMAT = "atlas.historical.corpus.v1"
DELAY_THRESHOLD_DAYS = 7
FIXED_BASELINE_DAYS = 14
DOCUMENT_HOSTS = {"www.renesas.com", "www.sec.gov", "www.usgs.gov", "earthquake.usgs.gov", "investor.tsmc.com"}


@dataclass(frozen=True)
class Checkpoint:
    key: str
    label: str
    as_of: str
    case_id: str | None


CHECKPOINTS = (
    Checkpoint("naka-initial", "Naka · March 12", "2011-03-12T00:00:00Z", "naka-2011"),
    Checkpoint("naka-march", "Naka · March 30", "2011-03-30T00:00:00Z", "naka-2011"),
    Checkpoint("naka-april", "Naka · April 23", "2011-04-23T00:00:00Z", "naka-2011"),
    Checkpoint("naka-may", "Naka · May 12", "2011-05-12T00:00:00Z", "naka-2011"),
    Checkpoint("naka-june", "Naka · June 11", "2011-06-11T00:00:00Z", "naka-2011"),
    Checkpoint("naka-august", "Naka · August 3", "2011-08-03T00:00:00Z", "naka-2011"),
    Checkpoint("hualien-initial", "Hualien · April 4", "2024-04-04T00:00:00Z", "hualien-2024"),
    Checkpoint("hualien-april", "Hualien · April 19", "2024-04-19T00:00:00Z", "hualien-2024"),
    Checkpoint("hualien-august", "Hualien · August 15", "2024-08-15T00:00:00Z", "hualien-2024"),
    Checkpoint("archive", "Complete dated record", "2024-08-15T00:00:00Z", None),
)


def _time(value):
    if not isinstance(value, str) or not value.endswith("Z") or "T" not in value:
        raise ValueError("Historical availability needs a UTC timestamp.")
    return datetime.fromisoformat(value.removesuffix("Z") + "+00:00")


def _local_date(value):
    if not isinstance(value, str) or len(value) != 10:
        raise ValueError("Historical milestones use an ISO local calendar date.")
    return date.fromisoformat(value)


def record_digest(record):
    payload = {key: value for key, value in record.items() if key != "content_digest"}
    return sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                             allow_nan=False).encode("utf-8")).hexdigest()


def _record_valid(record, targets, case_id):
    if record["content_digest"] != record_digest(record):
        raise ValueError(f"Historical snapshot digest does not match for {record['id']}.")
    if record["case_id"] != case_id:
        raise ValueError("A historical snapshot is outside its recorded case scope.")
    location = urlsplit(record["source_url"])
    if location.scheme != "https" or location.netloc not in DOCUMENT_HOSTS:
        raise ValueError("A historical record has an unsupported source URL.")
    if record["synthetic"] is not False or record["kind"] not in ("observed", "company_reported"):
        raise ValueError("Public historical snapshots require observed or company-reported provenance.")
    document_date = _local_date(record["document_date"]) if record["document_date"] else None
    published_at = _time(record["published_at"]) if record["published_at"] else None
    if record["effective_on"]:
        _local_date(record["effective_on"])
    if record["ingested_at"]:
        _time(record["ingested_at"])
    if record["replay_available_at"]:
        available = _time(record["replay_available_at"])
        if (published_at is None and document_date is None) or (
                published_at is not None and available < published_at):
            raise ValueError("Replay availability precedes a known public release.")
        if published_at is None and available.date() <= document_date:
            raise ValueError("A date-only document needs a conservative next-day gate.")
    claim_keys = set()
    for claim in record["claims"]:
        target = targets.get(claim["target"])
        key = claim["target"], claim["category"]
        if (not target or claim["category"] not in ("forecast", "outcome") or key in claim_keys
                or not claim["description"]):
            raise ValueError("Invalid claim in public historical corpus.")
        claim_keys.add(key)
        low, high = claim["lower"], claim["upper"]
        if target["unit"] == "local_calendar_date":
            if _local_date(low) > _local_date(high):
                raise ValueError("Historical date ranges must be in chronological order.")
            if claim["category"] == "outcome" and record["replay_available_at"] and (
                    _local_date(high) > _time(record["replay_available_at"]).date()):
                raise ValueError("A company-reported outcome cannot be visible before it happened.")
        elif type(low) is not int or type(high) is not int or not 0 <= low <= high:
            raise ValueError("Historical financial amounts require ordered nonnegative integer units.")


def read_corpus(path=FIXTURE):
    """Validate the shipped summaries before exposing any case records."""
    try:
        corpus = json.loads(Path(path).read_text(encoding="utf-8"))
        if corpus["format"] != FORMAT:
            raise ValueError("Unsupported historical corpus format.")
        ids = set()
        for case in corpus["cases"]:
            _local_date(case["incident_local_date"])
            targets = {target["id"]: target for target in case["targets"]}
            if len(targets) != len(case["targets"]) or any(
                    target["unit"] not in ("local_calendar_date", "JPY", "TWD")
                    for target in targets.values()):
                raise ValueError("Historical outcomes require distinct targets and supported units.")
            for record in case["records"]:
                if record["id"] in ids:
                    raise ValueError("Duplicate historical record ID.")
                ids.add(record["id"])
                _record_valid(record, targets, case["id"])
    except (KeyError, TypeError) as error:
        raise ValueError("Malformed historical corpus.") from error
    return corpus


def _claim_source(record, claim):
    return dict(**claim, source_id=record["id"], source_url=record["source_url"],
                available_at=record["replay_available_at"], content_digest=record["content_digest"])


def _elapsed(target, assumption, incident):
    if not assumption or target["unit"] != "local_calendar_date":
        return None
    return [(_local_date(assumption[key]) - incident).days for key in ("lower", "upper")]


def _beyond_threshold(interval):
    if interval is None:
        return None
    lower, upper = interval
    if lower > DELAY_THRESHOLD_DAYS:
        return True
    if upper <= DELAY_THRESHOLD_DAYS:
        return False
    return None


def _point_forecast_errors(forecasts, outcome_elapsed, incident, target):
    results = []
    if outcome_elapsed and outcome_elapsed[0] == outcome_elapsed[1]:
        for forecast in forecasts:
            estimate = _elapsed(target, forecast, incident)
            if estimate[0] == estimate[1]:
                error = estimate[0] - outcome_elapsed[0]
                results.append(dict(source_id=forecast["source_id"], error_days=error,
                                    absolute_error_days=abs(error)))
    return results


def _compare(target, records, incident):
    claims = [_claim_source(record, claim) for record in records for claim in record["claims"]
              if claim["target"] == target["id"]]
    forecasts = [claim for claim in claims if claim["category"] == "forecast"]
    outcome = next((claim for claim in reversed(claims) if claim["category"] == "outcome"), None)
    if outcome and target["unit"] == "local_calendar_date":
        forecasts_before_outcome = [claim for claim in forecasts
                                    if _time(claim["available_at"]).date() < _local_date(outcome["lower"])]
    elif outcome:
        forecasts_before_outcome = [claim for claim in forecasts
                                    if _time(claim["available_at"]) < _time(outcome["available_at"])]
    else:
        forecasts_before_outcome = forecasts
    forecast = forecasts_before_outcome[-1] if forecasts_before_outcome else None
    estimate = _elapsed(target, forecast, incident)
    actual = _elapsed(target, outcome, incident)
    metrics = {}
    if target["scored"] and target["unit"] == "local_calendar_date":
        metrics = dict(
            threshold_days=DELAY_THRESHOLD_DAYS, baseline_days=FIXED_BASELINE_DAYS,
            baseline_delayed=FIXED_BASELINE_DAYS > DELAY_THRESHOLD_DAYS,
            documented_forecast_delayed=_beyond_threshold(estimate), outcome_delayed=_beyond_threshold(actual),
            point_forecast_errors=_point_forecast_errors(forecasts_before_outcome, actual, incident, target),
        )
    elif target["scored"] and (forecast and outcome):
        metrics["same_rounded_disclosed_amount"] = (
            forecast["lower"] == forecast["upper"] == outcome["lower"] == outcome["upper"]
        )
    if outcome is None:
        status = "forecast_only" if forecasts else "unknown"
    else:
        status = "comparison_available" if forecast else "outcome_only"
    return dict(**target, forecast_history=forecasts, comparable_forecast=forecast,
                reported_outcome=outcome, status=status, metrics=metrics,
                predicted_days=estimate, reported_days=actual)


def _case_view(case, as_of):
    records = sorted(
        (record for record in case["records"] if record["replay_available_at"]
         and _time(record["replay_available_at"]) <= as_of),
        key=lambda record: (record["replay_available_at"], record["id"]),
    )
    incident = _local_date(case["incident_local_date"])
    return dict(id=case["id"], title=case["title"], incident=case["incident"],
                local_date=case["incident_local_date"], region=case["region"], limits=case["limits"],
                records=records, comparisons=[_compare(target, records, incident) for target in case["targets"]])


def _delay_counts(cases, predictor):
    counts = dict(true_positive=0, false_positive=0, true_negative=0, false_negative=0,
                  forecast_abstained=0, outcome_unknown=0, scored=0)
    for case in cases:
        for item in case["comparisons"]:
            if not item["scored"] or item["unit"] != "local_calendar_date":
                continue
            metrics = item["metrics"]
            observed = metrics["outcome_delayed"]
            predicted = metrics[predictor]
            if observed is None:
                counts["outcome_unknown"] += 1
            elif predicted is None:
                counts["forecast_abstained"] += 1
            else:
                if predicted:
                    label = "true_positive" if observed else "false_positive"
                else:
                    label = "false_negative" if observed else "true_negative"
                counts[label] += 1
                counts["scored"] += 1
    return counts


def evaluate(cutoff_key=None):
    """Build an independently selectable public record without later evidence."""
    if cutoff_key is None:
        cutoff_key = "archive"
    checkpoint = next((checkpoint for checkpoint in CHECKPOINTS if checkpoint.key == cutoff_key), None)
    if not checkpoint:
        raise ValueError("Unknown historical evaluation cutoff.")
    as_of = _time(checkpoint.as_of)
    corpus = read_corpus()
    cases = [_case_view(case, as_of) for case in corpus["cases"]
             if (checkpoint.case_id is None or checkpoint.case_id == case["id"])
             and _local_date(case["incident_local_date"]) <= as_of.date()]
    return dict(
        format="atlas.historical.evaluation.v1", cutoff_key=checkpoint.key, as_of=checkpoint.as_of,
        snapshot_policy=corpus["snapshot_policy"], synthetic=False, cases=cases,
        cutoff_options=[dict(key=item.key, label=item.label) for item in CHECKPOINTS],
        baseline=dict(name="Fixed 14-day recovery estimate", horizon_days=FIXED_BASELINE_DAYS,
                      positive_class=f"Operational milestone more than {DELAY_THRESHOLD_DAYS} local calendar days after the incident."),
        delay_metrics=dict(baseline=_delay_counts(cases, "baseline_delayed"),
                           dated_forecasts=_delay_counts(cases, "documented_forecast_delayed")),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cutoff", choices=[item.key for item in CHECKPOINTS], default="archive")
    args = parser.parse_args()
    print(json.dumps(evaluate(args.cutoff), ensure_ascii=False, indent=2, allow_nan=False))
