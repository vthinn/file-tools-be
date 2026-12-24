# Build the unchanged docx-worker target from the repository first.
ARG WORKER_IMAGE=mediakit-g0-base
FROM ${WORKER_IMAGE}
USER root
RUN apt-get update && apt-get install -y --no-install-recommends time python3-pikepdf ocrmypdf poppler-utils && rm -rf /var/lib/apt/lists/*
RUN python3 -m venv --system-site-packages /opt/bench
COPY tests/pdf_quality_benchmark/requirements.txt /tmp/g0-requirements.txt
RUN /opt/bench/bin/pip install --no-cache-dir -r /tmp/g0-requirements.txt
ENV PATH="/opt/bench/bin:$PATH" OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1
WORKDIR /app
USER node
ENTRYPOINT ["python3", "tests/pdf_quality_benchmark/run.py"]
