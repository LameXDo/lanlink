# Install LanLink on two Windows PCs

LanLink runs as one file. You do not need Python to use the download from **Releases**.

## 1. Download the app

1. Open this repository's **Releases** page.
2. Open the latest release and download `LanLink.exe` under **Assets**.
3. Copy `LanLink.exe` to a folder on **both** Windows PCs. Double-click it to open it. Windows may show a publisher warning because the app is unsigned.

## 2. Choose your network

- **Same home or office network:** Use the host PC's local IPv4 address. You can find it by opening PowerShell on the host and running `ipconfig`; look for **IPv4 Address** on the active network adapter.
- **Different networks with Tailscale:** [Install Tailscale for Windows](https://tailscale.com/download/windows) on both PCs and sign in so they are on the same tailnet. On the host, open the Tailscale tray menu and copy its **My address** IPv4 address.

## 3. Start sharing on the host PC

1. In LanLink, open **Share this PC** and click **Start sharing**.
2. Click **Show / Hide** to see the access code. Give the viewer the host IP address and access code.
3. Leave LanLink open. If Windows Firewall asks, allow access on the network you use.

## 4. Connect from the viewer PC

1. Open **Connect to a PC**.
2. Enter the host IP address, port `47822`, and access code. Click **Connect**.
3. On the first connection, compare the certificate fingerprint in the viewer prompt with the fingerprint on the host's **Share this PC** page. Click **Yes** only if they match.
4. Click the remote screen to control it. Text clipboard sync is enabled by default. To send a file, use **Send file** on either PC; received files appear in `Downloads\LanLink`.

Click **Stop sharing** on the host to end access. The host can have one viewer at a time.

## If it does not connect

- Check that both PCs are on the same LAN or Tailscale tailnet and that the host is still sharing.
- Confirm the host IP and port `47822`. For Tailscale, use the IP in the host's Tailscale tray menu.
- Allow inbound TCP port `47822` on the host. If Windows did not prompt, run this in an administrator PowerShell window on the host:

```powershell
New-NetFirewallRule -DisplayName "LanLink" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 47822 -RemoteAddress LocalSubnet,100.64.0.0/10
```

LanLink works in the current Windows user session. Windows sign-in and UAC secure screens cannot be controlled.
