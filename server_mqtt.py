"""Receive van messages from the MQTT broker and save each arrival to a CSV file."""
import argparse
import csv
import json
import os
import statistics
import time

import paho.mqtt.client as mqtt

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--out", default="data/mqtt_received.csv")
parser.add_argument("--port", type=int, default=1883)
parser.add_argument("--duration", type=float, default=0,
                    help="stop after this many seconds (0 = run until Ctrl+C)")
args = parser.parse_args()

os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
f = open(args.out, "w", newline="")
writer = csv.writer(f)
writer.writerow(["van_id", "seq", "sent_ns", "recv_ns", "bytes"])
latencies_ms = []


def on_connect(client, userdata, flags, reason_code, properties):
    # Subscribing here means we also subscribe again after a reconnect.
    client.subscribe("fleet/+", qos=1)  # + matches any van number


def on_subscribe(client, userdata, mid, reason_codes, properties):
    print(f"Subscribed, saving to {args.out}. You can start the vans now.", flush=True)


def on_message(client, userdata, msg):
    recv_ns = time.time_ns()  # take the time before doing anything else

    m = json.loads(msg.payload)
    # QoS 1 may deliver a message twice. Save every arrival; analyze.py counts unique ones.
    writer.writerow([m["van_id"], m["seq"], m["sent_ns"], recv_ns, len(msg.payload)])
    latencies_ms.append((recv_ns - m["sent_ns"]) / 1e6)

    # Writing to disk is slow, so do it every 20 messages, not every one.
    if len(latencies_ms) % 20 == 0:
        f.flush()
        print(f"{len(latencies_ms)} received, last latency {latencies_ms[-1]:.2f} ms")


client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="receiver")
client.on_connect = on_connect
client.on_subscribe = on_subscribe
client.on_message = on_message
client.connect("127.0.0.1", args.port)
client.loop_start()  # paho receives messages in a background thread

start = time.monotonic()
try:
    while not args.duration or time.monotonic() - start < args.duration:
        time.sleep(0.5)
except KeyboardInterrupt:
    pass

client.disconnect()
client.loop_stop()
f.close()

if latencies_ms:
    print(f"Received {len(latencies_ms)} messages, "
          f"median latency {statistics.median(latencies_ms):.2f} ms")
else:
    print("Received no messages")
