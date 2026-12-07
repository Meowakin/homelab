#Requires -RunAsAdministrator
<#
.SYNOPSIS
  Installs or updates the OpenTelemetry Collector (contrib) as a Windows service on the desktop.

.DESCRIPTION
  Downloads the pinned otelcol-contrib release, checks it against the published SHA-256,
  installs it with the config from this folder, and (re)starts the service. Safe to rerun:
  rerunning after editing otel-collector.yaml or bumping -Version applies the change.

  Run from an admin PowerShell in this folder:
    .\install-otel-collector.ps1
  Remove everything with:
    .\install-otel-collector.ps1 -Uninstall
#>
param(
  [string]$Version = "0.165.0",
  [switch]$Uninstall
)

$ErrorActionPreference = "Stop"
$ServiceName = "otelcol-contrib"
$InstallDir  = Join-Path $env:ProgramFiles "otelcol-contrib"
$Exe         = Join-Path $InstallDir "otelcol-contrib.exe"
$Config      = Join-Path $InstallDir "config.yaml"

function Stop-CollectorService {
  $svc = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
  if ($svc -and $svc.Status -ne "Stopped") {
    Stop-Service -Name $ServiceName
    $svc.WaitForStatus("Stopped", [TimeSpan]::FromSeconds(30))
  }
  return $svc
}

if ($Uninstall) {
  if (Stop-CollectorService) { sc.exe delete $ServiceName | Out-Null }
  if (Test-Path $InstallDir) { Remove-Item -Recurse -Force $InstallDir }
  Write-Host "Removed $ServiceName."
  return
}

# Download and verify.
$asset   = "otelcol-contrib_${Version}_windows_amd64.tar.gz"
$baseUrl = "https://github.com/open-telemetry/opentelemetry-collector-releases/releases/download/v$Version"
$work    = Join-Path ([IO.Path]::GetTempPath()) "otelcol-$Version-$([guid]::NewGuid())"
New-Item -ItemType Directory -Path $work | Out-Null
try {
  $archive = Join-Path $work $asset
  Invoke-WebRequest -UseBasicParsing -Uri "$baseUrl/$asset" -OutFile $archive
  # Save the checksum to a file and read it as text: Windows PowerShell returns .Content of a
  # binary-typed download as a byte array, which would compare as numbers, not as the hash.
  $sumFile = Join-Path $work "$asset.sha256"
  Invoke-WebRequest -UseBasicParsing -Uri "$baseUrl/$asset.sha256" -OutFile $sumFile
  $expected = ((Get-Content -Raw $sumFile).Trim() -split '\s+')[0].ToLower()
  $actual   = (Get-FileHash -Algorithm SHA256 $archive).Hash.ToLower()
  if ($expected -notmatch '^[0-9a-f]{64}$' -or $actual -ne $expected) {
    throw "SHA-256 mismatch for $asset (expected '$expected', got '$actual'). Not installing."
  }
  tar.exe -xzf $archive -C $work otelcol-contrib.exe
  if ($LASTEXITCODE -ne 0) { throw "Could not extract otelcol-contrib.exe from $asset." }

  # Check the config with the new binary before touching the running service.
  & (Join-Path $work "otelcol-contrib.exe") validate --config="$PSScriptRoot\otel-collector.yaml"
  if ($LASTEXITCODE -ne 0) { throw "otel-collector.yaml failed validation. Not installing." }

  $svc = Stop-CollectorService
  New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
  Copy-Item -Force (Join-Path $work "otelcol-contrib.exe") $Exe
  Copy-Item -Force "$PSScriptRoot\otel-collector.yaml" $Config
} finally {
  Remove-Item -Recurse -Force $work -ErrorAction SilentlyContinue
}

# Runs as LocalSystem, which can read every performance counter host_metrics needs.
# The collector listens on no LAN ports (only its own metrics on 127.0.0.1:8888).
if (-not $svc) {
  # Running as a service, the collector logs to the Application event log under its service
  # name, so that source must exist.
  if (-not [System.Diagnostics.EventLog]::SourceExists($ServiceName)) {
    [System.Diagnostics.EventLog]::CreateEventSource($ServiceName, "Application")
  }
  New-Service -Name $ServiceName `
    -DisplayName "OpenTelemetry Collector (homelab)" `
    -Description "Sends this PC's host metrics to the homelab collector on trixie. Managed by Meowakin/homelab hosts/desktop." `
    -BinaryPathName "`"$Exe`" --config=`"$Config`"" `
    -StartupType Automatic | Out-Null
  # Restart after a crash: after 10s, 30s, then every 60s.
  sc.exe failure $ServiceName reset= 86400 actions= restart/10000/restart/30000/restart/60000 | Out-Null
}

Start-Service -Name $ServiceName
(Get-Service -Name $ServiceName).WaitForStatus("Running", [TimeSpan]::FromSeconds(30))
Write-Host "$ServiceName $Version is running. Metrics should reach Honeycomb within about a minute."
