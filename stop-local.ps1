$ErrorActionPreference = "SilentlyContinue"
foreach ($port in @(5173, 8000, 7687)) {
    $conns = Get-NetTCPConnection -LocalPort $port -State Listen
    foreach ($c in $conns) {
        Stop-Process -Id $c.OwningProcess -Force
    }
}
Write-Host "Stopped CogniVex local processes on ports 5173, 8000, and 7687."
