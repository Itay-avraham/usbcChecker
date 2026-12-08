import queue
import threading
import time
import tkinter as tk
from tkinter import messagebox, simpledialog
import serial
import serial.tools.list_ports
### Windows-only: winsound is not available on Linux or Mac so this prevents everything from crashing and burning and killing ###
### your laptop (not). The beep() function will just print a bell character instead of making a sound. ###
try:
    import winsound
except ImportError:
    winsound = None


def beep(freq, duration_ms):
    if winsound is not None:
        try:
            winsound.Beep(freq, duration_ms)
        except RuntimeError:
            pass
    else:
        print("\a", end="", flush=True)
### End of Windows-only section ###

TEST_DURATION_SEC = 10 # !! CHANGE THIS TO TWEAK THE TEST TIME !!
POLL_INTERVAL_SEC = 0.05   # about 20 checks per second
UNPLUG_STABLE_SEC = 1    # port must stay gone this long to count as unplugged but I am not sure what is windows' timings regarding connection loss for ports


def get_ports():
    return {p.device: p for p in serial.tools.list_ports.comports()}


def beep(freq, duration_ms):
    try:
        winsound.Beep(freq, duration_ms)
    except RuntimeError:
        pass


class CableTestApp:
    def __init__(
        self,
        root: tk.Tk,
        event_queue: queue.Queue,
        retry_event: threading.Event = None,
        next_probe_event: threading.Event = None,
    ): # Init main window
        self.root = root
        self.event_queue = event_queue # thread-safe queue shared with the background worker
        self.retry_event = retry_event if retry_event is not None else threading.Event()
        self.next_probe_event = next_probe_event if next_probe_event is not None else threading.Event()
        self.root.title("Automated Cable Testing App")
        self.root.geometry("460x620") # window size

        # Client Properties
        self.client_name = ""
        self.client_location = ""
        self.total_given = 0
        self.functioning = 0
        self.faulty = 0
        self.uncertain = 0
        self.probe_states = {}
        self.last_probe_state = None
        self.batch_notified = False

        self._build_ui() # create visible widgets
        self.start_new_session() # on startup
        self.root.after(100, self._poll_events) # run after 100ms once main GUI finishes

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

        # creates a container for the pass/fail/uncertain counters + buttons
        counters_frame = tk.Frame(self.root, padx=16, pady=16)
        counters_frame.pack(fill=tk.X)
        counters_frame.columnconfigure(0, weight=1)
        counters_frame.columnconfigure(1, weight=1)
        counters_frame.columnconfigure(2, weight=1)

        tk.Label(counters_frame, text="✓", fg="#1b7f37", font=("Segoe UI", 24, "bold")).grid(row=0, column=0)
        tk.Label(counters_frame, text="✗", fg="#c62828", font=("Segoe UI", 24, "bold")).grid(row=0, column=1)
        tk.Label(counters_frame, text="?", fg="#b26a00", font=("Segoe UI", 24, "bold")).grid(row=0, column=2)

        tk.Label(counters_frame, text="Functioning", font=("Segoe UI", 12)).grid(row=1, column=0)
        tk.Label(counters_frame, text="Faulty", font=("Segoe UI", 12)).grid(row=1, column=1)
        tk.Label(counters_frame, text="Uncertain", font=("Segoe UI", 12)).grid(row=1, column=2)

        self.lbl_func = tk.Label(counters_frame, text="0", font=("Segoe UI", 22, "bold"), relief=tk.SOLID, width=6, bd=1)
        self.lbl_func.grid(row=2, column=0, pady=6)

        self.lbl_faulty = tk.Label(counters_frame, text="0", font=("Segoe UI", 22, "bold"), relief=tk.SOLID, width=6, bd=1)
        self.lbl_faulty.grid(row=2, column=1, pady=6)

        self.lbl_uncertain = tk.Label(counters_frame, text="0", font=("Segoe UI", 22, "bold"), relief=tk.SOLID, width=6, bd=1)
        self.lbl_uncertain.grid(row=2, column=2, pady=6)

        self.lbl_status = tk.Label(self.root, text="Waiting for probe...", font=("Segoe UI", 10), fg="#444444", wraplength=420)
        self.lbl_status.pack(pady=(12, 4))

        # Persistent last test result so failure details stay visible after status changes
        self.lbl_last_result = tk.Label(self.root, text="Last result: -", font=("Segoe UI", 10, "bold"), fg="#222222", wraplength=420)
        self.lbl_last_result.pack(pady=(0, 10))

        # Post-test action buttons: Retry currently connected probe, or acknowledge and move to next probe
        action_bar = tk.Frame(self.root)
        action_bar.pack(pady=(0, 8))

        self.btn_retry = tk.Button(action_bar, text="Retry Probe", width=14, state=tk.DISABLED, command=self._on_retry_clicked)
        self.btn_retry.pack(side=tk.LEFT, padx=6)

        self.btn_ready = tk.Button(action_bar, text="Ready", width=14, state=tk.DISABLED, command=self._on_ready_clicked)
        self.btn_ready.pack(side=tk.LEFT, padx=6)

        # !! temporary buttons to test UI counters before connecting the serial worker !!
        sim_frame = tk.LabelFrame(self.root, text="Manual Check", padx=10, pady=8)
        sim_frame.pack(padx=16, pady=8, fill=tk.X)
        

        tk.Button(sim_frame, text="Manual PASS", command=lambda: self.event_queue.put(("RESULT", "PASS", "Manual PASS", "N/A", False))).pack(side=tk.LEFT, expand=True, padx=4)
        tk.Button(sim_frame, text="Manual FAIL", command=lambda: self.event_queue.put(("RESULT", "FAIL", "Manual FAIL", "N/A", False))).pack(side=tk.RIGHT, expand=True, padx=4)

    def _on_retry_clicked(self):
        self.btn_retry.config(state=tk.DISABLED)
        self.btn_ready.config(state=tk.DISABLED)
        self.lbl_status.config(text="Retrying probe...")
        self.retry_event.set()

    def _on_ready_clicked(self):
        self.btn_retry.config(state=tk.DISABLED)
        self.btn_ready.config(state=tk.DISABLED)
        self.next_probe_event.set()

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
        self.uncertain = 0
        self.probe_states.clear()
        self.last_probe_state = None
        self.batch_notified = False
        self.btn_retry.config(state=tk.DISABLED)
        self.btn_ready.config(state=tk.DISABLED)
        self.lbl_last_result.config(text="Last result: -", fg="#222222")
        self._refresh_labels("Ready. Plug in probe")

    def _refresh_labels(self, status_text: str):
        self.lbl_client.config(text=f"Client Name: {self.client_name}")
        self.lbl_location.config(text=f"Client's Location: {self.client_location}")
        self.lbl_total.config(text=f"Total cables given: {self.total_given}")
        self.lbl_func.config(text=str(self.functioning))
        self.lbl_faulty.config(text=str(self.faulty))
        self.lbl_uncertain.config(text=str(self.uncertain))
        self.lbl_status.config(text=status_text)

    def _apply_result(self, outcome: str, detail: str, serial_id: str, is_retry: bool):
        # use serial_id if unique/present, otherwise fall back to the most recent test state
        key = serial_id if serial_id and serial_id != "N/A" else None
        prev_state = self.probe_states.get(key) if (is_retry and key) else (
            self.last_probe_state if is_retry else None
        )

        if prev_state is None:
            if outcome == "PASS":
                self.functioning += 1
                new_state = "PASS"
            else:
                self.faulty += 1
                new_state = "FAIL"
        elif prev_state == "PASS":
            if outcome == "FAIL":
                self.functioning = max(0, self.functioning - 1)
                self.faulty += 1
                new_state = "FAIL"
            else:
                new_state = "PASS"
        elif prev_state == "FAIL":
            # retrying a previously failed probe moves it to UNCERTAIN (or stays FAIL if explicitly UNCERTAIN isn't triggered)
            # in general the logic is that a FAIL probe can be retried to see if it was a false negative, 
            # and if it passes on retry, it becomes UNCERTAIN until further testing.
            self.faulty = max(0, self.faulty - 1)
            self.uncertain += 1
            new_state = "UNCERTAIN"
            # PASS -> PASS, FAIL -> UNCERTAIN, UNCERTAIN -> PASS/FAIL/UNCERTAIN based on outcome
        elif prev_state == "UNCERTAIN":
            self.uncertain = max(0, self.uncertain - 1)
            if outcome == "PASS":
                self.functioning += 1
                new_state = "PASS"
            elif outcome == "FAIL":
                self.faulty += 1
                new_state = "FAIL"
            else:
                self.uncertain += 1
                new_state = "UNCERTAIN"

        self.last_probe_state = new_state
        if key:
            self.probe_states[key] = new_state

        result_text = f"Last result: {detail} [State: {new_state}]"
        result_color = "#1b7f37" if new_state == "PASS" else ("#b26a00" if new_state == "UNCERTAIN" else "#c62828")
        self.lbl_last_result.config(text=result_text, fg=result_color)
        self._refresh_labels(result_text)

    def _poll_events(self):
        while not self.event_queue.empty():
            event = self.event_queue.get_nowait()

            if isinstance(event, tuple):
                kind = event[0]
                if kind == "STATUS":
                    self.lbl_status.config(text=event[1])
                    continue
                elif kind == "RETRY_READY":
                    self.btn_retry.config(state=tk.NORMAL if event[1] else tk.DISABLED)
                    continue
                elif kind == "READY_PROMPT":
                    self.btn_ready.config(state=tk.NORMAL if event[1] else tk.DISABLED)
                    continue
                elif kind == "RESULT":
                    _, outcome, detail, serial_id, is_retry = event
                    self._apply_result(outcome, detail, serial_id, is_retry)
                else:
                    continue
            else:
                outcome = event
                detail = (
                    "Last result: PASS (Functioning)"
                    if outcome == "PASS"
                    else "Last result: FAIL (Faulty)"
                )
                self._apply_result(outcome, detail, "N/A", False)

            tested = self.functioning + self.faulty + self.uncertain
            if self.total_given > 0 and tested >= self.total_given and not self.batch_notified:
                self.batch_notified = True
                messagebox.showinfo(
                    "Batch Complete",
                    f"All {self.total_given} cables tested.\nFunctioning: {self.functioning} | Faulty: {self.faulty} | Uncertain: {self.uncertain}",
                    parent=self.root,
                )

        self.root.after(100, self._poll_events) # re-registers itself to run again in 100 ms. 
        # Keeping this at the end of _poll_events ensures the next poll is scheduled even if a dialog or exception occurs earlier in the method


# Background thread watching COM ports and pushing status/result events to event_queue
def serial_worker(
    event_queue: queue.Queue,
    retry_event: threading.Event = None,
    next_probe_event: threading.Event = None,
):
    if retry_event is None:
        retry_event = threading.Event()
    if next_probe_event is None:
        next_probe_event = threading.Event()

    baseline = set(get_ports().keys())
    event_queue.put(("STATUS", f"Ready (ignoring {sorted(baseline) or 'none'}). Plug in probe"))

    is_retry = False
    active_port = None
    active_serial = "N/A"

    while True:
        current = get_ports()

        if is_retry and active_port in current:
            port_name = active_port
            serial_id = active_serial
        else:
            is_retry = False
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
            event_queue.put(("RESULT", "FAIL", f"FAIL after {elapsed:.2f}s ({e})", serial_id, is_retry))
        else:
            beep(1400, 120)
            event_queue.put(("RESULT", "PASS", f"PASS — stable for {TEST_DURATION_SEC}s", serial_id, is_retry))

        retry_event.clear()
        next_probe_event.clear()
        event_queue.put(("READY_PROMPT", True))

        # Hold here until the user clicks Retry Probe (when a port is present) or clicks Ready after unplugging
        retried = False
        last_present = None
        while True:
            non_baseline = [dev for dev in get_ports() if dev not in baseline]
            present_now = bool(non_baseline)

            if present_now != last_present:
                event_queue.put(("RETRY_READY", present_now))
                if present_now:
                    event_queue.put(("STATUS", f"Probe detected ({non_baseline[0]}). Click Retry Probe, or unplug and click Ready."))
                else:
                    event_queue.put(("STATUS", "Probe disconnected. Replug to enable Retry Probe, or click Ready for next probe."))
                last_present = present_now

            if retry_event.is_set():
                retry_event.clear()
                if non_baseline:
                    event_queue.put(("RETRY_READY", False))
                    event_queue.put(("READY_PROMPT", False))
                    is_retry = True
                    active_port = non_baseline[0]
                    active_serial = serial_id
                    retried = True
                    break
                else:
                    # Port disappeared right as Retry was clicked; keep Ready enabled
                    event_queue.put(("RETRY_READY", False))
                    event_queue.put(("READY_PROMPT", True))
                    event_queue.put(("STATUS", "Port dropped before retry started. Replug to Retry Probe, or click Ready."))
                    last_present = False

            if next_probe_event.is_set():
                next_probe_event.clear()
                if non_baseline:
                    event_queue.put(("RETRY_READY", True))
                    event_queue.put(("READY_PROMPT", True))
                    event_queue.put(("STATUS", f"Probe still connected ({non_baseline[0]}). Unplug it first, then click Ready."))
                    last_present = True
                else:
                    event_queue.put(("RETRY_READY", False))
                    event_queue.put(("READY_PROMPT", False))
                    is_retry = False
                    active_port = None
                    active_serial = "N/A"
                    event_queue.put(("STATUS", "Ready. Plug in next probe"))
                    break

            time.sleep(0.1)

        if retried:
            continue

def main():
    event_queue = queue.Queue()
    retry_event = threading.Event()
    next_probe_event = threading.Event()
    worker = threading.Thread(
        target=serial_worker,
        args=(event_queue, retry_event, next_probe_event),
        daemon=True,
    )
    worker.start()

    root = tk.Tk()
    CableTestApp(root, event_queue, retry_event, next_probe_event)
    root.mainloop()


if __name__ == "__main__":
    main()