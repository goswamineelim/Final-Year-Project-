#!/usr/bin/env bash
# Run every exported flight with every scheduler. Finished runs are kept, so it can be resumed.
# Usage: bash ns3/run_flights.sh [folder] [parallel runs]
set -euo pipefail
folder=$(realpath "${1:-results/ns3}")
jobs=${2:-4}
program=$(ls "${NS3_DIR:-$HOME/fyp/ns-3}"/build/scratch/uav-endurance/ns3*-uav-cell-*)
duration=$(cat "$folder/duration")

run() {
    local flight=$1 scheduler=$2 name load seed out
    name=$(basename "$flight" .csv)
    IFS=_ read -r _ load seed <<<"$name"
    out="$folder/ns3_${scheduler}_${load}_${seed}.csv"
    [[ -s $out ]] && return
    "$program" --flight="$flight" --scheduler="$scheduler" --duration="$duration" \
        --seed="$((seed + 1))" --out="$out.part"
    mv "$out.part" "$out"
}
export -f run
export folder program duration

for flight in "$folder"/flight_*.csv; do
    for scheduler in Endurance SRPT MR PF RR; do
        printf '%s\0%s\0' "$flight" "$scheduler"
    done
done | xargs -0 -n 2 -P "$jobs" bash -c 'run "$@"' _
