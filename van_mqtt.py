"""Simulate delivery vans that each send one MQTT message (QoS 1) per second."""
import argparse
import csv
import json
import os
import random
import socket
import sys
import threading
import time

import paho.mqtt.client as mqtt

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--vans", type=int, default=20)
parser.add_argument("--duration", type=int, default=60, help="messages per van, one per second")
parser.add_argument("--out", default="data/mqtt_sent.csv")
parser.add_argument("--port", type=int, default=1883)
args = parser.parse_args()


def local_socketpair():
    """A pair of connected sockets that does not use the network."""
    a, b = socket.socketpair()
    a.setblocking(False)
    b.setblocking(False)
    return a, b


# publish() wakes the paho background thread through a socket pair. Paho makes that pair
# with TCP on 127.0.0.1, so our tc delay would slow it down and add a third, fake delay
# to every message. This replaces a private paho function, so requirements.txt pins paho.
mqtt._socketpair_compat = local_socketpair

# Connect every van first, so connection time does not count as message latency.
clients = {}
for van_id in range(1, args.vans + 1):
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"van-{van_id}")
    client.connect_async("127.0.0.1", args.port)
    client.loop_start()  # paho sends, and resends if needed, in a background thread
    clients[van_id] = client

deadline = time.monotonic() + 30
while not all(c.is_connected() for c in clients.values()):
    if time.monotonic() > deadline:
        sys.exit("Could not connect all vans. Is Mosquitto running?")
    time.sleep(0.1)

os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
f = open(args.out, "w", newline="")
writer = csv.writer(f)
writer.writerow(["van_id", "seq", "sent_ns", "bytes"])
lock = threading.Lock()  # only one thread may write to the CSV at a time
not_confirmed = []


def run_van(van_id):
    client = clients[van_id]
    lat, lon = 40.64, -8.65  # Aveiro
    # Spread the vans over the second, so they do not all send at once.
    start = time.monotonic() + van_id / args.vans
    published = []

    for seq in range(args.duration):
        # Sleep until a fixed time. A plain sleep(1) would slowly drift.
        time.sleep(max(0, start + seq - time.monotonic()))
        lat += random.uniform(-0.0002, 0.0002)
        lon += random.uniform(-0.0002, 0.0002)

        m = {"van_id": van_id, "seq": seq, "sent_ns": time.time_ns(),
             "lat": round(lat, 6), "lon": round(lon, 6), "status": "delivering"}
        data = json.dumps(m).encode()
        published.append(client.publish(f"fleet/{van_id}", data, qos=1))

        with lock:
            writer.writerow([van_id, seq, m["sent_ns"], len(data)])
            f.flush()

    # QoS 1: wait (up to 20 s) for the broker to confirm everything before leaving.
    deadline = time.monotonic() + 20
    for info in published:
        info.wait_for_publish(max(0, deadline - time.monotonic()))
        if not info.is_published():
            not_confirmed.append(van_id)
    client.disconnect()
    client.loop_stop()


threads = [threading.Thread(target=run_van, args=(i,)) for i in clients]
for t in threads:
    t.start()
print(f"{args.vans} vans sending for {args.duration} seconds...")
for t in threads:
    t.join()
f.close()
print(f"Sent {args.vans * args.duration} messages, saved to {args.out}")
print(f"Not confirmed by the broker: {len(not_confirmed)}")
