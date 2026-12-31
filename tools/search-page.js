(function () {
  var q = document.getElementById('q'), n = document.getElementById('qn'), z = document.getElementById('q0'), list = document.getElementById('hits'), found = document.getElementById('found');
  if (!q || !list) return;
  var cards = [].slice.call(document.querySelectorAll('#crew .ag')), rest = [].slice.call(document.querySelectorAll('[data-rest]')), by = Object.create(null), asked = false, ask = null, pages = [], jobs = [].slice.call(document.querySelectorAll('#do .ag'));
  var items = cards.map(function (e) {
    var o = { name: e.querySelector('a').getAttribute('href').replace(/^\.\/|\/$/g, ''), title: e.querySelector('b').textContent, job: e.querySelector('.t').textContent };
    by[o.name] = e;
    return o;
  });
  // the titles and job lines on this page answer until search.json is here
  var rank = crewSearch(items, {});
  function load() {
    if (asked) return;
    asked = true;
    fetch('./search.json').then(function (r) { if (!r.ok) throw r; return r.json(); }).then(function (d) {
      items = d.items.filter(function (x) { return by[x.name]; });
      rank = crewSearch(items, d.words);
      // the pages that start with a job have a search of their own. One comes before the agents when it clearly fits and one of
      // its agents is among the first three
      var w = {}, k;
      for (k in d.words) w[k] = d.words[k];
      w.say = d.jobs.map(function (j) { return [j.say, j.name]; });
      ask = crewSearch(pages = d.jobs, w);
      if (q.value) run();
    }).catch(function () { asked = false; });
  }
  function pageFor(q, r) {
    var j = ask && ask(q), top = r.hits.slice(0, 3).map(function (h) { return items[h.i].name; });
    if (!j || j.close || !pages[j.hits[0].i].agents.some(function (a) { return top.indexOf(a) >= 0; })) return null;
    return jobs[j.hits[0].i];
  }
  function run() {
    var on = /[a-z0-9]/i.test(q.value), r = rank(q.value), page = on ? pageFor(q.value, r) : null;
    list.textContent = '';
    if (page) list.appendChild(page.cloneNode(true));
    if (on) r.hits.forEach(function (h) { list.appendChild(by[items[h.i].name].cloneNode(true)); });
    found.hidden = !on;
    rest.forEach(function (e) { e.hidden = on; });
    z.hidden = !(on && r.note) || !!page;
    if (r.note) z.textContent = r.note;
    n.textContent = !on ? '' : page ? 'One page for this job, then the agents' : r.close ? 'Closest matches' : r.hits.length + ' of ' + cards.length + ' agents';
  }
  q.addEventListener('focus', load);
  q.addEventListener('input', function () { load(); run(); });
  document.addEventListener('keydown', function (e) {
    var a = document.activeElement;
    if (e.key === '/' && a !== q && !/INPUT|TEXTAREA/.test(a.tagName)) { e.preventDefault(); q.focus(); }
    else if (e.key === 'Escape' && a === q) { q.value = ''; run(); }
  });
  if (q.value) { load(); run(); }
})();
