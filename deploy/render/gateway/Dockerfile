# Gnango API gateway: Caddy with the Caddyfile next to this file. Build context: the repository root (gnango/).
FROM docker.io/library/caddy:2-alpine
COPY deploy/render/gateway/Caddyfile /etc/caddy/Caddyfile
RUN caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
