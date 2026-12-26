FROM ghcr.io/astral-sh/uv:0.11.23@sha256:d0a0a753ab981624b49c97abc98821c1c09f4ca69d1ef5cee69c501be3d88479 AS uv

FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2 AS base
COPY --from=uv /uv /usr/local/bin/uv
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 libglib2.0-0 util-linux \
    && rm -rf /var/lib/apt/lists/*
ENV UV_PYTHON_DOWNLOADS=never UV_NO_CACHE=1 UV_LINK_MODE=copy

# Builds the part model from checked weights. PyTorch stays behind in this stage.
FROM base AS part-model
WORKDIR /build
COPY scripts/export_part_model.py scripts/export_part_model.py.lock scripts/part_prompts.npz scripts/
COPY src/partsdesk/vision/prompts.py src/partsdesk/vision/
RUN uv run --locked --script scripts/export_part_model.py /build/part-model.onnx

# React writes the pages, and Node.js builds them. Node.js itself stays behind in this stage.
FROM node:22.23.2-bookworm-slim@sha256:48e4b67d85f87bd551df43704e24d252f56cc5f8e9718841aace50f19948f0f9 AS pages
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --ignore-scripts
COPY frontend ./
RUN npm run build

FROM base AS foreground
WORKDIR /weights
ADD --checksum=sha256:309c8469258dda742793dce0ebea8e6dd393174f89934733ecc8b14c76f4ddd8 https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2netp.onnx u2.onnx
ADD --checksum=sha256:583fd1110a514667812fee7d684952aaf82a99b959760c8d7dca7e0ab9839299 https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/6b7c523703ae26e39be4b03774966f8571c7f523/onnx/vision_model_quantized.onnx vision.onnx
COPY scripts/expose_tokens.py /build/expose_tokens.py
RUN uv run --no-project --with onnx==1.24.0 python /build/expose_tokens.py vision.onnx
RUN chmod 644 *.onnx

FROM base
LABEL org.opencontainers.image.source=https://github.com/kacytran1122/parts-desk \
      org.opencontainers.image.licenses=AGPL-3.0-only
RUN useradd --uid 1000 --create-home partsdesk
WORKDIR /app
COPY pyproject.toml uv.lock LICENSE ./
COPY src ./src
# Compiled now, because the app's own user cannot write here. It makes a cold start faster.
RUN UV_COMPILE_BYTECODE=1 uv sync --locked --no-dev
COPY --from=part-model /build/part-model.onnx ./part-model.onnx
COPY --from=foreground /weights ./foreground
COPY --from=pages /frontend/dist ./frontend/dist
COPY deploy/start.sh /usr/local/bin/partsdesk-start
RUN chmod 755 /usr/local/bin/partsdesk-start
ENV PYTHONUNBUFFERED=1 PARTS_DESK_DATA_DIR=/var/data PARTS_DESK_PART_MODEL=/app/part-model.onnx PORT=8000
EXPOSE 8000
CMD ["/usr/local/bin/partsdesk-start"]
