param(
    [Parameter(Mandatory = $true)][string]$Name,
    [Parameter(Mandatory = $true)][string]$Question,
    [string]$LogName = "real_uvicorn_r7.log"
)
# Una sola petición en conversación nueva al backend local (8001). No reintenta.
# Guarda JSON (o cuerpo del error HTTP), segmento de log y tiempo total.
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$log = Join-Path $dir $LogName
$start = (Get-Content $log -Encoding UTF8).Count
$body = @{ question = $Question } | ConvertTo-Json -Compress
$sw = [Diagnostics.Stopwatch]::StartNew()
$status = 0
try {
    $response = Invoke-WebRequest -Uri "http://127.0.0.1:8001/api/query" -Method POST -UseBasicParsing `
        -ContentType "application/json; charset=utf-8" `
        -Body ([Text.Encoding]::UTF8.GetBytes($body)) -TimeoutSec 300
    $status = [int]$response.StatusCode
    $json = [Text.Encoding]::UTF8.GetString($response.RawContentStream.ToArray())
} catch {
    $resp = $_.Exception.Response
    if ($resp) {
        $status = [int]$resp.StatusCode
        $reader = New-Object IO.StreamReader($resp.GetResponseStream(), [Text.Encoding]::UTF8)
        $json = $reader.ReadToEnd()
    } else {
        $json = "HTTP ERROR: " + $_.Exception.Message
    }
}
$sw.Stop()
[IO.File]::WriteAllText((Join-Path $dir "$Name.json"), $json, [Text.UTF8Encoding]::new($false))
Start-Sleep -Milliseconds 500
$lines = Get-Content $log -Encoding UTF8
$segment = $lines[$start..($lines.Count - 1)]
[IO.File]::WriteAllLines((Join-Path $dir "$Name.log"), [string[]]$segment, [Text.UTF8Encoding]::new($false))
$meta = @{ question = $Question; http_status = $status; elapsed_s = [math]::Round($sw.Elapsed.TotalSeconds, 2) } | ConvertTo-Json
[IO.File]::WriteAllText((Join-Path $dir "$Name.meta.json"), $meta, [Text.UTF8Encoding]::new($false))
"HTTP $status en $([math]::Round($sw.Elapsed.TotalSeconds,2)) s"
