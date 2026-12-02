# Runs Ansible in the ansible-ctl container, e.g.  .\run.ps1 ansible-playbook ansible/site.yml
# The key is passphrase-protected; you are asked for the passphrase once per run.
# (The dev container needs no passphrase prompt: it uses the Windows ssh-agent.)
$key = "$env:USERPROFILE\.ssh\ansible_homelab"
$vaultPass = "$env:USERPROFILE\.ansible\homelab_vault_pass"
foreach ($f in @($key, $vaultPass)) {
  if (-not (Test-Path -PathType Leaf $f)) { Write-Error "Missing $f (see README)."; exit 1 }
}

docker run --rm -it `
  -v "${PWD}:/work" `
  -v "${key}:/tmp/ansible_key:ro" `
  -v "${vaultPass}:/tmp/vault_pass:ro" `
  -e ANSIBLE_CONFIG=/work/ansible.cfg `
  ansible-ctl @args
