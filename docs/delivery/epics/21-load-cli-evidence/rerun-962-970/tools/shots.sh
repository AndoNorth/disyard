#!/usr/bin/env bash
export CHROME_DEVTOOLS_AXI_BROWSER_URL=http://172.19.160.1:9329 CHROME_DEVTOOLS_AXI_SESSION=wasm-dag-forge
O=${OBS_DIR:?the output directory}
now=$(date +%s000)
shot() { # file url
  chrome-devtools-axi emulate --viewport 1600x3600x1 >/dev/null 2>&1
  chrome-devtools-axi open "$2" >/dev/null 2>&1
  chrome-devtools-axi wait 15000 >/dev/null 2>&1
  chrome-devtools-axi screenshot "$O/$1" 2>&1 | tail -1
}
g() { echo "http://127.0.0.1:13000/d/$1/$1?from=$2&to=$3&orgId=1&refresh="; }
shot characterization-whole-session.png "$(g characterization 1796305841000 "$now")"
shot characterization-burst-2k.png "$(g characterization 1796306233000 1796308570000)"
shot workers-burst-2k.png "$(g workers 1796306233000 1796308570000)"
shot characterization-step-6-mixed.png "$(g characterization 1796308868000 1796309913000)"
shot paused-jobs-step-7.png "$(g paused-jobs 1796309913000 1796310286000)"
shot characterization-step-12-call-100k.png "$(g characterization 1796310850000 1796312796000)"
shot intake-admission-step-12-call-100k.png "$(g intake-admission 1796310850000 1796312796000)"
shot cluster-health-whole-session.png "$(g cluster-health 1796305841000 "$now")"
shot stack-health-reads-100k.png "$(g stack-health 1796313000000 1796313200000)"
shot stack-health-reads-100k-repeat.png "$(g stack-health 1796313400000 1796313580000)"
