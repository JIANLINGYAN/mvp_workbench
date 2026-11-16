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
const wrapped=code+"\n;module.exports={PAGES,PAGE_LIST,UI,S,enterPage,onBack,openPopup};";
const mod={exports:{}};new Function("module","exports","require",wrapped)(mod,mod.exports,require);
const A=mod.exports;
const spec=JSON.parse(fs.readFileSync("_tymphany_spec.json","utf8"));
const back={};
for(const p of spec){
  A.UI.popup=null;A.UI.page=p.id;A.UI.focus=0;A.UI.editing=false;
  const before=A.UI.page;
  try{ A.onBack(); }catch(e){}
  back[p.id]= A.UI.page!==before ? A.UI.page : (A.UI.popup?("popup:"+A.UI.popup):"");
}
fs.writeFileSync("_tymphany_back.json",JSON.stringify(back,null,1));
const nonEmpty=Object.entries(back).filter(([k,v])=>v);
console.log("pages with a back target:",nonEmpty.length,"of",spec.length);
console.log(nonEmpty.slice(0,12).map(([k,v])=>k+" -> "+v).join("\n"));
