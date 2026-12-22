import { readFile } from 'node:fs/promises';
import { randomUUID } from 'node:crypto';

const [origin, fixture] = process.argv.slice(2);
const apiKey = process.env.LINGUAKIT_API_KEY;
if (!origin || !fixture || !apiKey) throw new Error('Provide origin, fixture and LINGUAKIT_API_KEY.');
const rows = JSON.parse(await readFile(fixture, 'utf8'));
const runId = randomUUID();
for (const [sourceLanguage, targetLanguage] of [['en', 'vi'], ['vi', 'en'], ['ja', 'vi'], ['ja', 'en']]) {
  for (let index = 0; index < rows.length; index += 5) {
    const items = rows.slice(index, index + 5).map(row => ({ id: row.id, text: row[sourceLanguage] }));
    const start = performance.now();
    const response = await fetch(new URL('/v1/translations', origin), {
      method: 'POST',
      headers: { Authorization: 'Bearer ' + apiKey, 'Content-Type': 'application/json',
        'Idempotency-Key': [runId, sourceLanguage, targetLanguage, index].join('-') },
      body: JSON.stringify({ sourceLanguage, targetLanguage, items, style: 'subtitle' }),
      signal: AbortSignal.timeout(150_000),
    });
    const result = await response.json();
    const ids = new Set(result.items?.map(item => item.id));
    if (!response.ok || ids.size !== items.length || !items.every(item => ids.has(item.id))) process.exitCode = 1;
    console.log(JSON.stringify({ sourceLanguage, targetLanguage, status: response.status,
      seconds: Math.round((performance.now() - start) / 100) / 10,
      ...result }));
  }
}
