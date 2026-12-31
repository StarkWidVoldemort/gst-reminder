# Sends the reminder wording as a normal text so you can see how it looks.
# Use only with your own test phone. It must have messaged the business number
# in the last 24 hours. Secrets are read from .env and are never stored here.
# Run from the project folder:
#   powershell -ExecutionPolicy Bypass -File .\scripts\preview-message.ps1 -To 91XXXXXXXXXX
param([Parameter(Mandatory = $true)][string]$To)

function Get-EnvValue($Name) {
    $line = Select-String -Path .env -Pattern "^$Name=" | Select-Object -First 1
    if (-not $line) { throw "$Name is missing in .env" }
    return $line.Line.Split('=', 2)[1].Trim()
}

$token = Get-EnvValue "WHATSAPP_TOKEN"
$phoneId = Get-EnvValue "WHATSAPP_PHONE_NUMBER_ID"
$version = Get-EnvValue "WHATSAPP_API_VERSION"
$firm = Get-EnvValue "FIRM_NAME"

$message = @"
*GST Bills Submission Reminder*

Dear Test Client,

Greetings of the day!

This is a gentle reminder to share your GST bills and invoices for Sample Traders (December 2026). 

Return to be filed: GSTR-1
Due date: 11 Jan 2027

Kindly send the documents to 9810207426 at your earliest convenience, so that we can file your return on time. If you have already shared them or if your return for the month is nill, please ignore this message.

Thank you for your cooperation.

Warm Regards,
$firm Accounts Team

_this number does not receive replies._
"@

$body = @{ messaging_product = "whatsapp"; to = $To; type = "text"; text = @{ body = $message } } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "https://graph.facebook.com/$version/$phoneId/messages" `
    -Headers @{ Authorization = "Bearer $token" } -ContentType "application/json" -Body $body
