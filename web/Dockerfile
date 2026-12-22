# Stage 1: Build static SPA bundle
FROM node:22-alpine AS builder
WORKDIR /app

COPY package.json package-lock.json* ./
RUN if [ -f package-lock.json ]; then npm ci; else npm install; fi

COPY . .
RUN npm run build

# Stage 2: Serve over HTTP (:80 for reverse proxy) and HTTPS (:443 for direct LAN Web Bluetooth)
FROM nginx:1.27-alpine

RUN apk add --no-cache openssl \
  && rm -f /etc/nginx/conf.d/default.conf

COPY nginx.conf /etc/nginx/conf.d/smartfan.conf
COPY docker-entrypoint.d/20-selfsigned-cert.sh /docker-entrypoint.d/20-selfsigned-cert.sh
RUN chmod +x /docker-entrypoint.d/20-selfsigned-cert.sh

COPY --from=builder /app/dist /usr/share/nginx/html

EXPOSE 80 443

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD wget -qO- http://127.0.0.1:80/healthz >/dev/null 2>&1 || exit 1
