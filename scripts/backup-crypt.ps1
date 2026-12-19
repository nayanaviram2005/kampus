# Encrypt or decrypt a backup folder with a passphrase (AES-256-GCM, key from PBKDF2-SHA256, 200k rounds).
# Needs PowerShell 7. No extra tools. The passphrase is read from -Passphrase or $env:BACKUP_PASSPHRASE.
#   .\scripts\backup-crypt.ps1 -Encrypt backups\campus-20261213-010000     -> that folder + ".enc" (folder removed)
#   .\scripts\backup-crypt.ps1 -Decrypt backups\campus-20261213-010000.enc -> the folder again
# File layout: "CLB1" | salt(16) | nonce(12) | tag(16) | ciphertext. Keep the passphrase OFF the machine
# that holds the backups; without it the backup cannot be opened.
param(
    [string]$Encrypt,
    [string]$Decrypt,
    [string]$Passphrase = $env:BACKUP_PASSPHRASE,
    [switch]$KeepOriginal
)
$ErrorActionPreference = "Stop"
if (-not $Passphrase -or $Passphrase.Length -lt 12) { throw "Give a passphrase of at least 12 characters (BACKUP_PASSPHRASE)." }
if (-not ($Encrypt -xor $Decrypt)) { throw "Use exactly one of -Encrypt <folder> or -Decrypt <file.enc>." }

function New-Key([byte[]]$salt) {
    $kdf = [System.Security.Cryptography.Rfc2898DeriveBytes]::new($Passphrase, $salt, 200000, [System.Security.Cryptography.HashAlgorithmName]::SHA256)
    return $kdf.GetBytes(32)
}

if ($Encrypt) {
    $src = (Resolve-Path $Encrypt).Path
    $zip = "$src.zip"
    if (Test-Path $zip) { Remove-Item $zip }
    Compress-Archive -Path $src -DestinationPath $zip
    $plain = [System.IO.File]::ReadAllBytes($zip)
    $salt = [System.Security.Cryptography.RandomNumberGenerator]::GetBytes(16)
    $nonce = [System.Security.Cryptography.RandomNumberGenerator]::GetBytes(12)
    $tag = New-Object byte[] 16
    $cipher = New-Object byte[] $plain.Length
    $aes = [System.Security.Cryptography.AesGcm]::new((New-Key $salt), 16)
    $aes.Encrypt($nonce, $plain, $cipher, $tag)
    $out = "$src.enc"
    $bytes = [System.Text.Encoding]::ASCII.GetBytes("CLB1") + $salt + $nonce + $tag + $cipher
    [System.IO.File]::WriteAllBytes($out, $bytes)
    Remove-Item $zip
    if (-not $KeepOriginal) { Remove-Item $src -Recurse -Force }
    Write-Host "Encrypted: $out"
}
else {
    $file = (Resolve-Path $Decrypt).Path
    $all = [System.IO.File]::ReadAllBytes($file)
    if ([System.Text.Encoding]::ASCII.GetString($all, 0, 4) -ne "CLB1") { throw "Not a campus backup file." }
    $salt = $all[4..19]; $nonce = $all[20..31]; $tag = $all[32..47]
    $cipher = $all[48..($all.Length - 1)]
    $plain = New-Object byte[] $cipher.Length
    $aes = [System.Security.Cryptography.AesGcm]::new((New-Key ([byte[]]$salt)), 16)
    try { $aes.Decrypt([byte[]]$nonce, [byte[]]$cipher, [byte[]]$tag, $plain) }
    catch { throw "Wrong passphrase, or the file was changed." }
    $zip = $file -replace "\.enc$", ".zip"
    [System.IO.File]::WriteAllBytes($zip, $plain)
    Expand-Archive -Path $zip -DestinationPath (Split-Path $file -Parent) -Force
    Remove-Item $zip
    Write-Host "Decrypted into $(Split-Path $file -Parent)"
}
