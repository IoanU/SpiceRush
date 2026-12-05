# Export every slide of deck/SpiceRush.pptx to deck/preview/Slide<N>.PNG with PowerPoint (if installed),
# then re-run `node deck/build_deck.js` so deck/preview.html embeds the images.
$ErrorActionPreference = 'Stop'
$deck = Join-Path $PSScriptRoot 'SpiceRush.pptx'
$out = Join-Path $PSScriptRoot 'preview'
if (Test-Path $out) { Remove-Item -Recurse -Force $out -Confirm:$false }
New-Item -ItemType Directory -Force $out | Out-Null
$pp = New-Object -ComObject PowerPoint.Application
try {
  $p = $pp.Presentations.Open($deck, $true, $false, $false)  # read-only, no title, no window
  $p.Export($out, 'PNG', 1280, 720)
  $p.Close()
} finally { $pp.Quit() }
Get-ChildItem $out | Select-Object -ExpandProperty Name
