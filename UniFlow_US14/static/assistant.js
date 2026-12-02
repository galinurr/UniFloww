(function () {
  var $ = function (id) { return document.getElementById(id); };
  var busy = false;

  function el(tag, cls, txt) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (txt != null) e.textContent = txt;
    return e;
  }

  function note(text, kind) {
    var m = $('amsg');
    if (!text) { m.className = 'msg'; m.textContent = ''; return; }
    m.textContent = text;
    m.className = 'msg show ' + kind;
  }

  async function api(url, options) {
    options = options || {};
    options.headers = Object.assign({ 'Accept': 'application/json' }, options.headers || {});
    var res = await fetch(url, options);
    if (res.status === 401) { window.location.href = '/login'; throw new Error('Not authenticated'); }
    var data = await res.json().catch(function () { return {}; });
    return { ok: res.ok, status: res.status, data: data };
  }

  function scrollDown() { var c = $('chat'); c.scrollTop = c.scrollHeight; }

  function removeEmpty() { var e = $('chat').querySelector('.empty'); if (e) e.remove(); }

  function bubble(m) {
    removeEmpty();
    if (m.role === 'user') {
      $('chat').appendChild(el('div', 'bubble user', m.content));
      return;
    }
    var b = el('div', 'bubble bot' + (m.status === 'answered' ? '' : ' muted-ans'));
    if (m.context) b.appendChild(el('div', 'ctx', '↪ Follow-up to: ' + m.context.question));
    b.appendChild(el('div', null, m.content));
    if (m.documents && m.documents.length) {
      var dsec = el('div', 'ans-sec');
      dsec.appendChild(el('b', null, 'Required documents'));
      var ul = el('ul');
      m.documents.forEach(function (d) { ul.appendChild(el('li', null, d)); });
      dsec.appendChild(ul);
      b.appendChild(dsec);
    }
    if (m.steps && m.steps.length) {
      var ssec = el('div', 'ans-sec');
      ssec.appendChild(el('b', null, 'Steps'));
      var ol = el('ol');
      m.steps.forEach(function (st) { ol.appendChild(el('li', null, st)); });
      ssec.appendChild(ol);
      b.appendChild(ssec);
    }
    if (m.forms && m.forms.length) {
      var at = el('div', 'attach');
      m.forms.forEach(function (f) {
        var a = el('a', 'fl');
        a.href = f.file_url || f.url || '/forms';
        if (f.file_url) a.setAttribute('download', f.file_name || '');
        a.appendChild(el('span', null, '📄 ' + f.title));
        a.appendChild(el('span', 'muted', f.file_url ? '⬇ DOCX' : '↗'));
        at.appendChild(a);
        if (f.submit_url) {
          var sub = el('a', 'fl', null);
          sub.href = f.submit_url;
          sub.appendChild(el('span', null, '📨 Submit “' + f.title + '” online'));
          sub.appendChild(el('span', 'muted', '→'));
          at.appendChild(sub);
        }
      });
      b.appendChild(at);
    }
    if (m.related && m.related.length) {
      var rel = el('div', 'rel', 'Related: ');
      m.related.forEach(function (q) { rel.appendChild(chip(q.question)); });
      b.appendChild(rel);
    }
    if (m.status === 'answered' && m.method) {
      b.appendChild(el('div', 'src', m.method === 'llm' ? 'AI answer based on the knowledge base' : 'From the knowledge base'));
    }
    $('chat').appendChild(b);
  }

  function chip(text) {
    var c = el('button', 'chip', text);
    c.type = 'button';
    c.onclick = function () { ask(text); };
    return c;
  }

  function showEmpty() {
    var c = $('chat');
    c.innerHTML = '';
    c.appendChild(el('div', 'empty', 'Ask anything about SDU procedures — documents, steps, where to apply.'));
  }

  async function ask(text) {
    text = (text || '').trim();
    if (!text) { note('Type your question first.', 'err'); return; }
    if (busy) return;
    busy = true;
    $('send').disabled = true;
    note('', '');
    bubble({ role: 'user', content: text });
    $('question').value = '';
    var wait = el('div', 'bubble bot muted-ans', 'Thinking…');
    $('chat').appendChild(wait);
    scrollDown();
    try {
      var r = await api('/api/assistant/ask', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ question: text })
      });
      wait.remove();
      if (!r.ok) { note(r.data.error || 'Could not get an answer.', 'err'); return; }
      bubble(r.data.answer);
      $('suggest').hidden = true;
    } catch (err) {
      wait.remove();
      if (err.message !== 'Not authenticated') note('Could not reach the server. Try again.', 'err');
    } finally {
      busy = false;
      $('send').disabled = false;
      scrollDown();
      $('question').focus();
    }
  }

  $('ask-form').addEventListener('submit', function (e) { e.preventDefault(); ask($('question').value); });

  $('clear').onclick = async function () {
    var r = await api('/api/assistant/history', { method: 'DELETE' });
    if (r.ok) { showEmpty(); $('suggest').hidden = false; note('', ''); }
  };

  (async function init() {
    var r = await api('/api/assistant/history');
    if (!r.ok) { showEmpty(); return; }
    var box = $('suggest');
    r.data.suggestions.forEach(function (s) { box.appendChild(chip(s.question)); });
    if (!r.data.messages.length) { showEmpty(); return; }
    $('chat').innerHTML = '';
    r.data.messages.forEach(bubble);
    box.hidden = true;
    scrollDown();
  })();
})();
