#!/bin/bash
# Temporary diagnostic for "slow for a while after waking up": after every wake-up, records for about 3 minutes what
# limits the machine runs with and how fast a fixed piece of work is. Read-only; log: /etc/claw-fixes/diag/resume-probe.log
LOG=/etc/claw-fixes/diag/resume-probe.log
R=/sys/class/powercap
snap() {
  local b0=$(date +%s%N); python3 -c "s=0
for i in range(400000): s+=i*i"; local b1=$(date +%s%N)
  local game=$(ps -eo args | grep -o -m1 "SteamLaunch AppId=[0-9]*" | cut -d= -f2)
  # added 2026-11-26: the slow phase after a long sleep happens with unchanged limits, so also record what the cores
  # actually run at and the processor's own "why am I limited" registers (read-only)
  local cf=$(cat /sys/devices/system/cpu/cpu*/cpufreq/scaling_cur_freq 2>/dev/null | awk '{s+=$1; n++; if($1>m)m=$1} END{printf "%d/%d", s/n/1000, m/1000}')
  local msr=$(python3 - <<'PY'
import os, struct
out = []
for name, reg in (("therm", 0x19C), ("pkgtherm", 0x1B1), ("limreason", 0x64F), ("prochot", 0x1FC), ("hwpreq", 0x774), ("hwpcap", 0x771), ("perfstatus", 0x198)):
    try:
        fd = os.open("/dev/cpu/0/msr", os.O_RDONLY); v = struct.unpack("<Q", os.pread(fd, 8, reg))[0]; os.close(fd)
        out.append("%s=%x" % (name, v))
    except OSError:
        out.append("%s=na" % name)
print(",".join(out))
PY
)
  local ac=$(cat /sys/class/power_supply/A*/online 2>/dev/null | head -1)
  echo "$(date +%T) $1 bench=$(( (b1-b0)/1000000 ))ms game=${game:-none} ac=$ac bat=$(cat /sys/class/power_supply/BAT*/capacity | head -1)% msr=$(( $(cat $R/intel-rapl:0/constraint_0_power_limit_uw)/1000000 ))/$(( $(cat $R/intel-rapl:0/constraint_1_power_limit_uw)/1000000 )) mmio=$(( $(cat $R/intel-rapl-mmio:0/constraint_0_power_limit_uw)/1000000 ))/$(( $(cat $R/intel-rapl-mmio:0/constraint_1_power_limit_uw)/1000000 )) maxpct=$(cat /sys/devices/system/cpu/intel_pstate/max_perf_pct) noturbo=$(cat /sys/devices/system/cpu/intel_pstate/no_turbo) epp=$(cat /sys/devices/system/cpu/cpu0/cpufreq/energy_performance_preference) maxf=$(( $(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_max_freq)/1000 )) online=$(cat /sys/devices/system/cpu/online) prof=$(cat /sys/firmware/acpi/platform_profile) gt=$(cat /sys/class/drm/card0/device/tile0/gt0/freq0/min_freq)-$(cat /sys/class/drm/card0/device/tile0/gt0/freq0/max_freq) act=$(cat /sys/class/drm/card0/device/tile0/gt0/freq0/act_freq) thr=$(cat /sys/devices/system/cpu/cpu0/thermal_throttle/package_throttle_count) temp=$(( $(cat /sys/class/thermal/thermal_zone*/temp | sort -n | tail -1)/1000 )) load=$(cut -d' ' -f1 /proc/loadavg) top=$(ps -eo pcpu,comm --sort=-pcpu | sed -n 2,5p | tr -s ' ' | tr '\n' ';') cpufreq=$cf $msr" >> $LOG
}
if [ "${1:-}" = after ]; then
  modprobe msr 2>/dev/null
  echo "==== $(date '+%F %T') woke up" >> $LOG
  for i in $(seq 1 70); do snap after; sleep 2.4; done
  # keep the log small
  tail -n 1500 $LOG > $LOG.tmp && mv $LOG.tmp $LOG
fi
