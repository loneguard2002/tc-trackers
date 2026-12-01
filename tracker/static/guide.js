// Help page: pictures show as small previews that grow in place; "Show all" switches a whole section.
(function () {
  'use strict';

  function setLarge(wrap, large) {
    var button = wrap.querySelector('.guide-zoom');
    wrap.classList.toggle('is-large', large);
    if (!button) return;
    button.setAttribute('aria-pressed', large ? 'true' : 'false');
    button.setAttribute('aria-label', (large ? 'Reduce picture: ' : 'Enlarge picture: ') + (button.dataset.title || ''));
  }

  function syncAll(section) {
    var wraps = section.querySelectorAll('.guide-shot-wrap');
    var all = wraps.length > 0 && section.querySelectorAll('.guide-shot-wrap.is-large').length === wraps.length;
    section.querySelectorAll('.guide-zoom-all').forEach(function (button) {
      button.setAttribute('aria-pressed', all ? 'true' : 'false');
      var text = button.querySelector('.guide-zoom-all-text');
      if (text) text.textContent = all ? 'Show all pictures small' : 'Show all pictures large';
    });
  }

  function init() {
    document.querySelectorAll('.guide-section').forEach(function (section) {
      var wraps = section.querySelectorAll('.guide-shot-wrap');
      if (!wraps.length) return;
      section.classList.add('guide-zoomable');
      wraps.forEach(function (wrap) {
        var img = wrap.querySelector('.guide-shot');
        var button = wrap.querySelector('.guide-zoom');
        if (img) wrap.style.setProperty('--natural', img.getAttribute('width') || '1440');
        if (button) button.hidden = false;
        function toggle() {
          setLarge(wrap, !wrap.classList.contains('is-large'));
          syncAll(section);
        }
        if (img) img.addEventListener('click', toggle);
        if (button) button.addEventListener('click', toggle);
      });
      section.querySelectorAll('.guide-zoom-all').forEach(function (button) {
        button.hidden = false;
        button.addEventListener('click', function () {
          var large = button.getAttribute('aria-pressed') !== 'true';
          wraps.forEach(function (wrap) { setLarge(wrap, large); });
          syncAll(section);
        });
      });
    });
    // Previews changed the heights, so bring a linked step back into view.
    if (location.hash.length > 1) {
      try {
        var target = document.getElementById(decodeURIComponent(location.hash.slice(1)));
        if (target) target.scrollIntoView();
      } catch (e) { /* a malformed hash does nothing */ }
    }
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
