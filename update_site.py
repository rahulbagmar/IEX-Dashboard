"""Run by GitHub every night (.github/workflows/daily.yml): fetches the day just ended from IEX and rebuilds index.html.
If IEX is not complete yet, waits 10 minutes and tries again, up to 3 times. If IEX does not answer, the page stays as it was."""
import datetime as dt, os, shutil, sys, time
import build_dashboard, fetch_iex as fx

goal = dt.datetime.now(fx.IST).date() - dt.timedelta(days=1)
ok = False
for t in range(3):
    ok = fx.update()
    if ok and fx.complete_to() >= goal:
        break
    if t < 2:
        print("Not complete yet; trying again in 10 minutes.", flush=True)
        time.sleep(600)
build_dashboard.main()
shutil.copyfile(build_dashboard.OUT, os.path.join(fx.ROOT, "index.html"))
if fx.complete_to() < goal:
    print(f"!! IEX data complete only to {fx.complete_to()}, expected {goal}")
    sys.exit(1)                 # shows the run as failed; the data fetched so far is still saved
