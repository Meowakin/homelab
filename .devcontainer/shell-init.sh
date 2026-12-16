# Sourced by every interactive bash in the dev container (see the Dockerfile).

# 1. Warn when the container is older than the files it's built from.
# "Reopen in Container" reuses the existing container; only "Rebuild
# Container" picks up changes to these files. The Dockerfile saves their
# checksums at build time; compare them with the checkout's.
if [ -f /etc/homelab-build.sha256 ] && ! (cd /work && sha256sum --quiet -c /etc/homelab-build.sha256 >/dev/null 2>&1); then
  printf '\033[33m%s\033[0m\n' "Dev container is out of date: the Dockerfile or requirements changed since it was built. Run \"Dev Containers: Rebuild Container\"."
fi

# 2. Before each prompt, sets service.version for the Ansible traces (ansible.cfg)
# to the repo's current commit, so a trace in Honeycomb says exactly which
# code ran. "-dirty" means there were uncommitted changes at the time.
# Recomputed each prompt so commits and checkouts are picked up right away.
homelab_otel_version() {
  local v
  v=$(git -C /work describe --always --dirty --abbrev=7 2>/dev/null) || v=unknown
  # service.namespace=homelab routes these traces to the homelab Honeycomb
  # environment (trixie's collector sends data with no namespace to "test").
  # Keep it equal to otel_service_namespace in the inventory.
  export OTEL_RESOURCE_ATTRIBUTES="service.version=${v},service.namespace=homelab"
}
case ";${PROMPT_COMMAND};" in
  *";homelab_otel_version;"*) ;;
  *) PROMPT_COMMAND="homelab_otel_version${PROMPT_COMMAND:+;${PROMPT_COMMAND}}" ;;
esac
homelab_otel_version

# 3. Sign the 1Password CLI in as the homelab's service account, which can
# only read the Homelab vault. The token file is on your PC and mounted here
# read-only (.devcontainer/devcontainer.json); op and Ansible's onepassword
# lookups read OP_SERVICE_ACCOUNT_TOKEN from the environment.
if [ -s /run/homelab_op_token ]; then
  OP_SERVICE_ACCOUNT_TOKEN=$(tr -d '\r\n' < /run/homelab_op_token)
  export OP_SERVICE_ACCOUNT_TOKEN
else
  printf '\033[33m%s\033[0m\n' "No 1Password service account token: playbooks can't read secrets. See README, \"Secrets\"."
fi
