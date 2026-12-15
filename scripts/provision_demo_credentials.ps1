# Run manually. Docker stdout/stderr stay in memory; bearer tokens are never printed.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Invoke-DockerCapture {
    param([Parameter(Mandatory = $true)][string[]]$DockerArguments)

    $dockerPath = (Get-Command docker.exe -ErrorAction Stop).Source
    $quoted = foreach ($argument in $DockerArguments) {
        if ($argument.Contains('"')) { throw 'Unexpected quote in Docker argument.' }
        '"' + $argument + '"'
    }
    $startInfo = [System.Diagnostics.ProcessStartInfo]::new()
    $startInfo.FileName = $dockerPath
    $startInfo.Arguments = $quoted -join ' '
    $startInfo.UseShellExecute = $false
    $startInfo.RedirectStandardOutput = $true
    $startInfo.RedirectStandardError = $true
    $startInfo.CreateNoWindow = $true
    $process = [System.Diagnostics.Process]::new()
    $process.StartInfo = $startInfo
    try {
        if (-not $process.Start()) { throw 'Could not start Docker.' }
        $stdoutTask = $process.StandardOutput.ReadToEndAsync()
        $stderrTask = $process.StandardError.ReadToEndAsync()
        $process.WaitForExit()
        $stdout = $stdoutTask.GetAwaiter().GetResult()
        $null = $stderrTask.GetAwaiter().GetResult() # Drain and discard; never display Docker progress or secrets.
        return [pscustomobject]@{ ExitCode = $process.ExitCode; StdOut = $stdout }
    } finally {
        $process.Dispose()
    }
}

function Get-TokenHash {
    param([Parameter(Mandatory = $true)][string]$Token)
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $bytes = $sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($Token))
        return ([System.BitConverter]::ToString($bytes)).Replace('-', '').ToLowerInvariant()
    } finally {
        $sha.Dispose()
    }
}

$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$secretDir = Join-Path $projectRoot '.local-secrets'
$secretFile = Join-Path $secretDir 'demo-credentials.txt'
$identities = @(
    @{ Company = 'Alder'; Identity = 'alder_feed'; Role = 'feed' },
    @{ Company = 'Alder'; Identity = 'alder_operations'; Role = 'operations' },
    @{ Company = 'Alder'; Identity = 'alder_finance'; Role = 'finance' },
    @{ Company = 'Birch'; Identity = 'birch_feed'; Role = 'feed' },
    @{ Company = 'Birch'; Identity = 'birch_operations'; Role = 'operations' },
    @{ Company = 'Birch'; Identity = 'birch_finance'; Role = 'finance' }
)

Push-Location -LiteralPath $projectRoot
try {
    $settings = @{}
    Get-Content -LiteralPath '.env' | ForEach-Object {
        if ($_ -match '^([^#=]+)=(.*)$') { $settings[$matches[1]] = $matches[2] }
    }
    $databaseUser = if ($settings.ContainsKey('POSTGRES_USER')) { $settings['POSTGRES_USER'] } else { 'synq' }
    $databaseName = if ($settings.ContainsKey('POSTGRES_DB')) { $settings['POSTGRES_DB'] } else { 'synq' }

    $health = Invoke-DockerCapture -DockerArguments @('compose', 'exec', '-T', 'db', 'pg_isready', '-U', $databaseUser, '-d', $databaseName)
    if ($health.ExitCode -ne 0) { throw 'PostgreSQL is not healthy. No credentials were provisioned.' }

    $sql = "SELECT c.name, cr.identity, cr.role, cr.token_hash FROM credentials cr JOIN companies c ON c.id = cr.company_id WHERE c.name IN ('Alder','Birch') AND cr.identity IN ('alder_feed','alder_operations','alder_finance','birch_feed','birch_operations','birch_finance');"
    $lookup = Invoke-DockerCapture -DockerArguments @('compose', 'exec', '-T', 'db', 'psql', '-U', $databaseUser, '-d', $databaseName, '-t', '-A', '-F', '|', '-c', $sql)
    if ($lookup.ExitCode -ne 0) { throw 'Could not inspect existing identities. No credentials were provisioned.' }
    $existing = @{}
    foreach ($row in ($lookup.StdOut -split "`r?`n")) {
        if (-not $row) { continue }
        $fields = $row -split '\|', 4
        if ($fields.Count -ne 4) { throw 'Unexpected database lookup result. No credentials were provisioned.' }
        $key = "$($fields[0])|$($fields[1])"
        if ($existing.ContainsKey($key)) { throw 'Duplicate database lookup result. No credentials were provisioned.' }
        $existing[$key] = @{ Role = $fields[2]; Hash = $fields[3] }
    }

    $saved = @{}
    if (Test-Path -LiteralPath $secretDir) {
        $directory = Get-Item -LiteralPath $secretDir -Force
        if (-not $directory.PSIsContainer -or ($directory.Attributes -band [System.IO.FileAttributes]::ReparsePoint)) {
            throw 'Secrets path is not a regular directory. No credentials were provisioned.'
        }
    }
    if (Test-Path -LiteralPath $secretFile) {
        $lineNumber = 0
        foreach ($row in (Get-Content -LiteralPath $secretFile)) {
            $lineNumber += 1
            if (-not $row) { continue }
            $fields = $row -split '\|', 4
            if ($fields.Count -ne 4 -or $fields[3] -notmatch '^[-_A-Za-z0-9]+$') {
                throw "Malformed saved credential at line $lineNumber. File preserved; no credentials were provisioned."
            }
            $key = "$($fields[0])|$($fields[1])"
            if ($saved.ContainsKey($key)) { throw 'Duplicate saved credential. File preserved; no credentials were provisioned.' }
            $saved[$key] = @{ Role = $fields[2]; Token = $fields[3] }
        }
    }

    # Reconcile the entire set before creating anything. A lost one-time token
    # requires deliberate manual revocation; this script never deletes a row.
    foreach ($item in $identities) {
        $key = "$($item.Company)|$($item.Identity)"
        $inDatabase = $existing.ContainsKey($key)
        $inFile = $saved.ContainsKey($key)
        if ($inDatabase -and -not $inFile) {
            throw "Token lost for $($item.Company) / $($item.Identity). Stop and use the manual recovery procedure in README.md; no new credentials were provisioned."
        }
        if (-not $inDatabase -and $inFile) {
            throw "Saved token has no matching database identity for $($item.Company) / $($item.Identity). File preserved; no new credentials were provisioned."
        }
        if ($inDatabase -and $inFile) {
            if ($existing[$key].Role -ne $item.Role -or $saved[$key].Role -ne $item.Role -or
                $existing[$key].Hash -ne (Get-TokenHash -Token ($saved[$key].Token))) {
                throw "Saved credential does not match the database for $($item.Company) / $($item.Identity). File preserved; no new credentials were provisioned."
            }
        }
    }

    if (-not (Test-Path -LiteralPath $secretDir)) { New-Item -ItemType Directory -Path $secretDir | Out-Null }
    $userSid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    & icacls.exe $secretDir /inheritance:r /grant:r "*${userSid}:(OI)(CI)F" 1>$null 2>$null
    if ($LASTEXITCODE -ne 0) { throw 'Could not restrict the secrets directory. No credentials were provisioned.' }
    $utf8 = [System.Text.UTF8Encoding]::new($false)
    if (-not (Test-Path -LiteralPath $secretFile)) { [System.IO.File]::WriteAllText($secretFile, '', $utf8) }
    & icacls.exe $secretFile /inheritance:r /grant:r "*${userSid}:F" 1>$null 2>$null
    if ($LASTEXITCODE -ne 0) { throw 'Could not restrict the secrets file. No credentials were provisioned.' }

    foreach ($item in $identities) {
        $key = "$($item.Company)|$($item.Identity)"
        if ($existing.ContainsKey($key)) { continue }
        $result = Invoke-DockerCapture -DockerArguments @('compose', 'run', '--rm', '-T', 'api', 'python', '-m', 'app.provision_credential', '--company', $item.Company, '--identity', $item.Identity, '--role', $item.Role)
        if ($result.ExitCode -ne 0) {
            throw "Provisioning failed for $($item.Company) / $($item.Identity). Earlier saved tokens remain in $secretFile."
        }
        $matches = [regex]::Matches($result.StdOut, '(?m)^Bearer token \(save it now; it is not stored in plaintext\): ([-_A-Za-z0-9]+)\r?$')
        if ($matches.Count -ne 1) {
            throw "Credential created for $($item.Company) / $($item.Identity), but its token output was not recognized. Earlier saved tokens remain in $secretFile. Use the manual recovery procedure."
        }
        $token = $matches[0].Groups[1].Value
        $line = "$($item.Company)|$($item.Identity)|$($item.Role)|$token`r`n"
        [System.IO.File]::AppendAllText($secretFile, $line, $utf8)
        $token = $null
        $line = $null
        $result = $null
        $matches = $null
        Write-Output "$($item.Company) $($item.Identity) $($item.Role)"
    }
} finally {
    Pop-Location
}
