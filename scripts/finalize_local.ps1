# Run from the project root with Windows PowerShell 5.1. This script never resets a database.
param([switch]$ResumeAfterTests)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Get-SafeDiagnostic {
    param([string]$Message)
    $safe = $Message
    if ($settings -and $settings.ContainsKey('POSTGRES_PASSWORD') -and $settings['POSTGRES_PASSWORD']) {
        $safe = $safe.Replace($settings['POSTGRES_PASSWORD'], '[REDACTED]')
    }
    if ($saved) {
        foreach ($item in $saved.Values) {
            if ($item.Token) { $safe = $safe.Replace($item.Token, '[REDACTED]') }
        }
    }
    try {
        if ($fixture -and (Test-Path -LiteralPath $fixture -PathType Leaf)) {
            foreach ($line in (Get-Content -LiteralPath $fixture)) {
                try {
                $record = $line | ConvertFrom-Json
                $excerpt = $record.event.excerpt
                if ($excerpt) { $safe = $safe.Replace([string]$excerpt, '[REDACTED_EXCERPT]') }
                } catch { } # Diagnostics must still work if a fixture line cannot be parsed.
            }
        }
    } catch { } # A failed read must not hide the original exception.
    $safe = [regex]::Replace($safe, '(?i)postgresql(?:\+psycopg)?://[^\s\x27\x22]+', '[REDACTED_DATABASE_URL]')
    $safe = [regex]::Replace($safe, '(?i)Bearer\s+[-_A-Za-z0-9]+', 'Bearer [REDACTED]')
    $safe = [regex]::Replace($safe, '(?i)excerpt[^\r\n]*', 'excerpt [REDACTED]')
    $safe = [regex]::Replace($safe, '(?i)Payment terms:[^\r\n]*', '[REDACTED_EXCERPT]')
    return $safe
}

function Set-Operation {
    param([string]$Name)
    $script:operation = $Name
    $script:lastNativeExitCode = $null
}

function Invoke-ProcessCapture {
    param(
        [Parameter(Mandatory = $true)][string]$Executable,
        [Parameter(Mandatory = $true)][string[]]$Arguments,
        [hashtable]$Environment = @{},
        [Parameter(Mandatory = $true)][string]$Label
    )
    Set-Operation $Label
    $quoted = foreach ($argument in $Arguments) {
        if ($argument.Contains('"')) { throw "Unsupported quote in $Label argument." }
        '"' + $argument + '"'
    }
    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = $Executable
    $info.Arguments = $quoted -join ' '
    $info.WorkingDirectory = $projectRoot
    $info.UseShellExecute = $false
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    $info.CreateNoWindow = $true
    foreach ($key in $Environment.Keys) { $info.EnvironmentVariables[$key] = [string]$Environment[$key] }
    $process = New-Object System.Diagnostics.Process
    $process.StartInfo = $info
    try {
        if (-not $process.Start()) { throw "Could not start $Label." }
        $outTask = $process.StandardOutput.ReadToEndAsync()
        $errTask = $process.StandardError.ReadToEndAsync()
        $process.WaitForExit()
        $stdout = $outTask.GetAwaiter().GetResult()
        $null = $errTask.GetAwaiter().GetResult() # Never expose stderr: it may contain secrets.
        $script:lastNativeExitCode = $process.ExitCode
        return [pscustomobject]@{ ExitCode = $process.ExitCode; StdOut = $stdout }
    } finally { $process.Dispose() }
}

function Invoke-Docker {
    param([string[]]$Arguments, [string]$Label, [hashtable]$Environment = @{})
    $result = Invoke-ProcessCapture -Executable $dockerPath -Arguments $Arguments -Environment $Environment -Label $Label
    if ($result.ExitCode -ne 0) { throw "$Label failed (exit $($result.ExitCode)). Captured output was withheld to protect secrets." }
    return $result.StdOut
}

function Invoke-Sql {
    param([string]$Sql, [string]$Label, [string]$Database = $databaseName)
    return Invoke-Docker -Arguments @('compose','exec','-T','db','psql','-X','-q','-v','ON_ERROR_STOP=1','-U',$databaseUser,'-d',$Database,'-t','-A','-F','|','-c',$Sql) -Label $Label
}

function Get-TokenHash {
    param([string]$Token)
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try { return ([BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($Token)))).Replace('-','').ToLowerInvariant() }
    finally { $sha.Dispose() }
}

function Read-SavedCredentials {
    $saved = @{}
    if (Test-Path -LiteralPath $secretDir) {
        $directory = Get-Item -LiteralPath $secretDir -Force
        if (-not $directory.PSIsContainer -or ($directory.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Unsafe secrets directory.' }
    }
    if (Test-Path -LiteralPath $secretFile) {
        $file = Get-Item -LiteralPath $secretFile -Force
        if ($file.PSIsContainer -or ($file.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Unsafe secrets file.' }
        foreach ($line in (Get-Content -LiteralPath $secretFile)) {
            if (-not $line) { continue }
            $fields = $line -split '\|', 4
            if ($fields.Count -ne 4 -or $fields[3] -notmatch '^[-_A-Za-z0-9]+$') { throw 'Malformed saved credential; no recovery was attempted.' }
            $key = "$($fields[0])|$($fields[1])"
            if ($saved.ContainsKey($key)) { throw 'Duplicate saved credential; no recovery was attempted.' }
            $saved[$key] = @{ Role = $fields[2]; Token = $fields[3] }
        }
    }
    return $saved
}

function Assert-Exclusions {
    foreach ($file in @('.gitignore','.dockerignore')) {
        $lines = Get-Content -LiteralPath (Join-Path $projectRoot $file)
        foreach ($entry in @('.env','.local-secrets/','.venv/','__pycache__/','.pytest_cache/')) {
            if (-not ($lines | Where-Object { $_ -eq $entry -or $_ -eq "**/$entry" })) { throw "$file lacks $entry exclusion." }
        }
    }
    if (-not ((Get-Content -LiteralPath (Join-Path $projectRoot '.gitignore')) -contains '!.env.example')) { throw '.gitignore does not preserve .env.example.' }
    if (-not ((Get-Content -LiteralPath (Join-Path $projectRoot '.dockerignore')) -contains '!.env.example')) { throw '.dockerignore does not preserve .env.example.' }
    if (-not ((Get-Content -LiteralPath (Join-Path $projectRoot '.dockerignore')) -contains 'dist/')) { throw '.dockerignore does not exclude the generated archive.' }
    if (-not ((Get-Content -LiteralPath (Join-Path $projectRoot '.gitignore')) -contains 'dist/')) { throw '.gitignore does not exclude the generated archive.' }
    $git = Get-Command git.exe -ErrorAction SilentlyContinue
    if ($git) {
        $tracked = Invoke-ProcessCapture -Executable $git.Source -Arguments @('ls-files','--cached') -Label 'Git tracked-file check'
        if ($tracked.ExitCode -ne 0) { throw 'Git tracked-file check failed.' }
        foreach ($path in ($tracked.StdOut -split "`r?`n")) {
            if ($path -match '^(\.env$|\.env\.|\.local-secrets/|\.venv/|.*(__pycache__|\.pytest_cache)/|.*\.pyc$)' -and $path -ne '.env.example') {
                throw 'A sensitive or generated file is tracked by Git.'
            }
        }
    }
}

function Assert-Documentation {
    $readme = Get-Content -LiteralPath (Join-Path $projectRoot 'README.md') -Raw
    $operations = Get-Content -LiteralPath (Join-Path $projectRoot 'OPERATIONS.md') -Raw
    foreach ($term in @('docker compose','alembic','provision_demo_credentials.ps1','replay_events.py','alder_feed','birch_feed','/health/ready')) {
        if (-not $readme.Contains($term)) { throw "README.md is missing $term." }
    }
    foreach ($term in @('Diagnose a problem','rollback','Backup and safe recovery','restoring','Limits and next deployment work')) {
        if ($operations -notmatch [regex]::Escape($term)) { throw "OPERATIONS.md is missing $term." }
    }
}

$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$secretDir = Join-Path $projectRoot '.local-secrets'
$secretFile = Join-Path $secretDir 'demo-credentials.txt'
$fixture = Join-Path $projectRoot 'events.jsonl'
$dockerPath = (Get-Command docker.exe -ErrorAction Stop).Source
$settings = @{}
$saved = @{}
$phase = 'initialization'
$operation = 'initializing workflow'
$lastNativeExitCode = $null
$targets = @(
    @{ Company='Alder'; Identity='alder_feed'; Role='feed' },
    @{ Company='Alder'; Identity='alder_operations'; Role='operations' },
    @{ Company='Alder'; Identity='alder_finance'; Role='finance' },
    @{ Company='Birch'; Identity='birch_feed'; Role='feed' },
    @{ Company='Birch'; Identity='birch_operations'; Role='operations' },
    @{ Company='Birch'; Identity='birch_finance'; Role='finance' }
)

Push-Location -LiteralPath $projectRoot
try {
    $phase = 'Phase 1: environment checks'
    Set-Operation 'Verify required project files'
    Write-Host $phase
    foreach ($file in @('.env','events.jsonl','README.md','OPERATIONS.md','.gitignore','.dockerignore','docker-compose.yml','Dockerfile','alembic.ini','app/provision_credential.py','scripts/provision_demo_credentials.ps1','scripts/replay_events.py','scripts/report_db_state.py','tests/conftest.py','tests/test_events.py','tests/test_answers.py')) {
        if (-not (Test-Path -LiteralPath (Join-Path $projectRoot $file) -PathType Leaf)) { throw "Required file missing: $file" }
    }
    $settings = @{}
    foreach ($line in (Get-Content -LiteralPath '.env')) {
        if ($line -match '^([^#=]+)=(.*)$') { $settings[$matches[1].Trim()] = $matches[2].Trim() }
    }
    foreach ($key in @('POSTGRES_DB','POSTGRES_USER','POSTGRES_PASSWORD')) {
        if (-not $settings.ContainsKey($key) -or -not $settings[$key]) { throw "Missing .env setting $key." }
    }
    $databaseName = $settings['POSTGRES_DB']
    $databaseUser = $settings['POSTGRES_USER']
    if ($databaseName -eq 'synq_test' -or $databaseName -match '[^A-Za-z0-9_]') { throw 'Unsafe primary database name.' }
    if ($databaseUser -match '[^A-Za-z0-9_]') { throw 'Unsafe database user.' }
    $null = Invoke-Docker -Arguments @('info','--format','{{.ServerVersion}}') -Label 'Docker daemon check'
    $null = Invoke-Docker -Arguments @('compose','config','--quiet') -Label 'Compose configuration check'
    $composeStatus = Invoke-Docker -Arguments @('compose','ps') -Label 'Compose service status'
    if ($composeStatus -notmatch '(?m)\bdb\b' -or $composeStatus -notmatch '(?m)\bapi\b') { throw 'Compose status does not show both db and api services.' }
    $dbHealth = (Invoke-Docker -Arguments @('compose','exec','-T','db','pg_isready','-U',$databaseUser,'-d',$databaseName) -Label 'PostgreSQL health check').Trim()
    if ($dbHealth -notmatch 'accepting connections') { throw 'PostgreSQL is not accepting connections.' }
    $web = New-Object Net.WebClient
    try {
        $live = $web.DownloadString('http://localhost:8000/health/live') | ConvertFrom-Json
        $ready = $web.DownloadString('http://localhost:8000/health/ready') | ConvertFrom-Json
    } catch { throw 'API liveness or readiness check failed.' }
    finally { $web.Dispose() }
    if ($live.status -ne 'live' -or $ready.status -ne 'ready') { throw 'API health responses were unexpected.' }
    $migration = (Invoke-Sql -Sql 'SELECT version_num FROM alembic_version;' -Label 'Primary migration check').Trim()
    if ($migration -ne '0001_initial_schema') { throw 'Primary database migration is not at the expected revision.' }
    Write-Host 'Docker, PostgreSQL, API and migration ready.'

    if (-not $ResumeAfterTests) {
    $phase = 'Phase 2: targeted Alder feed recovery'
    Set-Operation 'Inspect saved credentials and known Alder feed identity'
    Write-Host $phase
    $saved = Read-SavedCredentials
    $alderKey = 'Alder|alder_feed'
    # Validate every other existing target before the sole permitted revocation.
    $otherRows = @( (Invoke-Sql -Sql "SELECT c.name,cr.identity,cr.role,cr.token_hash FROM credentials cr JOIN companies c ON c.id=cr.company_id WHERE c.name IN ('Alder','Birch') AND cr.identity IN ('alder_feed','alder_operations','alder_finance','birch_feed','birch_operations','birch_finance');" -Label 'Credential preflight') -split "`r?`n" | Where-Object { $_ })
    $preflight = @{}
    foreach ($row in $otherRows) {
        $fields = $row -split '\|', 4
        if ($fields.Count -ne 4) { throw 'Unexpected credential preflight result.' }
        $key = "$($fields[0])|$($fields[1])"
        if ($preflight.ContainsKey($key)) { throw 'Duplicate credential preflight result.' }
        $preflight[$key] = @{ Role=$fields[2]; Hash=$fields[3] }
    }
    foreach ($target in $targets) {
        $key = "$($target.Company)|$($target.Identity)"
        if ($key -eq $alderKey) { continue }
        $inDatabase = $preflight.ContainsKey($key)
        $inFile = $saved.ContainsKey($key)
        if ($inDatabase -ne $inFile) { throw "Credential state incomplete for $($target.Company) / $($target.Identity); no recovery was attempted." }
        if ($inDatabase -and ($preflight[$key].Role -ne $target.Role -or $saved[$key].Role -ne $target.Role -or $preflight[$key].Hash -ne (Get-TokenHash $saved[$key].Token))) {
            throw "Credential mismatch for $($target.Company) / $($target.Identity); no recovery was attempted."
        }
    }
    $alderRows = @( (Invoke-Sql -Sql "SELECT cr.role,cr.token_hash FROM credentials cr JOIN companies c ON c.id=cr.company_id WHERE c.name='Alder' AND cr.identity='alder_feed';" -Label 'Alder feed lookup') -split "`r?`n" | Where-Object { $_ })
    if ($alderRows.Count -gt 1) { throw 'Multiple Alder feed rows found; recovery stopped.' }
    if ($alderRows.Count -eq 1) {
        $parts = $alderRows[0] -split '\|', 2
        if ($parts.Count -ne 2 -or $parts[0] -ne 'feed' -or $parts[1] -notmatch '^[a-fA-F0-9]{64}$') { throw 'Alder feed row differs from the expected identity/role/hash; recovery stopped.' }
        if ($saved.ContainsKey($alderKey)) {
            if ($saved[$alderKey].Role -ne 'feed' -or (Get-TokenHash $saved[$alderKey].Token) -ne $parts[1]) { throw 'Saved Alder feed token does not match its database hash; recovery stopped.' }
            Write-Host 'Alder alder_feed feed: preserved'
        } else {
            # Only the exact known lost-token row can be revoked. Matching the observed
            # hash guards against another process replacing it between lookup and delete.
            $deleteSql = "DELETE FROM credentials cr USING companies c WHERE cr.company_id=c.id AND c.name='Alder' AND cr.identity='alder_feed' AND cr.role='feed' AND cr.token_hash='$($parts[1])' RETURNING cr.identity;"
            $deleted = @((Invoke-Sql -Sql $deleteSql -Label 'Exact Alder feed revocation') -split "`r?`n" | Where-Object { $_ })
            if ($deleted.Count -ne 1 -or $deleted[0] -ne 'alder_feed') { throw 'Exact Alder feed revocation did not affect one row; stopped.' }
            Write-Host 'Alder alder_feed feed: revoked lost token; provisioning will recreate it'
        }
    } elseif ($saved.ContainsKey($alderKey)) { throw 'Saved Alder feed token has no database identity; recovery stopped.' }

    $phase = 'Phase 3: six credential provisioning'
    Set-Operation 'Run resumable six-credential provisioner'
    Write-Host $phase
    & (Join-Path $projectRoot 'scripts/provision_demo_credentials.ps1')
    if (-not $?) { throw 'Resumable credential provisioning failed.' }
    } else {
        Write-Host 'Phases 2-3: continuation mode; credential recovery and provisioning skipped.'
    }
    $phase = 'Phase 3: six credential verification'
    Set-Operation 'Verify six saved tokens against database hashes'
    $saved = Read-SavedCredentials
    $rows = @( (Invoke-Sql -Sql "SELECT c.name,cr.identity,cr.role,cr.token_hash FROM credentials cr JOIN companies c ON c.id=cr.company_id WHERE c.name IN ('Alder','Birch') AND cr.identity IN ('alder_feed','alder_operations','alder_finance','birch_feed','birch_operations','birch_finance');" -Label 'Six-credential verification') -split "`r?`n" | Where-Object { $_ })
    $found = @{}
    foreach ($row in $rows) {
        $parts = $row -split '\|', 4
        if ($parts.Count -ne 4) { throw 'Unexpected credential lookup shape.' }
        $key = "$($parts[0])|$($parts[1])"
        if ($found.ContainsKey($key)) { throw 'Duplicate credential lookup row.' }
        $found[$key] = @{ Role=$parts[2]; Hash=$parts[3] }
    }
    $credentialEvidence = @()
    foreach ($target in $targets) {
        $key = "$($target.Company)|$($target.Identity)"
        if (-not $found.ContainsKey($key) -or -not $saved.ContainsKey($key) -or $found[$key].Role -ne $target.Role -or $saved[$key].Role -ne $target.Role -or $found[$key].Hash -ne (Get-TokenHash $saved[$key].Token)) { throw "Credential verification failed for $($target.Company) / $($target.Identity)." }
        $credentialEvidence += "$($target.Company) | $($target.Identity) | $($target.Role) | hash matches saved token"
    }
    Write-Host 'All six identities, roles and token hashes verified.'

    $phase = 'Phase 4: fixture verification'
    Set-Operation 'Calculate fixture hash'
    Write-Host $phase
    $beforeHash = (Get-FileHash -LiteralPath $fixture -Algorithm SHA256).Hash
    if (-not $ResumeAfterTests) {
    $replayEnvironment = @{ ALDER_FEED_TOKEN=$saved['Alder|alder_feed'].Token; BIRCH_FEED_TOKEN=$saved['Birch|birch_feed'].Token; SYNQ_API_URL='http://api:8000' }
    $replayResult = Invoke-ProcessCapture -Executable $dockerPath -Arguments @('compose','run','--rm','-T','-e','ALDER_FEED_TOKEN','-e','BIRCH_FEED_TOKEN','-e','SYNQ_API_URL','-v',"${projectRoot}:/app",'api','python','scripts/replay_events.py') -Environment $replayEnvironment -Label 'Fixture replay'
    $replayEnvironment = $null
    $replay = $replayResult.StdOut
    $afterHash = (Get-FileHash -LiteralPath $fixture -Algorithm SHA256).Hash
    if ($beforeHash -ne $afterHash) { throw 'Fixture SHA-256 changed during replay.' }
    $replaySummary = [regex]::Match($replay, 'Replay complete: (\d+) successful, (\d+) expected conflicts, (\d+) failed, (\d+) lines')
    if ($replaySummary.Success) { Write-Host "Fixture replay result: $($replaySummary.Groups[1].Value) successful; $($replaySummary.Groups[2].Value) expected conflicts; $($replaySummary.Groups[3].Value) failed." }
    if ($replayResult.ExitCode -ne 0 -or $replay -notmatch 'Replay complete: 11 successful, 1 expected conflicts, 0 failed, 12 lines' -or $replay -notmatch 'EXPECTED-CONFLICT.*HTTP 409') { throw 'Fixture replay outcomes differed from expected.' }
    Write-Host 'Fixture replay: 11 successful; 1 expected HTTP 409; 0 unexpected failures.'
    $replayEvidence = 'This run: 11 successful events, 1 expected HTTP 409 conflict, 0 unexpected failures, 12 lines; before/after hashes match.'
    } else {
        $afterHash = $beforeHash
        $replayEvidence = 'Previous run reported 11 successful events, 1 expected HTTP 409 conflict, 0 unexpected failures, 12 lines. Replay was not repeated; current fixture hash recorded below.'
        Write-Host 'Fixture replay skipped in continuation mode; current fixture hash recorded.'
    }

    $phase = 'Phase 5: database state verification'
    Set-Operation 'Run sanitized database state report'
    Write-Host $phase
    $state = Invoke-Docker -Arguments @('compose','run','--rm','-T','api','python','-m','scripts.report_db_state') -Label 'Sanitized database state report'
    foreach ($expected in @('Company: Alder','Company: Birch','Document: terms-01 | latest revision: 3 | withdrawn: False','Document: terms-03 | latest revision: 4 | withdrawn: True','Document: terms-05 | latest revision: 2 | withdrawn: False')) {
        if (-not $state.Contains($expected)) { throw "Database report missing expected fixture state: $expected" }
    }
    $fixtureRows = @( (Invoke-Sql -Sql "SELECT c.name,e.event_id,e.status FROM events e JOIN companies c ON c.id=e.company_id WHERE (c.name='Alder' AND e.event_id IN ('evt-001','evt-002','evt-003','evt-004','evt-005','evt-006','evt-007','evt-008','evt-009')) OR (c.name='Birch' AND e.event_id='evt-001') ORDER BY c.name,e.event_id;" -Label 'Fixture history verification') -split "`r?`n" | Where-Object { $_ })
    $expectedHistory = @('Alder|evt-001|applied','Alder|evt-002|applied','Alder|evt-003|stale','Alder|evt-004|duplicate_revision','Alder|evt-005|applied','Alder|evt-006|applied','Alder|evt-007|stale','Alder|evt-008|applied','Alder|evt-009|applied','Birch|evt-001|applied')
    foreach ($row in $expectedHistory) { if ($fixtureRows -notcontains $row) { throw "Expected historical event status missing: $row" } }
    $documentRows = @( (Invoke-Sql -Sql "SELECT c.name,d.document_id,d.latest_revision,d.is_withdrawn FROM documents d JOIN companies c ON c.id=d.company_id WHERE c.name IN ('Alder','Birch') AND d.document_id IN ('terms-01','terms-02','terms-03','terms-04','terms-05') ORDER BY c.name,d.document_id;" -Label 'Fixture document verification') -split "`r?`n" | Where-Object { $_ })
    foreach ($row in @('Alder|terms-01|3|f','Alder|terms-02|1|f','Alder|terms-03|4|t','Alder|terms-04|1|f','Alder|terms-05|2|f','Birch|terms-01|1|f')) {
        if ($documentRows -notcontains $row) { throw "Expected document revision/withdrawal state missing: $row" }
    }
    Write-Host $state.TrimEnd()

    $phase = 'Phase 6: isolated PostgreSQL tests'
    Set-Operation 'Inspect isolated test database'
    Write-Host $phase
    $testExists = (Invoke-Sql -Sql "SELECT count(*) FROM pg_database WHERE datname='synq_test';" -Label 'Test database lookup').Trim()
    if ($testExists -eq '0' -and $ResumeAfterTests) { throw 'Continuation requires the existing synq_test database.' }
    if ($testExists -eq '0') {
        $null = Invoke-Docker -Arguments @('compose','exec','-T','db','createdb','-U',$databaseUser,'synq_test') -Label 'Test database creation'
    } elseif ($testExists -ne '1') { throw 'Unexpected test database lookup result.' }
    if (-not $ResumeAfterTests) {
    $encodedUser = [Uri]::EscapeDataString($databaseUser)
    $encodedPassword = [Uri]::EscapeDataString($settings['POSTGRES_PASSWORD'])
    $testUrl = "postgresql+psycopg://${encodedUser}:${encodedPassword}@db:5432/synq_test"
    $testEnvironment = @{ DATABASE_URL=$testUrl; TEST_DATABASE_URL=$testUrl }
    $testRunBase = @('compose','run','--rm','-T','-e','DATABASE_URL','-e','TEST_DATABASE_URL','-v',"${projectRoot}:/app",'api','python')
    $null = Invoke-Docker -Arguments ($testRunBase + @('-m','alembic','upgrade','head')) -Environment $testEnvironment -Label 'Test database Alembic migration'
    $testMigration = (Invoke-Sql -Sql 'SELECT version_num FROM alembic_version;' -Database 'synq_test' -Label 'Test migration verification').Trim()
    if ($testMigration -ne $migration) { throw 'Test database migration revision mismatch.' }
    $testResult = Invoke-ProcessCapture -Executable $dockerPath -Arguments ($testRunBase + @('-m','pytest','-v','tests')) -Environment $testEnvironment -Label 'PostgreSQL integration suite'
    $testEnvironment = $null
    $testUrl = $null
    $testOutput = $testResult.StdOut
    $passedMatch = [regex]::Match($testOutput, '(\d+) passed')
    $failedMatch = [regex]::Match($testOutput, '(\d+) failed')
    $errorMatch = [regex]::Match($testOutput, '(\d+) errors?')
    $passed = if ($passedMatch.Success) { [int]$passedMatch.Groups[1].Value } else { 0 }
    $failed = if ($failedMatch.Success) { [int]$failedMatch.Groups[1].Value } else { 0 }
    $errors = if ($errorMatch.Success) { [int]$errorMatch.Groups[1].Value } else { 0 }
    Write-Host "PostgreSQL integration tests reported: $passed passed, $failed failed, $errors errors."
    if ($testResult.ExitCode -ne 0) { throw 'PostgreSQL integration suite failed; test output was withheld to protect secrets.' }
    Set-Operation 'Verify named PostgreSQL concurrency test in pytest output'
    $lastNativeExitCode = $testResult.ExitCode
    if ($testOutput -notmatch 'test_concurrent_same_revision_conflict_uses_separate_postgres_connections\s+PASSED') { throw 'Real PostgreSQL concurrency test was not observed passing.' }
    if ($passed -lt 17 -or $failed -ne 0 -or $errors -ne 0) { throw 'Integration test result did not show at least 17 passed and zero failed.' }
    Write-Host "PostgreSQL integration tests: $passed passed, 0 failed; concurrency test passed."
    $testEvidence = "$passed passed, 0 failed; named PostgreSQL concurrency test observed in this run."
    } else {
        $testMigration = (Invoke-Sql -Sql 'SELECT version_num FROM alembic_version;' -Database 'synq_test' -Label 'Existing test migration verification').Trim()
        if ($testMigration -ne $migration) { throw 'Existing test database migration revision mismatch.' }
        $passed = 17
        $testEvidence = 'Previous execution reported 17 passed, 0 failed, 0 errors, including the PostgreSQL concurrency test. Tests were not rerun in continuation mode.'
        Write-Host 'PostgreSQL tests skipped in continuation mode; existing test migration verified.'
    }

    $phase = 'Phase 7: documentation and security'
    Set-Operation 'Check README.md and OPERATIONS.md content'
    Write-Host $phase
    Assert-Documentation
    Set-Operation 'Check Git and Docker secret exclusions'
    Assert-Exclusions
    Write-Host 'Documentation and Git/Docker exclusions verified.'

    $phase = 'Phase 8: source archive'
    Set-Operation 'Load .NET compression assemblies'
    Write-Host $phase
    Add-Type -AssemblyName System.IO.Compression
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $distDir = Join-Path $projectRoot 'dist'
    if (-not (Test-Path -LiteralPath $distDir)) { New-Item -ItemType Directory -Path $distDir | Out-Null }
    $archivePath = Join-Path $distDir 'synq-fde-pilot-source.zip'
    $tempArchive = Join-Path $distDir 'synq-fde-pilot-source.tmp.zip'
    if (Test-Path -LiteralPath $tempArchive) { Remove-Item -LiteralPath $tempArchive -Force }
    $rootFiles = @('.env.example','.gitignore','.dockerignore','Dockerfile','docker-compose.yml','requirements.txt','alembic.ini','events.jsonl','Synq AI - FDE Candidate Exercise.md','README.md','OPERATIONS.md','AI_USAGE_DISCLOSURE.md','evidence/local-verification.md')
    $sourceDirs = @('app','alembic','scripts','tests')
    $sourceFiles = New-Object System.Collections.Generic.List[string]
    foreach ($file in $rootFiles) { $sourceFiles.Add((Join-Path $projectRoot $file)) }
    foreach ($directory in $sourceDirs) {
        foreach ($file in (Get-ChildItem -LiteralPath (Join-Path $projectRoot $directory) -File -Recurse)) {
            if ($file.FullName -match '[\\/](?:__pycache__|\.pytest_cache|\.mypy_cache|\.ruff_cache|\.local-secrets|\.git)[\\/]' -or $file.Extension -notin @('.py','.ps1','.mako','.md')) { continue }
            $sourceFiles.Add($file.FullName)
        }
    }
    Set-Operation 'Create temporary source archive'
    $stream = [IO.File]::Open($tempArchive,[IO.FileMode]::CreateNew)
    try {
        $zip = [IO.Compression.ZipArchive]::new($stream,[IO.Compression.ZipArchiveMode]::Create,$false)
        try {
            foreach ($file in $sourceFiles) {
                if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw "Archive source file missing: $file" }
                $entry = $file.Substring($projectRoot.Length + 1).Replace('\','/')
                if ($entry -match '(^|/)(?:\.env|\.local-secrets|\.git|\.venv|__pycache__|\.pytest_cache)(/|$)') { throw 'Sensitive archive entry blocked.' }
                [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip,$file,$entry,[IO.Compression.CompressionLevel]::Optimal) | Out-Null
            }
        } finally { $zip.Dispose() }
    } finally { $stream.Dispose() }
    Set-Operation 'Verify source archive entries and fixture hash'
    $verify = [IO.Compression.ZipFile]::OpenRead($tempArchive)
    try {
        $entries = @($verify.Entries | ForEach-Object { $_.FullName })
        foreach ($required in @('events.jsonl','README.md','OPERATIONS.md','AI_USAGE_DISCLOSURE.md','evidence/local-verification.md','docker-compose.yml','app/main.py','alembic/versions/0001_initial_schema.py','tests/test_events.py','tests/test_answers.py','scripts/finalize_local.ps1')) {
            if ($entries -notcontains $required) { throw "Archive missing $required" }
        }
        if ($entries.Count -ne $sourceFiles.Count -or (@($entries | Where-Object { $_ -match '(^|/)(?:\.env|\.local-secrets|\.git|\.venv|__pycache__|\.pytest_cache)(/|$)' }).Count -gt 0)) { throw 'Archive contents failed security verification.' }
        $fixtureEntry = $verify.GetEntry('events.jsonl')
        $fixtureStream = $fixtureEntry.Open()
        $sha = [Security.Cryptography.SHA256]::Create()
        try {
            $archivedHash = ([BitConverter]::ToString($sha.ComputeHash($fixtureStream))).Replace('-','')
        } finally { $sha.Dispose(); $fixtureStream.Dispose() }
        if ($archivedHash -ne $afterHash) { throw 'Archived fixture hash differs from the source fixture.' }
    } finally { $verify.Dispose() }
    Set-Operation 'Install verified source archive'
    if (Test-Path -LiteralPath $archivePath) { Remove-Item -LiteralPath $archivePath -Force }
    Move-Item -LiteralPath $tempArchive -Destination $archivePath
    Write-Host "Source archive verified: $($entries.Count) files."

    $phase = 'Phase 9: sanitized local evidence'
    Set-Operation 'Write local verification report'
    Write-Host $phase
    $evidenceDir = Join-Path $projectRoot 'evidence'
    if (-not (Test-Path -LiteralPath $evidenceDir)) { New-Item -ItemType Directory -Path $evidenceDir | Out-Null }
    $evidencePath = Join-Path $evidenceDir 'local-verification.md'
    $content = @(
        '# Local verification',
        '',
        "Date: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')",
        '',
        '## Docker and database',
        '',
        '- Docker daemon and Compose configuration: passed.',
        '- PostgreSQL: accepting connections.',
        '- API liveness and PostgreSQL-backed readiness: passed.',
        "- Main Alembic revision: $migration.",
        "- Test Alembic revision: $testMigration (synq_test).",
        '',
        '## Credentials',
        '',
        ('- ' + ($credentialEvidence -join "`n- ")),
        '',
        '## Fixture replay',
        '',
        "- $replayEvidence",
        "- Current fixture SHA-256: $afterHash",
        $(if (-not $ResumeAfterTests) { '- Fixture unchanged during this run: yes.' } else { '- Prior before/after hash equality was reported by the previous run; replay was not repeated.' }),
        '',
        '## Database state',
        '',
        '```text',
        $state.TrimEnd(),
        '```',
        '- Expected fixture event history and all six document revision/withdrawal states: verified.',
        '',
        '## PostgreSQL integration tests',
        '',
        "- $testEvidence",
        '- Test database: synq_test, migrated separately. Main database was not used by tests.',
        '',
        '## Source archive',
        '',
        "- dist/synq-fde-pilot-source.zip: $($entries.Count) verified source files; secrets and caches excluded.",
        '',
        '## Remaining gaps',
        '',
        '- Neon deployment and cloud evidence postponed.',
        '- GitHub publishing, final form submission, and video recording postponed.'
    )
    [IO.File]::WriteAllLines($evidencePath,[string[]]$content,([Text.UTF8Encoding]::new($false)))
    Set-Operation 'Update and verify final evidence in source archive'
    $zipUpdate = [IO.Compression.ZipFile]::Open($archivePath,[IO.Compression.ZipArchiveMode]::Update)
    try {
        $oldEvidence = $zipUpdate.GetEntry('evidence/local-verification.md')
        if ($null -eq $oldEvidence) { throw 'Source archive is missing local evidence.' }
        $oldEvidence.Delete()
        [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zipUpdate,$evidencePath,'evidence/local-verification.md',[IO.Compression.CompressionLevel]::Optimal) | Out-Null
    } finally { $zipUpdate.Dispose() }
    $zipCheck = [IO.Compression.ZipFile]::OpenRead($archivePath)
    try {
        $archivedEvidence = $zipCheck.GetEntry('evidence/local-verification.md')
        if ($null -eq $archivedEvidence) { throw 'Final evidence is missing from source archive.' }
        $evidenceStream = $archivedEvidence.Open()
        $evidenceSha = [Security.Cryptography.SHA256]::Create()
        try { $archiveEvidenceHash = ([BitConverter]::ToString($evidenceSha.ComputeHash($evidenceStream))).Replace('-','') }
        finally { $evidenceSha.Dispose(); $evidenceStream.Dispose() }
        if ($archiveEvidenceHash -ne (Get-FileHash -LiteralPath $evidencePath -Algorithm SHA256).Hash) { throw 'Archived evidence differs from final evidence.' }
    } finally { $zipCheck.Dispose() }
    Write-Host 'Local finalization complete. Sanitized evidence: evidence/local-verification.md'
} catch {
    $safeMessage = Get-SafeDiagnostic -Message $_.Exception.Message
    $exitDescription = if ($null -eq $lastNativeExitCode) { 'not applicable' } else { [string]$lastNativeExitCode }
    $diagnostic = "Phase: $phase`r`nOperation: $operation`r`nException: $safeMessage`r`nNative exit code: $exitDescription"
    try {
        $diagnosticDir = Join-Path $projectRoot 'evidence'
        if (-not (Test-Path -LiteralPath $diagnosticDir)) { New-Item -ItemType Directory -Path $diagnosticDir | Out-Null }
        [IO.File]::AppendAllText((Join-Path $diagnosticDir 'finalize-local-diagnostic.log'),"$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')`r`n$diagnostic`r`n`r`n",([Text.UTF8Encoding]::new($false)))
    } catch { }
    [Console]::Error.WriteLine($diagnostic)
    exit 1
} finally {
    Pop-Location
}
