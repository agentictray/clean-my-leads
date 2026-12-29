#!/usr/bin/env python3
"""clean-my-leads: find the fake leads, then see who to write to first.

  python3 clean_my_leads.py prepare leads.csv --jobs "customer support"   merge, date and flag the list
  python3 clean_my_leads.py boards                 read each company's own site and job board
  python3 clean_my_leads.py next                   print the evidence for the next 20 companies
  python3 clean_my_leads.py report                 apply the rules, write the checked list and the report
  python3 clean_my_leads.py sample                 pick 20 companies for you to label yourself
  python3 clean_my_leads.py score label-me.csv     compare your labels with the verdicts

After the check (in lead_next.py):
  python3 clean_my_leads.py open https://acme.com  read a page and keep it, so a quote can be checked
  python3 clean_my_leads.py research               check the facts you found about one company
  python3 clean_my_leads.py rank --budget          score the real leads, best first
  python3 clean_my_leads.py ads                    read their job ads against your problem
  python3 clean_my_leads.py emails                 check your first email drafts. It never sends them

Standard library only. Reads public pages and follows robots.txt. It never logs
in, sends a form or contacts a lead, and sends no telemetry. It looks up
companies, never people: no name, email or phone number leaves your computer.
"""
import argparse
import concurrent.futures
import csv
import datetime
import glob
import html
import io
import json
import os
import random
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from html.parser import HTMLParser

VERSION = "1.0.1"
UA = "Mozilla/5.0 (compatible; clean-my-leads/2.0)"
OUT = "clean-my-leads"
FRESH_DAYS, OLD_DAYS, RECHECK_DAYS = 30, 90, 14
SMALL = 11  # companies with more ads than this are read last
VERDICTS = ("WRITE", "WAIT", "UNSURE", "DROP")

# Set CLEAN_MY_LEADS_SNAPSHOT to a folder of saved pages to run without network. Used by the demo and the tests.
SNAPSHOT = os.environ.get("CLEAN_MY_LEADS_SNAPSHOT")

COLUMNS = {
    "company": ("company", "company name", "employer", "organization", "organisation", "account", "account name", "business", "business name"),
    "website": ("website", "company website", "domain", "company domain", "url", "company url", "site", "web", "homepage"),
    "board": ("job url", "job link", "job board", "careers page", "careers url", "careers", "posting url", "apply url", "link", "source url", "source"),
    "title": ("job title", "job", "role", "position", "opening", "job name", "posting", "ad title", "title"),
    "date": ("date", "date posted", "posted", "posted at", "posted on", "posted date", "published", "published at", "newest ad", "newest", "signal date", "created", "created at", "first seen"),
    "ads": ("ads", "openings", "job count", "jobs", "open jobs", "number of ads", "postings", "job ads"),
    "email": ("email", "work email", "email address", "contact email", "e-mail"),
}
# These columns mean the rows are people, like a CRM export or a LinkedIn connections file.
PEOPLE = re.compile(r"(?:first|last|full|contact|person|lead|given|family) ?name|surname|name|contact|connected on|linkedin(?: url| profile| profile url)?|person linkedin url")
# These mean the rows are about job ads.
AD_COLUMNS = re.compile(r"(?:job|posting|apply|careers?|ad) (?:url|link|page|board)|(?:date |job )?(?:posted|published)(?: at| on| date)?|ad title|job name|posting|opening|"
                        + "|".join(COLUMNS["ads"]))
PROFILE = re.compile(r"linkedin\.com/(?:in|pub|sales/(?:lead|people))/", re.I)
FREE_MAIL = {"gmail.com", "googlemail.com", "yahoo.com", "hotmail.com", "outlook.com", "live.com", "icloud.com", "aol.com",
             "proton.me", "protonmail.com", "gmx.com", "gmx.de", "mail.com", "yandex.com", "qq.com", "163.com", "libero.it"}
# A link to one of these is not the company's own website.
NOT_THEIRS = ("greenhouse.io", "lever.co", "ashbyhq.com", "workable.com", "smartrecruiters.com", "myworkdayjobs.com", "recruitee.com",
              "teamtailor.com", "personio.de", "personio.com", "bamboohr.com", "breezy.hr", "jazzhr.com", "applytojob.com", "icims.com",
              "linkedin.com", "indeed.com", "glassdoor.com", "ziprecruiter.com", "monster.com", "wellfound.com", "facebook.com",
              "instagram.com", "x.com", "twitter.com", "google.com", "github.com", "crunchbase.com", "linktr.ee", "notion.site")
BY_HAND = ("workable.com", "smartrecruiters.com", "myworkdayjobs.com", "recruitee.com", "teamtailor.com", "personio.de",
           "personio.com", "bamboohr.com", "breezy.hr", "applytojob.com", "icims.com")
TWO_PART = {"co", "com", "org", "net", "gov", "ac", "edu", "ne", "or"}
LEGAL = re.compile(r"\b(?:inc|incorporated|llc|l\.l\.c|ltd|limited|gmbh|ag|sa|s\.a|srl|s\.r\.l|spa|s\.p\.a|bv|b\.v|nv|oy|ab|as|plc|corp|"
                   r"corporation|co|company|pty|pte|kg|se)\b\.?", re.I)

# "(Copy)", "TEST" in capitals and "do not apply" are HR trying the software. The softer words need a look.
TEST_CAPS = re.compile(r"\bTEST\b")
TEST_AD = re.compile(r"\(copy(?: \d+)?\)|^\s*test(?:\s+(?:job|ad|posting|role|position|opening)\b|\s*\d*\s*$)|\bdo not (?:apply|use)\b|"
                     r"\bdummy\b|\blorem ipsum\b|^\s*(?:template|sample job|demo job)\b", re.I)
MAYBE_AD = re.compile(r"\b(?:test|copy|template|demo|sample)\b", re.I)
POOL_AD = re.compile(r"\btalent (?:pool|community|network)\b|\bfuture (?:openings?|opportunit\w+)\b|\bgeneral application\b|\bspontaneous\b|\bspeculative\b", re.I)
REAL_JOB = re.compile(r"\btest(?:ing)? (?:engineer|automation|lead|manager|analyst|technician|developer|architect|driver|pilot|cent)|"
                      r"\bdemo (?:specialist|engineer|manager)|\bcopy (?:editor|chief|writer)|\bsample (?:maker|coordinator|technician)|"
                      r"\btemplate (?:designer|developer)", re.I)

FOR_OTHERS = re.compile(
    r"\b(?:for|on behalf of|to|with|join) (?:one of )?our (?:[\w-]+ ){0,3}clients?\b|\bour client,? (?:is|are|an?|has|based)\b|\bclient of ours\b|"
    r"\bcommission[- ]only\b|\b100% commission\b|\b1099\b|\bbe your own boss\b|\bunlimited (?:earning|income)\b|"
    r"\b(?:staffing|recruitment|recruiting|employment) (?:agency|firm|company|partner|services)\b|\btalent marketplace\b|\bhiring partners?\b|"
    r"\bvirtual assistants? (?:for|to|agency|company)\b|\b(?:outsourced|outsourcing|BPO)\b|\bcontact cent(?:er|re) services\b|"
    r"\bwe (?:place|match|connect|source) (?:[\w-]+ ){0,4}(?:candidates|talent|professionals|companies|workers|assistants)\b", re.I)
FOR_ITSELF = re.compile(r"\bour (?:own )?(?:[\w-]+ )?(?:customers|users|members|patients|guests|shoppers|riders|students|tenants|subscribers|"
                        r"players|readers|listeners|viewers|drivers|passengers|donors|residents|callers)\b", re.I)


def fail(msg):
    sys.exit("clean-my-leads: " + msg)


def path(*parts):
    return os.path.join(OUT, *parts)


def load(name, default=None):
    try:
        with open(path(name), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except ValueError as e:
        fail(f"{path(name)} is not valid JSON: {e}")


def save(name, data):
    os.makedirs(os.path.dirname(path(name)), exist_ok=True)
    with open(path(name), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


# ---------------------------------------------------------------- the list

def host_of(value):
    value = (value or "").strip()
    if not value or " " in value:
        return ""
    if "://" not in value:
        value = "http://" + value
    try:
        host = (urllib.parse.urlsplit(value).hostname or "").lower().rstrip(".")
    except ValueError:
        return ""
    return host if "." in host else ""


def domain_of(value):
    """acme.com for www.acme.com/about, acme.co.uk for shop.acme.co.uk."""
    parts = host_of(value).split(".")
    if len(parts) < 2 or parts[-1].isdigit():
        return ""
    keep = 3 if len(parts) > 2 and len(parts[-1]) == 2 and parts[-2] in TWO_PART else 2
    return ".".join(parts[-keep:])


def is_shared(host):
    return any(host == h or host.endswith("." + h) for h in NOT_THEIRS)


def name_key(name):
    name = LEGAL.sub(" ", (name or "").lower().replace("&", " and "))
    return " ".join(re.findall(r"\w+", name))


def read_table(file):
    if file.lower().endswith((".xlsx", ".xls", ".numbers")):
        fail("save the sheet as CSV first, then run this again.")
    try:
        with open(file, "rb") as f:
            raw = f.read()
    except OSError as e:
        fail(f"can't read {file}: {e.strerror}")
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    first = text.split("\n", 10)[:10]
    delim = max(",;\t|", key=lambda d: max(line.count(d) for line in first))
    rows = [(n, r) for n, r in enumerate(csv.reader(io.StringIO(text), delimiter=delim), 1) if any(c.strip() for c in r)]
    # Some exports start with a few lines of notes, so the header is the first row with the most names we know.
    known = {n for names in COLUMNS.values() for n in names}
    top = max(range(min(len(rows), 10)), key=lambda i: (sum(plain(c) in known or bool(PEOPLE.fullmatch(plain(c))) for c in rows[i][1]), -i), default=0)
    rows = rows[top:]
    if len(rows) < 2:
        fail(f"{file} needs a header row and at least one lead.")
    width = len(rows[0][1])
    return [h.strip() for h in rows[0][1]], [(r + [""] * width)[:width] for _, r in rows[1:]], delim, [n for n, _ in rows[1:]]


def plain(header):
    return re.sub(r"[_\-\s]+", " ", header.lower()).strip()


def find_columns(header, override):
    """Match headers to what we need. Exact names win, in the order they are listed."""
    low = [plain(h) for h in header]
    cols, taken, chosen = {}, set(), set()
    for pair in filter(None, (override or "").split(",")):
        key, _, name = pair.partition("=")
        key, name = key.strip(), name.strip()
        if key not in COLUMNS or name not in header:
            fail(f"--columns: '{pair}' should look like company=Employer. Your columns: {', '.join(header)}")
        cols[key] = header.index(name)
        taken.add(cols[key])
        chosen.add(key)
    for key, names in COLUMNS.items():
        if key in cols:
            continue
        for n in names:
            hit = next((i for i, h in enumerate(low) if h == n and i not in taken), None)
            if hit is not None:
                cols[key] = hit
                taken.add(hit)
                break
    # In a list of people, "Position" or "Job title" is that person's own job, not a job ad.
    theirs = ""
    if "title" in cols and "title" not in chosen and any(map(PEOPLE.fullmatch, low)) and not any(map(AD_COLUMNS.fullmatch, low)):
        theirs = header[cols.pop("title")]
    return cols, theirs


MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}


def day_first(values):
    """True for 28/12/2026, False for 12/28/2026, None when the whole column could be read both ways."""
    seen = [tuple(map(int, m.groups()[:2])) for m in (re.match(r"\s*(\d{1,2})[/.](\d{1,2})[/.]\d{2,4}", v or "") for v in values) if m]
    if any(a > 12 for a, _ in seen):
        return True
    if any(b > 12 for _, b in seen):
        return False
    return None if seen else True


def parse_date(value, today, dayfirst=True):
    """A date, or None. Never guesses: 03/04/2026 stays None when the column doesn't say which way round it is."""
    if value is None:
        return None
    v = str(value).strip()
    try:
        if re.fullmatch(r"\d{10}(?:\d{3})?", v):
            secs = int(v) / (1000 if len(v) == 13 else 1)
            return datetime.datetime.fromtimestamp(secs, datetime.timezone.utc).date()
        m = re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})", v)
        if m:
            return datetime.date(*map(int, m.groups()))
        m = re.match(r"(\d{1,2})[/.](\d{1,2})[/.](\d{4}|\d{2})\b", v)
        if m:
            a, b, y = map(int, m.groups())
            y += 2000 if y < 100 else 0
            if dayfirst is None and a != b:
                return None
            return datetime.date(y, b, a) if dayfirst or a == b else datetime.date(y, a, b)
        m = re.match(r"(\d{1,2})(?:st|nd|rd|th)?[\s-]+([A-Za-z]{3})[a-z]*\.?,?[\s-]+(\d{4})", v)
        if m and m[2].lower() in MONTHS:
            return datetime.date(int(m[3]), MONTHS[m[2].lower()], int(m[1]))
        m = re.match(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})", v)
        if m and m[1].lower() in MONTHS:
            return datetime.date(int(m[3]), MONTHS[m[1].lower()], int(m[2]))
    except (ValueError, OverflowError, OSError):
        return None
    low = v.lower()
    if low in ("today", "just now", "just posted"):
        return today
    if low == "yesterday":
        return today - datetime.timedelta(days=1)
    m = re.match(r"(?:posted )?(\d+)\s*(\+)?\s*(h|hours?|hrs?|d|days?|w|weeks?|mo|months?)\b(?: ago)?", low)
    if m:
        unit = 0 if m[3][0] == "h" else 1 if m[3][0] == "d" else 7 if m[3][0] == "w" else 30
        # "30+ days ago" is at least that old, so it can't count as fresh.
        return today - datetime.timedelta(days=int(m[1]) * unit + (1 if m[2] else 0))
    return None


def ad_kind(title):
    if REAL_JOB.search(title):
        return "ok"
    if TEST_CAPS.search(title) or TEST_AD.search(title):
        return "test"
    return "pool" if POOL_AD.search(title) else "maybe" if MAYBE_AD.search(title) else "ok"


def words(value):
    return [w.strip().lower() for w in (value or "").split(",") if w.strip()]


def has_word(title, wanted):
    t = " ".join(re.findall(r"\w+", title.lower()))
    return any(re.search(r"\b" + re.escape(" ".join(re.findall(r"\w+", w))), t) for w in wanted)


def cmd_prepare(args):
    header, rows, delim, line = read_table(args.list)
    cols, person_job = find_columns(header, args.columns)
    if "company" not in cols and "email" not in cols and any(map(PEOPLE.fullmatch, map(plain, header))) and (
            "website" not in cols or all(PROFILE.search(r[cols["website"]]) or not r[cols["website"]].strip() for r in rows)):
        fail(f"this list has people and no companies, so there's nothing to check. Add a company or website column. Your columns: {', '.join(header)}")
    if "website" in cols and all(PROFILE.search(r[cols["website"]]) or not r[cols["website"]].strip() for r in rows):
        del cols["website"]  # a column of LinkedIn profiles
    if "company" not in cols and "website" not in cols and "email" not in cols:
        fail(f"I can't find the company. Say which column it is, like --columns \"company={header[0]}\". Your columns: {', '.join(header)}")
    today = parse_date(args.today, datetime.date.today()) if args.today else datetime.date.today()
    if not today:
        fail("--today should look like 2026-12-28")
    listed = parse_date(args.exported, today) if args.exported else today
    if not listed:
        fail("--exported should look like 2026-12-28")

    def cell(row, key):
        return row[cols[key]].strip() if key in cols else ""

    signal = args.signal or ("jobs" if "title" in cols or "ads" in cols else "dated" if "date" in cols else "none")
    order = {"dmy": True, "mdy": False}.get(args.dates) if args.dates else day_first([cell(r, "date") for r in rows])
    notes, bad_dates, no_company = [], [], []

    groups, by_domain, by_name = [], {}, {}
    for n, row in enumerate(rows):
        name, site, link, mail = cell(row, "company"), cell(row, "website"), cell(row, "board"), cell(row, "email")
        site, link = ("" if PROFILE.search(x) else x for x in (site, link))  # a person's profile isn't a company
        link = link if host_of(link) else ""  # "Source: Apollo" isn't an address
        # A pasted sheet often has the job board in the website column.
        if site and is_shared(host_of(site)):
            link, site = link or site, ""
        dom = domain_of(site)
        maildom = domain_of(mail.rsplit("@", 1)[1]) if "@" in mail else ""
        from_mail = not dom and maildom and maildom not in FREE_MAIL
        if from_mail:
            dom = maildom
        if not dom and link and not is_shared(host_of(link)):
            dom = domain_of(link)
        key = name_key(name)
        if not key and not dom:
            no_company.append(line[n])
            continue
        same_name = by_name.get(key, []) if key else []
        g = by_domain.get(dom) if dom else None
        if g is None and from_mail and len(same_name) == 1:
            g, dom = same_name[0], ""  # an email address is a weaker clue than the name next to it
        if g is None and dom and len(same_name) == 1 and same_name[0]["weak"]:
            g = same_name[0]
            by_domain.pop(g["domain"], None)
            g["domain"], g["weak"] = "", False
        if g is None:
            # Same name and one side has no website: same company. Two different websites: never merged here.
            g = next((x for x in same_name if not dom or not x["domain"]), None)
            if g and not dom and len(same_name) > 1:
                g = None if any(x["domain"] for x in same_name) else g
        if g is None:
            g = {"id": len(groups) + 1, "name": name or dom, "other_names": [], "domain": "", "host": "", "boards": [], "rows": [], "weak": bool(from_mail),
                 "_ads": {}, "_titles": [], "_dates": [], "flags": []}
            groups.append(g)
        if dom and not g["domain"]:
            g["domain"], by_domain[dom] = dom, g
        if site and domain_of(site) == g["domain"] and not g["host"]:
            g["host"] = host_of(site)
        if key and g not in by_name.setdefault(key, []):
            by_name[key].append(g)
        if name and name != g["name"] and name not in g["other_names"]:
            g["other_names"].append(name)
            if len(name) < len(g["name"]):
                g["other_names"][-1], g["name"] = g["name"], name
        g["rows"].append(n)
        if link and link not in g["boards"] and len(g["boards"]) < 3:
            g["boards"].append(link)
        count = re.sub(r"[^\d]", "", cell(row, "ads"))
        title = cell(row, "title")
        # Two contacts for one ad are one ad.
        ad = (key, title.lower() or (link or n if signal == "jobs" else ""))
        g["_ads"][ad] = max(g["_ads"].get(ad, 0), int(count) if count else 1 if signal == "jobs" else 0)
        if title:
            g["_titles"].append(title)
        raw = cell(row, "date")
        if raw:
            d = parse_date(raw, listed, order)
            if d is None or d > today + datetime.timedelta(days=1):
                bad_dates.append((line[n], raw))
            elif ad_kind(title) != "test":
                g["_dates"].append(d)
        if maildom in FREE_MAIL:
            flag(g, "free_email", "An address in your list is a free one (like Gmail), so it doesn't prove who they work for.")
        elif maildom and g["domain"] and maildom != g["domain"]:
            flag(g, "email_domain", f"Website is {g['domain']} but an email is at {maildom}. Same group, old name or wrong company?")

    for key, same in by_name.items():
        doms = [x["domain"] for x in same]
        if len(same) > 1:
            for x in same:
                flag(x, "name_twin", f"\"{x['name']}\" is in your list with {len(same)} websites ({', '.join(d or 'none' for d in doms)}). Different companies until a page says otherwise.")
    stems = {}
    for g in groups:
        k = name_key(g["name"]).split()
        # Two shared words is a hint, one ("National", "Global") is not.
        if len(k) >= 2 and len(" ".join(k[:2])) >= 8:
            stems.setdefault(" ".join(k[:2]), []).append(g)
    for same in stems.values():
        if len(same) > 1:
            for x in same:
                others = [y for y in same if y is not x]
                x["maybe_same"] = [y["id"] for y in others]
                flag(x, "maybe_same", "May be the same company as " + ", ".join(f"[{y['id']}] {y['name']}" for y in others[:6]) + ".")

    for g in groups:
        g["ads"] = sum(g.pop("_ads").values())
        del g["weak"]
        kinds = [(t, ad_kind(t)) for t in g.pop("_titles")]
        g["test_ads"] = sorted({t for t, k in kinds if k == "test"})
        g["look_ads"] = sorted({t for t, k in kinds if k == "maybe"})
        g["pool_ads"] = sorted({t for t, k in kinds if k == "pool"})
        g["titles"] = list(dict.fromkeys(t for t, k in kinds if k in ("ok", "maybe")))[:12]
        dates = g.pop("_dates")
        g["newest"] = max(dates).isoformat() if dates else None
        if kinds and all(k == "test" for _, k in kinds):
            flag(g, "only_tests", "Every ad in your list looks like a test.")
        if not g["domain"]:
            flag(g, "no_website", "No website in your list, so a namesake can't be ruled out. Find their own site first.")

    groups.sort(key=lambda g: (g["ads"] > SMALL, -(parse_date(g["newest"], today) or datetime.date.min).toordinal(), g["ads"]))
    renumber = {g["id"]: i for i, g in enumerate(groups, 1)}
    for g in groups:
        for f in g["flags"]:
            if f["code"] == "maybe_same":
                f["text"] = re.sub(r"\[(\d+)\]", lambda m: f"[{renumber[int(m[1])]}]", f["text"])
        g["maybe_same"] = [renumber[i] for i in g.get("maybe_same", [])]
        g["id"] = renumber[g["id"]]

    if person_job:
        notes.append(f"PEOPLE: \"{person_job}\" is each person's own job, so I left it out. Is it a job ad? Run again with --columns \"title={person_job}\".")
    if order is None:
        notes.append("DATES: every date reads both ways (3/4 is March or April). They were left out. Ask, then run again with --dates dmy or --dates mdy.")
    elif bad_dates:
        notes.append(f"DATES: {len(bad_dates)} left out (unreadable or in the future), like row {bad_dates[0][0]}: \"{bad_dates[0][1]}\".")
    if no_company:
        notes.append(f"NO COMPANY: rows {', '.join(map(str, no_company[:10]))}{' and more' if len(no_company) > 10 else ''}. They stay in your file as UNSURE.")
    if any(re.search(r"ago|today|yesterday|just", cell(r, "date"), re.I) for r in rows) and not args.exported:
        notes.append("DATES: some say \"days ago\". Counted from today. Older export? Run again with --exported 2026-12-01.")

    # Everything below goes by company number, and a new list has new numbers.
    stale = [f for f in ("sites.json", "scores.csv", "ranking.json") if os.path.exists(path(f))] + [f for d in ("verdicts", "ads", "emails") for f in glob.glob(path(d, "*.json"))]
    if stale and not args.fresh:
        fail(f"{OUT}/ already holds a check. Add --fresh to clear its pages and verdicts, or run this in another folder.")
    for f in stale:
        os.remove(f if os.sep in f else path(f))
    save("companies.json", {"version": VERSION, "list": args.list, "delimiter": delim, "today": today.isoformat(), "signal": signal,
                            "sell": args.sell or "", "jobs": words(args.jobs), "problem": words(args.problem), "rows": len(rows),
                            "no_company": [line.index(n) for n in no_company], "companies": groups})

    twins = sum(any(f["code"] == "name_twin" for f in g["flags"]) for g in groups)
    print(f"{len(rows)} leads, {len(groups)} companies.")
    print("Columns: " + ", ".join(f"{k} = {header[i]}" for k, i in cols.items()))
    print(f"Signal: {signal}" + {"jobs": " (the list is about job ads)", "dated": " (each lead has a date)",
                                 "none": " (no date or job ad, so the verdict says who, not when)"}[signal])
    print(f"Merged: {len(rows) - len(no_company) - len(groups)} rows were the same company again. Same name, different website: {twins}. "
          f"Maybe the same company: {sum(bool(g['maybe_same']) for g in groups)}. Test ads: {sum(len(g['test_ads']) for g in groups)}.")
    big = [g for g in groups if g["ads"] > SMALL]
    if big:
        print(f"Read these last: the {len(big)} with more than {SMALL} ads. Companies that hire for others post the most.")
    for n in notes:
        print(n)
    print(f"Wrote {path('companies.json')}")


def flag(g, code, text):
    if not any(f["code"] == code for f in g["flags"]):
        g["flags"].append({"code": code, "text": text})


# ---------------------------------------------------------------- their own pages

class Page(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "template"}
    LINES = {"p", "div", "li", "br", "h1", "h2", "h3", "h4", "h5", "tr", "section", "article", "header", "time", "dt", "dd", "blockquote"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.text, self.links, self.ld = [], [], []
        self.title = self.description = ""
        self._skip, self._title, self._ld, self._a = 0, False, None, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script" and "ld+json" in (a.get("type") or ""):
            self._ld = []
        if tag in self.SKIP:
            self._skip += 1
        elif tag == "title":
            self._title = not self._skip and not self.title  # icons have titles too
        elif tag == "meta" and (a.get("name") or a.get("property") or "").lower() in ("description", "og:description"):
            self.description = self.description or (a.get("content") or "").strip()
        elif tag == "a" and a.get("href"):
            self._a = [a["href"], ""]
        elif tag in self.LINES:
            self.text.append("\n")
        for k in ("src", "href"):
            if tag in ("iframe", "script") and a.get(k):
                self.links.append((a[k], ""))

    def handle_endtag(self, tag):
        if tag == "script" and self._ld is not None:
            self.ld.append("".join(self._ld))
            self._ld = None
        if tag in self.SKIP:
            self._skip = max(0, self._skip - 1)
        elif tag == "title":
            self._title = False
        elif tag in self.LINES:
            self.text.append("\n")
        elif tag == "a" and self._a:
            self.links.append(tuple(self._a))
            self._a = None

    def handle_data(self, data):
        if self._ld is not None:
            self._ld.append(data)
        elif self._title:
            self.title += data
        elif not self._skip:
            self.text.append(data)
            if self._a:
                self._a[1] += data

    def body(self):
        return re.sub(r"\s*\n\s*", "\n", re.sub(r"[ \t\r\f\v\xa0]+", " ", "".join(self.text))).strip()


def to_page(source):
    p = Page()
    try:
        p.feed(source)
        p.close()
    except (AssertionError, ValueError):
        pass
    return p


class Refused(Exception):
    pass


_locks, _robots, _guard = {}, {}, threading.Lock()


def raw_get(url, limit=12_000_000):
    """Returns (final url, text). Raises OSError or Refused."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not host_of(url) or re.fullmatch(r"[\d.]+", parts.hostname or ""):
        raise Refused("not a public web address")
    if SNAPSHOT:
        base = os.path.realpath(os.path.join(SNAPSHOT, parts.hostname))
        for name in (parts.path.strip("/") or "index", (parts.path.strip("/") or "index") + ".html", (parts.path.strip("/") or "index") + ".json"):
            f = os.path.realpath(os.path.join(base, name))
            if f.startswith(base + os.sep) and os.path.isfile(f):
                with open(f, encoding="utf-8") as fh:
                    text = fh.read()
                moved = re.match(r"MOVED (\S+)", text)
                return raw_get(moved[1]) if moved else (url, text)
        raise urllib.error.HTTPError(url, 404, "not saved", None, None) if os.path.isdir(base) else urllib.error.URLError("no such site")
    with _guard:
        lock = _locks.setdefault(parts.hostname, threading.Lock())
    with lock:  # one request at a time per host, with a short pause
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/json;q=0.9,*/*;q=0.5"})
        with urllib.request.urlopen(req, timeout=15) as r:
            data = r.read(limit)
            final, charset = r.geturl(), r.headers.get_content_charset() or "utf-8"
        time.sleep(0.3)
    if not host_of(final):
        raise Refused("it sends you to an address that isn't public")
    try:
        return final, data.decode(charset, "replace")
    except LookupError:
        return final, data.decode("utf-8", "replace")


def allowed(url):
    parts = urllib.parse.urlsplit(url)
    root = f"{parts.scheme}://{parts.netloc}"
    with _guard:
        rules = _robots.get(root)
    if rules is None:
        rules = urllib.robotparser.RobotFileParser()
        try:
            rules.parse(raw_get(root + "/robots.txt", 500_000)[1].splitlines())
        except (OSError, Refused, ValueError):
            rules.parse([])
        with _guard:
            _robots[root] = rules
    return rules.can_fetch("clean-my-leads", url)


def get(url):
    if not allowed(url):
        raise Refused("robots.txt says no")
    return raw_get(url)


BOARD_LINKS = (
    ("greenhouse", re.compile(r"(?:boards|job-boards|boards-api)(?:\.eu)?\.greenhouse\.io/(?:embed/job_(?:board|app)(?:/js)?\?(?:[^\"'\s]*&(?:amp;)?)?for=|v1/boards/)?([\w-]+)", re.I)),
    ("lever", re.compile(r"(jobs(?:\.eu)?)\.lever\.co/([\w.-]+)", re.I)),
    ("ashby", re.compile(r"jobs\.ashbyhq\.com/([\w.%-]+)", re.I)),
)


def find_board(text):
    """The job board a page links to: (kind, slug, address of the public feed, address for people)."""
    for kind, rx in BOARD_LINKS:
        for m in rx.finditer(text):
            slug = m[m.lastindex]
            if slug.lower() in ("embed", "v1", "js", "favicon", "assets", "static"):
                continue
            if kind == "greenhouse":
                return kind, slug, f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true", f"https://boards.greenhouse.io/{slug}"
            if kind == "lever":
                eu = ".eu" if ".eu" in m[1] else ""
                return kind, slug, f"https://api{eu}.lever.co/v0/postings/{slug}?mode=json", f"https://jobs{eu}.lever.co/{slug}"
            return kind, slug, f"https://api.ashbyhq.com/posting-api/job-board/{slug}", f"https://jobs.ashbyhq.com/{slug}"
    return None


def read_feed(kind, text, today):
    data = json.loads(text)
    jobs = []
    for j in data if isinstance(data, list) else data.get("jobs", []):
        if kind == "greenhouse":
            # updated_at moves every time someone edits the ad, so an old ad can look new. first_published doesn't.
            job = (j.get("title"), j.get("first_published") or j.get("updated_at"), j.get("absolute_url"), (j.get("location") or {}).get("name"),
                   to_page(html.unescape(j.get("content") or "")).body())
        elif kind == "lever":
            cat = j.get("categories") or {}
            job = (j.get("text"), j.get("createdAt"), j.get("hostedUrl"), cat.get("location"), j.get("descriptionPlain") or "")
        else:
            if j.get("isListed") is False:
                continue
            job = (j.get("title"), j.get("publishedAt"), j.get("jobUrl"), j.get("location"), j.get("descriptionPlain") or "")
        d = parse_date(job[1], today)
        jobs.append({"title": (job[0] or "").strip(), "date": d.isoformat() if d else None, "url": job[2] or "", "place": job[3] or "", "text": job[4]})
    return jobs


def read_ld(page, today, url):
    """Job ads written into the page for search engines."""
    jobs = []

    def walk(x):
        if isinstance(x, list):
            for y in x:
                walk(y)
        elif isinstance(x, dict):
            if "JobPosting" in str(x.get("@type")):
                d = parse_date(x.get("datePosted"), today)
                org = x.get("hiringOrganization")
                jobs.append({"title": str(x.get("title") or "").strip(), "date": d.isoformat() if d else None, "url": str(x.get("url") or url), "place": "",
                             "text": to_page(html.unescape(str(x.get("description") or ""))).body(),
                             "for": str(org.get("name") or "") if isinstance(org, dict) else ""})
            for v in x.values():
                if isinstance(v, (dict, list)):
                    walk(v)
    for block in page.ld:
        try:
            walk(json.loads(block))
        except ValueError:
            continue
    return jobs


def board_jobs(board, today, wanted):
    """Every ad on a board. When the public feed doesn't open, read the board's own page, then the ads whose titles we want."""
    kind, slug, feed, page = board
    try:
        return read_feed(kind, get(feed)[1], today)
    except (OSError, Refused, ValueError, AttributeError, TypeError):
        if kind == "lever":
            raise
    jobs = []
    if kind == "greenhouse":
        page, n, last = f"https://job-boards.greenhouse.io/{slug}", 1, 1
        while n <= min(last, 20):
            data = json_after(get(page + (f"?page={n}" if n > 1 else ""))[1], '"jobPosts":')
            jobs += [{"title": j["title"].strip(), "date": when(j.get("published_at"), today), "url": j["absolute_url"], "place": j.get("location") or "", "text": ""} for j in data["data"]]
            last, n = data.get("total_pages") or 1, n + 1
    else:
        jobs = [{"title": j["title"].strip(), "date": None, "url": f"{page}/{j['id']}", "place": j.get("locationName") or "", "text": ""}
                for j in json_after(get(page)[1], '"jobPostings":')]
    for j in sorted((j for j in jobs if wanted(j["title"])), key=lambda j: j["date"] or "", reverse=True)[:12]:
        try:
            p = to_page(get(j["url"])[1])
        except (OSError, Refused, ValueError):
            continue
        ad = next(iter(read_ld(p, today, j["url"])), {})
        j["text"], j["date"] = ad.get("text") or p.body(), j["date"] or ad.get("date")
    return jobs


def when(value, today):
    d = parse_date(value, today)
    return d.isoformat() if d else None


def json_after(source, key):
    """The JSON value that follows a key in a page's code."""
    at = source.find(key)
    if at < 0:
        raise ValueError("no list of jobs in the page")
    return json.JSONDecoder().raw_decode(source, at + len(key))[0]


def quotes(rx, sources, most=3):
    out, seen = [], set()
    for url, text in sources:
        for m in rx.finditer(text):
            dot = text.rfind(". ", 0, m.start())
            start = max(text.rfind("\n", 0, m.start()) + 1, dot + 2 if dot >= 0 else 0, m.start() - 110)
            ends = [e for e in (text.find("\n", m.end()), text.find(". ", m.end())) if e >= 0]
            q = text[start:min(ends + [m.end() + 110, len(text)])].strip()
            if m[0].lower() not in seen and q not in seen:
                seen.update((m[0].lower(), q))
                out.append({"quote": q, "url": url})
            if len(out) >= most:
                return out
    return out


THE_JOB = re.compile(r"\b(?:about (?:the|this) (?:role|job|position)|the (?:role|opportunity)\b|what you(?:'|\u2019)?(?:ll| will)|in this role|as an? [^.]{3,60}, you|you(?:'|\u2019)?(?:ll| will) (?:be|have|own|work|help|lead)|responsibilities)", re.I)


def the_job(text):
    """The ad from where it stops talking about the company."""
    text = " ".join(text.split())
    m = THE_JOB.search(text)
    return text[m.start():] if m and m.start() > 200 else text


CAREERS = re.compile(r"career|/jobs?\b|join[-_ ]?us|join[-_ ]?(?:the|our)[-_ ]?team|work[-_ ]?(?:with|for|at)[-_ ]|hiring|open (?:roles|positions)|vacanc", re.I)


def read_company(g, meta):
    today = parse_date(meta["today"], None)
    s = {"id": g["id"], "flags": [], "pages": [], "errors": [], "board": None, "jobs": []}
    pages, raws = [], ""

    def note(code, text):
        s["flags"].append({"code": code, "text": text})

    def open_page(url):
        nonlocal raws
        try:
            final, source = get(url)
        except urllib.error.HTTPError as e:
            s["errors"].append(f"{url}: answered {e.code}")
        except Refused as e:
            s["errors"].append(f"{url}: {e}")
        except (OSError, ValueError, urllib.error.URLError):
            s["errors"].append(f"{url}: didn't open")
        else:
            p = to_page(source)
            pages.append((final, p))
            raws += "\n" + html.unescape(source).replace("\\/", "/")
            return final, p
        return None

    home = None
    if g["domain"]:
        # Some sites only answer with www, some only without.
        hosts = list(dict.fromkeys([g["host"] or g["domain"], g["domain"], "www." + g["domain"]]))
        for h in hosts:
            home = home or open_page(f"https://{h}/")
        if home:
            s["errors"] = []
    if home:
        final, p = home
        if domain_of(final) != g["domain"]:
            note("moved", f"{g['domain']} now sends you to {domain_of(final)}. Sold, renamed or gone: check who you'd be writing to.")
        if len(p.body()) < 200 and re.search(r"domain|parked|for sale|coming soon", p.title + p.body(), re.I):
            note("parked", "The website looks empty or for sale.")
        s["about"] = " | ".join(filter(None, (p.title.strip(), p.description)))[:300]
        inside = []
        for href, label in p.links:
            u = urllib.parse.urljoin(final, href).split("#")[0]
            here = host_of(u) == host_of(final) or re.match(r"(?:careers?|jobs?|join|work)\.", host_of(u))
            if here and domain_of(u) == domain_of(final) and u != final and (CAREERS.search(urllib.parse.urlsplit(u).path) or CAREERS.search(label)):
                inside.append(u)
        for u in list(dict.fromkeys(inside))[:2] or [urllib.parse.urljoin(final, "/careers")]:
            open_page(u)
    elif g["domain"]:
        note("site_down", f"{g['domain']} didn't open for the script. Open it yourself before you judge.")

    mine = {squash(t) for t in g["titles"]}

    def wanted(title):
        return ad_kind(title) != "test" and (not (meta["jobs"] or mine) or has_word(title, meta["jobs"] + meta["problem"]) or squash(title) in mine)

    board, namesake = find_board(raws), []
    linked = bool(board)
    if not board and g["boards"]:
        board = find_board(" ".join(g["boards"]))
        if board:
            note("board_not_linked", f"The job board {board[3]} is in your list, but their site doesn't link to it. It may belong to a namesake.")
    elif board and g["boards"]:
        listed = find_board(" ".join(g["boards"]))
        if listed and (listed[0], listed[1].lower()) != (board[0], board[1].lower()):
            note("other_board", f"Your list points to {listed[3]}, their site links to {board[3]}. The ad may come from a namesake.")
            try:
                namesake = board_jobs(listed, today, wanted)[:40]
            except (OSError, Refused, ValueError, AttributeError, TypeError):
                s["errors"].append(f"{listed[3]}: didn't open")
    if board:
        kind, slug, feed, page = board
        s["board"] = {"kind": kind, "url": page, "linked": linked}
        try:
            s["jobs"] = board_jobs(board, today, wanted)
        except urllib.error.HTTPError as e:
            s["errors"].append(f"{page}: answered {e.code}")
        except Refused as e:
            s["errors"].append(f"{page}: {e}")
        except (OSError, ValueError, AttributeError, TypeError):
            s["errors"].append(f"{page}: didn't open")
        else:
            s["board"]["read"] = True
    if not s["jobs"]:
        for final, p in pages:
            s["jobs"] += read_ld(p, today, final)
        if s["jobs"] and not s["board"]:
            s["board"] = {"kind": "their site", "url": s["jobs"][0]["url"], "linked": True, "read": True}
    if not s["board"]:
        hand = next((u for f, p in pages for u, _ in p.links if any(host_of(u).endswith(h) for h in BY_HAND)), None)
        if hand:
            s["board"] = {"kind": "open by hand", "url": hand, "linked": True}

    real = [j for j in s["jobs"] if ad_kind(j["title"]) != "test"]
    match = [j for j in real if has_word(j["title"], meta["jobs"]) or squash(j["title"]) in mine] if meta["jobs"] or mine else real
    s["counts"] = {"jobs": len(s["jobs"]), "test": len(s["jobs"]) - len(real), "match": len(match)}
    s["newest_match"] = max((j["date"] for j in match if j["date"]), default=None)
    s["newest_any"] = max((j["date"] for j in real if j["date"]), default=None)
    titles = list(dict.fromkeys(j["title"] for j in match))
    s["match_titles"] = titles[:8] + ([f"and {len(titles) - 8} more"] if len(titles) > 8 else [])
    newest = max((j for j in match if j["text"]), key=lambda j: j["date"] or "", default=None)
    s["ad"] = {"text": the_job(newest["text"])[:420], "url": newest["url"]} if newest else None
    hot = [j for j in real if meta["problem"] and has_word(j["title"], meta["problem"])]
    s["hot"] = [{"title": j["title"], "date": j["date"], "url": j["url"]} for j in hot[:3]]
    places = {}
    for j in match:
        places.setdefault(name_key(re.split(r"\s[-–|,(]", j["title"])[0]), set()).add(j["place"] or j["title"])
    top = max(places.items(), key=lambda kv: len(kv[1]), default=("", ()))
    if len(top[1]) >= 8:
        note("one_ad_everywhere", f"The same ad runs in {len(top[1])} places. Often an agency or commission sales. A language or a region alone doesn't count.")
    others = {j["for"] for j in s["jobs"] if j.get("for") and name_key(j["for"]) != name_key(g["name"])}
    if others:
        note("hires_for_name", "The ads name another employer: " + ", ".join(sorted(others)[:3]) + ".")

    sources = [(u, p.title.strip() + "\n" + p.description + "\n" + p.body()) for u, p in pages]
    ads = [(j["url"], j["text"]) for j in match[:40] + [j for j in real if j not in match][:20] if j["text"]]
    s["others"] = quotes(FOR_OTHERS, [(j["url"], j["text"]) for j in namesake] + ads + sources)
    s["itself"] = quotes(FOR_ITSELF, ads + sources, 2)
    s["pages"] = [u for u, _ in sources]
    s["namesake"] = [{"title": j["title"], "url": j["url"]} for j in namesake[:3]]
    keep = namesake + match + [j for j in s["jobs"] if j not in match]
    for j in keep:
        j["text"] = j["text"][:8000]
    save(f"pages/{g['id']}.json", {"pages": [{"url": u, "text": t[:20000]} for u, t in sources], "jobs": keep[:300]})
    del s["jobs"]
    return s


def cmd_website(args):
    """Add websites the agent found, so nobody has to edit the list and start over."""
    meta, sites = need_meta(), load("sites.json", [])
    by_id, owner = {g["id"]: g for g in meta["companies"]}, {g["domain"]: g for g in meta["companies"] if g["domain"]}
    for pair in args.pairs:
        cid, _, site = pair.partition("=")
        dom = domain_of(site)
        if not cid.isdigit() or int(cid) not in by_id or not dom or is_shared(host_of(site)):
            fail(f"'{pair}' should look like 3=acme.com, with their own website")
        g = by_id[int(cid)]
        if dom in owner and owner[dom] is not g:
            print(f"[{cid}] {g['name']}: {dom} is already [{owner[dom]['id']}] {owner[dom]['name']}. Same company? Give it \"same_as\": {owner[dom]['id']}")
            continue
        g["domain"], g["host"], owner[dom] = dom, host_of(site), g
        g["flags"] = [f for f in g["flags"] if f["code"] != "no_website"]
        flag(g, "website_found", f"{dom} isn't from your list. Check it's the right company, not a namesake.")
        sites = [s for s in sites if s["id"] != g["id"]]
        print(f"[{cid}] {g['name']}: {dom}")
    save("companies.json", meta)
    save("sites.json", sites)
    print("Now run boards.")


def cmd_boards(args):
    meta = need_meta()
    done = {s["id"]: s for s in load("sites.json", [])}
    ids = {int(i) for i in re.findall(r"\d+", args.only)} if args.only else None
    todo = [g for g in meta["companies"] if (g["id"] in ids if ids else g["id"] not in done)]
    if args.limit:
        todo = todo[:args.limit]
    if not todo:
        print("Every company has been read. Use --only 4,7 to read some again.")
        return
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        for n, s in enumerate(pool.map(lambda g: read_company(g, meta), todo), 1):
            done[s["id"]] = s
            if n % 25 == 0:
                save("sites.json", list(done.values()))
                print(f"{n} of {len(todo)} read", flush=True)
    sites = sorted(done.values(), key=lambda s: s["id"])
    save("sites.json", sites)
    ok = [s for s in sites if s["pages"]]
    print(f"Opened {len(ok)} of {len(sites)} websites. Job boards read: {sum(bool((s['board'] or {}).get('read')) for s in sites)}. "
          f"To open by hand: {sum(bool(s['board']) and not s['board'].get('read') for s in sites)}.")
    if len(todo) >= 3 and not any(done[g["id"]]["pages"] for g in todo):
        print("Nothing opened. You may have no network here: ask to run this command with network access, or read the pages with your own web tool.")
    print(f"Wrote {path('sites.json')}")


def need_meta():
    meta = load("companies.json")
    if not meta:
        fail("run prepare first.")
    return meta


# ---------------------------------------------------------------- the evidence, for the agent

def cmd_next(args):
    meta, sites, given = need_meta(), {s["id"]: s for s in load("sites.json", [])}, read_verdicts()[0]
    ids = {int(i) for i in re.findall(r"\d+", args.only)} if args.only else None
    todo = [g for g in meta["companies"] if (g["id"] in ids if ids else g["id"] not in given)]
    for g in todo[:args.batch]:
        s = sites.get(g["id"], {})
        names = f" (also {', '.join(g['other_names'][:4])})" if g["other_names"] else ""
        print(f"\n[{g['id']}] {g['name']}{names} · {g['domain'] or 'no website'}")
        bits = [f"{g['ads']} ad{'s' * (g['ads'] != 1)}" if g["ads"] else "", f"newest {g['newest']}" if g["newest"] else "", "; ".join(g["titles"][:4])]
        print("  your list: " + (", ".join(filter(None, bits)) or f"{len(g['rows'])} rows"))
        if s.get("about"):
            print("  site: " + s["about"])
        if s.get("board"):
            b, c = s["board"], s["counts"]
            print(f"  board: {b['url']} ({'linked from their site' if b['linked'] else 'NOT linked from their site'})"
                  + (f", {c['jobs']} jobs, {c['match']} match, newest match {s['newest_match'] or 'none'}" + (f", {c['test']} test ads" if c["test"] else "")
                     if b.get("read") else ", open it by hand"))
            if s["match_titles"]:
                print("  matching: " + "; ".join(s["match_titles"]))
        for j in s.get("namesake", []):
            print(f"  the ad in your list: \"{j['title']}\" {j['url']}")
        for h in s.get("hot", []):
            print(f"  budget: \"{h['title']}\" {h['date'] or ''} {h['url']}")
        if s.get("ad"):
            print(f"  newest ad: \"{s['ad']['text']}\" {s['ad']['url']}")
        for q in s.get("others", []):
            print(f"  others? \"{q['quote']}\" {q['url']}")
        for q in s.get("itself", []):
            print(f"  itself? \"{q['quote']}\" {q['url']}")
        if s.get("pages") and not s.get("others") and not s.get("itself"):
            print("  no line found that says who the job is for: read the page")
        for f in g["flags"] + s.get("flags", []):
            print("  ! " + f["text"])
        if all_tests(g, s) and meta["signal"] == "jobs":
            print("  settled: WAIT, only test ads. Nothing to write, unless it hires for others.")
        for e in s.get("errors", [])[:3]:
            print("  x " + e)
        if g["test_ads"] or g["look_ads"]:
            print("  test ads: " + "; ".join(g["test_ads"][:3]) + (" | read these: " + "; ".join(g["look_ads"][:3]) if g["look_ads"] else ""))
    settled = meta["signal"] == "jobs" and all(all_tests(g, sites.get(g["id"], {})) for g in todo)
    print("\nOnly settled ones left. Run report." if todo and settled else f"\n{min(len(todo), args.batch)} shown, {max(0, len(todo) - args.batch)} after these." if todo else "Nothing left to judge. Run report.")


def read_verdicts():
    given, problems = {}, []
    for f in sorted(glob.glob(path("verdicts", "*.json")), key=lambda f: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", f)]):
        try:
            with open(f, encoding="utf-8") as fh:
                data = json.load(fh)
        except ValueError as e:
            problems.append(f"{f} is not valid JSON: {e}")
            continue
        for v in data if isinstance(data, list) else [data]:
            if isinstance(v, dict) and str(v.get("id", "")).isdigit():
                given[int(v["id"])] = v
            else:
                problems.append(f"{f}: an entry has no id")
    return given, problems


# ---------------------------------------------------------------- the rules

def squash(text):
    return " ".join(re.findall(r"\w+", (text or "").lower()))


def quote_is_real(cid, quote, source):
    """True or False when the script saved that page, None when the agent read it somewhere else."""
    saved = load(f"pages/{cid}.json")
    if not saved:
        return None
    q = squash(quote)
    texts = [(p["url"], p["text"]) for p in saved["pages"]] + [(j["url"], j["title"] + "\n" + j["text"]) for j in saved["jobs"]]
    if any(q in squash(t) for _, t in texts):
        return True
    return False if any(u.rstrip("/") == (source or "").rstrip("/") for u, _ in texts) else None


def all_tests(g, s):
    """True when every ad we can see is a test, so there's no real job yet."""
    if (s.get("board") or {}).get("read"):
        return s["counts"]["test"] > 0 and s["counts"]["test"] == s["counts"]["jobs"]
    return any(f["code"] == "only_tests" for f in g["flags"])


def decide(g, s, v, meta):
    """The agent brings facts, these rules bring the verdict. First rule that fits wins."""
    today = parse_date(meta["today"], None)
    out = {"id": g["id"], "quote": "", "source": "", "newest": None, "again": "", "open_with": "", "hot": bool(s.get("hot")), "proof": ""}
    later = (today + datetime.timedelta(days=RECHECK_DAYS)).isoformat()

    def end(verdict, why, **more):
        out.update(verdict=verdict, why=why, **more)
        return out

    def date_text(d):
        return f"{d.day} {d:%b %Y}"

    who = str(v.get("hires_for") or "").lower()
    if v.get("wrong_company"):
        who = "others"
    if who != "others" and meta["signal"] == "jobs" and all_tests(g, s):
        return end("WAIT", "Every ad looks like a test, so there's no real job yet", source=(s.get("board") or {}).get("url", ""), again=later)
    if not v:
        return end("UNSURE", "Nobody has read this one yet")
    out.update(quote=str(v.get("quote") or "").strip(), source=str(v.get("source") or "").strip())
    link = out["source"] or (s.get("board") or {}).get("url") or (f"https://{g['domain']}" if g["domain"] else "")
    if who not in ("itself", "others", "unsure"):
        return end("UNSURE", 'The answer has no "hires_for"', source=link, refused='no "hires_for"')
    if who == "unsure":
        return end("UNSURE", str(v.get("missing") or "The pages don't say who the job is for"), source=link)
    if not out["quote"] or not re.match(r"https?://", out["source"]):
        return end("UNSURE", "No quote and link to back it up", source=link, refused="it needs a quote and the link it came from")
    real = quote_is_real(g["id"], out["quote"], out["source"])
    if real is False:
        return end("UNSURE", "The quote isn't on that page", quote="", refused="the quote isn't on the page it names. Read the page again")
    out["proof"] = "found on the page" if real else "read by the agent, not double-checked"
    if v.get("wrong_company"):
        return end("DROP", "Wrong company: the ad belongs to another one with the same name")
    if who == "others":
        return end("DROP", "Hires for someone else" if meta["signal"] == "jobs" else "Buys for its clients, not for itself")
    if v.get("rival"):
        return end("DROP", "Sells what you sell")
    if v.get("not_a_fit"):
        return end("DROP", "Not a fit: " + str(v["not_a_fit"]))
    out["open_with"], out["open_from"] = str(v.get("open_with") or "").strip(), str(v.get("open_from") or "").strip()
    if meta["signal"] == "none":
        # The list has no date, but their own board may. It can only help: no ad is no reason to drop a contact.
        ad = parse_date(s.get("newest_match"), today) if meta["jobs"] else None
        if ad and 0 <= (today - ad).days <= FRESH_DAYS:
            return end("WRITE", f"Buys for itself. Hiring for it too, newest ad: {date_text(ad)}", newest=ad.isoformat())
        return end("WRITE", "Buys for itself. Your list has no date, so this says who, not when")

    read = bool((s.get("board") or {}).get("read")) and meta["signal"] == "jobs"
    seen = parse_date(v.get("newest"), today) if v.get("newest") else None
    if seen:
        d = seen
    elif read:
        d = parse_date(s["newest_match"], today)
        if not s["counts"]["match"]:
            return end("WAIT", "The job is gone from their own board", again=later)
    else:
        d = parse_date(g["newest"], today)
    if not d or d > today + datetime.timedelta(days=1):
        return end("UNSURE", "No date anywhere. Open the page and look")
    out["newest"] = d.isoformat()
    age, what = (today - d).days, "Newest ad" if meta["signal"] == "jobs" else "Signal"
    theirs = "" if seen or read else ", from your list only"
    if age <= FRESH_DAYS:
        return end("WRITE", f"{'Hires for itself' if meta['signal'] == 'jobs' else 'Buys for itself'}. {what}: {date_text(d)}{theirs}")
    if age <= OLD_DAYS:
        return end("WAIT", f"{what}: {date_text(d)}, {age} days old{theirs}", again=later)
    return end("DROP", f"{what}: {date_text(d)}. Too old to mean anything{theirs}")


def results(meta):
    sites, (given, problems) = {s["id"]: s for s in load("sites.json", [])}, read_verdicts()
    by_id = {g["id"]: g for g in meta["companies"]}
    for i in sorted(set(given) - set(by_id)):
        problems.append(f"there is no company [{i}]")
    res, joined = {}, {}
    for g in meta["companies"]:
        v = given.get(g["id"]) or {}
        new = str(v.get("new_name") or "").strip()
        if new and new != g["name"]:
            g["other_names"], g["name"] = [g["name"]] + g["other_names"], new
        t = v.get("same_as")
        if t is not None:
            t = int(t) if str(t).isdigit() else None
            if t in by_id and t != g["id"] and (given.get(t) or {}).get("same_as") is None:
                joined[g["id"]] = t
                continue
            problems.append(f"[{g['id']}] same_as should be the number of the company you keep")
        res[g["id"]] = decide(g, sites.get(g["id"], {}), v, meta)
        said = res[g["id"]].get("open_with")
        if said:
            import lead_next
            loose = lead_next.not_on_page(said, g, res[g["id"]])
            if loose:
                problems.append(f"[{g['id']}] {g['name']}: open_with says {', '.join(loose)}, and no page I saved for them does. I left the line out. If a page says it, run lead_next.py open on that page, then report again")
                res[g["id"]]["open_with"] = ""
        if res[g["id"]].get("refused"):
            problems.append(f"[{g['id']}] {g['name']}: {res[g['id']]['refused']}")
    return by_id, res, joined, problems


def safe_cell(value):
    """A cell that starts like a formula would run when the sheet is opened."""
    value = str(value or "").replace("\n", " ")
    return "'" + value if value[:1] in "=+-@\t\r" and value else value


def cmd_report(args):
    meta = need_meta()
    by_id, res, joined, problems = results(meta)
    try:
        header, rows, delim, _ = read_table(meta["list"])
    except SystemExit:
        fail(f"the list has moved: {meta['list']}")
    if len(rows) != meta["rows"]:
        fail("the list changed since prepare. Run prepare again with --fresh.")

    home = {}
    for g in meta["companies"]:
        for n in g["rows"]:
            home[n] = joined.get(g["id"], g["id"])
    per_company, extra = {}, ["check_verdict", "check_why", "check_open_with", "check_quote", "check_source", "check_proof", "check_newest", "check_again_on", "check_company", "check_contact"]
    for n in sorted(home):
        per_company.setdefault(home[n], []).append(n)
    checked = []
    for n, row in enumerate(rows):
        cid = home.get(n)
        r = res[cid] if cid else {"verdict": "UNSURE", "why": "No company name or website in this row"}
        contact = f"{per_company[cid].index(n) + 1} of {len(per_company[cid])}" if cid else ""
        checked.append((r, cid, contact, row + [safe_cell(x) for x in (r["verdict"], r["why"], r.get("open_with"), r.get("quote"), r.get("source"), r.get("proof"), r.get("newest"),
                                                                       r.get("again"), by_id[cid]["name"] if cid else "", contact)]))
    rank = write_order(res, by_id)
    write_csv("leads-checked.csv", header + extra, [c[3] for c in checked], delim)
    now = sorted((c for c in checked if c[0]["verdict"] == "WRITE" and c[2].startswith("1 of")), key=lambda c: rank[c[1]])
    write_csv("write-now.csv", header + extra, [c[3] for c in now], delim)
    os.makedirs(OUT, exist_ok=True)
    counts = {v: sum(r["verdict"] == v for r in res.values()) for v in VERDICTS}
    with open(path("report.html"), "w", encoding="utf-8") as f:
        f.write(page_html(meta, by_id, res, joined, counts, rank))
    skipped = [sum(c[0]["verdict"] == "DROP" for c in checked), sum(c[0]["verdict"] != "DROP" and bool(c[2]) and not c[2].startswith("1 of") for c in checked)]
    show(meta, by_id, res, joined, counts, rank, skipped)
    for p in problems:
        print("REFUSED: " + p)


def write_order(res, by_id):
    """Your own score first, if you ran rank. Then a budget title, then the freshest."""
    scored = {cid: n for n, cid in enumerate(load("ranking.json", []))}
    ids = sorted(res, key=lambda i: (scored.get(i, len(scored)), not res[i]["hot"], -(int((res[i]["newest"] or "0").replace("-", ""))), i))
    return {cid: n for n, cid in enumerate(ids)}


def write_csv(name, header, rows, delim):
    with open(path(name), "w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f, delimiter=delim).writerows([header] + rows)


def show(meta, by_id, res, joined, counts, rank, skipped):
    total = len(res)
    merged = f" ({len(joined)} more were the same company under another name)" if joined else ""
    print(f"\n  {meta['rows']} leads, {total} companies{merged}. Write to {counts['WRITE']}.\n")
    for v in VERDICTS:
        print(f"  {v:<7}{counts[v]:>4}  " + "█" * round(30 * counts[v] / max(1, total)))
    reasons = {}
    for r in res.values():
        if r["verdict"] == "DROP":
            key = "too old" if "Too old" in r["why"] else r["why"].split(":")[0].lower()
            reasons[key] = reasons.get(key, 0) + 1
    if reasons:
        print("\n  Why the drops: " + ", ".join(f"{k} {n}" for k, n in sorted(reasons.items(), key=lambda kv: -kv[1])))
    print(f"  Emails you don't send: {sum(skipped)} ({skipped[0]} to a DROP, {skipped[1]} to a second person at the same company)")
    ids = {v: sorted((i for i in res if res[i]["verdict"] == v), key=rank.get) for v in VERDICTS}
    if ids["WRITE"]:
        print("\n  Write first")
        for n, i in enumerate(ids["WRITE"][:10], 1):
            print(f"  {n}. {by_id[i]['name']}: {res[i]['open_with'] or res[i]['why']}")
        if len(ids["WRITE"]) > 10:
            print(f"  and {len(ids['WRITE']) - 10} more in write-now.csv")
    for v, title in (("WAIT", "Look again later"), ("UNSURE", "Open these yourself before you throw them away")):
        if ids[v]:
            print(f"\n  {title}")
            for i in ids[v][:8]:
                print(f"  - {by_id[i]['name']}: {res[i]['why']}" + (f". Look again on {res[i]['again']}" if res[i]["again"] else ""))
            if len(ids[v]) > 8:
                print(f"  and {len(ids[v]) - 8} more in report.html")
    loose = [by_id[i]["name"] for i in res if res[i]["proof"].startswith("read by")]
    if loose:
        print(f"\n  {len(loose)} quotes come from pages only your agent opened, so the script couldn't double-check them: {', '.join(loose[:8])}")
    print(f"\n  {path('write-now.csv')}      one row per company, best first\n  {path('leads-checked.csv')}  your whole list, with the verdicts\n  {path('report.html')}        the same, to read")


CSS = """*{box-sizing:border-box}body{margin:0;background:#fff;color:#111;font:16px/1.5 -apple-system,BlinkMacSystemFont,"SF Pro Text","Segoe UI",Inter,Roboto,sans-serif}
main{max-width:1040px;margin:0 auto;padding:48px 24px 80px}h1{font-size:44px;line-height:1.08;letter-spacing:-.03em;font-weight:650;margin:0 0 8px}
.sub{color:#14161f;margin:0 0 32px}.bar{display:flex;height:14px;overflow:hidden;background:#eee;margin:0 0 14px}.bar i{display:block}
.keys{display:flex;flex-wrap:wrap;gap:8px 28px;margin:0 0 48px;font-size:15px}.keys b{font-weight:650}.dot{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:7px}
h2{font-size:22px;letter-spacing:-.015em;margin:44px 0 4px;font-weight:650}h2+p{margin:0 0 12px;color:#14161f}
.t{overflow-x:auto}table{width:100%;border-collapse:collapse;min-width:640px}td{padding:13px 16px 13px 0;border-top:1px solid #e8e8e8;vertical-align:top}
td:first-child{width:25%;font-weight:600}td small{display:block;color:#14161f;font-weight:400;font-size:13px}td:nth-child(2){width:33%}q{color:#14161f}a{color:inherit;text-underline-offset:3px}
.WRITE{background:#12a150}.WAIT{background:#3b82f6}.UNSURE{background:#a3a3a3}.DROP{background:#e5342b}
q+a,small+a{white-space:nowrap}td small+a{font-size:14px}
@media(max-width:600px){h1{font-size:34px}main{padding:32px 18px 60px}table{min-width:0}tr{display:block;border-top:1px solid #8883;padding:14px 0}td,td:first-child,td:nth-child(2){display:block;width:auto;border:0;padding:0 0 6px}}
:root{color-scheme:light}body{background:#e6cfba linear-gradient(180deg,#344b9e 150px,#8f94bd 620px,#e6cfba 1100px) no-repeat;color:#14161f;padding:0 16px;font-family:"SF Pro Text",-apple-system,BlinkMacSystemFont,Inter,"Segoe UI",sans-serif;-webkit-font-smoothing:antialiased}
h1,h2,h3{font-family:"SF Pro Display",-apple-system,BlinkMacSystemFont,Inter,"Segoe UI",sans-serif}main{background:#fff;position:relative;max-width:1120px;margin:136px auto 64px;padding:48px 52px}a{color:#2b3ae6}
.bot{position:absolute;left:36px;top:-94px;width:104px;height:104px;transform:rotate(-4deg)}.keys{font-size:17px}td small,td small+a{font-size:15px}
@media(max-width:600px){body{padding:0 10px}main{margin-top:108px;padding:30px 20px}.bot{left:16px;top:-75px;width:84px;height:84px}}
@media print{body{background:#fff}.bot{display:none}main{margin:0;padding:0}}
"""
BOT = '''<svg class=bot viewBox="0 0 18 18" aria-hidden=true><defs><linearGradient id=g x1=".2" x2=".75" y2="1"><stop stop-color="#76e0ad"/><stop offset=".52" stop-color="#2db77a"/><stop offset="1" stop-color="#0d8751"/></linearGradient></defs><g fill="url(#g)"><circle cx="12.4" cy="7.1" r="4.85" fill="#83e3b2" opacity=".87"/><circle cx="7.35" cy="10.1" r="6.2"/></g><g fill="#15131c"><circle cx="5" cy="10.2" r="1.29"/><circle cx="9.7" cy="10.2" r="1.29"/></g></svg>'''
LABEL = {"WRITE": ("Write now", "Hires for itself, with a fresh ad. Best first."), "WAIT": ("Wait", "Real companies, wrong week. Look again on the date shown."),
         "UNSURE": ("Unsure", "Don't bin these. Open the link and look for yourself."), "DROP": ("Drop", "One line each on why.")}


def page_html(meta, by_id, res, joined, counts, rank):
    e = html.escape
    total = max(1, len(res))
    out = [f"<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>clean-my-leads</title><style>{CSS}</style><main>{BOT}",
           f"<h1>Write to {counts['WRITE']} of {len(res)} companies</h1><p class=sub>{meta['rows']} leads checked on {e(meta['today'])}"
           + (f", for {e(meta['sell'])}" if meta["sell"] else "") + "</p>",
           "<div class=bar>" + "".join(f"<i class={v} style='width:{100 * counts[v] / total:.2f}%'></i>" for v in VERDICTS) + "</div><div class=keys>"
           + "".join(f"<span><span class='dot {v}'></span><b>{counts[v]}</b> {LABEL[v][0].lower()}</span>" for v in VERDICTS) + "</div>"]
    also = {}
    for a, b in joined.items():
        also.setdefault(b, []).append(by_id[a]["name"])
    for v in VERDICTS:
        ids = sorted((i for i in res if res[i]["verdict"] == v), key=rank.get)
        if not ids:
            continue
        sub = LABEL[v][1] if v != "WRITE" or meta["signal"] == "jobs" else "They buy for themselves. Best first."
        out.append(f"<h2>{LABEL[v][0]}</h2><p>{sub}</p><div class=t><table>")
        for i in ids:
            g, r = by_id[i], res[i]
            names = list(dict.fromkeys(g["other_names"] + also.get(i, [])))
            merged = f"<small>Also in your list as {e(', '.join(names[:6]))}</small>" if names else ""
            why = e(r["why"]) + (f"<small>Look again on {e(r['again'])}</small>" if r["again"] else "")
            last = f"<q>{e(r['quote'])}</q>" if r["quote"] else ""
            if r["proof"].startswith("read by"):
                last += " <small>Read by the agent, not double-checked</small>"
            if r["open_with"]:
                seen = f" <a href=\"{e(r['open_from'])}\" rel='noreferrer noopener'>{e(host_of(r['open_from']))}</a>" if re.match(r"https?://", r.get("open_from") or "") else ""
                last = f"{e(r['open_with'])}{seen}<small>{last}</small>"
            if re.match(r"https?://", r["source"]):
                last += f" <a href=\"{e(r['source'])}\" rel='noreferrer noopener'>{e(host_of(r['source']))}</a>"
            out.append(f"<tr><td>{e(g['name'])}<small>{e(g['domain'])}</small>{merged}</td><td>{why}</td><td>{last}</td></tr>")
        out.append("</table></div>")
    out.append("</main></html>")
    return "".join(out)


# ---------------------------------------------------------------- test the checker

def cmd_sample(args):
    meta = need_meta()
    pick = random.Random(args.seed).sample(meta["companies"], min(args.size, len(meta["companies"])))
    file = "label-me.csv"
    if os.path.exists(path(file)):
        fail(f"{path(file)} is already there. Move it if you want a new one.")
    write_csv(file, ["id", "company", "website", "your_answer"], [[g["id"], safe_cell(g["name"]), g["domain"], ""] for g in pick], ",")
    print(f"Wrote {path(file)}: {len(pick)} random companies. Put buyer or not in the last column BEFORE you open the report, or you'll agree with it.")


def cmd_score(args):
    meta = need_meta()
    by_id, res, joined, _ = results(meta)
    header, rows, _, _ = read_table(args.labels)
    low = [h.lower() for h in header]
    if "id" not in low or "your_answer" not in low:
        fail("the file needs the columns id and your_answer. Run sample to make one.")
    given = read_verdicts()[0]
    yes_right = yes = lost = buyers = unsure = unsure_buyers = 0
    misses, n = [], 0
    for r in rows:
        ans, cid = r[low.index("your_answer")].strip().lower(), r[low.index("id")].strip()
        if not cid.isdigit() or int(cid) not in by_id or ans not in ("buyer", "not", "yes", "no"):
            continue
        cid = joined.get(int(cid), int(cid))
        n, buyer = n + 1, ans in ("buyer", "yes")
        # Timing isn't what you labelled, so a real buyer that has to WAIT still counts as found.
        v, verdict = given.get(cid) or {}, res[cid]["verdict"]
        said = "unsure" if verdict == "UNSURE" else "not" if v.get("hires_for") == "others" or v.get("wrong_company") or v.get("rival") or v.get("not_a_fit") else "buyer"
        buyers += buyer
        unsure += said == "unsure"
        unsure_buyers += said == "unsure" and buyer
        yes += said == "buyer"
        yes_right += said == "buyer" and buyer
        lost += said == "not" and buyer
        if said != "unsure" and (said == "buyer") != buyer:
            misses.append(f"  {by_id[cid]['name']}: you said {ans}, it said {said}. \"{res[cid]['quote']}\"")
    if not n:
        fail("no labels yet. Write buyer or not in the your_answer column.")
    print(f"{n} companies you labelled yourself")
    print(f"  Right when it said buyer: {yes_right} of {yes}")
    print(f"  Real buyers it threw away: {lost} of {buyers}")
    print(f"  Left as UNSURE: {unsure}, and {unsure_buyers} of those are buyers")
    if misses:
        print("Read every miss. Each one is a new rule:\n" + "\n".join(misses))


def main():
    p = argparse.ArgumentParser(prog="clean_my_leads.py", description="Find the fake leads, then see who to write to first.")
    p.add_argument("--version", action="version", version=VERSION)
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("prepare", help="merge, date and flag the list")
    a.add_argument("list")
    a.add_argument("--sell", help="what you sell, in one line")
    a.add_argument("--jobs", help="words in the job titles that made them leads, with commas")
    a.add_argument("--problem", help="words in a title that say they're paying to fix your problem, with commas")
    a.add_argument("--signal", choices=("jobs", "dated", "none"))
    a.add_argument("--columns", help="company=Employer,website=Site")
    a.add_argument("--dates", choices=("dmy", "mdy"))
    a.add_argument("--exported", help="day the list was exported, for dates like \"3 days ago\"")
    a.add_argument("--today", help=argparse.SUPPRESS)
    a.add_argument("--fresh", action="store_true", help="clear an earlier check in this folder")
    a.set_defaults(run=cmd_prepare)
    a = sub.add_parser("boards", help="read each company's own site and job board")
    a.add_argument("--only", help="company numbers, with commas")
    a.add_argument("--limit", type=int)
    a.set_defaults(run=cmd_boards)
    a = sub.add_parser("website", help="add websites you found, like 3=acme.com")
    a.add_argument("pairs", nargs="+", metavar="3=acme.com")
    a.set_defaults(run=cmd_website)
    a = sub.add_parser("next", help="print the evidence for the next companies")
    a.add_argument("--batch", type=int, default=20)
    a.add_argument("--only", help="company numbers, with commas")
    a.set_defaults(run=cmd_next)
    a = sub.add_parser("report", help="apply the rules and write the results")
    a.set_defaults(run=cmd_report)
    a = sub.add_parser("sample", help="pick companies for you to label yourself")
    a.add_argument("--size", type=int, default=20)
    a.add_argument("--seed", type=int)
    a.set_defaults(run=cmd_sample)
    a = sub.add_parser("score", help="compare your labels with the verdicts")
    a.add_argument("labels")
    a.set_defaults(run=cmd_score)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    sys.modules.setdefault("clean_my_leads", sys.modules[__name__])
    import lead_next
    lead_next.add_commands(sub, argparse)
    args = p.parse_args()
    try:
        args.run(args)
        sys.stdout.flush()
    except BrokenPipeError:  # someone piped this into head
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())


if __name__ == "__main__":
    main()
