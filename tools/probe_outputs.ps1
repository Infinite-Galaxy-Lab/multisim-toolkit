# List what Multisim will let you record from a project, without simulating.
#
# The output list is fixed when the project is saved: only voltage probes that
# sit exactly on a wire are registered, and renaming a probe removes it.  When
# "no data for X" shows up, run this first -- it separates "the probe is not
# registered" from "the run failed".
#
#   powershell.exe -File probe_outputs.ps1 -Ms14 <file.ms14>
param(
    [Parameter(Mandatory = $true)][string]$Ms14
)

$ErrorActionPreference = 'Stop'

$ms14Path = (Resolve-Path -LiteralPath $Ms14).Path
$app = New-Object -ComObject MultisimInterface.MultisimApp
$app.Connect()
Write-Output ("version: " + $app.Version)
Write-Output ("error: '" + $app.LastErrorMessage + "'")

$c = $app.OpenFile($ms14Path)
if ($null -eq $c) {
    Write-Output ("OPEN FAILED: " + $app.LastErrorMessage)
    exit 1
}

$outs = $c.EnumOutputs(0)
if ($null -eq $outs) {
    Write-Output "EnumOutputs returned null -- no probe is registered"
    exit 1
}
Write-Output ("outputs: " + $outs.Count)
for ($i = 0; $i -lt $outs.Count; $i++) {
    Write-Output ("  [" + $i + "] " + [string]$outs[$i])
}

[void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($c)
[void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($app)
