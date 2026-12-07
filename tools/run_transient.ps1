# Run a Multisim transient analysis through the COM automation interface.
#
# Multisim's automation object is 32-bit only, so this MUST run under
# C:\Windows\SysWOW64\WindowsPowerShell\v1.0\powershell.exe.  A 64-bit host
# fails with REGDB_E_CLASSNOTREG.
#
# Three facts about the API worth knowing before editing this file:
#
#   * SetOutputRequest(output, kind, RATE, MAXPOINTS, flag).  The two numbers are
#     NOT both a point count: the first is the sample RATE in points per second
#     and the second is the cap on total points.  Swapping them yields an empty
#     array and a "no data" failure that looks like a broken probe, not a bad
#     call.  Measured: rate 100000 with cap 20000 over 0.25 s returns 20001
#     points -- i.e. the rate is honoured until the cap bites.
#   * GetOutputData returns a 2-D System.Double[,] laid out as
#     (row 0 = time, row 1 = value) with the sample index on the SECOND
#     dimension.  It has no useful return value; success is judged by whether
#     the out-parameter array is non-null.
#   * Which outputs exist is fixed when the project is saved.  Only voltage
#     probes sitting exactly on a wire are registered, and renaming a probe at
#     save time removes it.  Run probe_outputs.ps1 to see the list.
#
# Usage:
#   powershell.exe -File run_transient.ps1 -Ms14 <in.ms14> -OutCsv <out.csv>
#                  [-TStop 0.25] [-Points 20000]
param(
    [Parameter(Mandatory = $true)][string]$Ms14,
    [Parameter(Mandatory = $true)][string]$OutCsv,
    [double]$TStop = 0.2,
    [int]$Points = 20000
)

$ErrorActionPreference = 'Stop'
$inv = [System.Globalization.CultureInfo]::InvariantCulture

function Fail($message) {
    Write-Output ("ERROR " + $message)
    exit 1
}

$ms14Path = (Resolve-Path -LiteralPath $Ms14).Path
$app = New-Object -ComObject MultisimInterface.MultisimApp
$app.Connect()
$c = $app.OpenFile($ms14Path)
if ($null -eq $c) { Fail ("open: " + $app.LastErrorMessage) }

$outs = $c.EnumOutputs(0)
if ($null -eq $outs -or $outs.Count -eq 0) {
    Fail "no outputs. A probe must sit exactly on a wire and keep its saved name."
}
$names = @()
foreach ($o in $outs) { $names += [string]$o }
Write-Output ("OUTPUTS " + ($names -join ' '))

# Aim for Points samples across the whole run: rate = Points / TStop, capped by
# Points so a long run does not silently become millions of samples.
$rate = [int][Math]::Ceiling($Points / [Math]::Max($TStop, 1e-9))
foreach ($o in $outs) {
    [void]$c.SetOutputRequest($o, 2, $rate, $Points, $false)
}
[void]$c.RunSimulation($TStop, $false)

$timed = $false
[void]$c.WaitForNextOutput([ref]$timed, 120000)
if ($timed) { Fail "output timed out" }

$time = $null
$series = @{}
$count = 0
foreach ($o in $outs) {
    $d = $null
    $method = 0
    [void]$c.GetOutputData($o, [ref]$d, [ref]$method)
    if ($null -eq $d) { Fail ("no data for " + $o) }
    $points = $d.GetLength(1)
    if ($null -eq $time) {
        $time = New-Object 'double[]' $points
        $count = $points
    }
    $vals = New-Object 'double[]' $points
    for ($i = 0; $i -lt $points; $i++) {
        if ($time[$i] -eq 0.0) { $time[$i] = [double]$d.GetValue(0, $i) }
        $vals[$i] = [double]$d.GetValue(1, $i)
    }
    $series[[string]$o] = $vals
    Write-Output ("DATA " + $o + " points=" + $points)
}

$lines = New-Object System.Collections.Generic.List[string]
$lines.Add("time_s," + ($names -join ","))
for ($i = 0; $i -lt $count; $i++) {
    $cells = @($time[$i].ToString('R', $inv))
    foreach ($nm in $names) {
        $cells += ([double]$series[$nm][$i]).ToString('R', $inv)
    }
    $lines.Add(($cells -join ","))
}

$outPath = [System.IO.Path]::GetFullPath($OutCsv)
[System.IO.File]::WriteAllLines($outPath, $lines.ToArray())
Write-Output ("WROTE " + $outPath + " points=" + $count)

[void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($c)
[void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($app)
Write-Output "DONE"
