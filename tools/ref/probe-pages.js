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
const wrapped=code+"\n;module.exports={PAGES,PAGE_LIST,UI,S,enterPage,render,onClick,onRotate,onBack,hintFor,currentItems,saveCurrentFocus,focusClearAll,fmtDb,onOff};";
const mod={exports:{}};new Function("module","exports","require",wrapped)(mod,mod.exports,require);
const A=mod.exports;

const titles={}; const pageList=A.PAGE_LIST.map(p=>p.id);
function titleOf(rec){const t=rec.title; if(!t) return {super:"",sub:""}; if(typeof t==="string") return {super:t,sub:""}; return {super:t.super||"",sub:t.sub||""};}

const out=[];
for (const id of pageList.concat(["knobSnake"])) {
  const rec=A.PAGES[id]; if(!rec) continue;
  let items=[],hint="",error=null;
  try { A.UI.popup=null; A.UI.page=id; A.UI.focus=0; A.UI.editing=false;
        if (typeof rec.onEnter==="function") rec.onEnter({});
        if (typeof rec.items==="function") items=(rec.items()||[]).map(it=>({
            left: String(it.left==null?"":it.left),
            right: String(it.right==null?"":it.right),
            symbol: !!it.symbol, disabled: !!it.disabled,
            hasAction: typeof it.action==="function", go: it.go||null }));
        hint=typeof rec.hint==="function" ? String(rec.hint()) : "";
  } catch(e){ error=e.message; }
  out.push({ id, type: rec.type||"", kind: rec.hint?"":"" , title: titleOf(rec), hint, items, error,
             backPage: rec.backPage||"", defaultFocus: (typeof rec.defaultFocus==="number"?rec.defaultFocus:0),
             rowHeight: rec.rowHeight||null, visible: rec.visible||null });
}
fs.writeFileSync("_tymphany_spec.json", JSON.stringify(out,null,1));
console.log("pages dumped:", out.length, "with items:", out.filter(p=>p.items.length).length, "errors:", out.filter(p=>p.error).length);
out.filter(p=>p.error).slice(0,5).forEach(p=>console.log("  ERR",p.id,p.error));
console.log("sample:", JSON.stringify(out.find(p=>p.id==="mainMenu"),null,1).slice(0,600));
