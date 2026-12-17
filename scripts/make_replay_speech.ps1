# STEP_34: synthetic evaluation speech from configs/training/replay-sentences.json, using the
# Windows voices installed on this machine. Offline. Output is private and evaluation-only.
param([Parameter(Mandatory)][string]$OutputDirectory)
$ErrorActionPreference = "Stop"
if (Test-Path $OutputDirectory) { throw "Choose a new output directory" }
New-Item -ItemType Directory $OutputDirectory | Out-Null
Add-Type -AssemblyName System.Speech
$source = Get-Content "configs/training/replay-sentences.json" -Raw -Encoding UTF8 | ConvertFrom-Json
$format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, "Sixteen", "Mono")
$voices = @{ en = "Microsoft Zira Desktop"; fr = "Microsoft Hortense Desktop" }
$rows = foreach ($language in "en", "fr") {
    $number = 0
    foreach ($text in $source.$language) {
        $file = "{0}-{1:d2}.wav" -f $language, $number++
        $path = Join-Path (Resolve-Path $OutputDirectory) $file
        $speaker = New-Object System.Speech.Synthesis.SpeechSynthesizer
        $speaker.SelectVoice($voices[$language])
        $speaker.SetOutputToWaveFile($path, $format)
        $speaker.Speak($text)
        $speaker.Dispose()
        [ordered]@{
            sample_id = $file.Replace(".wav", ""); slice = "synthetic-call-phrases:$language"
            language = $language; file = $file; text = $text
            audio_sha256 = (Get-FileHash $path -Algorithm SHA256).Hash.ToLower()
            seconds = [math]::Round(((Get-Item $path).Length - 46) / 32000, 3)
        }
    }
}
$json = ConvertTo-Json @($rows) -Depth 3
[IO.File]::WriteAllText((Join-Path (Resolve-Path $OutputDirectory) "manifest.json"), $json)
"$($rows.Count) clips written"
