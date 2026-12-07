A diagnostic tool built in Python (`pyserial` and `tkinter`) to test USB-C IEC (IEC 62056-21 / 1107) optical probes for intermittent connection 
drops during cable movement. This tool automatically detects new virtual serial (aka `COM`) ports (such as FT232R USB UART probes), runs a timed stability check with active serial polling, 
beeps and flags drops without false restarts on brief reconnect flickers, and tracks session pass/fail counts per client and batch.
