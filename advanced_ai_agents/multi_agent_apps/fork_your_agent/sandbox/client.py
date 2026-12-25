"""One HTTP call to the actor, made inside the sandbox by `runsc exec`."""

import http.client
import sys

method, path = sys.argv[1:3]
connection = http.client.HTTPConnection("127.0.0.1", 8080, timeout=250)
connection.request(method, path, sys.stdin.buffer.read() if method == "POST" else None)
response = connection.getresponse()
sys.stdout.buffer.write(f"{response.status}\n".encode() + response.read())
