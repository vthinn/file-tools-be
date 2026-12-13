import assert from 'node:assert/strict';
import { test } from 'node:test';
import { facebookVideoLink } from '../src/features/media/contract';
import { findFacebookAsset } from '../src/features/media/facebook-link';

const video = 'https://www.facebook.com/media-kit/videos/1234/';
const watch = 'https://www.facebook.com/watch/?v=1234';
const reel = 'https://www.facebook.com/reel/5678/';
const share = 'https://www.facebook.com/share/r/AbCd123/';
const hosts = new Set(['cdn.example']);
const entries = [
  { url: video, source: 'https://cdn.example/video.mp4?sig=x%2By' },
  { url: reel, aliases: [share], source: 'https://cdn.example/reel.mp4' },
];

test('identifies only supported variants and normalizes numeric video IDs', () => {
  assert.deepEqual(facebookVideoLink(video), { kind: 'video', key: 'video:1234' });
  assert.deepEqual(facebookVideoLink(watch), facebookVideoLink(video));
  assert.deepEqual(facebookVideoLink(reel), { kind: 'reel', key: 'reel:5678' });
  assert.equal(facebookVideoLink(share)?.kind, 'share');
  assert.equal(facebookVideoLink('https://fb.watch/AbCd123/')?.kind, 'share');
  for (const invalid of ['https://facebook.com.example/reel/5678', 'http://facebook.com/reel/5678',
    'https://facebook.com/groups/123/posts/456', 'https://facebook.com/share/p/AbCd123/',
    'https://www.facebook.com/watch/?v=1234&v=5678', 'https://www.facebook.com:8443/reel/5678']) {
    assert.equal(facebookVideoLink(invalid), null);
  }
});

test('matches approved share aliases, preserves signatures and checks the canonical feature flag', () => {
  assert.equal(findFacebookAsset(watch, entries, hosts, () => true).search, '?sig=x%2By');
  assert.equal(findFacebookAsset(share, entries, hosts, () => true).pathname, '/reel.mp4');
  assert.throws(() => findFacebookAsset(share, entries, hosts, kind => kind !== 'reel'), { message: 'SOURCE_BLOCKED' });
  assert.throws(() => findFacebookAsset(share, entries, new Set(['other.example']), () => true), { message: 'SOURCE_BLOCKED' });
  assert.throws(() => findFacebookAsset('https://fb.watch/NotRegistered/', entries, hosts, () => true),
    { message: 'ACCESS_REQUIRED' });
  assert.throws(() => findFacebookAsset(share, [...entries, { ...entries[1], source: 'https://cdn.example/wrong.mp4' }],
    hosts, () => true), { message: 'MULTIPLE_VIDEOS' });
});
