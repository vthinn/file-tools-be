import assert from 'node:assert/strict';
import { test } from 'node:test';
import { twitterVideoLink } from '../src/features/media/contract';
import { acceptedVideoLink, resolveVideoSource } from '../src/features/media/video-link-source';

const post = 'https://twitter.com/SpaceX/status/2077785645645209727?s=20';

test('accepts HTTPS posts on X and Twitter and rejects other URL forms', () => {
  const expected = { kind: 'video', key: 'video:2077785645645209727' };
  assert.deepEqual(twitterVideoLink(post), expected);
  assert.deepEqual(twitterVideoLink('https://www.x.com/i/web/status/2077785645645209727/'), expected);
  assert.deepEqual(twitterVideoLink('https://mobile.twitter.com/SpaceX/status/2077785645645209727'), expected);
  for (const invalid of [
    'http://x.com/SpaceX/status/1', 'https://x.com.example.org/SpaceX/status/1',
    'https://x.com@outside.example/SpaceX/status/1', 'https://name@x.com/SpaceX/status/1',
    'https://x.com:444/SpaceX/status/1', 'https://x.com/SpaceX/status/1#part',
    'https://x.com/i/spaces/1', 'https://x.com/i/broadcasts/1', 'https://x.com/SpaceX',
    'https://x.com/SpaceX/status/1/photo/1', 'https://x.com/SpaceX/status/1/video/2',
    'https://t.co/example', 'https://x.com/SpaceX/status/1/extra',
  ]) assert.equal(twitterVideoLink(invalid), null, invalid);
});

test('requires the local flags and routes to the Twitter extractor', async () => {
  const oldTwitter = process.env.VIDEO_LINK_TWITTER;
  const oldAuto = process.env.VIDEO_LINK_AUTO_EXTRACT;
  try {
    process.env.VIDEO_LINK_TWITTER = '0';
    process.env.VIDEO_LINK_AUTO_EXTRACT = '1';
    assert.throws(() => acceptedVideoLink(post), { message: 'SOURCE_BLOCKED' });
    process.env.VIDEO_LINK_TWITTER = '1';
    process.env.VIDEO_LINK_AUTO_EXTRACT = '0';
    assert.throws(() => acceptedVideoLink(post), { message: 'SOURCE_BLOCKED' });
    process.env.VIDEO_LINK_AUTO_EXTRACT = '1';
    const target = await resolveVideoSource(post, new Set());
    assert.ok(!(target instanceof URL));
    assert.equal(target.provider, 'twitter');
    assert.equal(target.url.href, 'https://x.com/SpaceX/status/2077785645645209727');
  } finally {
    if (oldTwitter === undefined) delete process.env.VIDEO_LINK_TWITTER;
    else process.env.VIDEO_LINK_TWITTER = oldTwitter;
    if (oldAuto === undefined) delete process.env.VIDEO_LINK_AUTO_EXTRACT;
    else process.env.VIDEO_LINK_AUTO_EXTRACT = oldAuto;
  }
});
