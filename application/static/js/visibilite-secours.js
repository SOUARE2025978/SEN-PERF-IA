(() => {
  const bouton = document.getElementById('visibilite-mdp');
  const champ = document.getElementById('confirmation-mdp');
  if (!bouton || !champ) return;
  function masquer() {
    champ.type = 'password';
    bouton.textContent = 'Afficher le mot de passe';
  }
  bouton.hidden = false;
  bouton.addEventListener('click', () => {
    if (champ.type === 'text') {
      masquer();
    } else {
      champ.type = 'text';
      bouton.textContent = 'Masquer le mot de passe';
    }
  });
  champ.form.addEventListener('submit', masquer);
  window.addEventListener('pagehide', masquer);
})();
