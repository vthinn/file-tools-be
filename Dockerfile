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
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg python3-venv ca-certificates && python3 -m venv /opt/yt && /opt/yt/bin/pip install --no-cache-dir 'yt-dlp[default,curl-cffi]==2026.12.6' && rm -rf /var/lib/apt/lists/* \
    && install -d -m 0700 -o node -g node /data/media
RUN install -d -m 0700 -o node -g node /run/video-download \
    && install -m 0600 -o node -g node /dev/null /run/video-download/.volume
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

FROM dependencies AS ocr-worker
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core ocrmypdf tesseract-ocr-vie tesseract-ocr-eng tesseract-ocr-osd poppler-utils python3-pil python3-venv && rm -rf /var/lib/apt/lists/* && install -d -m 0700 -o node -g node /data/ocr
COPY src/features/pdf_analysis/requirements.txt /tmp/pdf-analysis-requirements.txt
RUN python3 -m venv --system-site-packages /opt/pdf-analysis && /opt/pdf-analysis/bin/pip install --no-cache-dir -r /tmp/pdf-analysis-requirements.txt
COPY tsconfig.json ./
COPY src/features/pdf_resource_budget.py ./src/features/pdf_resource_budget.py
COPY src/features/ocr ./src/features/ocr
COPY src/features/pdf_analysis ./src/features/pdf_analysis
COPY src/features/job-runtime ./src/features/job-runtime
ENV PYTHONPATH=/app/src/features
USER node
CMD ["node", "--import", "tsx", "src/features/ocr/worker.ts"]
FROM dependencies AS pptx-worker
RUN apt-get update && apt-get install -y --no-install-recommends python3-venv fonts-dejavu-core fonts-liberation && rm -rf /var/lib/apt/lists/*     && install -d -m 0700 -o node -g node /data/pptx
COPY src/features/pdf-pptx/requirements.txt /tmp/pptx-requirements.txt
RUN python3 -m venv /opt/pptx && /opt/pptx/bin/pip install --no-cache-dir -r /tmp/pptx-requirements.txt
COPY tsconfig.json ./
COPY src/features/pdf_resource_budget.py ./src/features/pdf_resource_budget.py
COPY src/features/pdf-pptx ./src/features/pdf-pptx
COPY src/features/job-runtime ./src/features/job-runtime
ENV PYTHONPATH=/app/src/features
USER node
CMD ["node", "--import", "tsx", "src/features/pdf-pptx/worker.ts"]

FROM pptx-worker AS docx-worker
USER root
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-vie tesseract-ocr-eng tesseract-ocr-osd && rm -rf /var/lib/apt/lists/* \
    && install -d -m 0700 -o node -g node /data/docx
COPY src/features/pdf-docx/requirements.txt /tmp/docx-requirements.txt
COPY src/features/pdf_analysis/requirements.txt /tmp/pdf-analysis-requirements.txt
RUN python3 -m venv /opt/docx && /opt/docx/bin/pip install --no-cache-dir -r /tmp/docx-requirements.txt -r /tmp/pdf-analysis-requirements.txt
COPY src/features/pdf-docx ./src/features/pdf-docx
COPY src/features/pdf_analysis ./src/features/pdf_analysis
ENV PYTHONPATH=/app/src/features
USER node
CMD ["node", "--import", "tsx", "src/features/pdf-docx/worker.ts"]

FROM dependencies AS xlsx-worker
RUN apt-get update && apt-get install -y --no-install-recommends python3-venv && rm -rf /var/lib/apt/lists/* \
    && install -d -m 0700 -o node -g node /data/xlsx
COPY src/features/pdf-xlsx/requirements.txt /tmp/xlsx-requirements.txt
COPY src/features/pdf_analysis/requirements.txt /tmp/pdf-analysis-requirements.txt
RUN python3 -m venv /opt/xlsx && /opt/xlsx/bin/pip install --no-cache-dir -r /tmp/xlsx-requirements.txt -r /tmp/pdf-analysis-requirements.txt
COPY tsconfig.json ./
COPY src/features/pdf_resource_budget.py ./src/features/pdf_resource_budget.py
COPY src/features/pdf-xlsx ./src/features/pdf-xlsx
COPY src/features/pdf_analysis ./src/features/pdf_analysis
COPY src/features/job-runtime ./src/features/job-runtime
ENV PYTHONPATH=/app/src/features
USER node
CMD ["node", "--import", "tsx", "src/features/pdf-xlsx/worker.ts"]

FROM xlsx-worker AS scan-xlsx-worker
USER root
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-vie tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/* && install -d -m 0700 -o node -g node /data/scan-xlsx
RUN /opt/xlsx/bin/pip install --no-cache-dir pypdfium2==5.15.2 opencv-python-headless==4.12.0.88 numpy==2.2.6
USER node
ENV XLSX_WORKER_MODE=scan

FROM pptx-worker AS editable-pptx-worker
USER root
COPY src/features/pdf-xlsx/structure.py ./src/features/pdf-xlsx/structure.py
COPY src/features/pdf_analysis/requirements.txt /tmp/pdf-analysis-requirements.txt
RUN /opt/pptx/bin/pip install --no-cache-dir -r /tmp/pdf-analysis-requirements.txt \
    && install -d -m 0700 -o node -g node /data/editable-pptx
COPY src/features/pdf_analysis ./src/features/pdf_analysis
ENV PYTHONPATH=/app/src/features
USER node
ENV PPTX_WORKER_MODE=editable

FROM dependencies AS api
RUN chown node:node /app
RUN install -d -m 0700 -o node -g node /data/jobs /data/media /data/pdf /data/pdf-key /data/ocr /data/pptx /data/docx /data/xlsx /data/scan-xlsx /data/editable-pptx
COPY --chown=node:node . .
USER node
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build
CMD ["npm", "start", "--", "--hostname", "0.0.0.0"]

FROM dependencies AS subtitle-worker
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg python3-venv fonts-noto-core fonts-noto-cjk tesseract-ocr tesseract-ocr-eng tesseract-ocr-vie tesseract-ocr-jpn \
    && rm -rf /var/lib/apt/lists/* \
    && install -d -m 0700 -o node -g node /data/media
COPY src/features/media/subtitles/python/requirements.txt /tmp/subtitle-requirements.txt
RUN python3 -m venv /opt/subtitles && /opt/subtitles/bin/pip install --no-cache-dir -r /tmp/subtitle-requirements.txt
COPY tsconfig.json ./
COPY src ./src
USER node
CMD ["node", "--import", "tsx", "src/features/media/subtitles/worker.ts"]
