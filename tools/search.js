// The search on the agents page. tools/build_site.py puts this file into the page, tests/test_search.py runs it.
// crewRank is pure: words in, ranked agents out. Title counts most, then the job line, then the other words.
function crewSearch(items, words) {
  function stem(w) {
    if (w.length > 4 && /ies$/.test(w)) w = w.slice(0, -3) + 'y';
    else if (w.length > 3 && /s$/.test(w) && !/(ss|us|is)$/.test(w)) w = w.slice(0, -1);
    var m = /^(.{3,}?)(ations?|ing|ion|ed|er|or|ment|ly)$/.exec(w);
    if (m && /[aeiouy]/.test(m[1])) {
      w = m[2].indexOf('ation') === 0 ? m[1] + 'at' : m[1];
      if (/^(ing|ed|er)$/.test(m[2]) && /([bdfgmnprt])\1$/.test(w)) w = w.slice(0, -1);
    }
    return w.length > 3 && /e$/.test(w) ? w.slice(0, -1) : w;
  }
  function split(t) {
    return t.toLowerCase().replace(/[‘’']/g, '').split(/[^a-z0-9]+/).filter(Boolean);
  }
  function stems(t) { return split(t).map(stem); }
  function set(list) { var o = Object.create(null); list.forEach(function (x) { o[x] = 1; }); return o; }
  var skip = set(split(words.skip)), weak = set(stems(words.weak));
  var docs = items.map(function (x) { return { t: set(stems(x.title)), j: set(stems(x.job)), w: set(stems(x.words)) }; });
  var say = words.say.map(function (r) {
    return { p: r[0].split(';').map(function (p) { return stems(p); }), a: r[1].split(' ') };
  });
  var df = Object.create(null);
  docs.forEach(function (d) { for (var k in Object.assign(Object.create(null), d.t, d.j, d.w)) df[k] = (df[k] || 0) + 1; });
  // half a word while someone types it. Also another form of the word
  function part(q, o) {
    if (o[q]) return 1;
    if (q.length < 3) return 0;
    for (var k in o) if (k.indexOf(q) === 0 || (k.length > 4 && q.indexOf(k) === 0)) return 0.6;
    return 0;
  }
  function pairs(t) { var s = ' ' + split(t).join(' ') + ' ', o = Object.create(null), i; for (i = 0; i < s.length - 1; i++) o[s.substr(i, 2)] = 1; return o; }
  function near(q) {
    var a = pairs(q);
    return items.map(function (x, i) {
      var b = pairs(x.title), n = 0, k;
      for (k in a) if (b[k]) n++;
      return { i: i, s: n / (Object.keys(a).length + Object.keys(b).length) };
    });
  }
  function order(l) { return l.sort(function (a, b) { return b.s - a.s || a.i - b.i; }); }
  return function rank(q) {
    var all = split(q), qs = all.filter(function (w) { return !skip[w]; }).map(stem);
    qs = qs.filter(function (w, i) { return qs.indexOf(w) === i; });
    if (!all.length) return { close: false, hits: items.map(function (x, i) { return { i: i, s: 0 }; }) };
    var have = set(all.map(stem)), bonus = Object.create(null);
    say.forEach(function (r) {
      var best = 0;
      r.p.forEach(function (p) {
        if (p.length && p.every(function (w) { return have[w]; })) best = Math.max(best, 9 + 5 * p.length);
      });
      if (best) r.a.forEach(function (n, k) { bonus[n] = Math.max(bonus[n] || 0, best * (k ? 0.7 : 1)); });
    });
    var strong = false, hits = docs.map(function (d, i) {
      var s = bonus[items[i].name] || 0;
      if (s) strong = true;
      qs.forEach(function (w) {
        var rare = Math.log(1 + items.length / (df[w] || 3)) / 2 * (weak[w] ? 0.25 : 1);
        var t = part(w, d.t), j = part(w, d.j), o = part(w, d.w);
        if (!weak[w] && (t || j || o)) strong = true;
        s += rare * (t ? 6 * t : j ? 3 * j : 1.2 * o);
      });
      return { i: i, s: s };
    });
    order(hits);
    if (!strong) {
      var some = hits[0].s > 0 ? hits : order(near(q));
      return { close: true, hits: some.slice(0, 3) };
    }
    var top = hits[0].s;
    return { close: false, hits: hits.filter(function (h, k) { return h.s >= top * 0.2 && (qs.length < 2 || k < 12); }) };
  };
}
