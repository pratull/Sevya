const API_BASE_URL = localStorage.getItem("sevya_api_base") || "http://localhost:8000/api/v1";

const HTTP_STATUS_LABELS = {
  400: "400 Bad Request",
  401: "401 Unauthorized",
  403: "403 Forbidden",
  404: "404 Not Found",
  409: "409 Conflict",
  413: "413 Content Too Large",
  422: "422 Unprocessable Entity",
  429: "429 Too Many Requests",
  500: "500 Internal Server Error",
  503: "503 Service Unavailable",
};

class ApiError extends Error {
  constructor(status, message) {
    const prefix = HTTP_STATUS_LABELS[status] || `HTTP ${status}`;
    super(`${prefix}: ${message}`);
    this.status = status;
    this.rawMessage = message;
  }
}

const AuthStorage = {
  getAccessToken() {
    return localStorage.getItem("sevya_access_token");
  },
  getRefreshToken() {
    return localStorage.getItem("sevya_refresh_token");
  },
  getUser() {
    const raw = localStorage.getItem("sevya_user");
    return raw ? JSON.parse(raw) : null;
  },
  setSession(data) {
    if (data.access_token) localStorage.setItem("sevya_access_token", data.access_token);
    if (data.refresh_token) localStorage.setItem("sevya_refresh_token", data.refresh_token);
    if (data.user) localStorage.setItem("sevya_user", JSON.stringify(data.user));
  },
  clear() {
    localStorage.removeItem("sevya_access_token");
    localStorage.removeItem("sevya_refresh_token");
    localStorage.removeItem("sevya_user");
  },
};

function showAlert(el, message, type = "success") {
  if (!el) return;
  el.textContent = message;
  el.className = `alert show alert-${type}`;
}

function hideAlert(el) {
  if (!el) return;
  el.className = "alert";
  el.textContent = "";
}

async function apiRequest(path, options = {}, retryOn401 = true) {
  const isFormData = options.body instanceof FormData;
  const headers = {
    ...(isFormData ? {} : { "Content-Type": "application/json" }),
    ...(options.headers || {}),
  };

  const token = AuthStorage.getAccessToken();
  if (token && !headers.Authorization) {
    headers.Authorization = `Bearer ${token}`;
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
  });

  if (response.status === 401 && retryOn401 && AuthStorage.getRefreshToken()) {
    const refreshed = await tryRefreshToken();
    if (refreshed) {
      return apiRequest(path, options, false);
    }
  }

  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail =
      typeof data.detail === "string"
        ? data.detail
        : Array.isArray(data.detail)
          ? data.detail.map((e) => `${e.loc?.slice(-1)[0] || "field"}: ${e.msg}`).join("; ")
          : response.statusText || "Request failed";
    throw new ApiError(response.status, detail);
  }

  return data;
}

async function tryRefreshToken() {
  const refreshToken = AuthStorage.getRefreshToken();
  if (!refreshToken) return false;

  try {
    const res = await fetch(`${API_BASE_URL}/auth/refresh`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: refreshToken }),
    });
    if (!res.ok) {
      AuthStorage.clear();
      return false;
    }
    const data = await res.json();
    AuthStorage.setSession(data);
    return true;
  } catch {
    return false;
  }
}

async function logoutSession() {
  const refreshToken = AuthStorage.getRefreshToken();
  try {
    if (refreshToken) {
      await apiRequest(
        "/auth/logout",
        {
          method: "POST",
          body: JSON.stringify({ refresh_token: refreshToken }),
        },
        false
      );
    }
  } finally {
    AuthStorage.clear();
  }
}

/**
 * Update navbar links and account pill based on authenticated role (RBAC).
 */
function syncNavbarRBAC() {
  const user = AuthStorage.getUser();
  const isAuthed = Boolean(user && AuthStorage.getAccessToken());
  const role = isAuthed ? user.role : null;

  document.querySelectorAll("[data-roles]").forEach((el) => {
    const allowed = el.getAttribute("data-roles").split(",").map((r) => r.trim());
    if (isAuthed && allowed.includes(role)) {
      el.classList.remove("hidden");
    } else {
      el.classList.add("hidden");
    }
  });

  const navAuthEl = document.getElementById("nav-auth-area");
  if (!navAuthEl) return;

  if (localStorage.getItem("sevya_senior_mode") === "1") {
    document.body.classList.add("sevya-senior-mode");
  }
  const seniorBtnHtml = `<button type="button" id="nav-senior-btn" class="btn btn-secondary btn-sm" title="Toggle Senior-Friendly Large Text">A+</button>`;

  if (isAuthed) {
    navAuthEl.innerHTML = `
      ${seniorBtnHtml}
      <div style="position:relative; display:inline-block;">
        <button type="button" id="nav-notif-btn" class="btn btn-secondary btn-sm" title="Notifications">
          &#128276; <span id="nav-notif-count">0</span>
        </button>
        <div id="nav-notif-panel" class="hidden" style="position:absolute; right:0; top:115%; width:320px; max-height:360px; overflow-y:auto; background:#fff; border:1px solid var(--border); border-radius:8px; box-shadow:0 8px 24px rgba(0,0,0,0.12); padding:0.75rem; z-index:999;">
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.5rem;">
            <strong style="font-size:0.9rem;">Notifications</strong>
            <button type="button" id="nav-notif-readall" class="btn btn-secondary btn-sm" style="padding:0.2rem 0.5rem; font-size:0.75rem;">Mark all read</button>
          </div>
          <div id="nav-notif-list" style="font-size:0.84rem;">Loading...</div>
        </div>
      </div>
      <span class="user-pill">${escapeHtmlText(user.full_name || user.mobile_number)} · ${escapeHtmlText(role)}</span>
      <button type="button" id="nav-logout-btn" class="btn btn-secondary btn-sm">Logout</button>
    `;
    document.getElementById("nav-logout-btn").addEventListener("click", async () => {
      await logoutSession();
      window.location.href = "index.html";
    });
    initNavbarNotifications();
  } else {
    navAuthEl.innerHTML = `${seniorBtnHtml}<a href="login.html" class="btn btn-secondary btn-sm">Sign In</a>`;
  }
  const seniorBtn = document.getElementById("nav-senior-btn");
  if (seniorBtn) {
    seniorBtn.addEventListener("click", () => {
      const enabled = document.body.classList.toggle("sevya-senior-mode");
      localStorage.setItem("sevya_senior_mode", enabled ? "1" : "0");
    });
  }
}

async function loadNavbarNotifications() {
  const countEl = document.getElementById("nav-notif-count");
  const listEl = document.getElementById("nav-notif-list");
  if (!countEl || !AuthStorage.getAccessToken()) return;
  try {
    const data = await apiRequest("/notifications/my?limit=15", { method: "GET" }, true);
    countEl.textContent = String(data.unread_count || 0);
    if (!listEl) return;
    if (!data.items || !data.items.length) {
      listEl.innerHTML = '<p class="small-muted" style="margin:0;">No notifications yet.</p>';
      return;
    }
    listEl.innerHTML = data.items
      .map(
        (n) => `
        <div style="padding:0.45rem; border-bottom:1px solid var(--border); background:${n.is_read ? "#fff" : "#f0f7f1"};">
          <div style="font-weight:600; color:var(--green-primary);">${escapeHtmlText(n.title)}</div>
          <div style="margin:0.15rem 0;">${escapeHtmlText(n.message)}</div>
          <div style="font-size:0.74rem; color:var(--text-secondary);">${new Date(n.created_at).toLocaleString()}</div>
        </div>`
      )
      .join("");
  } catch (_err) {
    // ignore background poll errors
  }
}

function initNavbarNotifications() {
  const btn = document.getElementById("nav-notif-btn");
  const panel = document.getElementById("nav-notif-panel");
  const readAllBtn = document.getElementById("nav-notif-readall");
  if (!btn || !panel) return;

  btn.addEventListener("click", async () => {
    panel.classList.toggle("hidden");
    if (!panel.classList.contains("hidden")) {
      await loadNavbarNotifications();
    }
  });
  if (readAllBtn) {
    readAllBtn.addEventListener("click", async () => {
      await apiRequest("/notifications/read-all", { method: "POST" }, true);
      await loadNavbarNotifications();
    });
  }
  loadNavbarNotifications();
}

/**
 * Enforce authentication + role permissions on protected pages.
 */
async function enforcePageAccess(allowedRoles, contentEl, gateEl) {
  syncNavbarRBAC();

  if (!AuthStorage.getAccessToken()) {
    if (contentEl) contentEl.classList.add("hidden");
    if (gateEl) {
      gateEl.classList.remove("hidden");
      gateEl.innerHTML = `
        <h2>401 Unauthorized &ndash; Sign In Required</h2>
        <p class="subtitle">Please sign in with your mobile OTP to access this feature.</p>
        <a href="login.html" class="btn">Go to OTP Login</a>
      `;
    }
    return null;
  }

  try {
    const me = await apiRequest("/users/me");
    AuthStorage.setSession({ user: me });
    syncNavbarRBAC();

    if (allowedRoles.length && !allowedRoles.includes(me.role)) {
      if (contentEl) contentEl.classList.add("hidden");
      if (gateEl) {
        gateEl.classList.remove("hidden");
        gateEl.innerHTML = `
          <h2>403 Forbidden – Insufficient Permissions</h2>
          <p class="subtitle">Your role (<strong>${escapeHtmlText(me.role)}</strong>) does not have permission to view this page.</p>
          <a href="profile.html" class="btn">Go to My Profile</a>
        `;
      }
      return null;
    }

    if (gateEl) gateEl.classList.add("hidden");
    if (contentEl) contentEl.classList.remove("hidden");
    return me;
  } catch (err) {
    if (err.status === 401) {
      AuthStorage.clear();
      syncNavbarRBAC();
    }
    if (contentEl) contentEl.classList.add("hidden");
    if (gateEl) {
      gateEl.classList.remove("hidden");
      gateEl.innerHTML = `
        <h2>${escapeHtmlText(err.message)}</h2>
        <p class="subtitle">Authentication or permission verification failed.</p>
        <a href="login.html" class="btn">Return to Login</a>
      `;
    }
    return null;
  }
}

function escapeHtmlText(str) {
  return String(str)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}


/* ── Subtle Rendering Reveal & 3D Pointer Tilt ─────────────────────────── */
(function initSevyaMotion() {
  if (typeof window === "undefined" || !document) return;
  if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;

  const setup = () => {
    const revealTargets = document.querySelectorAll(".page-section, .promo-cream-box, .safety-strip, .partner-banner");
    if ("IntersectionObserver" in window && revealTargets.length) {
      const io = new IntersectionObserver(
        (entries) => {
          entries.forEach((entry) => {
            if (entry.isIntersecting) {
              entry.target.classList.add("is-visible");
              io.unobserve(entry.target);
            }
          });
        },
        { threshold: 0.08 }
      );
      revealTargets.forEach((el) => {
        el.classList.add("sevya-reveal");
        io.observe(el);
      });
    }

    if (window.matchMedia && window.matchMedia("(pointer: fine)").matches) {
      document.querySelectorAll(".hero-photo-wrap").forEach((wrap) => {
        const photo = wrap.querySelector(".hero-photo");
        if (!photo) return;
        wrap.addEventListener("mousemove", (e) => {
          const rect = wrap.getBoundingClientRect();
          const rx = (((e.clientY - rect.top) / rect.height) - 0.5) * -6;
          const ry = (((e.clientX - rect.left) / rect.width) - 0.5) * 8;
          photo.style.transform = `rotateX(${rx.toFixed(2)}deg) rotateY(${ry.toFixed(2)}deg) translateY(-4px) scale(1.01)`;
        });
        wrap.addEventListener("mouseleave", () => {
          photo.style.transform = "";
        });
      });
    }
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", setup);
  } else {
    setup();
  }
})();


/* ── Shared Service Details Formatter ─────────────────────────────────── */
function formatServiceDetailsHtml(details) {
  if (!details || typeof details !== "object") return "";
  const labels = {
    hospital_name: "Hospital",
    visit_type: "Visit",
    department_or_doctor: "Dept/Doctor",
    driver_pickup: "Driver",
    diagnostic_center: "Centre",
    test_type: "Test",
    test_details: "Test Notes",
    care_type: "Care",
    shift_preference: "Shift",
    mobility_status: "Mobility",
    destination_name: "Drop-off",
    trip_type: "Trip",
    mobility_aid: "Aid",
    task_details: "Task",
    preferred_language: "Language",
  };
  const chips = Object.entries(details)
    .filter(([, val]) => val !== null && val !== undefined && String(val).trim() !== "")
    .map(([key, val]) => {
      const label = labels[key] || key.replace(/_/g, " ");
      return `<span class="service-detail-chip"><strong>${escapeHtmlText(label)}:</strong> ${escapeHtmlText(String(val))}</span>`;
    });
  return chips.length ? `<div class="service-detail-chips">${chips.join("")}</div>` : "";
}
