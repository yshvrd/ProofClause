# ProofClause Docker Setup

This document describes how to run ProofClause using Docker and Docker Compose.

## Prerequisites

- Docker (v20+ recommended)
- Docker Compose (v2+)

## Quick Start

### Using Docker Compose (Recommended)

```bash
# Build and start all services
docker compose up --build

# Stop all services
docker compose down

# View logs
docker compose logs -f

# Rebuild after code changes
docker compose up --build
```

### Individual Services

#### Backend (FastAPI)

```bash
cd backend
docker build -t proofclause-backend .
docker run -p 8000:8000 --env CORS_ORIGINS=http://localhost:5173 proofclause-backend
```

#### Frontend (React + Vite)

```bash
cd frontend
docker build -t proofclause-frontend .
docker run -p 5173:5173 proofclause-frontend
```

#### MCP Server

```bash
# MCP server runs via MCP protocol, not HTTP
docker build -f mcp_server/Dockerfile -t proofclause-mcp .
docker run proofclause-mcp
```

## Configuration

### Environment Variables

- `CORS_ORIGINS`: Comma-separated list of allowed CORS origins (default: `http://localhost:5173`)

### Ports

| Service   | Port  |
|-----------|-------|
| Backend   | 8000  |
| Frontend  | 5173  |
| MCP       | N/A   |

## Development

For development with hot-reloading:

```bash
# Backend (with volume mount for code changes)
docker compose up --build -v ./backend:/app/backend

# Frontend (with volume mount for code changes)
docker compose up --build -v ./frontend:/app/frontend
```

## Troubleshooting

### Port Already in Use

If ports 8000 or 5173 are already in use, edit `docker-compose.yml` and change the host ports.

### Build Failures

```bash
# Clear Docker build cache
docker system prune -a

# Rebuild all services
docker compose up --build
```

### MCP Server Connection Issues

The MCP server uses stdio communication. Ensure your MCP client is configured correctly.

## Production Deployment

For production, consider:

1. Using a reverse proxy (Nginx/Traefik) for the frontend
2. Configuring proper CORS settings
3. Setting up SSL/TLS certificates
4. Using a proper container orchestration platform (Kubernetes, ECS, etc.)
5. Implementing proper logging and monitoring