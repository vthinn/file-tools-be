FROM node:24-bookworm-slim AS dependencies
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci

FROM dependencies AS worker
RUN apt-get update && apt-get install -y --no-install-recommends libreoffice-writer libreoffice-impress libreoffice-calc python3-uno poppler-utils fonts-dejavu-core fonts-liberation fonts-crosextra-carlito && rm -rf /var/lib/apt/lists/* \
    && install -d -m 0700 -o node -g node /data/jobs
COPY tsconfig.json ./
COPY src/features/word ./src/features/word
COPY src/features/job-runtime ./src/features/job-runtime
USER node
CMD ["npm", "run", "worker:word"]

FROM dependencies AS media-worker
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/* \
    && install -d -m 0700 -o node -g node /data/media
COPY tsconfig.json ./
COPY src/features/media ./src/features/media
COPY src/features/job-runtime ./src/features/job-runtime
USER node
CMD ["node", "--import", "tsx", "src/features/media/worker.ts"]

FROM dependencies AS pdf-worker
RUN apt-get update && apt-get install -y --no-install-recommends qpdf && rm -rf /var/lib/apt/lists/* \
    && install -d -m 0700 -o node -g node /data/pdf /data/pdf-key
COPY tsconfig.json ./
COPY src/features/pdf-server ./src/features/pdf-server
COPY src/features/job-runtime ./src/features/job-runtime
USER node
CMD ["node", "--import", "tsx", "src/features/pdf-server/worker.ts"]

FROM pdf-worker AS pdf-worker-strong
USER root
RUN apt-get update && apt-get install -y --no-install-recommends python3-pikepdf python3-pil && rm -rf /var/lib/apt/lists/*
USER node

FROM dependencies AS api
RUN chown node:node /app
RUN install -d -m 0700 -o node -g node /data/jobs /data/media /data/pdf /data/pdf-key
COPY --chown=node:node . .
USER node
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build
CMD ["npm", "start", "--", "--hostname", "0.0.0.0"]
