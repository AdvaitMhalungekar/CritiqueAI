# ── CritiqueAI — Hugging Face Spaces Dockerfile ──────────────
# Uses Docker SDK for full control over system dependencies
# (Go, Node.js, linters, Semgrep, Ruff, etc.)

FROM python:3.11-slim

# ── System dependencies ──────────────────────────────────────
RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    curl \
    wget \
    build-essential \
    golang \
    nodejs \
    npm \
    && rm -rf /var/lib/apt/lists/*

# ── Install Ruff & Semgrep via pip (global) ──────────────────
RUN pip install --no-cache-dir ruff semgrep

# ── Create non-root user (HF Spaces requirement) ────────────
RUN useradd -m -u 1000 user
ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH

WORKDIR /home/user/app

# ── Install Python dependencies ──────────────────────────────
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# ── Copy application code ───────────────────────────────────
COPY --chown=user:user . .

# ── Switch to non-root user ─────────────────────────────────
USER user

# ── Expose port 7860 (HF Spaces default) ────────────────────
EXPOSE 7860

# ── Launch Streamlit ─────────────────────────────────────────
CMD ["streamlit", "run", "app_streamlit.py", \
     "--server.port=7860", \
     "--server.address=0.0.0.0", \
     "--server.headless=true", \
     "--browser.gatherUsageStats=false"]
