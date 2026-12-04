# syntax=docker/dockerfile:1

# Static site only. nginx listens on 8080 as uid 101.

FROM node:22.23.5-alpine AS build

WORKDIR /src/ai

COPY package.json package-lock.json ./
RUN npm ci

COPY . .
RUN npm run build && rm -f _site/CNAME _site/assets/*.map

FROM nginxinc/nginx-unprivileged:1.31-alpine-slim

USER root
RUN mkdir -p /etc/nginx/snippets && chown 101:101 /etc/nginx/snippets
USER 101

COPY docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY docker/security-headers.conf /etc/nginx/snippets/security-headers.conf
COPY --from=build /src/ai/docker/csp.conf /etc/nginx/snippets/csp.conf
COPY --from=build /src/ai/_site /usr/share/nginx/html

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD wget -q -O /dev/null http://127.0.0.1:8080/health || exit 1
