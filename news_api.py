"""An opt-in current report inbox, isolated from historical decisions."""
from datetime import datetime, timezone
from threading import Lock
from time import monotonic

import newsfeed


class NewsInbox:
    def __init__(self, directory):
        self.directory = directory
        self.lock = Lock()
        self.next_check = 0
        self.checked = None
        self.alternate = []
        self.failure = False
        self.country_lock=Lock()
        self.countries={}

    def include_country(self,code,sample):
        from brief35 import NAMES
        from hashlib import sha256
        def stamp(t):
            return datetime.fromtimestamp(t,timezone.utc).isoformat(timespec="seconds")
        items=[]
        for group in sample['groups']:
            for i in group["indices"]:
                r=sample["rows"][i]
                items.append(dict(id="rss-"+sha256(r["url"].encode()).hexdigest()[:24],
                    title=r["title"],source=r["source"],url=r["url"],country=NAMES[code],
                    topic=group["topic"],provider="Google News RSS",
                    seen_at=stamp(r["at"]),available_at=stamp(r.get("first_seen",sample["checked"]))))
        with self.country_lock:
            self.countries.pop(code,None)
            self.countries[code]=items
            if len(self.countries)>12:self.countries.pop(next(iter(self.countries)))

    def reports(self, refresh=False):
        busy = False
        if refresh:
            if not self.lock.acquire(blocking=False):
                busy = True
            else:
                try:
                    if monotonic() >= self.next_check:
                        try:
                            newsfeed.refresh(self.directory)
                            self.alternate=[]
                        except (ValueError, OSError):
                            from brief35 import world_rss
                            try:
                                self.alternate=world_rss()
                                self.checked=datetime.now(timezone.utc).isoformat(timespec="seconds")
                                self.failure=False
                            except Exception:
                                self.failure=True
                        else:
                            self.failure = False
                            self.checked = datetime.now(timezone.utc).isoformat(timespec="seconds")
                        self.next_check = monotonic() + 300
                finally:
                    self.lock.release()
        try:
            rows = self.alternate + newsfeed.read(self.directory, None)
        except (ValueError, OSError):
            rows = list(self.alternate)
            self.failure = True
        with self.country_lock:
            additional=[row for batch in self.countries.values() for row in batch]
        if additional:
            rows=list({row["url"]:row for row in rows+additional}.values())
        status = "busy" if busy else "unavailable" if self.failure else "cached" if rows else "empty"
        return dict(rows=rows, status=status, checked=self.checked)
