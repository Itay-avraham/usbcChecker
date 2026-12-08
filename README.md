# Automated Cable Testing App

A Python (`pyserial` + `tkinter`) desktop utility for testing USB-C IEC (IEC 62056-21 / 1107) optical meter probes for intermittent connection drops during cable movement. The future purpose of this program is to have it run on a Raspberry PI connected to servo motors to have a (mostly) fully automated testing machine.

## Features

* **Automatic `COM` Port Detection:** Snapshots baseline serial ports at startup and detects newly connected probes (such as FT232R USB UART probes) on Windows without locking out existing ports.
* **Timed Stability Check:** Opens the detected port at `9600` baud and polls (`in_waiting` + `\x00` write/flush) over `TEST_DURATION_SEC` (`10` seconds by default), flagging `FAIL` on `SerialException` or `OSError` and `PASS` if the port stays stable for the full window.
* **Debounced Unplug Detection:** Waits for non-baseline ports to stay absent for `UNPLUG_STABLE_SEC` (`1` second by default) so brief reconnect flickers do not falsely reset as a clean unplug.
* **Session & Batch Tracking:** Prompts for **Client Name**, **Client's Location**, and **Total cables given** on startup or **Reset**, and triggers a one-time **Batch Complete** alert when tested cables reach `total_given`.
* **Retry & `Uncertain` State Tracking:** Lets you retest the currently connected probe via **Retry Probe** while updating `Functioning`, `Faulty`, and `Uncertain` counts (`PASS → FAIL` moves to `Faulty`; `FAIL` retry moves to `Uncertain`; `Uncertain` retry resolves to `PASS` or `FAIL`).
* **Manual Check Controls:** Includes **Manual PASS** and **Manual FAIL** buttons for testing counter and batch logic without hardware.

## Configuration

Adjust the constants at the top of the script to match your test bench:

| Constant | Default | Purpose |
| :--- | :--- | :--- |
| `TEST_DURATION_SEC` | `10` | Duration (in seconds) of each stability check |
| `POLL_INTERVAL_SEC` | `0.05` | Delay (in seconds) between serial polls (~20 Hz) |
| `UNPLUG_STABLE_SEC` | `1` | Seconds a port must remain absent to count as unplugged |

## Usage

1. Unplug any probe under test before starting the app so its `COM` port is excluded from the startup baseline.
2. Install dependencies (`pyserial`):
   ```bash
   pip install pyserial

## Planned Hardware Extension (Motorized Rig)
The current version relies on manual cable handling during the test window. Planned next steps include:
* Driving a 2-DOF pan-tilt bracket (two metal-gear servos such as DS3218 or MG996R) via a microcontroller (such as a Raspberry Pi Pico 2) over serial (START / STOP commands) powered by a dedicated external 5V–6V supply with a shared ground.
* Adding a fixed sacrificial USB-C socket on the baseplate to protect host ports from mechanical wear.
* Validating RF readings
