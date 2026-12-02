/* Kànjiàn: runs before the page is drawn, so the loading screen never flashes.

   On the home screen (<html data-loader>), show the loading screen when the visitor
   arrives from elsewhere or reloads, but not when they come back to it from another
   page of the site or with the browser's back button. kanjian.js clears it. Without
   scripts it never appears, and the stylesheet clears it after a few seconds if
   kanjian.js does not. */
(function () {
  'use strict';
  var root = document.documentElement;
  if (!root.hasAttribute('data-loader')) { return; }
  var how = '';
  try { how = window.performance.getEntriesByType('navigation')[0].type; } catch (e) { /* older browsers */ }
  var fromHere = false;
  try { fromHere = !!document.referrer && new URL(document.referrer).origin === window.location.origin; } catch (e) { /* no referrer */ }
  if (how === 'back_forward' || (fromHere && how !== 'reload')) { return; }
  root.classList.add('is-loading');
})();
