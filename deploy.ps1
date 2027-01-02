# Run from PowerShell on Windows with the local WSL Docker engine.
param([ValidateSet("up","stop","start","ps","refresh")][string]$Action = "ps")
$ErrorActionPreference = "Stop"
Push-Location $PSScriptRoot
try {
    if (!(Test-Path .tools/deploy.env)) {
        if ($Action -ne "up") { throw "Missing .tools/deploy.env" }
        New-Item -ItemType Directory -Force .tools | Out-Null
        "POSTGRES_PASSWORD=$([guid]::NewGuid())","READER_PASSWORD=$([guid]::NewGuid())" |
            Set-Content .tools/deploy.env -Encoding ascii
    }
    $compose = @("-d","Ubuntu-22.04","--exec","docker-compose","--env-file",".tools/deploy.env","-p","veritysql10","-f","deploy.yaml")
    if ($Action -in @("up","refresh")) {
        if (!(Test-Path ".tools/potion-bf8b056651a2c21b8d2565580b8569da283cab23/model.safetensors")) {
            throw "Run backend/setup_retrieval.py before building the images."
        }
        & wsl.exe @compose build
        if ($LASTEXITCODE) { throw "Image build failed" }
        if ($Action -eq "refresh") {
            # Legacy Compose v1 cannot recreate containers on newer Docker engines.
            # This detaches the named volume without deleting its data.
            & wsl.exe @compose down
            if ($LASTEXITCODE) { throw "Could not stop previous deployment" }
        }
        & wsl.exe @compose up -d --no-build
    } elseif ($Action -eq "start") {
        & wsl.exe @compose up -d --no-build --no-recreate
    } else {
        & wsl.exe @compose $Action
    }
    if ($LASTEXITCODE) { throw "Compose failed" }
    if ($Action -in @("start","up","refresh")) {
        # A foreground WSL client keeps the distro alive on hosts that suspend
        # idle distributions even while systemd-managed Docker is running.
        $web = & wsl.exe @compose ps -q web
        if ($LASTEXITCODE -or $web -notmatch '^[a-f0-9]{12,64}$') { throw "Web container missing" }
        Write-Output "VeritySQL at http://127.0.0.1:3010. Keep this session open. Use .\deploy.ps1 stop in another terminal to stop."
        & wsl.exe -d Ubuntu-22.04 --exec docker wait $web
    }
} finally {
    Pop-Location
}
