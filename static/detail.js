// Web Mercator at fractional world coordinates. Keep longitude continuous at ±180°.
export function regionalMap(host,region,nation,events,inspect){
  const dialog=document.createElement("dialog");
  dialog.className="detail45";
  dialog.setAttribute("aria-label",region.name+" local map");
  dialog.innerHTML=`<header><div><small></small><h2></h2></div><nav>
    <button data-layer="hybrid">Hybrid</button>${nation.code==="USA"?'<button data-layer="topo">USGS</button>':""}<button data-layer="sat">Satellite</button><button data-layer="street">Streets</button></nav>
    <button data-close aria-label="Close detailed map">✕</button></header>
    <section><canvas tabindex="0" aria-label="Regional map. Arrow keys pan. Plus and minus zoom. Double click to zoom."></canvas>
    <div class="detail-tools"><button data-plus aria-label="Zoom in">+</button><button data-minus aria-label="Zoom out">−</button><button data-fit>Fit</button></div>
    <div class="detail-state" role="status"></div></section>
    <footer><div class="detail-places"></div><div class="detail-meta"></div><div class="detail-credit"></div></footer>`;
  const find=s=>dialog.querySelector(s),can=find("canvas"),ctx=can.getContext("2d"),area=find("section");
  find("h2").textContent=region.name;find("small").textContent=nation.name+"  /  LOCAL MAP";
  host.append(dialog);dialog.showModal();
  const clamp=(n,a,b)=>Math.max(a,Math.min(b,n)), wrap=x=>x-Math.floor(x+.5);
  const toWorld=([lon,lat])=>[(lon+180)/360,.5-Math.asinh(Math.tan(clamp(lat,-85.05112878,85.05112878)*Math.PI/180))/(2*Math.PI)];
  const latitude=y=>180/Math.PI*Math.atan(Math.sinh(Math.PI*(1-2*y)));
  const ring=region.rings.reduce((a,b)=>a.length>b.length?a:b,[]);
  const anchor=toWorld(region.center)[0];
  const shape=ring.map(toWorld).map(([x,y])=>[anchor+wrap(x-anchor),y]);
  const xs=shape.map(p=>p[0]),ys=shape.map(p=>p[1]);
  const west=Math.min(...xs),east=Math.max(...xs),north=Math.min(...ys),south=Math.max(...ys);
  let x,y,z,w,h,frame,layer="hybrid",pointer,lastWheel=0,selected=null,iframe;
  const cache=new Map(),status=find(".detail-state"),meta=find(".detail-meta"),credits=find(".detail-credit");
  const places=region.name==="Arizona"&&nation.code==="USA"?[
    ["Phoenix",-112.074,33.448],["Tempe",-111.94,33.425],["Tucson",-110.974,32.223],["Flagstaff",-111.651,35.198],["Scottsdale",-111.927,33.494],["Yuma",-114.628,32.692],["Prescott",-112.469,34.54]]:
    region.name==="Alberta"&&nation.code==="CAN"?[["Calgary",-114.0719,51.0447],["Edmonton",-113.4938,53.5461],["Banff",-115.5708,51.1784],["Red Deer",-113.8112,52.2681],["Lethbridge",-112.8328,49.6956],["Fort McMurray",-111.379,56.727]]:[];
  const placeButtons=[];
  const add=(name,fn)=>{const b=document.createElement("button");b.textContent=name;b.onclick=fn;find(".detail-places").append(b);placeButtons.push(b)};
  for(const [name,lon,lat] of places)add(name,()=>{[x,y]=toWorld([lon,lat]);z=13;selected=name;update()});
  for(const e of events.slice(0,4))add(e.name,()=>{dialog.close();inspect(e)});
  function size(){
    w=area.clientWidth;h=area.clientHeight;
    const d=Math.min(devicePixelRatio||1,2);can.width=w*d;can.height=h*d;ctx.setTransform(d,0,0,d,0,0);
  }
  function fit(){
    size();x=(west+east)/2;y=(north+south)/2;selected=null;
    z=clamp(Math.floor(Math.log2(.86*Math.min(w/Math.max(1e-6,east-west),h/Math.max(1e-6,south-north))/256)),1,16);
    update();
  }
  const server="https://server.arcgisonline.com/ArcGIS/rest/services/";
  function draw(){
    frame=0;
    if(!dialog.open||iframe)return;
    const n=2**z,scale=n*256,left=x*scale-w/2,top=y*scale-h/2;
    const project=p=>{const [u,v]=toWorld(p);return [w/2+wrap(u-x)*scale,v*scale-top]};
    let ready=0,failed=0,loading=0,labelErrors=0;
    ctx.fillStyle="#162732";ctx.fillRect(0,0,w,h);
    const visible=new Set();
    function tile(type,a,b){
      const key=type+"/MapServer/tile/"+z+"/"+b+"/"+((a%n+n)%n);
      visible.add(key);
      let rec=cache.get(key);
      if(!rec){
        const img=new Image();rec={img,state:0};cache.set(key,rec);
        img.onload=()=>{rec.state=1;paint()};img.onerror=()=>{rec.state=-1;paint()};
        img.referrerPolicy="strict-origin-when-cross-origin";img.src=(type==="USGSImageryTopo"?"https://basemap.nationalmap.gov/arcgis/rest/services/":server)+key;
      }
      if(rec.state===1)ctx.drawImage(rec.img,Math.floor(a*256-left),Math.floor(b*256-top),257,257);
      // Preserve geographic registration while a child tile is in flight.
      if(rec.state!==1&&type!=="Reference/World_Boundaries_and_Places"){
        for(let k=1;k<=Math.min(6,z);k++){
          const f=2**k,u=((a%n)+n)%n;
          const parent=cache.get(type+"/MapServer/tile/"+(z-k)+"/"+Math.floor(b/f)+"/"+Math.floor(u/f));
          if(parent?.state!==1)continue;
          const span=256/f;
          ctx.drawImage(parent.img,(u%f)*span,(b%f)*span,span,span,Math.floor(a*256-left),Math.floor(b*256-top),257,257);
          break;
        }
      }
      return rec.state;
    }
    for(let a=Math.floor(left/256);a<(left+w)/256;a++)for(let b=Math.max(0,Math.floor(top/256));b<Math.min(n,(top+h)/256);b++){
      const state=tile(layer==="topo"?"USGSImageryTopo":"World_Imagery",a,b);
      if(state===1){
        ready++;
        if(layer==="hybrid"&&tile("Reference/World_Boundaries_and_Places",a,b)<0)labelErrors++;
      }else if(state<0)failed++;else loading++;
    }
    for(const key of cache.keys())if(!visible.has(key)&&cache.size>140)cache.delete(key);
    ctx.beginPath();
    for(const path of region.vehicle?[]:region.rings){
      let prev;
      for(const p of path){const pt=project(p);if(!prev||Math.abs(pt[0]-prev[0])>scale/2)ctx.moveTo(...pt);else ctx.lineTo(...pt);prev=pt}
    }
    ctx.lineWidth=3;ctx.strokeStyle="#102331b3";ctx.stroke();ctx.lineWidth=1.5;ctx.strokeStyle="#ffe39e";ctx.stroke();
    const mark=(name,lon,lat,color)=>{
      const [px,py]=project([lon,lat]);
      ctx.fillStyle=color;ctx.beginPath();ctx.arc(px,py,4,0,Math.PI*2);ctx.fill();
      ctx.font="600 13px system-ui";ctx.lineWidth=3;ctx.strokeStyle="#0a151f";ctx.strokeText(name,px+7,py+4);ctx.fillText(name,px+7,py+4)
    };
    if(layer==="hybrid"&&(labelErrors||!ready||selected))for(const [name,lon,lat] of places)if((!selected||name===selected)&&(z>=10||!["Scottsdale","Tempe"].includes(name)))mark(name,lon,lat,"white");
    if(region.vehicle)mark(region.vehicle.label+" · snapshot",...region.center,"#ffda91");
    for(const e of events)mark(e.name,...e.coordinates,"#a2f4ff");
    status.textContent=failed?(ready?"Partial imagery":"Imagery unavailable")+" · Try Streets or zoom out":loading?"Loading imagery…":labelErrors?"Labels unavailable · Try Streets":"";
    status.hidden=!status.textContent;
    const lon=wrap(x-.5)*360,lat=latitude(y);
    meta.textContent=(selected?selected+" · ":"")+lat.toFixed(4)+"°, "+lon.toFixed(4)+"° · Z"+z+" · "+events.length+" public replay markers · Double-click to zoom";
  }
  function paint(){if(!frame&&dialog.open)frame=requestAnimationFrame(draw)}
  function update(){
    for(const b of placeButtons)b.setAttribute("aria-pressed",String(b.textContent===selected));
    y=clamp(y,0,1);
    if(iframe){
      const dx=Math.min(.49,w/(512*2**z)),dy=h/(512*2**z),cx=clamp(wrap(x-.5)+.5,dx,1-dx);
      const bbox=[(cx-dx)*360-180,latitude(Math.min(1,y+dy)),(cx+dx)*360-180,latitude(Math.max(0,y-dy))];
      iframe.src="https://www.openstreetmap.org/export/embed.html?"+new URLSearchParams({bbox:bbox.join(","),layer:"mapnik"});
      meta.textContent="Street navigation is independent. Return to Hybrid for your saved imagery position.";
    }else paint();
  }
  function change(k){
    if(k==="topo")z=Math.min(z,16);
    layer=k;iframe?.remove();iframe=null;status.hidden=true;
    for(const b of dialog.querySelectorAll("[data-layer]"))b.setAttribute("aria-pressed",String(b.dataset.layer===k));
    find(".detail-tools").hidden=k==="street";
    can.hidden=k==="street";
    if(k==="street"){
      iframe=document.createElement("iframe");iframe.title=region.name+" · OpenStreetMap streets";iframe.referrerPolicy="strict-origin-when-cross-origin";area.append(iframe);
      credits.innerHTML='© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap contributors</a> · Online street layer';
    }else{
      credits.innerHTML=k==="topo"?"USGS · The National Map · Imagery Topo · Natural Earth boundaries":'Imagery © Esri, Maxar, Earthstar Geographics and GIS User Community · <a href="https://www.arcgis.com/home/item.html?id=2a060171c43e44888911e0d89145fd0c" target="_blank" rel="noopener">World Imagery credits</a> · Natural Earth boundaries · Imagery dates vary';
    }
    update()
  }
  function zoom(step,px=w/2,py=h/2){
    const next=clamp(z+step,1,layer==="topo"?16:19),delta=(2**(-z)-2**(-next))/256;
    x+=(px-w/2)*delta;y+=(py-h/2)*delta;z=next;selected=null;update();
  }
  const pan=(dx,dy)=>{x-=dx/(256*2**z);y-=dy/(256*2**z);selected=null;update()};
  can.onpointerdown=e=>{can.setPointerCapture(e.pointerId);pointer=e};
  can.onpointermove=e=>{if(pointer?.pointerId===e.pointerId){pan(e.clientX-pointer.clientX,e.clientY-pointer.clientY);pointer=e}};
  can.onlostpointercapture=()=>pointer=null;
  can.onclick=e=>{
    if(e.detail!==1||layer!=="hybrid"||z>=11)return;
    for(const [name,lon,lat] of places){
      const [a,b]=toWorld([lon,lat]);
      if(Math.hypot((wrap(a-x)*256*2**z+w/2)-e.offsetX,((b-y)*256*2**z+h/2)-e.offsetY)<14){
        x=a;y=b;selected=name;z=12;update();break;
      }
    }
  };
  can.ondblclick=e=>zoom(1,e.offsetX,e.offsetY);
  can.onwheel=e=>{e.preventDefault();if(Date.now()-lastWheel>155){zoom(Math.sign(-e.deltaY),e.offsetX,e.offsetY);lastWheel=Date.now()}};
  can.onkeydown=e=>{
    const action={ArrowRight:()=>pan(-90,0),ArrowLeft:()=>pan(90,0),ArrowUp:()=>pan(0,90),ArrowDown:()=>pan(0,-90),"+":()=>zoom(1),"-":()=>zoom(-1)}[e.key];
    if(action){e.preventDefault();action()}
  };
  dialog.addEventListener("keydown",e=>e.stopPropagation());
  find("[data-close]").onclick=()=>dialog.close();
  find("[data-plus]").onclick=()=>zoom(1);find("[data-minus]").onclick=()=>zoom(-1);
  find("[data-fit]").onclick=()=>{cache.clear();fit()};
  for(const b of dialog.querySelectorAll("[data-layer]"))b.onclick=()=>change(b.dataset.layer);
  const observer=new ResizeObserver(()=>{size();paint()});
  observer.observe(area);
  dialog.onclose=()=>{observer.disconnect();cancelAnimationFrame(frame);cache.clear();dialog.remove()};
  fit();change("hybrid");can.focus();
}
