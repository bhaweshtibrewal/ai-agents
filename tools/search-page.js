(function () {
  var q = document.getElementById('q'), n = document.getElementById('qn'), z = document.getElementById('q0'), list = document.getElementById('hits');
  if (!q || !list) return;
  var cards = [].slice.call(document.querySelectorAll('#crew .dept .card')), rest = [].slice.call(document.querySelectorAll('#crew .dept, #crew .pills'));
  var rank = crewSearch(cards.map(function (e) {
    return { name: e.querySelector('a').getAttribute('href').replace(/^\.\/|\/$/g, ''), title: e.querySelector('b').textContent, job: e.querySelector('.t').textContent, words: e.getAttribute('data-k') };
  }), CREW_WORDS);
  function run() {
    var on = /[a-z0-9]/i.test(q.value), r = rank(q.value);
    list.textContent = '';
    if (on) r.hits.forEach(function (h) {
      var e = cards[h.i], c = e.cloneNode(true), d = e.closest('.dept');
      c.className += ' ' + d.className.replace('dept', '').trim();
      list.appendChild(c);
    });
    list.hidden = !on;
    rest.forEach(function (e) { e.hidden = on; });
    z.hidden = !(on && r.close);
    n.textContent = !on ? cards.length + ' agents shown' : r.close ? 'Closest matches' : r.hits.length + ' of ' + cards.length + ' agents shown';
  }
  q.addEventListener('input', run);
  document.addEventListener('keydown', function (e) {
    var a = document.activeElement;
    if (e.key === '/' && a !== q && !/INPUT|TEXTAREA/.test(a.tagName)) { e.preventDefault(); q.focus(); }
    else if (e.key === 'Escape' && a === q) { q.value = ''; run(); }
  });
  if (q.value) run();
})();
