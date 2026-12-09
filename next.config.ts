import type { NextConfig } from 'next';

const config: NextConfig = { serverExternalPackages: ['bullmq', 'ioredis', 'yauzl'] };
export default config;
