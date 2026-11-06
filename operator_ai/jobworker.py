"""scale1: the background process. Runs the job queue workers, chat schedules, goal ticker, the api_v3 scheduler and the leader
heartbeat OUTSIDE the HTTP workers, so web workers are stateless (OPERATOR_ROLE=web) and can be added or restarted freely; their
memory no longer carries job threads. Exactly one job worker is active at a time (the existing leader lock); a second one started
by mistake just waits as a hot standby. Started by scripts/jobworker.sh. SIGTERM -> clean exit (the OS frees the lock at once)."""
import asyncio, os, signal, sys, threading, time

def main():
    os.environ["OPERATOR_ROLE"] = "jobs"
    from . import app as _app_mod, leader
    asyncio.run(_app_mod.app.router.startup())   # same init as an HTTP worker: schema, seeding (leader only), when_leader(_background)
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set()); signal.signal(signal.SIGINT, lambda *_: stop.set())
    print(time.strftime("%F %T"), f"jobworker pid {os.getpid()} role={leader.role()} (leader={leader.is_leader()})", flush=True)
    while not stop.wait(30): pass
    print(time.strftime("%F %T"), "jobworker stopping", flush=True); leader.release(); return 0

if __name__ == "__main__": sys.exit(main())
