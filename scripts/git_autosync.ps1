param(
    [ValidateSet('pull','push','status')]
    [string]$Action = 'status',
    [string]$RepoRoot = $(if ($env:SOCIAL_TOOL_LAB_ROOT) { $env:SOCIAL_TOOL_LAB_ROOT } else { (Split-Path -Parent $PSScriptRoot) }),
    [string]$Message = 'chore(lab): auto-sync lab records',
    [int]$MaxFileMB = 20,
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)

function Emit-Json([hashtable]$Obj, [int]$ExitCode = 0) {
    $json = ConvertTo-Json -InputObject $Obj -Depth 6
    [Console]::Out.WriteLine($json)
    exit $ExitCode
}

function Invoke-Git([string[]]$GitArgs) {
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $out = & git -C $RepoRoot -c core.quotePath=false @GitArgs 2>&1
        $code = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $prevEap
    }
    return @{
        ok = ($code -eq 0)
        exit_code = $code
        lines = @($out | ForEach-Object { "$_" })
        text = ((@($out | ForEach-Object { "$_" })) -join "`n").Trim()
    }
}

function Test-SecretFileName([string]$RelPath) {
    $norm = $RelPath -replace '\\', '/'
    $name = [System.IO.Path]::GetFileName($norm)
    $patterns = @(
        '^\.env(\..+)?$',
        'cookies',
        '\.pem$',
        '\.key$',
        'id_rsa',
        'id_ed25519'
    )
    foreach ($pat in $patterns) {
        if ($name -imatch $pat) {
            return $pat
        }
    }
    return $null
}

function Audit-Paths([string[]]$RelPaths, [string]$Root, [int]$LimitMB) {
    $maxBytes = [int64]$LimitMB * 1024L * 1024L
    $violations = @()
    foreach ($rp in $RelPaths) {
        if ([string]::IsNullOrWhiteSpace($rp)) { continue }
        $norm = ($rp -replace '\\', '/').Trim()
        if ($norm -imatch '(^|/)02_candidates(/|$)') {
            $violations += @{ path = $norm; reason = 'forbidden_02_candidates_path' }
        }
        $secretHit = Test-SecretFileName $norm
        if ($secretHit) {
            $violations += @{ path = $norm; reason = "secret_filename_pattern:$secretHit" }
        }
        $fullPath = Join-Path $Root ($norm -replace '/', '\')
        if (Test-Path -LiteralPath $fullPath -PathType Leaf) {
            $len = (Get-Item -LiteralPath $fullPath -Force).Length
            if ($len -ge $maxBytes) {
                $mb = [math]::Round($len / 1MB, 2)
                $violations += @{ path = $norm; reason = "file_too_large:${mb}MB>=${LimitMB}MB" }
            }
        }
    }
    return ,$violations
}

if (-not (Test-Path -LiteralPath $RepoRoot -PathType Container)) {
    Emit-Json @{ ok = $false; action = $Action; error = "RepoRoot not found: $RepoRoot" } 1
}

$checkRepo = Invoke-Git @('rev-parse', '--is-inside-work-tree')
if (-not $checkRepo.ok -or $checkRepo.text -ne 'true') {
    Emit-Json @{ ok = $false; action = $Action; error = "Not a git repository: $RepoRoot"; detail = $checkRepo.text } 1
}

$branchRes = Invoke-Git @('rev-parse', '--abbrev-ref', 'HEAD')
if ($branchRes.ok -and $branchRes.text) {
    $branch = $branchRes.text
}
else {
    $symRes = Invoke-Git @('symbolic-ref', '--short', 'HEAD')
    $branch = if ($symRes.ok -and $symRes.text) { $symRes.text } else { 'UNKNOWN' }
}

$remoteRes = Invoke-Git @('remote', 'get-url', 'origin')
$hasRemote = $remoteRes.ok

if ($Action -eq 'status') {
    $porcelain = Invoke-Git @('status', '--porcelain=v1', '-uall')
    $dirtyFiles = @($porcelain.lines | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
    $ahead = 0
    $behind = 0
    $upstream = $null
    $upRes = Invoke-Git @('rev-parse', '--abbrev-ref', '--symbolic-full-name', '@{u}')
    if ($upRes.ok) {
        $upstream = $upRes.text
        $abRes = Invoke-Git @('rev-list', '--left-right', '--count', "$upstream...HEAD")
        if ($abRes.ok -and $abRes.text -match '^(\d+)\s+(\d+)$') {
            $behind = [int]$Matches[1]
            $ahead = [int]$Matches[2]
        }
    }
    Emit-Json @{
        ok = $true
        action = 'status'
        repo_root = $RepoRoot
        branch = $branch
        remote_configured = $hasRemote
        upstream = $upstream
        ahead = $ahead
        behind = $behind
        dirty = ($dirtyFiles.Count -gt 0)
        dirty_count = $dirtyFiles.Count
        dirty_files = $dirtyFiles
    } 0
}

if ($Action -eq 'pull') {
    if (-not $hasRemote) {
        Emit-Json @{ ok = $true; action = 'pull'; status = 'no_remote'; branch = $branch; message = 'No origin remote configured.' } 0
    }
    if ($DryRun) {
        Emit-Json @{ ok = $true; action = 'pull'; dry_run = $true; branch = $branch; message = 'Would run git fetch origin and pull --rebase --autostash origin main if on main.' } 0
    }
    $fetchRes = Invoke-Git @('fetch', 'origin')
    if (-not $fetchRes.ok) {
        Emit-Json @{ ok = $false; action = 'pull'; status = 'fetch_failed'; branch = $branch; error = $fetchRes.text } 1
    }
    $originMain = Invoke-Git @('rev-parse', '--verify', '--quiet', 'refs/remotes/origin/main')
    if (-not $originMain.ok) {
        Emit-Json @{ ok = $true; action = 'pull'; status = 'remote_empty'; branch = $branch; message = 'origin/main does not exist yet.' } 0
    }
    if ($branch -eq 'main') {
        $pullRes = Invoke-Git @('pull', '--rebase', '--autostash', 'origin', 'main')
        if (-not $pullRes.ok) {
            Emit-Json @{ ok = $false; action = 'pull'; status = 'pull_failed'; branch = $branch; error = $pullRes.text } 1
        }
        Emit-Json @{ ok = $true; action = 'pull'; status = 'pulled'; branch = $branch; output = $pullRes.text } 0
    }
    Emit-Json @{ ok = $true; action = 'pull'; status = 'fetched_non_main'; branch = $branch; message = 'Fetched origin; skipped rebase because current branch is not main.' } 0
}

# Action == 'push'
if ($DryRun) {
    $porcelain = Invoke-Git @('status', '--porcelain=v1', '-uall')
    $candidates = @()
    foreach ($ln in $porcelain.lines) {
        if ([string]::IsNullOrWhiteSpace($ln) -or $ln.Length -lt 4) { continue }
        $pathPart = $ln.Substring(3).Trim()
        if ($pathPart -match '\s->\s(.+)$') {
            $pathPart = $Matches[1]
        }
        $candidates += $pathPart
    }
    $violations = Audit-Paths -RelPaths $candidates -Root $RepoRoot -LimitMB $MaxFileMB
    if ($violations.Count -gt 0) {
        Emit-Json @{
            ok = $false
            action = 'push'
            dry_run = $true
            status = 'blocked_by_guard'
            branch = $branch
            violations = $violations
        } 1
    }
    Emit-Json @{
        ok = $true
        action = 'push'
        dry_run = $true
        status = if ($candidates.Count -eq 0) { 'clean_noop' } else { 'would_commit_and_push' }
        branch = $branch
        candidate_files = $candidates
        message = $Message
    } 0
}

$addRes = Invoke-Git @('add', '-A')
if (-not $addRes.ok) {
    Emit-Json @{ ok = $false; action = 'push'; status = 'stage_failed'; branch = $branch; error = $addRes.text } 1
}

$stagedRes = Invoke-Git @('diff', '--cached', '--name-only')
if (-not $stagedRes.ok) {
    Emit-Json @{ ok = $false; action = 'push'; status = 'diff_failed'; branch = $branch; error = $stagedRes.text } 1
}

$stagedFiles = @($stagedRes.lines | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
if ($stagedFiles.Count -eq 0) {
    Emit-Json @{ ok = $true; action = 'push'; status = 'clean_noop'; branch = $branch; message = 'Nothing staged to commit.' } 0
}

$violations = Audit-Paths -RelPaths $stagedFiles -Root $RepoRoot -LimitMB $MaxFileMB
if ($violations.Count -gt 0) {
    $null = Invoke-Git @('reset', '--quiet')
    Emit-Json @{
        ok = $false
        action = 'push'
        status = 'blocked_by_guard'
        branch = $branch
        error = 'Staged files violated safety guard; all changes unstaged and push aborted.'
        violations = $violations
    } 1
}

$commitRes = Invoke-Git @('commit', '-m', $Message)
if (-not $commitRes.ok) {
    Emit-Json @{ ok = $false; action = 'push'; status = 'commit_failed'; branch = $branch; error = $commitRes.text } 1
}

if (-not $hasRemote) {
    Emit-Json @{
        ok = $true
        action = 'push'
        status = 'committed_no_remote'
        branch = $branch
        staged_count = $stagedFiles.Count
        commit_output = $commitRes.text
    } 0
}

$pushRes = Invoke-Git @('push', '-u', 'origin', $branch)
$rebased = $false
if (-not $pushRes.ok -and $branch -eq 'main' -and $pushRes.text -imatch '(non-fast-forward|fetch first|rejected)') {
    $rebaseRes = Invoke-Git @('pull', '--rebase', 'origin', 'main')
    if ($rebaseRes.ok) {
        $rebased = $true
        $pushRes = Invoke-Git @('push', '-u', 'origin', 'main')
    }
    else {
        Emit-Json @{
            ok = $false
            action = 'push'
            status = 'rebase_failed'
            branch = $branch
            error = $rebaseRes.text
            push_error = $pushRes.text
        } 1
    }
}

if (-not $pushRes.ok) {
    Emit-Json @{
        ok = $false
        action = 'push'
        status = 'push_failed'
        branch = $branch
        rebased = $rebased
        error = $pushRes.text
    } 1
}

Emit-Json @{
    ok = $true
    action = 'push'
    status = 'pushed'
    branch = $branch
    rebased = $rebased
    staged_count = $stagedFiles.Count
    staged_files = $stagedFiles
    commit_output = $commitRes.text
    push_output = $pushRes.text
} 0
