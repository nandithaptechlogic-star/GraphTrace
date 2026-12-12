$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Neo4jHome = Join-Path $Root ".local-services\neo4j-community-5.26.0"
$MvnCmd = Join-Path $Root ".local-services\apache-maven-3.9.9\bin\mvn.cmd"
$JarPath = Join-Path $Root "parser\target\cognivex-cobol-parser.jar"

if (-not $env:JAVA_HOME) {
    $jdk = Get-ChildItem "C:\Program Files\Eclipse Adoptium" -Directory -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($jdk) { $env:JAVA_HOME = $jdk.FullName }
}

if (-not (Test-Path $JarPath)) {
    Write-Host "Building ProLeap COBOL parser JAR..."
    Push-Location (Join-Path $Root "parser")
    & $MvnCmd -q package
    Pop-Location
}

if (-not (Test-NetConnection -ComputerName 127.0.0.1 -Port 7687 -InformationLevel Quiet)) {
    if (-not (Test-Path $Neo4jHome)) {
        throw "Local Neo4j not found at $Neo4jHome. See docs/BUILD_FROM_SCRATCH.md for setup."
    }
    Write-Host "Starting local Neo4j 5.26..."
    $env:NEO4J_HOME = $Neo4jHome
    Start-Process -FilePath (Join-Path $Neo4jHome "bin\neo4j.bat") -ArgumentList "console" -WindowStyle Minimized
    for ($i = 0; $i -lt 30; $i++) {
        if (Test-NetConnection -ComputerName 127.0.0.1 -Port 7687 -InformationLevel Quiet) { break }
        Start-Sleep -Seconds 2
    }
}

Write-Host "Starting FastAPI backend on http://127.0.0.1:8000 ..."
Start-Process -FilePath "python" -ArgumentList "-m uvicorn app.main:app --host 127.0.0.1 --port 8000" -WorkingDirectory (Join-Path $Root "backend") -WindowStyle Minimized

Write-Host "Starting Vite frontend on http://127.0.0.1:5173 ..."
Start-Process -FilePath "npm.cmd" -ArgumentList "run dev -- --host 127.0.0.1 --port 5173" -WorkingDirectory (Join-Path $Root "frontend") -WindowStyle Minimized

Write-Host "CogniVex local stack launched. Open http://127.0.0.1:5173"
