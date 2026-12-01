(function (global) {
  function buildWsUrl(path) {
    const base = (global.API_BASE_URL || "http://127.0.0.1:8000/api/v1").replace(/\/+$/, "");
    const wsBase = base.replace(/^https:/i, "wss:").replace(/^http:/i, "ws:");
    return `${wsBase}/location${path}`;
  }

  function haversineMeters(lat1, lon1, lat2, lon2) {
    const R = 6371000;
    const toRad = (d) => (d * Math.PI) / 180;
    const dLat = toRad(lat2 - lat1);
    const dLon = toRad(lon2 - lon1);
    const a =
      Math.sin(dLat / 2) ** 2 +
      Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLon / 2) ** 2;
    return 2 * R * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  }

  let _cachedConfig = null;

  const SevyaMapService = {
    async getConfig() {
      if (_cachedConfig) return _cachedConfig;
      try {
        _cachedConfig = await global.apiRequest("/location/config", { method: "GET" }, false);
      } catch (_err) {
        _cachedConfig = {
          map_tile_url: "https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}",
          map_attribution: "Tiles &copy; Esri &mdash; Source: Esri, OpenStreetMap contributors",
          min_update_interval_seconds: 5,
          min_movement_meters: 10,
          max_accuracy_meters: 150,
          stale_after_seconds: 60,
        };
      }
      return _cachedConfig;
    },

    geocodeSearch(query, limit = 5) {
      const q = encodeURIComponent(query.trim());
      return global.apiRequest(`/location/geocode/search?q=${q}&limit=${limit}`, { method: "GET" }, true);
    },

    geocodeReverse(lat, lon) {
      return global.apiRequest(
        `/location/geocode/reverse?lat=${encodeURIComponent(lat)}&lon=${encodeURIComponent(lon)}`,
        { method: "GET" },
        true
      );
    },

    getRoute(startLat, startLon, endLat, endLon) {
      return global.apiRequest(
        `/location/route?start_lat=${encodeURIComponent(startLat)}&start_lon=${encodeURIComponent(startLon)}&end_lat=${encodeURIComponent(endLat)}&end_lon=${encodeURIComponent(endLon)}`,
        { method: "GET" },
        true
      );
    },

    getLatestLocation(bookingId) {
      return global.apiRequest(`/location/bookings/${encodeURIComponent(bookingId)}/latest`, { method: "GET" }, true);
    },

    postEmployeeLocation(payload) {
      return global.apiRequest(
        "/location/employee/update",
        {
          method: "POST",
          body: JSON.stringify(payload),
        },
        true
      );
    },

    stopEmployeeSharing(bookingId) {
      return global.apiRequest(
        "/location/employee/stop",
        {
          method: "POST",
          body: JSON.stringify({ booking_id: bookingId }),
        },
        true
      );
    },

    buildWsUrl,
    haversineMeters,
  };

  class EmployeeLocationBroadcaster {
    constructor(bookingId, callbacks = {}) {
      this.bookingId = bookingId;
      this.callbacks = callbacks;
      this.ws = null;
      this.wsReady = false;
      this.watchId = null;
      this.heartbeatTimer = null;
      this.lastSentAt = 0;
      this.lastSentCoords = null;
      this.isStopped = false;
      this.minIntervalMs = 5000;
      this.minMovementMeters = 10;
    }

    async start() {
      if (!navigator.geolocation) {
        this._emitError("Browser geolocation is not supported on this device.");
        return false;
      }

      const cfg = await SevyaMapService.getConfig();
      this.minIntervalMs = (cfg.min_update_interval_seconds || 5) * 1000;
      this.minMovementMeters = cfg.min_movement_meters || 10;

      this.isStopped = false;
      this._connectWs();
      this._emitStatus("starting", "Requesting GPS permission...");

      this.watchId = navigator.geolocation.watchPosition(
        (pos) => this._handlePosition(pos),
        (err) => {
          const msg =
            err.code === 1
              ? "Location permission denied. Enable GPS permission to share live location."
              : err.message || "Unable to read GPS location.";
          this._emitError(msg);
        },
        {
          enableHighAccuracy: true,
          maximumAge: 5000,
          timeout: 15000,
        }
      );
      return true;
    }

    _connectWs() {
      if (this.isStopped) return;
      const token = global.AuthStorage ? global.AuthStorage.getAccessToken() : null;
      if (!token) return;

      try {
        this.ws = new WebSocket(buildWsUrl("/ws/employee"));
      } catch (_err) {
        return;
      }

      this.ws.onopen = () => {
        this.ws.send(JSON.stringify({ type: "auth", token }));
      };

      this.ws.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data);
          if (msg.type === "authenticated" || msg.type === "auth_ok") {
            this.wsReady = true;
            this._emitStatus("sharing", "Live location sharing active");
            this._startHeartbeat();
          } else if (msg.type === "error") {
            this._emitError(msg.detail || "Location sharing rejected");
          }
        } catch (_err) {
          // ignore malformed frame
        }
      };

      this.ws.onclose = () => {
        this.wsReady = false;
        this._stopHeartbeat();
        if (!this.isStopped) {
          setTimeout(() => this._connectWs(), 4000);
        }
      };
    }

    _startHeartbeat() {
      this._stopHeartbeat();
      this.heartbeatTimer = setInterval(() => {
        if (this.ws && this.ws.readyState === WebSocket.OPEN) {
          this.ws.send(JSON.stringify({ type: "ping" }));
        }
      }, 25000);
    }

    _stopHeartbeat() {
      if (this.heartbeatTimer) {
        clearInterval(this.heartbeatTimer);
        this.heartbeatTimer = null;
      }
    }

    async _handlePosition(pos) {
      if (this.isStopped) return;
      const lat = pos.coords.latitude;
      const lon = pos.coords.longitude;
      const accuracy = pos.coords.accuracy;
      const now = Date.now();

      if (this.lastSentCoords) {
        const elapsed = now - this.lastSentAt;
        const moved = haversineMeters(this.lastSentCoords.lat, this.lastSentCoords.lon, lat, lon);
        if (elapsed < this.minIntervalMs && moved < this.minMovementMeters) {
          return;
        }
      }

      this.lastSentAt = now;
      this.lastSentCoords = { lat, lon };

      const payload = {
        booking_id: this.bookingId,
        latitude: Number(lat.toFixed(6)),
        longitude: Number(lon.toFixed(6)),
        accuracy: typeof accuracy === "number" ? Number(accuracy.toFixed(1)) : null,
        recorded_at: new Date(pos.timestamp || now).toISOString(),
      };

      if (this.callbacks.onPositionUpdate) {
        this.callbacks.onPositionUpdate(payload);
      }

      if (this.ws && this.ws.readyState === WebSocket.OPEN && this.wsReady) {
        this.ws.send(JSON.stringify({ type: "location", ...payload }));
        this._emitStatus("sharing", "Live location sharing active");
      } else {
        try {
          await SevyaMapService.postEmployeeLocation(payload);
          this._emitStatus("sharing", "Live location sharing active (REST)");
        } catch (err) {
          this._emitError(err.message || "Failed to send location update");
        }
      }
    }

    async stop() {
      this.isStopped = true;
      if (this.watchId !== null && navigator.geolocation) {
        navigator.geolocation.clearWatch(this.watchId);
        this.watchId = null;
      }
      this._stopHeartbeat();

      if (this.ws && this.ws.readyState === WebSocket.OPEN && this.wsReady) {
        try {
          this.ws.send(JSON.stringify({ type: "stop", booking_id: this.bookingId }));
        } catch (_err) {
          // ignore
        }
      }
      if (this.ws) {
        this.ws.close();
        this.ws = null;
      }
      this.wsReady = false;

      try {
        await SevyaMapService.stopEmployeeSharing(this.bookingId);
      } catch (_err) {
        // ignore if already completed/stopped
      }
      this._emitStatus("stopped", "Location sharing stopped");
    }

    _emitStatus(state, message) {
      if (this.callbacks.onStatusChange) {
        this.callbacks.onStatusChange(state, message);
      }
    }

    _emitError(message) {
      if (this.callbacks.onError) {
        this.callbacks.onError(message);
      }
    }
  }

  class CustomerLiveTracker {
    constructor(bookingId, callbacks = {}) {
      this.bookingId = bookingId;
      this.callbacks = callbacks;
      this.ws = null;
      this.heartbeatTimer = null;
      this.staleTimer = null;
      this.isStopped = false;
      this.reconnectAttempts = 0;
      this.lastReceivedAt = null;
      this.staleAfterSeconds = 60;
    }

    async start() {
      this.isStopped = false;
      const cfg = await SevyaMapService.getConfig();
      this.staleAfterSeconds = cfg.stale_after_seconds || 60;

      try {
        const latest = await SevyaMapService.getLatestLocation(this.bookingId);
        this._handleSnapshotOrUpdate(latest);
      } catch (err) {
        if (this.callbacks.onError) {
          this.callbacks.onError(err.message || "Unable to fetch latest location");
        }
      }

      this._connectWs();
      this.staleTimer = setInterval(() => this._checkStale(), 10000);
    }

    _connectWs() {
      if (this.isStopped) return;
      const token = global.AuthStorage ? global.AuthStorage.getAccessToken() : null;
      if (!token) return;

      try {
        this.ws = new WebSocket(buildWsUrl(`/ws/customer/${encodeURIComponent(this.bookingId)}`));
      } catch (_err) {
        return;
      }

      this.ws.onopen = () => {
        this.reconnectAttempts = 0;
        this.ws.send(JSON.stringify({ type: "auth", token }));
        this._startHeartbeat();
      };

      this.ws.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data);
          if (msg.type === "location_snapshot" || msg.type === "location_update") {
            this._handleSnapshotOrUpdate(msg);
          } else if (msg.type === "partner_arrived") {
            if (this.callbacks.onArrived) this.callbacks.onArrived(msg);
          } else if (msg.type === "sharing_stopped") {
            if (this.callbacks.onStopped) this.callbacks.onStopped(msg);
          } else if (msg.type === "error" && this.callbacks.onError) {
            this.callbacks.onError(msg.detail || "Live tracking error");
          }
        } catch (_err) {
          // ignore
        }
      };

      this.ws.onclose = () => {
        this._stopHeartbeat();
        if (!this.isStopped && this.reconnectAttempts < 5) {
          this.reconnectAttempts += 1;
          const delay = Math.min(15000, 1500 * this.reconnectAttempts);
          setTimeout(() => this._connectWs(), delay);
        }
      };
    }

    _handleSnapshotOrUpdate(data) {
      if (data.received_at) {
        this.lastReceivedAt = new Date(data.received_at).getTime();
      }
      if (this.callbacks.onUpdate) {
        this.callbacks.onUpdate(data);
      }
    }

    _checkStale() {
      if (!this.lastReceivedAt) return;
      const ageSeconds = (Date.now() - this.lastReceivedAt) / 1000;
      if (ageSeconds > this.staleAfterSeconds && this.callbacks.onStale) {
        this.callbacks.onStale(Math.floor(ageSeconds));
      }
    }

    _startHeartbeat() {
      this._stopHeartbeat();
      this.heartbeatTimer = setInterval(() => {
        if (this.ws && this.ws.readyState === WebSocket.OPEN) {
          this.ws.send(JSON.stringify({ type: "ping" }));
        }
      }, 25000);
    }

    _stopHeartbeat() {
      if (this.heartbeatTimer) {
        clearInterval(this.heartbeatTimer);
        this.heartbeatTimer = null;
      }
    }

    stop() {
      this.isStopped = true;
      this._stopHeartbeat();
      if (this.staleTimer) {
        clearInterval(this.staleTimer);
        this.staleTimer = null;
      }
      if (this.ws) {
        this.ws.close();
        this.ws = null;
      }
    }
  }

  global.SevyaMapService = SevyaMapService;
  global.EmployeeLocationBroadcaster = EmployeeLocationBroadcaster;
  global.CustomerLiveTracker = CustomerLiveTracker;
})(window);
