"""Bounded, opt-in public traffic samples. Never written into replay."""
import json, math, os, time
from threading import Lock
from urllib.parse import urlencode
from source_cache import _https

def valid(n,lo,hi):
    return type(n) in (float,int) and math.isfinite(n) and lo<=n<=hi

def area(x,y):
    if not valid(x,-180,180) or not valid(y,-90,90):
        raise ValueError
    return max(-180,x-2),max(-90,y-1.5),min(180,x+2),min(90,y+1.5)

def flights(box,limit=350):
    w,s,e,n=box
    params=urlencode(dict(lamin=s,lamax=n,lomin=w,lomax=e))
    response=_https("https://opensky-network.org/api/states/all?"+params,{"Accept":"application/json"},9)
    if response.status!=200:raise ValueError
    rows=[]
    for a in json.loads(response.body).get("states") or []:
        if not isinstance(a,list) or len(a)<11 or a[8] or not valid(a[3],time.time()-180,time.time()+10):continue
        if not valid(a[5],w,e) or not valid(a[6],s,n):continue
        rows.append(dict(id=str(a[0]),label=str(a[1] or "").strip() or str(a[0]),x=a[5],y=a[6],
          speed=round(a[9]*1.94384) if valid(a[9],0,1200) else None,
          altitude=round(a[7]*3.28084) if valid(a[7],-500,25000) else None,course=a[10] if valid(a[10],0,360) else None,at=a[3]))
    return rows[:limit]

def vessels(box,key):
    from websockets.sync.client import connect
    w,s,e,n=box
    records={};dest={}
    with connect("wss://stream.aisstream.io/v0/stream",open_timeout=6,close_timeout=1) as ws:
        ws.send(json.dumps(dict(APIKey=key,BoundingBoxes=[[[s,w],[n,e]]],FilterMessageTypes=["PositionReport","ShipStaticData"])))
        end=time.monotonic()+10
        while time.monotonic()<end and len(records)<300:
            try:msg=json.loads(ws.recv(timeout=max(.01,end-time.monotonic())))
            except TimeoutError:break
            if "error" in str(msg.keys()).lower():raise ValueError
            data=msg.get("Message",{}).get(msg.get("MessageType"),{})
            meta=msg.get("MetaData") or msg.get("Metadata") or {}
            ident=str(meta.get("MMSI") or data.get("UserID") or "")
            if not ident:continue
            if msg.get("MessageType")=="ShipStaticData":
                dest[ident]=str(data.get("Destination") or "").strip()
                continue
            x,y=data.get("Longitude"),data.get("Latitude")
            if not valid(x,w,e) or not valid(y,s,n):continue
            records[ident]=dict(id=ident,label=str(meta.get("ShipName") or "").strip() or ident,x=x,y=y,
                speed=data.get("Sog") if valid(data.get("Sog"),0,102.2) else None,
                course=data.get("Cog") if valid(data.get("Cog"),0,359.99) else None,at=int(time.time()))
    return [row|dict(destination=dest.get(i)) for i,row in records.items()]

class Traffic:
    def __init__(self):
        self.lock=Lock()
        self.next={}
    def sample(self,form):
        kind=form.get("kind")
        if kind not in ("air","sea","baltic","world","port"):return {"error":"Select a feed."}
        try:box=area(float(form["lon"]),float(form["lat"]))
        except (KeyError,ValueError):return {"error":"Invalid map center."}
        if kind=="port" and not os.getenv("DATALASTIC_API_KEY"):return {"error":"Datalastic requires a server API key. No credits used."}
        key=os.getenv("AISSTREAM_API_KEY")
        if kind=="sea" and not key:return {"error":"Set AISSTREAM_API_KEY in your terminal and restart ATLAS. See README."}
        with self.lock:
            if self.next.get(kind,0)>time.monotonic():return {"error":"Wait 30 seconds between samples."}
            self.next[kind]=time.monotonic()+30
        try:
            if kind=="world":rows=flights((-180,-90,180,90),25000)
            elif kind=="port":rows=port_scan(float(form["lon"]),float(form["lat"]),os.environ["DATALASTIC_API_KEY"])
            elif kind=="baltic":rows=baltic()
            else:rows=flights(box) if kind=="air" else vessels(box,key)
            return dict(rows=rows,box=box,at=int(time.time()))
        except ImportError:return {"error":"Install the optional websockets package. See README."}
        except Exception:return {"error":"Provider unavailable or rate limited. Check access and retry later."}

def baltic():
    """Fintraffic Digitraffic marine locations, Finnish waters. CC BY 4.0."""
    res=_https("https://meri.digitraffic.fi/api/ais/v1/locations",{"Digitraffic-User":"ATLAS/3.5","Accept":"application/json"},12)
    if res.status!=200:raise ValueError
    result=[]
    for f in json.loads(res.body)['features']:
        p=f.get('properties') or {}
        xy=(f.get('geometry') or {}).get('coordinates') or []
        t=p.get('timestampExternal') or p.get('timestamp') or p.get('lastUpdated')
        if not valid(t,0,1e14) or len(xy)<2:continue
        if t>1e11:t/=1000
        if abs(time.time()-t)>900 or not valid(xy[0],-180,180) or not valid(xy[1],-90,90):continue
        ident=str(p.get('mmsi') or f.get('mmsi') or f.get('id') or '')
        if not ident:continue
        result.append(dict(id=ident,label='AIS '+ident,x=xy[0],y=xy[1],at=t,
            speed=p.get('sog') if valid(p.get('sog'),0,102.2) else None,
            course=p.get('cog') if valid(p.get('cog'),0,359.9) else None))
    return result

def port_scan(lon,lat,key):
    query=urlencode({"api-key":key,"lat":lat,"lon":lon,"radius":10})
    response=_https("https://api.datalastic.com/api/v0/vessel_inradius?"+query,{"Accept":"application/json"},12)
    if response.status!=200:raise ValueError
    rows=[]
    for r in json.loads(response.body)["data"]["vessels"]:
        x,y,t=r.get("lon"),r.get("lat"),r.get("last_position_epoch")
        if not (valid(x,-180,180) and valid(y,-90,90) and valid(t,time.time()-3600,time.time()+10)):continue
        rows.append(dict(id=str(r.get("uuid") or r.get("mmsi")),x=x,y=y,at=t,
           label=str(r.get("name") or r.get("mmsi") or "AIS contact"),
           speed=r.get("speed") if valid(r.get("speed"),0,102.2) else None,
           course=r.get("course") if valid(r.get("course"),0,360) else None,
           destination=r.get("destination")))
    return rows
