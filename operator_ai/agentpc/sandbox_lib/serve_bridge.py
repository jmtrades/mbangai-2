"""Inside a member-app sandbox (grokparity2-v1): start the member's app, wait until it listens on 127.0.0.1:$PORT, then expose it as
the ONE unix socket /run/apc/app.sock (the host's only way in; the sandbox itself has no network). Child output -> /run/apc/app.log
(capped). Exits when the app exits."""
import os, socket, subprocess, sys, threading, time

PORT = int(sys.argv[1]); ARGV = sys.argv[2:]
MODS = {"uvicorn", "flask", "gunicorn", "hypercorn", "pytest", "streamlit", "waitress-serve"}
LOG, SOCK, CAP = "/run/apc/app.log", "/run/apc/app.sock", 400_000

def pump(src, dst):
    try:
        while True:
            b = src.recv(65536)
            if not b: break
            dst.sendall(b)
    except OSError: pass
    finally:
        for s in (src, dst):
            try: s.shutdown(socket.SHUT_RDWR)
            except OSError: pass

def main():
    lg = open(LOG, "ab", buffering=0); os.chmod(LOG, 0o644)
    argv = list(ARGV)
    if argv and argv[0] in MODS: argv = ["python3", "-m", argv[0]] + argv[1:]   # venv console scripts carry the host's venv path in their #!
    try:
        p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd="/home/agent")
    except OSError as e:
        lg.write(f"[runner] couldn't start {argv[0]!r}: {e}\n".encode()); return 1
    def logpump():
        n = 0
        for line in iter(p.stdout.readline, b""):
            if n < CAP: lg.write(line[:2000]); n += len(line)
    threading.Thread(target=logpump, daemon=True).start()
    t0 = time.time()
    while p.poll() is None:
        try: socket.create_connection(("127.0.0.1", PORT), timeout=1).close(); break
        except OSError: time.sleep(0.25)
        if time.time() - t0 > 60: lg.write(b"[runner] the app did not start listening on $PORT within 60s\n"); p.kill(); return 1
    if p.poll() is not None: lg.write(f"[runner] the app exited with code {p.returncode} before it started listening\n".encode()); return 1
    try: os.unlink(SOCK)
    except OSError: pass
    srv = socket.socket(socket.AF_UNIX); srv.bind(SOCK); os.chmod(SOCK, 0o666); srv.listen(64)
    lg.write(f"[runner] app is up on port {PORT}\n".encode())
    live = threading.BoundedSemaphore(48)
    def serve():
        while True:
            c, _ = srv.accept()
            if not live.acquire(blocking=False): c.close(); continue
            def one(c=c):
                try:
                    u = socket.create_connection(("127.0.0.1", PORT), timeout=5); u.settimeout(None)
                    a = threading.Thread(target=pump, args=(c, u), daemon=True); a.start(); pump(u, c); a.join(5)
                except OSError: pass
                finally:
                    c.close(); live.release()
            threading.Thread(target=one, daemon=True).start()
    threading.Thread(target=serve, daemon=True).start()
    p.wait()
    lg.write(f"[runner] the app exited with code {p.returncode}\n".encode())
    return 0

if __name__ == "__main__":
    sys.exit(main())
