"""Fixed-origin public data adapters. Keep provider credentials on the server."""
import json,os,re,time,threading,math
from urllib.parse import urlencode,urlsplit
from source_cache import _https
cache={}
lock=threading.Lock()

def get(url):
    with lock:
        now=time.monotonic()
        if url in cache and cache[url][0]>now:return cache[url][1]
        res=_https(url,{"Accept":"application/json","User-Agent":"ATLAS-Local/5.0"},8)
        if res.status!=200:raise ValueError()
        obj=json.loads(res.body)
        if len(cache)>=150:cache.pop(next(iter(cache)))
        cache[url]=(now+(3600 if "adsbdb.com" in url else 90),obj)
        return obj

def clean(v):
    return v.strip()[:110] if isinstance(v,str) else ""

def aircraft(fields):
    code=fields.get("hex","").upper()
    call=fields.get("call","").upper()
    if not re.fullmatch("[A-F0-9]{6}",code):return {"error":"Aircraft identifier unavailable."}
    if not re.fullmatch("[A-Z0-9]{2,8}",call) or call==code:call=""
    root="https://api.adsbdb.com/v0/"
    try:
        data=get(root+"aircraft/"+code+("?callsign="+call if call else ""))["response"]
        if not isinstance(data,dict):data={}
    except Exception:data={}
    plane=data.get("aircraft") or {}
    route=data.get("flightroute") or {}
    if call and not route:
        try:route=get(root+"callsign/"+call)["response"]["flightroute"]
        except Exception:route={}
    result={}
    if clean(plane.get("mode_s")).upper()==code:
        result["model"]=" ".join(filter(None,[clean(plane.get(k)) for k in ("manufacturer","type")]))
    if call and call in [clean(route.get(k)).upper() for k in ("callsign","callsign_icao","callsign_iata")]:
        for k in ("origin","destination"):
            obj=route.get(k) or {}
            result[k]=" · ".join(filter(None,[clean(obj.get("iata_code") or obj.get("icao_code")),clean(obj.get("name"))]))
        result["airline"]=clean((route.get("airline") or {}).get("name"))
    return result if any(result.values()) else {"error":"No route or model match, or ADSBdb unavailable."}

def cameras(fields):
    az=fields.get("area")=="az"
    if az:
        key=os.getenv("AZ511_KEY","")
        if not key:return {"error":"Arizona requires AZ511_KEY on the local server. Singapore does not require this key."}
        rows=get("https://az511.com/api/v2/get/cameras?"+urlencode(dict(key=key,format="json")))
    else:
        rows=get("https://api.data.gov.sg/v1/transport/traffic-images")["items"][0]["cameras"]
    out=[]
    for r in rows:
        try:
            loc=r if az else r["location"]
            x=float(loc["Longitude" if az else "longitude"])
            y=float(loc["Latitude" if az else "latitude"])
            if not (-180<=x<=180 and -90<=y<=90):continue
            views=(r.get("Views") or [r]) if az else [r]
            for v in views:
                url=v.get("Url") or v.get("ImageUrl") or v.get("image") or ""
                u=urlsplit(url)
                hosts=("az511.gov","www.az511.gov","az511.com","www.az511.com") if az else ("images.data.gov.sg","images.data.gov.sg.s3.amazonaws.com")
                if u.scheme!="https" or u.netloc not in hosts or (az and key in url):continue
                label=(clean(r.get("Name")) or clean(r.get("RoadwayName")) or "Arizona")+" "+clean(v.get("Description")) if az else "LTA "+str(r.get("camera_id",""))
                out.append(dict(name=label,x=x,y=y,url=url,stamp=clean(r.get("timestamp"))))
        except (KeyError,ValueError,TypeError,AttributeError):continue
    return {"rows":out} if out else {"error":"No compatible public images returned."}

def request(path,fields):
    try:return aircraft(fields) if path=="/api/aircraft" else cameras(fields)
    except Exception:return {"error":"Public provider unavailable. Try again later."}
