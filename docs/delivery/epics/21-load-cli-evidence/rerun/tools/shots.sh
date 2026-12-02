#!/usr/bin/env bash
export CHROME_DEVTOOLS_AXI_BROWSER_URL=http://172.19.160.1:9329 CHROME_DEVTOOLS_AXI_SESSION=wasm-dag-forge
O=${REPO:?the repository checkout}/docs/delivery/epics/21-load-cli-evidence/rerun/obs
ep() { date -u -d "2026-12-02 $1" +%s000; }
now=$(date +%s000)
shot() { # file dash from to
  chrome-devtools-axi emulate --viewport 1600x3600x1 >/dev/null 2>&1
  chrome-devtools-axi open "http://127.0.0.1:13000/d/$2/$2?from=$3&to=$4&orgId=1&refresh=" >/dev/null 2>&1
  chrome-devtools-axi wait 15000 >/dev/null 2>&1
  chrome-devtools-axi screenshot "$O/$1" 2>&1 | tail -1
}
shot characterization-whole-session.png characterization 1796212309000 "$now"
shot characterization-burst-2k.png characterization "$(ep 11:58:15)" "$(ep 13:48:30)"
shot workers-burst-2k.png workers "$(ep 11:58:15)" "$(ep 13:48:30)"
shot characterization-step-6-mixed.png characterization "$(ep 13:51:08)" "$(ep 14:37:55)"
shot paused-jobs-step-7.png paused-jobs "$(ep 14:37:54)" "$(ep 14:44:00)"
shot characterization-step-12-call-100k.png characterization "$(ep 14:46:00)" "$(ep 15:07:30)"
shot intake-admission-step-12-call-100k.png intake-admission "$(ep 14:46:00)" "$(ep 15:07:30)"
shot cluster-health-whole-session.png cluster-health 1796212309000 "$now"
shot stack-health-reads-100k.png stack-health 1796224000000 1796224300000
