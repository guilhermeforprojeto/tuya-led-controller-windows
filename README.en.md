# Tuya LED Controller for Windows — RGB+CCT system tray app

Control compatible Tuya / Smart Life Wi-Fi LED strips from a Windows system tray app using the Tuya Cloud API. Supports power, RGB colors, brightness, white color temperature, optional startup and best-effort shutdown synchronization.

[Full Portuguese setup guide](README.md) · [Tuya cloud setup](docs/configurar-tuya.md)

## Install

1. Install [Python 3.11+ for Windows](https://www.python.org/downloads/windows/) with Python Launcher and Tcl/Tk.
2. Download this repository with **Code → Download ZIP** and extract it.
3. Run `Gerar_executavel.bat`.
4. Open `dist/ControleLED.exe`.
5. In **Configuração**, enter the cloud project's Access ID, Access Secret and your Device ID. Save and test.

The UI is in Portuguese. No prebuilt binary is included in the source package. The Windows build workflow can generate a binary as an Actions artifact.

## Requirements and limits

- Windows 10/11 and a Tuya light controller (RGB+CCT, RGB only or white only). The app reads the commands and ranges the controller reports; strip effects need `scene_data_v2`.
- A valid Tuya Cloud project linked to your app account, with device control permission.
- Internet access on both PC and controller.
- All [Tuya data centers](https://developer.tuya.com/en/docs/iot/api-request?id=Ka4a8uuo1j4t4) are supported. Pick the one used by your project under **Data center do projeto** (default: Western America).
- Other OpenRGB devices (GPU, keyboard, mouse, cooler) can be controlled in the **Outros** tab after enabling **Incluir placa de vídeo, teclado, mouse e outros**. Tabs for hardware the PC does not have stay hidden.
- Credentials are stored as local plaintext in `%APPDATA%/ControleLED/config.json`. Never commit them.
- Phone control: enable it under **Opções → Controlar pelo celular…** and scan the QR code on the same Wi-Fi. Off by default. Anyone with the code can control the LEDs; traffic is plain HTTP, so use trusted networks only. Tuya credentials never reach the phone.
- Startup occurs after user login. Closing the window keeps the tray app running; **Sair** exits.
- LED power-on at startup is optional. Disabled means no change to the existing LED state.
- The **Memórias → Efeitos** menu includes eight fluid presets and three effects that react to the primary display, default audio output, or CPU/GPU temperature. Timed effects have a 0–100% speed slider. Temperature readings use LibreHardwareMonitor or the NVIDIA driver utility when available.
- Windows startup uses your normal account permissions. The **Parar como administrador** action in RGB troubleshooting requests UAC consent for that operation and checks whether the selected processes stopped. The diagnostic lists executable names and PIDs for comparison in Task Manager's **Details** tab.
- Shutdown/restart power-off is best effort, limited to about three seconds. It requires the app running and working internet. It cannot handle forced termination or power loss.
- Optional motherboard and RAM sync through the [OpenRGB](https://openrgb.org/) SDK server (port 6742). Disable Armoury Crate lighting, run OpenRGB as administrator for RAM, start its SDK server, then enable **Sincronizar placa-mãe e memórias** in **Configuração**. In **Geral → Efeitos**, select one or more compatible destinations. Reactive software effects, including **Equalizador**, can drive RAM and motherboard Direct LEDs from the same Windows input capture. The Armoury Crate Aura SDK is not used: current versions enumerate no devices.
- No Bluetooth, offline LAN control or Google Home API.
- API access is subject to Tuya's quotas, expiry and commercial terms.

Tests open the whole app off screen with Tuya, OpenRGB and Windows prompts mocked, so they never reach real LEDs or the network. Native Windows behavior and real application-to-device communication still require hardware validation. This is an independent project, not an official Tuya application.

By Guilherme Santana Santos · [System Bee Solutions](https://systembee.com.br/)

Released under the [MIT License](LICENSE).
