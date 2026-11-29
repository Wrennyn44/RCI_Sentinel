(function () {
  var storageKey = 'sentinel-theme';
  var mediaQuery = window.matchMedia
    ? window.matchMedia('(prefers-color-scheme: light)')
    : null;

  function storedTheme() {
    try {
      var value = localStorage.getItem(storageKey);
      return value === 'light' || value === 'dark' ? value : null;
    } catch (error) {
      return null;
    }
  }

  function systemTheme() {
    return mediaQuery && mediaQuery.matches ? 'light' : 'dark';
  }

  function syncButtons(theme) {
    var isLight = theme === 'light';
    var nextTheme = isLight ? 'dark' : 'light';
    var label = 'Switch to ' + nextTheme + ' mode';

    document.querySelectorAll('[data-theme-toggle]').forEach(function (button) {
      button.setAttribute('aria-label', label);
      button.setAttribute('title', label);
      button.setAttribute('aria-pressed', isLight ? 'true' : 'false');

      var icon = button.querySelector('.theme-toggle-icon');
      if (icon) {
        icon.textContent = nextTheme === 'dark' ? 'dark_mode' : 'light_mode';
      }

      var text = button.querySelector('.nav-theme-btn-label, .theme-toggle-label');
      if (text) text.textContent = nextTheme === 'dark' ? 'Dark' : 'Light';
    });
  }

  function applyTheme(theme, persist) {
    var selected = theme === 'light' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', selected);
    if (persist) {
      try {
        localStorage.setItem(storageKey, selected);
      } catch (error) {
        // Keep the current page usable when storage is disabled.
      }
    }
    syncButtons(selected);
    window.dispatchEvent(new CustomEvent('sentinel:themechange', {
      detail: { theme: selected },
    }));
  }

  applyTheme(storedTheme() || systemTheme(), false);

  function bindButtons() {
    syncButtons(document.documentElement.getAttribute('data-theme'));
    document.querySelectorAll('[data-theme-toggle]').forEach(function (button) {
      if (button.dataset.themeBound === '1') return;
      button.dataset.themeBound = '1';
      button.addEventListener('click', function () {
        var current = document.documentElement.getAttribute('data-theme');
        applyTheme(current === 'light' ? 'dark' : 'light', true);
      });
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', bindButtons);
  } else {
    bindButtons();
  }

  window.addEventListener('storage', function (event) {
    if (event.key !== storageKey && event.key !== null) return;
    if (event.newValue === 'light' || event.newValue === 'dark') {
      applyTheme(event.newValue, false);
    } else if (event.newValue === null) {
      applyTheme(systemTheme(), false);
    }
  });

  if (mediaQuery) {
    var onPreferenceChange = function (event) {
      if (!storedTheme()) applyTheme(event.matches ? 'light' : 'dark', false);
    };
    if (mediaQuery.addEventListener) {
      mediaQuery.addEventListener('change', onPreferenceChange);
    } else if (mediaQuery.addListener) {
      mediaQuery.addListener(onPreferenceChange);
    }
  }
})();
