# Sourced by every interactive bash in the dev container (see the Dockerfile).
# Before each prompt, sets service.version for the Ansible traces (ansible.cfg)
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
