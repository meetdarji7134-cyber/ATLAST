"""Optional on-device check. No external news requests or user data."""
import json
from datetime import datetime, timezone
from time import monotonic
from intelligence import run

def check_review(result):
    if result["status"] != "reviewed":
        raise SystemExit(f"Analysis status: {result['status']}. No reviewed result. Check the output above.")
    if "Research" not in result["findings"]:
        kept = ", ".join(result["findings"]) or "none"
        raise SystemExit(f"Model responded. Research did not pass review. Retained roles: {kept}.")


if __name__ == "__main__":
    start = monotonic()
    titles = ["Fictional North Bay port operator announces a two-day cargo pause",
              "Fictional North Bay council says passenger ferries continue during cargo pause"]
    rows = [dict(url=f"https://example.org/{n}", title=title, source=f"Fixture {n}",
                 seen_at=datetime.now(timezone.utc).isoformat()) for n, title in enumerate(titles)]
    result = run("What is affected at North Bay and what remains uncertain?",
                 [r["url"] for r in rows], rows)
    print(json.dumps(result, indent=2))
    print(f"Elapsed {monotonic()-start:.1f}s")
    check_review(result)
    print("Inspect the answer manually. Cargo and passenger services have different status.")
