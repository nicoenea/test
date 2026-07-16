# Google Maps review cleaner

Bulk-deletes (or masks) every review on **your own** Google Maps profile.
Google exposes no API for this, so the script drives a real Chromium window
with [Playwright](https://playwright.dev/python/) and clicks the same
buttons you would: *Your contributions → Reviews → ⋮ → Delete review*.

## Setup (one time)

```bash
pip install playwright
playwright install chromium
```

## Usage

Run this on your own computer (it opens a browser window you interact with):

```bash
cd maps-review-cleaner

# 1. Sanity check: counts your reviews, changes NOTHING
python cleanup_reviews.py --dry-run

# 2. Test on a few first
python cleanup_reviews.py --limit 3

# 3. Nuke everything
python cleanup_reviews.py
```

On the first run a Chromium window opens — log into your Google account
there, then press Enter in the terminal. The login is saved in
`.gmaps-profile/` (created next to wherever you run the script; keep that
folder private, it holds your session) so later runs skip the login.

### Masking instead of deleting

```bash
python cleanup_reviews.py --mask               # text becomes "a"
python cleanup_reviews.py --mask --mask-text "-"
```

⚠️ Masking only rewrites the review **text**. The review itself, your name,
and the **star rating stay publicly visible** on your profile. If the goal
is a clean profile, plain deletion is what you want.

## Before you run it

- **Deletion is permanent.** If you want a copy of your reviews first,
  export them via [Google Takeout](https://takeout.google.com) →
  "Maps (your places)".
- This only touches **reviews**. Photos, Q&A answers, and edits you
  contributed stay; the same UI has tabs for those if you want them gone too.
- Google redesigns Maps often. If the script stops finding buttons, tweak
  the regex patterns in the `SELECTORS` section at the top of
  `cleanup_reviews.py` — everything is matched by button/menu label.
- Automating your own account is technically against Google's ToS; the
  script runs headed with polite delays, but use at your own risk.
