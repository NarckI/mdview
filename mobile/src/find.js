// Search and replace in a text. A regular expression that could take long runs in a worker (findworker.js), because
// one like (a+)+$ may never end and nothing can stop it on the page.

function compile(query, { regex = false, caseSensitive = false } = {}) {
  return new RegExp(regex ? query : query.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), caseSensitive ? "gu" : "giu");
}

// Plain-text search used by the editor's find/replace. Returns [[start, end], ...].
export function findAll(text, query, { regex = false, caseSensitive = false, limit = 5000 } = {}) {
  if (!query) return { matches: [] };
  let re;
  try {
    re = compile(query, { regex, caseSensitive });
  } catch (e) {
    return { matches: [], error: "Invalid regular expression" };
  }
  const matches = [];
  let m;
  while ((m = re.exec(text))) {
    if (m[0].length === 0) {   // a whole character on: from inside an emoji the "u" flag goes back to its start
      re.lastIndex = m.index + (text.codePointAt(m.index) > 0xffff ? 2 : 1);
      continue;
    }
    matches.push([m.index, m.index + m[0].length]);
    if (matches.length >= limit) return { matches, more: true, re };
  }
  return { matches, re };
}

// What a regex replacement gives for the match at a position: like String.replace, but the pattern still sees the
// text around the match (lookahead, lookbehind, \b, ^).
export function replacer(text, re, replacement) {
  const at = new RegExp(re.source, re.flags.replace("g", "y"));
  return (start) => {
    at.lastIndex = start;
    const m = at.exec(text);
    if (!m) return null;
    return replacement.replace(/\$(?:([$&`'])|<([^>]*)>|(\d\d?))/g, (all, sign, name, digits) => {
      if (sign) return sign === "$" ? "$" : sign === "&" ? m[0] : sign === "`" ? text.slice(0, start) : text.slice(start + m[0].length);
      if (name !== undefined) return m.groups ? m.groups[name] ?? "" : all;
      for (const n of [digits, digits[0]]) if (+n > 0 && +n < m.length) return (m[+n] ?? "") + digits.slice(n.length);
      return all;
    });
  };
}

// (a, b) => the text that takes the place of the match text[a, b].
export function replacement(text, query, rep, opts) {
  if (!opts.regex) return () => rep;
  const expand = replacer(text, compile(query, opts), rep);
  return (a, b) => expand(a) ?? text.slice(a, b);
}

// Every match replaced: `out` takes the place of text[first, end]. n: how many.
export function replaceMatches(text, query, rep, opts) {
  const { matches, error } = findAll(text, query, { ...opts, limit: Infinity });
  if (error || !matches.length) return { n: 0, error };
  const first = matches[0][0], replace = replacement(text, query, rep, opts), out = [];
  let last = first;
  for (const [a, b] of matches) { out.push(text.slice(last, a), replace(a, b)); last = b; }
  return { n: matches.length, first, end: last, out: out.join("") };
}

// The work of one search: a replacement text makes it a Replace All.
export function work({ text, query, opts, rep }) {
  if (rep !== undefined) return replaceMatches(text, query, rep, opts);
  const { matches, more, error } = findAll(text, query, opts);
  return { matches, more, error };
}

// Whether an expression takes about the same short time at every place of a text: nothing repeats in it, and there are
// few choices to try in every combination.
export function isQuick(source) {
  let choices = 0;
  for (const [mark] of source.matchAll(/\\[^]|\[(?:\\[^]|[^\]\\])*\]|\(\?|[*+{?|]/g)) {
    if ("*+{".includes(mark) || ("?|".includes(mark) && ++choices > 6)) return false;
  }
  return true;
}

const LOAD_MS = 5000;
// One search at a time: run(job, done) forgets the one before and calls done(result), at once or later
// (result.late). A search in the worker ends after job.wait ms with result.slow.
export function searcher(file = "findworker.js") {
  let worker = null, ready = false, broken = false, job = null, timer = 0;
  function drop() { worker?.terminate(); worker = null; ready = false; }
  function stop() {
    clearTimeout(timer);
    if (job?.sent) drop();   // it may be busy for ever
    job = null;
  }
  function finish(result) {
    const { done } = job;
    clearTimeout(timer);
    job = null;
    done({ ...result, late: true });
  }
  function failed() {   // no worker here: search on the page, as without one
    broken = true;
    drop();
    if (job) finish(work(job));
  }
  function send() {
    clearTimeout(timer);
    job.sent = true;
    const { text, query, opts, rep, wait } = job;
    worker.postMessage({ text, query, opts, rep });
    timer = setTimeout(() => { drop(); finish({ matches: [], n: 0, slow: true, error: "Took too long" }); }, wait);
  }
  function begin() {
    if (ready) return send();
    timer = setTimeout(failed, LOAD_MS);
    if (worker) return;
    try {
      const mine = worker = new Worker(file);
      mine.onmessage = ({ data }) => {
        if (mine !== worker) return;
        if (data.ready) { ready = true; if (job && !job.sent) send(); }
        else if (job?.sent) finish(data);
      };
      mine.onerror = (e) => {
        e.preventDefault();
        if (mine !== worker) return;
        if (!ready) return failed();
        drop();
        if (job?.sent) finish({ matches: [], n: 0, error: "Search failed" });
      };
    } catch { failed(); }
  }
  return {
    run(next, done) {
      stop();
      let valid = true;
      if (next.opts.regex) try { compile(next.query, next.opts); } catch { valid = false; }
      if (broken || !valid || !next.query || !next.opts.regex || isQuick(next.query)) return done(work(next));
      job = { wait: 1500, ...next, done };
      timer = setTimeout(begin);   // a change by code and the search after it ask twice
    },
    busy: () => !!job,
    stop,
    close() { stop(); drop(); },
  };
}
