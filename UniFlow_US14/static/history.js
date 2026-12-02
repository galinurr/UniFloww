/* US12 — history timeline. No document data is stored in the browser. */
(function () {
  'use strict';
  var $ = function (id) { return document.getElementById(id); };
  var selection = null;
  var loadNumber = 0;
  var searchTimer;

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = String(text);
    return node;
  }

  function link(text, url, className, download) {
    var a = el('a', className || 'linkbtn', text);
    a.href = url;
    if (download) a.setAttribute('download', download);
    return a;
  }

  function when(iso) {
    if (!iso) return 'Date unavailable';
    var d = new Date(iso);
    return isNaN(d.getTime()) ? 'Date unavailable' : d.toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' });
  }

  function size(n) {
    return n >= 1048576 ? (n / 1048576).toFixed(1) + ' MB' :
      n >= 1024 ? (n / 1024).toFixed(1) + ' KB' : (n || 0) + ' B';
  }

  function statusLabel(item) {
    if (item.kind === 'request') return item.status_label || item.status;
    return { processed: 'Processed', uploaded: 'Uploaded', failed: 'Unreadable' }[item.status] || item.status;
  }

  function statusTag(item) {
    var variants = { submitted: 'info', in_review: 'warn', needs_info: 'bad', approved: 'ok',
      rejected: 'bad', processed: 'ok', uploaded: 'info', failed: 'bad' };
    return el('span', 'tag ' + (variants[item.status] || 'info'), statusLabel(item));
  }

  async function api(url) {
    var response = await fetch(url, { headers: { Accept: 'application/json' } });
    if (response.status === 401) {
      window.location.href = '/login';
      throw new Error('Not authenticated');
    }
    var data = await response.json().catch(function () { return {}; });
    if (!response.ok) throw new Error(data.error || 'Could not load history.');
    return data;
  }

  function error(message) {
    var box = $('history-error');
    box.textContent = message || '';
    box.className = message ? 'msg show err' : 'msg';
  }

  function query() {
    var params = new URLSearchParams();
    var filters = { q: $('history-query').value.trim(), kind: $('history-kind').value,
      status: $('history-status').value, sort: $('history-sort').value };
    Object.keys(filters).forEach(function (key) { if (filters[key]) params.set(key, filters[key]); });
    return params.toString();
  }

  function clearDetail() {
    selection = null;
    $('history-detail').className = 'detail history-detail';
    $('history-detail').replaceChildren();
  }

  async function load() {
    var currentLoad = ++loadNumber;
    error('');
    try {
      var data = await api('/api/history?' + query());
      if (currentLoad !== loadNumber) return;
      $('history-count-all').textContent = data.counts.total;
      $('history-count-requests').textContent = data.counts.requests;
      $('history-count-documents').textContent = data.counts.documents;
      $('history-matches').textContent = '(' + data.total + ' matching)';
      renderList(data.items);
    } catch (e) {
      if (currentLoad !== loadNumber) return;
      if (e.message !== 'Not authenticated') {
        error(e.message);
        $('history-list').replaceChildren(el('div', 'empty', 'Your history could not be loaded. Try again.'));
      }
    }
  }

  function renderList(items) {
    var list = $('history-list');
    list.replaceChildren();
    clearDetail();
    if (!items.length) {
      var empty = el('div', 'empty', 'No records found. Change the filters or start by uploading a document. ');
      empty.appendChild(link('My documents', '/app'));
      empty.appendChild(document.createTextNode(' · '));
      empty.appendChild(link('New request', '/requests/new'));
      list.appendChild(empty);
      return;
    }
    items.forEach(function (item) {
      var row = el('button', 'history-record');
      row.type = 'button';
      row.setAttribute('aria-label', 'View ' + (item.kind === 'request' ? 'request ' : 'document ') + item.title);
      row.appendChild(el('span', 'history-record-icon', item.kind === 'request' ? '📨' : '📄'));
      var main = el('span', 'history-record-main');
      main.appendChild(el('strong', null, item.title));
      main.appendChild(el('span', 'muted', item.kind === 'request' ?
        item.number + ' · ' + (item.department || 'Office not assigned') + ' · ' + item.attachments + ' attachment(s)' :
        (item.doc_type_label || 'Unclassified') + ' · ' + item.file_type + ' · ' + size(item.size)));
      row.appendChild(main);
      var side = el('span', 'history-record-side');
      side.appendChild(statusTag(item));
      var time = el('time', null, when(item.at));
      if (item.at) time.dateTime = item.at;
      side.appendChild(time);
      row.appendChild(side);
      row.addEventListener('click', function () { showDetail(item, row); });
      list.appendChild(row);
    });
    var wanted = new URLSearchParams(window.location.search).get('open');
    if (wanted) {
      var index = items.findIndex(function (item) { return item.id === wanted; });
      if (index >= 0) showDetail(items[index], list.children[index]);
    }
  }

  function infoField(label, value) {
    var box = el('div');
    box.appendChild(el('strong', null, label));
    box.appendChild(el('span', null, value || '—'));
    return box;
  }

  function section(title) {
    var block = el('section', 'history-section');
    block.appendChild(el('h4', null, title));
    return block;
  }

  function renderRequest(d, box) {
    box.appendChild(el('h3', null, d.number + ' · ' + d.form_title));
    var info = el('div', 'history-info');
    info.appendChild(infoField('Current status', statusLabel(Object.assign({ kind: 'request' }, d))));
    info.appendChild(infoField('Submitted', when(d.submitted_at)));
    info.appendChild(infoField('Department', d.department || 'Awaiting assignment'));
    info.appendChild(infoField('Last updated', when(d.updated_at)));
    box.appendChild(info);
    if (d.comment) {
      var note = section('Your comment');
      note.appendChild(el('p', 'hint', d.comment));
      box.appendChild(note);
    }
    var files = section('Attached files (' + (d.files || []).length + ')');
    var fileList = el('div', 'att-list');
    (d.files || []).forEach(function (file) {
      var a = link('📎 ' + file.filename, file.download_url, 'att', file.filename);
      a.appendChild(el('span', 'att-label', file.label));
      a.appendChild(el('span', 'muted', file.file_type + ' · ' + size(file.size)));
      fileList.appendChild(a);
    });
    if (!d.files || !d.files.length) fileList.appendChild(el('p', 'hint', 'No attachments.'));
    files.appendChild(fileList);
    box.appendChild(files);
    var track = section('Status history');
    if (!d.history || !d.history.length) {
      track.appendChild(el('p', 'hint', 'No status changes yet.'));
    } else {
      var ul = el('ul', 'timeline');
      d.history.forEach(function (event) {
        var li = el('li');
        li.appendChild(el('strong', null, event.status_label + ' · ' + when(event.at)));
        if (event.note) li.appendChild(el('div', 'muted', event.note));
        ul.appendChild(li);
      });
      track.appendChild(ul);
    }
    box.appendChild(track);
    var actions = el('div', 'acts');
    actions.appendChild(link('Open in My requests', '/requests?open=' + encodeURIComponent(d.id), 'btn sec sm'));
    box.appendChild(actions);
  }

  function renderDocument(d, box) {
    box.appendChild(el('h3', null, d.filename));
    var info = el('div', 'history-info');
    info.appendChild(infoField('Uploaded', when(d.uploaded_at)));
    info.appendChild(infoField('Document type', d.doc_type_label || 'Not classified'));
    info.appendChild(infoField('File format', d.file_type + ' · ' + size(d.size)));
    info.appendChild(infoField('Status', statusLabel(Object.assign({ kind: 'document' }, d))));
    box.appendChild(info);
    if (d.error) box.appendChild(el('div', 'msg show err', d.error));
    var actions = el('div', 'acts');
    actions.appendChild(link('↗ Open original', d.file_url, 'btn sec sm'));
    actions.appendChild(link('↓ Download file', d.file_url, 'btn sm', d.filename));
    actions.appendChild(link('Go to My documents', '/app', 'btn sec sm'));
    box.appendChild(actions);
    if (d.fields && d.fields.length) {
      var fields = section('Extracted information');
      var ul = el('ul', 'history-summary-list');
      d.fields.forEach(function (f) { if (f.value) ul.appendChild(el('li', null, f.name.replace(/_/g, ' ') + ': ' + f.value)); });
      if (ul.children.length) { fields.appendChild(ul); box.appendChild(fields); }
    }
    if (d.summary && d.summary.bullets && d.summary.bullets.length) {
      var summary = section('Document summary');
      var lines = el('ul', 'history-summary-list');
      d.summary.bullets.forEach(function (bullet) { lines.appendChild(el('li', null, bullet)); });
      summary.appendChild(lines);
      box.appendChild(summary);
    }
  }

  async function showDetail(item, row) {
    var key = item.kind + ':' + item.id;
    selection = key;
    Array.prototype.forEach.call(document.querySelectorAll('.history-record.sel'), function (node) { node.classList.remove('sel'); });
    if (row) row.classList.add('sel');
    var panel = $('history-detail');
    panel.className = 'detail history-detail show';
    panel.replaceChildren(el('p', 'hint', 'Loading details…'));
    try {
      var data = await api(item.detail_url);
      if (selection !== key) return;
      panel.replaceChildren();
      if (item.kind === 'request') renderRequest(data, panel);
      else renderDocument(data, panel);
      panel.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    } catch (e) {
      if (selection === key && e.message !== 'Not authenticated') {
        panel.replaceChildren(el('div', 'msg show err', e.message));
      }
    }
  }

  $('history-filters').addEventListener('submit', function (event) { event.preventDefault(); load(); });
  $('history-query').addEventListener('input', function () {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(load, 250);
  });
  ['history-kind', 'history-status', 'history-sort'].forEach(function (name) {
    $(name).addEventListener('change', load);
  });
  $('history-filters').addEventListener('reset', function () {
    clearTimeout(searchTimer);
    setTimeout(load, 0);
  });
  load();
})();
