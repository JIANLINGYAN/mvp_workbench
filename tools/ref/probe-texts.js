const fs=require("fs"),path=require("path");
function makeEl(){const e={style:{},dataset:{},classList:{add(){},remove(){},toggle(){},contains(){return false}},children:[],innerHTML:"",textContent:"",appendChild(c){return c},removeChild(){},remove(){},insertBefore(c){return c},setAttribute(){},getAttribute(){return null},removeAttribute(){},addEventListener(){},removeEventListener(){},focus(){},blur(){},getBoundingClientRect(){return{left:0,top:0,width:160,height:128}},querySelector(){return makeEl()},querySelectorAll(){return[]},getContext(){return{clearRect(){},fillRect(){},beginPath(){},moveTo(){},lineTo(){},stroke(){},arc(){},fill(){},measureText(t){return{width:String(t).length*7}},save(){},restore(){},translate(){},scale(){},setTransform(){},font:""}},offsetWidth:160,offsetHeight:128,clientWidth:160,clientHeight:128,value:"",checked:false,disabled:false};return e}
global.document={getElementById(){return makeEl()},querySelector(){return makeEl()},querySelectorAll(){return[]},createElement(){return makeEl()},createElementNS(){return makeEl()},addEventListener(){},body:makeEl(),documentElement:makeEl(),head:makeEl(),cookie:""};
global.window=global;global.navigator={userAgent:"node"};
global.requestAnimationFrame=()=>0;global.cancelAnimationFrame=()=>{};
global.setInterval=()=>0;global.clearInterval=()=>{};global.setTimeout=(f)=>0;global.clearTimeout=()=>{};
global.performance={now:()=>0};global.addEventListener=()=>{};
global.matchMedia=()=>({matches:false,addEventListener(){}});
global.localStorage={getItem(){return null},setItem(){},removeItem(){}};
const code=fs.readFileSync(path.join(process.cwd(),"_ref_app.js"),"utf8");
const wrapped=code+"\n;module.exports={PAGES,PAGE_LIST,UI,S,enterPage,openPopup,closePopup,hintFor};";
const mod={exports:{}};new Function("module","exports","require",wrapped)(mod,mod.exports,require);
const A=mod.exports;
function texts(html){const out=[];const re=/<div class="([^"]+)"[^>]*>([\s\S]*?)<\/div>/g;let m;
  while((m=re.exec(html))){const cls=m[1],inner=m[2].replace(/<[^>]+>/g," ").replace(/\s+/g," ").trim();if(inner)out.push(cls+" => "+inner);}return out;}
const special=["startup","channelVolume","lock","soundcheck","soundcheckSum","knobSnake"];
for(const id of special){A.UI.popup=null;A.UI.page=id;if(typeof A.PAGES[id].onEnter==="function")try{A.PAGES[id].onEnter({});}catch(e){}
  console.log("\n### "+id+" | hint: "+A.hintFor());
  texts(A.PAGES[id].render()).slice(0,14).forEach(t=>console.log("   "+t));}
console.log("\n### POPUP TITLES");
for(const id of A.PAGE_LIST.map(p=>p.id).filter(i=>i.startsWith("popup"))){
  A.UI.page="mainMenu";A.UI.popup=null;
  try{A.openPopup(id,{});}catch(e){console.log(id,"ERR",e.message);continue;}
  const t=texts(A.PAGES[id].render()).filter(s=>/popup-title|pin-|title|detect/.test(s));
  console.log("  "+id+" :: "+(t.join(" | ")||"(no text)"));
}
