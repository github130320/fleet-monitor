"""Simulate delivery vans that each send one UDP message per second."""
import argparse
import csv
import json
import os
import random
import socket
import threading
import time

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--vans", type=int, default=20)
parser.add_argument("--duration", type=int, default=60, help="messages per van, one per second")
parser.add_argument("--out", default="data/udp_sent.csv")
parser.add_argument("--port", type=int, default=5005)
args = parser.parse_args()

os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
f = open(args.out, "w", newline="")
writer = csv.writer(f)
writer.writerow(["van_id", "seq", "sent_ns", "bytes"])
lock = threading.Lock()  # only one thread may write to the CSV at a time


def run_van(van_id):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    lat, lon = 40.64, -8.65  # Aveiro
    # Spread the vans over the second, so they do not all send at once.
    start = time.monotonic() + van_id / args.vans

    for seq in range(args.duration):
        # Sleep until a fixed time. A plain sleep(1) would slowly drift.
        time.sleep(max(0, start + seq - time.monotonic()))
        lat += random.uniform(-0.0002, 0.0002)
        lon += random.uniform(-0.0002, 0.0002)

        m = {"van_id": van_id, "seq": seq, "sent_ns": time.time_ns(),
             "lat": round(lat, 6), "lon": round(lon, 6), "status": "delivering"}
        data = json.dumps(m).encode()
        sock.sendto(data, ("127.0.0.1", args.port))

        with lock:
            writer.writerow([van_id, seq, m["sent_ns"], len(data)])
            f.flush()


threads = [threading.Thread(target=run_van, args=(i,)) for i in range(1, args.vans + 1)]
for t in threads:
    t.start()
print(f"{args.vans} vans sending for {args.duration} seconds...")
for t in threads:
    t.join()
f.close()
print(f"Sent {args.vans * args.duration} messages, saved to {args.out}")
