PS-OOSC TESTBED - RASPBERRY PI 4B (VEHICLE / OBU) - STEP BY STEP
=================================================================

The Pi is the vehicle. The MacBook is the RTA and the RSU.
The Pi keeps its current OS: Raspbian GNU/Linux 12 (bookworm), 32-bit (armhf), Python 3.11.2,
user "user", hostname pi-obu. Nothing is reflashed and nothing outside ~/ps-oosc-pi
is changed, except the apt packages listed in step A3.

  STEP A - on the COLLEGE Wi-Fi (internet needed): copy, install, test.
  STEP B - on the TP-Link router Wi-Fi (no internet): measure.

Type every command exactly as shown, then press Enter. Text in <angle brackets> is something you replace,
without the brackets. For example, <MAC_IP> becomes 192.168.0.101.


=============================================================
STEP A - ON THE COLLEGE Wi-Fi (the Pi needs internet here)
=============================================================

A1. Check the Pi is on the internet
    ping -c 3 pypi.org                 (must answer; if not, connect the Pi to the college Wi-Fi first)

A2. Copy the bundle from the pendrive
    The pendrive holds ps-oosc-pi.tar.gz (made on the Mac by scripts/make_pi_bundle.sh).
    Plug the pendrive into the Pi.

    With the desktop: the pendrive opens on its own at /media/user/<PENDRIVE_NAME>.
        ls /media/$USER/                                       (shows <PENDRIVE_NAME>)
        tar xzf /media/$USER/<PENDRIVE_NAME>/ps-oosc-pi.tar.gz -C ~

    Without the desktop: mount it yourself.
        lsblk                                                  (the pendrive is usually sda, partition sda1)
        sudo mkdir -p /mnt/usb
        sudo mount /dev/sda1 /mnt/usb
        tar xzf /mnt/usb/ps-oosc-pi.tar.gz -C ~
        sudo umount /mnt/usb

    You now have the folder ~/ps-oosc-pi. (Unpacking a newer bundle over it is fine.)

A3. Install (about 5 minutes; asks for your password once)
        cd ~/ps-oosc-pi
        bash scripts/pi_setup.sh

    What it does on this 32-bit Pi:
      - apt: python3-venv, python3-pip, libopenblas0-pthread, libgfortran5 (needed by numpy) and
        python3-gmpy2 (gmpy2 has no 32-bit ARM wheel, so Debian's package is used);
      - creates ~/ps-oosc-pi/.venv with --system-site-packages, so the venv can see the apt gmpy2;
      - installs pycryptodome, numpy and pytest from the bundled piwheels wheels (or piwheels/PyPI);
      - if apt cannot install python3-gmpy2, it builds gmpy2 from source instead (apt install libgmp-dev
        libmpfr-dev libmpc-dev python3-dev build-essential, then pip). This takes a few more minutes.
    At the end it prints the installed versions, for example:
        gmpy2         2.1.2      pinned 2.3.2    from debian-apt [GMP 6.2.1]  <-- differs from the laptop's pin
        pycryptodome  4.7.0      pinned 4.7.0    from pip
        numpy         2.4.6      pinned 2.4.6    from pip
        python deps OK
    A different gmpy2 version is expected and fine: it is recorded in every result file.
    It must end with "Setup done".

A4. Run the tests (about 2 minutes)
        .venv/bin/python -m pytest -q
    The last line must say "passed" with no "failed". If something fails, stop here and send the output.

A5. (Optional) A short trial against the Mac, while both are still on the college Wi-Fi:
    start the servers on the Mac (MAC_RUN_README.txt, B3), then on the Pi:
        bash scripts/pi_run_all.sh <MAC_IP> --quick
    It must end with DONE and every step OK. (College networks often block device-to-device traffic;
    if "cannot reach the laptop" appears here, just skip this trial.)


=============================================================
STEP B - ON THE ROUTER Wi-Fi (no internet; run day)
=============================================================

B1. Move the Pi to the TP-Link router Wi-Fi
        sudo nmcli dev wifi connect "<ROUTER_SSID>" password "<ROUTER_PASSWORD>"
        nmcli -t -f active,ssid dev wifi | grep '^yes'          must show the TP-Link network name
        hostname -I                                             the Pi's own IP address on the router
    (To return to the college Wi-Fi later: sudo nmcli con up "<COLLEGE_SSID>")
    Wi-Fi band and channel: the network results in the paper (bench_e2e, bench_testbed, re-run of
    12 Dec 2026) used the 5 GHz band, channel 36 (5180 MHz, 80 MHz wide); the first, aborted run used
    2.4 GHz channel 11. Keep the router on 5 GHz channel 36 for any further network measurement. Check:
        iw dev wlan0 info | grep channel                        must show: channel 36 (5180 MHz)
    Every run records the band, channel, signal, bit rates and Wi-Fi power save automatically
    (env.json: "wifi"; run_info.json: "wifi_channel"; system/wifi_info.txt). SSID and BSSID are not
    recorded in env.json.

B2. Start the servers on the Mac FIRST (MAC_RUN_README.txt, part B). The Mac prints its IP: <MAC_IP>.
    Check from the Pi:
        ping -c 3 <MAC_IP>

B3. Run all measurements with one command
        cd ~/ps-oosc-pi
        bash scripts/pi_run_all.sh <MAC_IP>

    It asks for your password once. Then it runs on its own, in this order:
        clock sync -> pytest (all tests must pass) -> bench_primitives -> bench_phases
        -> clock sync -> bench_e2e (5000 messages back to back + 1000 after 500 ms idle, both modes)
        -> clock sync -> bench_testbed (registration RG1-RG3, revocation-to-rejection, Trace)
        -> clock sync -> scenario (the console demonstration)
    It takes about 1 to 2 hours (longer if it has to run everything again at 600 MHz, see below).
    Do not use the Pi or the Mac while it runs. Keep the Pi cool (heatsink/fan, not in direct sun).

    What it handles by itself:
      * Clock: the router has no internet, so before every network step it sets the Pi's time from the
        Mac (scripts/clock_sync.py) and records the offset.
      * CPU: performance governor; Wi-Fi power saving off during the run (turned back on at the end).
      * Throttling (same rule as the B-FAIL testbed): get_throttled, temperature and clock are logged
        every second. If the Pi throttles at the normal clock, that attempt is moved to
        discarded_normal_clock/, the clock is fixed at 600 MHz (performance governor) and every benchmark
        is run again. The decision is recorded in run_info.json.
      * "UNDER-VOLTAGE detected" means the power supply is too weak: use the official 5.1 V / 3 A supply.

    At the end it prints DONE, an OK/FAILED line for every step, and the file to copy:
        ~/ps-oosc-pi/results/pi_run_<time>.tar.gz

    Options:  --clock 600     run directly at 600 MHz
              --skip-local    only the network steps (bench_e2e, bench_testbed, scenario)
              --e2e-testbed-only   only bench_e2e and bench_testbed, at a fixed 600 MHz (re-run after
                              the 12 Dec 2026 run, whose primitives, phases and scenario are kept):
                                  bash scripts/pi_run_all.sh <MAC_IP> --e2e-testbed-only
                              Takes longer than the scenario: leave the Pi and the router alone.
              --baseline-prims-only   only bench_baseline_prims (pairing and modular exponentiation, used
                              to price the compared schemes), at a fixed 600 MHz. See B3b.
              --quick         a short test run (results NOT for the paper; saved in results/quick/)

    Running it over SSH from the Mac instead of with a keyboard and monitor on the Pi:
        ssh user@pi-obu.local          (or ssh user@<PI_IP>)
        cd ~/ps-oosc-pi
        sudo -n true && echo "sudo needs no password: OK"
        nohup bash scripts/pi_run_all.sh <MAC_IP> > run_all.out 2>&1 &
        tail -f run_all.out                           (Ctrl-C stops only the viewing, not the run)
    nohup keeps the run going if SSH drops, but works only if the sudo check prints OK.
    Otherwise use a keyboard and monitor on the Pi.

B3b. Pairing and modular exponentiation (comparison with other schemes)
    Once, after updating the code from the new bundle (same in-place update as before), install the pairing
    library from the bundle's wheels (no internet needed) and check it:
        cd ~/ps-oosc-pi
        .venv/bin/pip install --no-index --find-links wheels py_arkworks_bls12381==0.5.0
        .venv/bin/python -c "import py_arkworks_bls12381 as a; print(a.GT.pairing(a.G1Point(), a.G2Point()) is not None)"
    With the Mac servers running (only for the clock sync):
        bash scripts/pi_run_all.sh <MAC_IP> --baseline-prims-only
    It runs pytest, then bench_baseline_prims at a fixed 600 MHz, and packs results/pi_run_<time>.tar.gz.

B4. Console screenshots for the paper
    With the Mac servers running:
        cd ~/ps-oosc-pi
        bash scripts/pi_scenario.sh <MAC_IP>
    It prints, phase by phase with the time in ms: registration -> 10 messages ACCEPTED -> tampered message
    REJECTED -> replayed message REJECTED -> RTA revokes the vehicle (new ledger block) -> next message
    REJECTED -> RTA traces the PID and recovers the identity. The last line must be "SCENARIO PASSED".
    Take the screenshot of this terminal (desktop: PrtSc key; over SSH: Cmd+Shift+4 on the Mac), and at
    the same time one of the Mac's server window. The text is also saved in results/scenario_<time>/.
    Make the terminal window wide (at least 120 characters) so that no line wraps.

B4b. Evidence-mode screenshots (--demo, B-FAIL Figs. 7/8 style; the paper's console figure)
    On the Mac:  bash scripts/mac_start_servers.sh --demo     (NOT the normal servers)
    On the Pi:
        cd ~/ps-oosc-pi
        bash scripts/pi_demo.sh <MAC_IP>
    One vehicle session, one short timestamped line per step (no line is longer than 79 characters):
    RG1 -> RG2 -> RG3 -> ledger block; Off-SignCryption token; On-SignCryption; gamma sent; ACCEPT; RTT;
    the SESSION COMPLETE block (t_offsign, t_onsign, t_encode, t_network, t_rsu, t_total); tampered and
    replayed gamma rejected; revocation; next gamma rejected; Trace. The end must say "DEMO PASSED".
    Each run registers a new vehicle; you can run it again for a second screenshot.
    The text is also saved in results/demo_<time>/demo_console.txt. Never run benchmarks against --demo.

B5. Copy the results to the pendrive
    With the desktop:
        cp ~/ps-oosc-pi/results/pi_run_*.tar.gz /media/$USER/<PENDRIVE_NAME>/
        cp -r ~/ps-oosc-pi/results/scenario_* /media/$USER/<PENDRIVE_NAME>/        (if you did B4)
        cp -r ~/ps-oosc-pi/results/demo_* /media/$USER/<PENDRIVE_NAME>/            (if you did B4b)
        sync
    Without the desktop:
        sudo mount /dev/sda1 /mnt/usb
        sudo cp ~/ps-oosc-pi/results/pi_run_*.tar.gz /mnt/usb/
        sudo cp -r ~/ps-oosc-pi/results/scenario_* /mnt/usb/
        sudo cp -r ~/ps-oosc-pi/results/demo_* /mnt/usb/
        sync; sudo umount /mnt/usb
    Or from the Mac (both on the router Wi-Fi):
        scp 'user@pi-obu.local:ps-oosc-pi/results/pi_run_*.tar.gz' ~/Desktop/
    Wait for "sync" to finish before you unplug the pendrive.

B6. Give the Pi back to the lab: switch it to the college Wi-Fi (B1). The governor and clock limits are
    restored at the end of each run; a reboot resets everything else.


TROUBLESHOOTING
---------------
"gmpy2 cannot be imported"
    On the college Wi-Fi run  bash scripts/pi_setup.sh  again. By hand:  sudo apt install python3-gmpy2
    (the .venv must be created by pi_setup.sh, which uses --system-site-packages).
"cannot reach the laptop at <MAC_IP>:5555"
    The Mac servers are not running, the IP is wrong, or the two devices are on different networks.
    Check with  ping -c 3 <MAC_IP>.  On the Mac, allow incoming connections for Python if macOS asks.
    The router must not have "AP isolation" / "client isolation" turned on.
"clock offset to the server is ... ms"
    Set the clock by hand:  sudo .venv/bin/python -m scripts.clock_sync --server <MAC_IP>
"pytest failed: no benchmark is run"
    Send the file results/pi_run_<time>/system/pytest.log back.
A step shows FAILED at the end
    Its log is in results/pi_run_<time>/attempt_*/logs/<step>.log. Copy the whole tarball back anyway.
    To repeat only the network steps:  bash scripts/pi_run_all.sh <MAC_IP> --skip-local
    To repeat only bench_e2e and bench_testbed:  bash scripts/pi_run_all.sh <MAC_IP> --e2e-testbed-only
    Lines "no reply within 10 s -> counted as timeout; reconnecting" are NOT failures: a Wi-Fi stall is
    recorded as a lost message and the run carries on. Only many of them in a row (more than 100 in one
    scenario) stop the step.
"server not on uninterrupted AC power ... run discarded"
    The Mac was on battery or went to sleep: connect the charger and run again.
