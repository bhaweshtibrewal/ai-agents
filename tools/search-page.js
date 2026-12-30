(function () {
  var q = document.getElementById('q'), n = document.getElementById('qn'), z = document.getElementById('q0'), list = document.getElementById('hits'), found = document.getElementById('found');
  if (!q || !list) return;
  var cards = [].slice.call(document.querySelectorAll('#crew .ag')), rest = [].slice.call(document.querySelectorAll('[data-rest]'));
  var rank = crewSearch(cards.map(function (e) {
    return { name: e.querySelector('a').getAttribute('href').replace(/^\.\/|\/$/g, ''), title: e.querySelector('b').textContent, job: e.querySelector('.t').textContent, words: e.getAttribute('data-k') };
  }), CREW_WORDS);
  function run() {
    var on = /[a-z0-9]/i.test(q.value), r = rank(q.value);
    list.textContent = '';
    if (on) r.hits.forEach(function (h) {
      list.appendChild(cards[h.i].cloneNode(true));
    });
    found.hidden = !on;
    rest.forEach(function (e) { e.hidden = on; });
    z.hidden = !(on && r.close);
    n.textContent = !on ? '' : r.close ? 'Closest matches' : r.hits.length + ' of ' + cards.length + ' agents';
  }
  q.addEventListener('input', run);
  document.addEventListener('keydown', function (e) {
    var a = document.activeElement;
    if (e.key === '/' && a !== q && !/INPUT|TEXTAREA/.test(a.tagName)) { e.preventDefault(); q.focus(); }
    else if (e.key === 'Escape' && a === q) { q.value = ''; run(); }
  });
  if (q.value) run();
})();
