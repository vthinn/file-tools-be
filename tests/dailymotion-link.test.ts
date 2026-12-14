import assert from 'node:assert/strict';
import { test } from 'node:test';
import { dailymotionVideoLink } from '../src/features/media/contract';

test('recognizes single-video Dailymotion HTTPS links', () => {
  for (const url of ['https://www.dailymotion.com/video/x94cnnk', 'https://dailymotion.com/embed/video/x94cnnk', 'https://dai.ly/x94cnnk']) {
    assert.deepEqual(dailymotionVideoLink(url), { kind: 'video', key: 'video:x94cnnk' });
  }
  for (const url of [
    'http://dai.ly/x94cnnk', 'https://dai.ly.example.com/x94cnnk', 'https://user@dai.ly/x94cnnk',
    'https://dai.ly:444/x94cnnk', 'https://dailymotion.com/playlist/x94cnnk',
    'https://dailymotion.com/video/x94cnnk?playlist=x1', 'https://dailymotion.com/video/x94cnnk#fragment',
  ]) assert.equal(dailymotionVideoLink(url), null, url);
});
