"""On-demand country reporting. Publisher links and dates are evidence of reporting only."""
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode,urlsplit
from xml.etree import ElementTree
import json,time,threading,re,unicodedata
from pathlib import Path
from source_cache import _https

NAMES={c['code']:c['name'] for c in json.loads((Path(__file__).resolve().parents[1]/'static/v3-earth.json').read_text())['layers']['110']}
lock=threading.Lock()
cache={}

# Topic tags are keyword matches on titles, never claims about events.
TOPICS = {
    "Weather & hazards": r"flood(?:s|ing)?|earthquake[s]?|storm[s]?|hurricane[s]?|wildfire[s]?|typhoon[s]?|drought|cyclone[s]?|landslide[s]?|tsunami|tornado|heatwave",
    "Energy & utilities": r"energy|blackouts?|outages?|power|grid|electricity|fuel|crude|oil|gas|water supply",
    "Transport": r"airports?|flights?|airlines?|ports?|cargo|shipping|rail|railway|transport|traffic|vessels?",
    "Trade & markets": r"trade|tariffs?|deal[s]?|markets?|stocks?|bank[s]?|inflation|exports?|imports?|economy|economic|currency|gdp|sanctions",
    "Public health": r"health|hospital[s]?|vaccines?|outbreak[s]?|cholera|disease[s]?|virus|pandemic",
    "Government": r"elections?|parliament|president|government|minister|congress|treaty|diplomacy",
}
COUNTRY_LOCKS = {code: threading.Lock() for code in NAMES}
WINDOW = 7*86400


def normalized(title):
    return " ".join(re.findall(r"\w+",unicodedata.normalize("NFKC",title).casefold()))


def parse_rss(body,now,limit=15):
    if len(body)>2200000 or b'<!ENTITY' in body.upper() or b'<!DOCTYPE' in body.upper():
        raise ValueError("Invalid feed")
    channel=ElementTree.fromstring(body).find('channel')
    if channel is None:
        raise ValueError("No RSS channel")
    rows=[]
    for item in channel.findall('item'):
        try:
            dt=parsedate_to_datetime(item.findtext('pubDate'))
            date=(dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp()
            title=(item.findtext('title') or '').strip()[:350]
            url=(item.findtext('link') or '').strip().split('#')[0]
            parsed=urlsplit(url)
            if (not title or not 0<=now-date<=WINDOW or parsed.scheme!='https'
                    or not parsed.hostname or parsed.username is not None or parsed.password is not None
                    or len(url)>4096 or any(c.isspace() or ord(c)<32 for c in url)):
                continue
            source=(item.findtext('source') or '').strip()[:160] or parsed.hostname
            title=title.removesuffix(' - '+source).strip()
            if normalized(title):
                rows.append(dict(title=title,url=url,source=source,at=date))
        except (TypeError,ValueError,AttributeError,OverflowError):
            continue
    # Retain the newest version, regardless of provider ordering. Preserve
    # different publishers carrying identical wording for source inspection.
    seen_urls=set()
    seen_titles=set()
    unique=[]
    for row in sorted(rows,key=lambda r:-r['at']):
        key=(normalized(row["source"]),normalized(row["title"]))
        if row["url"] in seen_urls or key in seen_titles:
            continue
        seen_urls.add(row["url"])
        seen_titles.add(key)
        unique.append(row)
    return unique[:limit]


def digest(rows, checked, now, status):
    recent=[r for r in rows if 0<=now-r["at"]<=WINDOW]
    groups={}
    for index,row in enumerate(recent):
        title=normalized(row["title"])
        if title not in groups:
            topic=next((k for k,v in TOPICS.items() if re.search(r"\b(?:"+v+r")\b",title)), "Other")
            groups[title]=dict(topic=topic,indices=[])
        groups[title]["indices"].append(index)
    # Independent keyword counts permit overlap. Do not infer causality.
    counts={}
    for title,g in groups.items():
        age=checked-recent[g["indices"][0]]["at"]
        if not 0<=age<172800:continue
        for topic,pattern in TOPICS.items():
            if re.search(r"\b(?:"+pattern+r")\b",title):
                pair=counts.setdefault(topic,[0,0])
                pair[int(age>=86400)]+=1
    spikes=[topic for topic,(a,b) in counts.items() if a>=3 and a>=2*b and a-b>=2]
    # Extractive ranking by text centrality with a recency weight.
    from collections import Counter
    import math
    terms=[set(t.split())-set("the for and with this that from over after are has was".split()) for t in groups]
    freq=Counter(w for words in terms for w in words if len(w)>3)
    def score(i):
        index=list(groups.values())[i]["indices"][0]
        age=max(0,checked-recent[index]["at"])
        return (1+sum(math.log1p(freq[w]) for w in terms[i])/math.sqrt(1+len(terms[i])))/(1+age/86400)
    leads=[]
    for i in sorted(range(len(terms)),key=score,reverse=True):
        if any(len(terms[i]&terms[j])>.55*max(1,len(terms[i]|terms[j])) for j in leads):continue
        leads.append(i)
        if len(leads)==3:break
    summary=dict(counts=counts,spikes=spikes,leads=[list(groups.values())[i]["indices"][0] for i in leads])
    return dict(summary=summary,checked=checked,status=status,rows=recent,groups=list(groups.values()))


def reports(code):
    if code not in NAMES:
        return dict(error='Unknown country')
    with COUNTRY_LOCKS[code]:
        now=time.time()
        with lock:
            saved=cache.get(code)
        if saved and 0<=now-saved['checked']<300:
            return digest(saved['rows'],saved['checked'],now,'cached')
        try:
            query=urlencode(dict(q='"'+NAMES[code]+'" when:7d',hl='en-US',gl='US',ceid='US:en'))
            response=_https('https://news.google.com/rss/search?'+query,{'User-Agent':'ATLAST-Local/5.1'},8)
            if response.status!=200:
                raise ValueError("Feed unavailable")
            checked=time.time()
            rows=parse_rss(response.body,checked,limit=60)
            previous={r["url"]:r for r in saved["rows"]} if saved else {}
            for r in rows:
                old=previous.get(r["url"])
                r["first_seen"]=old["first_seen"] if old and old.get("first_seen") and old["at"]==r["at"] else checked
            with lock:
                cache[code]=dict(checked=checked,rows=rows)
            return digest(rows,checked,checked,'updated')
        except (OSError,ValueError,ElementTree.ParseError,LookupError):
            if saved:
                return dict(digest(saved["rows"],saved["checked"],time.time(),"stale"),
                            error="Refresh failed. Showing the last available sample.")
            return dict(status="unavailable",error="Reporting unavailable. Please retry later.")


def world_rss():
    from hashlib import sha256
    res=_https("https://news.google.com/rss/search?q=world+news+when%3A7d&hl=en-US&gl=US&ceid=US:en",{"User-Agent":"ATLAST-Local/5.1"},8)
    if res.status!=200:raise ValueError
    now=datetime.now(timezone.utc)
    rows=parse_rss(res.body,now.timestamp())
    if not rows:raise ValueError
    return [dict(id="rss-"+sha256(r["url"].encode()).hexdigest()[:24],title=r["title"],source=r["source"],url=r["url"],
                 seen_at=datetime.fromtimestamp(r["at"],timezone.utc).isoformat(),available_at=now.isoformat(),
                 country="Global",topic="World",provider="Google News RSS") for r in rows]
