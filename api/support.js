/**
 * PVNXT guest support API gateway.
 *
 * This Vercel function keeps Frappe credentials server-side and forwards only
 * allow-listed operations to the private PVNXT Support app installed on Frappe.
 *
 * Required Vercel environment variables:
 *   PVNXT_SUPPORT_API_URL     e.g. https://desk.pvnxt.com
 *   PVNXT_SUPPORT_API_KEY     Frappe API key for a least-privilege service user
 *   PVNXT_SUPPORT_API_SECRET  matching Frappe API secret
 * Optional:
 *   PVNXT_SUPPORT_TIMEOUT_MS  default 12000
 *
 * The companion pvnxt_support Frappe app must implement the whitelisted methods
 * documented in docs/TICKETING_IMPLEMENTATION.md. Do not point this gateway at
 * an untrusted or user-controlled URL.
 */
'use strict';

const crypto = require('crypto');

const METHODS = Object.freeze({
  create: 'pvnxt_support.api.guest.create_ticket',
  request_code: 'pvnxt_support.api.guest.request_access_code',
  verify_code: 'pvnxt_support.api.guest.verify_access_code',
  list: 'pvnxt_support.api.guest.list_my_tickets',
  detail: 'pvnxt_support.api.guest.get_ticket',
  reply: 'pvnxt_support.api.guest.add_reply',
  logout: 'pvnxt_support.api.guest.revoke_guest_session'
});

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const PORTALS = new Set(['studio', 'go', 'connect', 'scada', 'atlas', 'artha', 'account']);
const CATEGORIES = new Set([
  'login_access', 'account', 'project', 'technical', 'payment',
  'installation', 'plant_monitoring', 'feature_request', 'other'
]);
const ISSUE_TYPES = new Set(['question', 'bug', 'incident', 'request']);

function clean(value, max) {
  return String(value == null ? '' : value).replace(/[\u0000-\u001f\u007f]/g, '').trim().slice(0, max);
}
function json(res, status, body) {
  res.status(status);
  res.setHeader('Content-Type', 'application/json; charset=utf-8');
  res.setHeader('Cache-Control', 'no-store');
  return res.json(body);
}
function getBody(req) {
  if (req.body && typeof req.body === 'object') return req.body;
  if (typeof req.body === 'string') {
    try { return JSON.parse(req.body); } catch (_) { return {}; }
  }
  return {};
}
function originAllowed(req) {
  const origin = req.headers.origin;
  if (!origin) return process.env.NODE_ENV !== 'production';
  let parsed;
  try { parsed = new URL(origin); } catch (_) { return false; }
  const host = String(req.headers.host || '').toLowerCase();
  if (host && parsed.host.toLowerCase() === host) return true;
  const configured = String(process.env.PVNXT_HELP_ALLOWED_ORIGINS || 'https://help.pvnxt.com')
    .split(',').map((x) => x.trim()).filter(Boolean);
  return configured.includes(parsed.origin);
}
function getSession(req) {
  const raw = String(req.headers.cookie || '');
  const match = raw.match(/(?:^|;\s*)pvnxt_guest_session=([^;]+)/);
  if (!match) return '';
  try { return decodeURIComponent(match[1]); } catch (_) { return ''; }
}
function payloadFor(action, body, session) {
  if (action === 'create') {
    const data = {
      name: clean(body.name, 120),
      email: clean(body.email, 254).toLowerCase(),
      phone: clean(body.phone, 30),
      portal: clean(body.portal, 24).toLowerCase(),
      category: clean(body.category, 40).toLowerCase(),
      issue_type: clean(body.issue_type, 24).toLowerCase(),
      subject: clean(body.subject, 160),
      description: clean(body.description, 5000),
      project_reference: clean(body.project_reference, 100),
      platform: clean(body.platform, 24),
      source_channel: body.source_channel === 'ai' ? 'ai' : 'web', // browser handoff can only identify web or AI
      source_page: clean(body.source_page, 300),
      website: clean(body.website, 200) // honeypot; must remain empty
    };
    if (!data.name || !EMAIL_RE.test(data.email) || !PORTALS.has(data.portal) ||
        !CATEGORIES.has(data.category) || !ISSUE_TYPES.has(data.issue_type) ||
        !data.subject || !data.description) {
      const error = new Error('Please check the required ticket details.');
      error.statusCode = 400;
      throw error;
    }
    if (data.website) {
      const error = new Error('Request could not be accepted.');
      error.statusCode = 400;
      throw error;
    }
    return data;
  }
  if (action === 'request_code') {
    const email = clean(body.email, 254).toLowerCase();
    if (!EMAIL_RE.test(email)) {
      const error = new Error('Enter a valid email address.');
      error.statusCode = 400; throw error;
    }
    return { email };
  }
  if (action === 'verify_code') {
    const email = clean(body.email, 254).toLowerCase();
    const code = clean(body.code, 8);
    if (!EMAIL_RE.test(email) || !/^\d{6}$/.test(code)) {
      const error = new Error('Enter your email address and the six-digit code.');
      error.statusCode = 400; throw error;
    }
    return { email, code };
  }
  if (action === 'list') {
    if (!session) {
      const error = new Error('Verify your email to view your requests.');
      error.statusCode = 401; throw error;
    }
    return { guest_session: session };
  }
  if (action === 'detail') {
    const reference = clean(body.reference, 40);
    if (!session || !reference) {
      const error = new Error('Verify your email and choose a valid ticket.');
      error.statusCode = session ? 400 : 401; throw error;
    }
    return { guest_session: session, reference };
  }
  if (action === 'reply') {
    const reference = clean(body.reference, 40);
    const message = clean(body.message, 4000);
    if (!session || !reference || !message) {
      const error = new Error('Verify your email and enter a reply.');
      error.statusCode = session ? 400 : 401; throw error;
    }
    return { guest_session: session, reference, message };
  }
  if (action === 'logout') {
    return session ? { guest_session: session } : {};
  }
  const error = new Error('Unsupported support action.');
  error.statusCode = 400; throw error;
}

// Per-instance throttling is an additional guard only. The Frappe app must
// enforce authoritative limits in Redis because serverless instances are not shared.
const requestWindows = new Map();
function rateLimited(key, limit, windowMs) {
  const now = Date.now();
  const recent = (requestWindows.get(key) || []).filter((t) => now - t < windowMs);
  recent.push(now);
  requestWindows.set(key, recent);
  if (requestWindows.size > 5000) {
    for (const [k, values] of requestWindows) {
      if (!values.length || now - values[values.length - 1] > windowMs) requestWindows.delete(k);
    }
  }
  return recent.length > limit;
}

module.exports = async function support(req, res) {
  res.setHeader('Cache-Control', 'no-store');
  res.setHeader('X-Content-Type-Options', 'nosniff');
  res.setHeader('Referrer-Policy', 'no-referrer');

  if (req.method !== 'POST') {
    res.setHeader('Allow', 'POST');
    return json(res, 405, { error: 'Method not allowed.' });
  }
  if (!originAllowed(req)) return json(res, 403, { error: 'Origin not allowed.' });

  const ip = clean((req.headers['x-forwarded-for'] || '').split(',')[0] || 'unknown', 80);
  if (rateLimited(ip, 40, 60 * 1000)) return json(res, 429, { error: 'Too many requests. Try again shortly.' });

  const body = getBody(req);
  const action = clean(body.action, 30);
  if (!Object.prototype.hasOwnProperty.call(METHODS, action)) {
    return json(res, 400, { error: 'Unsupported support action.' });
  }
  if (JSON.stringify(body).length > 12000) return json(res, 413, { error: 'Request is too large.' });

  const base = String(process.env.PVNXT_SUPPORT_API_URL || '').replace(/\/+$/, '');
  const key = process.env.PVNXT_SUPPORT_API_KEY;
  const secret = process.env.PVNXT_SUPPORT_API_SECRET;
  if (!base || !key || !secret) {
    return json(res, 503, { error: 'Ticket management is not connected yet. Please use WhatsApp or email.' });
  }
  let baseUrl;
  try { baseUrl = new URL(base); } catch (_) { return json(res, 503, { error: 'Support service configuration is invalid.' }); }
  if (baseUrl.protocol !== 'https:' && baseUrl.hostname !== 'localhost') {
    return json(res, 503, { error: 'Support service must use HTTPS.' });
  }

  let payload;
  try { payload = payloadFor(action, body, getSession(req)); }
  catch (error) { return json(res, error.statusCode || 400, { error: error.message }); }

  const timeoutMs = Math.min(Math.max(Number(process.env.PVNXT_SUPPORT_TIMEOUT_MS) || 12000, 3000), 20000);
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  const requestId = crypto.randomUUID();

  try {
    const response = await fetch(base + '/api/method/' + METHODS[action], {
      method: 'POST',
      redirect: 'error',
      headers: {
        'Content-Type': 'application/json',
        'Accept': 'application/json',
        'Authorization': 'token ' + key + ':' + secret,
        'X-PVNXT-Request-ID': requestId,
        'X-PVNXT-Client-IP': ip
      },
      body: JSON.stringify(payload),
      signal: controller.signal
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) {
      // Frappe uses PermissionError for an expired/missing guest session. Map
      // it to a login-required response so the tracker can show email OTP again.
      const exceptionType = String(result && result.exc_type || '').split('.').pop();
      if (['list', 'detail', 'reply'].includes(action) && exceptionType === 'PermissionError') {
        return json(res, 401, { error: 'Your support session has expired. Verify your email again.' });
      }
      const status = response.status === 417 ? 400 : response.status >= 400 && response.status < 500 ? response.status : 502;
      const safeMessage = status === 400
        ? 'Please check the ticket details and try again.'
        : status === 401 || status === 403
          ? 'The support service could not authorise this request.'
          : 'The support service could not complete this request.';
      return json(res, status, { error: safeMessage, request_id: requestId });
    }

    const message = result && result.message ? result.message : {};
    if (action === 'logout') {
      res.setHeader('Set-Cookie', 'pvnxt_guest_session=; Path=/api/support; HttpOnly; Secure; SameSite=Lax; Max-Age=0');
      return json(res, 200, { logged_out: true });
    }
    if (action === 'verify_code') {
      const session = clean(message.guest_session, 512);
      if (!session) return json(res, 502, { error: 'Email verification did not return a support session.' });
      res.setHeader('Set-Cookie', 'pvnxt_guest_session=' + encodeURIComponent(session) +
        '; Path=/api/support; HttpOnly; Secure; SameSite=Lax; Max-Age=604800');
      const safe = { verified: true, tickets: Array.isArray(message.tickets) ? message.tickets : [] };
      return json(res, 200, safe);
    }
    return json(res, 200, message && typeof message === 'object' ? message : { result: message });
  } catch (error) {
    const message = error.name === 'AbortError'
      ? 'The support service took too long to respond. Please try again.'
      : 'The support service is temporarily unavailable. Please try again.';
    return json(res, 502, { error: message, request_id: requestId });
  } finally {
    clearTimeout(timer);
  }
};
