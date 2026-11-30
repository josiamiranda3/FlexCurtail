# E2E com banco isolado.
#
# Por que existe: o E2E roda contra o frontend, que faz proxy para o backend,
# que le FLEXCURTAIL_DATABASE_URL do SEU ambiente. Iniciar o uvicorn sem definir
# essa variavel faz ele cair no banco original -- foi assim que 1 cenario,
# 1 calculo e 2 eventos de auditoria vazaram para o banco real.
#
# Este script define a URL explicitamente, sobe os servidores em portas
# dedicadas, COMPROVA pela API qual banco esta sendo servido, roda o E2E e
# verifica ao final que o banco original nao mudou.
#
# Uso:  pwsh -File scripts/e2e-isolado.ps1

$ErrorActionPreference = "Stop"

$BancoIsolado  = "postgresql+psycopg://postgres:@127.0.0.1:59239/flexcurtail_fase2"
$BancoOriginal = "postgresql+psycopg://postgres:@127.0.0.1:59239/postgres"
$PortaBackend  = 8010
$PortaFrontend = 4310

$raiz = Split-Path -Parent $PSScriptRoot

Write-Host ("=" * 78)
Write-Host "E2E COM BANCO ISOLADO"
Write-Host ("=" * 78)
Write-Host "  backend  : http://127.0.0.1:$PortaBackend"
Write-Host "  frontend : http://127.0.0.1:$PortaFrontend"
Write-Host "  banco    : $BancoIsolado"
Write-Host ""

if ($BancoIsolado -eq $BancoOriginal) {
    throw "ABORTADO: banco isolado igual ao original."
}
if ($BancoIsolado -notmatch "flexcurtail_fase2") {
    throw "ABORTADO: banco alvo nao parece ser o isolado."
}

$procBackend = $null
$procFrontend = $null
$codigoFinal = 1

try {
    # ---------------------------------------------------------- backend
    Write-Host "[1/5] subindo backend com banco isolado ..."
    $logBackend = Join-Path $env:TEMP "e2e-isolado-backend.log"
    # Define a URL NO MESMO processo que sobe o uvicorn. `set` do cmd garante
    # que a variavel chega ao processo filho — nao dependemos de .env nem do
    # ambiente do shell atual.
    $cmdBackend = "set `"FLEXCURTAIL_DATABASE_URL=$BancoIsolado`" && " +
                  "set `"FLEXCURTAIL_AMBIENTE=test`" && " +
                  "set `"FLEXCURTAIL_RATE_LIMIT_POR_MINUTO=100000`" && " +
                  "`".venv\Scripts\python.exe`" -m uvicorn app.main:app " +
                  "--host 127.0.0.1 --port $PortaBackend > `"$logBackend`" 2>&1"
    $procBackend = Start-Process -FilePath "cmd.exe" `
        -ArgumentList "/c", $cmdBackend `
        -WorkingDirectory "$raiz\backend" `
        -PassThru -WindowStyle Hidden

    $ok = $false
    for ($i = 0; $i -lt 40; $i++) {
        Start-Sleep -Milliseconds 500
        try {
            $r = Invoke-WebRequest "http://127.0.0.1:$PortaBackend/health/ready" -TimeoutSec 3
            if ($r.StatusCode -eq 200) { $ok = $true; break }
        } catch { }
    }
    if (-not $ok) {
        Get-Content $logBackend -Tail 25 -ErrorAction SilentlyContinue
        throw "backend nao subiu na porta $PortaBackend"
    }
    Write-Host "      backend OK"

    # --------------------------------------------------------- frontend
    Write-Host "[2/5] subindo frontend com proxy para :$PortaBackend ..."
    $proxyTemp = Join-Path $env:TEMP "proxy-e2e-isolado.json"
    $proxyObj = @{
        "/api"    = @{ target = "http://127.0.0.1:$PortaBackend"; secure = $false; changeOrigin = $true; logLevel = "warn" }
        "/health" = @{ target = "http://127.0.0.1:$PortaBackend"; secure = $false; changeOrigin = $true; logLevel = "warn" }
    }
    # `Set-Content -Encoding UTF8` grava BOM no Windows PowerShell 5, e o
    # parser de proxy do Angular rejeita ("InvalidSymbol"). Grava UTF-8 sem BOM.
    $jsonProxy = $proxyObj | ConvertTo-Json -Depth 5
    [System.IO.File]::WriteAllText(
        $proxyTemp, $jsonProxy, (New-Object System.Text.UTF8Encoding($false))
    )

    $logFrontend = Join-Path $env:TEMP "e2e-isolado-frontend.log"
    $cmdFront = "npx ng serve --port $PortaFrontend --host 127.0.0.1 --proxy-config `"$proxyTemp`" > `"$logFrontend`" 2>&1"
    $procFrontend = Start-Process -FilePath "cmd.exe" `
        -ArgumentList "/c", $cmdFront `
        -WorkingDirectory "$raiz\frontend" `
        -PassThru -WindowStyle Hidden

    $ok = $false
    for ($i = 0; $i -lt 120; $i++) {
        Start-Sleep -Milliseconds 1000
        try {
            $r = Invoke-WebRequest "http://127.0.0.1:$PortaFrontend/" -TimeoutSec 3
            if ($r.StatusCode -eq 200) { $ok = $true; break }
        } catch { }
    }
    if (-not $ok) {
        Get-Content $logFrontend -Tail 25 -ErrorAction SilentlyContinue
        throw "frontend nao subiu na porta $PortaFrontend"
    }
    Write-Host "      frontend OK"

    # -------------------------------------------------- PROVA de banco
    Write-Host "[3/5] comprovando qual banco o backend serve ..."
    $sess = New-Object Microsoft.PowerShell.Commands.WebRequestSession
    $corpo = '{"email":"demo@flexcurtail.test","senha":"demo12345"}'
    Invoke-WebRequest "http://127.0.0.1:$PortaBackend/api/v1/auth/login" `
        -Method POST -Body $corpo -ContentType "application/json" `
        -WebSession $sess -TimeoutSec 10 | Out-Null

    $ev = Invoke-WebRequest "http://127.0.0.1:$PortaBackend/api/v1/events?pageSize=1" `
        -WebSession $sess -TimeoutSec 20
    $totalIsolado = ($ev.Content | ConvertFrom-Json).total
    Write-Host "      eventos servidos pelo backend de teste: $totalIsolado"
    Write-Host "      (222096 seria o ORIGINAL; o isolado foi reconciliado em Fase 2)"

    $psql = "$raiz\backend\.venv\Lib\site-packages\pgserver\pginstall\bin\psql.exe"
    $nIso = (& $psql -h 127.0.0.1 -p 59239 -U postgres -d flexcurtail_fase2 -t -A -c "select count(*) from event").Trim()
    Write-Host "      eventos no banco flexcurtail_fase2     : $nIso"
    if ($nIso -ne "$totalIsolado") {
        throw "MISMATCH: backend serve $totalIsolado mas o isolado tem $nIso"
    }
    Write-Host "      OK - backend serve o banco isolado" -ForegroundColor Green

    # -------------------------------------------------------- roda E2E
    Write-Host "[4/5] executando E2E ..."
    $env:FC_URL = "http://127.0.0.1:$PortaFrontend"
    Push-Location "$raiz\frontend"
    try {
        & node scripts/e2e.cjs
        $codigoE2E = $LASTEXITCODE
    } finally {
        Pop-Location
        Remove-Item Env:\FC_URL -ErrorAction SilentlyContinue
    }

    # ------------------------------------------ original permaneceu?
    Write-Host ""
    Write-Host "[5/5] verificando o banco original ..."
    $antes = Get-Content (Join-Path $raiz "backups\fase4-foto-antes.json") -Raw | ConvertFrom-Json

    function Contar([string]$tabela) {
        $v = & $psql -h 127.0.0.1 -p 59239 -U postgres -d postgres -t -A -c "select count(*) from $tabela"
        return $v.Trim()
    }

    $dScenario    = Contar "scenario"
    $dCalculation = Contar "calculation"
    $dAudit       = Contar "audit_event"

    $eScenario    = "$($antes.original.scenario)"
    $eCalculation = "$($antes.original.calculation)"
    $eAudit       = "$($antes.original.audit_event)"

    Write-Host "      scenario    esperado=$eScenario obtido=$dScenario"
    Write-Host "      calculation esperado=$eCalculation obtido=$dCalculation"
    Write-Host "      audit_event esperado=$eAudit obtido=$dAudit"

    $mudou = ($dScenario -ne $eScenario) -or ($dCalculation -ne $eCalculation) -or ($dAudit -ne $eAudit)
    if ($mudou) {
        Write-Host "      FALHA: banco original mudou" -ForegroundColor Red
        $codigoFinal = 1
    } else {
        Write-Host "      OK - banco original intacto" -ForegroundColor Green
        $codigoFinal = $codigoE2E
    }
}
catch {
    Write-Host ""
    Write-Host "ERRO: $_" -ForegroundColor Red
    $codigoFinal = 1
}
finally {
    Write-Host ""
    Write-Host "encerrando servidores de teste ..."
    if ($procFrontend) {
        Get-CimInstance Win32_Process -Filter "Name='node.exe'" -ErrorAction SilentlyContinue |
            Where-Object { $_.CommandLine -match "port $PortaFrontend" } |
            ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    }
    if ($procBackend) {
        Stop-Process -Id $procBackend.Id -Force -ErrorAction SilentlyContinue
    }
}

exit $codigoFinal
