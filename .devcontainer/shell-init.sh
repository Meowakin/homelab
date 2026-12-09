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
  export OTEL_RESOURCE_ATTRIBUTES="service.version=${v}"
}
case ";${PROMPT_COMMAND};" in
  *";homelab_otel_version;"*) ;;
  *) PROMPT_COMMAND="homelab_otel_version${PROMPT_COMMAND:+;${PROMPT_COMMAND}}" ;;
esac
homelab_otel_version
