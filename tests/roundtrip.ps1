# Full round trip: original i3d -> Maya (GUI, so GLSL shaders compile) -> GIANTS export -> semantic diff
# Usage: roundtrip.ps1 -Src "E:\path\mod.i3d" -OutDir "E:\path\out"
param([Parameter(Mandatory=$true)][string]$Src, [Parameter(Mandatory=$true)][string]$OutDir)
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
New-Item -ItemType Directory -Force $OutDir | Out-Null
Remove-Item "$OutDir\import_log.txt","$OutDir\roundtrip.i3d","$OutDir\roundtrip.i3d.shapes" -ErrorAction SilentlyContinue
$env:I3D_RT_INPUT = (Resolve-Path $Src).Path
$env:I3D_RT_OUTDIR = $OutDir
& "$here\run_gui.ps1" -Script "$here\roundtrip_gui.py" -TimeoutSec 1200
Write-Output "---- import log (warnings/errors) ----"
Get-Content "$OutDir\import_log.txt" | Select-String -Pattern "^(warning|error)|EXCEPTION|Traceback|File |Error|DONE" | ForEach-Object { $_.Line }
if (Test-Path "$OutDir\roundtrip.i3d") {
  Write-Output "---- diff ----"
  & "C:\Program Files\Autodesk\Maya2027\bin\mayapy.exe" "$here\compare_i3d.py" $env:I3D_RT_INPUT "$OutDir\roundtrip.i3d" --out "$OutDir\diff.txt" | Out-Null
  Get-Content "$OutDir\diff.txt"
}

