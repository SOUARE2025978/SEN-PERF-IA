(() => {
  const bouton = document.getElementById('copier-code');
  const code = document.querySelector('.secours-valeur strong');
  const etat = document.getElementById('etat-copie');
  if (!bouton || !code || !etat) return;
  const oeil = document.getElementById('oeil-secours');
  const masque = document.getElementById('masque-secours');
  const barre = document.getElementById('oeil-barre');
  const zone = document.querySelector('.content') || document.querySelector('.auth-card');
  zone.prepend(etat);
  function annoncer(message, succes) {
    etat.className = succes ? 'flash success' : 'flash';
    etat.textContent = message;
  }
  oeil.hidden = false;
  oeil.addEventListener('click', () => {
    code.hidden = !code.hidden;
    masque.hidden = !code.hidden;
    barre.style.display = code.hidden ? '' : 'none';
    const libelle = code.hidden ? 'Afficher le code' : 'Masquer le code';
    oeil.title = libelle;
    oeil.setAttribute('aria-label', libelle);
    if (code.hidden) window.getSelection()?.removeAllRanges();
  });
  bouton.hidden = false;
  bouton.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(code.textContent.trim());
      annoncer('Votre code de secours a été copié avec succès.', true);
    } catch {
      if (code.hidden) {
        annoncer('Copie indisponible. Affichez le code avec l’œil pour le sélectionner.', false);
        return;
      }
      const plage = document.createRange();
      plage.selectNodeContents(code);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(plage);
      annoncer('Code sélectionné. Utilisez la commande Copier de votre appareil.', false);
    }
  });
})();
