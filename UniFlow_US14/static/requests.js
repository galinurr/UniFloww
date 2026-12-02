(function () {
  var $ = function (id) { return document.getElementById(id); };
  var root = $('req-root');
  var ACCEPT = ['pdf', 'docx', 'jpg', 'jpeg', 'png'];
  var maxMb = 20;

  function el(tag, cls, txt) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (txt != null) e.textContent = txt;
    return e;
  }

  async function api(url, options) {
    options = options || {};
    options.headers = Object.assign({ 'Accept': 'application/json' }, options.headers || {});
    var res = await fetch(url, options);
    if (res.status === 401) { window.location.href = '/login'; throw new Error('Not authenticated'); }
    var data = await res.json().catch(function () { return {}; });
    return { ok: res.ok, status: res.status, data: data };
  }

  function when(iso) {
    if (!iso) return '';
    return new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' });
  }

  function statusTag(r) {
    var kind = { submitted: 'info', in_review: 'warn', needs_info: 'warn', approved: 'ok', rejected: 'bad' }[r.status] || '';
    var icons = { submitted: '◷', in_review: '↻', needs_info: '!', approved: '✓', rejected: '×' };
    var labels = { submitted: 'Waiting for review', in_review: 'Under review',
      needs_info: 'Action needed', approved: 'Approved', rejected: 'Rejected' };
    var label = labels[r.status] || r.status_label;
    var tag = el('span', 'tag status-tag ' + kind, (icons[r.status] || '•') + ' ' + label);
    tag.setAttribute('aria-label', 'Request status: ' + label);
    return tag;
  }

  function statusCard(r) {
    var info = {
      submitted: ['Waiting for review', 'Your request has been submitted and is waiting for the responsible office.'],
      in_review: ['Under review', 'A staff member is currently processing your request.'],
      needs_info: ['Action needed', 'The office needs more information. Read the message in the status history and follow the office instructions.'],
      approved: ['Request approved', 'The office approved your request. Check the status history for any additional message.'],
      rejected: ['Request rejected', 'The office rejected your request. Check the status history for an explanation or contact the responsible office.']
    }[r.status] || [r.status_label, 'See the status history for updates.'];
    var card = el('section', 'request-status-card status-' + r.status);
    card.setAttribute('aria-live', 'polite');
    card.appendChild(el('div', 'request-status-heading', info[0]));
    card.appendChild(el('p', null, info[1]));
    return card;
  }

  function size(n) { return n > 1048576 ? (n / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB'; }

  // -------------------------------------------------------------------------
  // My requests
  // -------------------------------------------------------------------------
  async function showDetail(id, row) {
    Array.prototype.forEach.call(document.querySelectorAll('#req-table .tr.sel'), function (x) { x.classList.remove('sel'); });
    if (row) row.classList.add('sel');
    var box = $('req-detail');
    var r = await api('/api/requests/' + id);
    box.innerHTML = '';
    if (!r.ok) { box.appendChild(el('div', 'empty', r.data.error || 'Could not load the request.')); box.classList.add('show'); return; }
    var d = r.data;
    box.appendChild(el('h3', null, d.number + ' · ' + d.form_title));
    box.appendChild(statusCard(d));
    var meta = el('div', 'meta');
    meta.appendChild(statusTag(d));
    if (d.department) meta.appendChild(el('span', null, d.department));
    meta.appendChild(el('span', null, 'Submitted ' + when(d.submitted_at)));
    box.appendChild(meta);
    if (d.routing && d.routing.department) {
      box.appendChild(el('b', null, 'Sent to'));
      box.appendChild(el('p', null, d.routing.department + (d.routing.reason ? ' — ' + d.routing.reason : '')));
    }
    if (d.history && d.history.length) {
      box.appendChild(el('b', null, 'Status history'));
      var tl = el('ul', 'timeline');
      d.history.forEach(function (h) {
        var li = el('li');
        li.appendChild(el('span', null, h.status_label + ' · ' + when(h.at)));
        if (h.note) li.appendChild(el('div', 'muted', h.note));
        tl.appendChild(li);
      });
      box.appendChild(tl);
    }
    if (d.comment) { box.appendChild(el('b', null, 'Your comment')); box.appendChild(el('p', null, d.comment)); }
    box.appendChild(el('b', null, 'Attached files'));
    var list = el('div', 'att-list');
    d.files.forEach(function (f) {
      var a = el('a', 'att');
      a.href = f.download_url;
      a.setAttribute('download', f.filename);
      a.appendChild(el('span', 'att-label', f.label));
      a.appendChild(el('span', null, '📎 ' + f.filename));
      a.appendChild(el('span', 'muted', f.file_type + ' · ' + size(f.size) + (f.from_my_documents ? ' · from My documents' : '')));
      list.appendChild(a);
    });
    box.appendChild(list);
    box.classList.add('show');
  }

  async function initList() {
    var r = await api('/api/requests');
    var box = $('req-table');
    box.innerHTML = '';
    if (!r.ok) { box.appendChild(el('div', 'empty', 'Could not load your requests.')); return; }
    if (!r.data.requests.length) {
      var e = el('div', 'empty');
      e.appendChild(document.createTextNode('No requests yet. '));
      var a = el('a', 'linkbtn', 'Submit your first request →');
      a.href = '/requests/new';
      e.appendChild(a);
      box.appendChild(e);
      return;
    }
    var h = el('div', 'tr req h');
    ['Request', 'Form', 'Office', 'Status', 'Submitted'].forEach(function (t) { h.appendChild(el('div', null, t)); });
    box.appendChild(h);
    r.data.requests.forEach(function (q) {
      var row = el('button', 'tr req');
      row.type = 'button';
      row.appendChild(el('div', 'n', q.number));
      row.appendChild(el('div', null, q.form_title));
      row.appendChild(el('div', 'muted', q.department || '—'));
      var st = el('div'); st.appendChild(statusTag(q)); row.appendChild(st);
      row.appendChild(el('div', 'muted', when(q.submitted_at)));
      row.onclick = function () { showDetail(q.id, row); };
      box.appendChild(row);
    });
    var wanted = new URLSearchParams(window.location.search).get('open');
    if (wanted) {
      var idx = r.data.requests.findIndex(function (q) { return q.id === wanted; });
      if (idx >= 0) showDetail(wanted, box.querySelectorAll('.tr.req:not(.h)')[idx]);
    }
  }

  // -------------------------------------------------------------------------
  // New request
  // -------------------------------------------------------------------------
  var myDocs = [];
  var current = null;   // requirements of the chosen form

  function msg(text, kind) {
    var m = $('rmsg');
    if (!text) { m.className = 'msg'; m.textContent = ''; return; }
    m.textContent = text;
    m.className = 'msg show ' + kind;
  }

  function ext(name) { return (name.split('.').pop() || '').toLowerCase(); }

  function slotBox(slot) {
    var s = el('div', 'slot');
    s.dataset.key = slot.key;
    var head = el('div', 'slot-head');
    head.appendChild(el('b', null, slot.label));
    head.appendChild(el('span', 'tag warn', 'required'));
    s.appendChild(head);

    var row = el('div', 'slot-row');
    var file = el('input');
    file.type = 'file';
    file.accept = '.pdf,.docx,.jpg,.jpeg,.png';
    file.setAttribute('aria-label', slot.label + ' — file');
    row.appendChild(file);
    if (myDocs.length) {
      row.appendChild(el('span', 'muted', 'or'));
      var sel = el('select', 'f');
      sel.setAttribute('aria-label', slot.label + ' — from My documents');
      sel.appendChild(new Option('Choose from My documents…', ''));
      myDocs.forEach(function (d) { sel.appendChild(new Option(d.filename + ' (' + d.file_type + ')', d.id)); });
      sel.onchange = function () { if (sel.value) file.value = ''; s.classList.remove('bad'); };
      file.onchange = function () { if (file.files.length) sel.value = ''; s.classList.remove('bad'); };
      row.appendChild(sel);
    } else {
      file.onchange = function () { s.classList.remove('bad'); };
    }
    s.appendChild(row);
    return s;
  }

  async function chooseForm(code) {
    msg('', '');
    $('done').hidden = true;
    var formEl = $('req-form');
    if (!code) { formEl.hidden = true; $('form-desc').textContent = ''; return; }
    var r = await api('/api/requests/requirements?form=' + encodeURIComponent(code));
    if (!r.ok) { formEl.hidden = true; msg(r.data.error || 'Unknown form.', 'err'); return; }
    current = r.data;
    maxMb = r.data.max_file_mb;
    $('form-desc').textContent = r.data.form.description + (r.data.form.department ? ' → ' + r.data.form.department : '');
    $('check-box').hidden = true;
    var box = $('slots');
    box.innerHTML = '';
    r.data.slots.forEach(function (s) { box.appendChild(slotBox(s)); });
    $('limits').textContent = 'PDF, DOCX, JPG or PNG · up to ' + r.data.max_file_mb + ' MB per file · at most ' +
      r.data.max_files + ' files. Don\u2019t have the form yet? ';
    if (r.data.form.file_url) {
      var dl = el('a', 'linkbtn', 'Download the template');
      dl.href = r.data.form.file_url;
      dl.setAttribute('download', r.data.form.file_name || '');
      $('limits').appendChild(dl);
    }
    formEl.hidden = false;
  }

  function validate(allowMissing) {
    var missing = [], bad = [];
    Array.prototype.forEach.call(document.querySelectorAll('#slots .slot'), function (s) {
      var file = s.querySelector('input[type=file]');
      var sel = s.querySelector('select');
      var f = file.files[0];
      if (!f && !(sel && sel.value)) { missing.push(s.querySelector('b').textContent); s.classList.add('bad'); return; }
      if (f && ACCEPT.indexOf(ext(f.name)) < 0) { bad.push(f.name); s.classList.add('bad'); }
      if (f && f.size > maxMb * 1048576) { bad.push(f.name + ' (over ' + maxMb + ' MB)'); s.classList.add('bad'); }
    });
    Array.prototype.forEach.call($('extra').files, function (f) {
      if (ACCEPT.indexOf(ext(f.name)) < 0 || f.size > maxMb * 1048576) bad.push(f.name);
    });
    if (missing.length && !allowMissing) return 'Attach all required documents before submitting. Missing: ' + missing.join(', ') + '.';
    if (bad.length) return 'These files cannot be attached (use PDF, DOCX, JPG or PNG up to ' + maxMb + ' MB): ' + bad.join(', ') + '.';
    return null;
  }

  function showCheck(result) {
    var box = $('check-box');
    box.innerHTML = '';
    var issues = result.issues || [];
    box.className = 'check-box ' + (issues.length ? 'bad' : 'ok');
    box.appendChild(el('b', null, issues.length
      ? 'Correct ' + issues.length + (issues.length === 1 ? ' problem' : ' problems') + ' before submitting:'
      : '✓ Everything required is in place.'));
    if (issues.length) {
      var ul = el('ul');
      issues.forEach(function (i) {
        ul.appendChild(el('li', null, i.message));
        var s = document.querySelector('#slots .slot[data-key="' + (i.slot || 'form') + '"]');
        if (s) s.classList.add('bad');
      });
      box.appendChild(ul);
    }
    if (result.warnings && result.warnings.length) {
      var w = el('ul', 'warn-list');
      result.warnings.forEach(function (t) { w.appendChild(el('li', null, '⚠ ' + t)); });
      box.appendChild(w);
    }
    if (result.route && result.route.department) {
      box.appendChild(el('p', 'muted', 'Will be sent to: ' + result.route.department + ' (' + result.route.reason + ')'));
    }
    box.hidden = false;
  }

  async function check() {
    var problem = validate(true);
    if (problem) { msg(problem, 'err'); return; }
    msg('Checking…', 'info');
    var r = await api('/api/requests/check', { method: 'POST', body: buildData() });
    if (!r.ok) { msg(r.data.error || 'The check failed.', 'err'); return; }
    msg('', '');
    showCheck(r.data);
  }

  function buildData() {
    var fd = new FormData();
    fd.append('form_code', current.form.code);
    fd.append('comment', $('comment').value);
    Array.prototype.forEach.call(document.querySelectorAll('#slots .slot'), function (s) {
      var file = s.querySelector('input[type=file]');
      var sel = s.querySelector('select');
      if (file.files[0]) fd.append('file:' + s.dataset.key, file.files[0]);
      else if (sel && sel.value) fd.append('doc:' + s.dataset.key, sel.value);
    });
    Array.prototype.forEach.call($('extra').files, function (f) { fd.append('file:extra', f); });
    return fd;
  }

  async function submit(e) {
    e.preventDefault();
    var problem = validate();
    if (problem) { msg(problem, 'err'); return; }
    var fd = buildData();
    $('check-box').hidden = true;

    $('submit-btn').disabled = true;
    msg('Submitting…', 'info');
    try {
      var r = await api('/api/requests', { method: 'POST', body: fd });
      if (!r.ok) {
        msg(r.data.error || 'The request could not be submitted.', 'err');
        if (r.data.issues) showCheck({ issues: r.data.issues, warnings: r.data.warnings });
        (r.data.missing || []).forEach(function (m) {
          var s = document.querySelector('#slots .slot[data-key="' + m.key + '"]');
          if (s) s.classList.add('bad');
        });
        return;
      }
      msg('', '');
      $('req-form').hidden = true;
      var done = $('done');
      done.innerHTML = '';
      done.appendChild(el('div', 'done-ico', '✓'));
      done.appendChild(el('h3', null, 'Request ' + r.data.request.number + ' submitted'));
      done.appendChild(el('p', null, r.data.message));
      var acts = el('div', 'acts');
      var view = el('a', 'btn sm', 'View request');
      view.href = '/requests?open=' + r.data.request.id;
      var again = el('a', 'btn sec sm', 'Submit another');
      again.href = '/requests/new';
      acts.appendChild(view); acts.appendChild(again);
      done.appendChild(acts);
      done.hidden = false;
    } catch (err) {
      if (err.message !== 'Not authenticated') msg('Could not reach the server. Try again.', 'err');
    } finally {
      $('submit-btn').disabled = false;
    }
  }

  async function initNew() {
    var forms = await api('/api/forms');
    var docs = await api('/api/documents');
    myDocs = docs.ok ? docs.data.filter(function (d) { return d.status !== 'failed'; }) : [];
    var pick = $('form-pick');
    pick.innerHTML = '';
    pick.appendChild(new Option('Choose a form…', ''));
    (forms.ok ? forms.data.forms : []).forEach(function (f) {
      pick.appendChild(new Option(f.title + ' — ' + f.category_label, f.code));
    });
    pick.onchange = function () {
      history.replaceState(null, '', pick.value ? '/requests/new?form=' + pick.value : '/requests/new');
      chooseForm(pick.value);
    };
    $('req-form').addEventListener('submit', submit);
    $('check-btn').addEventListener('click', check);
    var code = root.dataset.form;
    if (code) {
      pick.value = code;
      if (pick.value !== code) { msg('This form does not exist or is no longer accepted. Choose another one.', 'err'); return; }
      chooseForm(code);
    }
  }

  if (root.dataset.mode === 'new') initNew(); else initList();
})();
