'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

const root = path.resolve(__dirname, '..');
const help = fs.readFileSync(path.join(root, 'js/help.js'), 'utf8');
const supportApi = fs.readFileSync(path.join(root, 'api/support.js'), 'utf8');
const data = fs.readFileSync(path.join(root, 'js/data.js'), 'utf8');
const page = fs.readFileSync(path.join(root, 'requests.html'), 'utf8');
const vercel = JSON.parse(fs.readFileSync(path.join(root, 'vercel.json'), 'utf8'));

new vm.Script(help, { filename: 'js/help.js' });
new vm.Script(supportApi, { filename: 'api/support.js' });
new vm.Script(data, { filename: 'js/data.js' });

assert.match(help, /R\.requests = function/);
assert.ok(help.includes("fetch('/api/support'"), 'contact and tracker call the support API');
assert.match(help, /No account or sign-in is required/);
assert.match(page, /data-page="requests"/);
assert.equal(vercel.functions['api/support.js'].maxDuration, 20);

process.stdout.write('PVNXT frontend parse and integration checks passed.\\n');
