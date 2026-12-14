import assert from 'node:assert/strict';
import { test } from 'node:test';
import { instagramVideoLink } from '../src/features/media/contract';
import { acceptedVideoLink, resolveVideoSource } from '../src/features/media/video-link-source';

const reel = 'https://www.instagram.com/reel/Chunk8-jurw/?igsh=abc';

test('recognizes a single Instagram Reel, post or IGTV link', () => {
  assert.deepEqual(instagramVideoLink(reel), { kind: 'reel', key: 'reel:Chunk8-jurw' });
  assert.equal(instagramVideoLink('https://instagram.com/p/aye83DjauH/')?.kind, 'video');
  assert.equal(instagramVideoLink('https://www.instagram.com/tv/BkfuX9UB-eK/')?.kind, 'video');
  assert.equal(instagramVideoLink('https://www.instagram.com/creator/reel/Chunk8-jurw/')?.kind, 'reel');
  for (const url of [
    'http://instagram.com/reel/Chunk8-jurw/', 'https://instagram.com.evil.test/reel/Chunk8-jurw/',
    'https://user@instagram.com/reel/Chunk8-jurw/', 'https://instagram.com:444/reel/Chunk8-jurw/',
    'https://instagram.com/reel/Chunk8-jurw/#fragment', 'https://instagram.com/reels/audio/123/',
    'https://instagram.com/stories/user/123/', 'https://instagram.com/p/Chunk8-jurw/embed/',
    'https://instagram.com/share/reel/Chunk8-jurw/', 'https://instagram.com/creator/',
  ]) assert.equal(instagramVideoLink(url), null, url);
});

test('requires both local flags and resolves Instagram to the social worker', async () => {
  const oldInstagram = process.env.VIDEO_LINK_INSTAGRAM;
  const oldAuto = process.env.VIDEO_LINK_AUTO_EXTRACT;
  try {
    process.env.VIDEO_LINK_INSTAGRAM = '0';
    process.env.VIDEO_LINK_AUTO_EXTRACT = '1';
    assert.throws(() => acceptedVideoLink(reel), { message: 'SOURCE_BLOCKED' });
    process.env.VIDEO_LINK_INSTAGRAM = '1';
    process.env.VIDEO_LINK_AUTO_EXTRACT = '0';
    assert.throws(() => acceptedVideoLink(reel), { message: 'SOURCE_BLOCKED' });
    process.env.VIDEO_LINK_AUTO_EXTRACT = '1';
    assert.equal(acceptedVideoLink(reel).href, 'https://www.instagram.com/reel/Chunk8-jurw/');
    const target = await resolveVideoSource(reel, new Set());
    assert.ok(!(target instanceof URL));
    assert.equal(target.provider, 'instagram');
  } finally {
    if (oldInstagram === undefined) delete process.env.VIDEO_LINK_INSTAGRAM;
    else process.env.VIDEO_LINK_INSTAGRAM = oldInstagram;
    if (oldAuto === undefined) delete process.env.VIDEO_LINK_AUTO_EXTRACT;
    else process.env.VIDEO_LINK_AUTO_EXTRACT = oldAuto;
  }
});
