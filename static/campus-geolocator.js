/**
 * Sentinel GIS Campus Geolocator
 * Combines MapLibre GL JS, the preserved campus-map.png reference illustration,
 * GPS/manual incident pinning, search, and an illustrative isometric floor locator.
 *
 * Adapted for Django templates + UMD MapLibre GL JS (no bundler/SSR required).
 * In MapLibre GL JS UMD builds, the worker is bundled via Blob URL by default;
 * calling setWorkerUrl() with a cross-origin CDN URL would trigger a CORS Worker error,
 * so we only call setWorkerUrl() if window.SENTINEL_MAPLIBRE_WORKER_URL is explicitly provided.
 */
(function (window, document) {
  'use strict';

  var CAMPUS_CENTER = [120.8946, 14.9066]; // Richwell Colleges, Inc. (lng, lat)
  var DEFAULT_ZOOM = 17.8;

  // Georeferenced bounds for static/images/campus-map.png
  var IMAGE_BOUNDS = {
    west: 120.8936,
    east: 120.8956,
    north: 14.9076,
    south: 14.9056,
  };

  function pctToLngLat(pctX, pctY) {
    var lng = IMAGE_BOUNDS.west + (pctX / 100) * (IMAGE_BOUNDS.east - IMAGE_BOUNDS.west);
    var lat = IMAGE_BOUNDS.north - (pctY / 100) * (IMAGE_BOUNDS.north - IMAGE_BOUNDS.south);
    return { lng: lng, lat: lat };
  }

  var RAW_LOCATIONS = [
    { id: 'main_building',    name: 'Main Building',    pctX: 28, pctY: 54, floors: ['B1', 'G', '2F', '3F', '4F', 'ROOF'] },
    { id: 'new_building',     name: 'New Building',     pctX: 70, pctY: 19, floors: ['B1', 'G', '2F', '3F', '4F', '5F', 'ROOF'] },
    { id: 'shs_building',     name: 'SHS Building',     pctX: 21, pctY: 18, floors: ['G', '2F', '3F', '4F', 'ROOF'] },
    { id: 'event_center',     name: 'Event Center',     pctX: 55, pctY: 30, floors: ['G', '2F', 'ROOF'] },
    { id: 'basketball_court', name: 'Basketball Court', pctX: 22, pctY: 31, floors: ['G'] },
    { id: 'canteen',          name: 'Canteen',          pctX: 14, pctY: 37, floors: ['G', '2F'] },
    { id: 'flagpole',         name: 'Flagpole Area',    pctX: 43, pctY: 69, floors: ['G'] },
    { id: 'main_gate',        name: 'Main Gate',        pctX: 52, pctY: 94, floors: ['G'] },
    { id: 'parking_area',     name: 'Parking Area',     pctX: 34, pctY: 45, floors: ['G'] },
    { id: 'garden',           name: 'Garden',           pctX: 10, pctY: 22, floors: ['G'] },
    { id: 'ched_office',      name: 'CHED Office',      pctX: 58, pctY: 58, floors: ['G', '2F'] },
  ];

  var CAMPUS_LOCATIONS = RAW_LOCATIONS.map(function (loc) {
    var coords = pctToLngLat(loc.pctX, loc.pctY);
    return {
      id: loc.id,
      name: loc.name,
      lng: coords.lng,
      lat: coords.lat,
      imgLeft: loc.pctX + '%',
      imgTop: loc.pctY + '%',
      floors: loc.floors,
    };
  });

  var FLOOR_LEVELS = [
    { code: 'ROOF', label: 'Rooftop',      short: 'ROOF', basement: false, yMeters: '+17.5m' },
    { code: '5F',   label: '5th Floor',    short: '5F',   basement: false, yMeters: '+14.0m' },
    { code: '4F',   label: '4th Floor',    short: '4F',   basement: false, yMeters: '+10.5m' },
    { code: '3F',   label: '3rd Floor',    short: '3F',   basement: false, yMeters: '+7.0m'  },
    { code: '2F',   label: '2nd Floor',    short: '2F',   basement: false, yMeters: '+3.5m'  },
    { code: 'G',    label: 'Ground Floor', short: 'G',    basement: false, yMeters: '0.0m'   },
    { code: 'B1',   label: 'Basement 1',   short: 'B1',   basement: true,  yMeters: '-3.2m'  },
    { code: 'B2',   label: 'Basement 2',   short: 'B2',   basement: true,  yMeters: '-6.4m'  },
  ];

  var CATEGORY_META = {
    fire:     { label: 'Fire',     icon: 'local_fire_department' },
    med:      { label: 'Medical',  icon: 'medical_services' },
    sec:      { label: 'Security', icon: 'shield' },
    accident: { label: 'Accident', icon: 'warning' },
  };

  function escapeHtml(str) {
    return String(str || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function buildBasemapStyle(theme, campusImageUrl) {
    var isLight = theme === 'light';
    var bgColor = isLight ? '#e2e8f0' : '#0b0e13';
    var imageUrl = campusImageUrl || '/static/images/campus-map.png';

    return {
      version: 8,
      sources: {
        'campus-aerial': {
          type: 'image',
          url: imageUrl,
          coordinates: [
            [IMAGE_BOUNDS.west, IMAGE_BOUNDS.north], // top-left
            [IMAGE_BOUNDS.east, IMAGE_BOUNDS.north], // top-right
            [IMAGE_BOUNDS.east, IMAGE_BOUNDS.south], // bottom-right
            [IMAGE_BOUNDS.west, IMAGE_BOUNDS.south], // bottom-left
          ],
        },
      },
      layers: [
        {
          id: 'campus-bg',
          type: 'background',
          paint: {
            'background-color': bgColor,
          },
        },
        {
          id: 'campus-aerial-layer',
          type: 'raster',
          source: 'campus-aerial',
          paint: {
            'raster-fade-duration': 0,
            'raster-opacity': 1,
          },
        },
      ],
    };
  }

  function normalizeText(value) {
    return String(value || '')
      .toLowerCase()
      .replace(/[_\-]+/g, ' ')
      .replace(/[^a-z0-9\s]/g, '')
      .trim();
  }

  function findBuildingByName(name) {
    var key = normalizeText(name);
    if (!key) return null;
    for (var i = 0; i < CAMPUS_LOCATIONS.length; i++) {
      var b = CAMPUS_LOCATIONS[i];
      if (key.indexOf(normalizeText(b.name)) !== -1 || normalizeText(b.name).indexOf(key) !== -1) {
        return b;
      }
    }
    return null;
  }

  function nearestBuilding(lng, lat) {
    var best = null;
    var minD = Infinity;
    CAMPUS_LOCATIONS.forEach(function (b) {
      var d = Math.hypot(lng - b.lng, lat - b.lat);
      if (d < minD) {
        minD = d;
        best = b;
      }
    });
    // ~150m threshold in degrees (~0.0014)
    return minD <= 0.0014 ? best : null;
  }

  function createCampusGeolocator(options) {
    var opts = options || {};
    var container = document.getElementById(opts.mapContainerId);
    if (!container) return null;

    // Prevent duplicate MapLibre initialization on the same container.
    if (container._sentinelGeolocator) {
      container._sentinelGeolocator.destroy();
    }

    var mode = opts.mode || 'report'; // 'report' | 'livemap'
    var state = {
      latitude: null,
      longitude: null,
      accuracyMeters: null,
      building: '',
      floor: '',
      room_or_area: '',
      location_description: '',
      location_method: '',
      customFloor: '',
    };

    var map = null;
    var selectedMarker = null;
    var incidentMarkers = [];
    var activeIncidents = Array.isArray(opts.incidents) ? opts.incidents.slice() : [];

    var els = {
      fallback: document.getElementById(opts.fallbackId),
      coordLat: document.getElementById(opts.coordLatId),
      coordLng: document.getElementById(opts.coordLngId),
      coordY: document.getElementById(opts.coordYId),
      yUpBtn: document.getElementById(opts.yUpBtnId),
      yDownBtn: document.getElementById(opts.yDownBtnId),
      methodBadge: document.getElementById(opts.methodBadgeId),
      floorBadge: document.getElementById(opts.floorBadgeId),
      buildingBadge: document.getElementById(opts.buildingBadgeId),
      gpsBtn: document.getElementById(opts.gpsBtnId),
      resetBtn: document.getElementById(opts.resetBtnId),
      searchInput: document.getElementById(opts.searchInputId),
      searchResults: document.getElementById(opts.searchResultsId),
      hotspotsWrap: document.getElementById(opts.hotspotsId),
      floorRail: document.getElementById(opts.floorRailId),
      floorStack: document.getElementById(opts.floorStackId),
      customFloorInput: document.getElementById(opts.customFloorInputId),
      roomInput: document.getElementById(opts.roomInputId),
      descInput: document.getElementById(opts.descInputId),
      areaChips: document.getElementById(opts.areaChipsId),
    };

    function emitChange() {
      syncStatusBar();
      if (typeof opts.onChange === 'function') {
        opts.onChange(getLocationPayload());
      }
    }

    function getLocationPayload() {
      var effectiveFloor = state.floor === 'CUSTOM' ? (state.customFloor || 'Custom') : state.floor;
      var lvlObj = FLOOR_LEVELS.find(function (l) { return l.code === state.floor; });
      return {
        latitude: state.latitude,
        longitude: state.longitude,
        y_axis: lvlObj ? lvlObj.yMeters : (effectiveFloor || ''),
        accuracyMeters: state.accuracyMeters,
        building: state.building,
        floor: effectiveFloor,
        room_or_area: state.room_or_area,
        location_description: state.location_description,
        location_method: state.location_method,
      };
    }

    function syncStatusBar() {
      if (els.coordLat) {
        els.coordLat.textContent = state.latitude !== null ? state.latitude.toFixed(5) : '—';
      }
      if (els.coordLng) {
        els.coordLng.textContent = state.longitude !== null ? state.longitude.toFixed(5) : '—';
      }
      if (els.coordY) {
        var effY = state.floor === 'CUSTOM' ? (state.customFloor || 'Custom') : state.floor;
        var lvlObj = FLOOR_LEVELS.find(function (l) { return l.code === state.floor; });
        els.coordY.textContent = effY
          ? (lvlObj ? lvlObj.yMeters + ' (' + effY + ')' : effY)
          : '—';
      }
      if (els.methodBadge) {
        var methodLabels = {
          gps: state.accuracyMeters ? 'GPS (±' + Math.round(state.accuracyMeters) + 'm)' : 'GPS',
          manual_pin: 'Manual Pin',
          building_preset: 'Campus Building',
          search: 'Search',
        };
        els.methodBadge.textContent = methodLabels[state.location_method] || 'Unset';
        els.methodBadge.className = 'gis-method-badge ' + (state.location_method || '');
      }
      if (els.floorBadge) {
        var effFloor = state.floor === 'CUSTOM' ? (state.customFloor || 'Custom') : state.floor;
        els.floorBadge.textContent = effFloor || 'No Floor';
      }
      if (els.buildingBadge) {
        els.buildingBadge.textContent = state.building || 'Campus Map';
      }
    }

    function highlightBuildingHotspot(buildingName) {
      if (!els.hotspotsWrap) return;
      els.hotspotsWrap.querySelectorAll('.gis-hotspot-btn').forEach(function (btn) {
        var isMatch = buildingName && normalizeText(btn.dataset.building) === normalizeText(buildingName);
        btn.classList.toggle('active', !!isMatch);
      });
    }

    function selectFloor(code, silent) {
      state.floor = code || '';
      if (els.floorRail) {
        els.floorRail.querySelectorAll('.iso-floor-btn').forEach(function (btn) {
          btn.classList.toggle('active', btn.dataset.floor === state.floor);
        });
      }
      if (els.floorStack) {
        els.floorStack.querySelectorAll('.iso-floor-layer').forEach(function (layer) {
          layer.classList.toggle('active', layer.dataset.floor === state.floor);
        });
      }
      if (els.customFloorInput) {
        els.customFloorInput.style.display = state.floor === 'CUSTOM' ? 'block' : 'none';
      }
      if (!silent) emitChange();
    }

    function buildFloorVisualizer() {
      if (els.floorRail) {
        els.floorRail.innerHTML = '<div class="iso-elevation-line"></div>';
        FLOOR_LEVELS.forEach(function (lvl) {
          var btn = document.createElement('button');
          btn.type = 'button';
          btn.className = 'iso-floor-btn';
          btn.dataset.floor = lvl.code;
          btn.title = lvl.label;
          btn.textContent = lvl.short;
          btn.addEventListener('click', function () {
            if (mode === 'report') selectFloor(lvl.code);
          });
          els.floorRail.appendChild(btn);
        });
        if (mode === 'report') {
          var customBtn = document.createElement('button');
          customBtn.type = 'button';
          customBtn.className = 'iso-floor-btn';
          customBtn.dataset.floor = 'CUSTOM';
          customBtn.title = 'Other / Custom Level';
          customBtn.textContent = 'OTHER';
          customBtn.addEventListener('click', function () {
            selectFloor('CUSTOM');
            if (els.customFloorInput) els.customFloorInput.focus();
          });
          els.floorRail.appendChild(customBtn);
        }
      }

      if (els.floorStack) {
        els.floorStack.innerHTML = '';
        FLOOR_LEVELS.forEach(function (lvl) {
          var layer = document.createElement('div');
          layer.className = 'iso-floor-layer' + (lvl.basement ? ' basement' : '');
          layer.dataset.floor = lvl.code;
          layer.title = lvl.label;
          layer.innerHTML =
            '<span class="iso-layer-code">' + escapeHtml(lvl.short) + '</span>' +
            '<span class="iso-incident-beacon" aria-hidden="true"></span>';
          layer.addEventListener('click', function () {
            if (mode === 'report') selectFloor(lvl.code);
          });
          els.floorStack.appendChild(layer);
        });
      }
    }

    function buildHotspots() {
      if (!els.hotspotsWrap) return;
      els.hotspotsWrap.innerHTML = '';
      CAMPUS_LOCATIONS.forEach(function (b) {
        var btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'gis-hotspot-btn';
        btn.style.left = b.imgLeft;
        btn.style.top = b.imgTop;
        btn.dataset.building = b.name;
        btn.setAttribute('aria-label', b.name);
        btn.innerHTML = '<span class="gis-hotspot-label">' + escapeHtml(b.name) + '</span>';
        btn.addEventListener('click', function () {
          selectCampusBuilding(b, mode === 'report' ? 'building_preset' : null);
        });
        els.hotspotsWrap.appendChild(btn);
      });
    }

    function placeOrMoveSelectedMarker(lng, lat) {
      if (!map || mode !== 'report') return;
      if (!selectedMarker) {
        var pinEl = document.createElement('div');
        pinEl.className = 'ml-selected-pin';
        pinEl.title = 'Drag to fine-tune incident location';
        selectedMarker = new maplibregl.Marker({ element: pinEl, draggable: true })
          .setLngLat([lng, lat])
          .addTo(map);
        selectedMarker.on('dragend', function () {
          var pos = selectedMarker.getLngLat();
          var near = nearestBuilding(pos.lng, pos.lat);
          state.latitude = pos.lat;
          state.longitude = pos.lng;
          state.accuracyMeters = null;
          state.location_method = 'manual_pin';
          if (near) {
            state.building = near.name;
            highlightBuildingHotspot(near.name);
          }
          emitChange();
        });
      } else {
        selectedMarker.setLngLat([lng, lat]);
      }
    }

    function selectCampusBuilding(b, method) {
      if (!b) return;
      state.building = b.name;
      highlightBuildingHotspot(b.name);
      if (mode === 'report') {
        state.latitude = b.lat;
        state.longitude = b.lng;
        state.accuracyMeters = null;
        state.location_method = method || 'building_preset';
        placeOrMoveSelectedMarker(b.lng, b.lat);
        if (!state.floor) selectFloor('G', true);
        emitChange();
      } else {
        syncStatusBar();
      }
      if (map) {
        fitCampusImage(false);
      }
    }

    function clearIncidentMarkers() {
      incidentMarkers.forEach(function (m) { m.remove(); });
      incidentMarkers = [];
    }

    function renderIncidentMarkers() {
      if (!map) return;
      clearIncidentMarkers();
      activeIncidents.forEach(function (inc) {
        var lng = typeof inc.longitude === 'number' ? inc.longitude : null;
        var lat = typeof inc.latitude === 'number' ? inc.latitude : null;
        if (lng === null || lat === null) {
          var b = findBuildingByName(inc.building || inc.location_display || inc.location);
          if (b) {
            lng = b.lng;
            lat = b.lat;
          } else {
            lng = CAMPUS_CENTER[0];
            lat = CAMPUS_CENTER[1];
          }
        }
        var cat = inc.category || 'sec';
        var cats = Array.isArray(inc.categories) && inc.categories.length ? inc.categories : [cat];
        var sev = inc.severity || 'med';
        var meta = CATEGORY_META[cat] || CATEGORY_META.sec;
        var titleLabel = cats.map(function (c) {
          return (CATEGORY_META[c] && CATEGORY_META[c].label) || c;
        }).join(' + ');

        var el = document.createElement('div');
        el.className = 'ml-incident-marker ' + cat + ' sev-' + sev;
        el.innerHTML = '<span class="material-symbols-outlined mi-16" aria-hidden="true">' + meta.icon + '</span>';
        if (inc.floor) {
          el.innerHTML += '<span class="ml-marker-floor-tag">' + escapeHtml(inc.floor) + '</span>';
        }

        var bName = inc.building || inc.location_display || inc.location || 'Campus';
        var reportedAt = inc.reported_at_display || (inc.created_at ? new Date(inc.created_at).toLocaleString() : '');
        var lvlMeta = FLOOR_LEVELS.find(function (l) { return l.code === inc.floor; });
        var yCoord = inc.floor ? (lvlMeta ? lvlMeta.yMeters + ' (' + inc.floor + ')' : inc.floor) : '';
        var coordsLine = lat.toFixed(5) + ', ' + lng.toFixed(5) + (yCoord ? ' • Y: ' + yCoord : '');
        var popupHtml =
          '<div class="ml-popup-title">' +
            '<span>' + escapeHtml(titleLabel) + '</span>' +
            (inc.floor ? '<span class="gis-floor-pill">' + escapeHtml(inc.floor) + '</span>' : '') +
          '</div>' +
          '<div class="ml-popup-meta">' + escapeHtml(bName) +
            (inc.room_or_area ? ' • ' + escapeHtml(inc.room_or_area) : '') +
          '</div>' +
          '<div class="ml-popup-meta" style="font-family:monospace;">' + escapeHtml(coordsLine) + '</div>' +
          (reportedAt ? '<div class="ml-popup-meta">Reported: ' + escapeHtml(reportedAt) + '</div>' : '') +
          (inc.location_description ? '<div class="ml-popup-meta">' + escapeHtml(inc.location_description) + '</div>' : '') +
          '<div class="ml-popup-desc">' + escapeHtml(inc.description || 'Active incident reported.') + '</div>';

        var popup = new maplibregl.Popup({ offset: 18 }).setHTML(popupHtml);
        var marker = new maplibregl.Marker({ element: el })
          .setLngLat([lng, lat])
          .setPopup(popup)
          .addTo(map);

        el.addEventListener('click', function () {
          state.building = bName;
          state.latitude = lat;
          state.longitude = lng;
          state.location_method = inc.location_method || 'building_preset';
          highlightBuildingHotspot(bName);
          if (inc.floor) selectFloor(inc.floor, true);
          syncStatusBar();
          if (typeof opts.onIncidentSelect === 'function') {
            opts.onIncidentSelect(inc);
          }
        });

        incidentMarkers.push(marker);
      });
    }

    function initSearch() {
      if (!els.searchInput || !els.searchResults) return;
      var debounceTimer = null;

      function closeResults() {
        els.searchResults.classList.remove('open');
        els.searchResults.innerHTML = '';
      }

      function renderResults(items) {
        if (!items.length) {
          closeResults();
          return;
        }
        els.searchResults.innerHTML = '';
        items.forEach(function (item) {
          var btn = document.createElement('button');
          btn.type = 'button';
          btn.className = 'gis-search-item';
          btn.innerHTML =
            '<span>' + escapeHtml(item.label) + '</span>' +
            '<span class="gis-search-item-meta">' + escapeHtml(item.meta) + '</span>';
          btn.addEventListener('click', function () {
            if (item.building) {
              selectCampusBuilding(item.building, 'search');
            } else if (map) {
              state.latitude = item.lat;
              state.longitude = item.lng;
              state.accuracyMeters = null;
              state.building = item.label;
              state.location_method = 'search';
              placeOrMoveSelectedMarker(item.lng, item.lat);
              fitCampusImage(false);
              emitChange();
            }
            els.searchInput.value = item.label;
            closeResults();
          });
          els.searchResults.appendChild(btn);
        });
        els.searchResults.classList.add('open');
      }

      els.searchInput.addEventListener('input', function () {
        var q = normalizeText(els.searchInput.value);
        clearTimeout(debounceTimer);
        if (!q) {
          closeResults();
          return;
        }
        var localMatches = CAMPUS_LOCATIONS.filter(function (b) {
          return normalizeText(b.name).indexOf(q) !== -1;
        }).map(function (b) {
          return { label: b.name, meta: 'Campus', lng: b.lng, lat: b.lat, building: b };
        });

        renderResults(localMatches);

        if (localMatches.length === 0 && q.length >= 3) {
          debounceTimer = setTimeout(function () {
            var url = 'https://nominatim.openstreetmap.org/search?format=json&limit=4&q=' +
              encodeURIComponent(els.searchInput.value.trim());
            fetch(url, { headers: { Accept: 'application/json' } })
              .then(function (r) { return r.ok ? r.json() : []; })
              .then(function (rows) {
                var geoItems = (rows || []).map(function (r) {
                  return {
                    label: (r.display_name || '').split(',').slice(0, 2).join(', '),
                    meta: 'Map Search',
                    lat: parseFloat(r.lat),
                    lng: parseFloat(r.lon),
                  };
                });
                renderResults(geoItems);
              })
              .catch(function () { /* ignore network errors */ });
          }, 350);
        }
      });

      document.addEventListener('click', function (e) {
        if (!els.searchResults.contains(e.target) && e.target !== els.searchInput) {
          closeResults();
        }
      });
    }

    function initGpsButton() {
      if (!els.gpsBtn) return;
      els.gpsBtn.addEventListener('click', function () {
        if (!navigator.geolocation) {
          if (typeof window.showToast === 'function') {
            window.showToast('Geolocation is not supported by your browser.', 'warning');
          }
          return;
        }
        els.gpsBtn.disabled = true;
        navigator.geolocation.getCurrentPosition(
          function (pos) {
            els.gpsBtn.disabled = false;
            var lat = pos.coords.latitude;
            var lng = pos.coords.longitude;
            var acc = pos.coords.accuracy;
            var near = nearestBuilding(lng, lat);

            state.latitude = lat;
            state.longitude = lng;
            state.accuracyMeters = acc;
            state.location_method = 'gps';
            state.building = near ? near.name : 'GPS Location';
            highlightBuildingHotspot(state.building);
            placeOrMoveSelectedMarker(lng, lat);
            if (map) {
              fitCampusImage(false);
            }
            emitChange();
            if (typeof window.showToast === 'function') {
              window.showToast('GPS location acquired (±' + Math.round(acc) + 'm). Drag pin to refine if needed.', 'success');
            }
          },
          function (err) {
            els.gpsBtn.disabled = false;
            var msg = 'Unable to get your location.';
            if (err && err.code === 1) msg = 'Location permission denied. You can click the map to pin manually.';
            else if (err && err.code === 2) msg = 'Location unavailable. Please pin the location manually on the map.';
            else if (err && err.code === 3) msg = 'Location request timed out. Please try again or pin manually.';
            if (typeof window.showToast === 'function') {
              window.showToast(msg, 'warning');
            }
          },
          { enableHighAccuracy: true, timeout: 10000, maximumAge: 15000 }
        );
      });
    }

    function initIndoorInputs() {
      if (els.areaChips && els.roomInput) {
        els.areaChips.querySelectorAll('.gis-area-chip').forEach(function (chip) {
          chip.addEventListener('click', function () {
            els.areaChips.querySelectorAll('.gis-area-chip').forEach(function (c) {
              c.classList.remove('active');
            });
            chip.classList.add('active');
            els.roomInput.value = chip.dataset.area || chip.textContent.trim();
            state.room_or_area = els.roomInput.value.trim();
            emitChange();
          });
        });
      }
      if (els.roomInput) {
        els.roomInput.addEventListener('input', function () {
          state.room_or_area = els.roomInput.value.trim();
          emitChange();
        });
      }
      if (els.descInput) {
        els.descInput.addEventListener('input', function () {
          state.location_description = els.descInput.value.trim();
          emitChange();
        });
      }
      if (els.customFloorInput) {
        els.customFloorInput.addEventListener('input', function () {
          state.customFloor = els.customFloorInput.value.trim();
          emitChange();
        });
      }

      function stepFloor(delta) {
        if (mode !== 'report') return;
        var idx = FLOOR_LEVELS.findIndex(function (l) { return l.code === state.floor; });
        if (idx === -1) {
          selectFloor('G');
          return;
        }
        var nextIdx = Math.max(0, Math.min(FLOOR_LEVELS.length - 1, idx + delta));
        selectFloor(FLOOR_LEVELS[nextIdx].code);
      }

      if (els.yUpBtn) {
        els.yUpBtn.addEventListener('click', function () { stepFloor(-1); });
      }
      if (els.yDownBtn) {
        els.yDownBtn.addEventListener('click', function () { stepFloor(1); });
      }
    }

    function fitCampusImage(immediate) {
      if (!map) return;
      map.fitBounds(
        [
          [IMAGE_BOUNDS.west, IMAGE_BOUNDS.south],
          [IMAGE_BOUNDS.east, IMAGE_BOUNDS.north],
        ],
        { padding: 10, duration: immediate ? 0 : 250 }
      );
    }

    function initMapLibre() {
      if (typeof window.maplibregl === 'undefined') {
        if (els.fallback) els.fallback.style.display = 'flex';
        return;
      }

      if (window.SENTINEL_MAPLIBRE_WORKER_URL && typeof window.maplibregl.setWorkerUrl === 'function') {
        window.maplibregl.setWorkerUrl(window.SENTINEL_MAPLIBRE_WORKER_URL);
      }

      var currentTheme = document.documentElement.getAttribute('data-theme') || 'dark';
      var campusImageUrl = container.dataset.campusImage || opts.campusImageUrl || '/static/images/campus-map.png';
      map = new window.maplibregl.Map({
        container: container,
        style: buildBasemapStyle(currentTheme, campusImageUrl),
        bounds: [
          [IMAGE_BOUNDS.west, IMAGE_BOUNDS.south],
          [IMAGE_BOUNDS.east, IMAGE_BOUNDS.north],
        ],
        fitBoundsOptions: { padding: 10 },
        scrollZoom: false,
        boxZoom: false,
        doubleClickZoom: false,
        touchZoomRotate: false,
        dragRotate: false,
        dragPan: false,
        keyboard: false,
        pitch: 0,
        bearing: 0,
        attributionControl: false,
      });

      map.on('load', function () {
        fitCampusImage(true);
        renderIncidentMarkers();
      });

      var onResize = function () {
        if (map) {
          map.resize();
          fitCampusImage(true);
        }
      };
      window.addEventListener('resize', onResize);

      if (mode === 'report') {
        map.on('click', function (e) {
          var lng = e.lngLat.lng;
          var lat = e.lngLat.lat;
          var near = nearestBuilding(lng, lat);
          state.latitude = lat;
          state.longitude = lng;
          state.accuracyMeters = null;
          state.location_method = 'manual_pin';
          state.building = near ? near.name : 'Custom Map Pin';
          highlightBuildingHotspot(state.building);
          placeOrMoveSelectedMarker(lng, lat);
          if (!state.floor) selectFloor('G', true);
          emitChange();
          if (typeof opts.onMapPin === 'function') {
            opts.onMapPin(getLocationPayload());
          }
        });
      }

      var onThemeChange = function (ev) {
        if (!map) return;
        var nextTheme = (ev && ev.detail && ev.detail.theme) || 'dark';
        if (map.getLayer('campus-bg')) {
          map.setPaintProperty('campus-bg', 'background-color', nextTheme === 'light' ? '#e2e8f0' : '#0b0e13');
        }
      };
      window.addEventListener('sentinel:themechange', onThemeChange);
      container._sentinelThemeCleanup = function () {
        window.removeEventListener('sentinel:themechange', onThemeChange);
        window.removeEventListener('resize', onResize);
      };
    }

    if (els.resetBtn) {
      els.resetBtn.addEventListener('click', function () {
        fitCampusImage(false);
      });
    }

    buildHotspots();
    buildFloorVisualizer();
    initSearch();
    initGpsButton();
    initIndoorInputs();
    initMapLibre();
    syncStatusBar();

    var api = {
      getPayload: getLocationPayload,
      setIncidents: function (list) {
        activeIncidents = Array.isArray(list) ? list.slice() : [];
        renderIncidentMarkers();
      },
      resetSelection: function () {
        state.latitude = null;
        state.longitude = null;
        state.accuracyMeters = null;
        state.building = '';
        state.floor = '';
        state.customFloor = '';
        state.room_or_area = '';
        state.location_description = '';
        state.location_method = '';
        if (selectedMarker) {
          selectedMarker.remove();
          selectedMarker = null;
        }
        if (els.roomInput) els.roomInput.value = '';
        if (els.descInput) els.descInput.value = '';
        if (els.customFloorInput) els.customFloorInput.value = '';
        if (els.areaChips) {
          els.areaChips.querySelectorAll('.gis-area-chip').forEach(function (c) { c.classList.remove('active'); });
        }
        highlightBuildingHotspot('');
        selectFloor('', true);
        syncStatusBar();
      },
      resize: function () {
        if (map) map.resize();
      },
      destroy: function () {
        clearIncidentMarkers();
        if (selectedMarker) {
          selectedMarker.remove();
          selectedMarker = null;
        }
        if (container._sentinelThemeCleanup) {
          container._sentinelThemeCleanup();
          container._sentinelThemeCleanup = null;
        }
        if (map) {
          map.remove();
          map = null;
        }
        container._sentinelGeolocator = null;
      },
    };

    container._sentinelGeolocator = api;
    window.addEventListener('pagehide', function () {
      if (container._sentinelGeolocator) container._sentinelGeolocator.destroy();
    }, { once: true });

    return api;
  }

  window.SentinelGeolocator = {
    create: createCampusGeolocator,
    CAMPUS_LOCATIONS: CAMPUS_LOCATIONS,
    FLOOR_LEVELS: FLOOR_LEVELS,
  };
})(window, document);
