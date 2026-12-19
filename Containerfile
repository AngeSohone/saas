# One image per service: podman build -f Containerfile --build-arg SERVICE=catalog -t gnango-catalog .
# Same image runs `api` (default), `worker` or `migrate`.
ARG PYTHON_IMAGE=docker.io/library/python:3.13-slim-bookworm

FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim AS build
ARG SERVICE
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY libs libs
COPY services services
RUN --mount=type=cache,target=/root/.cache/uv \
    test -n "$SERVICE" && \
    uv sync --frozen --no-dev --no-editable --package "gnango-${SERVICE}"

FROM ${PYTHON_IMAGE}
ARG SERVICE
LABEL org.opencontainers.image.title="gnango-${SERVICE}" \
      org.opencontainers.image.source="https://gitlab.example.com/gnango/gnango"
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 SERVICE=${SERVICE}
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app \
 && mkdir -p /data/media && chown 10001 /data/media  # catalog's dev photo store (a volume)
# the catalog re-encodes product videos to H.264 720p (catalog/application/video.py)
RUN if [ "$SERVICE" = "catalog" ]; then \
      apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*; \
    fi
COPY --from=build /app/.venv /app/.venv
USER 10001
EXPOSE 8000
# No HEALTHCHECK: the same image runs workers and migrations; Kubernetes probes / compose check the API.
# `api`, `worker`, `migrate` run this service's program; a command that already starts with `gnango-` (what some
# hosts such as Render replace the entrypoint with: `gnango-account worker`) runs as it is.
ENTRYPOINT ["sh", "-c", "case \"$1\" in gnango-*) exec \"$@\";; *) exec gnango-${SERVICE} \"$@\";; esac", "--"]
CMD ["api"]
