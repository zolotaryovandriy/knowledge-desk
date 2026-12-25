const $=id=>document.getElementById(id);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function notify(message,error=false){$('notice').textContent=message;$('notice').classList.toggle('error',error)}
async function api(path,opts={}){
  const headers={'Content-Type':'application/json',...(opts.headers||{})};
  const token=sessionStorage.getItem('adminToken');if(token)headers['X-Admin-Token']=token;
  const r=await fetch(path,{...opts,headers});
  if(!r.ok){let x=await r.json().catch(()=>({detail:r.statusText}));throw new Error(typeof x.detail==='string'?x.detail:JSON.stringify(x.detail));}
  return r.status===204?null:r.json();
}
function guarded(fn){return async (...args)=>{try{await fn(...args)}catch(e){notify(e.message,true)}}}
function money(n){return new Intl.NumberFormat('en-US',{style:'currency',currency:'USD'}).format(n/100)}
const send=(method,body)=>({method,body:JSON.stringify(body)});
