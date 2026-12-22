(() => {
  const nav = document.querySelector('.nav-main');
  if (!nav) return;
  const groupes = [...nav.querySelectorAll('details')];
  const cle = 'senperf-position-menu';
  const identifiant = groupe => groupe.querySelector('a')?.pathname;
  let precedent;
  try { precedent = JSON.parse(sessionStorage.getItem(cle)); } catch {}
  for (const groupe of groupes) {
    if (precedent?.ouverts?.includes(identifiant(groupe))) groupe.open = true;
  }
  for (const lien of nav.querySelectorAll('a[href]')) {
    if (lien.pathname === location.pathname) {
      lien.classList.add('active');
      lien.setAttribute('aria-current', 'page');
      const groupe = lien.closest('details');
      if (groupe) groupe.open = true;
    }
  }
  if (Number.isFinite(precedent?.position)) nav.scrollTop = precedent.position;
  function retenir() {
    if (!nav.clientHeight) return;
    const etat = {position: nav.scrollTop, ouverts: groupes.filter(g => g.open).map(identifiant)};
    try { sessionStorage.setItem(cle, JSON.stringify(etat)); } catch {}
  }
  nav.addEventListener('click', retenir, true);
  window.addEventListener('pagehide', retenir);
})();

/* Menu du profil : se ferme au clic extérieur, à Échap ou après le choix d'une action. */
(function () {
  const menu = document.querySelector('.profile-menu');
  if (!menu) return;
  document.addEventListener('click', (e) => { if (menu.open && !menu.contains(e.target)) menu.open = false; });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && menu.open) { menu.open = false; menu.querySelector('summary').focus(); }
  });
})();
