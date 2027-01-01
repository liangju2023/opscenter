"""Report host counters to a local OpsCenter instance without SSH or a listening port."""
import argparse
import http.client
import json
import os
from pathlib import Path
import re
import sys
import time

import psutil

INTERVAL = 10
VOLUME = "/System/Volumes/Data" if sys.platform == "darwin" and os.path.isdir("/System/Volumes/Data") else "/"


def counters(interface):
    return time.monotonic(), psutil.net_io_counters(pernic=True, nowrap=False).get(interface)


def rates(previous, current):
    start, before = previous
    end, after = current
    seconds = end - start
    if not before or not after or seconds <= 0 or seconds > 3 * INTERVAL:
        return None, None
    received = after.bytes_recv - before.bytes_recv
    sent = after.bytes_sent - before.bytes_sent
    if received < 0 or sent < 0:
        return None, None
    return round(received / seconds), round(sent / seconds)


def sample(interface, previous):
    current = counters(interface)
    rx, tx = rates(previous, current)
    memory = psutil.virtual_memory()
    disk = psutil.disk_usage(VOLUME)
    return dict(cpu=psutil.cpu_percent(), cores=psutil.cpu_count(), memory_total=memory.total,
                memory_available=memory.available, disk_total=disk.total, disk_free=disk.free,
                interface=interface, rx=rx, tx=tx), current


def send(port, asset, token, payload):
    # Direct loopback only. Never follow redirects or inherit a system proxy.
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=4)
    try:
        conn.request("POST", f"/api/v1/assets/{asset}/metrics", json.dumps(payload), headers={
            "Authorization": "Bearer " + token, "Content-Type": "application/json",
        })
        return conn.getresponse().status
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("asset", type=int)
    parser.add_argument("interface")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--token-file", type=Path, required=True)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    token = args.token_file.read_text().strip()
    if not re.fullmatch("[0-9a-f]{64}", token):
        parser.error("凭据格式有误")
    if args.interface not in psutil.net_io_counters(pernic=True):
        parser.error("请检查采集网卡名")
    previous = counters(args.interface)
    psutil.cpu_percent()
    last_status = None
    delay = 1
    while True:
        time.sleep(delay)
        started = time.monotonic()
        try:
            payload, previous = sample(args.interface, previous)
            status = send(args.port, args.asset, token, payload)
        except (OSError, http.client.HTTPException, psutil.Error):
            status = "采样失败或本地服务不可用"
        if last_status != status:
            print(time.strftime("%Y-%m-%d %H:%M:%S"), "资产", args.asset, "上报结果", status, flush=True)
            last_status = status
        if args.once or status in (401, 403, 404, 422):
            return 0 if status == 201 else 1
        delay = max(1, INTERVAL - (time.monotonic() - started))


if __name__ == "__main__":
    sys.exit(main())
