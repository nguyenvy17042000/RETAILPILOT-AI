<#
.SYNOPSIS
  Package and deploy RetailPilot AI to an AWS EC2 Ubuntu host running Docker Compose.

.EXAMPLE
  .\deploy\deploy_to_ec2.ps1 -Ec2Host 13.212.100.50 -KeyPath "$env:USERPROFILE\Downloads\retailpilot-sg.pem"

.EXAMPLE
  .\deploy\deploy_to_ec2.ps1 -Ec2Host 13.212.100.50 -KeyPath ".\retailpilot.pem" -EnvFile ".\.env.prod" -UploadSqliteForMigration
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory = $true)]
  [string]$Ec2Host,

  [Parameter(Mandatory = $true)]
  [string]$KeyPath,

  [string]$User = "ubuntu",
  [string]$RemoteDir = "/opt/retailpilot",
  [string]$EnvFile = "",
  [switch]$UploadSqliteForMigration
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$ResolvedKey = (Resolve-Path -LiteralPath $KeyPath -ErrorAction Stop).Path
$RemoteDirClean = $RemoteDir.TrimEnd("/")
if ([string]::IsNullOrWhiteSpace($RemoteDirClean)) {
  $RemoteDirClean = "/opt/retailpilot"
}

foreach ($tool in @("tar.exe", "scp.exe", "ssh.exe")) {
  if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
    throw "Thieu cong cu bat buoc '$tool' trong PATH."
  }
}

if (-not [string]::IsNullOrWhiteSpace($EnvFile) -and -not (Test-Path -LiteralPath $EnvFile)) {
  throw "Khong tim thay file -EnvFile: $EnvFile"
}

$LocalSqlite = Join-Path $ProjectRoot "retailpilot.db"
if ($UploadSqliteForMigration -and -not (Test-Path -LiteralPath $LocalSqlite)) {
  throw "Khong tim thay retailpilot.db tai $LocalSqlite de tai len migrate."
}

$SshTarget = "${User}@${Ec2Host}"
$SshOpts = @("-i", $ResolvedKey, "-o", "StrictHostKeyChecking=accept-new")
$TempTar = Join-Path $env:TEMP ("retailpilot-deploy-" + [guid]::NewGuid().ToString("N") + ".tar.gz")
$TempSqliteSnap = Join-Path $env:TEMP ("retailpilot-mig-" + [guid]::NewGuid().ToString("N") + ".db")

function Invoke-SshCommand {
  param([string]$ScriptText)
  $Normalized = $ScriptText -replace "`r`n", "`n"
  $B64 = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($Normalized))
  $RemoteRunner = "f=`$(mktemp /tmp/rp_cmd.XXXXXX.sh); trap 'rm -f `"`$f`"' EXIT; printf '%s' '$B64' | base64 -d > `"`$f`"; bash `"`$f`""
  $Output = & ssh.exe @SshOpts $SshTarget $RemoteRunner
  if ($LASTEXITCODE -ne 0) {
    throw "Lenh SSH that bai (exit $LASTEXITCODE)."
  }
  return $Output
}

try {
  Write-Host "[1/6] Dong goi source code production vao $TempTar..." -ForegroundColor Cyan
  Push-Location $ProjectRoot
  try {
    & tar.exe `
      --exclude="web/node_modules" `
      --exclude="web/dist" `
      --exclude="__pycache__" `
      --exclude="*.pyc" `
      --exclude="*.pyo" `
      --exclude=".pytest_cache" `
      -czf $TempTar `
      Dockerfile docker-compose.prod.yml .dockerignore .env.example `
      requirements.txt requirements-api.txt requirements-prod.txt `
      api src deploy scripts web
    if ($LASTEXITCODE -ne 0) {
      throw "Dong goi tar.exe that bai (exit $LASTEXITCODE)."
    }
  }
  finally {
    Pop-Location
  }

  Write-Host "[2/6] Tai goi source len $SshTarget..." -ForegroundColor Cyan
  & scp.exe @SshOpts $TempTar "${SshTarget}:/tmp/retailpilot-deploy.tar.gz"
  if ($LASTEXITCODE -ne 0) {
    throw "Tai file qua scp that bai (exit $LASTEXITCODE)."
  }

  Write-Host "[3/6] Giai nen tren EC2 ($RemoteDirClean) va kiem tra Docker..." -ForegroundColor Cyan
  $ExtractCmd = @"
set -euo pipefail
sudo mkdir -p "$RemoteDirClean"
sudo chown -R "`$(whoami):`$(whoami)" "$RemoteDirClean"
tar -xzf /tmp/retailpilot-deploy.tar.gz -C "$RemoteDirClean"
rm -f /tmp/retailpilot-deploy.tar.gz
if ls "$RemoteDirClean"/deploy/*.sh >/dev/null 2>&1; then
  sed -i 's/\r$//' "$RemoteDirClean"/deploy/*.sh
  chmod +x "$RemoteDirClean"/deploy/*.sh
fi
if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
  echo "NEEDS_BOOTSTRAP"
fi
"@
  $ExtractOut = Invoke-SshCommand $ExtractCmd
  if (($ExtractOut -join "`n") -match "NEEDS_BOOTSTRAP") {
    Write-Host "[3b/6] Cai dat Docker, Compose, 2GB Swap va UFW qua ec2_bootstrap.sh..." -ForegroundColor Yellow
    Invoke-SshCommand @"
set -euo pipefail
sudo bash "$RemoteDirClean/deploy/ec2_bootstrap.sh"
"@ | Out-Null
  }

  if (-not [string]::IsNullOrWhiteSpace($EnvFile)) {
    Write-Host "[4/6] Tai file .env len $RemoteDirClean/.env..." -ForegroundColor Cyan
    $ResolvedEnv = (Resolve-Path -LiteralPath $EnvFile).Path
    & scp.exe @SshOpts $ResolvedEnv "${SshTarget}:/tmp/retailpilot.env"
    if ($LASTEXITCODE -ne 0) {
      throw "Tai file .env that bai."
    }
    Invoke-SshCommand @"
set -euo pipefail
sed -i 's/\r$//' /tmp/retailpilot.env
mv /tmp/retailpilot.env "$RemoteDirClean/.env"
chmod 600 "$RemoteDirClean/.env"
"@ | Out-Null
  }
  else {
    Write-Host "[4/6] Kiem tra $RemoteDirClean/.env tren EC2..." -ForegroundColor Cyan
    $EnvCheck = Invoke-SshCommand @"
if [ -f "$RemoteDirClean/.env" ]; then
  echo "ENV_EXISTS"
else
  echo "ENV_MISSING"
fi
"@
    if (($EnvCheck -join "`n") -notmatch "ENV_EXISTS") {
      Write-Warning @"
Chua tim thay $RemoteDirClean/.env tren EC2!
Hay SSH vao EC2 va tao .env truoc khi khoi chay:
  ssh -i "$ResolvedKey" $SshTarget
  cp $RemoteDirClean/.env.example $RemoteDirClean/.env
  nano $RemoteDirClean/.env
Sau do chay lai:
  .\deploy\deploy_to_ec2.ps1 -Ec2Host $Ec2Host -KeyPath "$ResolvedKey"
"@
      return
    }
  }

  if ($UploadSqliteForMigration) {
    Write-Host "[4b/6] Sao luu an toan retailpilot.db (read-only snapshot) va tai len EC2..." -ForegroundColor Cyan
    if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
      throw "Can Python tren may local de tao ban sao read-only SQLite truoc khi upload."
    }
    & python -c "import sqlite3, sys; src=sqlite3.connect('file:' + sys.argv[1].replace('\\','/') + '?mode=ro', uri=True); dst=sqlite3.connect(sys.argv[2]); src.backup(dst); dst.close(); src.close()" $LocalSqlite $TempSqliteSnap
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $TempSqliteSnap)) {
      throw "Tao snapshot read-only cho retailpilot.db that bai."
    }
    & scp.exe @SshOpts $TempSqliteSnap "${SshTarget}:/tmp/migration_source.db"
    if ($LASTEXITCODE -ne 0) {
      throw "Tai migration_source.db len EC2 that bai."
    }
    Invoke-SshCommand @"
set -euo pipefail
mv /tmp/migration_source.db "$RemoteDirClean/migration_source.db"
chmod 600 "$RemoteDirClean/migration_source.db"
"@ | Out-Null
  }

  Write-Host "[5/6] Build va khoi dong Docker Compose production..." -ForegroundColor Cyan
  $DeployCmd = @"
set -euo pipefail
cd "$RemoteDirClean"
if docker info >/dev/null 2>&1; then
  SUDO=""
  DC="docker compose"
else
  SUDO="sudo"
  DC="sudo docker compose"
fi

`$DC -f docker-compose.prod.yml up -d --build

echo "Waiting for app container health..."
for i in `$(seq 1 30); do
  APP_CID=`$(`$DC -f docker-compose.prod.yml ps -q app || true)
  if [ -n "`$APP_CID" ]; then
    STATUS=`$(`$SUDO docker inspect --format='{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "`$APP_CID" 2>/dev/null || echo "starting")
    if [ "`$STATUS" = "healthy" ]; then
      echo "app_status=healthy"
      break
    fi
  fi
  sleep 2
done

echo "=== Health endpoint inside app ==="
`$DC -f docker-compose.prod.yml exec -T app curl -fsS http://127.0.0.1:8000/api/v1/health
echo ""
echo "=== Container status ==="
`$DC -f docker-compose.prod.yml ps
"@
  $DeployOut = Invoke-SshCommand $DeployCmd
  $DeployOut | ForEach-Object { Write-Host $_ }

  Write-Host "[6/6] Hoan tat deploy len EC2 ($Ec2Host)!" -ForegroundColor Green
  if ($UploadSqliteForMigration) {
    Write-Host @"

De chuyen du lieu tu $RemoteDirClean/migration_source.db sang PostgreSQL, chay cac lenh sau tren EC2:
  ssh -i "$ResolvedKey" $SshTarget
  cd $RemoteDirClean
  docker compose -f docker-compose.prod.yml cp migration_source.db app:/tmp/migration_source.db
  docker compose -f docker-compose.prod.yml exec -u 0 app chown appuser:appuser /tmp/migration_source.db
  docker compose -f docker-compose.prod.yml exec app python scripts/migrate_sqlite_to_postgres.py --sqlite-path /tmp/migration_source.db --force-truncate
  docker compose -f docker-compose.prod.yml exec app rm -f /tmp/migration_source.db
  docker compose -f docker-compose.prod.yml restart app scheduler
  rm -f $RemoteDirClean/migration_source.db
"@ -ForegroundColor Yellow
  }
}
finally {
  if (Test-Path -LiteralPath $TempTar) {
    Remove-Item -LiteralPath $TempTar -Force -ErrorAction SilentlyContinue
  }
  if (Test-Path -LiteralPath $TempSqliteSnap) {
    Remove-Item -LiteralPath $TempSqliteSnap -Force -ErrorAction SilentlyContinue
  }
}
