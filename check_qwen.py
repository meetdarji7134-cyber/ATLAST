"""Optional on-device check. No external news requests or user data."""
import json
from datetime import datetime, timezone
from time import monotonic
from intelligence import run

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
    if result["status"] != "reviewed" or "Research" not in result["findings"]:
        raise SystemExit("No reviewed research returned. Check Ollama, model availability and output.")
    print("Inspect the answer manually. Cargo and passenger services have different status.")
