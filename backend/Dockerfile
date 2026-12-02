FROM python:3.11-slim

WORKDIR /app

# Install system dependencies for z3-solver, PDF extraction, and healthcheck
RUN apt-get update && apt-get install -y --no-install-recommends \
    g++ \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements first for better layer caching
COPY backend/requirements.txt ./backend/requirements.txt

# Install Python dependencies
RUN pip install --no-cache-dir -r backend/requirements.txt

# Install pypdf (required for PDF extraction endpoint)
RUN pip install --no-cache-dir pypdf

# Copy the entire backend package, preserving the package structure
COPY backend/ ./backend/

EXPOSE 8000

# backend/ is a package (has __init__.py), so relative imports resolve correctly
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
