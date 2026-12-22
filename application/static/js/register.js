/* Inscription : les règles du mot de passe restent invisibles tant qu'aucune n'est enfreinte. */
(function () {
  var pwd = document.getElementById('id_password1');
  var box = document.getElementById('pw-rules');
  if (!pwd || !box) return;
  var rules = {
    length: function (v) { return v.length >= 8; },
    numeric: function (v) { return !/^\d+$/.test(v); }
  };
  function refresh() {
    var v = pwd.value, anyBroken = false;
    Object.keys(rules).forEach(function (key) {
      var el = box.querySelector('[data-rule="' + key + '"]');
      var broken = v.length > 0 && !rules[key](v);
      el.hidden = !broken;
      if (broken) anyBroken = true;
    });
    box.hidden = !anyBroken;
  }
  pwd.addEventListener('input', refresh);
  pwd.addEventListener('blur', refresh);
})();
