(()=>{
 const region=document.getElementById('notice-list'),bell=document.querySelector('a[title="Notifications"]');
 if(!region||!bell)return;
 const key='notices:'+region.dataset.owner;
 let seen=[],busy=false,last;
 try{seen=JSON.parse(sessionStorage.getItem(key)||'[]')}catch{}
 document.querySelectorAll('[data-alert-id]').forEach(row=>row.addEventListener('click',e=>{
   if(!e.target.closest('details,form,a,button')&&!getSelection().toString()) row.querySelector('a').click();
 }));
 async function poll(){
  if(document.hidden||busy)return;
  busy=true;
  try{
   const res=await fetch(region.dataset.source,{cache:'no-store'});
   if(!res.ok||res.redirected)return;
   const {items,owner}=await res.json();
   if(owner!==region.dataset.owner)return;
   const ids=items.map(a=>String(a.id)).sort().join(',');
   const state=JSON.stringify(items);
   if(location.pathname===bell.pathname && (ids!==Array.from(document.querySelectorAll('[data-alert-id]'),r=>r.dataset.alertId).sort().join(',')||(last&&last!==state))) {location.reload();return}
   last=state;
   const unread=items.filter(a=>!a.read);
   let badge=bell.querySelector('.counter');
   if(!badge){badge=document.createElement('span');badge.className='counter';bell.append(badge)}
   badge.textContent=unread.length;
   if(!unread.length)badge.remove();
   const count=document.querySelector('#alertes-ouvertes + b');
   if(count)count.textContent=items.length;
   region.querySelectorAll('a').forEach(el=>{if(!unread.some(a=>a.token===el.dataset.token))el.remove()});
   const item=unread.find(a=>!seen.includes(a.token));
   if(item&&location.pathname!==bell.pathname){
     const a=document.createElement('a');a.textContent=item.text+' →';a.href=item.url;a.dataset.token=item.token;
     region.replaceChildren(a);setTimeout(()=>a.remove(),6000);
     seen.push(item.token);try{sessionStorage.setItem(key,JSON.stringify(seen.slice(-60)))}catch{}
   }
  }catch{}finally{busy=false}
 }
 poll();setInterval(poll,20000);document.addEventListener('visibilitychange',poll);
})();
