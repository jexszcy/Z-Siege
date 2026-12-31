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

$zip = "dist\Z-Siege-v$version.zip"
Compress-Archive -Path dist\Z-Siege -DestinationPath $zip -Force  # the updater expects a Z-Siege\ folder
$notes = "dist\notes.md"
Set-Content $notes $entry.Groups[1].Value.Trim() -Encoding utf8
gh release create "v$version" $zip --target main --title "v$version" --notes-file $notes
if ($LASTEXITCODE) { throw 'gh release create failed.' }

# v1.0.0 only looks under the old name, for a zip holding Guntroller\Guntroller.exe. It gets the same
# build there; once updated it follows the new name. Every release goes to both.
$old = 'jexszcy/guntroller'
$ErrorActionPreference = 'Continue'  # gh writes to stderr when the repository is missing
$there = gh api "repos/$old" --jq .full_name 2>$null  # the new name while GitHub is still redirecting
$ErrorActionPreference = 'Stop'
if ($there -ne $old) {
    gh repo create $old --public --add-readme --description 'Renamed to Z-Siege. These releases update old installs.'
    if ($LASTEXITCODE) { throw 'gh repo create failed.' }
}
Remove-Item dist\bridge -Recurse -Force -ErrorAction SilentlyContinue
New-Item dist\bridge -ItemType Directory | Out-Null
Copy-Item dist\Z-Siege dist\bridge\Guntroller -Recurse
Copy-Item dist\bridge\Guntroller\Z-Siege.exe dist\bridge\Guntroller\Guntroller.exe
$bridge = "dist\bridge\Guntroller-v$version.zip"
Compress-Archive -Path dist\bridge\Guntroller -DestinationPath $bridge -Force
gh release create "v$version" $bridge --repo $old --title "v$version" --notes-file $notes
if ($LASTEXITCODE) { throw 'Release under the old name failed.' }
