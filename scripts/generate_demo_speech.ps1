# STEP_44 demo speech: the STEP_28 French lines with longer pauses, so that each customer turn
# reaches the live assistant after its rate-limit interval (4 s). Local Windows SAPI only,
# 16 kHz mono PCM16, written to .local/ (ignored by Git). No network, no real caller audio.
param([string]$OutDir = ".local", [int]$PauseMs = 5000)
Add-Type -AssemblyName System.Speech
$lines = @(
    "Bonjour, j'ai reçu une facture en double ce mois-ci.",
    "Les deux factures ont le même montant.",
    "Pouvez-vous corriger ce doublon rapidement ?",
    "Merci, ce sera tout pour aujourd'hui.")
$format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000,
    [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
    [System.Speech.AudioFormat.AudioChannel]::Mono)
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$voice = $synth.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -eq "fr-FR" } | Select-Object -First 1
if (-not $voice) { throw "No installed fr-FR SAPI voice" }
$synth.SelectVoice($voice.VoiceInfo.Name)
$path = Join-Path $OutDir "step44-speech-fr-paced.wav"
$synth.SetOutputToWaveFile($path, $format)
$prompt = New-Object System.Speech.Synthesis.PromptBuilder
foreach ($line in $lines) {
    $prompt.AppendText($line)
    $prompt.AppendBreak([TimeSpan]::FromMilliseconds($PauseMs))
}
$synth.Speak($prompt)
$synth.Dispose()
"$path $($voice.VoiceInfo.Name) $((Get-Item $path).Length) bytes"
