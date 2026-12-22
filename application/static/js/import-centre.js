(function () {
  'use strict';
  var EXT = ['xlsx', 'xls', 'csv', 'tsv', 'txt', 'ods', 'json', 'xml'], MAX = 10 * 1024 * 1024;

  /* 1. Dépôt : un seul bouton, glisser-déposer, plusieurs fichiers, vérification locale avant envoi. */
  var form = document.getElementById('formImport'), input = document.getElementById('champFichiers'),
      zone = document.getElementById('zoneDepot'), bouton = document.getElementById('boutonImporter'), charge = document.getElementById('impChargement');
  function erreur(msg) {
    var p = document.getElementById('impErreur');
    if (!p) { p = document.createElement('p'); p.id = 'impErreur'; p.className = 'imp-alerte'; p.setAttribute('role', 'alert'); zone.appendChild(p); }
    p.textContent = msg;
  }
  function envoyer(files) {
    var liste = Array.prototype.slice.call(files);
    if (!liste.length) return;
    for (var i = 0; i < liste.length; i++) {
      var ext = liste[i].name.split('.').pop().toLowerCase();
      if (EXT.indexOf(ext) < 0) { erreur('« ' + liste[i].name + ' » : format non accepté. Utilisez Excel, CSV, OpenDocument ou JSON.'); return; }
      if (liste[i].size > MAX) { erreur('« ' + liste[i].name + ' » dépasse 10 Mo.'); return; }
    }
    if (liste.length > 10) { erreur('Vous pouvez importer 10 fichiers à la fois.'); return; }
    if (files !== input.files) { var dt = new DataTransfer(); liste.forEach(function (f) { dt.items.add(f); }); input.files = dt.files; }
    bouton.disabled = true; if (charge) charge.hidden = false;
    form.submit();
  }
  if (form && input && zone && bouton) {
    bouton.addEventListener('click', function () { input.click(); });
    input.addEventListener('change', function () { envoyer(input.files); });
    ['dragenter', 'dragover'].forEach(function (n) { zone.addEventListener(n, function (e) { e.preventDefault(); zone.classList.add('est-survole'); }); });
    ['dragleave', 'drop'].forEach(function (n) { zone.addEventListener(n, function (e) { e.preventDefault(); zone.classList.remove('est-survole'); }); });
    zone.addEventListener('drop', function (e) { if (e.dataTransfer && e.dataTransfer.files) envoyer(e.dataTransfer.files); });
  }

  /* 2. Contrôle : toute modification d'une correspondance relance le contrôle (sans changer de page). */
  var lot = document.getElementById('formLot'), controler = document.getElementById('impControler');
  if (lot && controler) {
    lot.querySelectorAll('[data-refresh]').forEach(function (el) {
      el.addEventListener('change', function () { if (lot.requestSubmit) lot.requestSubmit(controler); else controler.click(); });
    });
  }

  /* 3. Progression réelle : lecture de l'état serveur (lignes traitées, étape, résultat par tableau). */
  var panneau = document.querySelector('[data-progress-url]');
  if (panneau) {
    var barre = document.getElementById('impBarre'), pct = document.getElementById('impPourcent'), etape = document.getElementById('impEtape'),
        lignes = document.getElementById('impLignes'), unites = document.getElementById('impUnites'), erreurs = 0;
    var STATUT = { waiting: 'En attente', running: 'En cours', completed: 'Terminé', partial: 'Terminé avec des lignes refusées', failed: 'Échec' };
    function texte(el, t) { el.textContent = t; }
    function tick() {
      fetch(panneau.getAttribute('data-progress-url'), { credentials: 'same-origin', headers: { 'X-Requested-With': 'XMLHttpRequest' } })
        .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
        .then(function (s) {
          erreurs = 0; barre.value = s.percent; texte(pct, s.percent + ' %'); texte(etape, s.stage_label || (s.state === 'done' ? 'Terminé' : 'Préparation…'));
          texte(lignes, s.rows_done + ' / ' + s.rows_total + ' lignes');
          unites.innerHTML = '';
          s.units.forEach(function (u) {
            var li = document.createElement('li'); li.className = 'u-' + u.status;
            li.textContent = u.label + ' (' + u.dataset + ') — ' + (STATUT[u.status] || u.status) + (u.message ? ' : ' + u.message : '');
            unites.appendChild(li);
          });
          if (s.state === 'running') setTimeout(tick, 700);
          else window.location.href = panneau.getAttribute('data-done-url');
        })
        .catch(function () { if (++erreurs < 5) setTimeout(tick, 1500); else texte(etape, 'Suivi indisponible : actualisez la page.'); });
    }
    tick();
  }
})();
