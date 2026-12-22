/* SEN-PERF AI : interactions locales, sans CDN ni bibliothèque additionnelle. */
(function () {
  'use strict';
  const root=document.documentElement;
  const defaults={version:1,theme:'teranga',lecture:'standard',tonalite:'origine',titres:'classique',densite:'standard',colors:{libre:'#166047',accent:'#159451',sidebar:'#0B1930',background:'#F3F7FA'},charts:{revenue:'auto',categories:'donut',score:'jauge',forecast:'ligne'},widgets:['revenue','score','assistant','categories','forecast','alerts','recommendations']};
  const safeJSON=(id)=>{try{return JSON.parse(document.getElementById(id)?.textContent||'null')}catch(e){return null}};
  const preferences = safeJSON('senperf-global-preferences') || safeJSON('senperf-user-preferences') || defaults;
  let saved = window.SenPerfTheme.initial(structuredClone(preferences));
  const themeApply = window.SenPerfTheme.apply;
  themeApply(saved, root.dataset.authentifie === 'oui');
  document.querySelectorAll('.nav-main>a[href]').forEach(link=>{if(location.pathname===new URL(link.href).pathname){link.classList.add('active');link.setAttribute('aria-current','page')}});
  const sidebar = document.getElementById('sidebar');
  const toggle = document.getElementById('mobileToggle');
  const backdrop = document.getElementById('mobileBackdrop');
  const close = document.getElementById('fermerNavigation');
  const drawer = matchMedia('(max-width: 64rem)');
  function navigation(open, moveFocus = false) {
    if (!sidebar || !toggle) return;
    const visible = drawer.matches && open;
    sidebar.inert = drawer.matches && !visible;
    document.querySelector('.app-shell > main').inert = visible;
    document.body.classList.toggle('nav-open', visible);
    toggle.setAttribute('aria-expanded', String(visible));
    if (moveFocus) (visible ? close : toggle)?.focus({preventScroll:true});
  }
  navigation(false);
  toggle?.addEventListener('click', () => navigation(true,true));
  close?.addEventListener('click', () => navigation(false,true));
  backdrop?.addEventListener('click', () => navigation(false,true));
  drawer.addEventListener('change', () => navigation(false));
  window.addEventListener('pageshow', () => navigation(false));
  window.addEventListener('keydown', event => {
    if (event.key === 'Escape' && document.body.classList.contains('nav-open')) navigation(false,true);
  });
  const search=document.getElementById('globalSearch'),result=document.getElementById('searchResults');
  if (search) {
    const shortHeader = matchMedia('(max-width:38rem)');
    const fullPrompt = search.placeholder;
    const updatePrompt = () => {
      search.placeholder = shortHeader.matches ? 'Rechercher dans l’application' : fullPrompt;
    };
    updatePrompt();
    shortHeader.addEventListener('change',updatePrompt);
  }
  if (search && result) {
    const list = result.querySelector('[role="listbox"]') || result;
    const message = result.querySelector('.search-message');
    const status = document.getElementById('globalSearchStatus');
    let timeout, controller, revision = 0, selected = -1;
    function closeSearch() {
      revision++;
      clearTimeout(timeout);
      controller?.abort();
      result.hidden = true;
      selected = -1;
      search.setAttribute('aria-expanded', 'false');
      search.removeAttribute('aria-activedescendant');
      if (status) status.textContent = '';
    }
    function show(hits, notice) {
      list.replaceChildren();
      hits.forEach((hit, index) => {
        const link = document.createElement('a');
        link.href = hit.url;
        link.id = 'recherche-option-' + index;
        link.setAttribute('role', 'option');
        link.setAttribute('aria-selected', 'false');
        link.tabIndex = -1;
        const title = document.createElement('span'), detail = document.createElement('small');
        title.textContent = hit.label;
        detail.textContent = [hit.type, hit.reference].filter(Boolean).join(' · ');
        link.append(title, detail);
        list.append(link);
      });
      if (message) { message.textContent = notice; message.hidden = !notice; }
      if (status) status.textContent = notice || hits.length + ' résultat(s).';
      result.hidden = false;
      search.setAttribute('aria-expanded', 'true');
    }
    async function loadResults(query, id) {
      controller = new AbortController();
      try {
        const response = await fetch((search.dataset.url || '/api/recherche/') + '?q=' + encodeURIComponent(query),
          {credentials:'same-origin', signal:controller.signal, headers:{Accept:'application/json'}});
        if (!response.ok) throw new Error();
        const {results} = await response.json();
        if (id !== revision) return;
        show(results, results.length ? '' : 'Aucun résultat pour « ' + query + ' ».');
      } catch (error) {
        if (id === revision && error.name !== 'AbortError') show([], 'Recherche indisponible. Réessayez dans un instant.');
      }
    }
    function schedule() {
      closeSearch();
      const query = search.value.trim();
      if (query.length < 2) return;
      const id = revision;
      timeout = setTimeout(() => loadResults(query, id), 160);
    }
    search.addEventListener('input', schedule);
    search.addEventListener('focus', schedule);
    search.addEventListener('keydown', event => {
      if (event.key === 'Escape') { closeSearch(); return; }
      if (result.hidden || !list.querySelector('a')) return;
      const links = Array.from(list.querySelectorAll('a'));
      if (event.key === 'Enter' && selected >= 0) {
        event.preventDefault();
        links[selected].click();
      } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
        event.preventDefault();
        const step = event.key === 'ArrowDown' ? 1 : -1;
        selected = selected === -1 ? (step > 0 ? 0 : links.length - 1) : (selected + step + links.length) % links.length;
        links.forEach((link, i) => link.setAttribute('aria-selected', String(i === selected)));
        search.setAttribute('aria-activedescendant', links[selected].id);
        links[selected].scrollIntoView({block:'nearest'});
      }
    });
    const wrap = search.closest('.search-wrap');
    wrap?.addEventListener('focusout', event => { if (!wrap.contains(event.relatedTarget)) closeSearch(); });
    document.addEventListener('pointerdown', event => { if (!wrap?.contains(event.target)) closeSearch(); });
    window.addEventListener('pageshow', closeSearch);
    document.addEventListener('keydown', event => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault(); search.focus(); search.select();
      }
    });
  }
  // Le clavier peut parcourir un tableau qui déborde, sans ajouter d’arrêt sur les autres tableaux.
  if (window.ResizeObserver) {
    const tables = new ResizeObserver(entries => {
      for (const {target} of entries) {
        const scrollable = target.scrollWidth > target.clientWidth + 1;
        if (scrollable) {
          target.tabIndex = 0;
          target.setAttribute('role','region');
          const title = target.closest('article,section.panel,.panel,.pl-register')?.querySelector('h2,h3')?.textContent;
          target.setAttribute('aria-label', title ? 'Tableau · '+title : 'Tableau à faire défiler');
        } else {
          for (const attr of ['tabindex','role','aria-label']) target.removeAttribute(attr);
        }
      }
    });
    document.querySelectorAll('.table-wrap:not([role]):not([tabindex]):not([aria-label])').forEach(table => tables.observe(table));
  }
  const data=safeJSON('senperf-dashboard-data');
  function drawChart(which,type) {
    if(data && which==='revenue' && window.SenPerfCharts)window.SenPerfCharts.revenue(data.monthly,type);
  }
  function updateButtons(){document.querySelectorAll('[data-chart]').forEach(b=>b.setAttribute('aria-pressed',String(saved.charts[b.dataset.chart]===b.dataset.type)))}
  function applyWidgets(){document.querySelectorAll('[data-widget]').forEach(n=>{n.hidden=!saved.widgets.includes(n.dataset.widget)&&location.hash!=='#'+n.id})}
  const csrf=()=>document.querySelector('input[name=csrfmiddlewaretoken]')?.value||'';
  let pendingSave = Promise.resolve();
  function savePref() {
    const body = JSON.stringify(saved);
    const request = pendingSave.then(async () => {
      const response = await fetch('/parametres/enregistrer/',{
        method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-CSRFToken':csrf()},body
      });
      if (!response.ok) throw new Error('Impossible de sauvegarder');
      return response.json();
    });
    pendingSave = request.catch(() => {});
    return request;
  }
  document.querySelectorAll('[data-chart]').forEach(b=>b.addEventListener('click',async()=>{saved.charts[b.dataset.chart]=b.dataset.type;updateButtons();drawChart(b.dataset.chart,b.dataset.type);try{await savePref()}catch(e){console.warn('Préférence graphique non sauvegardée')}}));
  if(data){updateButtons();applyWidgets();const plot=()=>{drawChart('revenue',saved.charts.revenue);drawChart('categories',saved.charts.categories)};
    if(window.Plotly)plot();else window.addEventListener('load',plot,{once:true});
    window.addEventListener('senperf-palette-appliquee',plot);
  }
  const status = document.getElementById('prefMessage');
  let localDraft = false;
  function preview() {
    localDraft = true;
    themeApply(saved);
    if (status) status.textContent='Modifications à enregistrer.';
  }
  const themes=document.querySelectorAll('[data-pick-theme]');
  const tailleLecture = document.getElementById('tailleLecture');
  tailleLecture?.addEventListener('change', () => {
    saved.lecture = tailleLecture.value;
    preview();
  });
  const styleControls = document.querySelectorAll('[data-style]');
  styleControls.forEach(control => control.addEventListener('change', () => {
    saved[control.dataset.style] = control.value;
    preview();
    refreshChoices();
  }));
  const picker = document.getElementById('couleurLibre');
  const hexInput = document.getElementById('codeLibre');
  function choisirCouleur(value) {
    saved.colors.libre = value.toUpperCase();
    saved.tonalite = 'libre';
    preview();
    refreshChoices();
  }
  picker?.addEventListener('input', () => choisirCouleur(picker.value));
  hexInput?.addEventListener('input', () => {
    if (/^#?[0-9a-f]{6}$/i.test(hexInput.value.trim())) {
      choisirCouleur('#' + hexInput.value.trim().replace(/^#/, ''));
    } else {
      hexInput.setCustomValidity('Saisissez six chiffres hexadécimaux, par exemple #7549B8.');
    }
  });
  function refreshChoices(){
    if (picker && hexInput) {
      picker.value = saved.colors.libre || '#166047';
      hexInput.value = picker.value.toUpperCase();
      hexInput.setCustomValidity('');
    }
    styleControls.forEach(control => { control.value = saved[control.dataset.style] || defaults[control.dataset.style]; });
    if (tailleLecture) tailleLecture.value = saved.lecture || 'standard';
    themes.forEach(b => b.setAttribute('aria-pressed',String(b.dataset.pickTheme === saved.theme)));
    const palette = window.SenPerfTheme.appearance(saved).tokens;
    for (const [id,value] of Object.entries({customAccent:palette.marque,customSidebar:palette.nav,customBackground:palette.bg})) {
      const input = document.getElementById(id);
      if (input) input.value = value;
    }
    const info = document.getElementById('contrastStatus');
    if (info) {
      const ratio = window.SenPerfTheme.contrast(palette.marque,palette['sur-marque']);
      info.textContent = 'Le contraste du texte sur les boutons atteint ' + ratio.toLocaleString('fr-FR',{maximumFractionDigits:1}) + ' sur 1.';
    }
    document.querySelectorAll('[data-widget-check]').forEach(c => { c.checked=saved.widgets.includes(c.value); });
  }
  themes.forEach(b=>b.addEventListener('click',()=>{saved.theme=b.dataset.pickTheme;preview();refreshChoices()}));
  const names={revenue:'Évolution du chiffre d’affaires',score:'Score de performance'};
  const widgets=document.getElementById('widgetChoices');if(widgets){Object.entries(names).forEach(([key,label])=>{const wrap=document.createElement('label'),check=document.createElement('input');check.type='checkbox';check.value=key;check.dataset.widgetCheck='1';check.checked=saved.widgets.includes(key);check.addEventListener('change',()=>{saved.widgets=Array.from(document.querySelectorAll('[data-widget-check]:checked')).map(c=>c.value);if(status)status.textContent='Modifications à enregistrer.'});wrap.append(check,document.createTextNode(' '+label));widgets.appendChild(wrap)})}
  function validateColors(event) {
    const key = {customAccent:'accent', customSidebar:'sidebar', customBackground:'background'}[event.target.id];
    if (saved.theme !== 'personnalise' || saved.tonalite !== 'origine') {
      const palette = window.SenPerfTheme.appearance(saved).tokens;
      Object.assign(saved.colors,{accent:palette.marque,sidebar:palette.nav,background:palette.bg});
    }
    saved.colors[key] = event.target.value;
    saved.theme='personnalise';
    saved.tonalite='origine';
    preview();
    refreshChoices();
  }
  document.querySelectorAll('.color-inputs input[type=color]').forEach(input=>input.addEventListener('input',validateColors));
  document.getElementById('savePreferences')?.addEventListener('click',async event => {
    if (hexInput && saved.tonalite === 'libre' && !hexInput.reportValidity()) return;
    const button = event.currentTarget;
    const submitted = JSON.stringify(saved);
    button.disabled = true;
    try {
      const {configuration} = await savePref();
      window.SenPerfTheme.memorize(configuration);
      localDraft = JSON.stringify(saved) !== submitted;
      status.textContent = !localDraft
        ? 'Vos préférences sont enregistrées dans votre compte.'
        : 'Enregistrement effectué. Vos derniers changements sont en aperçu.';
    } catch {
      status.textContent='Enregistrement impossible. Vous pouvez réessayer.';
    } finally {
      button.disabled = false;
    }
  });
  document.getElementById('resetPreferences')?.addEventListener('click',()=>{saved=JSON.parse(JSON.stringify(defaults));preview();refreshChoices();if(status)status.textContent='Cliquez sur Enregistrer pour conserver les valeurs par défaut.'});refreshChoices();
  window.SenPerfTheme.onExternal(config => {
    if (localDraft) return;
    Object.assign(saved,config);
    themeApply(saved);
    refreshChoices();
    window.dispatchEvent(new Event('senperf-palette-appliquee'));
  });
  const drop = document.getElementById('dropzone'), file = drop?.querySelector('input[type=file]');
  if (drop && file) {
    const label = document.getElementById('nom-fichier');
    if (label) drop.classList.add('fichier-interactif');
    function showFile() {
      if (label) label.textContent = file.files.length ? file.files[0].name : 'Aucun fichier sélectionné.';
    }
    showFile();
    file.addEventListener('change', showFile);
    drop.addEventListener('dragover', event => { event.preventDefault(); drop.classList.add('dragover'); });
    drop.addEventListener('dragleave', () => drop.classList.remove('dragover'));
    drop.addEventListener('drop', event => {
      event.preventDefault();
      drop.classList.remove('dragover');
      if (!event.dataTransfer.files.length) return;
      if (event.dataTransfer.files.length > 1) {
        file.value = '';
        if (label) label.textContent = 'Choisissez un seul fichier à la fois.';
        return;
      }
      file.files = event.dataTransfer.files;
      showFile();
    });
  }
})();

(()=>{
 const form=document.querySelector('[data-scenario]');
 if(form){
   const money=n=>Math.round(n).toLocaleString('fr-FR')+' F CFA';
   const update=()=>{
     const node=document.querySelector('#impact');
     if(!form.checkValidity()){node.textContent='Vérifiez les valeurs du scénario.';return}
     const change=name=>1+Number(form.elements[name].value)/100;
     const ca=Number(form.dataset.ca),cost=ca-Number(form.dataset.cost);
     const v=change('volume_change'),sales=ca*v*change('price_change');
     const margin=sales-cost*v*change('cost_change');
     node.textContent='Projection instantanée\nChiffre d’affaires   '+money(sales)+'\nMarge brute   '+money(margin)+'\nÉcart de marge   '+money(margin-ca+cost);
   };
   form.addEventListener('input',update);update();
   document.querySelector('#impact + .empty-state')?.remove();
 }
 const out=document.getElementById('maturity-live');
 if(out){
   const form=out.closest('form');
   const score=()=>{
     const answers=[...form.querySelectorAll('[type="radio"]:checked')];
     const axes=form.querySelectorAll('[role="radiogroup"]').length;
     const total=answers.reduce((sum,field)=>sum+Number(field.value),0);
     out.textContent=answers.length===axes
       ? 'Score provisoire · '+(100*total/(axes*2)).toLocaleString('fr-FR',{maximumFractionDigits:1})+' / 100'
       : answers.length+' axes renseignés sur '+axes;
   };
   form.addEventListener('change',score);
   score();
 }
})();
