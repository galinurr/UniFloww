(function () {
  var $ = function (id) { return document.getElementById(id); };
  var all = [];          // full catalogue from GET /api/forms
  var category = null;   // selected category filter (browse mode)

  function el(tag, cls, txt) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (txt != null) e.textContent = txt;
    return e;
  }

  function msg(text, kind) {
    var m = $('fmsg');
    if (!text) { m.className = 'msg'; m.textContent = ''; return; }
    m.textContent = text;
    m.className = 'msg show ' + kind;
  }

  async function api(url) {
    var res = await fetch(url, { headers: { 'Accept': 'application/json' } });
    if (res.status === 401) { window.location.href = '/login'; throw new Error('Not authenticated'); }
    var data = await res.json().catch(function () { return {}; });
    return { ok: res.ok, status: res.status, data: data };
  }

  function card(f) {
    var c = el('div', 'form-card');
    c.appendChild(el('h4', null, f.title));
    c.appendChild(el('p', null, f.description));
    var m = el('div', 'meta');
    m.appendChild(el('span', null, f.category_label));
    if (f.department) m.appendChild(el('span', null, f.department));
    if (f.match && f.match.matched_words.length) m.appendChild(el('span', null, 'matched: ' + f.match.matched_words.join(', ')));
    c.appendChild(m);
    var a = el('div', 'acts');
    if (f.file_url) {
      var d = el('a', 'btn sm', '⬇ Download');
      d.href = f.file_url;
      d.setAttribute('download', f.file_name || '');
      a.appendChild(d);
    }
    if (f.submit_url) {
      var sub = el('a', 'btn sec sm', '📨 Submit online');
      sub.href = f.submit_url;
      a.appendChild(sub);
    }
    if (f.url) {
      var l = el('a', 'btn sec sm', 'Open link ↗');
      l.href = f.url; l.target = '_blank'; l.rel = 'noopener';
      a.appendChild(l);
    }
    c.appendChild(a);
    return c;
  }

  function renderList(forms, emptyText) {
    var box = $('results');
    box.innerHTML = '';
    if (!forms.length) { box.appendChild(el('div', 'empty', emptyText || 'No forms.')); return; }
    forms.forEach(function (f) { box.appendChild(card(f)); });
  }

  function renderCats(cats) {
    var box = $('cats');
    box.innerHTML = '';
    var allBtn = el('button', 'chip' + (category ? '' : ' on'), 'All (' + all.length + ')');
    allBtn.type = 'button';
    allBtn.onclick = function () { browse(null); };
    box.appendChild(allBtn);
    cats.forEach(function (c) {
      var b = el('button', 'chip' + (category === c.code ? ' on' : ''), c.label + ' (' + c.count + ')');
      b.type = 'button';
      b.onclick = function () { browse(c.code); };
      box.appendChild(b);
    });
    box.hidden = false;
  }

  var cats = [];
  function browse(code) {
    category = code;
    $('res-title').textContent = 'All forms';
    renderCats(cats);
    renderList(all.filter(function (f) { return !code || f.category === code; }));
  }

  async function search(q) {
    q = q.trim();
    if (!q) { msg('Describe the form you need, for example “certificate for the military office”.', 'err'); return; }
    msg('Searching…', 'info');
    var r = await api('/api/forms/search?q=' + encodeURIComponent(q));
    if (!r.ok) { msg(r.data.error || 'Search failed.', 'err'); return; }
    if (!r.data.results.length) {
      msg(r.data.message, 'err');
      category = null;
      $('res-title').textContent = 'Browse all forms instead';
      renderCats(cats);
      renderList(all);
      return;
    }
    msg('', '');
    $('res-title').textContent = 'Best matches for “' + q + '”';
    $('cats').hidden = true;
    renderList(r.data.results);
  }

  $('form-search').addEventListener('submit', function (e) { e.preventDefault(); search($('fq').value); });
  $('fq').addEventListener('input', function () { if (!this.value.trim()) { msg('', ''); browse(category); } });
  Array.prototype.forEach.call(document.querySelectorAll('#examples .chip'), function (b) {
    b.onclick = function () { $('fq').value = b.textContent; search(b.textContent); };
  });

  (async function init() {
    var r = await api('/api/forms');
    if (!r.ok) { renderList([], 'Could not load the forms.'); return; }
    all = r.data.forms;
    cats = r.data.categories;
    browse(null);
    if (!all.length) renderList([], 'The forms catalogue is empty. Run `flask seed`.');
  })();
})();
