FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    g++ \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

# Preserve package structure so relative imports inside backend/ resolve
COPY backend/ ./backend/
COPY mcp_server/ ./mcp_server/

EXPOSE 8001

# SSE transport keeps the process alive as an HTTP service
CMD ["python", "-m", "mcp_server.server", "--transport", "sse", "--host", "0.0.0.0", "--port", "8001"]
