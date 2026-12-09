FROM python:3.13-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends openssh-client git unzip \
 && rm -rf /var/lib/apt/lists/*

# Terraform, for the Honeycomb-as-code stack (terraform/honeycomb, run by
# ansible/honeycomb.yml). Pinned with the checksums from HashiCorp's
# terraform_<version>_SHA256SUMS. Bump together with required_version in
# terraform/honeycomb/versions.tf.
ARG TERRAFORM_VERSION=1.17.3
ARG TERRAFORM_SHA256_AMD64=c020da3e2b9e6ab1484119034bfe4233aa2b1669fc10e2455edded020ccd0510
ARG TERRAFORM_SHA256_ARM64=f776c79bfd8ab9c2ddef36a2a2c27b8b44f9cd0ab56f7e6ce1e39e5884a985db
# TARGETARCH is filled in by Docker with the CPU type being built for (amd64
# on a normal PC, arm64 on Apple Silicon); amd64 is the fallback.
ARG TARGETARCH=amd64
# Download the release zip, check it against the pinned checksum (the build
# fails if it doesn't match, so a tampered download is never installed), then
# unpack just the terraform binary onto the PATH.
ADD https://releases.hashicorp.com/terraform/${TERRAFORM_VERSION}/terraform_${TERRAFORM_VERSION}_linux_${TARGETARCH}.zip /tmp/terraform.zip
RUN case "${TARGETARCH}" in \
      amd64) sum="${TERRAFORM_SHA256_AMD64}" ;; \
      arm64) sum="${TERRAFORM_SHA256_ARM64}" ;; \
      *) echo "unsupported arch ${TARGETARCH}" >&2; exit 1 ;; \
    esac \
 && echo "${sum}  /tmp/terraform.zip" | sha256sum -c - \
 && unzip -q /tmp/terraform.zip terraform -d /usr/local/bin \
 && rm /tmp/terraform.zip \
 && terraform version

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
