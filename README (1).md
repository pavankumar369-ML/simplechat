# Custom TCP Chat Server

A multi-client chat server built directly on raw TCP sockets — no Flask,
no Socket.IO, no frameworks. Just Python's `socket` module and threads.

## Why I built this

Frameworks hide what's actually happening on the wire. This project was
about opening that box: how does a server accept multiple simultaneous
connections, how do you broadcast a message to everyone *except* the
sender, and how do you deal with the fact that raw TCP is just a stream
of bytes with no concept of a "message" at all?

## What it does

- One server, many clients — each client gets its own handler thread.
- Nickname handshake on connect.
- Broadcast chat: anything one client sends is relayed to everyone else.
- `/who` — lists everyone currently online.
- `/quit` — leave cleanly, and everyone else gets notified.
- Join/leave notifications for all connected clients.
- Thread-safe shared client registry (a `dict` guarded by a `Lock`).

## How it works (the interesting part)

TCP gives you a byte stream, not messages. If two clients each send a
line at nearly the same time, the bytes can arrive in one `recv()` call
or split across several — there's no built-in "this is one chat message"
boundary. This project defines a tiny protocol to solve that:

> **Every message is terminated with `\n`.**

`recv_line()` on the server reads byte-by-byte until it hits `\n`, then
returns the assembled string. It's not the most efficient framing
strategy (production systems usually read larger chunks and split on
delimiters, or prefix messages with a length), but it's the clearest way
to *see* the problem and solve it by hand.

Concurrency: `socket.accept()` blocks until a new client connects. Each
accepted connection is handed off to its own `threading.Thread`, so the
main loop can go straight back to accepting the next one. The shared
`clients` dict (socket → nickname) is the only state touched by multiple
threads, so it's wrapped in a `Lock` to avoid race conditions during
broadcast.

## Running it

Needs nothing beyond the Python standard library (Python 3.10+ for the
`str | None` type hints — drop those if you're on an older version).

**Start the server:**
```bash
python server.py --host 0.0.0.0 --port 5050
```

**Connect a client** (open a new terminal per client):
```bash
python client.py --host 127.0.0.1 --port 5050
```

You'll be prompted for a nickname, then anything you type is broadcast
to every other connected client. Try opening 3+ terminals to see the
multi-client behavior.

**Commands inside the chat:**
- `/who` — list connected users
- `/quit` — disconnect

## Demo

```
$ python client.py
Choose a nickname: alice
Welcome, alice! Type a message and hit enter. Use /quit to leave.
hey bob, you there?
bob: yeah, loud and clear
/who
* Online: alice, bob
/quit
```

Meanwhile bob's terminal shows:
```
Welcome, bob! Type a message and hit enter. Use /quit to leave.
* alice joined the chat
alice: hey bob, you there?
yeah, loud and clear
* alice left the chat
```

## What I'd add with more time

- Message length limits / basic flood protection.
- Private messaging (`/msg <nick> <text>`).
- TLS (currently plaintext — fine for LAN demo, not for real use).
- A `select()`/`asyncio`-based version to compare against the
  thread-per-client model here (different concurrency trade-offs).

## Files

- `server.py` — the chat server
- `client.py` — the chat client
- `smoke_test.py` — a small automated test that spins up two simulated
  clients and asserts broadcast, `/who`, and disconnect notifications
  all behave correctly (used during development, not required to chat)
