FROM python:3.13-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends openssh-client git \
 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
COPY requirements.yml /tmp/requirements.yml
RUN ansible-galaxy collection install -r /tmp/requirements.yml

WORKDIR /work
# run.ps1 mounts the (passphrase-protected) key at /tmp/ansible_key. Load it
# into an ssh-agent once, so the passphrase is asked for once per run.
# The dev container skips this: VS Code forwards the Windows ssh-agent instead.
ENTRYPOINT ["/bin/sh", "-c", "if [ -f /tmp/ansible_key ]; then install -D -m 600 /tmp/ansible_key /root/.ssh/id_ed25519 && eval \"$(ssh-agent -s)\" >/dev/null && ssh-add -q /root/.ssh/id_ed25519 || exit 1; fi; exec \"$@\"", "--"]
