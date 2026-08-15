import socket
import time

HOST, PORT = "127.0.0.1", 5050


def connect(nick):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.connect((HOST, PORT))
    prompt = s.recv(1024).decode()
    assert prompt.strip() == "NICK", f"expected NICK prompt, got {prompt!r}"
    s.sendall((nick + "\n").encode())
    welcome = s.recv(1024).decode()
    print(f"[{nick}] handshake:", welcome.strip())
    return s


a = connect("alice")
b = connect("bob")
time.sleep(0.2)

# bob should have seen alice's join broadcast? No: alice joined before bob connected,
# so bob won't see it. Let's have alice send a message and check bob receives it.
a.sendall(b"hello from alice\n")
time.sleep(0.2)
msg = b.recv(1024).decode()
print("[bob] received:", msg.strip())
assert "alice: hello from alice" in msg

b.sendall(b"/who\n")
time.sleep(0.2)
who = b.recv(1024).decode()
print("[bob] /who ->", who.strip())
assert "alice" in who and "bob" in who

a.sendall(b"/quit\n")
time.sleep(0.2)
leave_msg = b.recv(1024).decode()
print("[bob] saw:", leave_msg.strip())
assert "alice left the chat" in leave_msg

b.close()
print("SMOKE TEST PASSED")
