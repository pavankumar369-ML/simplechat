import json
import socket
import time

HOST, PORT = "127.0.0.1", 5050


def send(sock, payload):
    sock.sendall((json.dumps(payload) + "\n").encode())


def recv_line(sock, timeout=2.0):
    sock.settimeout(timeout)
    buffer = b""
    while True:
        chunk = sock.recv(1)
        if not chunk:
            return None
        if chunk == b"\n":
            break
        buffer += chunk
    return json.loads(buffer.decode())


def connect(nick):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.connect((HOST, PORT))
    prompt = recv_line(s)
    assert prompt["type"] == "nick_prompt", prompt
    send(s, {"type": "nick", "nick": nick})
    welcome = recv_line(s)
    assert welcome["type"] == "welcome", welcome
    print(f"[{nick}] welcome: {welcome}")
    return s, welcome["nick"]


alice, alice_nick = connect("alice")
bob, bob_nick = connect("bob")

# bob joining should notify alice
join_evt = recv_line(alice)
print("[alice] saw:", join_evt)
assert join_evt["type"] == "system" and "bob joined" in join_evt["text"]

# alice sends a public chat message -> bob should get it
send(alice, {"type": "chat", "text": "hello from alice"})
chat_evt = recv_line(bob)
print("[bob] got:", chat_evt)
assert chat_evt["type"] == "chat" and chat_evt["text"] == "hello from alice"

# bob asks /who
send(bob, {"type": "cmd", "cmd": "who"})
who_evt = recv_line(bob)
print("[bob] who:", who_evt)
assert who_evt["type"] == "who" and set(who_evt["users"]) == {"alice", "bob"}

# bob private-messages alice
send(bob, {"type": "msg", "to": "alice", "text": "psst, secret"})
priv_to_alice = recv_line(alice)
priv_echo_to_bob = recv_line(bob)
print("[alice] private:", priv_to_alice)
print("[bob] echo:", priv_echo_to_bob)
assert priv_to_alice["type"] == "private" and priv_to_alice["text"] == "psst, secret"
assert priv_echo_to_bob["type"] == "private"

# bob changes nickname
send(bob, {"type": "nick_change", "nick": "bobby"})
nick_evt = recv_line(alice)
print("[alice] saw nick change:", nick_evt)
assert "bob is now known as bobby" in nick_evt["text"]

# a third client should receive chat history on join
send(alice, {"type": "chat", "text": "second public message"})
recv_line(bob)  # bob receives it too, drain

carol = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
carol.connect((HOST, PORT))
recv_line(carol)  # nick_prompt
send(carol, {"type": "nick", "nick": "carol"})
recv_line(carol)  # welcome
history_evt = recv_line(carol)
print("[carol] history:", history_evt)
assert history_evt["type"] == "history" and len(history_evt["messages"]) >= 2

# alice quits -> everyone else notified
send(alice, {"type": "quit"})
time.sleep(0.2)
leave_seen = False
for _ in range(3):
    evt = recv_line(bob)
    if evt and evt.get("type") == "system" and "alice left" in evt.get("text", ""):
        leave_seen = True
        break
print("[bob] leave event seen:", leave_seen)
assert leave_seen

bob.close()
carol.close()
print("\nSMOKE TEST PASSED")
