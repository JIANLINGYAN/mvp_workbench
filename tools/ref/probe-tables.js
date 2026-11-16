const fs=require("fs"),path=require("path");
function makeEl(){const e={style:{},dataset:{},classList:{add(){},remove(){},toggle(){},contains(){return false}},children:[],innerHTML:"",textContent:"",appendChild(c){return c},removeChild(){},remove(){},insertBefore(c){return c},setAttribute(){},getAttribute(){return null},removeAttribute(){},addEventListener(){},removeEventListener(){},focus(){},blur(){},getBoundingClientRect(){return{left:0,top:0,width:160,height:128}},querySelector(){return makeEl()},querySelectorAll(){return[]},getContext(){return{clearRect(){},fillRect(){},beginPath(){},moveTo(){},lineTo(){},stroke(){},arc(){},fill(){},measureText(t){return{width:String(t).length*7}},save(){},restore(){},translate(){},scale(){},setTransform(){},font:""}},offsetWidth:160,offsetHeight:128,clientWidth:160,clientHeight:128,value:"",checked:false,disabled:false};return e}
global.document={getElementById(){return makeEl()},querySelector(){return makeEl()},querySelectorAll(){return[]},createElement(){return makeEl()},createElementNS(){return makeEl()},addEventListener(){},body:makeEl(),documentElement:makeEl(),head:makeEl(),cookie:""};
global.window=global;global.navigator={userAgent:"node"};global.requestAnimationFrame=()=>0;global.cancelAnimationFrame=()=>{};
global.setInterval=()=>0;global.clearInterval=()=>{};global.setTimeout=(f)=>0;global.clearTimeout=()=>{};
global.performance={now:()=>0};global.addEventListener=()=>{};global.matchMedia=()=>({matches:false,addEventListener(){}});global.localStorage={getItem(){return null},setItem(){},removeItem(){}};
const code=fs.readFileSync(path.join(process.cwd(),"_ref_app.js"),"utf8");
const wrapped=code+"\n;module.exports={MASTER_DB,CH_NAMES,PAGE_LIST,PAGES,UI,S,enterPage,openPopup,hintFor,fmtDb,SYM_RIGHT};";
const mod={exports:{}};new Function("module","exports","require",wrapped)(mod,mod.exports,require);
const A=mod.exports;
console.log("MASTER_DB:", JSON.stringify(A.MASTER_DB));
console.log("CH_NAMES:", JSON.stringify(A.CH_NAMES));
console.log("fmtDb(MASTER_DB[32]):", A.fmtDb(A.MASTER_DB[32]));
