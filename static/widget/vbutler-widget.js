/*!
 * vButler chat widget: a floating concierge icon that opens a chat with the Browns Hotels & Resorts virtual concierge.
 *
 * Embed (the page must be allowed to reach the endpoint):
 *   <script src="/widget/vbutler-widget.js" data-endpoint="/proxy/chat"></script>
 *
 * Options (data- attributes on the script tag):
 *   data-endpoint     URL that accepts { sessionId, message, action } and returns { sessionId, reply }. Default /proxy/chat
 *   data-title        Header title. Default "vButler"
 *   data-subtitle     Header subtitle. Default "Browns Hotels & Resorts"
 *   data-header-name  Optional request header to send (for example X-Demo-Code) ...
 *   data-header-key   ... and the sessionStorage key that holds its value.
 *
 * Never put the thin API's x-api-key in a browser: call it from your own server and have the page talk to that.
 */
(function () {
  'use strict';
  if (window.__vbutlerLoaded) return;
  window.__vbutlerLoaded = true;

  var script = document.currentScript || document.querySelector('script[src*="vbutler-widget"]');
  var cfg = {
    endpoint: (script && script.dataset.endpoint) || '/proxy/chat',
    title: (script && script.dataset.title) || 'vButler',
    subtitle: (script && script.dataset.subtitle) || 'Browns Hotels & Resorts',
    headerName: (script && script.dataset.headerName) || '',
    headerKey: (script && script.dataset.headerKey) || ''
  };

  // Stylesheet next to this script.
  if (script && script.src) {
    var link = document.createElement('link');
    link.rel = 'stylesheet';
    link.href = script.src.replace(/vbutler-widget\.js(\?.*)?$/, 'vbutler-widget.css');
    document.head.appendChild(link);
  }

  // Artwork next to this script: the full illustration for the floating button, a face crop for the small avatars.
  var ASSET_BASE = (script && script.src) ? script.src.replace(/vbutler-widget\.js(\?.*)?$/, '') : '/widget/';
  function icon(kind) {
    var i = document.createElement('img');
    i.src = ASSET_BASE + (kind === 'full' ? 'hotel-chat-icon.png' : 'hotel-chat-avatar.png');
    i.alt = ''; i.decoding = 'async'; i.draggable = false;
    return i;
  }

  var SEND_SVG = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M22 2 11 13"/><path d="M22 2 15 22l-4-9-9-4 20-7z"/></svg>';

  var GREETING = {
    text: "Hello! Welcome to Browns Hotels & Resorts! I'm your personal assistant, vButler. I can help you with hotel details such as locations, contact information, offers and facilities, check live room availability and rates, and make or cancel a booking. How may I assist you today?",
    quick: ['Hotel information', 'Current offers', 'Check availability', 'Make a booking']
  };

  var store = safeStorage();
  var state = { busy: false, last: null, transcript: [] };
  var el = {};

  function safeStorage() {
    try { var k = '__vb'; sessionStorage.setItem(k, '1'); sessionStorage.removeItem(k); return sessionStorage; }
    catch (e) { var mem = {}; return { getItem: function (k) { return mem[k] || null; }, setItem: function (k, v) { mem[k] = String(v); }, removeItem: function (k) { delete mem[k]; } }; }
  }

  function readGuestContext() {
    var m = document.cookie.match(/(?:^|;\s*)vButler-chatbot-guest-details=([^;]*)/);
    if (!m) return null;
    try { return JSON.parse(decodeURIComponent(m[1])); } catch (e) { return null; }
  }

  function newSessionId() {
    var b = new Uint8Array(12);
    (window.crypto || window.msCrypto).getRandomValues(b);
    return 'web-' + Array.prototype.map.call(b, function (x) { return ('0' + x.toString(16)).slice(-2); }).join('');
  }
  function sessionId() {
    var s = store.getItem('vbutler.sid');
    if (!s) { s = newSessionId(); store.setItem('vbutler.sid', s); }
    return s;
  }

  function h(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  /* ---------- build ---------- */
  function build() {
    var root = h('div', 'vb-root');

    var launcher = h('button', 'vb-launcher');
    launcher.type = 'button';
    launcher.setAttribute('aria-label', 'Chat with vButler');
    launcher.setAttribute('aria-expanded', 'false');
    launcher.appendChild(icon('full'));
    launcher.appendChild(h('span', 'vb-dot'));

    var nudge = h('div', 'vb-nudge', 'Hello! I\'m vButler. May I help you with a stay?');
    var nudgeX = h('button', null, '×');
    nudgeX.type = 'button'; nudgeX.setAttribute('aria-label', 'Dismiss');
    nudge.appendChild(nudgeX);

    var panel = h('section', 'vb-panel');
    panel.setAttribute('role', 'dialog');
    panel.setAttribute('aria-label', cfg.title + ' chat');

    var header = h('div', 'vb-header');
    var avatar = h('div', 'vb-avatar'); avatar.appendChild(icon('face'));
    var title = h('div', 'vb-title');
    title.appendChild(h('strong', null, cfg.title));
    title.appendChild(h('span', null, cfg.subtitle + ' · virtual concierge'));
    var restart = h('button', 'vb-iconbtn', '↻'); restart.type = 'button'; restart.title = 'New chat'; restart.setAttribute('aria-label', 'Start a new chat');
    var close = h('button', 'vb-iconbtn', '×'); close.type = 'button'; close.title = 'Close'; close.setAttribute('aria-label', 'Close chat');
    header.appendChild(avatar); header.appendChild(title); header.appendChild(restart); header.appendChild(close);

    var messages = h('div', 'vb-messages');
    messages.setAttribute('role', 'log'); messages.setAttribute('aria-live', 'polite');
    var quick = h('div', 'vb-quick');

    var form = h('form', 'vb-composer');
    var input = h('textarea', 'vb-input');
    input.rows = 1; input.placeholder = 'Type your message…'; input.maxLength = 1000; input.setAttribute('aria-label', 'Your message');
    var send = h('button', 'vb-send'); send.type = 'submit'; send.setAttribute('aria-label', 'Send'); send.innerHTML = SEND_SVG;
    form.appendChild(input); form.appendChild(send);
    var foot = h('div', 'vb-foot', 'AI-generated answers may be incorrect. Please do not share card details here.');

    panel.appendChild(header); panel.appendChild(messages); panel.appendChild(quick); panel.appendChild(form); panel.appendChild(foot);
    root.appendChild(nudge); root.appendChild(launcher); root.appendChild(panel);
    document.body.appendChild(root);

    el = { root: root, launcher: launcher, nudge: nudge, panel: panel, messages: messages, quick: quick, input: input, send: send, form: form };

    launcher.addEventListener('click', open);
    nudgeX.addEventListener('click', function () { nudge.style.display = 'none'; store.setItem('vbutler.nudge', '1'); });
    close.addEventListener('click', closePanel);
    restart.addEventListener('click', newChat);
    form.addEventListener('submit', function (e) { e.preventDefault(); submitInput(); });
    input.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); submitInput(); }
    });
    input.addEventListener('input', autoGrow);
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && el.root.classList.contains('vb-open')) closePanel(); });

    if (store.getItem('vbutler.nudge')) nudge.style.display = 'none';
    else setTimeout(function () { if (!el.root.classList.contains('vb-open') && !store.getItem('vbutler.nudge')) nudge.style.display = 'block'; }, 3000);
    nudge.style.display = 'none';

    restore();

    // Lets the host page open the chat (for example a Book now button) or start it with a question (a hotel card).
    window.vButler = {
      open: open,
      close: closePanel,
      ask: function (text) { open(); if (text && !state.busy) sendText(text); }
    };
  }

  function autoGrow() {
    el.input.style.height = 'auto';
    el.input.style.height = Math.min(el.input.scrollHeight, 110) + 'px';
    el.input.style.overflowY = el.input.scrollHeight > 110 ? 'auto' : 'hidden';
  }

  function open() {
    el.root.classList.add('vb-open');
    el.launcher.setAttribute('aria-expanded', 'true');
    store.setItem('vbutler.nudge', '1');
    scrollDown();
    setTimeout(function () { el.input.focus(); }, 50);
  }
  function closePanel() {
    el.root.classList.remove('vb-open');
    el.launcher.setAttribute('aria-expanded', 'false');
    el.launcher.focus();
  }

  /* ---------- transcript ---------- */
  function persist() { try { store.setItem('vbutler.log', JSON.stringify(state.transcript.slice(-60))); } catch (e) { /* storage full or blocked: the chat still works */ } }

  function restore() {
    var saved = null;
    try { saved = JSON.parse(store.getItem('vbutler.log') || 'null'); } catch (e) { saved = null; }
    if (saved && saved.length) {
      state.transcript = saved;
      saved.forEach(function (item) { renderItem(item, true); });
      var last = saved[saved.length - 1];
      if (last && last.kind === 'bot' && last.quick) renderQuick(last.quick);
    } else {
      addBot({ message: GREETING.text, quick: GREETING.quick, local: true });
    }
  }

  function newChat() {
    store.removeItem('vbutler.sid'); store.removeItem('vbutler.log');
    state.transcript = []; state.busy = false; state.last = null;
    el.messages.innerHTML = ''; el.quick.innerHTML = '';
    el.input.disabled = false; el.send.disabled = false;
    addBot({ message: GREETING.text, quick: GREETING.quick, local: true });
    el.input.focus();
  }

  function addUser(text) { var item = { kind: 'user', text: text }; state.transcript.push(item); renderItem(item); persist(); }
  function addBot(reply) {
    var item = {
      kind: 'bot', text: reply.message, status: reply.status || 'success', chips: reply.highlights || [],
      quick: reply.quick || reply.suggested_replies || [], pending: null
    };
    var pa = reply.data && reply.data.pending_action;
    if (reply.requires_confirmation && pa) item.pending = { summary: (reply.data && reply.data.summary) || '', tool: pa.type, resolved: false };
    state.transcript.push(item); renderItem(item); persist();
    if (!item.pending) renderQuick(item.quick); else renderQuick([]);
    return item;
  }

  function renderItem(item, restoring) {
    if (item.kind === 'user') {
      var row = h('div', 'vb-row vb-user'); row.appendChild(h('div', 'vb-bubble', item.text)); el.messages.appendChild(row);
    } else {
      var r = h('div', 'vb-row');
      var mini = h('div', 'vb-mini'); mini.appendChild(icon('face'));
      var cls = 'vb-bubble' + (item.status === 'error' ? ' vb-error' : item.status === 'handoff' ? ' vb-handoff' : '');
      var bubble = h('div', cls); fillText(bubble, item.text);
      if (item.chips && item.chips.length && !item.local) {
        var chips = h('div', 'vb-chips');
        item.chips.slice(0, 4).forEach(function (c) { chips.appendChild(h('span', 'vb-chip', c)); });
        bubble.appendChild(chips);
      }
      r.appendChild(mini); r.appendChild(bubble); el.messages.appendChild(r);
      if (item.pending) renderCard(item);
    }
    scrollDown();
  }

  /* Plain text with "- " lines shown as bullets. textContent only, so nothing from the agent is ever treated as HTML. */
  function fillText(container, text) {
    var lines = String(text || '').split('\n'), list = null, para = [];
    function flushPara() { if (para.length) { container.appendChild(h('p', null, para.join(' '))); para = []; } }
    lines.forEach(function (line) {
      var m = /^\s*[-•]\s+(.*)$/.exec(line);
      if (m) { flushPara(); if (!list) { list = h('ul'); container.appendChild(list); } list.appendChild(h('li', null, m[1])); }
      else if (line.trim() === '') { flushPara(); list = null; }
      else { list = null; para.push(line.trim()); }
    });
    flushPara();
  }

  function renderCard(item) {
    var card = h('div', 'vb-card' + (item.pending.resolved ? ' vb-done' : ''));
    card.appendChild(h('h4', null, item.pending.tool === 'create_reservation' ? 'Ready to place your booking' : 'Ready to send your cancellation request'));
    var summary = String(item.pending.summary || '').replace(/\s*(please\s+)?reply\s+yes\b[^\n]*$/i, '').trim();
    if (summary) card.appendChild(h('div', 'vb-summary', summary));
    var actions = h('div', 'vb-actions');
    var yes = h('button', 'vb-btn vb-confirm', 'Confirm'); yes.type = 'button';
    var no = h('button', 'vb-btn vb-decline', 'Cancel'); no.type = 'button';
    yes.disabled = no.disabled = !!item.pending.resolved;
    yes.addEventListener('click', function () { resolveCard(item, card, 'confirm'); });
    no.addEventListener('click', function () { resolveCard(item, card, 'cancel'); });
    actions.appendChild(yes); actions.appendChild(no); card.appendChild(actions);
    el.messages.appendChild(card);
    if (!item.pending.resolved) setTimeout(function () { yes.focus(); }, 30);
  }

  function resolveCard(item, card, action) {
    if (state.busy) return;
    item.pending.resolved = true; persist();
    card.classList.add('vb-done');
    Array.prototype.forEach.call(card.querySelectorAll('button'), function (b) { b.disabled = true; });
    if (action === 'confirm') addUser('Confirm'); else addUser('Cancel');
    post(null, action);
  }

  function renderQuick(list) {
    el.quick.innerHTML = '';
    (list || []).slice(0, 4).forEach(function (q) {
      var b = h('button', 'vb-pill', q); b.type = 'button';
      b.addEventListener('click', function () { sendText(q); });
      el.quick.appendChild(b);
    });
  }

  function typing(on) {
    var existing = el.messages.querySelector('.vb-typing-row');
    if (!on) { if (existing) existing.remove(); return; }
    if (existing) return;
    var r = h('div', 'vb-row vb-typing-row');
    var mini = h('div', 'vb-mini'); mini.appendChild(icon('face'));
    var b = h('div', 'vb-bubble'); var t = h('span', 'vb-typing'); t.appendChild(h('i')); t.appendChild(h('i')); t.appendChild(h('i'));
    t.setAttribute('aria-label', 'vButler is typing'); b.appendChild(t); r.appendChild(mini); r.appendChild(b);
    el.messages.appendChild(r); scrollDown();
  }

  function scrollDown() { el.messages.scrollTop = el.messages.scrollHeight; }

  /* ---------- sending ---------- */
  function submitInput() {
    var text = el.input.value.trim();
    if (!text || state.busy) return;
    el.input.value = ''; autoGrow();
    sendText(text);
  }

  function sendText(text) {
    if (state.busy) return;
    renderQuick([]);
    addUser(text);
    post(text, null);
  }

  function setBusy(on) {
    state.busy = on;
    el.send.disabled = on; el.input.disabled = on;
    typing(on);
    if (!on) el.input.focus();
  }

  function post(message, action) {
    state.last = { message: message, action: action };
    setBusy(true);
    var headers = { 'Content-Type': 'application/json' };
    if (cfg.headerName && cfg.headerKey) { var v = store.getItem(cfg.headerKey); if (v) headers[cfg.headerName] = v; }
    var ctl = new AbortController();
    var timer = setTimeout(function () { ctl.abort(); }, 170000);

    fetch(cfg.endpoint, { method: 'POST', headers: headers, signal: ctl.signal, body: JSON.stringify({ sessionId: sessionId(), message: message, action: action, context: readGuestContext() }) })
      .then(function (res) {
        return res.text().then(function (t) {
          var data = null; try { data = JSON.parse(t); } catch (e) { data = null; }
          return { status: res.status, data: data, retry: res.headers.get('Retry-After') };
        });
      })
      .then(function (r) {
        clearTimeout(timer); setBusy(false);
        if (r.status === 401 || r.status === 403) { addBot({ status: 'error', message: 'This chat is not available right now. Please contact our reservations team.' }); return; }
        if (r.data && r.data.reply) {
          var rep = r.data.reply;
          addBot(rep);
          if (r.status === 503) addRetry(r.retry);
          return;
        }
        addBot({ status: 'error', message: "I'm sorry, something went wrong. Please try again in a moment." });
        addRetry();
      })
      .catch(function () {
        clearTimeout(timer); setBusy(false);
        addBot({ status: 'error', message: "I couldn't reach the service. Please check your connection and try again." });
        addRetry();
      });
  }

  function addRetry(seconds) {
    var b = h('button', 'vb-pill', 'Try again'); b.type = 'button';
    el.quick.innerHTML = ''; el.quick.appendChild(b);
    var wait = Math.min(parseInt(seconds, 10) || 0, 60);
    function arm() { b.disabled = false; }
    if (wait > 0) { b.disabled = true; b.textContent = 'Try again in ' + wait + 's'; var left = wait; var iv = setInterval(function () { left--; if (left <= 0) { clearInterval(iv); b.textContent = 'Try again'; arm(); } else b.textContent = 'Try again in ' + left + 's'; }, 1000); }
    b.addEventListener('click', function () {
      if (state.busy || !state.last) return;
      el.quick.innerHTML = '';
      post(state.last.message, state.last.action);
    });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', build); else build();
})();
