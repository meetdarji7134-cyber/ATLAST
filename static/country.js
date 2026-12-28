// Country boundaries are a geographic screen, never a claim of causality.
export function countryIndex(geo) {
  const shapes=new Map();
  for(const scale of ["110","50","10"]) for(const row of geo.layers[scale]||[]){
    const id=row.name.normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase().replace(/[^a-z0-9]+/g,"-").replace(/^-|-$/g,"");
    if (!id || !row.label) continue;
    shapes.set(id,{id,code:row.code,name:row.name,coordinates:row.label,kind:"country",rings:row.rings});
  }
  return shapes;
}

export function within(rings,coords){
  if(!coords)return false;
  const [x,y]=coords;
  let hit=false;
  for(const ring of rings){
    let last=ring[ring.length-1];
    for(const [a,b] of ring){
      const [c,d]=last;
      if((b>y)!==(d>y)&&x<(c-a)*(y-b)/(d-b)+a)hit=!hit;
      last=[a,b];
    }
  }
  return hit;
}

export function boundaryState(feature){
  return {boundary:feature,event:"",entity:"",place:null,country:null,briefing:null,
    peer:"",peerData:null,simulation:null,inspector:true,locationError:""};
}

// Fit the real polygon to a local inset, preserving longitude scale at latitude.
export function silhouette({rings,coordinates}){
  const k=Math.max(.08,Math.cos(coordinates[1]*Math.PI/180));
  let west=Infinity,east=-Infinity,north=-Infinity,south=Infinity;
  for(const ring of rings)for(const [x,y] of ring){
    west=Math.min(west,x);east=Math.max(east,x);north=Math.max(north,y);south=Math.min(south,y);
  }
  const scale=Math.min(240/((east-west)*k||1),100/(north-south||1));
  const paths=rings.map(r=>r.map(([x,y],i)=>(i?"L":"M")+
      (140+(x-(west+east)/2)*k*scale).toFixed(1)+" "+(65-(y-(north+south)/2)*scale).toFixed(1)).join("")+"Z").join("");
  return `<svg class="country-inset" viewBox="0 0 280 130" aria-hidden="true">
    <defs><pattern id="fig-grid" width="20" height="20" patternUnits="userSpaceOnUse"><path d="M0 20V0H20" fill="none" stroke="currentColor" stroke-opacity=".15"/></pattern></defs>
    <rect width="280" height="130" fill="url(#fig-grid)"/>
    <path d="${paths}" fill="currentColor" fill-opacity=".22" fill-rule="evenodd" stroke="currentColor" stroke-width=".85"/>
    <path d="M6 16V6H16 M264 6H274V16 M6 114V124H16 M264 124H274V114" stroke="currentColor" fill="none"/>
  </svg>`;
}
