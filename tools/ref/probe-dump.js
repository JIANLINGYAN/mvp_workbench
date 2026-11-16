const fs=require("fs"),path=require("path");
function makeEl(){const e={style:{},dataset:{},classList:{add(){},remove(){},toggle(){},contains(){return false}},children:[],innerHTML:"",textContent:"",appendChild(c){return c},removeChild(){},remove(){},insertBefore(c){return c},setAttribute(){},getAttribute(){return null},removeAttribute(){},addEventListener(){},removeEventListener(){},focus(){},blur(){},getBoundingClientRect(){return{left:0,top:0,width:160,height:128}},querySelector(){return makeEl()},querySelectorAll(){return[]},getContext(){return{clearRect(){},fillRect(){},beginPath(){},moveTo(){},lineTo(){},stroke(){},arc(){},fill(){},measureText(t){return {width:String(t).length*7}},save(){},restore(){},translate(){},scale(){},setTransform(){},font:""}},offsetWidth:160,offsetHeight:128,clientWidth:160,clientHeight:128,value:"",checked:false,disabled:false};return e}
global.document={getElementById(){return makeEl()},querySelector(){return makeEl()},querySelectorAll(){return[]},createElement(){return makeEl()},createElementNS(){return makeEl()},addEventListener(){},body:makeEl(),documentElement:makeEl(),head:makeEl(),cookie:""};
global.window=global;global.navigator={userAgent:"node"};
global.requestAnimationFrame=()=>0;global.cancelAnimationFrame=()=>{};
global.setInterval=()=>0;global.clearInterval=()=>{};global.setTimeout=(f)=>0;global.clearTimeout=()=>{};
global.performance={now:()=>0};global.addEventListener=()=>{};
global.matchMedia=()=>({matches:false,addEventListener(){}});
global.localStorage={getItem(){return null},setItem(){},removeItem(){}};
const code=fs.readFileSync(path.join(process.cwd(),"_ref_app.js"),"utf8");
const wrapped=code+"\n;module.exports={PAGES,PAGE_LIST,UI,S,enterPage,render,onClick,onRotate,onBack,hintFor,currentItems,openPopup,closePopup,fmtDb,onOff,SYM_RIGHT};";
const mod={exports:{}};
new Function("module","exports","require",wrapped)(mod,mod.exports,require);
const A=mod.exports;
for (const id of ["startup","mainMenu","input","channelVolume","lock","eqTone"]){
  A.enterPage(id,{});
  const html=A.PAGES[id].render();
  console.log("\n===== "+id+" | hint: "+A.hintFor()+" | items: "+(A.PAGES[id].items?JSON.stringify(A.PAGES[id].items().slice(0,6)):"-"));
  console.log(html.slice(0,700).replace(/\s+/g," "));
}
A.openPopup("popupBTAudio",{});
console.log("\n===== popupBTAudio | hint: "+A.hintFor()+" =====");
console.log(A.PAGES.popupBTAudio.render().slice(0,600).replace(/\s+/g," "));
