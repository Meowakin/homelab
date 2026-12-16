FROM python:3.13-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends openssh-client git unzip curl gnupg \
 && rm -rf /var/lib/apt/lists/*

# OpenTofu (tofu), for the Honeycomb-as-code stack (opentofu/honeycomb, run by
# ansible/honeycomb.yml). Pinned with the checksums from OpenTofu's
# tofu_<version>_SHA256SUMS on its GitHub release. Bump together with
# required_version in opentofu/honeycomb/versions.tf.
ARG TOFU_VERSION=1.13.11
ARG TOFU_SHA256_AMD64=3bbd03884e96daa05e11c94ae3d785ba4506d945993c636868eb9b847e3298ba
ARG TOFU_SHA256_ARM64=9ac9aba534832edfa9d667a818841374ec04c3355dd22d746fc3ca66a50f4c6a
# TARGETARCH is filled in by Docker with the CPU type being built for (amd64
# on a normal PC, arm64 on Apple Silicon); amd64 is the fallback.
ARG TARGETARCH=amd64
# Download the release zip, check it against the pinned checksum (the build
# fails if it doesn't match, so a tampered download is never installed), then
# unpack just the tofu binary onto the PATH.
ADD https://github.com/opentofu/opentofu/releases/download/v${TOFU_VERSION}/tofu_${TOFU_VERSION}_linux_${TARGETARCH}.zip /tmp/tofu.zip
RUN case "${TARGETARCH}" in \
      amd64) sum="${TOFU_SHA256_AMD64}" ;; \
      arm64) sum="${TOFU_SHA256_ARM64}" ;; \
      *) echo "unsupported arch ${TARGETARCH}" >&2; exit 1 ;; \
    esac \
 && echo "${sum}  /tmp/tofu.zip" | sha256sum -c - \
 && unzip -q /tmp/tofu.zip tofu -d /usr/local/bin \
 && rm /tmp/tofu.zip \
 && tofu version

# 1Password CLI (op), which the onepassword lookups in group_vars/all/vars.yml
# run to read secrets. Installed from 1Password's own APT repository, as their
# docs describe: apt checks every package against 1Password's signing key, and
# the build stops unless the downloaded key has the fingerprint below
# (published on https://support.1password.com/install-linux/), so a swapped
# key can't sneak in. apt installs the newest op each time the image is
# rebuilt.
ARG OP_KEY_FINGERPRINT=3FEF9748469ADBE15DA7CA80AC2D62742012EA22
RUN curl -fsSL https://downloads.1password.com/linux/keys/1password.asc -o /tmp/1password.asc \
 && gpg --show-keys --with-colons /tmp/1password.asc | grep -q "^fpr:*${OP_KEY_FINGERPRINT}:" \
 && gpg --dearmor --output /usr/share/keyrings/1password-archive-keyring.gpg /tmp/1password.asc \
 && echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/1password-archive-keyring.gpg] https://downloads.1password.com/linux/debian/$(dpkg --print-architecture) stable main" \
      > /etc/apt/sources.list.d/1password.list \
 && apt-get update \
 && apt-get install -y --no-install-recommends 1password-cli \
 && rm -rf /var/lib/apt/lists/* /tmp/1password.asc \
 && op --version

# The repo is bind-mounted from Windows with a different owner, which git
# refuses by default. .devcontainer/shell-init.sh (sourced by every interactive
# shell) reads the current commit for the service.version of Ansible traces,
# and warns when this image is older than the files below.
RUN git config --system --add safe.directory /work \
 && echo '[ -f /work/.devcontainer/shell-init.sh ] && . /work/.devcontainer/shell-init.sh' >> /etc/bash.bashrc

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
COPY requirements.yml /tmp/requirements.yml
RUN ansible-galaxy collection install -r /tmp/requirements.yml
# Fix a bug in the opentelemetry callback that loses the whole trace of any run
# with a literal URL in a task (see the script). The collections were installed
# to /root/.ansible/collections, which isn't on Python's path by default.
COPY .devcontainer/patch-otel-callback.py /tmp/patch-otel-callback.py
RUN PYTHONPATH=/root/.ansible/collections python /tmp/patch-otel-callback.py

# Checksums of what this image was built from, for the out-of-date warning in
# .devcontainer/shell-init.sh. Paths are relative to the repo (/work).
COPY Dockerfile /tmp/build/Dockerfile
RUN cp /tmp/requirements.txt /tmp/requirements.yml /tmp/build/ \
 && cd /tmp/build && sha256sum Dockerfile requirements.txt requirements.yml > /etc/homelab-build.sha256 \
 && rm -r /tmp/build

WORKDIR /work
