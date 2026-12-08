# Automated Probe Cable Testing App

A Python (`pyserial` + `tkinter`) desktop utility for testing USB-C IEC (IEC 62056-21 / 1107) optical meter probes for intermittent connection drops during cable movement. The future purpose of this program is to have it run on a Raspberry Pi connected to servo motors to have a (mostly) fully automated testing machine.

## Linux Instructions.

Do note that while the program was tested & developed on a Windows environment, the code is currently fully compatible on Linux systems, with the only Windows exclusive feature being winsound which is wrapped.
As non-root users cannot open /dev/ttyUSB*, If you don't grant permission, serial.Serial() raises PermissionError (a subclass of OSError), which the except (serial.SerialException, OSError) block will falsely count as a failed cable. Fix it by running
`sudo usermod -aG dialout $USER`

## Features

- **Automatic `COM` Port Detection:** Snapshots baseline serial ports at startup and detects newly connected probes (i.e., FT232R USB UART probes which more used for testing here) on Windows without locking out existing ports.
- **Timed Stability Check:** Opens the detected port at `9600` baud and polls (`in_waiting` + `\x00` write/flush) over `TEST_DURATION_SEC` (`10` seconds by default), flagging `FAIL` on `SerialException` or `OSError` and `PASS` if the port stays stable for the full window.
- **Explicit Post-Test Hold (`Ready` Button):** Holds after every test instead of auto-advancing on disconnect, so a flaky probe that drops and reconnects is never falsely registered as a new cable. Clicking **Ready** requires the probe to be unplugged first before scanning for the next one.
- **Persistent Result Display:** Keeps the last `PASS`/`FAIL` outcome—including elapsed time, error details, and probe state—visible on screen even as status prompts update.
- **Session & Batch Tracking:** Prompts for **Client Name**, **Client's Location**, and **Total cables given** on startup or **Reset**, and triggers a one-time **Batch Complete** alert when tested cables reach `total_given`.
- **Dynamic Retry & `Uncertain` State Tracking:** Enables **Retry Probe** whenever a non-baseline port is present during the post-test hold (automatically disabling on disconnect and re-enabling if the probe reconnects or is replugged). Retries update `Functioning`, `Faulty`, and `Uncertain` counts (`PASS → FAIL` moves to `Faulty`; `FAIL` retry moves to `Uncertain`; `Uncertain` retry resolves to `PASS` or `FAIL`).
- **Manual Check Controls:** Includes **Manual PASS** and **Manual FAIL** buttons for testing counter and batch logic without hardware.

## Configuration

Adjust the active constants at the top of `main.py` to match your preferred test bench:

| Constant | Default | Purpose |
| :--- | :--- | :--- |
| `TEST_DURATION_SEC` | `10` | Duration (in seconds) of each stability check |
| `POLL_INTERVAL_SEC` | `0.05` | Delay (in seconds) between serial polls (~20 Hz) |

## Usage

1. Unplug any probe under test before starting the app so its `COM` port is excluded from the startup baseline.
2. Install dependencies (`pyserial`):
   ```bash
   pip install pyserial
   ```
3. Run the app:
   ```bash
   python main.py
   ```
4. Enter the client name, location, and total cable count when prompted.
5. Plug in a probe to start testing. After a test finishes, review the **Last result** line, then either click **Retry Probe** (replugging first if the connection dropped) or unplug the probe and click **Ready** to scan for the next one.

## Planned Hardware Extension (Motorized Rig)

The current version relies on manual cable handling during the test window. Planned next steps include:

- Driving a 2-DOF pan-tilt bracket (two metal-gear servos such as DS3218 or MG996R) via a microcontroller (such as a Raspberry Pi Pico 2) over serial (`START` / `STOP` commands) powered by a dedicated external 5V–6V supply with a shared ground.
- Adding a fixed sacrificial USB-C socket on the baseplate to protect host ports from mechanical wear.
- Validating RF readings.
Below is an example schematic
<img width="2720" height="1530" alt="Sch.Draft_Rasp4" src="https://github.com/user-attachments/assets/36c6f332-41ae-4ce6-ba46-5384d7002ae9" />

