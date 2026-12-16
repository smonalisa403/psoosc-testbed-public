PS-OOSC TESTBED - MACBOOK AIR M2 (RTA + RSU) - STEP BY STEP
==============================================================

The Mac runs the RTA server (Setup with the emulated PUF + biometric msk protection, RG2/RG4 registration,
ledger Register/Revoke, Trace) and the RSU server (registered through RG4; ledger lookup, Un-SignCryption,
US4). The Raspberry Pi is the vehicle (PI_README.txt). On the run day both use the TP-Link Archer C50 Wi-Fi,
which has NO internet. Everything below runs from a plain Terminal (Applications > Utilities > Terminal).

Type every command exactly as shown. Text in <angle brackets> is something you replace.


A. BEFORE THE RUN DAY (on the college Wi-Fi, with internet)
------------------------------------------------------------
1. Build the bundle for the Pi (downloads the Pi's Python wheels):
       cd ~/Documents/ps-oosc-testbed
       bash scripts/make_pi_bundle.sh
   Copy these two files to the pendrive:
       dist/ps-oosc-pi.tar.gz
       dist/PI_README.txt
   (In Finder: Cmd+Shift+G, type ~/Documents/ps-oosc-testbed/dist, then drag the two files to the pendrive.)
   Then, with the Pi also on the college Wi-Fi, do PI_README.txt STEP A on the Pi (copy, install, test).

2. Let the macOS firewall allow the servers (once):
       bash scripts/mac_start_servers.sh
   If macOS asks "Do you want the application python to accept incoming network connections?", click Allow.
   Then press Ctrl-C to stop it.

3. A localhost test, if you like (two Terminal windows):
       window 1:  bash scripts/mac_start_servers.sh --local
       window 2:  bash scripts/pi_run_all.sh 127.0.0.1 --quick
   Window 2 must end with "DONE" and every step OK. Press Ctrl-C in window 1.
   (Quick results go to results/quick/ and are not for the paper.)

4. Settings for the run day:
   - System Settings > Battery: Low Power Mode OFF (and "Prevent automatic sleeping ... when the display is
     off" ON, if shown). The start script also runs caffeinate, which stops the Mac from sleeping.
   - Turn off automatic software updates and Time Machine for the day.


B. RUN DAY
-----------
1. Connect the charger. Keep the lid OPEN for the whole run. Quit other apps (browser, Docker, Zoom, ...).

2. Join the router's Wi-Fi: menu bar > Wi-Fi icon > the TP-Link network. macOS will say
   "No Internet Connection": that is expected.

3. Start the servers:
       cd ~/Documents/ps-oosc-testbed
       bash scripts/mac_start_servers.sh
   It first runs the tests (about 15 s; they must pass), then prints a box like:
       MAC IP ADDRESS ON THE WI-FI (en0, network "TP-Link_XXXX"):
             192.168.0.101
       On the Raspberry Pi, type:
             cd ~/ps-oosc-pi && bash scripts/pi_run_all.sh 192.168.0.101
   Write down the IP address. Check that "power: AC Power" is shown.
   If it says "the Wi-Fi interface has no IPv4 address", you are not on the router Wi-Fi yet (step 2).

4. On the Pi, run the command shown in the box (PI_README.txt, STEP 6).
   Leave this Terminal window open. Every request is printed here with its time in ms:
       RTA | RG2 ...            the RTA's RG2 (msk recovery through biometric + PUF, RID check, issue)
       RTA | IV-F Register ...  new DSMT leaf, new root, new block
       RSU | Un-Sign ... ACCEPT / REJECT (reason)
       RTA | IV-F Revoke ... / IV-F Trace ...
   Do not use the Mac while the Pi is measuring.

5. Console screenshots for the paper: while the Pi runs  bash scripts/pi_scenario.sh <MAC_IP>
   (PI_README.txt, STEP 7), take a screenshot of this Terminal window: Cmd+Shift+4, Space, click the window.
   Make the window wide (at least 160 characters) so that no line wraps.

5b. Evidence-mode screenshots (--demo, the paper's console figure, B-FAIL Figs. 7/8 style): stop the normal
   servers (Ctrl-C), then
       bash scripts/mac_start_servers.sh --demo
   The window is cleared after 5 s and shows the --demo header (git commit, date, host, config sha256,
   P-256, ΔT, |m|, TESTBED note). The Pi runs  bash scripts/pi_demo.sh <MAC_IP>  (PI_README.txt, B4b).
   Every line fits in 80 columns. After each vehicle session a "session end" block and the console note
   are printed. Log: results/testbed_mac/demo_<time>.log. Never run benchmarks against --demo servers.

6. When the Pi prints DONE (and any scenario screenshots are taken), press Ctrl-C here. The servers
   print a summary (verdict counts, ledger height, power events) and save:
       results/testbed_mac/servers_<time>.log            everything printed in this window
       results/testbed_mac/servers_<time>_summary.json   the summary + the Mac's environment record

If the Mac's Terminal shows "WARNING: not on AC power", connect the charger: the Pi's network benchmarks
check the Mac's power history and discard a run that was on battery or asleep.


C. AFTER THE RUN (back on the college Wi-Fi)
--------------------------------------------
1. Put the pendrive in the Mac and import the Pi's results:
       cd ~/Documents/ps-oosc-testbed
       bash scripts/mac_import_pi_run.sh /Volumes/<PENDRIVE_NAME>/pi_run_<time>.tar.gz
   This unpacks everything into results/pi_runs/pi_run_<time>/ and copies the benchmark CSVs of the valid
   attempt into results/raw/. It also prints the clock decision and any failed steps.
   Copy the scenario folders (scenario_<time>/) from the pendrive into results/pi_runs/ as well.

2. The Mac's own logs are already in results/testbed_mac/.

3. Regenerate the tables and figures from results/raw/, results/pi_runs/ and results/testbed_mac/
   with the analysis scripts (README.md, "Regenerating the paper's tables").
