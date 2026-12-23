# Publishes the version in version.py as a GitHub release. Run on main, after pushing it (see CLAUDE.md).
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$python = '.\.venv\Scripts\python.exe'
$version = & $python -c "import version; print(version.VERSION)"

if ((git branch --show-current) -ne 'main') { throw 'Release from main only.' }
if (git status --porcelain) { throw 'Commit or stash your changes first.' }
git fetch --quiet --tags origin main
if ((git rev-parse HEAD) -ne (git rev-parse origin/main)) { throw 'Push main first.' }
if (git tag -l "v$version") { throw "v$version is already released: bump VERSION in version.py." }

$log = Get-Content CHANGELOG.md -Raw -Encoding utf8
$entry = [regex]::Match($log, "(?ms)^## v$([regex]::Escape($version)) [^\n]*\n(.*?)(?=^## |\z)")
if (-not $entry.Success) { throw "CHANGELOG.md has no entry for v$version." }

& $python test_game.py
if ($LASTEXITCODE) { throw 'Tests failed.' }
.\build.ps1
if ($LASTEXITCODE) { throw 'Build failed.' }

$zip = "dist\Guntroller-v$version.zip"
Compress-Archive -Path dist\Guntroller -DestinationPath $zip -Force  # the updater expects a Guntroller\ folder
$notes = "dist\notes.md"
Set-Content $notes $entry.Groups[1].Value.Trim() -Encoding utf8
gh release create "v$version" $zip --target main --title "v$version" --notes-file $notes
if ($LASTEXITCODE) { throw 'gh release create failed.' }
