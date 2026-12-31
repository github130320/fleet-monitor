# Delivery Fleet Network Monitor

**When a city network is slow or loses data, which is better for sending van updates: UDP or MQTT?**

Delivery vans keep telling a server where they are. On a bad network, some of these updates come late or never arrive. In this project, 20 simulated vans send their position every second, and I measure what happens with two ways of sending: UDP and MQTT.

## The two ways of sending

- **UDP** is like shouting a message once. It is fast, but nobody checks that it was heard.
- **MQTT** is like registered mail. A post office in the middle (the *broker*) passes each message on. MQTT runs over TCP, which sends lost data again. It is safer, but can be slower.

## The short answer

| With 50 ms delay and 10% packet loss | UDP | MQTT |
|---|---|---|
| Messages lost | 10.6% | **0%** |
| Typical time to arrive (median) | **50 ms** | 149 ms |
| Slowest message in any run | **51 ms** | 11.4 s |

The 11.4 s comes from one of three runs. In the other two, the slowest message took 2.0 s and 2.6 s ([what happened](#why-did-one-message-take-114-seconds)).

- **Use UDP for live positions on a map.** If one is lost, a new one comes a second later.
- **Use MQTT for events that must not disappear,** such as "parcel delivered".

## Architecture

```mermaid
flowchart LR
    V["20 simulated vans<br/>1 message per second each"]
    B["Mosquitto<br/>MQTT broker"]
    U["UDP receiver<br/>server_udp.py"]
    M["MQTT receiver<br/>server_mqtt.py"]
    C[("CSV files<br/>sent and received")]
    A["analyze.py"]
    G["Tables and graphs"]

    V -->|"UDP: one trip"| U
    V -->|"MQTT: first trip"| B
    B -->|"MQTT: second trip"| M
    V -.->|"log of sent messages"| C
    U --> C
    M --> C
    C --> A --> G
```

Everything runs on one computer, so all times come from the same clock. The Linux tool `tc netem` makes the network slow or loses packets on purpose. It affects every trip a message makes: one for UDP and two for MQTT.

### What happens when a packet is lost?

**UDP:** the message is gone, and the van does not know.

```mermaid
sequenceDiagram
    participant V as Van
    participant R as Receiver
    V->>R: Position 1
    V--xR: Position 2 (lost)
    V->>R: Position 3
    Note over V,R: Position 2 never arrives
```

**MQTT:** TCP sends the lost data again, so it arrives late instead of never.

```mermaid
sequenceDiagram
    participant V as Van
    participant B as Broker
    participant R as Receiver
    V--xB: Position 2 (lost)
    Note over V,B: No confirmation comes back
    V->>B: TCP sends the data again
    B-->>V: Confirmed
    B->>R: Position 2
    R-->>B: Confirmed
    Note over B,R: Position 2 arrives late
```

MQTT runs over TCP. In these tests, TCP detects lost packets and sends them again. MQTT QoS 1 adds a confirmation for each message, which matters mainly when a connection breaks. No connection broke in these tests, so that case was not tested.

### How the tests run

```mermaid
flowchart LR
    S["Set the network<br/>delay and loss"] --> R["Start the receiver<br/>and broker"]
    R --> V["Vans send<br/>for 60 seconds"]
    V --> W["Wait 10 seconds<br/>for late messages"]
    W --> D["Save the CSV files"]
    D -->|"next of 30 runs"| S
```

There are 5 network conditions, 2 protocols and 3 repeats, which makes 30 runs. `run_tests.py` does all of this by itself.

## Results in graphs

### How many messages have arrived, and when?

![Share of sent messages that had arrived after a given time](results/arrival_over_time.png)

Higher is better, and further left is faster. UDP (blue) rises quickly and then stays flat, because lost messages never arrive. MQTT (orange) is slower but reaches 100%. With 50 ms delay and 10% loss, MQTT passes UDP after about half a second.

### All five tests

![Latency, jitter and loss for every run](results/overview.png)

Without packet loss, both protocols delivered everything. MQTT took about twice as long because each message makes two trips. With packet loss, UDP lost messages and MQTT became uneven.

## Results in numbers

Each value is the middle one of three runs, with 1,200 messages per run.

| Test | Network | Protocol | Lost | Median latency | 95th percentile | Jitter | Arrived within 1 s |
|---|---|---|---|---|---|---|---|
| 1 | Normal | UDP | 0% | 0.4 ms | 0.5 ms | 0.1 ms | 100% |
| | | MQTT | 0% | 0.9 ms | 1.3 ms | 0.2 ms | 100% |
| 2 | 50 ms delay | UDP | 0% | 50.4 ms | 50.6 ms | 0.1 ms | 100% |
| | | MQTT | 0% | 101.0 ms | 101.6 ms | 0.5 ms | 100% |
| 3 | 200 ms delay | UDP | 0% | 200.5 ms | 200.7 ms | 0.1 ms | 100% |
| | | MQTT | 0% | 401.6 ms | 402.1 ms | 0.3 ms | 100% |
| 4 | 5% loss | UDP | 4.3% | 0.4 ms | 0.6 ms | 0.1 ms | 95.8% |
| | | MQTT | 0% | 1.4 ms | 207.8 ms | 34.4 ms | 100% |
| 5 | 50 ms delay, 10% loss | UDP | 10.6% | 50.5 ms | 50.7 ms | 0.1 ms | 89.4% |
| | | MQTT | 0% | 149.4 ms | 795.5 ms | 195.7 ms | 96.3% |

What the words mean:

- **Latency:** how long a message takes to arrive. The *median* is the typical case.
- **95th percentile:** 95% of messages were at least this fast. It shows how bad the slow ones are.
- **Jitter:** how much the latency changes from one message to the next.
- **Arrived within 1 s:** messages that came before the van's next update was due.

UDP latency only counts messages that arrived, so read it together with the "Lost" column.

Throughput (message data received) was about 2.3 kB/s in every test, except UDP with packet loss: 2.2 kB/s in test 4 and 2.1 kB/s in test 5.

### Why did one message take 11.4 seconds?

It happened in Test 5, run 3, to one van. Van 15 sent message 2, and it arrived 11.4 s later. Its messages 3 to 12 were stuck behind it, and all of them arrived within 0.2 s of message 2. Messages from other vans kept arriving during this time, so the problem was on van 15's own connection to the broker.

This fits how TCP works. It delivers data in order, so one missing piece holds back everything after it. If the repeated packet is lost too, TCP waits longer before each new try. I did not record the packets, so this is the likely cause and not a proven one.

All numbers: [summary.csv](results/summary.csv) and [per_run.csv](results/per_run.csv).

## Files

| File | What it does |
|---|---|
| `van_udp.py`, `van_mqtt.py` | Simulate 20 vans and save every message they send |
| `server_udp.py`, `server_mqtt.py` | Receive the messages and save when each one arrived |
| `run_tests.py` | Changes the network and runs all 30 tests |
| `analyze.py` | Calculates the results and draws the graphs |
| `mosquitto.conf` | Settings for the MQTT broker |

One message looks like this:

```json
{"van_id": 7, "seq": 152, "sent_ns": 1798729200000000000, "lat": 40.64, "lon": -8.65, "status": "delivering"}
```

## Run it yourself

You need Linux, or Ubuntu on Windows (WSL 2). I used WSL 2 with Python 3.14 and Mosquitto 2.0.22.

```bash
# Install
sudo apt install python3-venv mosquitto
sudo systemctl disable --now mosquitto   # so this project can use its own broker settings
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Check my analysis: use my measurements to make the tables and graphs again
python analyze.py

# Or measure it yourself (about 40 minutes), in a separate folder
sudo .venv/bin/python run_tests.py --data data/my_runs
python analyze.py --data data/my_runs --results data/my_results
```

`run_tests.py` needs `sudo` because it changes the computer's internal network. It sets it back to normal at the end. If it stops halfway, start it again and it skips the finished runs.

The raw measurements are in [data/raw](data/raw). Each run has two files: `_sent.csv` and `_received.csv`. Times are in nanoseconds, and a message that is only in the first file was lost.

## Two problems I found

**1. A delay that was not real.** With a 50 ms delay, MQTT messages took at least 150 ms, but two trips should take 100 ms. The Python MQTT library (paho) sends itself a small wake-up signal through the computer's internal network, so my test slowed that signal too. `van_mqtt.py` now sends it another way that does not use the network.

**2. A queue in the broker.** With a 200 ms delay, typical MQTT latency grew to about 3 seconds in a trial run. The system was holding back small packets to send them together (Nagle's algorithm). Turning this off with `set_tcp_nodelay true` brought it down to about 400 ms. This helps MQTT, so a broker with default settings could do much worse than my results.

## Limitations

- **The network is simulated.** Here, packets are lost at random. Real mobile networks often lose several in a row, and their delay keeps changing.
- **MQTT makes two trips,** so it meets the delay and the loss twice. It is fairer to compare each protocol with its own Test 1. In Test 5, the median rose by 148.5 ms for MQTT and 50.1 ms for UDP.
- **All vans share one connection from the broker to the receiver.** One lost packet can hold up messages from other vans too.
- **There were only three runs per test,** and loss is random. In Test 5, UDP lost between 8.8% and 12.0%.
- **WSL can pause for a moment,** which may explain some single slow messages in tests without packet loss.
- **I tested one setup:** 20 vans, small messages, MQTT QoS 1, no encryption, and no van losing its connection.

## Next step

Test plain TCP without a broker. This would separate the cost of TCP from the cost of the extra trip.
