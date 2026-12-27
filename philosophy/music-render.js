/* ============================================================
   MUSIC JOURNAL — RENDERER
   Reads MUSIC from music-data.js (rebuilt daily from the Google Doc
   by scripts/sync_music.py) and builds the four lists plus the stats.
   You should never need to edit this file or music-data.js —
   edit the Google Doc instead.
   ============================================================ */
(function () {
  'use strict';

  var START = new Date(2025, 1, 1); /* February 1st, 2025 = day 1 */
  var CODE_NAMES = {
    'Unf.': 'Unfamiliar',
    'Aqt.': 'Acquainted',
    'Fam.': 'Familiar',
    'VFam.': 'Very familiar'
  };

  function esc(str) {
    return String(str).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function byName(a, b) {
    return a.localeCompare(b, undefined, { sensitivity: 'base' });
  }

  function codeBadge(code) {
    if (!code) return '';
    var full = code.split('/').map(function (c) { return CODE_NAMES[c] || c; }).join(' / ');
    return ' <abbr class="code" title="' + esc(full) + '">' + esc(code) + '</abbr>';
  }
  function discogBadge(on) {
    return on ? ' <abbr class="discog" title="Discography downloaded">D</abbr>' : '';
  }
  function card(tagHTML, sub, lis, notes) {
    return '<div class="genre-card reveal">' +
      '<h4>' + tagHTML + '</h4>' +
      (sub ? '<p class="card-sub">' + esc(sub) + '</p>' : '') +
      '<ul>' + lis.join('') + '</ul>' +
      (notes && notes.length ? notes.map(function (n) { return '<p class="card-note">' + esc(n) + '</p>'; }).join('') : '') +
      '</div>';
  }
  function fill(id, cards) {
    var el = document.getElementById(id);
    if (!el) return;
    el.innerHTML = cards.length ? cards.join('')
      : '<p style="color:var(--c-text-dim); text-align:center; grid-column:1/-1;">Nothing here yet.</p>';
  }

  /* Listened / yet to hear — one card per genre, in the doc's genre order */
  function genreCards(genres, heard) {
    return genres.map(function (g) {
      var list = g.artists.filter(function (a) { return !!a.heard === heard; })
        .sort(function (a, b) { return byName(a.name, b.name); });
      if (!list.length) return null;
      var lis = list.map(function (a) {
        return '<li>' + esc(a.name) + (heard ? codeBadge(a.code) + discogBadge(a.discog) : '') + '</li>';
      });
      return card('<span class="genre-tag">' + esc(g.name) + '</span>', g.subtitle, lis);
    }).filter(Boolean);
  }

  /* Owned CDs — one card per artist, alphabetical */
  function ownedCards(owned) {
    return owned.map(function (a) {
      var lis = a.items.map(function (it) {
        var extra = it.discs ? ' <span class="discs">' + it.discs + ' discs</span>' : codeBadge(it.code);
        return '<li>' + esc(it.title) + extra + '</li>';
      });
      return card('<span class="artist-name">' + esc(a.artist) + '</span>', '', lis);
    });
  }

  /* Wishlist — one card per artist, alphabetical; ★ = especially wanted */
  function wishCards(wish) {
    return wish.map(function (a) {
      var lis = a.items.map(function (it) {
        return '<li' + (it.star ? ' class="star"' : '') + '>' +
          (it.star ? '<span class="star-mark" aria-label="Especially wanted">&#9733;</span> ' : '') +
          esc(it.title) + '</li>';
      });
      return card('<span class="artist-name">' + esc(a.artist) + '</span>', '', lis, a.notes);
    });
  }

  function setText(id, value) {
    var el = document.getElementById(id);
    if (el && value !== undefined && value !== null) el.textContent = value;
  }

  function revealNewCards(root) {
    var cards = root.querySelectorAll('.reveal:not(.visible)');
    if (!cards.length) return;
    if (!('IntersectionObserver' in window)) {
      cards.forEach(function (el) { el.classList.add('visible'); });
      return;
    }
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) {
        if (e.isIntersecting) { e.target.classList.add('visible'); io.unobserve(e.target); }
      });
    }, { threshold: 0.12 });
    cards.forEach(function (el) { io.observe(el); });
  }

  function init() {
    if (typeof MUSIC === 'undefined') {
      console.error('music-data.js did not load — check the <script> order.');
      return;
    }
    fill('heard-grid', genreCards(MUSIC.genres, true));
    fill('unheard-grid', genreCards(MUSIC.genres, false));
    fill('owned-grid', ownedCards(MUSIC.owned || []));
    fill('wishlist-grid', wishCards(MUSIC.wishlist || []));

    /* Stats: days since Feb 1 2025 (day 1), one album a day,
       one playlist per artist heard. */
    var today = new Date(); today.setHours(0, 0, 0, 0);
    var days = Math.floor((today - START) / 86400000) + 1;
    var heard = 0, total = 0;
    MUSIC.genres.forEach(function (g) {
      g.artists.forEach(function (a) { total++; if (a.heard) heard++; });
    });
    setText('stat-artists', total);
    setText('stat-albums', days);
    setText('stat-playlists', heard);
    setText('stat-days', days);

    var c = MUSIC.counts || {};
    setText('owned-count', (c.owned_albums || 0) + ' albums \u00b7 ' + (c.owned_artists || 0) + ' artists');
    if (MUSIC.synced) {
      var d = new Date(MUSIC.synced + 'T12:00:00');
      setText('music-synced', 'Lists last updated ' + d.toLocaleDateString(undefined, { month: 'long', day: 'numeric', year: 'numeric' }) + '.');
    }
    revealNewCards(document);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
