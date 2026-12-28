"""Rebuild with GDAL and the Natural Earth v4.1.0 data bundled with QGIS."""
from osgeo import ogr
from collections import defaultdict
import json,sys
from pathlib import Path
db=ogr.Open(sys.argv[1])
out=defaultdict(list)
for row in db.GetLayerByName('states_provinces'):
    code=row['adm0_a3']
    name=row['name'] or row['gn_name'] or row['woe_name'] or str(row['admin'])
    g=row.GetGeometryRef().SimplifyPreserveTopology(.012)
    rings=[]
    polys=[g] if g.GetGeometryName()=="POLYGON" else list(g)
    for poly in polys:
        for ring in poly:
            points=[[round(x,4),round(y,4)] for x,y,*_ in ring.GetPoints()]
            if len(points)>=4:rings.append(points)
    if not rings: continue
    p=max(polys,key=lambda a:a.GetArea()).PointOnSurface()
    out[code].append(dict(name=name,rings=rings,center=[round(p.GetX(),4),round(p.GetY(),4)]))
for rows in out.values():rows.sort(key=lambda row:row["name"])
Path('static/regions.json').write_text(json.dumps(out,separators=(',',':'),ensure_ascii=False))
print(len(out),sum(map(len,out.values())),len(out["USA"]))
