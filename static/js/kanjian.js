/* Kànjiàn: loading screen, handscroll viewer and read-aloud.

   Every page works without this script. On the home screen it clears the loading
   screen once the painting on the wall has loaded. On a work page it adds three things:
   - a handscroll opens at its right-hand end (where it starts) and can be dragged;
   - a handscroll's parts can be stepped through one at a time, right to left, the
     scroll moving to each part; dragging the scroll brings up the notes for the part
     in view;
   - "Read aloud" reads the introduction, then the scroll part by part as it unrolls,
     then the rest, using Ava for English when it is installed and a Mandarin voice
     for Chinese. */
(function () {
  'use strict';

  var root = document.documentElement;
  var pageLang = root.getAttribute('data-lang') === 'zh' ? 'zh-CN' : 'en-US';
  var stringsEl = document.getElementById('kj-strings');
  var S = stringsEl ? JSON.parse(stringsEl.textContent) : {};
  var still = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);

  /* ---------- loading screen (home screen only; boot.js decides to show it) ------ */
  function clearLoader() {
    var shortest = still ? 500 : 1700;   // ms from the start of the visit: long enough to be seen
    var longest = 4000;                  // never wait longer than this for the painting
    var leaving = still ? 250 : 950;     // how long the screen takes to unroll away
    var art = document.querySelector('.home-hero-image');
    var done = false;

    function finish() {
      if (done) { return; }
      done = true;
      root.classList.add('is-loaded');
      window.setTimeout(function () { root.classList.remove('is-loading', 'is-loaded'); }, leaving);
    }
    function soon() { window.setTimeout(finish, Math.max(0, shortest - window.performance.now())); }

    if (!art || art.complete) { soon(); } else {
      art.addEventListener('load', soon);
      art.addEventListener('error', soon);
    }
    window.setTimeout(finish, Math.max(0, longest - window.performance.now()));
    // A click or a key skips it.
    document.addEventListener('pointerdown', finish, { once: true });
    document.addEventListener('keydown', finish, { once: true });
  }

  if (root.classList.contains('is-loading')) { clearLoader(); }

  /* ---------- handscroll viewer ---------------------------------------------- */
  function setUpScroll(frame) {
    // Handscrolls are read from right to left, so start at the right-hand end.
    function toStart() { frame.scrollLeft = frame.scrollWidth; }
    var img = frame.querySelector('img');
    if (img && !img.complete) { img.addEventListener('load', toStart); }
    toStart();

    // Drag with a mouse to unroll (touch and trackpads already scroll sideways).
    var startX = 0;
    var startLeft = 0;
    var dragging = false;
    frame.addEventListener('pointerdown', function (event) {
      if (event.pointerType !== 'mouse' || event.button !== 0) { return; }
      dragging = true;
      startX = event.clientX;
      startLeft = frame.scrollLeft;
      frame.classList.add('is-dragging');
      frame.setPointerCapture(event.pointerId);
      event.preventDefault();
    });
    frame.addEventListener('pointermove', function (event) {
      if (dragging) { frame.scrollLeft = startLeft - (event.clientX - startX); }
    });
    function stopDrag() { dragging = false; frame.classList.remove('is-dragging'); }
    frame.addEventListener('pointerup', stopDrag);
    frame.addEventListener('pointercancel', stopDrag);

    // Arrow keys move along the scroll when it has focus.
    frame.addEventListener('keydown', function (event) {
      var step = frame.clientWidth * 0.6;
      if (event.key === 'ArrowLeft') { frame.scrollBy({ left: -step, behavior: 'smooth' }); event.preventDefault(); }
      if (event.key === 'ArrowRight') { frame.scrollBy({ left: step, behavior: 'smooth' }); event.preventDefault(); }
    });
  }

  Array.prototype.forEach.call(document.querySelectorAll('[data-scroll-start="right"]'), setUpScroll);

  /* ---------- unrolling a handscroll part by part --------------------------------- */
  function setUpUnroll(section) {
    var parts = Array.prototype.slice.call(section.querySelectorAll('.unroll-part'));
    if (!parts.length) { return null; }
    var frame = document.querySelector('.viewer-frame[data-scroll-start]');
    var canvas = frame && frame.querySelector('.viewer-canvas');
    var img = canvas && canvas.querySelector('.viewer-image');
    var mark = canvas && canvas.querySelector('.viewer-mark');
    var count = section.querySelector('.unroll-count');
    var nextButton = section.querySelector('[data-unroll="next"]');
    var prevButton = section.querySelector('[data-unroll="prev"]');
    var smooth = !still;
    // Where each part lies: [start, end] in percent of the image width from its right edge.
    var spans = parts.map(function (li) {
      var at = (li.getAttribute('data-at') || '').split(' ').map(Number);
      return at.length === 2 && !isNaN(at[0]) && !isNaN(at[1]) ? at : null;
    });
    var current = -1;
    var following = false;   // true while the visitor is moving the scroll themselves
    var pending = false;

    section.classList.add('is-stepping');
    section.querySelector('.unroll-controls').hidden = false;

    // A part's left and right edges in the frame's scrolling coordinates, in pixels.
    function edges(span) {
      var left = canvas.offsetLeft;
      var width = img.offsetWidth;
      return { right: left + width * (1 - span[0] / 100), left: left + width * (1 - span[1] / 100) };
    }

    function moveTo(span) {
      if (!canvas || !span) { return; }
      var e = edges(span);
      var view = frame.clientWidth;
      // A part narrower than the view is centred in it; a wider one starts at its right edge.
      var target = e.right - e.left <= view ? (e.left + e.right - view) / 2 : e.right - view;
      target = Math.max(0, Math.min(target, frame.scrollWidth - view));
      following = false;
      if (Math.abs(target - frame.scrollLeft) >= 2) {
        frame.scrollTo({ left: target, behavior: smooth ? 'smooth' : 'auto' });
      }
    }

    function show(i, move) {
      i = Math.max(0, Math.min(parts.length - 1, i));
      if (i !== current) {
        current = i;
        parts.forEach(function (li, j) { li.classList.toggle('is-current', j === i); });
        count.textContent = S.unroll_count.replace('{n}', i + 1).replace('{total}', parts.length);
        prevButton.disabled = i === 0;
        nextButton.disabled = i === parts.length - 1;
        if (mark) {
          mark.hidden = !spans[i];
          if (spans[i]) {
            mark.style.right = spans[i][0] + '%';
            mark.style.width = (spans[i][1] - spans[i][0]) + '%';
          }
        }
      }
      if (move !== false) { moveTo(spans[i]); }
    }

    // The part under the middle of the view, keeping the current one while it is there.
    function partInView() {
      var centre = 100 * (1 - (frame.scrollLeft + frame.clientWidth / 2 - canvas.offsetLeft) / img.offsetWidth);
      var best = -1;
      var bestGap = Infinity;
      spans.forEach(function (span, j) {
        if (!span) { return; }
        var gap = centre < span[0] ? span[0] - centre : Math.max(0, centre - span[1]);
        if (gap === 0 && j === current) { gap = -1; }
        if (gap < bestGap) { best = j; bestGap = gap; }
      });
      return best;
    }

    if (canvas) {
      ['pointerdown', 'wheel', 'touchstart', 'keydown'].forEach(function (type) {
        frame.addEventListener(type, function () { following = true; }, { passive: true });
      });
      frame.addEventListener('scroll', function () {
        if (!following || pending) { return; }
        pending = true;
        window.requestAnimationFrame(function () {
          pending = false;
          var j = partInView();
          if (j >= 0 && j !== current) { show(j, false); }
        });
      }, { passive: true });
    }

    nextButton.addEventListener('click', function () { show(current + 1); });
    prevButton.addEventListener('click', function () { show(current - 1); });
    show(0, false);
    return {
      showPart: function (li) {
        var i = parts.indexOf(li);
        if (i >= 0) { show(i); }
      },
    };
  }

  var unrollSection = document.querySelector('.unroll');
  var unroll = unrollSection ? setUpUnroll(unrollSection) : null;

  /* ---------- read aloud ---------------------------------------------------- */
  var synth = window.speechSynthesis;
  var supported = !!(synth && window.SpeechSynthesisUtterance);
  var voices = [];
  function loadVoices() { voices = synth.getVoices() || []; }
  if (supported) {
    loadVoices();
    if (synth.addEventListener) { synth.addEventListener('voiceschanged', loadVoices); }
  }

  // Named voices to use when installed, by language family, best first: Ava for
  // English; Tingting, the standard macOS Mandarin voice, for Chinese (rather than
  // whichever novelty voice happens to be listed first). macOS lists the same voice
  // as "Ava", "Ava (Enhanced)" or "Ava (Premium)"; the better quality wins.
  var PREFERRED = { en: ['ava'], zh: ['tingting', 'meijia'] };

  function preferredBonus(voice, family) {
    var wants = PREFERRED[family] || [];
    var name = (voice.name || '').toLowerCase();
    for (var i = 0; i < wants.length; i += 1) {
      if (name === wants[i] || name.indexOf(wants[i] + ' ') === 0) {
        var bonus = 10 - i;
        if (name.indexOf('premium') !== -1) { return bonus + 0.2; }
        if (name.indexOf('enhanced') !== -1) { return bonus + 0.1; }
        return bonus;
      }
    }
    return 0;
  }

  function voiceFor(lang) {
    var wanted = lang.toLowerCase();
    var family = wanted.split('-')[0];
    if (family === 'zh' && wanted === 'zh') { wanted = 'zh-cn'; }
    var best = null;
    var bestScore = 0;
    voices.forEach(function (voice) {
      var tag = (voice.lang || '').replace('_', '-').toLowerCase();
      var score = 0;
      if (tag === wanted) { score = 4; }
      else if (family === 'zh' && (tag === 'zh' || tag.indexOf('zh-hans') === 0 || tag === 'cmn-cn')) { score = 3; }
      else if (family === 'zh' && (tag === 'zh-sg' || tag === 'zh-tw')) { score = 2; }   // Mandarin; never Cantonese (zh-HK)
      else if (family === 'en' && tag.split('-')[0] === 'en') { score = 2; }
      if (score) { score += preferredBonus(voice, family); }
      if (score && voice.localService) { score += 0.5; }
      if (score > bestScore) { best = voice; bestScore = score; }
    });
    return best;
  }

  /* An element's text as runs of one language each. Chinese inside English is
     wrapped in <span lang="zh">, so those runs get a Mandarin voice. */
  function partsOf(element) {
    var parts = [];
    element.childNodes.forEach(function (node) {
      if (node.nodeType === 1 && node.hasAttribute('data-noread')) { return; }   // citation numbers
      var text = (node.textContent || '').replace(/\s+/g, ' ').trim();
      if (!text || !/[\p{L}\p{N}]/u.test(text)) { return; }   // nothing to say in bare punctuation
      var lang = node.nodeType === 1 && node.getAttribute('lang') ? node.getAttribute('lang') : pageLang;
      parts.push({ text: text, lang: lang, element: element });
    });
    return parts;
  }

  var button = document.getElementById('btn-read');
  if (!button) { return; }
  var label = document.getElementById('btn-read-text');
  var status = document.getElementById('read-status');
  button.parentElement.hidden = false;

  var token = 0;
  var keep = [];   // Chrome drops "end" events of utterances that were garbage-collected
  var watchdog = null;

  function setReading(on) {
    button.setAttribute('aria-pressed', on ? 'true' : 'false');
    label.textContent = on ? S.stop_reading : S.read_aloud;
    if (!on) {
      Array.prototype.forEach.call(document.querySelectorAll('.is-reading'), function (el) {
        el.classList.remove('is-reading');
      });
    }
  }

  function stop() {
    token += 1;
    keep = [];
    window.clearTimeout(watchdog);
    if (supported) { synth.cancel(); }
    setReading(false);
  }

  function readAll() {
    var heading = document.querySelector('.work-header h1');
    // The title and introduction first, then a scroll's parts as it unrolls, then the rest.
    var all = Array.prototype.slice.call(document.querySelectorAll('[data-read]'));
    var intro = all.filter(function (el) { return el.classList.contains('intro'); });
    var tour = all.filter(function (el) { return !!el.closest('.unroll'); });
    var rest = all.filter(function (el) { return intro.indexOf(el) < 0 && tour.indexOf(el) < 0; });
    var items = [heading].concat(intro, tour, rest);
    var parts = [];
    items.forEach(function (el) { if (el) { parts = parts.concat(partsOf(el)); } });
    stop();
    var mine = token;
    setReading(true);

    function speak(i) {
      if (mine !== token) { return; }
      Array.prototype.forEach.call(document.querySelectorAll('.is-reading'), function (el) {
        el.classList.remove('is-reading');
      });
      if (i >= parts.length) { setReading(false); return; }
      var part = parts[i];
      part.element.classList.add('is-reading');
      var scrollPart = unroll && part.element.closest('.unroll-part');
      if (scrollPart) { unroll.showPart(scrollPart); }   // unroll the scroll to the part being read
      var utterance = new window.SpeechSynthesisUtterance(part.text);
      var voice = voiceFor(part.lang);
      var settled = false;
      utterance.lang = voice ? voice.lang : part.lang;
      if (voice) { utterance.voice = voice; }
      function next() {
        if (settled || mine !== token) { return; }
        settled = true;
        window.clearTimeout(watchdog);
        speak(i + 1);
      }
      utterance.onstart = function () { window.clearTimeout(watchdog); };
      utterance.onend = next;
      utterance.onerror = next;
      keep.push(utterance);
      // Some browsers accept speak() but never start (no voice installed).
      watchdog = window.setTimeout(function () {
        if (settled || mine !== token) { return; }
        stop();
        status.textContent = S.no_speech;
      }, 8000);
      synth.speak(utterance);
    }
    speak(0);
  }

  button.addEventListener('click', function () {
    status.textContent = '';
    if (!supported) { status.textContent = S.no_speech; return; }
    if (button.getAttribute('aria-pressed') === 'true') { stop(); } else { readAll(); }
  });
  window.addEventListener('pagehide', stop);
})();
