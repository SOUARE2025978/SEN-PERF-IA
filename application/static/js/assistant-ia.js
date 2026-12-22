/* Les messages restent sur le serveur. Seul le choix du fil est propre à cet onglet. */
(() => {
  'use strict';
  const root=document.querySelector('[data-ia]');
  if(!root||!root.dataset.history) return;
  const el=key=>root.querySelector(key), page=root.hasAttribute('data-ia-page');
  const form=el('[data-ia-form]'), input=el('[data-ia-input]'), log=el('[data-ia-log]');
  const owner=root.dataset.user+':'+root.dataset.company, api=root.dataset.history;
  const token=form.querySelector('[name=csrfmiddlewaretoken]').value;
  const key='senperf:thread:'+owner, legacyKey='senperf:chat:'+owner;
  const sc=el('[data-ia-scroll]'), send=form.querySelector('[type=submit]'), welcome=el('[data-ia-welcome]');
  const list=el('[data-threads]'), search=el('#thread-search'), menu=el('.thread-menu');
  let current=null, messages=[], busy=false, waiting=false, loaded=false, requestNumber=0;
  let pending=null, error='', listVersion=0;
  const readChoice=()=>{try{return sessionStorage.getItem(key)}catch{return null}};
  const remember=id=>{try{sessionStorage.setItem(key,String(id||0))}catch{}};
  const date=t=>new Date(t).toLocaleString('fr-FR',{dateStyle:'short',timeStyle:'short',timeZone:'Africa/Dakar'});
  const make=(tag,s,cls)=>{const e=document.createElement(tag);e.textContent=s;if(cls)e.className=cls;return e};
  const uid=()=>{const a=crypto.getRandomValues(new Uint8Array(16));return Array.from(a,x=>x.toString(16).padStart(2,'0')).join('')};
  async function json(url,data){
    const ctl=new AbortController(), timer=setTimeout(()=>ctl.abort(),data?.enrich?97000:55000);
    try{
      const options={cache:'no-store',credentials:'same-origin',signal:ctl.signal,headers:{'X-Senperf-Owner':owner}};
      if(data) Object.assign(options,{method:'POST',body:new URLSearchParams({...data,csrfmiddlewaretoken:token})});
      const r=await fetch(url,options);
      if(r.redirected||r.status===403)throw Error('Votre session a changé. Reconnectez-vous avant de continuer.');
      if(r.status===404)throw Error('Cette discussion est indisponible. Actualisez la page.');
      if(!r.ok)throw Error('Opération impossible. Vérifiez votre connexion puis réessayez.');
      return await r.json();
    }catch(e){throw Error(e.name==='AbortError'||e instanceof TypeError?'Connexion interrompue. Vérifiez le serveur.':e.message)}
    finally{clearTimeout(timer)}
  }
  function esc(t) { return String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'); }
  function inline(t) { return esc(t).replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>'); }
  function format(text) {   // texte brut -> paragraphes, listes à puces et gras ; jamais de HTML brut
    var out = [], list = null;
    String(text).split(/\n/).forEach(function (line) {
      var m = line.match(/^\s*(?:[-•*]|\d+[.)])\s+(.*)$/);
      if (m) { if (!list) { list = []; } list.push('<li>' + inline(m[1]) + '</li>'); return; }
      if (list) { out.push('<ul>' + list.join('') + '</ul>'); list = null; }
      const metric=line.match(/^(.{1,45}) : (.+?) → (.+?) \(([^()]+)\)$/u);
      if(metric){
        out.push('<p class="metric-row"><b>'+esc(metric[1])+'</b><span>'+esc(metric[2])+' → <strong>'+esc(metric[3])+'</strong> <em>('+esc(metric[4])+')</em></span></p>');
        return;
      }
      if(line.startsWith('Constats ·')||line==='Recommandations'){out.push('<p class="chat-section">'+esc(line)+'</p>');return}
      if (line.trim()) out.push('<p>' + inline(line) + '</p>');
    });
    if (list) out.push('<ul>' + list.join('') + '</ul>');
    return out.join('');
  }

  function grow(){input.style.setProperty('--message-height','36px');input.style.setProperty('--message-height',Math.min(input.scrollHeight,132)+'px')}
  function resize(){
    if(!page)return;
    input.placeholder=window.innerWidth<600?'Votre question…':input.dataset.longHint;
    const y=root.getBoundingClientRect().top;
    const h=(window.visualViewport?.height||window.innerHeight)-Math.max(y,0)-18;
    root.style.height=Math.max(h,265)+'px';
  }
  function renderAgent(item,r){
    item.classList.add('agent-report');
    item.append(make('strong',r.heading||'Analyse de performance','agent-heading'),make('div',r.period,'agent-period'),
      make('div',r.table_title?'Calcul fondé sur la période affichée':'Comparaison avec la période du '+r.previous,'agent-caption'));
    if(r.scenario)item.append(make('p',r.scenario,'viz-insight'));
    if(r.brief){
      const z=r.brief, box=make('section','','brief-box');
      box.append(make('strong',z.title),make('p',z.detail));
      for(const d of z.entries){
        const row=make('div','','impact-row '+((z.expense?d.amount>0:d.amount<0)?'negative':'positive'));
        const line=make('span','','viz-track'),bar=make('i','');
        bar.style.width=(d.width/2)+'%';bar.style.left=(d.amount<0?50-d.width/2:50)+'%';line.append(bar);
        row.append(make('span',d.label),make('b',d.value),line);box.append(row);
      }
      box.append(make('div',z.formula,'agent-caption'));
      if(z.steps.length){
        const todo=make('ol','');z.steps.forEach(t=>todo.append(make('li',t)));
        box.append(make('strong','Actions à examiner'),todo);
      }
      item.append(box);
    }
    const card=(box,c)=>{
      const part=make('section','','agent-step');
      const destinations={produits:'Voir les produits',charges:'Voir les finances',clients:'Voir les clients',stocks:'Voir les stocks',canaux:'Voir les ventes',prevision:'Voir les prévisions'};
      const link=make('a',(r.heading===c.title&&destinations[c.key]?destinations[c.key]:c.title)+' →');
      if(/^\/(?![\\/])/.test(c.url))link.href=c.url;
      part.append(link,make('p',c.finding),make('b',c.key==='prevision'?'Limites et précautions':'Action proposée'),make('p',c.action));
      box.append(part);
    };
    const showFirst=!r.brief||r.cards[0]?.key==="canaux";
    if(r.cards.length&&showFirst)card(item,r.cards[0]);
    if(r.pending_guide)item.append(make('div','Analyse disponible · Ollama prépare une piste de vérification…','agent-caption'));
    if(r.field_check){
      const section=make('section','','field-test');
      section.append(make('strong',r.field_check.selected?'Hypothèse à vérifier · sélection Ollama':'Hypothèse à vérifier · Ollama'),make('p',r.field_check.hypothesis),
        make('b','Vérification proposée'),make('p',r.field_check.method));
      item.append(section);
    }
    if(r.ollama_question&&!r.field_check){
      const check=make('section','','agent-step');
      check.append(make('strong','Point à vérifier · sélection Ollama'),make('p',r.ollama_question));item.append(check);
    }
    const details=(label,open=false)=>{
      const d=make('details','','agent-more');
      d.open=open;d.append(make('summary',label));item.append(d);return d;
    };
    const k=details(r.table_title||'Indicateurs comparés',r.rows.length>0&&page&&window.innerWidth>=800);
    if(!r.rows.length)k.remove();
    if(!r.table_title)k.append(make('div','Période précédente → période étudiée. Un tiret signale une donnée indisponible.','agent-caption'));
    for(const [name,old,val,delta] of r.rows){
      const row=make('div','','agent-row'), values=make('span',old+' → ');
      values.append(make('strong',val),make('span','  ('+delta+')','agent-caption'));
      row.append(make('b',name),values);k.append(row);
    }
    const extra=r.cards.slice(showFirst?1:0).filter(c=>c.key!=='prevision');
    if(extra.length){
      const areas=details('Autres pistes ('+extra.length+')');
      extra.forEach(c=>card(areas,c));
    }
    const forecast=r.cards.slice(1).find(c=>c.key==='prevision');
    if(forecast)card(item,forecast);
    const check=details('Sources et limites',r.cards.length<=1||r.notes.some(t=>/incomplets|suspendu|Aucune dépense/.test(t)));
    check.append(make('div',r.tools.join(' · '),'agent-caption'));
    for(const note of r.notes)check.append(make('p',note));
    check.append(make('p','Les écarts observés ne prouvent pas une cause commerciale. Les données affichées sont celles de la date de réponse.'));
  }
  function draw(){
    log.querySelectorAll('.ia-msg,.ia-typing,.ia-error').forEach(n=>n.remove());
    welcome.hidden=!!(messages.length||pending||waiting||error);
    send.disabled=busy||waiting;
    el('[data-agent-run]').disabled=busy||waiting;
    root.querySelectorAll('[data-new],[data-ia-clear],.thread-row').forEach(n=>n.disabled=busy);
    if(page){
      el('[data-thread-title]').textContent=current?.title||'Assistant IA';
      menu.hidden=!current||busy||waiting;
      list.querySelectorAll('button').forEach(b=>b.setAttribute('aria-current',String(+b.dataset.id===current?.id)));
    }else{
      el('[data-ia-clear]').hidden=!current&&!pending&&!error;
      el('.ia-titre strong').textContent=current?.title||'Assistant SEN-PERF';
    }
    const frag=document.createDocumentFragment();
    for(const m of pending?[...messages,{role:'user',text:pending.question}]:messages){
      const item=make('article','','ia-msg ia-'+m.role);
      if(m.turn_id)item.dataset.turn=m.turn_id;
      if(m.role==='user')item.append(make('p',m.text));
      else{
        if(m.agent?.rows)renderAgent(item,m.agent);else item.innerHTML=format(m.text);
        item.append(make('small',[m.source,m.ts&&date(m.ts)].filter(Boolean).join(' · ')));
      }
      frag.append(item);
    }
    log.append(frag);
    const latest=messages[messages.length-1];
    if(!busy&&!waiting&&!pending&&latest?.agent?.suggestions?.length){
      const links=make('div','','ia-next');
      for(const label of latest.agent.suggestions){
        const b=make('button',label);b.type='button';b.dataset.prompt=label;links.append(b);
      }
      log.lastElementChild.append(links);
    }
    if(waiting||busy){const t=make('div','','ia-typing');t.setAttribute('role','status');t.setAttribute('aria-label','Chargement');t.innerHTML='<span></span><span></span><span></span>';log.append(t)}
    if(error){
      const box=make('div',error,'ia-error');box.setAttribute('role','alert');
      if(pending||!loaded){
        const retry=make('button','Réessayer','ia-retry');retry.type='button';
        retry.onclick=()=>pending?ask(pending):init();box.append(retry);
      }
      log.append(box);
    }
    requestAnimationFrame(()=>{
      const last=log.lastElementChild;
      sc.scrollTop=last?.classList.contains('agent-report')?
        sc.scrollTop+last.getBoundingClientRect().top-sc.getBoundingClientRect().top-12:sc.scrollHeight;
    });
  }
  function panel(show){
    if(!page)return;
    root.classList.toggle('list-open',show);
    el('.thread-shade').hidden=!show;
    el('[data-open-list]').setAttribute('aria-expanded',String(show));
    el('.chat-work').inert=show;
    if(show)search.focus();
  }
  function showList(rows){
    list.replaceChildren();
    if(!rows.length)list.append(make('p',search.value?'Aucune discussion trouvée.':'Votre première discussion apparaîtra ici dès la première réponse.'));
    for(const row of rows){
      const b=make('button','','thread-row');b.type='button';b.dataset.id=row.id;b.title=row.title;
      b.setAttribute('aria-current',String(row.id===current?.id));b.disabled=busy;
      b.append(make('strong',row.title),make('small',date(row.updated)));
      b.onclick=()=>openThread(row.id);list.append(b);
    }
  }
  async function refreshList(){
    if(!page)return;
    const n=++listVersion;
    try{const d=await json(api+'?q='+encodeURIComponent(search.value.trim()));if(n===listVersion)showList(d.threads)}
    catch(e){if(n===listVersion)list.replaceChildren(make('p',e.message))}
  }
  function apply(d){
    current=d.thread;messages=d.messages;loaded=true;error='';pending=null;
    remember(current?.id);if(menu)menu.open=false;
    const tail=messages.at(-1);
    if(tail?.agent?.pending_guide)enrich(tail.turn_id);
    for(const m of messages.slice(0,-1)){
      if(m.agent?.pending_guide&&!ongoing.has(m.turn_id))m.agent.pending_guide=false;
    }
  }
  async function openThread(id){
    if(busy)return;
    const n=++requestNumber;
    panel(false);waiting=true;error='';draw();
    try{
      const d=await json(api+id+'/');
      if(n===requestNumber)apply(d);
    }catch(e){if(n===requestNumber){apply({thread:null,messages:[]});error=e.message;refreshList()}}
    finally{if(n===requestNumber){waiting=false;draw()}}
  }
  function fresh(){
    if(busy)return;
    ++requestNumber;waiting=false;panel(false);
    apply({thread:null,messages:[]});input.value='';grow();draw();input.focus();
    if(page){search.value='';refreshList()}
  }
  const ongoing=new Set();
  async function enrich(id){
    if(!id||ongoing.has(id))return;
    ongoing.add(id);
    try{
      let updated;
      try{updated=(await json(form.dataset.endpoint,{enrich:id})).message_data}catch(e){}
      const m=messages.find(m=>m.turn_id===id);
      if(!m)return;
      if(updated&&!updated.agent.pending_guide)Object.assign(m,updated);
      else{m.agent.pending_guide=false;m.source+=' · Complément Ollama indisponible'}
      const item=log.querySelector('[data-turn="'+id+'"]');
      if(!item)return;
      const keep=[...item.querySelectorAll('details')].map(x=>x.open);
      const next=item.querySelector('.ia-next');
      item.replaceChildren();renderAgent(item,m.agent);
      item.querySelectorAll('details').forEach((x,i)=>{if(i<keep.length)x.open=keep[i]});
      item.append(make('small',[m.source,m.ts&&date(m.ts)].filter(Boolean).join(' · ')));
      if(next)item.append(next);
    }finally{ongoing.delete(id)}
  }
  async function ask(job){
    if(busy||waiting)return;
    pending=job;busy=true;error='';draw();
    try{
      const result=await json(form.dataset.endpoint,{...job,progressive:'1'});
      apply({thread:result.thread,messages:[...messages,...result.messages]});
      if(page){search.value='';refreshList()}
    }catch(e){error=e.message}
    finally{busy=false;draw()}
  }
  function submit(){
    const question=input.value.trim();
    if(!question||busy||waiting)return;
    const job={question,thread:current?.id||'',jours:form.elements.jours.value,request_id:uid()};
    input.value='';grow();ask(job);input.focus();
  }
  async function init(){
    if(busy||waiting)return;
    waiting=true;error='';draw();
    try{
      const data=await json(api);
      if(page)showList(data.threads);
      const selected=readChoice();
      const first=root.dataset.firstQuestion;
      if(first){
        delete root.dataset.firstQuestion;
        window.history.replaceState(null,'',location.pathname);
        apply({thread:null,messages:[]});waiting=false;input.value=first;submit();return;
      }
      const thread=data.threads.find(r=>r.id===Number(selected))||(selected==='0'?null:data.threads[0]);
      if(thread){waiting=false;await openThread(thread.id);return}
      apply({thread:null,messages:[]});
    }catch(e){loaded=false;error=e.message}
    finally{waiting=false;draw()}
  }
  root.addEventListener('click',e=>{
    const prompt=e.target.closest('button[data-prompt]');
    if(!prompt||busy||waiting)return;
    if(input.value.trim()){input.focus();return}
    input.value=prompt.dataset.prompt;
    submit();
  });
  el('[data-agent-run]').onclick=()=>{
    if(busy||waiting)return;
    ask({question:'Analyser ma performance',thread:current?.id||'',jours:form.elements.jours.value,request_id:uid()});
  };
  form.onsubmit=e=>{e.preventDefault();submit()};
  input.onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();submit()}};
  input.oninput=grow;
  root.querySelectorAll('[data-new],[data-ia-clear]').forEach(b=>b.onclick=fresh);
  if(page){
    input.dataset.longHint=input.placeholder;
    const dialog=el('.thread-dialog'), field=dialog.querySelector('input'), ok=dialog.querySelector('[type=submit]');
    let action, timer;
    function manage(a){
      if(busy||waiting)return;
      menu.open=false;
      if(a==='export'){
        const text=current.title+'\n\n'+messages.map(m=>(m.role==='user'?'Vous':'SEN-PERF AI')+(m.ts?' · '+date(m.ts):'')+'\n'+m.text+(m.source?'\n'+m.source:'')).join('\n\n');
        const link=make('a','');link.href=URL.createObjectURL(new Blob(['\uFEFF',text],{type:'text/plain;charset=utf-8'}));link.download='Discussion-SEN-PERF-'+current.id+'.txt';link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000);return;
      }
      action=a;field.hidden=a!=='rename';field.required=!field.hidden;
      field.value=current?.title||'';
      el('#dialog-label').textContent={rename:'Renommer la discussion',delete:'Supprimer la discussion ?',restore:'Récupérer les anciens messages ?'}[a];
      dialog.querySelector('p').textContent={rename:'Choisissez un titre facile à retrouver.',delete:'Cette action effacera tous les messages de cette discussion.',restore:'Les messages de cet ancien navigateur seront copiés dans votre compte pour cette entreprise. La copie locale sera retirée après enregistrement.'}[a];
      ok.className=a==='delete'?'btn danger':'btn primary';ok.textContent={rename:'Enregistrer',delete:'Supprimer',restore:'Récupérer'}[a];dialog.showModal();
      if(!field.hidden)field.select();
    }
    dialog.querySelector('[value=cancel]').onclick=()=>dialog.close();
    dialog.querySelector('form').onsubmit=async e=>{
      e.preventDefault();if(busy)return;
      if(action==='rename'&&!field.value.trim()){field.focus();return}
      const a=action;dialog.close();busy=true;error='';draw();
      try{
        if(a==='restore'){
          const d=await json(api,{action:a,messages:localStorage.getItem(legacyKey)});
          apply(d);localStorage.removeItem(legacyKey);el('[data-restore]').hidden=true;panel(false);
        }else{
          const d=await json(api+current.id+'/',{action:a,title:field.value.trim()});
          if(d.deleted)apply({thread:null,messages:[]});else current=d.thread;
        }
        search.value='';await refreshList();
      }catch(e){error=e.message}
      finally{busy=false;draw()}
    };
    try{const old=JSON.parse(localStorage.getItem(legacyKey));el('[data-restore]').hidden=!(Array.isArray(old)&&old.length)}catch{}
    el('[data-restore]').onclick=()=>manage('restore');
    root.querySelectorAll('[data-action]').forEach(b=>b.onclick=()=>manage(b.dataset.action));
    search.oninput=()=>{clearTimeout(timer);timer=setTimeout(refreshList,180)};
    el('[data-open-list]').onclick=()=>panel(true);
    root.querySelectorAll('[data-close-list]').forEach(b=>b.onclick=()=>panel(false));
    document.addEventListener('keydown',e=>{if(e.key==='Escape'){panel(false);menu.open=false}});
    document.addEventListener('pointerdown',e=>{if(!menu.contains(e.target))menu.open=false});
    window.addEventListener('resize',()=>{if(innerWidth>1050)panel(false);resize()});
    window.visualViewport?.addEventListener('resize',resize);
    resize();requestAnimationFrame(resize);init();
  }else{
    const widget=root.closest('[data-ia-widget]'),fab=widget.querySelector('[data-ia-fab]');
    function setState(state){
      const opened=state==='open';widget.dataset.state=state;
      root.hidden=state==='closed';fab.hidden=!root.hidden;
      fab.setAttribute('aria-expanded',String(opened));
      el('[data-ia-min]').setAttribute('aria-label',opened?'Réduire l’assistant':'Agrandir l’assistant');
      if(opened){if(!loaded||(!pending&&!busy))init();input.focus()}
    }
    fab.onclick=()=>setState('open');
    el('[data-ia-close]').onclick=()=>{setState('closed');fab.focus()};
    el('[data-ia-min]').onclick=()=>setState(widget.dataset.state==='min'?'open':'min');
    root.addEventListener('keydown',e=>{if(e.key==='Escape'){setState('closed');fab.focus()}});
    document.addEventListener('pointerdown',e=>{if(!widget.contains(e.target))setState('closed')},true);
  }
  window.addEventListener('pageshow',e=>{if(e.persisted)location.reload()});
})();
