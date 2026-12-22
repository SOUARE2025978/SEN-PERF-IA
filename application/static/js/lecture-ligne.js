/* Conserve les intitulés et les montants entiers, même sur un écran étroit. */
(() => {
  const selector = '.dg-kpi-corps>strong, .kpi>strong, .dg-bloc h3, .surface-heading h2, .compte-carte h2, .question-row>span, .dg-surtitre';
  const nodes = Array.from(document.querySelectorAll(selector));
  if (!nodes.length) return;
  let frame;
  function fit() {
    frame = 0;
    nodes.forEach(node => {
      if (!node.offsetWidth) return;
      node.classList.add('lecture-ligne');
      node.style.removeProperty('font-size');
      let size = parseFloat(getComputedStyle(node).fontSize);
      const floor = Math.min(size, 11);
      while (node.scrollWidth > node.clientWidth + 1 && size > floor) {
        size = Math.max(floor, size - .5);
        node.style.setProperty('font-size', size+'px','important');
      }
      if (node.scrollWidth > node.clientWidth + 1) {
        node.tabIndex = 0;
        node.title = node.textContent.trim();
      } else {
        node.removeAttribute('tabindex');
        node.removeAttribute('title');
      }
    });
  }
  function schedule() {if(!frame) frame=requestAnimationFrame(fit);}
  window.addEventListener('resize', schedule, {passive:true});
  window.addEventListener('senperf-palette-appliquee',schedule);
  if (document.fonts) document.fonts.ready.then(schedule);
  schedule();
})();
