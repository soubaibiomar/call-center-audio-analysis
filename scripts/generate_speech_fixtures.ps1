# STEP_28 reproducible synthetic speech: local Windows SAPI voices, 16 kHz mono PCM16.
# Output goes to .local/ (ignored by Git). No network, no real caller audio.
param([string]$OutDir = ".local")
Add-Type -AssemblyName System.Speech
$fixtures = @{
    "step28-speech-en.wav" = @{ Culture = "en-US"; Lines = @(
        "My parcel delivery is late and the tracking has not moved.",
        "I want a refund for my unused annual plan.",
        "The parcel was supposed to arrive last week.",
        "I forgot my password and cannot access my account.",
        "Can you open a delivery investigation ticket for me?",
        "Thank you, that is all for today.") }
    "step28-speech-fr.wav" = @{ Culture = "fr-FR"; Lines = @(
        "Bonjour, j'ai reçu une facture en double ce mois-ci.",
        "Les deux factures ont le même montant.",
        "Pouvez-vous corriger ce doublon rapidement ?",
        "Merci, ce sera tout pour aujourd'hui.") }
}
$format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000,
    [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
    [System.Speech.AudioFormat.AudioChannel]::Mono)
foreach ($name in $fixtures.Keys) {
    $spec = $fixtures[$name]
    $synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
    $voice = $synth.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -eq $spec.Culture } | Select-Object -First 1
    if (-not $voice) { throw "No installed $($spec.Culture) SAPI voice" }
    $synth.SelectVoice($voice.VoiceInfo.Name)
    $synth.SetOutputToWaveFile((Join-Path $OutDir $name), $format)
    $prompt = New-Object System.Speech.Synthesis.PromptBuilder
    foreach ($line in $spec.Lines) {
        $prompt.AppendText($line)
        $prompt.AppendBreak([TimeSpan]::FromMilliseconds(1400))
    }
    $synth.Speak($prompt)
    $synth.Dispose()
    "$name $($voice.VoiceInfo.Name) $((Get-Item (Join-Path $OutDir $name)).Length) bytes"
}
