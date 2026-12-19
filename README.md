# LanLink

LanLink is a free, local Windows remote desktop app. The same app runs on the PC you share and the PC you use to connect. It has no account, subscription, or session timer. It connects directly over a local network or a Tailscale network.

**New user?** Follow the [installation tutorial](INSTALL.md). Download `LanLink-Setup.exe` from the [latest release](https://github.com/LameXDo/lanlink/releases/latest). A portable `LanLink.exe` is also available.

## Use it

1. Copy `LanLink.exe` to both Windows PCs.
2. On the PC you want to control, open the app, select **Share this PC**, and click **Start sharing**. Allow the app through Windows Firewall if prompted.
3. On the other PC, open the app and select **Connect to a PC**. Enter the host's LAN IP or Tailscale IP, port `47822`, and the access code shown on the host. Click **Connect**.
4. On the first connection, compare the certificate fingerprint in the viewer's prompt with the fingerprint shown on the host. Trust it only if they match. The viewer remembers this fingerprint and warns if it changes.
5. Click the remote picture to control it. Use **Send file** on either PC to transfer a file. Received files go to `Downloads\LanLink`.

Text clipboard sync is on by default and can be turned off in the viewer. To end access, click **Stop sharing** on the host or close the host app. The host allows one viewer at a time.

For Tailscale, install and sign in to Tailscale on both PCs, confirm they can reach each other, and use the host's Tailscale IP in LanLink. The PCs do not have to be on the same physical LAN.

If the viewer cannot reach the host, allow LanLink through the host's Windows Firewall. If Windows does not show a firewall prompt, run this in an administrator PowerShell window on the host to allow the app's port from the local subnet and Tailscale IP range:

```powershell
New-NetFirewallRule -DisplayName "LanLink" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 47822 -RemoteAddress LocalSubnet,100.64.0.0/10
```

## Build from source

Install Python 3.15, then run `build.ps1` in PowerShell. It installs the packages in `requirements.txt` and creates `LanLink.exe` in this folder. For development, run `python app.py` after installing the requirements.

## Notes

- The access code is generated locally and saved under `%APPDATA%\LanLink`. Keep it private. To rotate it, close the app and remove the `access_code` entry from `config.json`.
- The host's certificate and key are saved in the same folder. If you delete them, viewers will see a fingerprint change warning.
- The connection is encrypted with TLS. No relay server is involved. Tailscale also encrypts its own network traffic.
- The app runs in the current Windows user session. It cannot control the Windows sign-in screen, UAC secure desktop, or other protected desktops. Some protected video may appear blank.
- The executable is unsigned. Windows may show a publisher warning when opening it.
