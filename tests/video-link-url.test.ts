import assert from 'node:assert/strict';
import { test } from 'node:test';
import { directVideoRedirect, directVideoUrl, selectPublicAddress } from '../src/features/media/video-link-url';

const hosts = new Set(['media.example', 'cdn.example']);
test('accepts approved HTTPS hosts and retains the signed query', () => {
  assert.equal(directVideoUrl('https://MEDIA.example/video?token=a%2Bb&x=1', hosts).search,
    '?token=a%2Bb&x=1');
});

test('rejects non-HTTPS, unapproved hosts, credentials, ports and oversized input', () => {
  for (const url of ['http://media.example/video', 'https://wrong.example/video',
    'https://user@media.example/video', 'https://media.example:8443/video',
    'https://127.0.0.1/video', 'https://media.example/' + 'a'.repeat(4096)]) {
    assert.throws(() => directVideoUrl(url, hosts));
  }
});

test('accepts a public address but rejects empty or mixed private DNS answers', () => {
  const publicAddress = { address: '93.184.215.14', family: 4 };
  assert.deepEqual(selectPublicAddress([publicAddress]), publicAddress);
  for (const address of ['127.0.0.1', '10.0.0.1', '169.254.1.1', '192.168.1.1', '100.64.0.1',
    '::1', 'fc00::1', 'fe80::1', '::ffff:127.0.0.1']) {
    assert.throws(() => selectPublicAddress([publicAddress, { address, family: address.includes(':') ? 6 : 4 }]));
  }
  assert.throws(() => selectPublicAddress([]));
});

test('validates each redirect and enforces the hop limit', () => {
  const original = new URL('https://media.example/video');
  assert.equal(directVideoRedirect(original, '/file?sig=a%2Bb', 0, hosts).href,
    'https://media.example/file?sig=a%2Bb');
  assert.equal(directVideoRedirect(original, 'https://cdn.example/file', 2, hosts).hostname, 'cdn.example');
  assert.throws(() => directVideoRedirect(original, 'http://cdn.example/file', 0, hosts));
  assert.throws(() => directVideoRedirect(original, 'https://unapproved.example/file', 0, hosts));
  assert.throws(() => directVideoRedirect(original, '/file', 3, hosts));
});
