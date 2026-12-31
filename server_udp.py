"""Receive van messages over UDP and save each arrival to a CSV file."""
import argparse
import csv
import json
import os
import socket
import statistics
import time

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--out", default="data/udp_received.csv")
parser.add_argument("--port", type=int, default=5005)
parser.add_argument("--duration", type=float, default=0,
                    help="stop after this many seconds (0 = run until Ctrl+C)")
args = parser.parse_args()

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.bind(("127.0.0.1", args.port))
sock.settimeout(0.5)  # wake up regularly, so we can check the duration

os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
latencies_ms = []
start = time.monotonic()

with open(args.out, "w", newline="") as f:
    writer = csv.writer(f)
    writer.writerow(["van_id", "seq", "sent_ns", "recv_ns", "bytes"])
    print(f"Listening on port {args.port}, saving to {args.out}")
    try:
        while not args.duration or time.monotonic() - start < args.duration:
            try:
                data, _ = sock.recvfrom(2048)
            except socket.timeout:
                continue
            recv_ns = time.time_ns()  # take the time before doing anything else

            m = json.loads(data)
            writer.writerow([m["van_id"], m["seq"], m["sent_ns"], recv_ns, len(data)])
            latencies_ms.append((recv_ns - m["sent_ns"]) / 1e6)

            # Writing to disk is slow, so do it every 20 messages, not every one.
            if len(latencies_ms) % 20 == 0:
                f.flush()
                print(f"{len(latencies_ms)} received, last latency {latencies_ms[-1]:.2f} ms")
    except KeyboardInterrupt:
        pass

if latencies_ms:
    print(f"Received {len(latencies_ms)} messages, "
          f"median latency {statistics.median(latencies_ms):.2f} ms")
else:
    print("Received no messages")
