export const API_URL = process.env.REACT_APP_API_URL || 'http://localhost:8000';

const KEY = 'rino_session';

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

// ---- session storage -------------------------------------------------
export function loadSession() {
  try {
    const s = JSON.parse(localStorage.getItem(KEY));
    if (!s || new Date(s.expires_at) <= new Date()) {
      localStorage.removeItem(KEY);
      return null;
    }
    return s;
  } catch {
    return null;
  }
}

export function saveSession(tokenResponse) {
  const s = {
    access_token: tokenResponse.access_token,
    expires_at: tokenResponse.expires_at,
    session_expires_at: tokenResponse.session_expires_at,
    username: tokenResponse.user.username,
  };
  localStorage.setItem(KEY, JSON.stringify(s));
  return s;
}

export function clearSession() {
  localStorage.removeItem(KEY);
}

// ---- fetch wrapper ---------------------------------------------------
function errorText(data, fallback) {
  const d = data && data.detail;
  if (typeof d === 'string') return d;
  if (Array.isArray(d)) return d.map((x) => x.msg.replace(/^Value error, /, '')).join('; ');
  return fallback;
}

/**
 * Call the Rino API. Sends the Bearer token automatically.
 * A 401 on an authenticated call clears the session and fires `rino:unauthorized`
 * so App can drop back to the login screen.
 */
export async function api(path, { method = 'GET', body, auth = true } = {}) {
  const headers = {};
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (auth) {
    const s = loadSession();
    if (s) headers.Authorization = `Bearer ${s.access_token}`;
  }

  let res;
  try {
    res = await fetch(`${API_URL}${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError('Could not reach the server', 0);
  }

  if (res.status === 204) return null;
  let data = null;
  try {
    data = await res.json();
  } catch {
    /* non-JSON body */
  }

  if (!res.ok) {
    if (res.status === 401 && auth) {
      clearSession();
      window.dispatchEvent(new Event('rino:unauthorized'));
    }
    throw new ApiError(errorText(data, `Request failed (${res.status})`), res.status);
  }
  return data;
}
