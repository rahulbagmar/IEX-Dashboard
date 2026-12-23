# IEX revenue tracker

Website: https://rahulbagmar.github.io/IEX-Dashboard/

GitHub updates it every night at 12 AM India time (`.github/workflows/daily.yml`), with a catch-up run at 6 AM: it fetches the day just ended from iexindia.com, rebuilds `index.html` and publishes it. To run it now: **Actions → Daily update → Run workflow**.

**Once a month**, when IEX reports its volumes, open `data/inputs.json`, click the pencil, and fill in that month's `tam` and `green` (MU) in place of `null`. The page rebuilds by itself. Until then the month's TAM is shown as provisional.
