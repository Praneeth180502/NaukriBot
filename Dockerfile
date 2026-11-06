# ── Stage 1: builder ──────────────────────────────────────────────────────────
FROM python:3.11-slim AS builder

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

WORKDIR /app

# System dependencies for Playwright, PyMuPDF, and native build tools
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    wget \
    git \
    libglib2.0-0 \
    libnss3 \
    libnspr4 \
    libatk1.0-0 \
    libatk-bridge2.0-0 \
    libcups2 \
    libdrm2 \
    libdbus-1-3 \
    libxcb1 \
    libxkbcommon0 \
    libx11-6 \
    libxcomposite1 \
    libxdamage1 \
    libxext6 \
    libxfixes3 \
    libxrandr2 \
    libgbm1 \
    libpango-1.0-0 \
    libcairo2 \
    libasound2 \
    && rm -rf /var/lib/apt/lists/*

# ── CPU-only torch first ─────────────────────────────────────────────────────
# sentence-transformers depends on torch; PyPI's default wheel drags in the
# full NVIDIA CUDA stack (~2.5 GB) which is useless in this CPU image.
# Pre-installing the CPU build from the PyTorch index means the later
# requirements install reuses it instead of downloading GPU wheels.
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Install Playwright Chromium binaries to shared path /ms-playwright
RUN mkdir -p /ms-playwright && \
    playwright install chromium --with-deps

# ── Optional: Lightpanda fast-fetch binary (Linux x86_64) ─────────────────────
# 9× faster and 16× less RAM than Chromium for stateless read-only page fetches.
# Used as a fast path in get_job_detail() — Playwright is always the fallback.
# Set build arg INSTALL_LIGHTPANDA=true to enable (default: false).
# If the download fails (network issue), the build continues without it.
ARG INSTALL_LIGHTPANDA=false
RUN if [ "$INSTALL_LIGHTPANDA" = "true" ]; then \
        echo "Installing Lightpanda..." && \
        curl -fL \
            -o /usr/local/bin/lightpanda \
            "https://github.com/lightpanda-io/browser/releases/download/nightly/lightpanda-x86_64-linux" \
        && chmod +x /usr/local/bin/lightpanda \
        && echo "Lightpanda installed: $(/usr/local/bin/lightpanda version 2>/dev/null || echo 'ok')" \
        || echo "Warning: Lightpanda download failed — continuing without it (Playwright fallback active)"; \
    else \
        echo "INSTALL_LIGHTPANDA not set — skipping Lightpanda (use build arg to enable)"; \
    fi

# ── Stage 2: runtime ──────────────────────────────────────────────────────────
FROM python:3.11-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

WORKDIR /app

# Install runtime system libraries (curl for healthchecks, rendering fonts, and browser dependencies)
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    libgl1 \
    libglib2.0-0 \
    libnss3 \
    libnspr4 \
    libatk1.0-0 \
    libatk-bridge2.0-0 \
    libcups2 \
    libdrm2 \
    libdbus-1-3 \
    libxcb1 \
    libxkbcommon0 \
    libx11-6 \
    libxcomposite1 \
    libxdamage1 \
    libxext6 \
    libxfixes3 \
    libxrandr2 \
    libgbm1 \
    libpango-1.0-0 \
    libcairo2 \
    libasound2 \
    fonts-liberation \
    && rm -rf /var/lib/apt/lists/*

# Copy installed Python packages & binaries from builder stage
COPY --from=builder /usr/local/lib/python3.11/site-packages /usr/local/lib/python3.11/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin
COPY --from=builder /ms-playwright /ms-playwright

# Copy project source code
COPY . .

# Create required directories
RUN mkdir -p data/cache data/models data/logs data/exports

# Create non-root user for security and set permissions
RUN useradd -m -u 1000 hunter && \
    chown -R hunter:hunter /app /ms-playwright

USER hunter

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

CMD ["python", "main.py"]
