# plakkoLEDx Backend Dockerfile
# Multi-stage build for smaller final image

# Build stage
FROM python:3.11-slim as builder

WORKDIR /app

# Install build dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements and install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir --user -r requirements.txt

# Production stage
FROM python:3.11-slim

WORKDIR /app

# Create non-root user for security
RUN groupadd -r plakkoledx && useradd -r -g plakkoledx plakkoledx

# Copy Python packages from builder
COPY --from=builder /root/.local /home/plakkoledx/.local

# Make sure scripts in .local are usable
ENV PATH=/home/plakkoledx/.local/bin:$PATH

# Create data directory
RUN mkdir -p /app/data /app/logs /app/static/css /app/static/js && \
    chown plakkoledx:plakkoledx /app/data /app/logs /app/static

# Copy application code (flat layout: the app runs from /app with
# modules directly in the working directory, matching uvicorn main:app)
COPY backend/ /app/

# Set environment variables
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DATABASE_URL=sqlite+aiosqlite:////app/data/plakkoledx.db \
    HOST=0.0.0.0 \
    PORT=8000 \
    DEBUG=False \
    DISCOVERY_SCAN_INTERVAL=60 \
    DISCOVERY_TIMEOUT=5 \
    WLED_TIMEOUT=10 \
    WLED_MAX_RETRIES=3

# Switch to non-root user
USER plakkoledx

# Expose port
EXPOSE 8000

# Health check (urllib is stdlib; httpx is not in requirements.txt)
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=5)" || exit 1

# Run the application
CMD ["python", "main.py"]
