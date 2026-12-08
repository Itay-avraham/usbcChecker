import queue
import threading
import time
import tkinter as tk
from tkinter import messagebox, simpledialog
import winsound
import serial
import serial.tools.list_ports

TEST_DURATION_SEC = 10 # !! CHANGE THIS TO TWEAK THE TEST TIME !!
POLL_INTERVAL_SEC = 0.05   # about 20 checks per second
UNPLUG_STABLE_SEC = 1    # Port must stay gone this long to count as unplugged but I am not sure what is windows' timings regarding connection loss for ports


def get_ports():
    return {p.device: p for p in serial.tools.list_ports.comports()}


def beep(freq, duration_ms):
    try:
        winsound.Beep(freq, duration_ms)
    except RuntimeError:
        pass


def wait_until_unplugged(baseline):
    """Wait until no non-baseline port is present continuously for UNPLUG_STABLE_SEC."""
    gone_since = None
    while True:
        active = [dev for dev in get_ports() if dev not in baseline]
        if not active:
            if gone_since is None:
                gone_since = time.time()
            elif time.time() - gone_since >= UNPLUG_STABLE_SEC:
                return
        else:
            gone_since = None
        time.sleep(0.1)


class CableTestApp:
    def __init__(self, root: tk.Tk, event_queue: queue.Queue): # Init main window
        self.root = root
        self.event_queue = event_queue # thread-safe queue shared with the background worker
        self.root.title("Automated Cable Testing App")
        self.root.geometry("460x520") # window size

        # Client Properties
        self.client_name = ""
        self.client_location = ""
        self.total_given = 0
        self.functioning = 0
        self.faulty = 0

        self._build_ui() # create visible widgets
        self.start_new_session() # on startup
        self.root.after(100, self._poll_events) # run after 100ms once main GUI finishes
        self.batch_notified = False

    def _build_ui(self):
        # horizontal container at the top with 12 px horizontal and 10 px vertical padding stretching across the width (fill=tk.X)
        top_bar = tk.Frame(self.root, padx=12, pady=10)
        top_bar.pack(fill=tk.X)

        # adds a Reset button on the left that triggers start_new_session when clicked
        tk.Button(top_bar, text="Reset", width=12, command=self.start_new_session).pack(side=tk.LEFT)
        # adds an Exit button on the right that closes the window and terminates the tkinter event loop
        tk.Button(top_bar, text="Exit", width=12, command=self.root.destroy).pack(side=tk.RIGHT)

        # creates a container below the top bar for client details and cable totals
        info_frame = tk.Frame(self.root, padx=16, pady=8)
        info_frame.pack(fill=tk.X)

        # creates tk.Label widgets with anchor="w" (left-aligned text) and calls .pack(fill=tk.X, ...) to stack them vertically
        self.lbl_client = tk.Label(info_frame, text="Client Name: -", font=("Segoe UI", 11), anchor="w")
        self.lbl_client.pack(fill=tk.X, pady=2)

        self.lbl_location = tk.Label(info_frame, text="Client's Location: -", font=("Segoe UI", 11), anchor="w")
        self.lbl_location.pack(fill=tk.X, pady=2)

        self.lbl_total = tk.Label(info_frame, text="Total cables given: 0", font=("Segoe UI", 12, "bold"), anchor="w")
        self.lbl_total.pack(fill=tk.X, pady=(8, 4))

        # creates a container for the pass/fail counters + buttons
        counters_frame = tk.Frame(self.root, padx=16, pady=16)
        counters_frame.pack(fill=tk.X)
        counters_frame.columnconfigure(0, weight=1)
        counters_frame.columnconfigure(1, weight=1)

        tk.Label(counters_frame, text="✓", fg="#1b7f37", font=("Segoe UI", 24, "bold")).grid(row=0, column=0)
        tk.Label(counters_frame, text="✗", fg="#c62828", font=("Segoe UI", 24, "bold")).grid(row=0, column=1)

        tk.Label(counters_frame, text="Functioning", font=("Segoe UI", 12)).grid(row=1, column=0)
        tk.Label(counters_frame, text="Faulty", font=("Segoe UI", 12)).grid(row=1, column=1)

        self.lbl_func = tk.Label(counters_frame, text="0", font=("Segoe UI", 22, "bold"), relief=tk.SOLID, width=6, bd=1)
        self.lbl_func.grid(row=2, column=0, pady=6)

        self.lbl_faulty = tk.Label(counters_frame, text="0", font=("Segoe UI", 22, "bold"), relief=tk.SOLID, width=6, bd=1)
        self.lbl_faulty.grid(row=2, column=1, pady=6)

        self.lbl_status = tk.Label(self.root, text="Waiting for probe...", font=("Segoe UI", 10), fg="#444444", wraplength=420)
        self.lbl_status.pack(pady=16)

        # !! temporary buttons to test UI counters before connecting the serial worker !!
        sim_frame = tk.LabelFrame(self.root, text="Manual Check", padx=10, pady=8)
        sim_frame.pack(padx=16, pady=8, fill=tk.X)

        tk.Button(sim_frame, text="Manual PASS", command=lambda: self.event_queue.put("PASS")).pack(side=tk.LEFT, expand=True, padx=4)
        tk.Button(sim_frame, text="Manual FAIL", command=lambda: self.event_queue.put("FAIL")).pack(side=tk.RIGHT, expand=True, padx=4)

    def start_new_session(self):
        name = simpledialog.askstring("New Session", "Client Name:", parent=self.root)
        if name is None:
            return
        location = simpledialog.askstring("New Session", "Client's Location:", parent=self.root)
        if location is None:
            return
        total = simpledialog.askinteger("New Session", "Total cables given:", minvalue=0, parent=self.root)
        if total is None:
            return

        self.client_name = name.strip() or "N/A"
        self.client_location = location.strip() or "N/A"
        self.total_given = total
        self.functioning = 0
        self.faulty = 0
        self.batch_notified = False
        self._refresh_labels("Ready. Plug in probe")

    def _refresh_labels(self, status_text: str):
        self.lbl_client.config(text=f"Client Name: {self.client_name}")
        self.lbl_location.config(text=f"Client's Location: {self.client_location}")
        self.lbl_total.config(text=f"Total cables given: {self.total_given}")
        self.lbl_func.config(text=str(self.functioning))
        self.lbl_faulty.config(text=str(self.faulty))
        self.lbl_status.config(text=status_text)

    def _poll_events(self):
        while not self.event_queue.empty():
            event = self.event_queue.get_nowait()

            if isinstance(event, tuple):
                kind = event[0]
                if kind == "STATUS":
                    self.lbl_status.config(text=event[1])
                    continue
                elif kind == "RESULT":
                    _, outcome, detail = event
                else:
                    continue
            else:
                outcome = event
                detail = (
                    "Last result: PASS (Functioning)"
                    if outcome == "PASS"
                    else "Last result: FAIL (Faulty)"
                )

            if outcome == "PASS":
                self.functioning += 1
                self._refresh_labels(detail)
            elif outcome == "FAIL":
                self.faulty += 1
                self._refresh_labels(detail)

            tested = self.functioning + self.faulty
            if self.total_given > 0 and tested >= self.total_given and not self.batch_notified:
                self.batch_notified = True
                messagebox.showinfo(
                    "Batch Complete",
                    f"All {self.total_given} cables tested.\nFunctioning: {self.functioning} | Faulty: {self.faulty}",
                    parent=self.root,
                )

        self.root.after(100, self._poll_events) # re-registers itself to run again in 100 ms. 
        # Keeping this at the end of _poll_events ensures the next poll is scheduled even if a dialog or exception occurs earlier in the method


# Ba background thread watching COM ports and pushing status/result events to event_queue
def serial_worker(event_queue: queue.Queue):
    baseline = set(get_ports().keys())
    event_queue.put(("STATUS", f"Ready (ignoring {sorted(baseline) or 'none'}). Plug in probe"))

    while True:
        current = get_ports()
        new_ports = [dev for dev in current if dev not in baseline]

        if not new_ports:
            time.sleep(0.2)
            continue

        port_name = new_ports[0]
        info = current[port_name]
        serial_id = info.serial_number or "N/A"
        event_queue.put(("STATUS", f"Testing {port_name} (SN={serial_id}) for {TEST_DURATION_SEC}s..."))

        start_time = time.time()
        try:
            with serial.Serial(
                port_name,
                baudrate=9600,
                timeout=0.1,
                write_timeout=0.1,
            ) as ser:
                while time.time() - start_time < TEST_DURATION_SEC:
                    _ = ser.in_waiting
                    ser.write(b"\x00")
                    ser.flush()
                    time.sleep(POLL_INTERVAL_SEC)
        except (serial.SerialException, OSError) as e:
            elapsed = time.time() - start_time
            beep(700, 350)
            event_queue.put(("RESULT", "FAIL", f"FAIL after {elapsed:.2f}s ({e})"))
            event_queue.put(("STATUS", "Unplug faulty probe to continue..."))
            wait_until_unplugged(baseline)
            event_queue.put(("STATUS", "Ready. Plug in next probe"))
            continue

        beep(1400, 120)
        event_queue.put(("RESULT", "PASS", f"PASS — stable for {TEST_DURATION_SEC}s"))
        event_queue.put(("STATUS", "Unplug probe..."))
        wait_until_unplugged(baseline)
        event_queue.put(("STATUS", "Ready. Plug in next probe"))


def main():
    event_queue = queue.Queue()
    worker = threading.Thread(target=serial_worker, args=(event_queue,), daemon=True)
    worker.start()

    root = tk.Tk()
    CableTestApp(root, event_queue)
    root.mainloop()


if __name__ == "__main__":
    main()