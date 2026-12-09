# Downloads VB-Audio Virtual Cable from the official site, verifies the publisher signature,
# installs it (one UAC prompt) and puts the user's default playback/recording devices back,
# because the VB-Cable installer makes itself the Windows default.
# Then renames the cable's playback endpoint (the one Transcript Simulator plays the microphone
# lines into) from "CABLE Input" to "Virtual Microphone" — only while it still has the default
# name, so a name the user chose is never overwritten.
# Runs as the normal user; only the driver setup itself is elevated. Renaming needs no elevation.
# Exit codes: 0 = installed or already present, 1 = failed, 2 = user declined UAC.
$ErrorActionPreference = "Stop"
$log = Join-Path $env:TEMP "TranscriptSimulator-vbcable.log"
$DefaultMicName = "CABLE Input"
$NewMicName = "Virtual Microphone"
function Log($m) { "$(Get-Date -Format s)  $m" | Add-Content -Path $log -Encoding utf8 }

function Test-VBCable {
    [bool](Get-PnpDevice -Class AudioEndpoint -ErrorAction SilentlyContinue |
           Where-Object { $_.FriendlyName -like "*VB-Audio Virtual Cable*" -and $_.Status -eq "OK" })
}

Add-Type -TypeDefinition @"
using System; using System.Runtime.InteropServices;
[StructLayout(LayoutKind.Sequential)] public struct TsPKey { public Guid fmtid; public int pid; }
[StructLayout(LayoutKind.Explicit)] public struct TsPropVar { [FieldOffset(0)] public short vt; [FieldOffset(8)] public IntPtr p; [FieldOffset(16)] public IntPtr p2; }
[ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class TsEnumeratorCom {}
[Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface ITsEnumerator {
  int EnumAudioEndpoints(int dataFlow, int stateMask, out ITsCollection devices);
  int GetDefaultAudioEndpoint(int dataFlow, int role, out ITsDevice device);
}
[Guid("0BD7A1BE-7A1A-44DB-8397-CC5392387B5E"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface ITsCollection { int GetCount(out int n); int Item(int i, out ITsDevice d); }
[Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface ITsDevice {
  int Activate(ref Guid iid, int ctx, IntPtr p, [MarshalAs(UnmanagedType.IUnknown)] out object o);
  int OpenPropertyStore(int access, out ITsStore store);
  int GetId([MarshalAs(UnmanagedType.LPWStr)] out string id);
}
[Guid("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface ITsStore { int GetCount(out int c); int GetAt(int i, out TsPKey k); int GetValue(ref TsPKey k, out TsPropVar v); }
[Guid("f8679f50-850a-41cf-9c72-430f290290c8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface ITsPolicyConfig {
  int GetMixFormat(); int GetDeviceFormat(); int ResetDeviceFormat(); int SetDeviceFormat();
  int GetProcessingPeriod(); int SetProcessingPeriod(); int GetShareMode(); int SetShareMode();
  int GetPropertyValue([MarshalAs(UnmanagedType.LPWStr)] string id, int fxStore, ref TsPKey key, out TsPropVar value);
  int SetPropertyValue([MarshalAs(UnmanagedType.LPWStr)] string id, int fxStore, ref TsPKey key, ref TsPropVar value);
  int SetDefaultEndpoint([MarshalAs(UnmanagedType.LPWStr)] string id, int role);
  int SetEndpointVisibility();
}
[ComImport, Guid("870af99c-171d-4f9e-af0d-e63df40c2bc9")] class TsPolicyConfigCom {}
public static class TsAudio {
  // PKEY_Device_DeviceDesc (pid 2) is the renamable part; PKEY_Device_FriendlyName (pid 14) adds "(driver)".
  static TsPKey Key(int pid) { return new TsPKey { fmtid = new Guid("a45c254e-df1c-4efd-8020-67d146a850e0"), pid = pid }; }
  static string Prop(ITsDevice d, int pid) {
    ITsStore s; if (d.OpenPropertyStore(0, out s) != 0) return null;
    var k = Key(pid); TsPropVar v; s.GetValue(ref k, out v);
    return v.vt == 31 ? Marshal.PtrToStringUni(v.p) : null;
  }
  // flow: 0 = playback, 1 = recording; role: 0 console, 1 multimedia, 2 communications
  public static string GetDefault(int flow, int role) {
    try {
      var e = (ITsEnumerator)new TsEnumeratorCom(); ITsDevice d;
      if (e.GetDefaultAudioEndpoint(flow, role, out d) != 0 || d == null) return null;
      string id; d.GetId(out id); return id;
    } catch { return null; }
  }
  public static void SetDefault(string id, int role) { ((ITsPolicyConfig)new TsPolicyConfigCom()).SetDefaultEndpoint(id, role); }
  // Renames the VB-Cable endpoint (flow 0 = playback, 1 = recording) whose name is still the driver
  // default `from` (shown as "<from> (VB-Audio Virtual Cable)"). Returns the endpoint's name afterwards,
  // or null when no endpoint has that default name (already renamed by us or by the user).
  public static string RenameCable(int flow, string from, string to) {
    var e = (ITsEnumerator)new TsEnumeratorCom(); ITsCollection c; e.EnumAudioEndpoints(flow, 1, out c);
    int n; c.GetCount(out n);
    for (int i = 0; i < n; i++) {
      ITsDevice d; c.Item(i, out d);
      if (!string.Equals(Prop(d, 14), from + " (VB-Audio Virtual Cable)", StringComparison.OrdinalIgnoreCase)) continue;
      string id; d.GetId(out id);
      var k = Key(2); var v = new TsPropVar { vt = 31, p = Marshal.StringToCoTaskMemUni(to) };
      try { Marshal.ThrowExceptionForHR(((ITsPolicyConfig)new TsPolicyConfigCom()).SetPropertyValue(id, 0, ref k, ref v)); }
      finally { Marshal.FreeCoTaskMem(v.p); }
      return Prop(d, 14);
    }
    return null;
  }
}
"@

function Install-VBCable {
    $saved = @{}
    foreach ($flow in 0, 1) { foreach ($role in 0, 1, 2) { $saved["$flow/$role"] = [TsAudio]::GetDefault($flow, $role) } }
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
            if ($id -and [TsAudio]::GetDefault($flow, $role) -ne $id) {
                [TsAudio]::SetDefault($id, $role); Log "restored default $flow/$role -> $id"
            }
        }
    }
    Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue
}

try {
    Log "---- start"
    if (Test-VBCable) {
        Log "VB-Cable already installed"
    } else {
        Install-VBCable
        if (-not (Test-VBCable)) { Log "VB-Cable endpoints not found after setup"; exit 1 }
    }
    # A failed rename is cosmetic: never fail the installation because of it.
    try {
        $name = [TsAudio]::RenameCable(0, $DefaultMicName, $NewMicName)
        if ($name) { Log "renamed '$DefaultMicName' -> $name" } else { Log "no '$DefaultMicName' endpoint left to rename" }
    } catch { Log "rename skipped: $_" }
    Log "done"
    exit 0
} catch {
    Log "ERROR: $_"
    exit 1
}
