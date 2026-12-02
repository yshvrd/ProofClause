FROM node:20-alpine AS builder

WORKDIR /app/frontend

# Copy package files first for better caching
COPY package*.json ./

# Install dependencies
RUN npm ci --frozen-lockfile

# Copy source code
COPY . .

# Build the application
RUN npm run build

FROM node:20-alpine AS builder

WORKDIR /app/frontend

# Copy package files first for better caching
COPY package*.json ./

# Install dependencies
RUN npm ci --frozen-lockfile

# Copy source code
COPY . .

# Build the application
RUN npm run build

# Production stage
FROM node:20-alpine

WORKDIR /app/frontend

# Install serve for production
RUN npm install -g serve

# Copy built assets from builder stage
COPY --from=builder /app/frontend/dist ./dist

# Expose port
EXPOSE 5173

# Serve the built application (serve uses -l for port, not --port)
CMD ["serve", "-l", "5173", "dist"]