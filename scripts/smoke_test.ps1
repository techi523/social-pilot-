# End-to-end smoke test for the running SocialPilot AI system.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File scripts\smoke_test.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\smoke_test.ps1 -ApiBase http://127.0.0.1:8100 -WebBase http://127.0.0.1:3100
#
# What it does: preflight health checks, then a full user journey against the
# LIVE stack: register -> verify email (console backend token) -> login ->
# me -> create organization -> list pages -> meta integration status ->
# content generation (skipped honestly if AI is not configured) -> content
# list -> approvals pending -> publish history -> inbox conversations ->
# CORS preflight. Prints PASS/FAIL/SKIP per check and a summary; exit code 0
# only if nothing failed (skips are allowed, they mean a provider is simply
# not configured yet).

param(
    [string]$ApiBase = "http://127.0.0.1:8100",
    [string]$WebBase = "http://127.0.0.1:3100"
)

$script:pass = 0
$script:fail = 0
$script:skip = 0
$script:failures = New-Object System.Collections.Generic.List[string]

function Report {
    param([string]$Name, [string]$Outcome, [string]$Detail = "")
    switch ($Outcome) {
        "PASS" { $script:pass++; Write-Host ("  PASS  " + $Name) -ForegroundColor Green }
        "FAIL" { $script:fail++; $script:failures.Add("$Name :: $Detail"); Write-Host ("  FAIL  " + $Name + "  -> " + $Detail) -ForegroundColor Red }
        "SKIP" { $script:skip++; Write-Host ("  SKIP  " + $Name + "  -> " + $Detail) -ForegroundColor Yellow }
    }
}

# Invoke-Api returns @{ status = <int>; body = <raw string>; headers = <hashtable> }
# and never throws for HTTP error statuses.
function Invoke-Api {
    param(
        [string]$Method = "GET",
        [string]$Path,
        [string]$Json,
        [hashtable]$Headers = @{},
        [int]$TimeoutSec = 30
    )
    $uri = $ApiBase + $Path
    $headers."User-Agent" = "SocialPilot-SmokeTest/1.0"
    try {
        if ($Json) {
            $r = Invoke-WebRequest -UseBasicParsing -Uri $uri -Method $Method -ContentType "application/json" -Body $Json -Headers $headers -TimeoutSec $TimeoutSec
        } else {
            $r = Invoke-WebRequest -UseBasicParsing -Uri $uri -Method $Method -Headers $headers -TimeoutSec $TimeoutSec
        }
        return @{ status = [int]$r.StatusCode; body = $r.Content; headers = $r.Headers }
    } catch {
        $resp = $_.Exception.Response
        if ($null -ne $resp) {
            $code = [int]$resp.StatusCode
            $bodyText = ""
            try {
                $sr = New-Object System.IO.StreamReader($resp.GetResponseStream())
                $bodyText = $sr.ReadToEnd()
            } catch { }
            return @{ status = $code; body = $bodyText; headers = $resp.Headers }
        }
        return @{ status = -1; body = $_.Exception.Message; headers = @{} }
    }
}

function Get-JsonProperty {
    param([string]$Json, [string]$Property)
    $m = [regex]::Match($Json, '"' + $Property + '"\s*:\s*"([^"]*)"')
    if ($m.Success) { return $m.Groups[1].Value }
    $m2 = [regex]::Match($Json, '"' + $Property + '"\s*:\s*([0-9truefalse]+)')
    if ($m2.Success) { return $m2.Groups[1].Value }
    return $null
}

Write-Host ""
Write-Host "SocialPilot AI smoke test" -ForegroundColor Cyan
Write-Host ("  API: " + $ApiBase)
Write-Host ("  Web: " + $WebBase)
Write-Host ""

# ---------------------------------------------------------------------------
Write-Host "[1] Preflight" -ForegroundColor Cyan

$r = Invoke-Api -Path "/health"
if ($r.status -eq 200) { Report "backend /health" PASS } else { Report "backend /health" FAIL ("status " + $r.status + " " + $r.body) }

$r = Invoke-Api -Path "/ready"
if ($r.status -eq 200) { Report "backend /ready" PASS } else { Report "backend /ready" FAIL ("status " + $r.status + " " + $r.body) }

foreach ($route in @("/", "/login", "/register", "/workspace")) {
    try {
        $wr = Invoke-WebRequest -UseBasicParsing -Uri ($WebBase + $route) -TimeoutSec 30
        if ($wr.StatusCode -eq 200) { Report ("web " + $route) PASS } else { Report ("web " + $route) FAIL ("status " + $wr.StatusCode) }
    } catch {
        Report ("web " + $route) FAIL $_.Exception.Message
    }
}

# ---------------------------------------------------------------------------
Write-Host ""
Write-Host "[2] Account journey (register / verify / login)" -ForegroundColor Cyan

$stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddHHmmss")
$rand = Get-Random -Maximum 99999
$email = "smoke-$stamp-$rand@example.com"
$password = "SmokeTest123!"
$fullName = "Smoke Tester"

$r = Invoke-Api -Method POST -Path "/api/v1/auth/register" -Json (@{ email = $email; password = $password; full_name = $fullName } | ConvertTo-Json -Compress)
if ($r.status -ge 200 -and $r.status -lt 300) { Report "register" PASS } else { Report "register" FAIL ("status " + $r.status + " " + $r.body) }

# The dev email backend prints the verification link to the api logs.
Start-Sleep -Seconds 2
$logs = docker compose logs api --tail 120 2>$null
$tokenMatch = [regex]::Match(($logs -join "`n"), "verify-email\?token=([A-Za-z0-9_\-]+)")
$verifyToken = $null
if ($tokenMatch.Success) { $verifyToken = $tokenMatch.Groups[1].Value }

if ($verifyToken) {
    $r = Invoke-Api -Method POST -Path "/api/v1/auth/verify-email" -Json (@{ token = $verifyToken } | ConvertTo-Json -Compress)
    if ($r.status -eq 200) { Report "verify email" PASS } else { Report "verify email" FAIL ("status " + $r.status + " " + $r.body) }
} else {
    Report "verify email" FAIL "no verification token found in docker compose logs api"
}

$r = Invoke-Api -Method POST -Path "/api/v1/auth/login" -Json (@{ email = $email; password = $password } | ConvertTo-Json -Compress)
$accessToken = $null
if ($r.status -eq 200) {
    $accessToken = Get-JsonProperty -Json $r.body -Property "access_token"
    if (-not $accessToken) { $accessToken = Get-JsonProperty -Json $r.body -Property "access" }
}
if ($accessToken) { Report "login" PASS } else { Report "login" FAIL ("status " + $r.status + " " + $r.body) }

if (-not $accessToken) {
    Write-Host ""
    Write-Host "Cannot continue the authenticated journey without a token." -ForegroundColor Red
    Write-Host ("PASS: " + $script:pass + "  FAIL: " + $script:fail + "  SKIP: " + $script:skip)
    exit 1
}

$authHeaders = @{ Authorization = "Bearer " + $accessToken }

# ---------------------------------------------------------------------------
Write-Host ""
Write-Host "[3] Workspace setup" -ForegroundColor Cyan

$r = Invoke-Api -Path "/api/v1/auth/me" -Headers $authHeaders
if ($r.status -eq 200 -and $r.body -match "memberships") { Report "auth /me" PASS } else { Report "auth /me" FAIL ("status " + $r.status + " " + $r.body) }

$orgName = "Smoke Org $stamp-$rand"
$r = Invoke-Api -Method POST -Path "/api/v1/organizations" -Json (@{ name = $orgName } | ConvertTo-Json -Compress) -Headers $authHeaders
$orgId = $null
if ($r.status -ge 200 -and $r.status -lt 300) {
    $orgId = Get-JsonProperty -Json $r.body -Property "id"
}
if ($orgId) { Report "create organization" PASS } else { Report "create organization" FAIL ("status " + $r.status + " " + $r.body) }

if (-not $orgId) {
    Write-Host ""
    Write-Host "Cannot continue without an organization." -ForegroundColor Red
    Write-Host ("PASS: " + $script:pass + "  FAIL: " + $script:fail + "  SKIP: " + $script:skip)
    exit 1
}

$orgHeaders = @{ Authorization = "Bearer " + $accessToken; "X-Organization-Id" = $orgId }

$r = Invoke-Api -Path "/api/v1/pages" -Headers $orgHeaders
if ($r.status -eq 200) { Report "list pages" PASS } else { Report "list pages" FAIL ("status " + $r.status + " " + $r.body) }

$r = Invoke-Api -Path "/api/v1/integrations/meta/status" -Headers $orgHeaders
if ($r.status -eq 200) {
    $configured = Get-JsonProperty -Json $r.body -Property "configured"
    if ($configured -eq "false") { Report "meta integration status" SKIP "Meta not configured yet (expected until META_APP_ID/SECRET are set)" }
    else { Report "meta integration status" PASS "configured=$configured" }
} else { Report "meta integration status" FAIL ("status " + $r.status + " " + $r.body) }

# ---------------------------------------------------------------------------
Write-Host ""
Write-Host "[4] Content studio" -ForegroundColor Cyan

$topic = "Our $stamp smoke-test launch update"
$r = Invoke-Api -Method POST -Path "/api/v1/content/generate" -Json (@{ topic = $topic } | ConvertTo-Json -Compress) -Headers $orgHeaders
if ($r.status -ge 200 -and $r.status -lt 300) {
    Report "content generate" PASS
} elseif ($r.status -eq 503) {
    Report "content generate" SKIP "AI provider not configured (503 honest failure, expected until AI_API_KEY is set)"
} else {
    Report "content generate" FAIL ("status " + $r.status + " " + $r.body)
}

$r = Invoke-Api -Path "/api/v1/content" -Headers $orgHeaders
if ($r.status -eq 200) { Report "list content" PASS } else { Report "list content" FAIL ("status " + $r.status + " " + $r.body) }

# ---------------------------------------------------------------------------
Write-Host ""
Write-Host "[5] Approvals / publishing / inbox" -ForegroundColor Cyan

$r = Invoke-Api -Path "/api/v1/approvals/pending?limit=5" -Headers $orgHeaders
if ($r.status -eq 200) { Report "approvals pending" PASS } else { Report "approvals pending" FAIL ("status " + $r.status + " " + $r.body) }

$r = Invoke-Api -Path "/api/v1/publish/history" -Headers $orgHeaders
if ($r.status -eq 200) { Report "publish history" PASS } else { Report "publish history" FAIL ("status " + $r.status + " " + $r.body) }

$r = Invoke-Api -Path "/api/v1/inbox/conversations" -Headers $orgHeaders
if ($r.status -eq 200) { Report "inbox conversations" PASS } else { Report "inbox conversations" FAIL ("status " + $r.status + " " + $r.body) }

# ---------------------------------------------------------------------------
Write-Host ""
Write-Host "[6] CORS (browser-simulating preflight)" -ForegroundColor Cyan

try {
    $preflight = Invoke-WebRequest -UseBasicParsing -Uri ($ApiBase + "/api/v1/auth/login") -Method Options `
        -Headers @{ Origin = $WebBase; "Access-Control-Request-Method" = "POST"; "Access-Control-Request-Headers" = "content-type,authorization" } `
        -TimeoutSec 20
    $allow = $preflight.Headers["Access-Control-Allow-Origin"]
    if ($preflight.StatusCode -eq 200 -and $allow) { Report "CORS preflight" PASS ("allow-origin: " + $allow) }
    else { Report "CORS preflight" FAIL ("status " + $preflight.StatusCode) }
} catch {
    Report "CORS preflight" FAIL $_.Exception.Message
}

# ---------------------------------------------------------------------------
Write-Host ""
Write-Host ("PASS: " + $script:pass + "  FAIL: " + $script:fail + "  SKIP: " + $script:skip) -ForegroundColor $(if ($script:fail -gt 0) { "Red" } else { "Green" })
if ($script:fail -gt 0) {
    Write-Host "Failures:" -ForegroundColor Red
    foreach ($f in $script:failures) { Write-Host ("  - " + $f) -ForegroundColor Red }
    exit 1
}
Write-Host "Smoke test completed successfully." -ForegroundColor Green
exit 0
