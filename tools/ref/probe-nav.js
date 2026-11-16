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
const wrapped=code+"\n;module.exports={PAGES,PAGE_LIST,UI,S,enterPage,onClick,onRotate,onBack,currentItems};";
const mod={exports:{}};new Function("module","exports","require",wrapped)(mod,mod.exports,require);
const A=mod.exports;
const spec=JSON.parse(fs.readFileSync("_tymphany_spec.json","utf8"));

function resetTo(id){ A.UI.popup=null; A.UI.popupData=null; A.UI.editing=false; A.UI.page=id; A.UI.focus=0; A.UI.listScroll=0; A.UI.yes=true; }

const nav={};
for (const p of spec){
  if (!p.items.length) continue;
  const targets=[];
  for (let i=0;i<p.items.length;i++){
    resetTo(p.id); A.UI.focus=i;
    let before={page:A.UI.page,popup:A.UI.popup,editing:A.UI.editing};
    let res={};
    try { A.onClick(); } catch(e){ res={err:e.message}; }
    const after={page:A.UI.page,popup:A.UI.popup,editing:A.UI.editing};
    targets.push({
      i,
      page: after.page!==before.page ? after.page : "",
      popup: after.popup!==before.popup ? after.popup : "",
      editing: after.editing!==before.editing ? true : false,
      err: res.err||""
    });
  }
  nav[p.id]=targets;
}
fs.writeFileSync("_tymphany_nav.json", JSON.stringify(nav,null,1));
const withPage=Object.values(nav).flat().filter(t=>t.page).length;
const withPopup=Object.values(nav).flat().filter(t=>t.popup).length;
const withEdit=Object.values(nav).flat().filter(t=>t.editing).length;
console.log("rows probed:", Object.values(nav).flat().length, "-> page:",withPage,"popup:",withPopup,"edit:",withEdit);
console.log("sample input:", JSON.stringify(nav.input));
console.log("sample eqTone:", JSON.stringify(nav.eqTone));
