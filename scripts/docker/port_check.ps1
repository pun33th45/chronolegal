# Can ChronoLegal's website use this TCP port? Called by START_CHRONOLEGAL.bat
# before the containers start. Exit 0: free. Exit 2: reserved by Windows
# (Hyper-V / WSL / Docker reserve port ranges at boot; the ranges change after
# a restart). Exit 3: another program is listening on it. Changes nothing.
param([Parameter(Mandatory = $true)][int]$Port)

try {
    $l = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $Port)
    $l.Start(); $l.Stop()
    exit 0
} catch { }

# Reserved by Windows?
$ranges = netsh interface ipv4 show excludedportrange protocol=tcp 2>$null
foreach ($line in $ranges) {
    if ($line -match '^\s*(\d+)\s+(\d+)') {
        $a = [int]$Matches[1]; $b = [int]$Matches[2]
        if ($Port -ge $a -and $Port -le $b) {
            Write-Output "         Windows has reserved ports $a-$b (Hyper-V / WSL), which includes $Port."
            exit 2
        }
    }
}

# In use by another program?
$c = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
if ($c) {
    $p = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue
    Write-Output "         Port $Port is used by: $($p.ProcessName) (process id $($c.OwningProcess))."
} else {
    Write-Output "         Port $Port cannot be opened on this computer."
}
exit 3
