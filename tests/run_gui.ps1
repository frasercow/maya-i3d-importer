# Runs a Python file inside GUI Maya 2027 (needed so GLSL shaders compile), waits for Maya to quit.
# Usage: run_gui.ps1 -Script path\to\script.py [-TimeoutSec 900]
# The Python script must call maya.cmds.quit(force=True) when done.
param([Parameter(Mandatory=$true)][string]$Script, [int]$TimeoutSec = 900)
$py = (Resolve-Path $Script).Path.Replace('\', '/')
$mel = Join-Path $env:TEMP "i3d_run_gui.mel"
Set-Content -Encoding ascii $mel "python(""exec(open(r'$py', encoding='utf-8').read(), {'__name__': '__main__', '__file__': r'$py'})"");"
$p = Start-Process "C:\Program Files\Autodesk\Maya2027\bin\maya.exe" -ArgumentList '-script', "`"$mel`"" -PassThru
if (-not $p.WaitForExit($TimeoutSec * 1000)) { Stop-Process -Id $p.Id -Force; Write-Output "TIMEOUT: Maya killed" }
