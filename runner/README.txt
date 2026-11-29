SkiIMU runner - lets Claude start bench tests on this PC.

1. Close the Arduino IDE Serial Monitor/Plotter (only one program can use COM3).
2. Double-click start_runner.bat. Leave the black window open.
3. Tell Claude which test to run (or click a test button in the chat).

Claude drops a request into inbox\. The runner only accepts these jobs:
  ports     list serial ports
  selftest  tests\test_system.py
  record    serial_logger.py --duration N (1-3600 s), with or without --calibrate
  axis      axis_check.py on a file in data\raw
  rp2040_bench  python\rp2040_bench.py (automatic RP2040 tests, ~3 min, keep the board still)
  pull      python\pull_runs.py (copy runs off the RP2040; never deletes)
  cancel    stop the running job
Logs and results land in jobs\. Close the window to stop the runner.
