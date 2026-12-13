import assert from 'node:assert/strict';
import { test } from 'node:test';
import { tiktokVideoLink } from '../src/features/media/contract';
import { findTikTokAsset } from '../src/features/media/tiktok-link';

const standard = 'https://www.tiktok.com/@creator.one/video/7461234567890123456';
const short = 'https://vm.tiktok.com/Example12/';
const hosts = new Set(['media.example']);
const entries = [{ url: standard, aliases: [short], source: 'https://media.example/vertical.mp4?sig=a%2Bb' }];

test('recognizes TikTok video and short links without a network request', () => {
  assert.deepEqual(tiktokVideoLink(standard + '?utm_source=share'), { kind: 'video', key: 'video:7461234567890123456' });
  assert.equal(tiktokVideoLink(short)?.kind, 'short');
  assert.equal(tiktokVideoLink('https://vt.tiktok.com/Example12/')?.kind, 'short');
  assert.equal(tiktokVideoLink('https://www.tiktok.com/t/Example12/')?.kind, 'short');
  for (const url of ['https://tiktok.com.test/@a/video/123', 'https://www.tiktok.com/@a',
    'https://www.tiktok.com/@a/photo/123', 'https://www.tiktok.com/@a/live',
    'http://vm.tiktok.com/Example12/', 'https://a@vm.tiktok.com/Example12/',
    'https://vm.tiktok.com:444/Example12/']) assert.equal(tiktokVideoLink(url), null, url);
});

test('resolves only registered aliases to a single approved MP4', () => {
  for (const url of [standard, short]) {
    assert.equal(findTikTokAsset(url, entries, hosts).search, '?sig=a%2Bb');
  }
  assert.throws(() => findTikTokAsset('https://vt.tiktok.com/Example12/', entries, hosts), { message: 'ACCESS_REQUIRED' });
  assert.throws(() => findTikTokAsset(short, [{ url: short, aliases: [short], source: entries[0].source }], hosts),
    { message: 'ACCESS_REQUIRED' });
  assert.throws(() => findTikTokAsset(short, [...entries, ...entries], hosts), { message: 'MULTIPLE_VIDEOS' });
  assert.throws(() => findTikTokAsset(short, entries, new Set()), { message: 'SOURCE_BLOCKED' });
});
