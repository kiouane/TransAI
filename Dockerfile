# CPU image. Models and data are volumes, so the image stays small and nothing secret is baked in.
#   docker build -t dte .
#   docker run --rm -v $PWD/models:/app/models -v $PWD/data:/app/data dte --validate
#   docker run -d --name dte -v $PWD/models:/app/models -v $PWD/data:/app/data dte --channel "https://www.youtube.com/@X"
FROM python:3.12-slim

ARG LLAMA_BUILD=b13628
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg curl ca-certificates unzip libgomp1 \
 && rm -rf /var/lib/apt/lists/* \
 && mkdir -p /opt/llama \
 && curl -fsSL "https://github.com/ggml-org/llama.cpp/releases/download/${LLAMA_BUILD}/llama-${LLAMA_BUILD}-bin-ubuntu-x64.tar.gz" \
    | tar xz -C /opt/llama --strip-components=1 \
 && curl -fsSL https://deno.land/install.sh | DENO_INSTALL=/usr/local sh -s -- -y --no-modify-path

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

RUN useradd --create-home dte && mkdir -p data models && chown -R dte /app
USER dte
ENV DTE_LLAMA_SERVER=/opt/llama/llama-server \
    DTE_JS_RUNTIMES=deno \
    PYTHONUNBUFFERED=1
VOLUME ["/app/data", "/app/models"]
HEALTHCHECK --interval=5m CMD python -c "import sqlite3; sqlite3.connect('data/darija.sqlite').execute('select 1')" || exit 1
ENTRYPOINT ["python", "main.py"]
CMD ["--resume"]
