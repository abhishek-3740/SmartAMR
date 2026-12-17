# Build stage
FROM node:22-alpine AS builder

WORKDIR /app

# Vite embeds VITE_* variables at build time. Pass the browser-facing API URL
# as a build arg (docker compose does this); do not use the Docker service
# hostname here because the request is made by the user's browser.
ARG VITE_API_URL=http://localhost:8000
ARG VITE_API_TIMEOUT=30000
ENV VITE_API_URL=$VITE_API_URL \
    VITE_API_TIMEOUT=$VITE_API_TIMEOUT

# Copy package files
COPY package*.json ./

# Install dependencies
RUN npm ci --legacy-peer-deps

# Copy source code
COPY . .

# Build application
RUN npm run build:prod

# Production stage
FROM node:22-alpine

WORKDIR /app

# Install serve to run the application
RUN npm install -g serve@latest

# Copy built application from builder
COPY --from=builder /app/dist ./dist

# Copy package.json for reference
COPY package.json .

# Expose port
EXPOSE 5173

# Environment
ENV NODE_ENV=production

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD node -e "require('http').get('http://localhost:5173', (r) => {if (r.statusCode !== 200) throw new Error(r.statusCode)})" || exit 1

# Start application
CMD ["serve", "-s", "dist", "-l", "5173"]
