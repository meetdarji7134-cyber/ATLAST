import {regionalMap} from "./detail.js";
// Country drill-down, dated image and traffic overlays shared by both builds.
export function fieldLayers(map,regions,el,makeButton,inside){
  const tools=el("div","atlas-tools"),tray=el("section","atlas-tray"),caption=el("div","atlas-caption");
  tray.hidden=true;
  map.host.append(tools,tray,caption);
  const codeOf=r=>r.code||({portugal:"PRT",netherlands:"NLD"})[r.id];
  const paths=new Map();
  let country,division,active="",sat=null,tracks=[],kind="",timer,version=0,loading=false,highlight=null;
  const buttons={};
  function close(){
    if(active==="sat")version++;
    tray.hidden=true;
    for(const b of Object.values(buttons))b.setAttribute("aria-expanded","false");
    active="";
  }
  const line=t=>el("p","",t);
  const add=(label,fn)=>tray.append(makeButton(label,fn));
  function open(id){
    if(map.layerBox&&!map.layerBox.hidden)map.toggle(map.layerBox,map.layerButton);
    if(map.placeBox&&!map.placeBox.hidden)map.toggle(map.placeBox,map.placeButton);
    close();active=id;tray.hidden=false;
    buttons[id].setAttribute("aria-expanded","true");
    tray.replaceChildren(el("strong","",buttons[id].textContent));
    if(id==="brief")briefMenu();
    if(id==="regions")regionMenu();
    if(id==="sat")imageMenu();
    if(id==="cams")cameraMenu();
    if(id==="traffic")trafficMenu();
    add("Close",close);
  }
  for(const [id,label] of [["brief","Intel"],["regions","Regions"],["sat","Satellite"],["traffic","Traffic"],["cams","Cameras"]]){
    buttons[id]=makeButton(label,()=>active===id?close():open(id));
    tools.append(buttons[id]);
  }
  function menu(title,items,onChange,current){
    const select=el("select");select.setAttribute("aria-label",title);
    select.append(new Option(title,""));
    for(const [key,name] of items)select.append(new Option(name,key));
    select.value=current||"";
    select.onchange=()=>{if(select.value)onChange(select.value)};
    tray.append(select);
  }
  const countries=map.geography.layers["110"].filter(r=>regions[r.code]).slice().sort((a,b)=>a.name.localeCompare(b.name));
  const outlying={"ABW": "Aruba", "AIA": "Anguilla", "ALD": "\u00c5land", "AND": "Andorra", "ASM": "American Samoa", "ATC": "Ashmore and Cartier Islands", "ATG": "Antigua and Barbuda", "BHR": "Bahrain", "BLM": "Saint Barth\u00e9lemy", "BMU": "Bermuda", "BRB": "Barbados", "CLP": "Clipperton Island", "COK": "Cook Islands", "COM": "Comoros", "CPV": "Cabo Verde", "CUW": "Cura\u00e7ao", "CYM": "Cayman Islands", "DMA": "Dominica", "ESB": "Dhekelia", "FRO": "Faroe Islands", "FSM": "Micronesia, Federated States of", "GGY": "Guernsey", "GIB": "Gibraltar", "GRD": "Grenada", "GUM": "Guam", "HKG": "Hong Kong", "HMD": "Heard Island and McDonald Islands", "IMN": "Isle of Man", "IOA": "Indian Ocean islands", "IOT": "British Indian Ocean Territory", "JEY": "Jersey", "KAB": "Baykonur lease in Qyzylorda", "KAS": "Kashmir", "KIR": "Kiribati", "KNA": "Saint Kitts and Nevis", "LCA": "Saint Lucia", "LIE": "Liechtenstein", "MAC": "Macao", "MAF": "Saint Martin (French part)", "MCO": "Monaco", "MDV": "Maldives", "MHL": "Marshall Islands", "MLT": "Malta", "MNP": "Northern Mariana Islands", "MSR": "Montserrat", "MUS": "Mauritius", "NFK": "Norfolk Island", "NIU": "Niue", "NRU": "Nauru", "PCN": "Pitcairn", "PGA": "Spratly Islands", "PLW": "Palau", "PYF": "French Polynesia", "SGP": "Singapore", "SGS": "South Georgia and the South Sandwich Islands", "SHN": "Saint Helena, Ascension and Tristan da Cunha", "SMR": "San Marino", "SPM": "Saint Pierre and Miquelon", "STP": "Sao Tome and Principe", "SXM": "Sint Maarten (Dutch part)", "SYC": "Seychelles", "TCA": "Turks and Caicos Islands", "TON": "Tonga", "TUV": "Tuvalu", "UA": "Crimea", "UMI": "United States Minor Outlying Islands", "USG": "Guantanamo Bay USNB", "VCT": "Saint Vincent and the Grenadines", "VGB": "Virgin Islands, British", "VIR": "Virgin Islands, U.S.", "WLF": "Wallis and Futuna", "WSB": "Akrotiri", "WSM": "Samoa"};
  function otherAreas(){
    tray.replaceChildren(el("strong","","Other countries and territories"));
    menu("Select area",Object.entries(outlying).sort((a,b)=>a[1].localeCompare(b[1])),code=>{
      const rows=regions[code],name=outlying[code];
      tray.replaceChildren(el("strong","",name));
      const show=row=>{
        close();map.stopTour();
        map.focus({coordinates:row.center,name:row.name},{zoom:fit(row),select:false});
        regionalMap(map.host,row,{code,name},(map.data?.events||[]).filter(e=>e.classification==="public"&&inside(row,...e.coordinates)),e=>map.selectFeature(e));
      };
      if(rows.length===1)return show(rows[0]);
      menu("Zoom to subdivision",rows.map((r,i)=>[String(i),r.name]),i=>show(rows[i]));
      add("Entire area",()=>show({center:rows[0].center,rings:rows.flatMap(r=>r.rings),name}));
      add("Back",otherAreas);add("Close",close);
    });
    add("Back",()=>open("regions"));add("Close",close);
  }
  function regionMenu(){
    menu("Choose country",countries.map(r=>[r.code,r.name]),code=>{
      const c=countries.find(r=>r.code===code);
      const item=map.locations.find(r=>r.kind==="country"&&r.name===c.name);
      const target=item||{id:c.name.normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase().replace(/[^a-z0-9]+/g,"-").replace(/^-|-$/g,""),code,name:c.name,kind:"country",coordinates:c.label};
      const zoom=code==="USA"?2.8:fit(c);
      map.selectFeature({...target,frameZoom:zoom},zoom);
      select(map.selected);
      open("regions");
    },country?.code);
    add("Other countries and territories",otherAreas);
    if(!country)return tray.append(line("Select a country on the globe or choose one above."));
    add("Detailed country map",()=>{
      close();map.stopTour();
      regionalMap(map.host,{...country,center:country.coordinates},country,(map.data?.events||[]).filter(e=>e.classification==="public"&&inside(country,...e.coordinates)),e=>map.selectFeature(e));
    });
    add("Open "+country.name+" intelligence",()=>open("brief"));
    const rows=regions[country.code]||[];
    tray.append(line(country.code==="USA"?"50 states + District of Columbia":rows.length+" mapped subdivisions · Natural Earth"));
    menu("Zoom to subdivision",rows.map((r,i)=>[String(i),r.name]),i=>focus(rows[i]),division?String(rows.indexOf(division)):"");
    tray.append(line("Select a name or click inside a boundary. Labels thin out when space is limited."));
    if(division)add("Explore "+division.name,()=>focus(division));
    if(division)add("Back to "+country.name,()=>{division=null;map.focus(country,{zoom:country.frameZoom||fit(country)});close()});
  }
  function fit(row){
    const ring=row.rings?.reduce((a,b)=>a.length>b.length?a:b,[])||[];
    if(!ring.length)return 5;
    const xs=ring.map(p=>p[0]),ys=ring.map(p=>p[1]);
    const dx=Math.max(...xs)-Math.min(...xs),dy=Math.max(...ys)-Math.min(...ys);
    const scale=map.mode==="3d"?Math.min(map.width,map.height)*.477*Math.PI/180:Math.min(map.width/360,map.height/180);
    return Math.max(1,Math.min(190,.63*Math.min(map.width/Math.max(.1,dx),map.height/Math.max(.1,dy))/scale));
  }
  function focus(row){
    division=row;close();map.stopTour();
    map.focus({coordinates:row.center,name:row.name},{zoom:fit(row),select:false});
    map.announce(row.name+" selected");
    if(typeof HTMLDialogElement!=="undefined"){
      const markers=(map.data?.events||[]).filter(e=>e.classification==="public"&&e.coordinates&&inside(row,...e.coordinates));
      regionalMap(map.host,row,country,markers,e=>map.selectFeature(e));
    }
  }
  function select(item){
    const c=item?.kind==="country"?countries.find(r=>r.code===codeOf(item)||r.name===item.name):null;
    if(country?.code===c?.code){if(!item)division=null;return;}
    division=null;
    country=c?{...item,code:c.code,rings:c.rings}:null;
    buttons.regions.textContent=country?(c.code==="USA"?"50 states + DC":"Regions · "+regions[c.code].length):"Regions";
    if(!active&&country?.code==="CUB")open("brief");
    else if(active==="regions")open("regions");
    else if(active==="brief")open("brief");
  }
  const base=new Image();
  let satellite=true,baseReady=false,cam=null;
  base.onload=()=>{baseReady=true;if(satellite&&!sat){map.satelliteTexture=base;map.requestPaint()}};
  base.onerror=()=>map.announce("Satellite mosaic unavailable. Using vector geography.");
  base.src="/static/mosaic.jpg";
  function cameraMenu(){
    if(localApp){
      const list=el("div","cam-list");
      const load=async area=>{
        list.replaceChildren(line("Loading public road views…"));
        const data=await provider("cameras",{area});
        list.replaceChildren(line(data.error||data.rows.length+" public camera views · "+(area==="az"?"AZ511":"Singapore LTA / data.gov.sg")));
        if(!data.rows)return;
        const sel=el("select");sel.setAttribute("aria-label","Road camera");
        data.rows.forEach((r,i)=>sel.append(new Option(r.name,i)));
        const photo=el("img"),when=line("");
        photo.referrerPolicy="no-referrer";
        function update(){
          const r=data.rows[Number(sel.value)];
          cam=[r.x,r.y];map.focus({name:r.name,coordinates:cam},{zoom:28,select:false});
          photo.alt=r.name;photo.hidden=false;when.textContent=r.stamp||"Capture time unavailable";
          photo.onerror=()=>{photo.hidden=true;when.textContent="Image unavailable. Select a different camera."};
          photo.src=r.url;
        }
        sel.onchange=update;list.append(sel,photo,when);update();
      };
      add("Singapore · road cameras",()=>load("sg"));add("Arizona · AZ511 (key required)",()=>load("az"));tray.append(list);
    }
    tray.append(line("Mount Rainier · Paradise, Washington. Public National Park Service snapshots. Check the frame timestamp for age. Independent of replay."));
    const frame=el("img"),status=line("Choose a view to request a snapshot from NPS.");
    frame.hidden=true;
    status.setAttribute("role","status");
    function show(key,label){
      cam=[-121.735,46.786];
      map.focus({name:"Paradise · Mount Rainier",coordinates:cam},{zoom:9,select:false});
      frame.hidden=true;frame.alt="Paradise · "+label;
      status.textContent="Requesting "+label+"…";
      frame.referrerPolicy="no-referrer";
      frame.onload=()=>{frame.hidden=false;status.textContent=label+" · retrieved "+new Date().toISOString().slice(11,19)+" UTC. Capture time may differ."};
      frame.onerror=()=>{frame.hidden=true;status.textContent="Snapshot unavailable. Select a view to retry."};
      frame.src="https://www.nps.gov/webcams-mora/"+key+".jpg?refresh="+Math.floor(Date.now()/60000);
    }
    for(const [key,label] of [["mountain","Mountain"],["east","East"],["west","West"]])add(label,()=>show(key,label));
    tray.append(frame,status);
    const ref=el("a","","NPS camera information");ref.href="https://www.nps.gov/mora/learn/photosmultimedia/webcams.htm";ref.target="_blank";ref.rel="noopener noreferrer";tray.append(ref);
    if(cam)add("Clear camera",()=>{cam=null;close();map.requestPaint()});
  }
  function imageMenu(){
    add(automatic?"Turn off online detail":"Enable online detail",()=>{automatic=!automatic;close();map.requestPaint()});
    tray.append(line("Zooming requests Esri imagery for the visible area. Turn off online detail to keep the globe on the local NASA mosaic."));
    add("Satellite globe",()=>{satellite=true;sat=null;map.satelliteTexture=baseReady?base:null;map.setMode("3d");close();map.requestPaint()});
    add("Vector geography",()=>{satellite=false;sat=null;map.satelliteTexture=null;close();map.requestPaint()});
    tray.append(line("NASA Blue Marble · archival base. Optional Terra MODIS imagery covers the selected area only. Clouds may obscure land. Zoom in for detail."));
    const date=el("input");date.type="date";date.max=new Date().toISOString().slice(0,10);
    date.value=sat?.date||new Date(Date.now()-2*86400000).toISOString().slice(0,10);
    date.setAttribute("aria-label","Satellite imagery date");tray.append(date);
    const msg=line("");tray.append(msg);
    add("Load image for this view",()=>{
      if(!date.value||!date.checkValidity())return;
      map.animation=null;
      const {longitude:x,latitude:y,zoom}=map.camera;
      const sy=Math.min(map.width/360,map.height/180)*zoom,sx=sy*(zoom>2?Math.max(.3,Math.cos(y*Math.PI/180)):1);
      const w=Math.max(-180,x-map.width/2/sx),e=Math.min(180,x+map.width/2/sx);
      const s=Math.max(-90,y-map.height/2/sy),n=Math.min(90,y+map.height/2/sy);
      const image=new Image(),day=date.value;
      const token=++version;
      msg.textContent="Requesting satellite imagery…";
      image.onerror=()=>{if(token===version)msg.textContent="Image unavailable. Check the network or choose another day."};
      image.onload=()=>{
        if(token!==version||active!=="sat")return;
        if(!baseReady){msg.textContent="Base image unavailable.";return}
        try{
          const patch=document.createElement("canvas");patch.width=image.width;patch.height=image.height;
          const ctx=patch.getContext("2d");ctx.drawImage(image,0,0);
          const pixels=ctx.getImageData(0,0,image.width,image.height),data=pixels.data;
          let valid=0;
          for(let i=0;i<data.length;i+=4){
            if(Math.max(data[i],data[i+1],data[i+2])<18)data[i+3]=0;
            if(data[i+3])valid++;
          }
          if(valid<image.width*image.height*.03){msg.textContent="No usable coverage. Try another day.";return}
          ctx.putImageData(pixels,0,0);
          const globe=document.createElement("canvas");globe.width=4096;globe.height=2048;
          const g=globe.getContext("2d");g.drawImage(base,0,0,4096,2048);
          g.drawImage(patch,(w+180)*4096/360,(90-n)*2048/180,(e-w)*4096/360,(n-s)*2048/180);
          satellite=true;map.satelliteTexture=globe;sat={date:day};close();map.requestPaint();
        }catch{msg.textContent="Could not validate imagery. Base retained."}
      };
      image.crossOrigin="anonymous";image.referrerPolicy="no-referrer";
      image.src="https://gibs.earthdata.nasa.gov/wms/epsg4326/best/wms.cgi?"+new URLSearchParams({
        SERVICE:"WMS",REQUEST:"GetMap",VERSION:"1.3.0",LAYERS:"MODIS_Terra_CorrectedReflectance_TrueColor",STYLES:"",
        CRS:"EPSG:4326",BBOX:[s,w,n,e].join(","),WIDTH:1440,HEIGHT:900,FORMAT:"image/jpeg",TIME:day
      });
    });
    if(sat)add("Remove imagery",()=>{version++;sat=null;map.satelliteTexture=base;close();map.requestPaint()});
  }
  const localApp=!!globalThis.document?.querySelector('meta[name="atlas-csrf"]');
  const hits=new Map(), snapshots=new Map();
  let globalRows=[],worldTimer,revision=0,globalStatus="",mode="",demoTime=0,trailStart=0;
  const requests=new Map();
  const fixtures=[
    ["air","Lisbon","New York",-9.13,38.78,-73.78,40.64],
    ["air","Havana","Miami",-82.41,22.99,-80.29,25.79],
    ["air","Phoenix","Chicago",-112,33.43,-87.9,42],
    ["air","Amsterdam","Athens",4.76,52.31,23.94,37.94],
    ["air","Dubai","Mumbai",55.36,25.25,72.87,19.08],
    ["air","Tokyo","Seoul",139.78,35.55,126.45,37.46],
    ["sea","Florida Straits","Gulf of Mexico",-79.6,23.8,-85.9,24.2],
    ["sea","North Atlantic","Azores",-69,35,-28,38],
    ["sea","Ligurian Sea","Balearic Sea",8.1,43.4,3.7,40.4],
    ["sea","North Sea","Skagerrak",3.5,52.4,5.2,57.8],
    ["sea","Arabian Sea","India",60,17,72,17]
  ];
  function exercise(){
    const t=map.media?.matches?0:(performance.now()-demoTime)/1000;
    globalRows=fixtures.flatMap(([type,from,to,x,y,u,v],i)=>Array.from({length:5},(_,j)=>{
      const f=(t/(type==="sea"?90:45)+j/5+i*.27)%1;
      return {type,provider:"Simulated",label:from+" → "+to,id:"demo"+i+"-"+j,x:x+(u-x)*f,y:y+(v-y)*f,course:(Math.atan2(u-x,v-y)*180/Math.PI+360)%360};
    }));
  }
  function clearWorld(){
    hits.clear();
    clearInterval(worldTimer);revision++;globalRows=[];mode="";globalStatus="";snapshots.clear();map.requestPaint();
  }
  function worldStart(sim,feedList=["world","baltic"]){
    stop();clearWorld();mode=sim?"exercise":"observations";
    demoTime=performance.now();
    if(sim){
      exercise();map.requestPaint();close();
      if(!map.media?.matches)worldTimer=setInterval(()=>{if(!document.hidden&&map.stage.clientWidth){exercise();map.requestPaint()}},80);
      return;
    }
    const id=revision;
    let polling=false;
    const update=async()=>{
      if(polling||document.hidden||!map.stage.clientWidth||id!==revision)return;
      polling=true;
      globalStatus="Checking aircraft and vessel reports…";
      if(active==="traffic")open("traffic");
      await Promise.all(feedList.map(async feed=>{
        const air=feed==="world";
        const name=air?"OpenSky":"Fintraffic";
        try{
          const csrf=document.querySelector('meta[name="atlas-csrf"]').content;
          const res=await fetch("/api/traffic",{method:"POST",body:new URLSearchParams({kind:feed,lat:0,lon:0,csrf})});
          const d=await res.json();if(id!==revision)return;
          if(d.error)throw Error(d.error);
          const old=new Map((snapshots.get(feed)?.rows||[]).map(r=>[r.id,r]));
          snapshots.set(feed,{name,at:d.at,rows:d.rows.map(r=>{
            const last=old.get(r.id);
            return {...r,type:air?"air":"sea",provider:name,previous:last&&last.at<r.at?[last.x,last.y]:null};
          })});
        }catch(e){if(id===revision)snapshots.set(feed,{name,error:true,rows:[]})}
      }));
      if(id!==revision)return;
      polling=false;
      globalRows=[...snapshots.values()].flatMap(s=>s.rows);
      globalStatus=[...snapshots.values()].map(s=>s.name+" "+(s.error?"unavailable":s.rows.length+" · "+new Date(s.at*1000).toISOString().slice(11,19)+" UTC")).join(" / ");
      trailStart=performance.now();map.requestPaint();if(active==="traffic")open("traffic");
    };
    update();worldTimer=setInterval(update,90000);
  }
  function worldDraw(c){
    const occupied=new Set();
    hits.clear();
    const sparse=map.camera.zoom<4?6:2;
    const progress=map.media?.matches?1:Math.min(1,(performance.now()-trailStart)/1600);
    for(const r of globalRows){
      const p=map.project(r.x,r.y);if(!p)continue;
      const prev=r.previous&&map.project(...r.previous);
      if(prev&&Math.abs(p[0]-prev[0])<map.width*.5){
        p[0]=prev[0]+(p[0]-prev[0])*progress;p[1]=prev[1]+(p[1]-prev[1])*progress;
      }
      const [x,y]=p;if(x<0||y<0||x>map.width||y>map.height)continue;
      const key=Math.floor(x/sparse)+":"+Math.floor(y/sparse);
      if(hits.has(key))continue;
      hits.set(key,{x,y,r});
      const air=r.type==="air",size=mode==="exercise"||map.camera.zoom>6?1:.55;
      c.save();c.translate(x,y);c.rotate((r.course||0)*Math.PI/180);c.scale(size,size);
      c.fillStyle=air?"#ffd18b":"#59e7c9";c.strokeStyle="#0b1c27";c.lineWidth=1;
      c.beginPath();
      if(r.course==null)c.arc(0,0,4,0,2*Math.PI);
      else for(const point of air?[[0,-9],[1,-3],[7,2],[7,3],[1,1],[1,5],[3,7],[-3,7],[-1,5],[-1,1],[-7,3],[-7,2],[-1,-3]]:[[0,-8],[4,-3],[3,6],[-3,6],[-4,-3]])c.lineTo(...point);
      c.closePath();c.fill();c.stroke();c.restore();vehicleLabel(c,r,x,y,occupied);
    }
    if(mode==="observations"&&progress<1)map.requestPaint();
  }
  const imagery=new Map();
  let detail="",lastKey="",keys=[],automatic=true,raster=null,dirty=true;
  function basemap(){
    detail="";
    if(!automatic||sat||!map.satelliteTexture||map.camera.zoom<1.65||map.animation)return;
    const {longitude,latitude,zoom}=map.camera;
    let c=map.context;const flat=map.mode==="2d";
    const density=flat?map.flatX*360:map.radius*2*Math.PI*Math.max(.15,Math.cos(latitude*Math.PI/180));
    // Keep the request budget bounded on large and high-density displays.
    const z=Math.max(2,Math.min(18,Math.round(Math.log2(density/256)+.36))),n=2**z;
    const key=[longitude,latitude,zoom,z,map.mode,map.width,map.height].join("/");
    if(key!==lastKey){
      const visible=new Map(), cols=Math.max(12,Math.ceil(map.width/70)),rows=Math.max(10,Math.ceil(map.height/70));
      const sample=(lon,lat,dist)=>{
        if(Math.abs(lat)>85.05)return;
        const i=((Math.floor((lon+180)*n/360)%n)+n)%n;
        const j=Math.floor((1-Math.asinh(Math.tan(lat*Math.PI/180))/Math.PI)*n/2);
        const id=z+"/"+j+"/"+i;
        if(!visible.has(id)||visible.get(id).dist>dist)visible.set(id,{i,j,id,dist});
      };
      sample(longitude,latitude,0);
      if(map.inverse)for(let a=0;a<=cols;a++)for(let b=0;b<=rows;b++){
        const pt=map.inverse(map.width*a/cols,map.height*b/rows);
        if(pt)sample(...pt,(a/cols-.5)**2+(b/rows-.5)**2);
      }
      keys=[...visible.values()].sort((a,b)=>a.dist-b.dist).slice(0,100);
      lastKey=key;dirty=true;
    }
    if(map.paintDetail&&typeof document!=="undefined"){
      if(!raster)raster=document.createElement("canvas");
      if(!dirty){c.drawImage(raster,0,0);detail=raster.caption;return}
      if(raster.width!==map.width)raster.width=map.width;
      if(raster.height!==map.height)raster.height=map.height;
      c=raster.getContext("2d");c.clearRect(0,0,map.width,map.height);dirty=false;
    }
    let ready=0,failed=0;
    const point=(i,j)=>map.project(i/n*360-180,Math.atan(Math.sinh(Math.PI*(1-2*j/n)))*180/Math.PI);
    function tri(img,a,b,d,sx,sy,size,reverse){
      if(!a||!b||!d)return;
      const [x,y]=a,u=b[0]-x,v=b[1]-y,w=d[0]-x,h=d[1]-y;
      if(flat&&Math.max(Math.abs(u),Math.abs(w))>180*map.flatX)return;
      if(Math.abs(u*h-v*w)<.01)return;
      c.save();c.transform(u/size,v/size,w/size,h/size,x,y);
      c.beginPath();c.moveTo(-.6,-.6);c.lineTo(size+1.6,-.6);c.lineTo(-.6,size+1.6);c.closePath();c.clip();
      if(reverse){c.translate(size,size);c.scale(-1,-1)}
      c.drawImage(img,sx,sy,size,size,-.35,-.35,size+.7,size+.7);c.restore();
    }
    function mesh(img,i,j){
      const parts=flat?2:z<=5?8:z<=8?4:1,s=256/parts;
      let prev=Array.from({length:parts+1},(_,k)=>point(i+k/parts,j));
      for(let l=0;l<parts;l++){
        const next=Array.from({length:parts+1},(_,k)=>point(i+k/parts,j+(l+1)/parts));
        for(let k=0;k<parts;k++){
          tri(img,prev[k],prev[k+1],next[k],k*s,l*s,s,false);
          tri(img,next[k+1],next[k],prev[k+1],k*s,l*s,s,true);
        }
        prev=next;
      }
    }
    for(const {id,i,j} of keys){
      let img=imagery.get(id);
      if(img?.failed&&Date.now()-img.failed>60000)img=null;
      if(!img){
        img=new Image();img.onload=()=>{dirty=true;map.requestPaint()};
        img.onerror=()=>{img.failed=Date.now();dirty=true;map.requestPaint()};
        img.src="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/"+id;
      }
      imagery.delete(id);imagery.set(id,img);
      if(img.failed)failed++;
      if(img.naturalWidth){mesh(img,i,j);ready++}
    }
    while(imagery.size>180)imagery.delete(imagery.keys().next().value);
    detail=ready?"Esri · Maxar, Earthstar Geographics & GIS community"+(failed?" · partial coverage":""):
      failed?"Detail unavailable · NASA archive":keys.length?"Refining imagery…":"NASA archive · polar coverage";
    if(raster){raster.caption=detail;map.context.drawImage(raster,0,0)}
  }
  function vehicleLabel(c,r,x,y,occupied){
    if(map.camera.zoom<9)return;
    const key=Math.floor(x/100)+":"+Math.floor(y/25);
    if(occupied.has(key)&&r.id!==highlight)return;
    occupied.add(key);c.save();c.font="600 11px monospace";c.lineWidth=3;c.strokeStyle="#081018";
    c.textAlign="left";c.fillStyle="#fff";c.strokeText(r.label,x+11,y-6);c.fillText(r.label,x+11,y-6);c.restore();
  }
  async function provider(path,params){
    try{
      const csrf=document.querySelector('meta[name="atlas-csrf"]').content;
      const res=await fetch("/api/"+path,{method:"POST",body:new URLSearchParams({...params,csrf})});
      if(res.ok)return await res.json();
    }catch{}
    return {error:"Provider unavailable."};
  }
  function observation(r,air,source){
    active="observation";tray.hidden=false;highlight=r.id;
    const course=Number.isFinite(r.course)?Math.round(r.course)+"° "+["N","NE","E","SE","S","SW","W","NW"][Math.round(r.course/45)%8]:"unknown";
    tray.replaceChildren(el("strong","",(air?"✈  ":"⚓  ")+r.label),line(source+" · "+(r.at?new Date(r.at*1000).toISOString():"Simulated route")),
      line("Course "+course+" · "+(r.speed??"—")+" kn"+(r.altitude!=null?" · "+r.altitude.toLocaleString()+" ft":"")),
      line(r.y.toFixed(4)+"°, "+r.x.toFixed(4)+"°"));
    if(air&&r.at&&localApp){
      const box=el("div","route-result");box.append(line("Checking model and callsign route…"));tray.append(box);
      provider("aircraft",{hex:r.id,call:r.label}).then(d=>{
        box.replaceChildren(line(d.error||[d.airline,d.model].filter(Boolean).join(" · ")||"Model unavailable"),
          el("strong","",(d.origin||"Origin unknown")+" → "+(d.destination||"Destination unknown")),
          line("ADSBdb directory match only. The actual route may differ."));
      });
    }else if(r.at)tray.append(line(r.destination?"Declared destination · "+r.destination:"No route supplied by provider."));
    add("Detailed map",()=>{
      const center=[r.x,r.y];
      regionalMap(map.host,{name:r.label,center,rings:[[[r.x-.15,r.y-.1],[r.x+.15,r.y+.1]]],vehicle:r},{name:source,code:""},[],()=>{});
    });
    add("Traffic",()=>open("traffic"));add("Close",close);map.requestPaint();
  }
  function worldInspect(r){
    map.focus({coordinates:[r.x,r.y],name:r.label},{zoom:Math.max(map.camera.zoom,29),select:false});
    observation(r,r.type==="air",r.provider);
  }
  function briefMenu(){
    if(!country){add("Choose a country",()=>open("regions"));tray.append(line("Select a country outline or choose one from the list."));return}
    const {name,code}=country;
    tray.append(el("strong","",name+" · "+regions[code].length+" regions"));
    const reports=(map.data?.events||[]).filter(e=>e.classification!=="synthetic"&&inside(country,...e.coordinates));
    const observed=globalRows.filter(r=>r.at&&inside(country,r.x,r.y));
    tray.append(line(reports.length+" public replay markers · "+(mode==="observations"&&globalRows.length?observed.length+" sampled positions on land":"No current traffic assessment")));
    for(const r of reports.slice(0,4))add(r.name,()=>{close();map.selectFeature(r)});
    if(code==="CUB"){
      tray.append(el("strong","","Fuel shortages and essential services"),line("Separate case study outside replay · 21 Dec 2026 · UN Development Coordination Office"),line("Power cuts disrupted water delivery and food distribution. Over 2.3 million people experienced water interruptions longer than two weeks."),line("Planning question · How many people would remain outside the UN response target if delivery stalled?"));
      const output=line("");
      const slider=el("input");slider.type="range";slider.min="0";slider.max="200";slider.value="170";slider.setAttribute("aria-label","People reached in tens of thousands");
      slider.oninput=()=>{const n=Number(slider.value);output.textContent=(n*10000).toLocaleString("en-US")+" reached · "+(n/2).toFixed(1)+"% of 2M target · "+((200-n)*10000).toLocaleString("en-US")+" short. "+(n===170?"UN baseline.":"What-if only.")};
      slider.oninput();tray.append(slider,output);
      const link=el("a","","Read UN evidence ↗");link.href="https://un-dco.org/stories/inside-cubas-deepening-crisis-how-un-keeping-essential-services-alive";link.target="_blank";link.rel="noopener noreferrer";tray.append(link);
    }
    const seen=observed;
    if(seen.length){
      const aircraft=seen.filter(r=>r.type==="air"),speeds=aircraft.map(r=>r.speed).filter(Number.isFinite).sort((a,b)=>a-b);
      tray.append(line(aircraft.length+" airborne inside the boundary"+(speeds.length?" · median "+speeds[Math.floor(speeds.length/2)]+" kn":"")+". Offshore vessels are excluded."));
    }
    if(!localApp){tray.append(line("Open the Python workbench for current reporting."));return}
    countryDigest(code);
  }
  function countryDigest(code){
    const data=requests.get(code);
    add(data?.pending?"Checking reports…":data?.checked?"Refresh reports":"Check recent reports · 7 days",async()=>{
      if(requests.get(code)?.pending)return;
      const previous=requests.get(code);
      requests.set(code,{...previous,pending:true});open("brief");
      try{
        const csrf=document.querySelector('meta[name="atlas-csrf"]').content;
        const res=await fetch("/api/brief",{method:"POST",body:new URLSearchParams({code,csrf})});
        if(!res.ok)throw Error("Request failed");
        const incoming=await res.json();
        if(!incoming.rows)throw Error("Unavailable");
        if(previous?.rows&&incoming.checked>previous.checked){
          const seen=new Set(previous.rows.map(r=>r.url));
          incoming.additions=incoming.rows.filter(r=>!seen.has(r.url)).map(r=>r.url);
        }else if(previous?.checked===incoming.checked)incoming.additions=previous.additions;
        requests.set(code,incoming);
      }catch{requests.set(code,{...previous,status:"unavailable",error:"Country feed unavailable. Any sample below is from a previous check."})}
      if(active==="brief"&&country?.code===code)open("brief");
    });
    if(data?.error)tray.append(line(data.error));
    if(!data?.rows){
      if(!data?.pending)tray.append(line("Check English-language Google News RSS mentions separately from replay."));
      return;
    }
    const {rows,groups,checked}=data,stamp=t=>new Date(t*1000).toISOString().slice(0,16).replace("T"," ")+" UTC";
    const stale=data.error||Date.now()/1000-checked>=300;
    tray.append(line((stale?"Previous sample":data.status==="cached"?"Cached · 5 minute window":"Checked")+" · "+stamp(checked)));
    if(!groups.length){tray.append(line("No qualifying headlines in the sample. Coverage may be incomplete."));return}
    const counts=new Map();
    for(const g of groups)counts.set(g.topic,(counts.get(g.topic)||0)+1);
    const ranked=[...counts].sort((a,b)=>b[1]-a[1]);
    const pulse=groups.filter(g=>checked-rows[g.indices[0]].at<=86400).length;
    const publishers=new Set(rows.map(r=>r.source.toLowerCase())).size;
    tray.append(el("strong","",pulse+" headlines in the 24h before check"),
      line(groups.length+" distinct headlines · "+publishers+" publisher labels across 7 days. Google News RSS · English sample. Matching titles grouped. Mentions alone cannot verify events."));
    if(data.additions)tray.append(line(data.additions.length+" new source links since the previous sample."));
    if(data.summary){
      const {spikes,counts,leads}=data.summary;
      const sheet=el("details"),title=el("summary","","Briefing · "+leads.length+" leads");
      sheet.open=true;sheet.append(title,line("Extracted from headlines by recency and shared terms. Check the original before acting."));
      for(const i of leads){
        const r=rows[i],a=el("a","",r.title+" ↗");
        a.href=r.url;a.target="_blank";a.rel="noopener noreferrer";
        sheet.append(a,line(r.source+" · "+stamp(r.at)));
        if(r.first_seen){
          const elapsed=Math.max(0,Math.round(r.first_seen-r.at));
          sheet.append(line("First seen "+stamp(r.first_seen)+" · "+elapsed+"s after publication"));
        }
      }
      sheet.append(line("First seen is local to this server’s retained sample. Includes time before polling."));
      if(Object.keys(counts).length){
        sheet.append(el("strong","","Reporting shifts"),line("Last 24h / previous 24h at check. Topics may overlap."));
        for(const [topic,[a,b]] of Object.entries(counts))
          sheet.append(line(topic+" · "+a+" / "+b+(spikes.includes(topic)?" · increase flagged":"")));
        sheet.append(line("Flags require at least 3 headlines, twice the previous count and a rise of 2+. A capped feed can distort counts."));
        if(spikes.length>=2)sheet.append(line("Multiple topics rose. Check separate primary sources for a connection. None is established here."));
      }
      tray.append(sheet);
    }
    const filter=el("select");
    filter.setAttribute("aria-label","Filter reports by title keywords");
    filter.append(new Option("All topics · "+groups.length,""));
    for(const [topic,count] of ranked)filter.append(new Option(topic+" · "+count,topic));
    const list=el("div");
    function populate(){
      list.replaceChildren();
      for(const group of groups){
        if(filter.value&&group.topic!==filter.value)continue;
        const first=rows[group.indices[0]];
        const item=el("details"),summary=el("summary","",first.title);
        item.open=list.childElementCount===0;
        item.append(summary,line(group.topic+" · "+group.indices.length+" source link"+(group.indices.length===1?"":"s")));
        for(const index of group.indices){
          const r=rows[index],link=el("a","",(data.additions?.includes(r.url)?"New · ":"")+r.source+" ↗");
          link.href=r.url;link.target="_blank";link.rel="noopener noreferrer";
          item.append(link,line(stamp(r.at)));
        }
        list.append(item);
      }
    }
    filter.onchange=populate;populate();
    tray.append(filter,list);
  }
  function trafficMenu(){
    if(localApp){
      add("✈  Aircraft",()=>worldStart(false,["world"]));
      add("⚓  Ships",()=>{map.focus({name:"Finnish waters",coordinates:[24,60]},{zoom:12,select:false});worldStart(false,["baltic"])});
      add("Aircraft + ships",()=>worldStart(false));
      tray.append(line("OpenSky · global sample / Ships · Finnish AIS coverage. Select a marker for details."));
    }
    add("Play simulated air & sea routes",()=>worldStart(true));
    if(mode)add("Clear combined layer",()=>{clearWorld();open("traffic")});
    if(globalStatus)tray.append(line(globalStatus));
    if(mode==="observations"&&globalRows.length){
      const search=el("input"),matches=el("div","traffic-results");
      search.type="search";search.placeholder="Find callsign or vessel ID";search.setAttribute("aria-label",search.placeholder);
      search.oninput=()=>{
        const term=search.value.trim().toUpperCase();matches.replaceChildren();
        if(!term)return;
        for(const r of globalRows.filter(r=>(r.label+" "+r.id).toUpperCase().includes(term)).slice(0,10))
          matches.append(makeButton(r.label+" · "+r.provider,()=>worldInspect(r)));
        if(!matches.childElementCount)matches.append(line("No match in this sample."));
      };
      tray.append(search,matches);
      const visible=globalRows.filter(r=>{const a=map.project(r.x,r.y);return a&&a[0]>=0&&a[1]>=0&&a[0]<=map.width&&a[1]<=map.height});
      const ships=visible.filter(r=>r.type==="sea");
      tray.append(line("In view · "+(visible.length-ships.length)+" aircraft / "+ships.length+" AIS contacts. "+ships.filter(r=>r.speed!=null&&r.speed<1).length+" contacts below 1 kn. Slow movement alone does not establish congestion."));
      add("Focus Finnish AIS coverage",()=>{map.focus({name:"Baltic",coordinates:[24,60]},{zoom:8,select:false});close()});
    }
    tray.append(line("Amber aircraft · teal ships. Combined mode samples OpenSky globally and Fintraffic AIS in Finnish waters every 90 seconds. Overlapping symbols thin at low zoom. Fintraffic / Digitraffic · CC BY 4.0."));
    tray.append(line("Current observations · separate from historical replay. Center the map on an airport or harbor. Each request covers ±2° longitude and ±1.5° latitude."));
    const hubs=[["Havana harbor",-82.34,23.13],["Helsinki harbor",24.96,60.15],["Phoenix Sky Harbor",-112.011,33.435],["New York JFK",-73.778,40.641],["Lisbon airport",-9.135,38.775],["Rotterdam port",4.18,51.95],["Los Angeles port",-118.27,33.73],["Singapore Strait",103.8,1.21]];
    menu("Jump to airport or port",hubs.map(([name],i)=>[String(i),name]),i=>{
      const [name,x,y]=hubs[i];
      stop();map.reset(true);map.focus({name,coordinates:[x,y]},{zoom:22,select:false});
      status="Centering on "+name+". Choose a feed to sample here.";open("traffic");
    });
    const local=localApp;
    add("Aircraft near map center",()=>start("air"));
    if(local){
      add("Ship scan · 10 NM · metered",()=>{
        if(confirm("Run one Datalastic scan at this map center? A configured account may be charged per result."))start("port")
      });
      if(Date.now()<Date.UTC(2027,0,1))add("Legacy AISStream · ends Dec 31",()=>start("sea"));
      tray.append(line("Area feeds update every 60 seconds while visible. Metered scans run once. Arrows indicate reported course, never a predicted route."));
      if(kind)add("Stop and clear",()=>{stop();open("traffic")});
      if(status)tray.append(line(status));
      for(const r of tracks){
        add(r.label+" · "+(r.speed==null?"—":r.speed+" kn")+" · "+(r.course==null?"—":Math.round(r.course)+"°"),()=>inspect(r));
      }
    }else{
      tray.append(line("Browser access to OpenSky may be restricted. Use the full app for AIS and server access."));
      if(kind)add("Stop and clear",()=>{stop();open("traffic")});
      if(status)tray.append(line(status));
    }
  }
  let status="",generation=0,anchor,observed=0;
  function stop(){paths.clear();generation++;clearInterval(timer);tracks=[];kind="";status="";highlight=null;loading=false;map.requestPaint()}
  function start(feed){
    clearWorld();stop();kind=feed;
    const center=map.animation?.to||map.camera;
    anchor={lat:center.latitude,lon:center.longitude};
    map.focus({name:"Traffic area",coordinates:[anchor.lon,anchor.lat]},{zoom:map.mode==="3d"?25:42,select:false});
    sample();if(feed==="port")return;timer=setInterval(()=>{if(!document.hidden&&map.stage.clientWidth)sample()},60000);
  }
  async function sample(){
    if(loading)return;
    loading=true;const serial=generation;
    status="Sampling "+(kind==="air"?"OpenSky":kind==="port"?"Datalastic":"AISStream")+"…";
    if(active==="traffic")open("traffic");
    try{
      const csrf=document.querySelector('meta[name="atlas-csrf"]')?.content;
      let data;
      if(!csrf){
        const url=new URL("https://opensky-network.org/api/states/all");
        url.search=new URLSearchParams({lamin:Math.max(-90,anchor.lat-1.5),lamax:Math.min(90,anchor.lat+1.5),lomin:Math.max(-180,anchor.lon-2),lomax:Math.min(180,anchor.lon+2)});
        const resp=await fetch(url,{signal:AbortSignal.timeout(11000),credentials:"omit"});
        if(!resp.ok)throw Error("OpenSky unavailable. Try the full app.");
        const payload=await resp.json(),now=Date.now()/1000;
        data={at:now,rows:(payload.states||[]).filter(a=>!a[8]&&Number.isFinite(a[5])&&Number.isFinite(a[6])&&a[3]>now-180&&a[3]<=now+10).slice(0,350).map(a=>({id:a[0],label:a[1]?.trim()||a[0],x:a[5],y:a[6],at:a[3],course:a[10],speed:a[9]==null?null:Math.round(a[9]*1.94384)}))};
      }else{
      const res=await fetch("/api/traffic",{method:"POST",body:new URLSearchParams({kind,...anchor,csrf})});
      data=await res.json();
      }
      if(generation!==serial)return;
      if(data.error)throw Error(data.error);
      tracks=data.rows;observed=data.at;
      const current=new Set(tracks.map(r=>r.id));
      for(const id of paths.keys())if(!current.has(id))paths.delete(id);
      for(const r of tracks){
        const trail=paths.get(r.id)||[];
        if(!trail.length||trail.at(-1).at<r.at)trail.push(r);
        paths.set(r.id,trail.slice(-10));
      }
      status=tracks.length+" positions · "+new Date(observed*1000).toISOString().slice(11,19)+" UTC. Reselect feed to move the area.";
    }catch(e){
      if(generation!==serial)return;
      stop();status=e.message||"Feed unavailable";
    }
    loading=false;map.requestPaint();if(active==="traffic")open("traffic");
  }
  function inspect(r){
    highlight=r.id;map.focus({coordinates:[r.x,r.y],name:r.label},{zoom:Math.max(24,map.camera.zoom),select:false});
    observation(r,kind==="air",kind==="air"?"OpenSky":kind==="port"?"Datalastic":"AISStream");
  }
  function draw(){
    select(map.selected);
    const c=map.context,labels=[],occupied=new Set();
    c.save();
    if(sat)labels.push("Terra MODIS · partial overlay · "+sat.date);
    if(cam){
      const a=map.project(...cam);
      if(a){c.save();c.beginPath();c.arc(...a,7,0,Math.PI*2);c.fillStyle="#112637";c.fill();c.strokeStyle="#95f4ff";c.lineWidth=2;c.stroke();c.fillStyle="white";c.font="600 12px system-ui";c.fillText(cam[0]===-121.735?"Paradise · NPS":"Road camera",a[0]+12,a[1]);c.restore()}
    }
    if(country&&map.layers.boundaries){
      const used=[];
      for(const row of regions[country.code]){
        c.beginPath();
        for(const ring of row.rings){
          let prev;
          for(const p of ring){
            const a=map.project(...p);
            if(a){if(!prev||Math.abs(a[0]-prev[0])>map.width*.8)c.moveTo(...a);else c.lineTo(...a)}
            prev=a;
          }
        }
        c.strokeStyle=row===division?"#ffcb80":map.theme==="light"&&!sat?"#314658aa":"#d6edff99";
        c.lineWidth=row===division?2:.8;c.stroke();
        if(row===division){c.fillStyle="#e6b36736";c.fill("evenodd")}
      }
      for(const row of regions[country.code]){
        const a=map.project(...row.center);
        if(!a||a[0]<0||a[1]<0||a[0]>map.width||a[1]>map.height)continue;
        if(row!==division&&used.some(p=>Math.abs(p[0]-a[0])<80&&Math.abs(p[1]-a[1])<19))continue;
        used.push(a);c.font="500 11px system-ui";c.textAlign="center";c.strokeStyle="#16212bd9";c.lineWidth=3;c.strokeText(row.name,...a);
        c.fillStyle=row===division?"#ffce83":"#f2f5f8";c.fillText(row.name,...a);
      }
      if(division)labels.push(division.name);
    }
    if(kind)labels.push((kind==="air"?"OpenSky":kind==="port"?"Datalastic":"AISStream")+" · "+(!loading&&Date.now()/1000-observed>120?"Stale · ":"")+(loading?"sampling":tracks.length+" at "+new Date(observed*1000).toISOString().slice(11,19)+" UTC"));
    for(const r of tracks){
      const a=map.project(r.x,r.y);if(!a)continue;
      const trail=paths.get(r.id)||[];
      c.beginPath();
      for(const p of trail){const point=map.project(p.x,p.y);if(point)c.lineTo(...point)}
      c.strokeStyle=kind==="air"?"#ffce8099":"#61e3ca99";c.lineWidth=1.6;c.stroke();
      c.save();c.translate(...a);c.rotate((r.course||0)*Math.PI/180);
      c.fillStyle=r.id===highlight?"white":kind==="air"?"#ffce80":"#61e3ca";c.strokeStyle="#101722";c.lineWidth=1.4;
      c.beginPath();if(r.course==null)c.arc(0,0,4,0,Math.PI*2);
      else if(kind==="air"){for(const pt of [[0,-11],[2,-3],[9,2],[9,4],[1,2],[1,6],[4,8],[-4,8],[-1,6],[-1,2],[-9,4],[-9,2],[-2,-3]])c.lineTo(...pt);c.closePath()}
      else{c.moveTo(0,-9);c.lineTo(5,-3);c.lineTo(4,7);c.lineTo(-4,7);c.lineTo(-5,-3);c.closePath()}
      c.fill();c.stroke();c.restore();vehicleLabel(c,r,...a,occupied);
    }
    if(map.satelliteTexture)labels.push(detail||"NASA Blue Marble · archival");
    if(mode){worldDraw(c);labels.push(mode==="exercise"?"SIMULATION · illustrative routes":globalStatus)}
    const title=labels.join("  /  ");if(caption.textContent!==title)caption.textContent=title;c.restore();
  }
  function pick(event){
    const [x,y]=map.pointAt(event);
    const pin=cam&&map.project(...cam);if(pin&&Math.hypot(x-pin[0],y-pin[1])<12){open("cams");return true}
    let nearest=null,best=11;
    for(const p of hits.values()){
      const distance=Math.hypot(x-p.x,y-p.y);
      if(distance<best){best=distance;nearest=p.r}
    }
    if(nearest){worldInspect(nearest);return true}
    for(const r of tracks){const a=map.project(r.x,r.y);if(a&&Math.hypot(a[0]-x,a[1]-y)<10){inspect(r);return true}}
    const pt=map.inverse(x,y);
    if(!pt||!country||!map.layers.boundaries||map.hitAt(event))return false;
    const row=regions[country.code].find(r=>inside(r,...pt));
    if(!row)return false;
    focus(row);return true;
  }
  const areaNames=new Map(countries.map(c=>[c.code,c.name]));
  function subdivisions(query){
    const found=[];
    for(const [code,rows] of Object.entries(regions)){
      const hint=areaNames.get(code)||outlying[code]||code;
      rows.forEach((row,index)=>{
        if(row.name.toLowerCase().includes(query))found.push({name:"pin",label:row.name,hint:hint+" · regional map",kind:"subdivision",id:code+":"+index});
      });
    }
    return found;
  }
  function explore(code,index){
    const row=regions[code]?.[index];
    if(!row)return;
    const geo=countries.find(c=>c.code===code);
    if(geo){
      const item={id:geo.name.normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase().replace(/[^a-z0-9]+/g,"-").replace(/^-|-$/g,""),kind:"country",coordinates:geo.label,code,name:geo.name};
      map.selectFeature(item,fit(geo));select(item);
      if(country?.code===code){focus(row);return}
    }
    close();map.stopTour();
    map.focus({coordinates:row.center,name:row.name},{zoom:fit(row),select:false});
    regionalMap(map.host,row,{code,name:outlying[code]||geo?.name||code},[],()=>{});
  }
  return {subdivisions,explore,basemap,draw,pick,stop(){stop();clearWorld()},close,brief(){open("brief")}};
}
