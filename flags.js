(function (global) {
  const POLL_OK_MS = 500;
  const POLL_OFFLINE_MS = 2000;

  function storageKey(user) {
    return `flagpole:snapshot:${user}`;
  }

  function loadSnapshot(user) {
    try {
      const raw = localStorage.getItem(storageKey(user));
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed.flags !== "object" || parsed.flags === null) return null;
      return parsed;
    } catch (_err) {
      return null;
    }
  }

  function saveSnapshot(user, data) {
    try {
      const payload = {
        version: data.version,
        flags: data.flags,
        reasons: data.reasons || {},
        saved_at: new Date().toISOString(),
      };
      localStorage.setItem(storageKey(user), JSON.stringify(payload));
      return payload;
    } catch (_err) {
      return { version: data.version, flags: data.flags, reasons: data.reasons || {}, saved_at: new Date().toISOString() };
    }
  }

  function clearSnapshots() {
    try {
      const toRemove = [];
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i);
        if (k && k.startsWith("flagpole:snapshot:")) toRemove.push(k);
      }
      toRemove.forEach((k) => localStorage.removeItem(k));
    } catch (_err) {
      // ignore storage errors in private mode
    }
  }

  function applyFlags(flags) {
    const safeFlags = flags || {};
    const warned = new Set();

    document.querySelectorAll("[data-flag]").forEach((el) => {
      const key = el.dataset.flag;
      if (!(key in safeFlags) && !warned.has(key)) {
        warned.add(key);
        console.warn(`[FlagPole] Unknown flag referenced in DOM: "${key}" (treating as off)`);
      }
      el.hidden = !safeFlags[key];
    });

    document.querySelectorAll("[data-flag-off]").forEach((el) => {
      const key = el.dataset.flagOff;
      if (!(key in safeFlags) && !warned.has(key)) {
        warned.add(key);
        console.warn(`[FlagPole] Unknown flag referenced in DOM: "${key}" (treating as off)`);
      }
      el.hidden = !!safeFlags[key];
    });
  }

  function createClient({ user, clientKey, onUpdate, onStatus, onFallbackUser }) {
    const state = {
      user,
      headers: { "X-Client-Key": clientKey },
      version: 0,
      flags: {},
      reasons: {},
      savedAt: null,
      online: true,
      stopped: false,
      timerId: null,
      lastLatencyMs: null,
    };

    function notifyUpdate() {
      applyFlags(state.flags);
      if (onUpdate) {
        onUpdate({
          version: state.version,
          user: state.user,
          flags: state.flags,
          reasons: state.reasons,
          savedAt: state.savedAt,
          lastLatencyMs: state.lastLatencyMs,
        });
      }
    }

    function setOnline(isOnline) {
      state.online = isOnline;
      if (onStatus) {
        onStatus({ online: isOnline, savedAt: state.savedAt });
      }
    }

    async function reloadSnapshot(latestEventTs = null) {
      const res = await fetch(`/api/evaluate?user=${encodeURIComponent(state.user)}`, {
        headers: state.headers,
      });

      if (res.status === 404) {
        // unknown demo user -> fall back to first user returned by /api/users
        const usersRes = await fetch("/api/users", { headers: state.headers });
        if (usersRes.ok) {
          const users = await usersRes.json();
          if (users.length > 0 && users[0] !== state.user) {
            state.user = users[0];
            if (onFallbackUser) onFallbackUser(state.user);
            return reloadSnapshot(latestEventTs);
          }
        }
        throw new Error("unknown_user");
      }

      if (!res.ok) {
        throw new Error(`evaluate failed (${res.status})`);
      }

      const data = await res.json();
      state.version = data.version;
      state.flags = data.flags || {};
      state.reasons = data.reasons || {};

      if (latestEventTs) {
        const diff = Date.now() - Date.parse(latestEventTs);
        if (!Number.isNaN(diff)) {
          state.lastLatencyMs = Math.max(0, diff);
        }
      }

      const snap = saveSnapshot(state.user, data);
      state.savedAt = snap.saved_at;
      setOnline(true);
      notifyUpdate();
    }

    async function pollLoop() {
      if (state.stopped) return;
      let nextDelay = POLL_OK_MS;

      try {
        const res = await fetch(`/api/changes?since=${state.version}`, {
          headers: state.headers,
        });

        if (res.status === 409) {
          await reloadSnapshot();
        } else if (!res.ok) {
          throw new Error(`changes failed (${res.status})`);
        } else {
          const { events } = await res.json();
          let hasGap = false;
          for (let i = 0; i < events.length; i++) {
            if (events[i].version !== state.version + 1 + i) {
              hasGap = true;
              console.error(
                `[FlagPole] Version gap detected: expected ${state.version + 1 + i}, got ${events[i].version}`
              );
              break;
            }
          }

          if (hasGap) {
            await reloadSnapshot();
          } else if (events.length > 0) {
            const newestTs = events[events.length - 1].ts;
            await reloadSnapshot(newestTs);
          } else if (!state.online) {
            // server just came back online -> sync full snapshot
            await reloadSnapshot();
          }
        }
      } catch (_err) {
        setOnline(false);
        nextDelay = POLL_OFFLINE_MS;
      }

      if (!state.stopped) {
        state.timerId = setTimeout(pollLoop, nextDelay);
      }
    }

    async function start() {
      const cached = loadSnapshot(state.user);
      if (cached) {
        state.version = cached.version || 0;
        state.flags = cached.flags || {};
        state.reasons = cached.reasons || {};
        state.savedAt = cached.saved_at || null;
        notifyUpdate();
      } else {
        // fail-safe: hide data-flag sections, show data-flag-off sections
        applyFlags({});
      }

      try {
        await reloadSnapshot();
      } catch (_err) {
        setOnline(false);
      }

      if (!state.stopped) {
        state.timerId = setTimeout(pollLoop, state.online ? POLL_OK_MS : POLL_OFFLINE_MS);
      }
    }

    function stop() {
      state.stopped = true;
      if (state.timerId) {
        clearTimeout(state.timerId);
        state.timerId = null;
      }
    }

    return { start, stop };
  }

  global.FlagPole = {
    createClient,
    applyFlags,
    clearSnapshots,
  };
})(window);
