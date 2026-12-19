# Gnango's Keycloak for production hosts without bind mounts (Render): the login theme and the clean realm are
# baked into the image. Build context: the repository root (gnango/).
#
#   podman build -f deploy/render/keycloak/Dockerfile -t gnango-keycloak .
#
# Settings (environment): KC_DB_URL (jdbc:postgresql://host:5432/keycloak), KC_DB_USERNAME, KC_DB_PASSWORD,
# KC_HOSTNAME (https://auth.example.com), KC_BOOTSTRAP_ADMIN_USERNAME / _PASSWORD (first start only),
# WEB_ORIGIN (https://app.example.com, the only origin allowed to sign in), optional SMTP_* and GOOGLE_CLIENT_*.
# See deploy/render/keycloak/README.md.
ARG KEYCLOAK_IMAGE=quay.io/keycloak/keycloak:26.8.2

FROM ${KEYCLOAK_IMAGE} AS builder
ENV KC_DB=postgres KC_HEALTH_ENABLED=true KC_METRICS_ENABLED=false
COPY keycloak/themes/gnango /opt/keycloak/themes/gnango
RUN /opt/keycloak/bin/kc.sh build

FROM ${KEYCLOAK_IMAGE}
COPY --from=builder /opt/keycloak/ /opt/keycloak/
COPY deploy/render/keycloak/realm-gnango.json /opt/keycloak/data/import/realm-gnango.json
# behind the host's TLS proxy: plain HTTP inside, the public address from KC_HOSTNAME
ENV KC_DB=postgres KC_HTTP_ENABLED=true KC_PROXY_HEADERS=xforwarded KC_HOSTNAME_BACKCHANNEL_DYNAMIC=true \
    KC_HEALTH_ENABLED=true KC_HTTP_PORT=8080
EXPOSE 8080
ENTRYPOINT ["/opt/keycloak/bin/kc.sh"]
CMD ["start", "--optimized", "--import-realm"]
