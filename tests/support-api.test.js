'use strict';

const assert = require('node:assert/strict');
const support = require('../api/support');

function response() {
  return {
    statusCode: 200,
    headers: {},
    body: null,
    status(code) { this.statusCode = code; return this; },
    setHeader(name, value) { this.headers[name.toLowerCase()] = value; return this; },
    json(body) { this.body = body; return this; }
  };
}
function request(action, extra = {}, options = {}) {
  return {
    method: options.method || 'POST',
    headers: Object.assign({
      host: 'help.pvnxt.com',
      origin: 'https://help.pvnxt.com',
      'x-forwarded-for': '203.0.113.10',
      cookie: ''
    }, options.headers || {}),
    body: Object.assign({ action }, extra)
  };
}
const ticket = {
  name: 'Test Customer',
  email: 'guest@example.com',
  phone: '',
  portal: 'studio',
  category: 'technical',
  issue_type: 'bug',
  subject: 'Test ticket',
  description: 'The page did not load.',
  project_reference: '',
  platform: 'web',
  source_channel: 'web',
  source_page: '/contact.html',
  website: ''
};

async function run() {
  const envNames = [
    'NODE_ENV',
    'PVNXT_SUPPORT_API_URL',
    'PVNXT_SUPPORT_API_KEY',
    'PVNXT_SUPPORT_API_SECRET'
  ];
  const savedEnv = Object.fromEntries(envNames.map((key) => [key, process.env[key]]));
  const originalFetch = global.fetch;
  let forwarded = null;

  process.env.NODE_ENV = 'test';
  process.env.PVNXT_SUPPORT_API_URL = 'https://desk.pvnxt.com';
  process.env.PVNXT_SUPPORT_API_KEY = 'test-key';
  process.env.PVNXT_SUPPORT_API_SECRET = 'test-secret';
  global.fetch = async (url, options) => {
    forwarded = { url, options };
    const payload = JSON.parse(options.body);
    if (url.endsWith('verify_access_code')) {
      return { ok: true, status: 200, json: async () => ({ message: { guest_session: 'opaque-test-session', tickets: [] } }) };
    }
    if (url.endsWith('get_ticket')) {
      return { ok: true, status: 200, json: async () => ({ message: { ticket: { reference: payload.reference } } }) };
    }
    return { ok: true, status: 200, json: async () => ({ message: { reference: 'PV-2026-A1B2C3D4E5F60718', created: true } }) };
  };

  try {
    let res = response();
    await support(request('', {}, { method: 'GET' }), res);
    assert.equal(res.statusCode, 405, 'GET must be rejected');

    res = response();
    await support(request('create', Object.assign({}, ticket, { portal: 'unknown' })), res);
    assert.equal(res.statusCode, 400, 'unknown portals must be rejected');

    res = response();
    await support(request('create', Object.assign({}, ticket, { source_channel: 'whatsapp' })), res);
    assert.equal(res.statusCode, 200, 'a valid guest web ticket must be forwarded');
    assert.equal(res.body.reference, 'PV-2026-A1B2C3D4E5F60718');
    assert.match(forwarded.options.headers.Authorization, /^token test-key:test-secret$/);
    assert.equal(JSON.parse(forwarded.options.body).source_channel, 'web', 'unknown browser channels must default to web');
    assert.equal(forwarded.options.redirect, 'error', 'upstream redirects must not be followed');

    res = response();
    await support(request('create', Object.assign({}, ticket, { source_channel: 'ai' })), res);
    assert.equal(res.statusCode, 200);
    assert.equal(JSON.parse(forwarded.options.body).source_channel, 'ai', 'confirmed AI handoff must be attributed to AI');
    res = response();
    await support(request('create', Object.assign({}, ticket, { source_channel: 'whatsapp' })), res);
    assert.equal(res.statusCode, 200);
    assert.equal(JSON.parse(forwarded.options.body).source_channel, 'web', 'browser cannot spoof the trusted WhatsApp channel');

    res = response();
    await support(request('list'), res);
    assert.equal(res.statusCode, 401, 'ticket list must require a guest session');

    // Malformed cookie encoding should be treated as a missing session, not a 500.
    res = response();
    await support(request('list', {}, {
      headers: { cookie: 'pvnxt_guest_session=%E0%A4%A' }
    }), res);
    assert.equal(res.statusCode, 401, 'malformed guest cookie must fall back to OTP verification');

    // Frappe PermissionError on a protected tracker action means the guest
    // session is no longer valid; return a clear re-verification response.
    global.fetch = async () => ({
      ok: false,
      status: 403,
      json: async () => ({ exc_type: 'PermissionError' })
    });
    res = response();
    await support(request('list', {}, {
      headers: { cookie: 'pvnxt_guest_session=expired-session' }
    }), res);
    assert.equal(res.statusCode, 401, 'expired session must return a login-required status');
    assert.match(res.body.error, /Verify your email again/);

    global.fetch = async (url, options) => {
      forwarded = { url, options };
      const payload = JSON.parse(options.body);
      if (url.endsWith('verify_access_code')) {
        return { ok: true, status: 200, json: async () => ({ message: { guest_session: 'opaque-test-session', tickets: [] } }) };
      }
      if (url.endsWith('get_ticket')) {
        return { ok: true, status: 200, json: async () => ({ message: { ticket: { reference: payload.reference } } }) };
      }
      return { ok: true, status: 200, json: async () => ({ message: { reference: 'PV-2026-A1B2C3D4E5F60718', created: true } }) };
    };

    res = response();
    await support(request('verify_code', { email: 'guest@example.com', code: '123456' }), res);
    assert.equal(res.statusCode, 200);
    assert.equal(res.body.verified, true);
    assert.equal(Object.prototype.hasOwnProperty.call(res.body, 'guest_session'), false);
    assert.match(res.headers['set-cookie'], /HttpOnly/);
    assert.match(res.headers['set-cookie'], /Secure/);
    assert.match(res.headers['set-cookie'], /SameSite=Lax/);
    assert.match(res.headers['set-cookie'], /Path=\/api\/support/);

    res = response();
    await support(request('detail', { reference: 'PV-2026-A1B2C3D4E5F60718' }, {
      headers: { cookie: 'pvnxt_guest_session=opaque-test-session' }
    }), res);
    assert.equal(res.statusCode, 200);
    assert.equal(res.body.ticket.reference, 'PV-2026-A1B2C3D4E5F60718');

    res = response();
    await support(request('logout', {}, {
      headers: { cookie: 'pvnxt_guest_session=opaque-test-session' }
    }), res);
    assert.equal(res.statusCode, 200);
    assert.match(res.headers['set-cookie'], /Max-Age=0/);

    res = response();
    await support(request('create', ticket, {
      headers: { origin: 'https://evil.example' }
    }), res);
    assert.equal(res.statusCode, 403, 'unapproved origins must be rejected');

    delete process.env.PVNXT_SUPPORT_API_URL;
    res = response();
    await support(request('create', ticket), res);
    assert.equal(res.statusCode, 503, 'missing backend configuration must fail closed');

    process.stdout.write('PVNXT support API tests passed.\n');
  } finally {
    global.fetch = originalFetch;
    for (const [key, value] of Object.entries(savedEnv)) {
      if (value === undefined) delete process.env[key];
      else process.env[key] = value;
    }
  }
}

run().catch((error) => {
  process.stderr.write((error && error.stack) || String(error));
  process.exitCode = 1;
});
