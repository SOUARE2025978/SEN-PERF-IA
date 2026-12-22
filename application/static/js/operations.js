(() => {
  'use strict';
  const lines = document.getElementById('saleLines');
  if (!lines) return;
  const catalog = JSON.parse(document.getElementById('sale-catalog').textContent);
  const count = document.getElementById('id_articles-TOTAL_FORMS');
  const add = document.getElementById('addLine');
  const field = (row, suffix) => row.querySelector('[name$="-' + suffix + '"]');
  const number = new Intl.NumberFormat('fr-FR', {maximumFractionDigits: 2});
  function refresh() {
    const rows = Array.from(lines.children);
    const quantities = new Map();
    let total = 0, units = 0;
    for (const row of rows) {
      const id = field(row,'product').value;
      if (!id || field(row,'DELETE').checked) continue;
      const qty = Number(field(row,'quantity').value) || 0;
      quantities.set(id, (quantities.get(id) || 0) + qty);
      units += qty;
      total += qty * (Number(field(row,'unit_price').value) || 0);
    }
    for (const row of rows) {
      const id = field(row,'product').value;
      const hint = row.querySelector('.stock-hint');
      const selected = catalog[id];
      const deleted = field(row,'DELETE').checked;
      row.classList.toggle('removed', deleted);
      hint.textContent = !selected || deleted ? '' : selected.available === null ? 'Inventaire à renseigner.' :
        'Stock disponible : ' + selected.available + ' · Quantité demandée : ' + quantities.get(id);
      hint.classList.toggle('short-stock', !!selected && !deleted && (selected.available === null || quantities.get(id) > selected.available));
    }
    document.getElementById('saleTotal').textContent = number.format(total).replace(/[\s\u202f]/g,'.') + ' F CFA';
    document.getElementById('saleCount').textContent = units + ' unité' + (units > 1 ? 's' : '') + ' · ' + quantities.size + ' référence' + (quantities.size > 1 ? 's' : '');
    add.disabled = Number(count.value) >= 50;
    document.getElementById('saleNotice').textContent = add.disabled ? 'Limite de 50 lignes atteinte.' : '';
  }
  lines.addEventListener('change', e => {
    if (e.target.name.endsWith('-product')) {
      field(e.target.closest('.sale-line'), 'unit_price').value = catalog[e.target.value]?.price ?? '';
    }
    refresh();
  });
  lines.addEventListener('input', refresh);
  add.addEventListener('click', () => {
    const i = Number(count.value);
    if (i >= 50) return;
    lines.insertAdjacentHTML('beforeend', document.getElementById('lineTemplate').innerHTML.replaceAll('__prefix__', String(i)));
    count.value = i + 1;
    field(lines.lastElementChild, 'product').focus();
    refresh();
  });
  refresh();
})();
