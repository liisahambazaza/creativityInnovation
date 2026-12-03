/* Kànjiàn built as plain files (GitHub Pages): the front door. The app picks Chinese or
   English from the languages the browser asks for; a static host cannot, so this does
   the same here, before the page is drawn, and goes on to those pages. The page lists
   them as <link rel="alternate" hreflang>, with the app's default as x-default. */
(function () {
  'use strict';
  function pageIn(lang) {
    var link = document.querySelector('link[rel="alternate"][hreflang="' + lang + '"]');
    return link ? link.href : '';
  }
  var asked = navigator.languages || [navigator.language || ''];
  var target = '';
  for (var i = 0; i < asked.length && !target; i++) {
    var lang = String(asked[i]).split('-')[0].toLowerCase();
    if (/^[a-z]{2,3}$/.test(lang)) { target = pageIn(lang); }
  }
  target = target || pageIn('x-default');
  if (target) { window.location.replace(target); }
})();
