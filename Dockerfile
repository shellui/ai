# syntax=docker/dockerfile:1

# Static site only. nginx listens on 8080 as uid 101.

FROM --platform=$BUILDPLATFORM node:22.23.5-alpine@sha256:1314fb30ec37592d5845e5a160d522c0e680972aa534549940b8d73bde88481a AS build

WORKDIR /src/ai

COPY package.json package-lock.json ./
RUN npm ci

COPY . .
RUN npm run build && rm -f _site/assets/*.map

FROM nginxinc/nginx-unprivileged:1.31-alpine-slim@sha256:a8cb0f33d51fa107c96fd2bd3a71aaf564ec131e9d2bdf8700944f0ed8b170d7

USER root
# The packaged access_log records the full client address, query string, and Referer,
# and the image links that file to stdout. Replace it before conf.d is included.
RUN if ! grep -q 'access_log[[:space:]]\+/var/log/nginx/access.log[[:space:]]\+main;' /etc/nginx/nginx.conf; then \
      echo "unexpected access_log in /etc/nginx/nginx.conf" >&2; \
      grep -n access_log /etc/nginx/nginx.conf >&2 || true; \
      exit 1; \
    fi \
    && sed -i 's|access_log[[:space:]]\+/var/log/nginx/access.log[[:space:]]\+main;|access_log off;|' /etc/nginx/nginx.conf \
    && if grep -q '/var/log/nginx/access.log' /etc/nginx/nginx.conf; then \
      echo "default access log still present" >&2; \
      exit 1; \
    fi \
    && if ! grep -qE 'error_log[[:space:]]+/var/log/nginx/error\.log' /etc/nginx/nginx.conf; then \
      echo "unexpected error_log in /etc/nginx/nginx.conf" >&2; \
      grep -n error_log /etc/nginx/nginx.conf >&2 || true; \
      exit 1; \
    fi \
    && sed -i -E 's|^[[:space:]]*error_log[[:space:]]+/var/log/nginx/error\.log[^;]*;|include /tmp/shellui-error-log.conf;|' /etc/nginx/nginx.conf \
    && if ! grep -q 'include /tmp/shellui-error-log.conf;' /etc/nginx/nginx.conf; then \
      echo "error_log was not replaced" >&2; \
      exit 1; \
    fi \
    && if grep -q '/var/log/nginx/error.log' /etc/nginx/nginx.conf; then \
      echo "default error log still present" >&2; \
      exit 1; \
    fi
RUN mkdir -p /etc/nginx/snippets \
    && chown 101:101 /etc/nginx/snippets \
    && printf '%s\n' '# Replaced at start by 45-shellui-access-log.sh' > /tmp/shellui-access-log.conf \
    && printf '%s\n' 'error_log stderr crit;' > /tmp/shellui-error-log.conf \
    && chown 101:101 /tmp/shellui-access-log.conf /tmp/shellui-error-log.conf
COPY docker/45-shellui-access-log.sh /docker-entrypoint.d/45-shellui-access-log.sh
RUN chmod 755 /docker-entrypoint.d/45-shellui-access-log.sh
USER 101

COPY docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY docker/security-headers.conf /etc/nginx/snippets/security-headers.conf
COPY --from=build /src/ai/docker/csp.conf /etc/nginx/snippets/csp.conf
COPY --from=build /src/ai/_site /usr/share/nginx/html

ENV SHELLUI_ACCESS_LOG_SYSLOG_TAG=ai_site

# nginx -t writes its check to stderr. Keep that out of the build log unless it fails.
RUN nginx -t > /tmp/nginx-t.out 2> /tmp/nginx-t.err || { cat /tmp/nginx-t.err >&2; exit 1; } \
    && rm -f /tmp/nginx-t.out /tmp/nginx-t.err

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD wget -q -O /dev/null http://127.0.0.1:8080/health || exit 1
