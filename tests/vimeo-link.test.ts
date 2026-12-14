import assert from 'node:assert/strict';
import { test } from 'node:test';
import { vimeoVideoLink } from '../src/features/media/contract';
import { acceptedVideoLink, resolveVideoSource } from '../src/features/media/video-link-source';

const video = 'https://www.vimeo.com/76979871?share=copy';

test('recognizes a single public Vimeo or Vimeo Player video URL', () => {
  const expected = { kind: 'video', key: 'video:76979871' };
  assert.deepEqual(vimeoVideoLink(video), expected);
  assert.deepEqual(vimeoVideoLink('https://player.vimeo.com/video/76979871/'), expected);
  for (const url of [
    'http://vimeo.com/76979871', 'https://vimeo.com.evil.test/76979871', 'https://user@vimeo.com/76979871',
    'https://vimeo.com:444/76979871', 'https://vimeo.com/76979871#fragment', 'https://vimeo.com/76979871/abc123',
    'https://player.vimeo.com/video/76979871?h=abc123', 'https://vimeo.com/76979871?password=abc',
    'https://vimeo.com/channels/staffpicks', 'https://vimeo.com/showcase/76979871',
    'https://vimeo.com/event/76979871', 'https://vimeo.com/ondemand/76979871',
  ]) assert.equal(vimeoVideoLink(url), null, url);
});

test('requires both local flags and routes only the public player URL to Vimeo', async () => {
  const oldVimeo = process.env.VIDEO_LINK_VIMEO;
  const oldAuto = process.env.VIDEO_LINK_AUTO_EXTRACT;
  try {
    process.env.VIDEO_LINK_VIMEO = '0';
    process.env.VIDEO_LINK_AUTO_EXTRACT = '1';
    assert.throws(() => acceptedVideoLink(video), { message: 'SOURCE_BLOCKED' });
    process.env.VIDEO_LINK_VIMEO = '1';
    process.env.VIDEO_LINK_AUTO_EXTRACT = '0';
    assert.throws(() => acceptedVideoLink(video), { message: 'SOURCE_BLOCKED' });
    process.env.VIDEO_LINK_AUTO_EXTRACT = '1';
    const target = await resolveVideoSource(video, new Set());
    assert.ok(!(target instanceof URL));
    assert.equal(target.provider, 'vimeo');
    assert.equal(target.url.href, 'https://player.vimeo.com/video/76979871');
  } finally {
    if (oldVimeo === undefined) delete process.env.VIDEO_LINK_VIMEO;
    else process.env.VIDEO_LINK_VIMEO = oldVimeo;
    if (oldAuto === undefined) delete process.env.VIDEO_LINK_AUTO_EXTRACT;
    else process.env.VIDEO_LINK_AUTO_EXTRACT = oldAuto;
  }
});
