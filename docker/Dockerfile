# Development / CI image. Mirrors the Raspberry Pi: Debian 13 (Trixie), Debian's python3 (3.13) and pipx.
# Only used for development and CI; the Raspberry Pi runs the plugin natively inside photobooth-app's pipx venv.
FROM debian:trixie-slim

ENV DEBIAN_FRONTEND=noninteractive \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    RUFF_NO_CACHE=true

# libatomic1: needed on arm64 by photobooth-app's dependency pynng (present on Raspberry Pi OS)
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 python3-venv pipx git ca-certificates openssh-client sqlite3 libatomic1 \
 && rm -rf /var/lib/apt/lists/*

# Tools and photobooth-app 9.2.2 (for integration tests) in a venv; Debian's system Python stays untouched (PEP 668).
RUN python3 -m venv /opt/venv
ENV VIRTUAL_ENV=/opt/venv \
    PATH=/opt/venv/bin:$PATH
COPY requirements/dev.txt /tmp/requirements-dev.txt
RUN pip install --no-cache-dir -r /tmp/requirements-dev.txt

COPY docker/entrypoint.sh /usr/local/bin/dev-entrypoint
RUN chmod 755 /usr/local/bin/dev-entrypoint

WORKDIR /workspace
ENTRYPOINT ["dev-entrypoint"]
CMD ["bash"]
