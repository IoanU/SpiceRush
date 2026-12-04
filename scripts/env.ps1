# PowerShell:  . .\scripts\env.ps1   (puts the portable toolchain from .tools\ first on PATH)
$root = Split-Path -Parent $PSScriptRoot
$env:SPICERUSH_ROOT = $root
$jdk = Get-ChildItem "$root\.tools" -Directory -Filter "jdk-25*" -ErrorAction SilentlyContinue | Select-Object -First 1
$mvn = Get-ChildItem "$root\.tools" -Directory -Filter "apache-maven-*" -ErrorAction SilentlyContinue | Select-Object -First 1
if ($jdk) { $env:JAVA_HOME = $jdk.FullName; $env:Path = "$($jdk.FullName)\bin;$env:Path" }
if ($mvn) { $env:Path = "$($mvn.FullName)\bin;$env:Path" }
if (Test-Path "$root\.tools\go\bin") { $env:Path = "$root\.tools\go\bin;$env:Path"; $env:GOPATH = "$root\.tools\gopath" }
if (Test-Path "$root\.tools\uv") { $env:Path = "$root\.tools\uv;$env:Path" }
if (Test-Path "$root\.tools\gh\bin") { $env:Path = "$root\.tools\gh\bin;$env:Path" }
