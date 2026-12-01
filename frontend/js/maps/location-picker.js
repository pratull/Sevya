(function (global) {
  class SevyaLocationPicker {
    constructor(containerEl, options = {}) {
      this.container = containerEl;
      this.options = options;
      this.map = null;
      this.marker = null;
      this.selected = {
        latitude: null,
        longitude: null,
        accuracy: null,
        source: null,
        confirmedAt: null,
        confirmed: false,
      };
      this.mapAvailable = typeof global.L !== "undefined";
    }

    async init() {
      this._render();
      this._bindEvents();

      if (!this.mapAvailable) {
        this._setNotice("Map tiles could not load (offline or blocked). You may still enter your full address below and confirm manually.", true);
        return;
      }

      const cfg = await global.SevyaMapService.getConfig();
      const mapEl = this.container.querySelector(".sevya-picker-map");
      this.map = global.L.map(mapEl, { zoomControl: true }).setView([20.5937, 78.9629], 5);

      global.L.tileLayer(cfg.map_tile_url, {
        attribution: cfg.map_attribution || "&copy; OpenStreetMap contributors",
        maxZoom: 19,
      }).addTo(this.map);

      setTimeout(() => {
        if (this.map) this.map.invalidateSize();
      }, 200);
    }

    _render() {
      const title = this.options.title || "Where do you need assistance?";
      const subtitle = this.options.subtitle || "Search your address or landmark below (or use GPS) to select and preview it on the map.";
      const hideConsent = Boolean(this.options.hideConsent);
      this.container.innerHTML = `
        <div class="location-picker-box">
          <div class="location-picker-header">
            <div>
              <h4>${title}</h4>
              <p class="small-muted">${subtitle}</p>
            </div>
            <span class="tracking-status-pill pill-pending" data-role="confirm-pill">Location not confirmed</span>
          </div>

          <div class="location-toolbar">
            <div class="location-search-wrap">
              <input type="text" data-role="search-input" placeholder="Search street, hospital, or neighbourhood..." maxlength="200" />
              <button type="button" class="btn btn-secondary" data-role="search-btn">Search</button>
            </div>
            <button type="button" class="btn btn-secondary" data-role="gps-btn">Use My Current Location</button>
          </div>

          <div class="search-results hidden" data-role="search-results"></div>
          <div class="location-notice hidden" data-role="notice"></div>

          <div class="map-box sevya-picker-map"></div>

          <div class="location-meta-row">
            <span class="small-muted" data-role="coords-label">No coordinates selected yet.</span>
            <label class="consent-label ${hideConsent ? "hidden" : ""}">
              <input type="checkbox" data-role="consent-checkbox" checked />
              Allow live partner location tracking during service
            </label>
          </div>

          <div class="actions">
            <button type="button" class="btn" data-role="confirm-btn">Confirm Location</button>
          </div>
        </div>
      `;
    }

    _bindEvents() {
      const searchBtn = this.container.querySelector('[data-role="search-btn"]');
      const searchInput = this.container.querySelector('[data-role="search-input"]');
      const gpsBtn = this.container.querySelector('[data-role="gps-btn"]');
      const confirmBtn = this.container.querySelector('[data-role="confirm-btn"]');

      let searchDebounce = null;
      searchBtn.addEventListener("click", () => this._runSearch());
      searchInput.addEventListener("input", () => {
        clearTimeout(searchDebounce);
        if (searchInput.value.trim().length >= 4) {
          searchDebounce = setTimeout(() => this._runSearch(), 1100);
        }
      });
      searchInput.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          clearTimeout(searchDebounce);
          this._runSearch();
        }
      });
      gpsBtn.addEventListener("click", () => this._useCurrentLocation());
      confirmBtn.addEventListener("click", () => this._confirmSelection());
    }

    async _runSearch() {
      const input = this.container.querySelector('[data-role="search-input"]');
      const resultsEl = this.container.querySelector('[data-role="search-results"]');
      const query = input.value.trim();
      if (query.length < 3) {
        this._setNotice("Please enter at least 3 characters to search an address.", true);
        return;
      }

      this._setNotice("Searching OpenStreetMap addresses...", false);
      resultsEl.innerHTML = "";
      resultsEl.classList.add("hidden");

      try {
        const items = await global.SevyaMapService.geocodeSearch(query, 5);
        if (!items || !items.length) {
          this._setNotice("No matching address found. Try a nearby landmark or place the pin directly on the map.", true);
          return;
        }
        this._setNotice("", false);
        resultsEl.innerHTML = "";
        items.forEach((item) => {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "search-result-item";
          btn.textContent = item.display_name;
          btn.addEventListener("click", () => {
            input.value = item.display_name;
            resultsEl.classList.add("hidden");
            this._placeMarker(item.latitude, item.longitude, null, "address_search", false, item.display_name);
            this._applyAddressFields(item);
            this._confirmSelection();
          });
          resultsEl.appendChild(btn);
        });
        resultsEl.classList.remove("hidden");
      } catch (err) {
        this._setNotice(err.message || "Address search is temporarily unavailable. You can still place a pin or type your address manually.", true);
      }
    }

    _useCurrentLocation() {
      if (!navigator.geolocation) {
        this._setNotice("Browser GPS is unavailable. Search or click the map to choose the service location.", true);
        return;
      }

      this._setNotice("Detecting your current GPS location...", false);
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          this._setNotice("", false);
          this._placeMarker(pos.coords.latitude, pos.coords.longitude, pos.coords.accuracy, "gps", true);
        },
        (err) => {
          const msg =
            err.code === 1
              ? "Location permission denied. You can search an address or click the map instead."
              : "Could not detect GPS location. Try searching an address or clicking the map.";
          this._setNotice(msg, true);
        },
        { enableHighAccuracy: true, timeout: 12000, maximumAge: 0 }
      );
    }

    async _placeMarker(lat, lon, accuracy, source, shouldReverseGeocode, labelText = null) {
      const fixedLat = Number(Number(lat).toFixed(6));
      const fixedLon = Number(Number(lon).toFixed(6));
      this.selected.latitude = fixedLat;
      this.selected.longitude = fixedLon;
      this.selected.accuracy = typeof accuracy === "number" ? Number(accuracy.toFixed(1)) : null;
      this.selected.source = source;
      this.selected.confirmed = false;
      this.selected.confirmedAt = null;

      this._updateConfirmPill(false);
      const accText = this.selected.accuracy ? ` (±${Math.round(this.selected.accuracy)} m)` : "";
      this.container.querySelector('[data-role="coords-label"]').textContent =
        `Selected: ${fixedLat}, ${fixedLon}${accText}`;

      if (this.mapAvailable && this.map) {
        if (!this.marker) {
          this.marker = global.L.marker([fixedLat, fixedLon], { draggable: false }).addTo(this.map);
        } else {
          this.marker.setLatLng([fixedLat, fixedLon]);
        }
        if (labelText) {
          this.marker.bindPopup(labelText).openPopup();
        }
        this.map.setView([fixedLat, fixedLon], Math.max(this.map.getZoom(), 16));
      }

      if (shouldReverseGeocode) {
        try {
          const rev = await global.SevyaMapService.geocodeReverse(fixedLat, fixedLon);
          if (rev) this._applyAddressFields(rev);
        } catch (_err) {
          // non-blocking; user can edit fields manually
        }
      }
    }

    _applyAddressFields(item) {
      if (this.options.onAddressResolved) {
        this.options.onAddressResolved({
          address_line: item.address_line || item.display_name || "",
          city: item.city || "",
          state: item.state || "",
          pincode: item.pincode || "",
        });
      }
    }

    _confirmSelection() {
      if (this.selected.latitude === null || this.selected.longitude === null) {
        if (!this.mapAvailable) {
          // Manual fallback when map library could not load
          this.selected.source = "manual";
          this.selected.confirmed = true;
          this.selected.confirmedAt = new Date().toISOString();
          this._updateConfirmPill(true);
          this._setNotice("Manual address confirmed without map coordinates.", false);
          return;
        }
        this._setNotice("Please search and select an address above (or use GPS) first.", true);
        return;
      }

      this.selected.confirmed = true;
      this.selected.confirmedAt = new Date().toISOString();
      this._updateConfirmPill(true);
      this._setNotice("", false);
    }

    _updateConfirmPill(isConfirmed) {
      const pill = this.container.querySelector('[data-role="confirm-pill"]');
      if (isConfirmed) {
        pill.textContent = "Location Confirmed ✓";
        pill.className = "tracking-status-pill pill-confirmed";
      } else {
        pill.textContent = "Location not confirmed";
        pill.className = "tracking-status-pill pill-pending";
      }
    }

    _setNotice(msg, isWarning) {
      const el = this.container.querySelector('[data-role="notice"]');
      if (!msg) {
        el.textContent = "";
        el.classList.add("hidden");
        return;
      }
      el.textContent = msg;
      el.className = `location-notice ${isWarning ? "notice-warn" : "notice-info"}`;
    }

    getSelection() {
      const consent = this.container.querySelector('[data-role="consent-checkbox"]').checked;
      return {
        latitude: this.selected.latitude,
        longitude: this.selected.longitude,
        location_accuracy_meters: this.selected.accuracy,
        location_source: this.selected.source,
        location_confirmed_at: this.selected.confirmedAt,
        tracking_consent: consent,
        confirmed: this.selected.confirmed,
      };
    }

    reset() {
      this.selected = {
        latitude: null,
        longitude: null,
        accuracy: null,
        source: null,
        confirmedAt: null,
        confirmed: false,
      };
      if (this.marker && this.map) {
        this.map.removeLayer(this.marker);
        this.marker = null;
      }
      if (this.map) {
        this.map.setView([20.5937, 78.9629], 5);
      }
      this.container.querySelector('[data-role="search-input"]').value = "";
      this.container.querySelector('[data-role="coords-label"]').textContent = "No coordinates selected yet.";
      this.container.querySelector('[data-role="consent-checkbox"]').checked = true;
      this._updateConfirmPill(false);
      this._setNotice("", false);
    }

    invalidateSize() {
      if (this.map) {
        setTimeout(() => this.map.invalidateSize(), 150);
      }
    }
  }

  global.SevyaLocationPicker = SevyaLocationPicker;
})(window);
