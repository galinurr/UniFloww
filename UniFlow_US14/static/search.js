(function () {
  var $ = function (id) { return document.getElementById(id); };
  var TYPE_META = {
    form: { icon: '📋', label: 'Form' },
    regulation: { icon: '📘', label: 'Regulation' },
    document: { icon: '📄', label: 'My document' }
  };
  var EMPTY_TEXT = 'Please enter a query to search, for example “how do I extend my study deadline”.';

  var last = null;        // last successful API response (all types)
  var activeType = 'all'; // selected tab
  var seq = 0;            // ignore answers of outdated requests

  function el(tag, cls, txt) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (txt != null) e.textContent = txt;
    return e;
  }

  function link(cls, text, href, extra) {
    var a = el('a', cls, text);
    a.href = href;
    if (extra) Object.keys(extra).forEach(function (k) { a.setAttribute(k, extra[k]); });
    return a;
  }

  async function api(url) {
    var res = await fetch(url, { headers: { 'Accept': 'application/json' } });
    if (res.status === 401) { window.location.href = '/login'; throw new Error('Not authenticated'); }
    var data = await res.json().catch(function () { return {}; });
    return { ok: res.ok, status: res.status, data: data };
  }

  // ------------------------------------------------------------ validation
  function showError(text) {
    var box = $('sx-error');
    box.textContent = text || '';
    box.hidden = !text;
    var input = $('sx-q');
    input.setAttribute('aria-invalid', text ? 'true' : 'false');
    var form = $('sx-form');
    form.classList.toggle('bad', !!text);
    if (text) { form.classList.remove('shake'); void form.offsetWidth; form.classList.add('shake'); }
  }

  function setStatus(text) { $('sx-status').textContent = text || ''; }

  // ------------------------------------------------------------ rendering
  function skeleton() {
    var box = $('sx-results');
    box.innerHTML = '';
    for (var i = 0; i < 3; i++) {
      var s = el('div', 'sx-card sx-skel');
      s.appendChild(el('i'));
      s.appendChild(el('b'));
      s.appendChild(el('span'));
      s.appendChild(el('span'));
      box.appendChild(s);
    }
  }

  function excerpt(parts, fallback) {
    var p = el('p', 'sx-excerpt');
    if (!parts || !parts.length) { p.textContent = fallback || ''; return p; }
    parts.forEach(function (part) {
      if (part.hit) p.appendChild(el('mark', null, part.text));
      else p.appendChild(document.createTextNode(part.text));
    });
    return p;
  }

  function meter(r) {
    var wrap = el('div', 'sx-rel');
    wrap.title = 'Relevance ' + r.relevance + '%';
    var bar = el('span', 'sx-bar-bg');
    var fill = el('i');
    fill.style.width = Math.max(4, Math.min(100, r.relevance)) + '%';
    bar.appendChild(fill);
    wrap.appendChild(bar);
    wrap.appendChild(el('b', null, r.relevance + '%'));
    return wrap;
  }

  function details(title, items, ordered) {
    if (!items || !items.length) return null;
    var d = el('details', 'sx-more');
    d.appendChild(el('summary', null, title));
    var list = el(ordered ? 'ol' : 'ul');
    items.forEach(function (t) { list.appendChild(el('li', null, typeof t === 'string' ? t : (t.label || ''))); });
    d.appendChild(list);
    return d;
  }

  function card(r, index) {
    var meta = TYPE_META[r.type];
    var c = el('article', 'sx-card');
    c.setAttribute('data-type', r.type);
    c.style.animationDelay = Math.min(index, 8) * 45 + 'ms';

    var head = el('div', 'sx-head');
    head.appendChild(el('span', 'sx-badge-ico', meta.icon));
    var titles = el('div', 'sx-titles');
    var topline = el('div', 'sx-topline');
    topline.appendChild(el('span', 'sx-type', meta.label));
    topline.appendChild(el('span', 'sx-match ' + r.match, r.match === 'exact' ? 'Exact match' : 'Matched by meaning'));
    titles.appendChild(topline);
    titles.appendChild(el('h3', null, r.title));
    if (r.subtitle) titles.appendChild(el('div', 'sx-sub', r.subtitle));
    head.appendChild(titles);
    head.appendChild(meter(r));
    c.appendChild(head);

    if (r.match === 'related' && r.why && r.why.length) {
      var why = el('div', 'sx-why');
      why.appendChild(el('span', null, 'Related to'));
      r.why.forEach(function (w) { why.appendChild(el('em', null, w)); });
      c.appendChild(why);
    }
    if (r.excerpt) c.appendChild(excerpt(r.excerpt_parts, r.excerpt));

    if (r.type === 'form') {
      var d1 = details('Supporting documents', r.required_documents, false);
      if (d1) c.appendChild(d1);
    } else if (r.type === 'regulation') {
      var d2 = details('Steps', r.steps, true);
      if (d2) c.appendChild(d2);
      var d3 = details('What to bring', r.documents, false);
      if (d3) c.appendChild(d3);
    }

    var acts = el('div', 'sx-acts');
    if (r.type === 'form') {
      if (r.submit_url) acts.appendChild(link('btn sm', '📨 Submit online', r.submit_url));
      if (r.file_url) acts.appendChild(link('btn sec sm', '⬇ Download template', r.file_url, { download: r.file_name || '' }));
      if (r.url) acts.appendChild(link('btn sec sm', 'Open link ↗', r.url, { target: '_blank', rel: 'noopener' }));
    } else if (r.type === 'regulation') {
      (r.forms || []).forEach(function (f, i) {
        acts.appendChild(link(i === 0 ? 'btn sm' : 'btn sec sm', '📋 ' + f.title, f.submit_url));
      });
      acts.appendChild(link('btn sec sm', '💬 Ask the assistant', '/assistant'));
    } else {
      acts.appendChild(link('btn sm', '📄 Open document', r.open_url));
      if (r.file_url) acts.appendChild(link('btn sec sm', '⬇ Download original', r.file_url));
    }
    c.appendChild(acts);
    return c;
  }

  function emptyState(opts) {
    var box = el('div', 'sx-empty');
    box.appendChild(el('div', 'sx-empty-ico', opts.icon));
    box.appendChild(el('h3', null, opts.title));
    box.appendChild(el('p', null, opts.text));
    if (opts.actions) {
      var a = el('div', 'sx-acts center');
      opts.actions.forEach(function (x) { a.appendChild(link(x.cls, x.text, x.href)); });
      box.appendChild(a);
    }
    return box;
  }

  function updateTabs(counts) {
    Array.prototype.forEach.call(document.querySelectorAll('.sx-tab'), function (t) {
      var type = t.getAttribute('data-type');
      t.querySelector('b').textContent = counts ? counts[type] : 0;
      var on = type === activeType;
      t.classList.toggle('on', on);
      t.setAttribute('aria-selected', on ? 'true' : 'false');
    });
  }

  function understood(info) {
    var box = $('sx-understood');
    box.innerHTML = '';
    var concepts = (info && info.concepts) || [];
    if (!concepts.length) { box.hidden = true; return; }
    box.appendChild(el('span', 'sx-u-label', 'Understood as'));
    concepts.slice(0, 4).forEach(function (c) { box.appendChild(el('span', 'sx-u-chip', c)); });
    box.hidden = false;
  }

  function render() {
    var data = last;
    var box = $('sx-results');
    box.innerHTML = '';
    $('sx-intro').hidden = true;
    $('sx-bar').hidden = false;
    updateTabs(data.counts);
    understood(data.understood);

    var items = data.results.filter(function (r) { return activeType === 'all' || r.type === activeType; });
    if (!data.results.length) {
      setStatus('No results found.');
      box.appendChild(emptyState({
        icon: '🧭', title: 'No results found',
        text: data.message || 'Try different words or a shorter question.',
        actions: [{ cls: 'btn sm', text: '📋 Browse all forms', href: '/forms' },
                  { cls: 'btn sec sm', text: '💬 Ask the assistant', href: '/assistant' }]
      }));
      return;
    }
    if (!items.length) {
      setStatus('No results in this tab.');
      var mine = activeType === 'document';
      box.appendChild(emptyState({
        icon: mine ? '📂' : '🔍',
        title: mine ? 'None of your documents match' : 'Nothing of this type matches',
        text: mine ? 'Your own uploaded documents are searched too. Upload a document to find it here.'
                   : 'Other result types matched — switch to “All” to see them.',
        actions: mine ? [{ cls: 'btn sm', text: '⬆ Upload a document', href: '/app' }] : null
      }));
      return;
    }
    setStatus(items.length + (items.length === 1 ? ' result' : ' results') + ' for “' + data.query + '”, best match first.');
    items.forEach(function (r, i) { box.appendChild(card(r, i)); });
  }

  // ------------------------------------------------------------ search
  function syncUrl(q, push) {
    var url = q ? '/search?q=' + encodeURIComponent(q) : '/search';
    if (push) history.pushState({ q: q }, '', url); else history.replaceState({ q: q }, '', url);
  }

  async function search(q, push) {
    q = (q || '').trim();
    $('sx-clear').hidden = !$('sx-q').value;
    if (!q) {                                   // empty query: never sent to the server
      showError(EMPTY_TEXT);
      setStatus('');
      $('sx-q').focus();
      return;
    }
    showError('');
    var my = ++seq;
    $('sx-go').disabled = true;
    $('sx-intro').hidden = true;
    $('sx-bar').hidden = true;
    setStatus('Searching…');
    skeleton();
    syncUrl(q, push !== false);
    var r;
    try { r = await api('/api/search?limit=50&q=' + encodeURIComponent(q)); }
    catch (e) { if (my === seq) $('sx-go').disabled = false; return; }
    if (my !== seq) return;
    $('sx-go').disabled = false;
    if (!r.ok) {
      $('sx-results').innerHTML = '';
      showError(r.data.error || 'Search failed. Please try again.');
      setStatus('');
      return;
    }
    last = r.data;
    if (last.message && !last.results.length && !(last.understood.keywords || []).length) {
      // only filler words ("I need a form") - ask for more words instead of "nothing found"
      $('sx-results').innerHTML = '';
      $('sx-bar').hidden = true;
      showError(last.message);
      setStatus('');
      return;
    }
    render();
  }

  // ------------------------------------------------------------ wiring
  $('sx-form').addEventListener('submit', function (e) { e.preventDefault(); search($('sx-q').value); });

  $('sx-q').addEventListener('input', function () {
    $('sx-clear').hidden = !this.value;
    if (this.value.trim()) showError('');
  });

  $('sx-clear').addEventListener('click', function () {
    $('sx-q').value = '';
    $('sx-clear').hidden = true;
    showError('');
    last = null;
    seq++;
    $('sx-results').innerHTML = '';
    $('sx-bar').hidden = true;
    $('sx-intro').hidden = false;
    $('sx-go').disabled = false;
    setStatus('');
    syncUrl('', false);
    $('sx-q').focus();
  });

  Array.prototype.forEach.call(document.querySelectorAll('#sx-examples .chip'), function (b) {
    b.addEventListener('click', function () { $('sx-q').value = b.textContent; search(b.textContent); });
  });

  Array.prototype.forEach.call(document.querySelectorAll('.sx-tab'), function (t) {
    t.addEventListener('click', function () {
      activeType = t.getAttribute('data-type');
      if (last) render();
    });
  });

  document.addEventListener('keydown', function (e) {
    var tag = (e.target.tagName || '').toLowerCase();
    if (e.key === '/' && tag !== 'input' && tag !== 'textarea' && !e.metaKey && !e.ctrlKey) {
      e.preventDefault();
      $('sx-q').focus();
    }
  });

  window.addEventListener('popstate', function () {
    var q = new URLSearchParams(window.location.search).get('q') || '';
    $('sx-q').value = q;
    if (q) search(q, false); else $('sx-clear').click();
  });

  (function init() {
    var q = new URLSearchParams(window.location.search).get('q');
    if (q) { $('sx-q').value = q; search(q, false); }
    else $('sx-q').focus();
    $('sx-clear').hidden = !$('sx-q').value;
  })();
})();
