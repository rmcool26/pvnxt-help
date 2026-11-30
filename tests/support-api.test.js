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
  const savedEnv = {
    NODE_ENV: process.env.NODE_ENV,
    PVNXT_SUPPORT_API_URL: process.env.PVNXT_SUPPORT_API_URL,
    PVNXT_SUPPORT_API_KEY: process.env.PVNXT_SUPPORT_API_KEY,
    PVNXT_SUPPORT_API_SECRET: process.env.PVNXT_SUPPORT_API_SECRET
  };
  const originalFetch = global.fetch;
  process.env.NODE_ENV = 'test';
  process.env.PVNXT_SUPPORT_API_URL = 'https://desk.pvnxt.com';
  process.env.PVNXT_SUPPORT_API_KEY = 'test-key';
  process.env.PVNXT_SUPPORT_API_SECRET = 'test-secret';

  try {
    let res = response();
    await support(request('', {}, { method: 'GET' }), res);
    assert.equal(res.statusCode, 405, 'GET must be rejected');

    res = response();
    await support(request('create', Object.assign({}, ticket, { portal: 'unknown' })), res);
    assert.equal(res.statusCode, 400, 'unknown portals must be rejected');

    res = response();
    await support(request('create', Object.assign({}, ticket, { source_channel: 'whatsapp' })), res);
    assert.equal(res.statusCode, 200, 'public create must accept a valid web ticket');

    // Confirm the source channel is determined by the public API, not supplied by
    // an untrusted browser. It must always be recorded as web.
    let forwarded;
    global.fetch = async (url, options) => {
      forwarded = { url, options };
      return { ok: true, status: 200, json: async () => ({ message: { reference: 'PV-2026-00001', created: true } }) };
    };
    res = response();
    await support(request('create', Object.assign({}, ticket, { source_channel: 'whatsapp' })), res);
    assert.equal(res.statusCode, 200);
    assert.equal(res.body.reference, 'PV-2026-00001');
    assert.match(forwarded.options.headers.Authorization, /^token test-key:test-secret$/);
    assert.equal(JSON.parse(forwarded.options.body).source_channel, 'web');

    res = response();
    await support(request('list'), res);
    assert.equal(res.statusCode, 401, 'ticket list must require a guest session');

    global.fetch = async () => ({
      ok: true, status: 200,
      json: async () => ({ message: { guest_session: 'opaque-test-session', tickets: [] } })
    });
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
    await support(request('detail', { reference: 'PV-2026-00001' }, {
      headers: { cookie: 'pvnxt_guest_session=opaque-test-session' }
    }), res);
    assert.equal(res.statusCode, 200);

    res = response();
    await support(request('create', Object.assign({}, ticket), {
      headers: { origin: 'https://evil.example' }
    }), res);
    assert.equal(res.statusCode, 403, 'unapproved origins must be rejected');

    const originalUrl = process.env.PVNXT_SUPPORT_API_URL;
    delete process.env.PVNXT_SUPPORT_API_URL;
    res = response();
    await support(request('create', ticket), res);
    assert.equal(res.statusCode, 503, 'missing backend configuration must fail closed');
    process.env.PVNXT_SUPPORT_API_URL = originalUrl;

    process.stdout.write('PVNXT support API tests passed.\\n');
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
