// Deterministic DOM test. Playwright covers the browser and the service.
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
class Node {
  constructor(){this.children=[];this.classList={add(){},remove(){}}}
  append(n){this.children.push(n)}
  replaceChildren(){this.children=[]}
  setAttribute(){}
  getContext(){return {}}
  focus(){}
  showModal(){this.open=true}
  close(){this.open=false}
}
const nodes={};
const document={getElementById:id=>nodes[id]??=new Node(),createElement:()=>new Node()};
const ctx=vm.createContext({document,window:{addEventListener(){}},location:{pathname:"/"},URL,AbortSignal,
 fetch:async()=>({ok:true,json:async()=>({user:null,doctors:[],medicines:[]})})});
vm.runInContext(fs.readFileSync("web/app.js","utf8"),ctx);
vm.runInContext('items=[{page:1,status:"unreadable",fields:{},raw_text:"<script>"}];cards();details(items[0],0)',ctx);
assert.equal(nodes.cards.children[0].children[1].textContent,"Review region 1");
assert.equal(nodes.detail.open,true);
assert.equal(nodes.facts.children[0].children[1].textContent,"<script>");
vm.runInContext('items[0].candidate="Test";items[0].information={uses:"Stored description"};cards()',ctx);
assert.equal(nodes.cards.children[0].children.at(-1).textContent,"Stored description");
console.log("Card and uncertainty checks passed");
