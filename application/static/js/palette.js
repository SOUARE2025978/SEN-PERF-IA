// Une palette unique pour les pages publiques, l’espace de travail et les graphiques.
(() => {
  'use strict';
  const root = document.documentElement;
  const compte = document.querySelector('meta[name="senperf-compte"]');
  if (compte) root.dataset.authentifie = compte.content;
  const storageKey = compte?.dataset.profil ? 'senperf_theme_profil_'+compte.dataset.profil : 'senperf_theme';
  let receive = config => apply(config);
  const presetData = document.getElementById('senperf-nuancier');
  const palette = presetData ? JSON.parse(presetData.textContent) : {};
  const themes = palette.themes || {teranga: ['#166047', '#173d32', '#f7f7f2']};
  const tones = palette.tons || {};
  const valid = (value, fallback) => /^#[0-9a-f]{6}$/i.test(value || '') ? value.toLowerCase() : fallback;
  const channels = hex => hex.slice(1).match(/../g).map(channel => parseInt(channel, 16));
  function mix(first, second, weight) {
    const end = channels(second);
    return '#' + channels(first).map((c,i) => Math.round(c + (end[i]-c)*weight).toString(16).padStart(2,'0')).join('');
  }
  function luminance(hex) {
    const [r,g,b] = channels(hex).map(c => c/255).map(c => c <= .04045 ? c/12.92 : ((c+.055)/1.055)**2.4);
    return .2126*r + .7152*g + .0722*b;
  }
  function contrast(a, b) {
    const x = luminance(a), y = luminance(b);
    return (Math.max(x,y)+.05) / (Math.min(x,y)+.05);
  }
  const foreground = color => contrast(color,'#ffffff') > contrast(color,'#000000') ? '#ffffff' : '#000000';
  function readable(seed, backgrounds, target = 4.7) {
    const minimum = candidate => Math.min(...backgrounds.map(bg => contrast(candidate,bg)));
    const destination = minimum('#ffffff') > minimum('#000000') ? '#ffffff' : '#000000';
    for (let step=0; step<=24; step++) {
      const candidate = mix(seed, destination, step/24);
      if (minimum(candidate) >= target) return candidate;
    }
    return destination;
  }
  function appearance(config) {
    const colors = config.colors || {};
    const custom = config.theme === 'personnalise';
    const preset = Object.hasOwn(themes, config.theme) ? themes[config.theme] : themes.teranga;
    const baseAccent = custom ? valid(colors.accent, '#159451') : preset[0];
    let nav = custom ? valid(colors.sidebar, '#0b1930') : preset[1];
    let bg = custom ? valid(colors.background, '#f3f7fa') : preset[2];
    const dark = foreground(bg) === '#ffffff';
    const tone = Object.hasOwn(tones, config.tonalite) ? tones[config.tonalite][Number(dark)] : baseAccent;
    const brand = config.tonalite === 'libre' ? valid(colors.libre, baseAccent) : tone;
    if (!custom && config.tonalite && config.tonalite !== 'origine') {
      nav = mix(mix(brand, '#10151b', .71), preset[1], .20);
      bg = mix(mix(brand, dark ? '#13151a' : '#ffffff', .94), preset[2], .26);
    }
    const card = dark ? mix(bg,'#303842',.38) : '#ffffff';
    const soft = mix(card,brand,dark ? .085 : .055);
    const panels = [bg,card,soft];
    const ink = readable(dark ? '#f2f5f8' : '#192b30', panels, 7);
    const muted = readable(dark ? '#c3ced8' : '#42545c', panels, 5.8);
    const link = readable(brand, panels, 5.3);
    const activeNav = mix(nav, foreground(nav), .14);
    const navText = readable(mix(nav,foreground(nav),.84), [nav,activeNav], 6);
    // Les repères et leurs légendes utilisent la même série, y compris en niveaux de gris.
    const series = [link, mix(link,'#ffffff',.39), mix(link,'#000000',.32),
      mix(link,'#ffffff',.19), mix(link,'#000000',.17), mix(link,'#ffffff',.55),
      mix(link,'#000000',.48), mix(link,'#ffffff',.29)];
    const tokens = {
      marque:brand, 'sur-marque':foreground(brand), 'lien-marque':link, 'fond-marque':bg, 'carte-marque':card,
      'menu-marque':nav, accent:link, accent2:link, bg, card, ink, muted, nav, nav2:nav,
      'teinte':brand, 'teinte-pale':soft, 'studio-soft':soft, 'nav-texte':navText, 'nav-actif':activeNav,
      'nav-repere':readable(brand,[nav,activeNav],3.1),
      'bandeau':mix(brand,'#0a1420',.72), 'bandeau-fin':mix(brand,'#142536',.62),
      'ligne-champ':readable(mix(card,ink,.4),[card,soft],3.1),
      line:mix(card,ink,dark ? .23 : .17), 'focus-ring':link, 'chart-secondary':series[1],
      good:readable('#157348',panels), danger:readable('#b53345',panels), warn:readable('#8d560f',panels)
    };
    tokens['studio-border'] = tokens.line;
    series.forEach((color, index) => { tokens['serie-'+(index+1)] = color; });
    return {tokens, series, dark, lightNav:foreground(nav) === '#000000'};
  }
  function apply(config, remember = false) {
    const palette = appearance(config);
    for (const [key,value] of Object.entries(palette.tokens)) root.style.setProperty('--'+key,value);
    for (const key of ['theme','tonalite','lecture','titres','densite']) {
      if (config[key]) root.dataset[key] = config[key];
    }
    root.dataset.mode = palette.dark ? 'sombre' : 'clair';
    root.toggleAttribute('data-menu-clair', palette.lightNav);
    root.toggleAttribute('data-palette-active', true);
    if (remember) memorize(config);
    return palette;
  }
  function memorize({theme,tonalite,colors,lecture,titres,densite}) {
    const value = JSON.stringify({theme,tonalite,colors,lecture,titres,densite});
    try {
      localStorage.setItem('senperf_theme',value);
      if (storageKey !== 'senperf_theme') localStorage.setItem(storageKey,value);
    } catch {}
  }
  function initial(server) {
    if (root.dataset.authentifie === 'oui') return server;
    try {
      const cached = JSON.parse(localStorage.getItem('senperf_theme') || 'null');
      if (cached && (Object.hasOwn(themes,cached.theme) || cached.theme==='personnalise')) {
        return {...server,...cached,colors:{...server.colors,...cached.colors}};
      }
    } catch {}
    return server;
  }
  function restore(value) {
    try {
      const config = JSON.parse(value);
      if (config && (Object.hasOwn(themes,config.theme) || config.theme === 'personnalise')) receive(config);
    } catch {}
  }
  window.addEventListener('storage',event => {
    if (event.key === storageKey) restore(event.newValue);
  });
  window.addEventListener('pageshow',event => {
    if (event.persisted) {
      try { restore(localStorage.getItem(storageKey)); } catch {}
    }
  });
  window.SenPerfTheme = {apply,initial,appearance,contrast,memorize,onExternal(callback) {receive=callback;}};
  const prefs = document.getElementById('senperf-global-preferences');
  if (prefs) apply(initial(JSON.parse(prefs.textContent)));
})();
