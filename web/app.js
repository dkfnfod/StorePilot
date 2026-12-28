const $=id=>document.getElementById(id)
const sessions=new Map()
let role,headers={},cid,epoch=0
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
 epoch++; cid=null
 for(const id of ['chat','orders','log','error'])$(id).replaceChildren()
 const {token}=await api('auth',{login,password:'pilot-demo'})
 headers={Authorization:'Bearer '+token,'X-Store':login=='other'?'B':'A'}
 const m=(await api('me')).stores[0]
 $('who').textContent=m.store+' 店 · '+(m.role=='manager'?'店长':'店员')+' · '+(await (await fetch('/health')).json()).mode
 cid=sessions.get(login)||(await api('conversations',{})).conversation_id; sessions.set(login,cid)
 for(const run of (await api("conversations/"+cid)).runs){add($("chat"),run.q);add($("chat"),run.answer)}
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
 if(['done','waiting','failed','cancelled'].includes(e.kind))return
 }
 }
 }catch(e){if(attempt===3)throw e}
 }
}
async function busy(action){
 const controls=[...document.querySelectorAll('button,input')]
 if(controls.some(c=>c.disabled))return
 controls.forEach(c=>c.disabled=true)
 try{await action()}catch(e){warn(e)}finally{controls.forEach(c=>c.disabled=false)}
}
async function ask(text){
 if(!cid)throw Error('请先选择演示身份')
 const version=epoch
 $('error').replaceChildren()
 const run=await api('conversations/'+cid+'/messages',{text})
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
 const apps=await api('replenishments'),orders=await api('purchase-orders')
 if(v!==epoch)return
 const root=$('orders');root.replaceChildren()
 add(root,'03　审批与采购','small')
 add(root,'刷新','button').onclick=()=>refresh().catch(warn)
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
