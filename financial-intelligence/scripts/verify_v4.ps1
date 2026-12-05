$ErrorActionPreference = 'Stop'
$env:JISRA_MISSION_CONTROL = '1'
$env:JISRA_TEST_APP_PORT = '8784'
$env:JISRA_VISUAL_OUTPUT = (New-Item -ItemType Directory -Force 'outputs/v4_experience/screenshots').FullName
$edge = 'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
if (!(Test-Path -LiteralPath $edge)) { throw "Microsoft Edge unavailable at $edge" }
$profile = Join-Path ([System.IO.Path]::GetTempPath()) ('jisra-v4-edge-' + [guid]::NewGuid())
New-Item -ItemType Directory -Path $profile | Out-Null
$env:JISRA_BROWSER_PORT_FILE = Join-Path $profile 'DevToolsActivePort'
$server = $null
$browser = $null
try {
    $server = Start-Process -FilePath (Resolve-Path -LiteralPath '.venv/Scripts/python.exe') -ArgumentList "-B -m uvicorn api.main:app --host 127.0.0.1 --port $env:JISRA_TEST_APP_PORT" -WindowStyle Hidden -PassThru
    $browser = Start-Process -FilePath $edge -ArgumentList @('--headless=new', '--disable-gpu', '--no-first-run', '--disable-background-networking', '--remote-debugging-port=0', ('"--user-data-dir=' + $profile + '"'), 'about:blank') -WindowStyle Hidden -PassThru
    node.exe scripts/v4_browser.cjs
    $result = $LASTEXITCODE
} finally {
    if ($browser -and !$browser.HasExited) { taskkill.exe /PID $browser.Id /T /F | Out-Null }
    if ($server -and !$server.HasExited) { taskkill.exe /PID $server.Id /T /F | Out-Null }
}
exit $result
