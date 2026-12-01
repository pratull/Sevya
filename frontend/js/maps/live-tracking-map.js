(function (global) {
  class SevyaLiveTrackingMap {
    constructor(containerEl) {
      this.container = containerEl;
      this.map = null;
      this.destMarker = null;
      this.empMarker = null;
      this.routeLine = null;
      this.destCoords = null;
      this.empCoords = null;
      this.lastRouteAt = 0;
      this.mapAvailable = typeof global.L !== "undefined";
    }

    async init() {
      this.container.innerHTML = `
        <div class="live-map-shell">
          <div class="live-map-header">
            <span class="tracking-status-pill pill-pending" data-role="status-pill">Connecting...</span>
            <span class="small-muted" data-role="route-summary">Distance &amp; ETA will appear once partner location is available.</span>
            <a class="small-link hidden" target="_blank" rel="noopener noreferrer" data-role="osm-link">Open in OpenStreetMap</a>
          </div>
          <div class="location-notice hidden" data-role="stale-banner"></div>
          <div class="map-box sevya-live-map"></div>
        </div>
      `;

      if (!this.mapAvailable) {
        this.setWarning("Map library failed to load. Live coordinates and status updates are still shown above.");
        return;
      }

      const cfg = await global.SevyaMapService.getConfig();
      const mapEl = this.container.querySelector(".sevya-live-map");
      this.map = global.L.map(mapEl, { zoomControl: true }).setView([20.5937, 78.9629], 5);

      global.L.tileLayer(cfg.map_tile_url, {
        attribution: cfg.map_attribution || "&copy; OpenStreetMap contributors",
        maxZoom: 19,
      }).addTo(this.map);

      setTimeout(() => {
        if (this.map) this.map.invalidateSize();
      }, 200);
    }

    setStatus(text, tone = "pending") {
      const pill = this.container.querySelector('[data-role="status-pill"]');
      if (!pill) return;
      pill.textContent = text;
      pill.className = `tracking-status-pill pill-${tone}`;
    }

    setWarning(msg) {
      const el = this.container.querySelector('[data-role="stale-banner"]');
      if (!el) return;
      if (!msg) {
        el.textContent = "";
        el.classList.add("hidden");
        return;
      }
      el.textContent = msg;
      el.className = "location-notice notice-warn";
    }

    setDestination(lat, lon, label = "Service Destination") {
      if (lat === null || lat === undefined || lon === null || lon === undefined) return;
      const dLat = Number(lat);
      const dLon = Number(lon);
      if (Number.isNaN(dLat) || Number.isNaN(dLon)) return;

      this.destCoords = [dLat, dLon];
      const osmLink = this.container.querySelector('[data-role="osm-link"]');
      if (osmLink) {
        osmLink.href = `https://www.openstreetmap.org/?mlat=${dLat}&mlon=${dLon}#map=16/${dLat}/${dLon}`;
        osmLink.classList.remove("hidden");
      }

      if (!this.map) return;

      const destIcon = global.L.divIcon({
        className: "sevya-pin-wrap",
        html: '<div class="sevya-pin sevya-pin-dest">D</div>',
        iconSize: [28, 28],
        iconAnchor: [14, 14],
      });

      if (!this.destMarker) {
        this.destMarker = global.L.marker(this.destCoords, { icon: destIcon }).addTo(this.map).bindPopup(label);
      } else {
        this.destMarker.setLatLng(this.destCoords).setPopupContent(label);
      }
      this._fitView();
    }

    async updateEmployeeLocation(lat, lon, meta = {}) {
      if (lat === null || lat === undefined || lon === undefined || lon === null) return;
      const eLat = Number(lat);
      const eLon = Number(lon);
      if (Number.isNaN(eLat) || Number.isNaN(eLon)) return;

      this.empCoords = [eLat, eLon];

      if (meta.is_stale) {
        this.setStatus("Stale Location", "warn");
        this.setWarning("Partner's last known location may be outdated. Waiting for fresh GPS update.");
      } else {
        this.setStatus("Live Tracking", "confirmed");
        this.setWarning("");
      }

      if (this.map) {
        const empIcon = global.L.divIcon({
          className: "sevya-pin-wrap",
          html: '<div class="sevya-pin sevya-pin-emp">P</div>',
          iconSize: [28, 28],
          iconAnchor: [14, 14],
        });

        const popupText = meta.accuracy ? `Partner (±${Math.round(meta.accuracy)} m)` : "Care Partner";
        if (!this.empMarker) {
          this.empMarker = global.L.marker(this.empCoords, { icon: empIcon }).addTo(this.map).bindPopup(popupText);
        } else {
          this._animateMarker(this.empMarker, this.empCoords[0], this.empCoords[1], 700);
          this.empMarker.setPopupContent(popupText);
        }
        this._fitView();
      }

      if (this.destCoords && Date.now() - this.lastRouteAt > 12000) {
        this.lastRouteAt = Date.now();
        await this.refreshRoute();
      }
    }

    async refreshRoute() {
      if (!this.empCoords || !this.destCoords) return;
      const summaryEl = this.container.querySelector('[data-role="route-summary"]');
      try {
        const route = await global.SevyaMapService.getRoute(
          this.empCoords[0],
          this.empCoords[1],
          this.destCoords[0],
          this.destCoords[1]
        );
        const km = (route.distance_meters / 1000).toFixed(1);
        const mins = Math.max(1, Math.round(route.duration_seconds / 60));
        if (summaryEl) {
          summaryEl.innerHTML = `<strong style="color:var(--green-primary);">Arriving in ~${mins} min</strong> &middot; ${km} km away`;
        }
        if (this.map && Array.isArray(route.geometry_coordinates) && route.geometry_coordinates.length > 1) {
          if (this.routeLine) this.map.removeLayer(this.routeLine);
          this.routeLine = global.L.polyline(route.geometry_coordinates, {
            color: "#1B3B36",
            weight: 4,
            opacity: 0.85,
          }).addTo(this.map);
        }
      } catch (_err) {
        if (summaryEl) {
          summaryEl.textContent = "Live road route temporarily unavailable (OSRM unreachable).";
        }
      }
    }

    _fitView() {
      if (!this.map) return;
      if (this.destCoords && this.empCoords) {
        const bounds = global.L.latLngBounds([this.destCoords, this.empCoords]);
        this.map.fitBounds(bounds, { padding: [36, 36], maxZoom: 16 });
      } else if (this.destCoords) {
        this.map.setView(this.destCoords, 15);
      } else if (this.empCoords) {
        this.map.setView(this.empCoords, 15);
      }
    }

    _animateMarker(marker, targetLat, targetLon, durationMs = 700) {
      const start = marker.getLatLng();
      const startTime = performance.now();
      const step = (now) => {
        const t = Math.min(1, (now - startTime) / durationMs);
        const eased = 1 - Math.pow(1 - t, 3);
        const lat = start.lat + (targetLat - start.lat) * eased;
        const lon = start.lng + (targetLon - start.lng) * eased;
        marker.setLatLng([lat, lon]);
        if (t < 1 && this.map) {
          requestAnimationFrame(step);
        }
      };
      requestAnimationFrame(step);
    }

    static playArrivalChime() {
      try {
        const AudioCtx = global.AudioContext || global.webkitAudioContext;
        if (!AudioCtx) return;
        const ctx = new AudioCtx();
        [523.25, 659.25].forEach((freq, idx) => {
          const osc = ctx.createOscillator();
          const gain = ctx.createGain();
          osc.type = "sine";
          osc.frequency.value = freq;
          gain.gain.setValueAtTime(0.08, ctx.currentTime + idx * 0.14);
          gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + idx * 0.14 + 0.35);
          osc.connect(gain);
          gain.connect(ctx.destination);
          osc.start(ctx.currentTime + idx * 0.14);
          osc.stop(ctx.currentTime + idx * 0.14 + 0.36);
        });
      } catch (_err) {
        // ignore audio restriction
      }
    }

    destroy() {
      if (this.map) {
        this.map.remove();
        this.map = null;
      }
      this.destMarker = null;
      this.empMarker = null;
      this.routeLine = null;
    }
  }

  global.SevyaLiveTrackingMap = SevyaLiveTrackingMap;
})(window);
