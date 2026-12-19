# syntax=docker/dockerfile:1
# Based on the core monorepo's devcontainer, minus Rust/Helm/OpenTofu, plus HA runtime libs.
FROM mcr.microsoft.com/devcontainers/base:2-trixie

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

ARG USERNAME=vscode
# Bump deliberately; see https://github.com/openai/codex/releases
ARG CODEX_VERSION=0.162.1

COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /uvx /usr/local/bin/

# ripgrep/bubblewrap/tmux: agents. ffmpeg/libturbojpeg0/libpcap-dev: HA's default_config (stream, camera, dhcp), as in integration_blueprint.
RUN apt-get update \
    && export DEBIAN_FRONTEND=noninteractive \
    && apt-get install -y --no-install-recommends ripgrep bubblewrap tmux ffmpeg libturbojpeg0 libpcap-dev \
    && rm -rf /var/lib/apt/lists/*

RUN arch="$(uname -m)" \
    && curl -fsSL "https://github.com/openai/codex/releases/download/rust-v${CODEX_VERSION}/codex-${arch}-unknown-linux-musl.tar.gz" \
       | tar -xz -C /usr/local/bin \
    && mv "/usr/local/bin/codex-${arch}-unknown-linux-musl" /usr/local/bin/codex \
    && codex --version

ENV UV_LINK_MODE=copy \
    UV_PYTHON_INSTALL_DIR=/home/${USERNAME}/.local/share/uv/python \
    CLAUDE_CONFIG_DIR=/home/${USERNAME}/.claude \
    CODEX_HOME=/home/${USERNAME}/.codex \
    PATH=/home/${USERNAME}/.local/bin:${PATH}

RUN mkdir -p \
        /home/${USERNAME}/.cache/uv \
        /home/${USERNAME}/.local/share/uv/python \
        /home/${USERNAME}/.config/gh \
        /home/${USERNAME}/.claude \
        /home/${USERNAME}/.codex \
        /home/${USERNAME}/.agents \
    && chown -R ${USERNAME}:${USERNAME} /home/${USERNAME}

USER ${USERNAME}
RUN curl -fsSL https://claude.ai/install.sh | bash
USER root
