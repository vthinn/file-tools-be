import { llamaClient, translationPromptRevision } from './llama.mjs';
import { createTranslationServer } from './server.mjs';

const appKeys = process.env.LINGUAKIT_APP_KEYS
  ? JSON.parse(process.env.LINGUAKIT_APP_KEYS)
  : { mediakit: process.env.LINGUAKIT_API_KEY };
const modelRevision = process.env.LINGUAKIT_MODEL_REVISION;
if (!appKeys || !Object.keys(appKeys).length ||
    Object.values(appKeys).some(key => typeof key !== 'string' || key.length < 16) ||
    new Set(Object.values(appKeys)).size !== Object.keys(appKeys).length || !modelRevision) {
  throw new Error('Configure application keys of at least 16 characters and LINGUAKIT_MODEL_REVISION.');
}
const client = llamaClient({
  baseUrl: process.env.LLAMA_BASE_URL ?? 'http://localhost:8081',
  model: process.env.LINGUAKIT_MODEL ?? 'Qwen3-4B-Q4_K_M',
});
const server = createTranslationServer({ ...client, appKeys, modelRevision, promptRevision: translationPromptRevision });
server.listen(Number(process.env.PORT ?? 8080), process.env.HOST ?? '127.0.0.1');
