#!/usr/bin/env python3
"""Bulk-delete (or mask) your own Google Maps reviews.

Google has no public API for managing your own Maps reviews, so this script
drives a real browser (Playwright) through the exact same UI you would click
manually: Google Maps -> Your contributions -> Reviews -> (kebab menu) ->
Delete review / Edit review.

Quick start:
    pip install playwright
    playwright install chromium

    python cleanup_reviews.py --dry-run    # just count reviews, touch nothing
    python cleanup_reviews.py              # DELETE every review (recommended)
    python cleanup_reviews.py --mask       # replace each review's text with "a"
    python cleanup_reviews.py --limit 5    # only process the first 5 (test run)

The first run opens a Chromium window: log into your Google account there,
then press Enter in the terminal. The session is stored in ./.gmaps-profile
so you only have to log in once.

Notes:
  * --mask only rewrites the review TEXT. Your star rating, name, and the
    review itself stay publicly visible. If the goal is a clean profile,
    plain deletion (the default) is the way to go.
  * Google changes the Maps DOM regularly. If the script stops finding
    buttons, the regexes in the SELECTORS section below are the knobs to
    adjust -- everything is matched by accessible name (aria-label / text).
  * Consider exporting your reviews first via https://takeout.google.com
    (product: "Maps (your places)") -- deletion is permanent.
"""

import argparse
import re
import sys
import time
from pathlib import Path

try:
    from playwright.sync_api import TimeoutError as PWTimeout
    from playwright.sync_api import sync_playwright
except ImportError:
    sys.exit("Playwright is not installed. Run:\n  pip install playwright\n  playwright install chromium")

CONTRIB_URL = "https://www.google.com/maps/contrib/"

# ---------------------------------------------------------------------------
# SELECTORS -- everything is matched by accessible name so it survives most
# cosmetic redesigns. If Google renames something, update the patterns here.
# ---------------------------------------------------------------------------
REVIEWS_TAB = re.compile(r"^reviews$", re.I)
# The three-dot menu on each review card.
MENU_BUTTON = re.compile(r"(actions for|more options|more actions)", re.I)
DELETE_MENU_ITEM = re.compile(r"delete review", re.I)
EDIT_MENU_ITEM = re.compile(r"edit review", re.I)
# Button inside the "Are you sure?" confirmation dialog.
CONFIRM_DELETE_BUTTON = re.compile(r"^delete$", re.I)
# Button that submits an edited review.
SUBMIT_EDIT_BUTTON = re.compile(r"^(post|save|done|update|publish)$", re.I)

ACTION_PAUSE_MS = 1500  # polite delay between actions so Google doesn't throttle
SCROLL_ROUNDS_BEFORE_GIVING_UP = 4


def log(msg: str) -> None:
    print(f"[maps-cleaner] {msg}", flush=True)


def open_reviews_tab(page) -> None:
    page.goto(CONTRIB_URL, wait_until="domcontentloaded")
    page.wait_for_timeout(3000)

    if "accounts.google.com" in page.url or "signin" in page.url.lower():
        log("You are not logged in. Log into Google in the browser window.")
        input("  ... then press Enter here to continue: ")
        page.goto(CONTRIB_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(3000)

    try:
        page.get_by_role("tab", name=REVIEWS_TAB).first.click(timeout=10_000)
    except PWTimeout:
        sys.exit(
            "Could not find the 'Reviews' tab on your contributions page.\n"
            "Make sure you are logged in and the window shows your Maps profile,\n"
            "then re-run. If it keeps failing, Google may have renamed the tab --\n"
            "adjust REVIEWS_TAB at the top of this script."
        )
    page.wait_for_timeout(2000)


def menu_buttons(page):
    return page.get_by_role("button", name=MENU_BUTTON)


def scroll_feed(page) -> None:
    """Scroll the reviews panel to load more cards (the list is lazy-loaded)."""
    buttons = menu_buttons(page)
    if buttons.count() > 0:
        buttons.last.scroll_into_view_if_needed()
        buttons.last.hover()
    page.mouse.wheel(0, 6000)
    page.wait_for_timeout(2000)


def close_any_menu(page) -> None:
    page.keyboard.press("Escape")
    page.wait_for_timeout(400)


def delete_first_review(page) -> bool:
    btn = menu_buttons(page).first
    btn.scroll_into_view_if_needed()
    btn.click()
    try:
        page.get_by_role("menuitem", name=DELETE_MENU_ITEM).first.click(timeout=5000)
        page.get_by_role("button", name=CONFIRM_DELETE_BUTTON).first.click(timeout=5000)
    except PWTimeout:
        close_any_menu(page)
        return False
    page.wait_for_timeout(ACTION_PAUSE_MS)
    return True


def mask_first_review(page, mask_text: str) -> bool:
    btn = menu_buttons(page).first
    btn.scroll_into_view_if_needed()
    btn.click()
    try:
        page.get_by_role("menuitem", name=EDIT_MENU_ITEM).first.click(timeout=5000)
        dialog = page.get_by_role("dialog").first
        textarea = dialog.locator("textarea").first
        textarea.wait_for(timeout=10_000)
        textarea.fill(mask_text)
        dialog.get_by_role("button", name=SUBMIT_EDIT_BUTTON).first.click(timeout=5000)
    except PWTimeout:
        close_any_menu(page)
        # Make sure a half-open edit dialog is gone before the next attempt.
        close_any_menu(page)
        return False
    page.wait_for_timeout(ACTION_PAUSE_MS)
    return True


def count_all_reviews(page) -> int:
    """Scroll to the bottom of the feed and count review cards."""
    last = -1
    stagnant = 0
    while stagnant < SCROLL_ROUNDS_BEFORE_GIVING_UP:
        current = menu_buttons(page).count()
        if current == last:
            stagnant += 1
        else:
            stagnant = 0
            last = current
        scroll_feed(page)
    return max(last, 0)


def main() -> None:
    parser = argparse.ArgumentParser(description="Delete or mask all of your Google Maps reviews.")
    parser.add_argument("--mask", action="store_true",
                        help='rewrite each review\'s text instead of deleting (star rating stays!)')
    parser.add_argument("--mask-text", default="a", help='replacement text for --mask (default: "a")')
    parser.add_argument("--dry-run", action="store_true", help="only count reviews, change nothing")
    parser.add_argument("--limit", type=int, default=0, help="stop after N reviews (0 = all)")
    parser.add_argument("--profile-dir", default=".gmaps-profile",
                        help="browser profile dir that stores your Google login")
    args = parser.parse_args()

    profile_dir = Path(args.profile_dir).resolve()

    with sync_playwright() as pw:
        context = pw.chromium.launch_persistent_context(
            user_data_dir=str(profile_dir),
            headless=False,  # headed on purpose: login + fewer bot checks
            viewport={"width": 1400, "height": 900},
        )
        page = context.pages[0] if context.pages else context.new_page()

        log("Opening your Google Maps contributions page...")
        open_reviews_tab(page)

        if args.dry_run:
            n = count_all_reviews(page)
            log(f"DRY RUN: found {n} review(s). Nothing was changed.")
            context.close()
            return

        action = "mask" if args.mask else "delete"
        processed = 0
        failures = 0
        empty_rounds = 0

        while True:
            if args.limit and processed >= args.limit:
                log(f"Reached --limit {args.limit}, stopping.")
                break

            if menu_buttons(page).count() == 0:
                empty_rounds += 1
                if empty_rounds >= SCROLL_ROUNDS_BEFORE_GIVING_UP:
                    break
                scroll_feed(page)
                continue
            empty_rounds = 0

            ok = mask_first_review(page, args.mask_text) if args.mask else delete_first_review(page)
            if ok:
                processed += 1
                log(f"{action}ed review #{processed}")
            else:
                failures += 1
                log(f"could not {action} a review (attempt {failures}) -- retrying")
                if failures >= 5:
                    log("Too many consecutive failures. Google's UI probably changed; "
                        "see the SELECTORS section at the top of the script.")
                    break
                page.wait_for_timeout(2000)

        log(f"Done. {action}ed {processed} review(s)." +
            (" Some attempts failed -- re-run to catch stragglers." if failures else ""))
        context.close()


if __name__ == "__main__":
    main()
