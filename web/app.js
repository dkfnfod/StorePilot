const $=id=>document.getElementById(id)
const sessions=new Map()
let role,headers={},cid,epoch=0,blocked=false,working=false
function controls(){
 document.querySelectorAll("button,input").forEach(el=>{
  el.disabled=working||(blocked&&!!el.closest("#tips,form"))
 })
}
// 等待人工审批时 SSE 已结束。只回读已有运行，不重新发送问题。
async function watch(id,version,out){
 if(version!==epoch)return
 blocked=true;controls()
 try{
 while(version===epoch){
 const run=await api("runs/"+id)
 if(version!==epoch)return
 if(!["queued","running","waiting"].includes(run.status)){
 out.textContent=run.answer
 blocked=false;controls()
 await refresh()
 return
 }
 if(run.status==="waiting"){
 const apps=await api("replenishments")
 if(version!==epoch)return
 const decision=apps.find(a=>a.run===id)?.status
 out.textContent=decision==="approved"?"已审批，正在同步":decision==="rejected"?"已拒绝，正在同步":run.answer
 }
 await new Promise(resolve=>setTimeout(resolve,1200))
 }
 }catch(e){if(version===epoch)warn(e)}
}
function add(parent,text,tag='p'){
 const el=document.createElement(tag);el.textContent=text;parent.append(el);return el
}
async function api(path,body,key=crypto.randomUUID()){
 const res=await fetch('/api/v1/'+path,{method:body?'POST':'GET',headers:{...headers,'Content-Type':'application/json','Idempotency-Key':key},body:JSON.stringify(body)})
 const data=await res.json()
 if(!res.ok)throw Error(data.message+' · '+data.request_id)
 return data
}
function warn(e){$('error').textContent=e.message}
async function login(login){
 epoch++; cid=null; blocked=false
 for(const id of ['chat','orders','log','error'])$(id).replaceChildren()
 const {token}=await api('auth',{login,password:'pilot-demo'})
 headers={Authorization:'Bearer '+token,'X-Store':login=='other'?'B':'A'}
 const m=(await api('me')).stores[0]
 const mode=(await (await fetch('/health')).json()).mode
 $('scope').textContent=mode==="offline"?"离线演示支持单款库存、销量、缺货排行、补货制度与申请。多尺码请分开询问。":"真实模型模式 · 采购结果以服务端回执为准"
 $('who').textContent=m.store+' 店 · '+(m.role=='manager'?'店长':'店员')+' · '+mode
 cid=sessions.get(login)||(await api('conversations',{})).conversation_id; sessions.set(login,cid)
 for(const run of (await api("conversations/"+cid)).runs){add($("chat"),run.q);const out=add($("chat"),run.answer)
 if(["queued","running","waiting"].includes(run.status))watch(run.id,epoch,out)
 }
 role=m.role;await refresh()
}
async function listen(id,version){
 let last=0
 const out=add($('chat'),'')
 for(let attempt=0;attempt<4;attempt++){
 try{
 const r=await fetch('/api/v1/runs/'+id+'/events',{headers:{...headers,'Last-Event-ID':String(last)}})
 if(!r.ok)throw Error('请重新登录')
 let buf=''
 for await(const part of r.body.pipeThrough(new TextDecoderStream())){
 if(version!==epoch)return
 buf+=part
 const chunks=buf.split('\n\n');buf=chunks.pop()
 for(const chunk of chunks){
 const e=JSON.parse(chunk.split('data: ')[1]);last=e.id
 if(e.kind=='delta')out.textContent+=e.data.text
 else{
 const d=add($('log'),'','details');add(d,e.kind+' '+(e.data.name||''),'summary');add(d,JSON.stringify(e.data,null,2),'pre')
 }
 $('chat').scrollTop=$('chat').scrollHeight
 if(["failed","cancelled"].includes(e.kind))out.textContent=(await api("runs/"+id)).answer
 if(e.kind==='waiting')watch(id,version,out)
 if(['done','waiting','failed','cancelled'].includes(e.kind))return
 }
 }
 }catch(e){if(attempt===3)throw e}
 }
}
async function busy(action){
 if(working)return
 working=true;controls()
 try{await action()}catch(e){warn(e)}finally{working=false;controls()}
}
async function ask(text,preview_id){
 if(blocked)return
 if(!cid)throw Error('请先选择演示身份')
 const version=epoch
 $('error').replaceChildren()
 const run=await api('conversations/'+cid+'/messages',{text,preview_id})
 if(version!==epoch)return
 add($('chat'),text)
 await listen(run.run_id,version)
 if(version===epoch)await refresh()
}
$('users').onclick=e=>{if(e.target.dataset.user)busy(()=>login(e.target.dataset.user))}
$('tips').onclick=e=>{if(e.target.tagName=='BUTTON')busy(()=>ask(e.target.textContent))}
document.querySelector('form').onsubmit=e=>{e.preventDefault();busy(()=>ask($('q').value));$('q').value=''}
async function refresh(){
 const v=epoch
 const {choices}=await api('conversations/'+cid)
 const apps=await api('replenishments'),orders=await api('purchase-orders')
 if(v!==epoch)return
 const root=$('orders');root.replaceChildren()
 add(root,'03　审批与采购','small')
 add(root,'刷新','button').onclick=()=>refresh().catch(warn)
 for(const x of choices){
 const label=x.sku+' × '+x.qty+' · 商品 r'+x.rev+' · 制度 v'+x.version+' r'+x.rule_rev
 add(root,'预览 '+x.preview_id)
 add(root,'确认提交 '+label,'button').onclick=()=>busy(()=>ask('确认提交',x.preview_id))
 }
 for(const a of apps){
 const s=a.snapshot
 add(root,s.sku+' × '+s.qty+' · '+a.status+' · '+a.owner)
 add(root,s.citation.text+' v'+s.citation.version)
 if(a.status==='pending'&&a.run&&a.owner==='clerk'&&role==='clerk'){
 add(root,'取消申请','button').onclick=()=>busy(async()=>{await api('runs/'+a.run+'/cancel',{});await refresh()})
 }
 if(role==='manager'&&a.status==='pending'){
 for(const approve of [true,false]){
 const key=crypto.randomUUID()
 add(root,approve?'批准':'拒绝','button').onclick=()=>api('replenishments/'+a.id+'/decision',{approve,version:a.version},key).then(refresh).catch(warn)
 }
 }
 }
 for(const o of orders)add(root,'内部单 '+o.id.slice(0,8)+' · '+o.sku+' 在途 +'+o.qty)
}
