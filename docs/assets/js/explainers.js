/* Interactive explainers of the YForum documentation. Vanilla JavaScript, no dependencies, nothing is sent anywhere.
   Usage: <div class="ys-lab" data-lab="pricing"></div>. The language is the one of <html lang>.
   The formulas are the ones of the runtime (YForum/YClient and YServer);
   the pages say where a widget simplifies. */
(function () {
  'use strict';
  var doc = document;
  var IT = (doc.documentElement.getAttribute('lang') || 'en') === 'it';

  /* ---------- tiny helpers ---------- */
  function h(tag, attrs, kids) {
    var e = doc.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === 'class') e.className = attrs[k];
      else if (k === 'text') e.textContent = attrs[k];
      else e.setAttribute(k, attrs[k]);
    });
    (kids || []).forEach(function (c) { if (c != null) e.appendChild(typeof c === 'string' ? doc.createTextNode(c) : c); });
    return e;
  }
  function t(en, it) { return IT ? it : en; }
  function clamp(x, a, b) { return Math.max(a, Math.min(b, x)); }
  function pyRound(x) { var f = Math.floor(x), d = x - f; if (d > 0.5) return f + 1; if (d < 0.5) return f; return f % 2 === 0 ? f : f + 1; }
  function halfUp(x) { return Math.floor(x + 0.5); }
  function pct(x) { return Math.round(x * 1000) / 10 + '%'; }
  function num(x) { return String(Math.round(x * 100) / 100); }
  function rng(seed) { var a = seed >>> 0; return function () { a += 0x6D2B79F5; var r = Math.imul(a ^ a >>> 15, 1 | a); r ^= r + Math.imul(r ^ r >>> 7, 61 | r); return ((r ^ r >>> 14) >>> 0) / 4294967296; }; }
  function normal(r) { var u = 0, v = 0; while (u === 0) u = r(); while (v === 0) v = r(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v); }

  function slider(label, min, max, step, val, fmt, on) {
    var out = h('output', { text: fmt ? fmt(val) : String(val) });
    var inp = h('input', { type: 'range', min: min, max: max, step: step, value: val });
    inp.addEventListener('input', function () { var v = parseFloat(inp.value); out.textContent = fmt ? fmt(v) : String(v); on(v); });
    var el = h('label', {}, [h('b', {}, [h('span', { text: label }), out]), inp]);
    el.set = function (v) { inp.value = v; out.textContent = fmt ? fmt(v) : String(v); };
    return el;
  }
  function select(label, options, val, on) {
    var s = h('select');
    options.forEach(function (o) { var op = h('option', { value: o[0], text: o[1] }); if (o[0] === val) op.selected = true; s.appendChild(op); });
    s.addEventListener('change', function () { on(s.value); });
    return h('label', {}, [h('b', {}, [h('span', { text: label })]), s]);
  }
  function seg(label, options, val, on) {
    var box = h('div', { class: 'ys-seg', role: 'group', 'aria-label': label }), btns = [];
    options.forEach(function (o) {
      var b = h('button', { type: 'button', text: o[1], 'aria-pressed': o[0] === val ? 'true' : 'false' });
      b.addEventListener('click', function () { btns.forEach(function (x) { x.setAttribute('aria-pressed', 'false'); }); b.setAttribute('aria-pressed', 'true'); on(o[0]); });
      btns.push(b); box.appendChild(b);
    });
    return h('label', {}, [h('b', {}, [h('span', { text: label })]), box]);
  }
  function check(label, val, on) {
    var c = h('input', { type: 'checkbox' }); c.checked = !!val;
    c.addEventListener('change', function () { on(c.checked); });
    return h('label', { class: 'ys-chk' }, [c, h('span', { text: label })]);
  }
  function kpi(label, value, cls) { return h('div', { class: 'ys-kpi' + (cls ? ' ' + cls : '') }, [h('small', { text: label }), h('b', { text: String(value) })]); }
  function msg(text, cls) { return h('div', { class: 'ys-msg' + (cls ? ' is-' + cls : ''), text: text }); }
  function bars(rows, max) {
    var m = max || Math.max.apply(null, rows.map(function (r) { return r[1]; }).concat([1e-9]));
    return h('div', { class: 'ys-bars' }, rows.map(function (r) {
      var i = h('i'); i.style.width = clamp(r[1] / m * 100, 0, 100) + '%';
      return h('div', { class: 'ys-bar' }, [h('span', { text: r[0] }), h('div', {}, [i]), h('em', { text: r[2] != null ? r[2] : num(r[1]) })]);
    }));
  }
  function table(head, rows) {
    return h('table', { class: 'ys-table-mini' }, [
      h('thead', {}, [h('tr', {}, head.map(function (x) { return h('th', { text: x }); }))]),
      h('tbody', {}, rows.map(function (r) { return h('tr', {}, r.map(function (x) { return h('td', { text: String(x) }); })); }))
    ]);
  }
  function svg(w, hgt) { var s = doc.createElementNS('http://www.w3.org/2000/svg', 'svg'); s.setAttribute('viewBox', '0 0 ' + w + ' ' + hgt); s.setAttribute('class', 'ys-plot'); s.setAttribute('role', 'img'); return s; }
  function sv(s, tag, attrs, text) { var e = doc.createElementNS('http://www.w3.org/2000/svg', tag); Object.keys(attrs || {}).forEach(function (k) { e.setAttribute(k, attrs[k]); }); if (text != null) e.textContent = text; s.appendChild(e); return e; }
  function shell(host, title, controls, out) {
    host.textContent = '';
    host.appendChild(h('div', { class: 'ys-lab-head' }, [h('p', { class: 'ys-lab-title', text: title }), h('span', { class: 'ys-lab-hint', text: t('Move the controls; everything is computed in your browser.', 'Muovi i controlli; tutto è calcolato nel tuo browser.') })]));
    host.appendChild(h('div', { class: 'ys-lab-body' }, [h('div', { class: 'ys-ctl' }, controls), out]));
  }

  var LABS = {};
  /* ---------- barrier: dynamic barrier with heartbeats ---------- */
  LABS.barrier = function (host) {
    var S = { n: 3, d1: 4, d2: 6, d3: 9, to: 20, crash: false, at: 30 }, out = h('div', { class: 'ys-out' });
    function run() {
      var dur = [S.d1, S.d2, S.d3].slice(0, S.n), T = 120, tcur = 0, slots = 0, rows = [], stall = 0, active = dur.map(function () { return true; });
      var crashedAt = S.crash && S.n > 1 ? S.at : Infinity;
      while (tcur < T) {
        var fin = 0, wait = 0;
        dur.forEach(function (d, i) {
          if (!active[i]) return;
          if (i === 1 && tcur + d > crashedAt) { // client 2 stops sending heartbeats at crashedAt: the server waits for the timeout, then drops it
            var drop = Math.max(tcur, crashedAt) + S.to; active[i] = false; wait = Math.max(wait, drop - tcur); return;
          }
          fin = Math.max(fin, d);
        });
        var step = Math.max(fin, wait); if (step <= 0) break;
        if (wait > fin) stall += wait - fin;
        if (tcur + step > T) break;
        tcur += step; slots++; if (rows.length < 30) rows.push([slots, Math.round(tcur), Math.round(step)]);
      }
      return { slots: slots, stall: Math.round(stall), alive: active.filter(Boolean).length, rows: rows };
    }
    function draw() {
      out.textContent = '';
      var r = run(), best = Math.max(S.d1, S.n > 1 ? S.d2 : 0, S.n > 2 ? S.d3 : 0);
      var s = svg(480, 120), max = 120;
      for (var i = 0; i < S.n; i++) {
        var d = [S.d1, S.d2, S.d3][i];
        for (var x = 0; x < max; x += best) { var w = Math.min(d, best, max - x); sv(s, 'rect', { x: 20 + x / max * 440, y: 14 + i * 30, width: Math.max(w / max * 440 - 1, 1), height: 18, rx: 3, fill: 'var(--accent)', opacity: 0.8 }); }
        sv(s, 'text', { x: 4, y: 27 + i * 30, 'font-size': 9, fill: 'var(--muted)' }, 'c' + (i + 1));
      }
      if (S.crash && S.n > 1) sv(s, 'line', { x1: 20 + S.at / max * 440, x2: 20 + S.at / max * 440, y1: 6, y2: 104, stroke: 'var(--danger)', 'stroke-dasharray': '4 3' });
      out.appendChild(s);
      out.appendChild(h('div', { class: 'ys-kpis' }, [kpi(t('Slots finished in 120 s', 'Slot completati in 120 s'), r.slots), kpi(t('Slot length', 'Durata di uno slot'), best + ' s'), kpi(t('Clients still in the barrier', 'Client ancora nella barriera'), r.alive + '/' + S.n, r.alive < S.n ? 'is-bad' : 'is-ok')]));
      out.appendChild(msg(S.crash && S.n > 1 ? t('Client 2 goes silent at second ' + S.at + ': the others wait for timeout_seconds (' + S.to + ' s), then the server drops it and the run goes on without stalling forever.', 'Il client 2 tace al secondo ' + S.at + ': gli altri aspettano timeout_seconds (' + S.to + ' s), poi il server lo toglie e la run prosegue senza bloccarsi per sempre.') : t('A slot ends only when every active client has submitted its actions, so the slowest client sets the pace.', 'Uno slot termina solo quando ogni client attivo ha inviato le sue azioni: il client più lento detta il ritmo.'), S.crash ? 'warn' : ''));
      out.appendChild(h('p', { class: 'ys-lab-hint', text: t('Simplified: constant time per slot for each client; the real server also polls with WAIT and PROCEED answers.', 'Semplificato: tempo costante per slot per ogni client; il server reale risponde anche con WAIT e PROCEED a ogni richiesta.') }));
    }
    shell(host, t('The barrier of the server', 'La barriera del server'), [
      slider(t('Clients', 'Client'), 1, 3, 1, 3, null, function (v) { S.n = v; draw(); }),
      slider(t('Client 1: seconds per slot', 'Client 1: secondi per slot'), 1, 20, 1, 4, null, function (v) { S.d1 = v; draw(); }),
      slider(t('Client 2: seconds per slot', 'Client 2: secondi per slot'), 1, 20, 1, 6, null, function (v) { S.d2 = v; draw(); }),
      slider(t('Client 3: seconds per slot', 'Client 3: secondi per slot'), 1, 20, 1, 9, null, function (v) { S.d3 = v; draw(); }),
      slider('timeout_seconds', 5, 60, 5, 20, null, function (v) { S.to = v; draw(); }),
      check(t('Client 2 crashes at second 30', 'Il client 2 va in crash al secondo 30'), false, function (v) { S.crash = v; draw(); })
    ], out);
    draw();
  };


  /* ---------- hot: forum content rankings ---------- */
  LABS.hot = function (host) {
    var S = { mode: 'HotRanking', n: 8, decay: 12, vis: 36 }, out = h('div', { class: 'ys-out' });
    var posts = (function () { var r = rng(5), a = []; for (var i = 0; i < 30; i++) { var up = Math.floor(Math.pow(r(), 2.5) * 40), dn = Math.floor(Math.pow(r(), 3) * 12); a.push({ id: 't' + (i + 1), age: Math.floor(r() * 48), up: up, dn: dn, com: Math.floor(Math.pow(r(), 2) * 25) }); } return a; })();
    function net(p) { return p.up - p.dn; }
    function hot(p) { var n = net(p), s = n > 0 ? 1 : n < 0 ? -1 : 0; return s * Math.log10(Math.abs(n) + 1) + (48 - p.age) / S.decay; }
    function pick() {
      var v = posts.filter(function (p) { return p.age <= S.vis; }), r = rng(3), c;
      var key = { ReverseChrono: function (p) { return -p.age; }, ReverseChronoPopularity: function (p) { return p.up * 1000 - p.age; }, TopRanking: function (p) { return net(p) * 1000 - p.age; }, HotRanking: hot, MostCommented: function (p) { return p.com * 1000 - p.age; } };
      if (S.mode === 'random') { c = v.slice(); var res = []; while (res.length < S.n && c.length) res.push(c.splice(Math.floor(r() * c.length), 1)[0]); return res; }
      return v.slice().sort(function (a, b) { return key[S.mode](b) - key[S.mode](a); }).slice(0, S.n);
    }
    function draw() {
      out.textContent = '';
      var res = pick();
      out.appendChild(table([t('Thread', 'Thread'), t('Age (slots)', 'Età (slot)'), t('Up', 'Su'), t('Down', 'Giù'), t('Comments', 'Commenti'), 'hot'], res.map(function (p) { return [p.id, p.age, p.up, p.dn, p.com, num(hot(p))]; })));
      var age = res.length ? res.reduce(function (a, p) { return a + p.age; }, 0) / res.length : 0, nt = res.length ? res.reduce(function (a, p) { return a + net(p); }, 0) / res.length : 0;
      out.appendChild(h('div', { class: 'ys-kpis' }, [kpi(t('Threads shown', 'Thread mostrati'), res.length), kpi(t('Mean age', 'Età media'), num(age)), kpi(t('Mean net votes', 'Voti netti medi'), num(nt))]));
      out.appendChild(h('p', { class: 'ys-lab-hint', text: t('30 synthetic threads. hot = sign(net) · log10(|net| + 1) + recency / round_decay, as in the reference; the runtime adds a deterministic jitter that lifts threads with few votes, left out here. top ranks by net votes, popularity by reactions, both with ties newest first.', '30 thread sintetici. hot = segno(netti) · log10(|netti| + 1) + freschezza / round_decay, come nel riferimento; il runtime aggiunge un jitter deterministico che solleva i thread con pochi voti, qui omesso. top ordina per voti netti, popularity per reazioni, entrambi con spareggio sul più recente.') }));
    }
    shell(host, t('One forum, several rankings', 'Un forum, più classifiche'), [
      select('recsys.content', [['random', 'random'], ['ReverseChrono', 'ReverseChrono'], ['ReverseChronoPopularity', 'ReverseChronoPopularity'], ['TopRanking', 'TopRanking'], ['HotRanking', 'HotRanking'], ['MostCommented', 'MostCommented']], 'HotRanking', function (v) { S.mode = v; draw(); }),
      slider('n_posts', 3, 15, 1, 8, null, function (v) { S.n = v; draw(); }),
      slider('round_decay', 2, 48, 2, 12, null, function (v) { S.decay = v; draw(); }),
      slider('visibility_rounds', 6, 48, 6, 36, null, function (v) { S.vis = v; draw(); })
    ], out);
    draw();
  };


  /* ---------- annotpool: toxicity annotation pool ---------- */
  LABS.annotpool = function (host) {
    var S = { w: 2, q: 64, n: 80, c: 0.4 }, out = h('div', { class: 'ys-out' });
    function draw() {
      out.textContent = '';
      var inline = S.n * S.c, pool = S.w > 0 ? S.n * S.c / S.w : inline;
      var waiting = S.w > 0 ? Math.min(S.q, S.n) : 0, spill = S.w > 0 ? Math.max(0, S.n - S.q) : 0;
      out.appendChild(bars([[t('Scored inside the request (annotation_workers = 0)', 'Calcolata dentro la richiesta (annotation_workers = 0)'), inline, num(inline) + ' s'], [t('Scored by the pool, finished before the slot ends', 'Calcolata dal pool, conclusa prima della fine dello slot'), pool, num(pool) + ' s']]));
      out.appendChild(h('div', { class: 'ys-kpis' }, [kpi(t('Time the actions of the slot wait', 'Tempo che le azioni dello slot attendono'), S.w > 0 ? '≈ 0 s' : num(inline) + ' s', S.w > 0 ? 'is-ok' : 'is-bad'), kpi(t('Texts that can wait', 'Testi che possono attendere'), waiting), kpi(t('Texts over the queue (oldest written first)', 'Testi oltre la coda (scritti prima i più vecchi)'), spill, spill ? 'is-bad' : 'is-ok'), kpi(t('Slot ends after annotations (extra)', 'Lo slot termina dopo le annotazioni (extra)'), S.w > 0 ? num(Math.max(0, pool)) + ' s' : '0 s')]));
      out.appendChild(h('p', { class: 'ys-lab-hint', text: t('Simplified: every text takes the same time to score and the workers are perfectly parallel. The rows are written in submission order, not in the order the workers finish, so the pool does not change the content of the database; the server finishes the annotations of a slot before it lets the slot end.', 'Semplificato: ogni testo richiede lo stesso tempo e i worker sono perfettamente paralleli. Le righe sono scritte nell’ordine di invio, non in quello di fine dei worker, quindi il pool non cambia il contenuto del database; il server conclude le annotazioni di uno slot prima di lasciarlo finire.') }));
    }
    shell(host, t('The annotation pool', 'Il pool di annotazione'), [
      slider('annotation_workers', 0, 8, 1, 2, null, function (v) { S.w = v; draw(); }),
      slider('annotation_queue', 8, 128, 8, 64, null, function (v) { S.q = v; draw(); }),
      slider(t('texts per slot', 'testi per slot'), 10, 200, 10, 80, null, function (v) { S.n = v; draw(); }),
      slider(t('seconds to score a text', 'secondi per valutare un testo'), 0.1, 2, 0.1, 0.4, num, function (v) { S.c = v; draw(); })
    ], out);
    draw();
  };

  /* ---------- thread: cost bounds of thread browsing ---------- */
  LABS.thread = function (host) {
    var S = { mode: 'llm', N: 120, maxn: 400, top: 6, steps: 3, chunk: 20 }, out = h('div', { class: 'ys-out' });
    function draw() {
      out.textContent = '';
      var read = S.mode === 'off' ? 0 : Math.min(S.N, S.maxn), cand = S.mode === 'off' ? 0 : Math.min(S.top, read), calls = S.mode === 'llm' ? S.steps : 0;
      out.appendChild(bars([[t('Comments in the thread', 'Commenti nel thread'), S.N, String(S.N)], [t('Comments the agent can read (thread_browse_max_nodes)', 'Commenti che l’agente può leggere (thread_browse_max_nodes)'), read, String(read)], [t('Candidates shown to the model (thread_browse_top_k)', 'Candidati mostrati al modello (thread_browse_top_k)'), cand, String(cand)]], Math.max(S.N, 1)));
      out.appendChild(h('div', { class: 'ys-kpis' }, [kpi(t('Model calls to browse (at most)', 'Chiamate al modello per navigare (al massimo)'), calls, calls ? 'is-bad' : 'is-ok'), kpi(t('Comments read in pieces of', 'Commenti letti a blocchi di'), S.chunk), kpi(t('Where the reply goes', 'Dove va la risposta'), S.mode === 'off' ? t('the post (feed only)', 'il post (solo feed)') : t('a comment chosen in the thread', 'un commento scelto nel thread'))]));
      out.appendChild(h('p', { class: 'ys-lab-hint', text: t('These settings are bounds, not measurements: they cap what browsing may read and how many model calls it may spend. With off the agent answers from the feed alone and spends none.', 'Queste impostazioni sono limiti, non misure: fissano quanto la navigazione può leggere e quante chiamate al modello può spendere. Con off l’agente risponde dal solo feed e non ne spende.') }));
    }
    shell(host, t('Browsing a thread before replying', 'Navigare un thread prima di rispondere'), [
      seg('thread_browse_mode', [['llm', 'llm'], ['off', 'off']], 'llm', function (v) { S.mode = v; draw(); }),
      slider(t('comments in the thread', 'commenti nel thread'), 5, 800, 5, 120, null, function (v) { S.N = v; draw(); }),
      slider('thread_browse_max_nodes', 50, 800, 50, 400, null, function (v) { S.maxn = v; draw(); }),
      slider('thread_browse_top_k', 1, 20, 1, 6, null, function (v) { S.top = v; draw(); }),
      slider('thread_browse_max_llm_steps', 1, 10, 1, 3, null, function (v) { S.steps = v; draw(); }),
      slider('thread_browse_chunk_size', 5, 50, 5, 20, null, function (v) { S.chunk = v; draw(); })
    ], out);
    draw();
  };

  /* ---------- repro: seeds, ids and several clients ---------- */
  LABS.repro = function (host) {
    var S = { seed: 7, other: false, multi: false, reroll: 1 }, out = h('div', { class: 'ys-out' });
    function hex(n) { var s = (n >>> 0).toString(16); return ('00000000' + s).slice(-8); }
    function ids(seed, epoch, k) { var r = rng(seed * 100003 + epoch * 977); var a = []; for (var i = 0; i < k; i++) a.push(hex(r() * 4294967296) + '-' + hex(r() * 4294967296).slice(0, 4)); return a; }
    function run(seed, mix) {
      var rows = [], r = rng(seed * 31 + 5), acts = ['post', 'comment', 'vote', 'comment', 'follow', 'vote'], idl = ids(seed, 0, 6), order = [0, 1, 2, 3, 4, 5];
      if (mix) { var m = rng(S.reroll * 911 + (mix === 2 ? 17 : 0)); order.sort(function () { return m() - 0.5; }); }
      order.forEach(function (o, i) { rows.push([i + 1, idl[o], acts[Math.floor(r() * 0 + o)]]); });
      return rows;
    }
    function draw() {
      out.textContent = '';
      var A = run(S.seed, S.multi ? 1 : 0), B = run(S.other ? S.seed + 1 : S.seed, S.multi ? 2 : 0);
      var same = JSON.stringify(A) === JSON.stringify(B);
      out.appendChild(h('div', { class: 'ys-cols2' }, [h('div', {}, [h('p', { class: 'ys-lab-title', text: t('Run A', 'Run A') }), table(['seq', 'id', t('action', 'azione')], A)]), h('div', {}, [h('p', { class: 'ys-lab-title', text: t('Run B', 'Run B') }), table(['seq', 'id', t('action', 'azione')], B)])]));
      out.appendChild(msg(same ? t('Identical: same seed, same configuration, one client — same rows with the same ids.', 'Identiche: stesso seme, stessa configurazione, un solo client — stesse righe con gli stessi id.') : (S.multi ? t('Not identical: with several clients the order in which actions reach the server inside a slot is not fixed, so ids and seq depend on timing; the content is only statistically equivalent.', 'Non identiche: con più client l’ordine in cui le azioni arrivano al server dentro uno slot non è fisso, quindi id e seq dipendono dai tempi; il contenuto è solo statisticamente equivalente.') : t('Not identical: a different seed gives a different stream of ids and decisions.', 'Non identiche: un seme diverso dà un altro flusso di id e di decisioni.')), same ? 'ok' : 'warn'));
      out.appendChild(h('p', { class: 'ys-lab-hint', text: t('Illustration: ids are derived from the seed, an epoch and a counter, and every decision of an agent from the client seed, the client name, the day, the slot and the stage, so a decision does not depend on how many random numbers other decisions drew.', 'Illustrazione: gli id derivano dal seme, da un’epoca e da un contatore, e ogni decisione di un agente dal seme del client, dal nome del client, dal giorno, dallo slot e dalla fase, così una decisione non dipende da quanti numeri casuali hanno estratto le altre.') }));
    }
    var again = h('button', { type: 'button', class: 'ys-btn ghost', text: t('Run again', 'Riesegui') });
    again.addEventListener('click', function () { S.reroll++; draw(); });
    shell(host, t('Same seed, same forum?', 'Stesso seme, stesso forum?'), [
      slider('seed', 1, 20, 1, 7, null, function (v) { S.seed = v; draw(); }),
      check(t('Run B uses another seed', 'La run B usa un altro seme'), false, function (v) { S.other = v; draw(); }),
      check(t('Several clients (arrival order not fixed)', 'Più client (ordine di arrivo non fisso)'), false, function (v) { S.multi = v; draw(); }),
      h('div', { class: 'ys-btnrow' }, [again])
    ], out);
    draw();
  };

  /* ---------- lengthrule: reply length enforcement ---------- */
  LABS.lengthrule = function (host) {
    var SAMPLE = 'I get why people are split on this. The original post makes a fair point about moderation, but it skips the cost for small communities. Volunteers burn out quickly when every thread needs a ruling. Maybe a slower, rule-first approach would age better, and I would be curious to see numbers from other forums that tried it.';
    var S = { chars: 220, sent: 2, tries: 1, ok: true, trim: true }, out = h('div', { class: 'ys-out' });
    function sentences(x) { return x.match(/[^.!?]+[.!?]*/g).map(function (a) { return a.trim(); }).filter(Boolean); }
    function trimTo(x) { var ss = sentences(x).slice(0, S.sent), r = ss.join(' '); if (r.length > S.chars) { r = r.slice(0, S.chars); r = r.slice(0, Math.max(r.lastIndexOf(' '), 1)).replace(/[ ,;:]+$/, '') + '…'; } return r; }
    function draw() {
      out.textContent = '';
      var len = SAMPLE.length, ns = sentences(SAMPLE).length, over = len > S.chars || ns > S.sent, res, verdict;
      if (!over) { res = SAMPLE; verdict = t('within the limits: kept as written', 'dentro i limiti: tenuta com’è'); }
      else if (S.tries > 0 && S.ok) { res = t('(the model rewrites it shorter, within ' + S.tries + ' attempt' + (S.tries > 1 ? 's' : '') + ')', '(il modello la riscrive più corta, entro ' + S.tries + ' tentativ' + (S.tries > 1 ? 'i' : 'o') + ')'); verdict = t('rewritten by the model', 'riscritta dal modello'); }
      else if (S.trim) { res = trimTo(SAMPLE); verdict = t('trimmed (reply_trim_fallback_enabled)', 'tagliata (reply_trim_fallback_enabled)'); }
      else { res = SAMPLE; verdict = t('left too long (no trim fallback)', 'lasciata troppo lunga (senza taglio di ripiego)'); }
      out.appendChild(h('p', { class: 'ys-lab-hint', text: t('Reply written by the model (' + len + ' characters, ' + ns + ' sentences):', 'Risposta scritta dal modello (' + len + ' caratteri, ' + ns + ' frasi):') }));
      out.appendChild(msg(SAMPLE));
      out.appendChild(h('div', { class: 'ys-kpis' }, [kpi(t('Limit', 'Limite'), S.chars + ' / ' + S.sent), kpi(t('Over the limit?', 'Oltre il limite?'), over ? t('yes', 'sì') : t('no', 'no'), over ? 'is-bad' : 'is-ok'), kpi(t('Outcome', 'Esito'), verdict)]));
      out.appendChild(h('p', { class: 'ys-lab-hint', text: t('Stored reply:', 'Risposta salvata:') }));
      out.appendChild(msg(res, 'ok'));
    }
    shell(host, t('Short replies, by rule', 'Risposte brevi, per regola'), [
      slider('comment_max_chars', 60, 500, 10, 220, null, function (v) { S.chars = v; draw(); }),
      slider('comment_max_sentences', 1, 5, 1, 2, null, function (v) { S.sent = v; draw(); }),
      slider('reply_rewrite_max_attempts', 0, 3, 1, 1, null, function (v) { S.tries = v; draw(); }),
      check(t('The model manages to shorten it', 'Il modello riesce ad accorciarla'), true, function (v) { S.ok = v; draw(); }),
      check('reply_trim_fallback_enabled', true, function (v) { S.trim = v; draw(); })
    ], out);
    draw();
  };


  LABS.opinions = function (host) {
    var S = { eps: 0.25, mu: 0.5, theta: 0, n: 60, step: 0, timer: null, ops: [], seed: 4 }, out = h('div', { class: 'ys-out' }), rnd;
    function reset() { stop(); rnd = rng(S.seed); S.ops = []; for (var i = 0; i < S.n; i++) S.ops.push(rnd()); S.step = 0; draw(); }
    function stop() { if (S.timer) { clearInterval(S.timer); S.timer = null; } }
    function bc(x, y) { if (Math.abs(y - x) > S.eps) { if (S.theta) return x > y ? Math.min(x + S.theta, 1) : Math.max(x - S.theta, 0); return x; } return x + S.mu * (y - x); }
    function tick(k) { for (var q = 0; q < k; q++) { var i = Math.floor(rnd() * S.n), j = Math.floor(rnd() * S.n); if (i === j) continue; S.ops[i] = bc(S.ops[i], S.ops[j]); S.step++; } }
    function draw() {
      out.textContent = '';
      var B = 20, h2 = []; for (var b = 0; b < B; b++) h2.push(0);
      S.ops.forEach(function (v) { h2[Math.min(B - 1, Math.floor(v * B))]++; });
      var s = svg(480, 140), m = Math.max.apply(null, h2.concat([1]));
      h2.forEach(function (c, k) { sv(s, 'rect', { x: 12 + k * 22.8, y: 118 - c / m * 100, width: 20, height: c / m * 100, rx: 3, fill: 'var(--accent)', opacity: 0.85 }); });
      [0, 0.5, 1].forEach(function (v) { sv(s, 'text', { x: 12 + v * 456, y: 134, 'text-anchor': v === 0 ? 'start' : v === 1 ? 'end' : 'middle', 'font-size': 9, fill: 'var(--muted)' }, String(v)); });
      out.appendChild(s);
      var sorted = S.ops.slice().sort(function (a, b) { return a - b; }), clusters = 1; for (var i = 1; i < sorted.length; i++) if (sorted[i] - sorted[i - 1] > 0.05) clusters++;
      var mean = S.ops.reduce(function (a, b) { return a + b; }, 0) / S.n, sd = Math.sqrt(S.ops.reduce(function (a, b) { return a + (b - mean) * (b - mean); }, 0) / S.n);
      out.appendChild(h('div', { class: 'ys-kpis' }, [kpi(t('Interactions', 'Interazioni'), S.step), kpi(t('Clusters (gap > 0.05)', 'Gruppi (distanza > 0,05)'), clusters), kpi(t('Spread (std)', 'Dispersione (dev. std)'), num(sd))]));
      out.appendChild(h('p', { class: 'ys-lab-hint', text: t('Each interaction is one agent (reader) reading another (author) on a topic. If their opinions are within epsilon the reader moves a fraction mu towards the author; otherwise it stays, or, if theta is not 0, steps away from the author by theta (clamped to [0, 1]). Same rule as the bounded_confidence model; in a run the topic of a message decides who interacts.', 'Ogni interazione è un agente (lettore) che legge un altro (autore) su un argomento. Se le loro opinioni distano meno di epsilon il lettore si sposta di una frazione mu verso l’autore; altrimenti resta fermo oppure, se theta non è 0, si allontana dall’autore di theta (limitato a [0, 1]). Stessa regola del modello bounded_confidence; in una run è l’argomento del messaggio a decidere chi interagisce.') }));
    }
    var play = h('button', { type: 'button', class: 'ys-btn', text: t('▶ Play', '▶ Avvia') });
    play.addEventListener('click', function () { if (S.timer) { stop(); return; } S.timer = setInterval(function () { tick(30); draw(); if (S.step > 6000) stop(); }, 80); });
    var one = h('button', { type: 'button', class: 'ys-btn ghost', text: t('+100 interactions', '+100 interazioni') });
    one.addEventListener('click', function () { stop(); tick(100); draw(); });
    var rs = h('button', { type: 'button', class: 'ys-btn ghost', text: t('Reset', 'Azzera') });
    rs.addEventListener('click', reset);
    shell(host, t('Opinions that attract (and repel)', 'Opinioni che si attraggono (e si respingono)'), [
      slider('epsilon', 0.05, 0.6, 0.01, 0.25, num, function (v) { S.eps = v; }),
      slider('mu', 0.05, 0.5, 0.01, 0.5, num, function (v) { S.mu = v; }),
      slider('theta', 0, 0.1, 0.005, 0, num, function (v) { S.theta = v; }),
      h('div', { class: 'ys-btnrow' }, [play, one, rs])
    ], out);
    reset();
  };


  /* ---------- boot ---------- */
  function boot() {
    Array.prototype.forEach.call(doc.querySelectorAll('.ys-lab[data-lab]'), function (el) {
      var f = LABS[el.getAttribute('data-lab')];
      if (!f) return;
      try { f(el); } catch (e) { el.textContent = 'Interactive explainer unavailable.'; if (window.console) console.error(e); }
    });
  }
  if (doc.readyState === 'loading') doc.addEventListener('DOMContentLoaded', boot); else boot();
})();

