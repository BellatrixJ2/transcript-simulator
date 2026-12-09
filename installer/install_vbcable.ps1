# Downloads VB-Audio Virtual Cable from the official site, verifies the publisher signature,
# installs it (one UAC prompt) and puts the user's default playback/recording devices back,
# because the VB-Cable installer makes itself the Windows default.
# Runs as the normal user; only the driver setup itself is elevated.
# Exit codes: 0 = installed or already present, 1 = failed, 2 = user declined UAC.
$ErrorActionPreference = "Stop"
$log = Join-Path $env:TEMP "TranscriptSimulator-vbcable.log"
function Log($m) { "$(Get-Date -Format s)  $m" | Add-Content -Path $log -Encoding utf8 }

function Test-VBCable {
    [bool](Get-PnpDevice -Class AudioEndpoint -ErrorAction SilentlyContinue |
           Where-Object { $_.FriendlyName -like "*VB-Audio Virtual Cable*" -and $_.Status -eq "OK" })
}

Add-Type -TypeDefinition @"
using System; using System.Runtime.InteropServices;
[ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class MMDeviceEnumeratorCom {}
[Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDeviceEnumerator {
  int EnumAudioEndpoints(int dataFlow, int stateMask, out IntPtr devices);
  int GetDefaultAudioEndpoint(int dataFlow, int role, out IMMDevice device);
}
[Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDevice {
  int Activate(ref Guid iid, int ctx, IntPtr p, [MarshalAs(UnmanagedType.IUnknown)] out object o);
  int OpenPropertyStore(int access, out IntPtr store);
  int GetId([MarshalAs(UnmanagedType.LPWStr)] out string id);
}
[Guid("f8679f50-850a-41cf-9c72-430f290290c8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IPolicyConfig {
  int GetMixFormat(); int GetDeviceFormat(); int ResetDeviceFormat(); int SetDeviceFormat();
  int GetProcessingPeriod(); int SetProcessingPeriod(); int GetShareMode(); int SetShareMode();
  int GetPropertyValue(); int SetPropertyValue();
  int SetDefaultEndpoint([MarshalAs(UnmanagedType.LPWStr)] string id, int role);
  int SetEndpointVisibility();
}
[ComImport, Guid("870af99c-171d-4f9e-af0d-e63df40c2bc9")] class PolicyConfigClient {}
public static class TsAudioDefaults {
  // flow: 0 = playback, 1 = recording; role: 0 console, 1 multimedia, 2 communications
  public static string Get(int flow, int role) {
    try {
      var e = (IMMDeviceEnumerator)new MMDeviceEnumeratorCom(); IMMDevice d;
      if (e.GetDefaultAudioEndpoint(flow, role, out d) != 0 || d == null) return null;
      string id; d.GetId(out id); return id;
    } catch { return null; }
  }
  public static void Set(string id, int role) { ((IPolicyConfig)new PolicyConfigClient()).SetDefaultEndpoint(id, role); }
}
"@

try {
    Log "---- start"
    if (Test-VBCable) { Log "VB-Cable already installed"; exit 0 }

    $saved = @{}
    foreach ($flow in 0, 1) { foreach ($role in 0, 1, 2) { $saved["$flow/$role"] = [TsAudioDefaults]::Get($flow, $role) } }
    Log ("saved defaults: " + (($saved.GetEnumerator() | ForEach-Object { "$($_.Key)=$($_.Value)" }) -join "; "))

    $work = Join-Path $env:TEMP ("vbcable-" + [guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $work | Out-Null
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $url = "https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack46.zip"
    try {
        $page = (Invoke-WebRequest "https://vb-audio.com/Cable/" -UseBasicParsing).Content
        $found = [regex]::Matches($page, 'https://download\.vb-audio\.com/Download_CABLE/VBCABLE_Driver_Pack(\d+)\.zip') |
                 Sort-Object { [int]$_.Groups[1].Value } -Descending | Select-Object -First 1
        if ($found) { $url = $found.Value }
    } catch { Log "could not read download page, using fallback: $_" }
    Log "downloading $url"
    $zip = Join-Path $work "vbcable.zip"
    Invoke-WebRequest $url -OutFile $zip -UseBasicParsing
    Expand-Archive $zip -DestinationPath $work -Force
    $setup = Join-Path $work "VBCABLE_Setup_x64.exe"
    $sig = Get-AuthenticodeSignature $setup
    if ($sig.Status -ne "Valid" -or $sig.SignerCertificate.Subject -notmatch "BUREL VINCENT") {
        throw "VB-Cable setup signature check failed: $($sig.Status) / $($sig.SignerCertificate.Subject)"
    }
    Log "signature ok: $($sig.SignerCertificate.Subject)"

    try {
        $p = Start-Process $setup -ArgumentList "-i", "-h" -Verb RunAs -Wait -PassThru
    } catch {
        Log "UAC declined or setup could not start: $_"; exit 2
    }
    Log "setup exit code $($p.ExitCode)"

    # Wait for the new endpoints, then undo the default-device change.
    for ($i = 0; $i -lt 20 -and -not (Test-VBCable); $i++) { Start-Sleep -Milliseconds 500 }
    Start-Sleep -Seconds 2
    foreach ($flow in 0, 1) {
        foreach ($role in 0, 1, 2) {
            $id = $saved["$flow/$role"]
            if ($id -and [TsAudioDefaults]::Get($flow, $role) -ne $id) {
                [TsAudioDefaults]::Set($id, $role); Log "restored default $flow/$role -> $id"
            }
        }
    }
    Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue
    if (Test-VBCable) { Log "done"; exit 0 } else { Log "VB-Cable endpoints not found after setup"; exit 1 }
} catch {
    Log "ERROR: $_"
    exit 1
}
