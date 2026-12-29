"""What comes after the check: read one company, score the real leads, read their job ads, check the first emails.

Run these through clean_my_leads.py. Same promise: it reads public pages and writes files on your computer. It never sends anything.
"""
import contextlib
import csv
import datetime
import glob
import hashlib
import html
import io
import json
import os
import re
import urllib.error
import urllib.parse

import clean_my_leads as lc
from clean_my_leads import fail, load, path, save, squash

KEEP_DAYS, AGAIN_DAYS, PROOF_DAYS = 60, 30, 183
MOST_FACTS, ENOUGH_FACTS, ENOUGH_KINDS, MOST_PAGES = 5, 3, 2, 40
PER_REASON = 50
KINDS = ("job ad", "news", "review", "pricing", "help", "own post")  # anything else is just their site


def today_of(args):
    d = lc.parse_date(getattr(args, "today", None) or (load("companies.json") or {}).get("today") or datetime.date.today().isoformat(), None)
    return d or fail("--today should look like 2026-12-28")


def day(d):
    return f"{d.day} {d:%b %Y}"


def clip(text, most):
    return text if len(text) <= most else text[:most].rsplit(" ", 1)[0].rstrip(" ,;:") + "..."


def same_page(url):
    """http://www.acme.com/news/#top and https://acme.com/news are one page."""
    u = urllib.parse.urlsplit((url or "").strip())
    host = (u.hostname or "").lower()
    return (host[4:] if host.startswith("www.") else host) + u.path.rstrip("/") + ("?" + u.query if u.query else "")


# ---------------------------------------------------------------- pages the script saved

def saved():
    """{page: {"url", "text", "dates", "kind"}} for every page and ad the script has read."""
    out = {}
    for f in glob.glob(path("pages", "*.json")):
        data = load(os.path.relpath(f, lc.OUT))
        for p in data["pages"]:
            out[same_page(p["url"])] = {"url": p["url"], "text": p["text"], "dates": [], "kind": "page"}
        for j in data["jobs"]:
            out[same_page(j["url"])] = {"url": j["url"], "text": j["title"] + "\n" + j["text"], "dates": [j["date"]] if j["date"] else [], "kind": "ad"}
    for f in glob.glob(path("pages", "web", "*.json")):
        p = load(os.path.relpath(f, lc.OUT))
        out[same_page(p["url"])] = p
        out.setdefault(same_page(p["asked"]), p)
    return out


def dates_in(source):
    """Dates a page carries in its code, where a reader can't see them. Not the day it was last edited."""
    found = re.findall(r"<time[^>]+datetime=[\"']([^\"']+)", source, re.I)
    found += re.findall(r"\"date(?:Published|Posted|Created)\"\s*:\s*\"([^\"]+)", source)
    for tag in re.findall(r"<meta[^>]+>", source, re.I):
        if re.search(r"published_time|datepublished|[\"'](?:date|pubdate|publish-?date)[\"']", tag, re.I):
            found += re.findall(r"content=[\"']([^\"']+)", tag, re.I)
    return sorted({d.isoformat() for d in (lc.parse_date(x, None) for x in found) if d})


def shows_date(page, d):
    if d.isoformat() in page["dates"]:
        return True
    text, month = " ".join(page["text"].split()).lower(), f"{d:%B}".lower()
    mon = rf"(?:{month}|{month[:3]}\.?)"
    forms = (d.isoformat(), rf"\b0?{d.day}(?:st|nd|rd|th)?(?: of)? {mon},? {d.year}", rf"\b{mon} 0?{d.day}(?:st|nd|rd|th)?,? {d.year}", rf"(?<!\d )(?<!\d\. )\b{mon},? {d.year}",
             rf"\b0?{d.day}[/.]0?{d.month}[/.](?:{d.year}|{d.year % 100})\b", rf"\b0?{d.month}[/.]0?{d.day}[/.](?:{d.year}|{d.year % 100})\b")
    return any(re.search(f, text) for f in forms)


A_DATE = re.compile(r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}(?:st|nd|rd|th)? (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,? \d{4}|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? \d{1,2}(?:st|nd|rd|th)?,? \d{4})\b", re.I)


def dates_near(text, quote):
    """On a page with many dates (a changelog, a page of reviews), the ones right before and right after the quote."""
    text = re.sub(r"\s+", " ", text)
    found = [(m.start(), lc.parse_date(m[0], None)) for m in A_DATE.finditer(text)]
    found = [(at, d) for at, d in found if d]
    spots = [m.start() for m in re.finditer(r"\W+".join(map(re.escape, re.findall(r"\w+", quote))), text, re.I)]
    if len({d for _, d in found}) < 2 or not spots:
        return []
    near = []
    for spot in spots:
        near += [d for at, d in found if at <= spot][-1:] + [d for at, d in found if at > spot][:1]
    return near


USEFUL = re.compile(r"career|jobs?\b|press|news|blog|pricing|plans|about|customers?|case|stories|changelog|updates|investor|help|support|faq", re.I)


def cmd_open(args):
    """Read pages, print them, and keep them so a quote can be checked later."""
    today = today_of(args)
    for url in args.url:
        url = url if "://" in url else "https://" + url
        board = lc.find_board(url)
        try:
            if board:
                jobs = lc.board_jobs(board, today, lambda title: any(w in title.lower() for w in lc.words(args.find)))
                for j in jobs:
                    keep(j["url"], j["url"], j["title"] + "\n" + j["text"], [j["date"]] if j["date"] else [], "ad")
                one = next((j for j in jobs if same_page(j["url"]).split("/", 1)[-1] == same_page(url).split("/", 1)[-1]), None)
                if one and not one["text"]:  # the feed was closed, so only the list was read
                    p = lc.to_page(lc.get(one["url"])[1])
                    ad = next(iter(lc.read_ld(p, today, one["url"])), {})
                    one["text"], one["date"] = ad.get("text") or p.body(), one["date"] or ad.get("date")
                    keep(one["url"], url, one["title"] + "\n" + one["text"], [one["date"]] if one["date"] else [], "ad")
                if not one:
                    print(f"\n{board[3]}: {len(jobs)} job ads")
                    for j in sorted(jobs, key=lambda j: j["date"] or "", reverse=True)[:40]:
                        print(f"  {j['date'] or 'no date'}  {j['title']}  {j['url']}")
                    continue
                final, title, text, dates, links, source = one["url"], one["title"], one["text"], [one["date"]] if one["date"] else [], [], ""
            else:
                final, source = lc.get(url)
                p = lc.to_page(source)
                title, text, dates = p.title.strip(), "\n".join(filter(None, (p.title.strip(), p.description, p.body()))), dates_in(source)
                links = [(urllib.parse.urljoin(final, h).split("#")[0], " ".join(t.split())) for h, t in p.links]
                keep(final, url, text, dates, "page")
        except urllib.error.HTTPError as e:
            print(f"\nx {url}: " + ("there's no such page." if e.code in (404, 410) else f"answered {e.code}. Open it with your own web tool."))
            continue
        except lc.Refused as e:
            print(f"\nx {url}: {e}")
            continue
        except (OSError, ValueError, AttributeError, TypeError):
            print(f"\nx {url}: didn't open. Open it with your own web tool.")
            continue
        print(f"\n{final}\n  {title}\n  dates in the page's code: {', '.join(dates[::-1][:8]) or 'none, look in the text'}")
        wanted = lc.words(args.find)
        # Menus are the same on every page of a site. Print them once.
        menu = {l.strip() for p in saved().values() if lc.host_of(p["url"]) == lc.host_of(final) and same_page(p["url"]) != same_page(final) and p["kind"] == "page" for l in p["text"].split("\n")}
        lines = [l for l in text.split("\n") if l.strip() and l.strip() not in menu]
        if wanted:
            lines = [l for i, l in enumerate(lines) if any(w in " ".join(lines[max(0, i - 1):i + 2]).lower() for w in wanted)] or [f"(nothing about {args.find})"]
        body = "\n".join(lines)
        print("  " + body[:args.chars].replace("\n", "\n  ") + (f"\n  ... {len(body) - args.chars} more characters. Use --find or --chars." if len(body) > args.chars else ""))
        if len(text) < 200 and len(source) > 3000:
            print("  ! Almost no text. The page may need a browser: open it with your own web tool.")
        more = [u for u, t in dict(links).items() if lc.domain_of(u) == lc.domain_of(final) and u != final and not re.search(r"\?|/_next/|\.(?:js|css|xml|png|svg|jpg|pdf)$", u) and (USEFUL.search(urllib.parse.urlsplit(u).path) or USEFUL.search(t))]
        jobs_at = None if board else lc.find_board(html.unescape(source))
        if jobs_at:
            print(f"  job board: {jobs_at[3]}")
        if more:
            print("  worth opening: " + " ".join(more[:12]))
    n = len(glob.glob(path("pages", "web", "*.json")))
    print(f"\n{n} pages and ads saved in {path('pages', 'web')}")


def keep(url, asked, text, dates, kind):
    save(f"pages/web/{hashlib.sha1(same_page(url).encode()).hexdigest()[:12]}.json", {"url": url, "asked": asked, "text": text[:60000], "dates": dates, "kind": kind})


# ---------------------------------------------------------------- one fact

def check_fact(f, today, pages, own="", most=KEEP_DAYS):
    """(problem or "", what we know about it). A fact needs a quote, a link and a day."""
    quote, source, when = (str(f.get(k) or "").strip() for k in ("quote", "source", "date"))
    out = {"quote": quote, "source": source, "date": None, "live": False, "again": False, "proof": "read by the agent, not double-checked"}
    if len(squash(quote).split()) < 3 or not re.match(r"https?://", source):
        return "it needs a quote of 3 words or more and the link it came from", out
    page = pages.get(same_page(source))
    if page:
        if squash(quote) not in squash(page["text"]):
            return "the quote isn't on the page it names", out
        out["proof"] = "found on the page"
    if not when and page and len(page["dates"]) == 1:
        when = page["dates"][0]
    if when.lower() == "live":
        theirs = own and lc.domain_of(source) == own
        if not theirs:
            return '"live" is only for a page on their own website that has no date', out
        if page and page["dates"]:
            return f"that page does have a date: {page['dates'][-1]}", out
        out["live"] = True
        return "", out
    d = lc.parse_date(when, today)
    if not d:
        return "no date, so it's out" + ('. A page of their own that shows how things are today? Use "date": "live"' if own and lc.domain_of(source) == own else ""), out
    if d > today + datetime.timedelta(days=1):
        return f"{d} is in the future", out
    if page and not shows_date(page, d):
        if not re.search(r"\b(?:ago|today|yesterday)\b", page["text"], re.I):
            return f"the page doesn't show {day(d)}", out
        out["proof"] = "quote found, date read by the agent"
    near = dates_near(page["text"], quote) if page else []
    if near and d not in near:
        return f"next to those words the page shows {day(near[0])}, not {day(d)}", out
    out["date"] = d.isoformat()
    age = (today - d).days
    if age > most:
        return f"{day(d)} is {age} days old. The limit is {most}", out
    out["again"] = age > AGAIN_DAYS
    return "", out


def when_of(f):
    if f["live"]:
        return "on their site, no date"
    return day(datetime.date.fromisoformat(f["date"])) + (", CHECK AGAIN" if f["again"] else "")


def read_files(folder):
    out, problems = [], []
    for f in sorted(glob.glob(path(folder, "*.json")), key=lambda f: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", f)]):
        try:
            with open(f, encoding="utf-8") as fh:
                out.append((f, json.load(fh)))
        except ValueError as e:
            problems.append(f"{f} is not valid JSON: {e}")
    return out, problems


def doc(title, sub, body):
    return (f"<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>{html.escape(title)}</title>"
            f"<style>{lc.CSS}{CSS}</style><main>{lc.BOT}<h1>{html.escape(title)}</h1><p class=sub>{html.escape(sub)}</p>{body}</main></html>")


CSS = """
ol.f{list-style:none;margin:0;padding:0}ol.f li{border-top:1px solid #8883;padding:18px 0;display:grid;grid-template-columns:150px 1fr;gap:4px 24px}
ol.f b{font-weight:600;font-size:18px;display:block;letter-spacing:-.01em}ol.f time{color:#14161f}ol.f p{margin:4px 0 0}ul.n{margin:0;padding:0;list-style:none}ul.n li{border-top:1px solid #8883;padding:12px 0}
.mail{border:1px solid #8884;padding:18px 20px;margin:0 0 12px;white-space:pre-wrap}.mail b{display:block;font-weight:600;margin:0 0 10px}.mail small,.bad{color:#14161f;font-size:14px}
.three{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin:12px 0 8px}h3{font-size:19px;margin:32px 0 0;font-weight:600}h3 small{font-family:"SF Pro Text",-apple-system,BlinkMacSystemFont,Inter,sans-serif;line-height:1.5;margin-top:4px;color:#14161f;font-weight:400;font-size:14px;display:block}
@media(max-width:760px){.three{grid-template-columns:1fr}ol.f li{grid-template-columns:1fr}}"""


def link(url):
    e = html.escape
    return f"<a href=\"{e(url)}\" rel='noreferrer noopener'>{e(lc.host_of(url))}</a>" if re.match(r"https?://", url) else ""


# ---------------------------------------------------------------- one company

def cmd_research(args):
    today, pages = today_of(args), saved()
    files, problems = read_files("research")
    if args.file:
        files = [(f, d) for f, d in files if os.path.basename(f) == os.path.basename(args.file)]
    if not files:
        fail(f"write what you found to {path('research', 'company.json')} first." + (" " + "; ".join(problems) if problems else ""))
    for f, r in files:
        name, own = str(r.get("company") or "The company"), lc.domain_of(r.get("website"))
        good, out = [], []
        for n, x in enumerate(r.get("facts") or [], 1):
            why, c = check_fact(x, today, pages, own)
            if not why and not str(x.get("fact") or "").strip():
                why = "it has no \"fact\" line"
            (out if why else good).append({**x, **c, "why": why, "n": n})
        extra = good[MOST_FACTS:]
        good = good[:MOST_FACTS]
        kinds = {str(x.get("kind")).lower() if str(x.get("kind")).lower() in KINDS else "their site" for x in good}
        opened = max(int(r.get("pages_opened") or 0), sum(lc.domain_of(p["url"]) == own for p in {id(p): p for p in pages.values()}.values()) if own else 0)
        ready = len(good) >= ENOUGH_FACTS and len(kinds) >= ENOUGH_KINDS
        state = f"{len(good)} fact{'s' * (len(good) != 1)} from {len(kinds)} kind{'s' * (len(kinds) != 1)} of page. " + (
            "Enough to write to them." if ready else f"NOT ENOUGH to pitch, that takes {ENOUGH_FACTS} from {ENOUGH_KINDS} kinds. Ask them the questions.")
        holes = [h for h in r.get("not_found") or [] if h.get("looked_for") and h.get("where")]
        asks, guess = [str(q) for q in r.get("questions") or []][:3], r.get("guess") or {}
        if not any(x.get("own_words") for x in good):
            holes.append({"looked_for": "A line in the words of someone who runs it", "where": "the pages above", "result": "none"})
        print(f"\n  {name}" + (f" · {own}" if own else "") + f" · {day(today)}\n  {opened} pages opened. {state}\n")
        for n, x in enumerate(good, 1):
            print(f"  {n}. {x['fact']}\n     {when_of(x)} · \"{x['quote']}\"\n     {x['source']}" + (f"\n     Probably means: {x['problem']}" if x.get("problem") else ""))
        print("\n  NOT FOUND")
        for h in holes:
            print(f"  - {h['looked_for']}. Looked in: {h['where']}. Got: {h.get('result') or 'nothing'}")
        if asks:
            print("\n  ASK THEM")
            for n, q in enumerate(asks, 1):
                print(f"  {n}. {q}")
        strength = ""
        if guess.get("text"):
            ways = [w for w in guess.get("math") or [] if str(w).strip()]
            strength = "MEDIUM, two ways agree" if len(ways) > 1 else "WEAK, only one way to get there. Never put it in an email"
            print(f"\n  ONE GUESS ({strength})\n  {guess['text']}")
            for w in ways:
                print(f"  - {w}")
            if not ways:
                problems.append(f"{name}: a guess needs its math")
        if r.get("opinion"):
            print(f"\n  WHAT I'D DO\n  {r['opinion']}")
        loose = [str(n) for n, x in enumerate(good, 1) if x["proof"] != "found on the page"]
        if loose:
            print(f"\n  Not double-checked by the script (only your agent opened that page): fact {', '.join(loose)}")
        for x in out:
            print(f"REFUSED: fact {x['n']}, \"{str(x.get('fact') or x['quote'])[:70]}\": {x['why']}")
        if extra:
            print(f"Left out: {len(extra)} more. {MOST_FACTS} is the most, best first.")
        if not (r.get("not_found") or []):
            problems.append(f"{name}: \"not_found\" is empty. Say what you looked for and didn't find")
        if len(asks) < 2:
            problems.append(f"{name}: turn the 2 biggest holes into questions")
        if opened > MOST_PAGES:
            problems.append(f"{name}: {opened} pages opened. {MOST_PAGES} is enough, stop there")
        e = html.escape
        body = "<h2>What they said or did</h2><p>Last 60 days, or on their site today.</p><ol class=f>" + "".join(
            f"<li><time>{e(when_of(x))}</time><div><b>{e(str(x['fact']))}</b><p><q>{e(x['quote'])}</q> {link(x['source'])}</p>"
            + (f"<p>Probably means: {e(str(x['problem']))}</p>" if x.get("problem") else "") + "</div></li>" for x in good) + "</ol>"
        body += "<h2>Not found</h2><p>Looked for, and it isn't there.</p><ul class=n>" + "".join(
            f"<li>{e(str(h['looked_for']))}<br><small class=bad>Looked in: {e(str(h['where']))}. Got: {e(str(h.get('result') or 'nothing'))}</small></li>" for h in holes) + "</ul>"
        if asks:
            body += "<h2>Ask them</h2><p>The holes, as questions.</p><ul class=n>" + "".join(f"<li>{e(q)}</li>" for q in asks) + "</ul>"
        if guess.get("text"):
            body += f"<h2>One guess</h2><p>{e(strength)}</p><ul class=n><li>{e(str(guess['text']))}</li>" + "".join(f"<li class=bad>{e(str(w))}</li>" for w in guess.get("math") or []) + "</ul>"
        if r.get("opinion"):
            body += f"<h2>What I'd do</h2><p></p><ul class=n><li>{e(str(r['opinion']))}</li></ul>"
        page = path("research", os.path.splitext(os.path.basename(f))[0] + ".html")
        with open(page, "w", encoding="utf-8") as fh:
            fh.write(doc(name, f"{opened} pages opened on {day(today)}. {state}", body))
        print(f"\n  {page}  the same, to read")
    for p in problems:
        print("FIX: " + p)


# ---------------------------------------------------------------- score the real leads

BUDGET = {"lists": [{"name": "Budget", "yes_no": True, "questions": [
    {"id": "industry", "ask": "Are they in finance, healthcare or retail?"},
    {"id": "size", "ask": "Do they have 50 to 249 people?"},
    {"id": "pays_ai", "ask": "Do they already pay for AI?"},
    {"id": "volume", "ask": "Does someone there do the task 100 times a month or more?"},
    {"id": "pays_out", "ask": "Do they pay an outside company for it today?"},
    {"id": "owner", "ask": "Do you know which role runs it?"}]}]}
SCORE_HEAD = ["id", "company", "list", "question", "score", "why", "quote", "source", "date"]


def real_leads(wait):
    meta = lc.need_meta()
    by_id, res, _, _ = lc.results(meta)
    return by_id, res, [i for i in res if res[i]["verdict"] == "WRITE" or (wait and res[i]["verdict"] == "WAIT")]


def cmd_rank(args):
    by_id, res, ids = real_leads(args.wait)
    today = today_of(args)
    if not ids:
        fail("no company is WRITE yet. Finish the check first: only real leads get a score.")
    rub, file = load("rubric.json"), path("scores.csv")
    if not rub:
        if not args.budget:
            fail(f"write {path('rubric.json')} from their best and worst customers, or add --budget to use the 6 budget questions.")
        rub = BUDGET
        save("rubric.json", rub)
    lists = {l["name"]: l for l in rub.get("lists") or []}
    if not 1 <= len(lists) <= 2:
        fail("use one list of questions, or two when they sell to two kinds of buyer.")
    for name, l in lists.items():
        weights = sum(q.get("weight", 0) for q in l["questions"])
        if not l.get("yes_no") and weights != 100:
            fail(f'the weights of "{name}" add up to {weights}. Make them 100.')
    rows = []
    if os.path.exists(file):
        with open(file, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
    have = {str(r.get("id")) for r in rows}
    fresh = [i for i in sorted(ids, key=lc.write_order(res, by_id).get) if str(i) not in have][:args.batch]
    if fresh and (args.add or not rows):
        first = next(iter(lists.values()))
        rows += [{"id": i, "company": lc.safe_cell(by_id[i]["name"]), "list": first["name"], "question": q["id"], "score": "?", "why": "", "quote": "", "source": "", "date": ""}
                 for i in fresh for q in first["questions"]]
        with open(file, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, SCORE_HEAD, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
        print(f"{file}: {len(fresh)} companies added, {len(first['questions'])} questions each. Fill in score, why, quote and source, then run rank again.")
        for q in first["questions"]:
            print(f"  {q['id']}: {q['ask']}" + ("  yes, no or ?" if first.get("yes_no") else f"  1 = {q.get('1', '')}, 5 = {q.get('5', '')}"))
        return
    got, notes, pages, loose = {}, [], saved(), set()
    for n, r in enumerate(rows, 2):
        cid = int(r["id"]) if str(r.get("id") or "").isdigit() else 0
        l = lists.get(r.get("list"))
        q = next((q for q in l["questions"] if q["id"] == r.get("question")), None) if l else None
        if cid not in ids:
            notes.append(f"line {n}: {r.get('company') or cid} isn't a real lead in your check" + (f" ({res[cid]['verdict']})" if cid in res else "") + ", so it gets no score")
            continue
        if not q:
            notes.append(f"line {n}: no such list or question")
            continue
        a = got.setdefault(cid, {"list": r["list"], "points": {}, "why": {}})
        s, src = (r.get("score") or "").strip().lower(), (r.get("source") or "").strip()
        name, words, page = by_id[cid]["name"], squash(r.get("quote")), pages.get(same_page(src))
        linked = bool(re.match(r"https?://", src)) and bool(words)
        if s in ("yes", "4", "5") and linked and page and words not in squash(page["text"]):
            notes.append(f"line {n}: {name}, {q['id']}: the quote isn't on the page it names")
            continue
        if s in ("", "?"):
            continue
        if l.get("yes_no"):
            d = lc.parse_date(r.get("date"), today)
            if s not in ("yes", "no"):
                notes.append(f"line {n}: {name}: write yes, no or ?")
                continue
            if s == "yes" and not linked:
                notes.append(f"line {n}: {name}, {q['id']}: a yes needs a link and the exact words, so it counts as no")
                continue
            if s == "yes" and (not d or not 0 <= (today - d).days <= PROOF_DAYS):
                notes.append(f"line {n}: {name}, {q['id']}: the proof needs a date in the last 6 months. No date on the page? Use the day you opened it")
                continue
            a["points"][q["id"]] = 1 if s == "yes" else 0
        elif s not in ("1", "2", "3", "4", "5"):
            notes.append(f"line {n}: {name} has a score of {s}. Use 1 to 5")
            continue
        elif int(s) >= 4 and not linked:
            notes.append(f"line {n}: {name} got a {s} on {q['id']} with no link and exact words, so it wasn't counted")
            continue
        else:
            a["points"][q["id"]] = int(s)
        if s in ("yes", "4", "5") and not page:
            loose.add(name)
        if (r.get("why") or "").strip():
            a["why"][q["id"]] = (int(a["points"][q["id"]]) * q.get("weight", 1), r["why"].strip(), src)
    out = []
    for cid, a in got.items():
        l = lists[a["list"]]
        qs = l["questions"]
        if l.get("yes_no"):
            score, most = sum(a["points"].values()), len(qs)
            known = round(100 * len(a["points"]) / most)
            order = [a["why"][k] for k in ("volume", "pays_out", "owner", "pays_ai", "size", "industry") if k in a["why"] and a["points"].get(k)] or [w for w in a["why"].values() if w[0]]
        else:
            score, most = round(sum(q["weight"] * a["points"].get(q["id"], 1) / 5 for q in qs)), 100
            known = sum(q["weight"] for q in qs if q["id"] in a["points"])
            order = sorted(a["why"].values(), key=lambda w: -w[0])
        out.append({"id": cid, "company": by_id[cid]["name"], "score": score, "of": most, "known": known, "first": l.get("yes_no") and score >= round(most * 2 / 3),
                    "why": ". ".join(w[1].rstrip(".") for w in order[:2 if not l.get("yes_no") else 3]), "source": next((w[2] for w in order if w[2]), ""), "verdict": res[cid]["verdict"]})
    # A company you know little about can't be first, whatever it scored.
    if os.path.exists(path("ranking.json")):
        os.remove(path("ranking.json"))  # an old order mustn't break a tie
    fresh_first = lc.write_order(res, by_id)
    out.sort(key=lambda r: (r["known"] < 60 and r["of"] == 100, -r["score"] / r["of"], fresh_first[r["id"]]))
    save("ranking.json", [r["id"] for r in out])
    tied = {r["score"] for r in out if r["why"] and sum(x["score"] == r["score"] for x in out) > 1}
    lc.write_csv("call-list.csv", ["place", "company", "score", "of", "known_percent", "verdict", "why", "source"],
                 [[n, lc.safe_cell(r["company"]), r["score"], r["of"], r["known"], r["verdict"], lc.safe_cell(r["why"]), r["source"]] for n, r in enumerate(out, 1)], ",")
    print(f"\n  {len(out)} real leads, best first\n")
    for n, r in enumerate(out[:20], 1):
        full = round(10 * r["score"] / r["of"])
        print(f"  {n:>2}. {r['company'][:26]:<26} {r['score']:>3} of {r['of']}  {'█' * full}{'░' * (10 - full)}  {clip(r['why'], 110) or 'nothing found yet'}" + ("  (tied)" if r["score"] in tied and r["why"] else "") + (f"  ({r['known']}% of the questions answered)" if 0 < r["known"] < 60 else ""))
    if any(r["first"] for r in out):
        print(f"\n  Start with the {sum(bool(r['first']) for r in out)} that scored {round(out[0]['of'] * 2 / 3)} or more.")
    left = len(ids) - len(out)
    print("\n  A question with no answer counts as zero, so nobody moves up on a guess." + ("\n  Tied? The one with a budget title goes first, then the newest ad." if tied else "") + (f"\n  {left} real leads have no score yet. Run rank --add for the next ones." if left > 0 else ""))
    print(f"  {path('call-list.csv')}  saved" + (f"\n  {path('write-now.csv')}  now in this order" if os.path.exists(path("write-now.csv")) else ""))
    if loose:
        print(f"  The script never saw the proof page for: {', '.join(sorted(loose)[:10])}. Run open on it to have the quote checked.")
    if os.path.exists(path("write-now.csv")):
        with contextlib.redirect_stdout(io.StringIO()):
            lc.cmd_report(args)
    for n in notes:
        print("NOT COUNTED: " + n)


# ---------------------------------------------------------------- their job ads against your problem

SAW_HIRING = re.compile(r"\b(?:saw|noticed|see|seen|spotted)\b[^.?!]{0,30}\b(?:hiring|job (?:ad|post|opening)|recruiting)", re.I)


def cmd_ads(args):
    if args.report:
        return ads_report(args)
    meta = lc.need_meta()
    by_id, res, joined, _ = lc.results(meta)
    read = [a for _, d in read_files("ads")[0] for a in (d if isinstance(d, list) else [d])]
    done, finished = {same_page(a.get("source")) for a in read}, {str(a.get("id")) for a in read if str(a.get("rest") or "").upper() == "NONE"}
    ids = {int(i) for i in re.findall(r"\d+", args.only)} if args.only else None
    wanted, shown, left = lc.words(args.find) or meta["problem"], 0, 0
    for g in meta["companies"]:
        i = g["id"]
        if (i not in ids) if ids else (i in joined or str(i) in finished or res[i]["verdict"] == "DROP"):
            continue
        jobs = [j for j in (load(f"pages/{i}.json") or {"jobs": []})["jobs"] if j["text"] and lc.ad_kind(j["title"]) in ("ok", "maybe") and same_page(j["url"]) not in done]
        jobs = [j for j in jobs if not j.get("for") or lc.name_key(j["for"]) == lc.name_key(g["name"])]
        if not jobs:
            continue
        hits = lambda j: sum(w in (j["title"] + " " + j["text"]).lower() for w in wanted)
        jobs.sort(key=lambda j: (-hits(j), -int((j["date"] or "0").replace("-", ""))))
        if shown >= args.batch:
            left += 1
            continue
        shown += 1
        print(f"\n[{i}] {g['name']} · {res[i]['verdict']} · {len(jobs)} ad{'s' * (len(jobs) != 1)} to read")
        for j in jobs[:args.each]:
            print(f"  \"{j['title']}\" {j['date'] or 'no date'} {j['url']}\n    " + " ".join(j["text"].split())[:args.chars])
        if len(jobs) > args.each:
            print(f"  and {len(jobs) - args.each} more: use --only {i} --each {len(jobs)}")
    print(f"\n{shown} companies shown, {left} after these." if shown else "No ad left to read. Run ads --report. No ads at all? Run boards first, or open the ad with open.")


def ads_report(args):
    today, pages = today_of(args), saved()
    files, problems = read_files("ads")
    rows = [a for _, d in files for a in (d if isinstance(d, list) else [d]) if a.get("source") or a.get("label")]
    if not rows:
        fail(f"write what you read to {path('ads', '1.json')} first." + (" " + "; ".join(problems) if problems else ""))
    meta = load("companies.json")
    by_id = {g["id"]: g for g in meta["companies"]} if meta else {}
    out = []
    for a in rows:
        g = by_id.get(int(a["id"])) if str(a.get("id") or "").isdigit() else None
        name, src, label = str(a.get("company") or (g or {}).get("name") or "?"), str(a.get("source") or ""), str(a.get("label") or "").upper()
        own, page, line = (g or {}).get("domain") or lc.domain_of(a.get("website")), pages.get(same_page(src)), str(a.get("sentence") or "").strip()
        tag = f"{name}, \"{a.get('title') or 'ad'}\""
        if label not in ("HIGH", "WEAK", "NONE"):
            problems.append(f"{tag}: label it HIGH, WEAK or NONE")
            label = "NONE"
        if label != "NONE" and (not line or not re.match(r"https?://", src)):
            problems.append(f"{tag}: no sentence and link, so it's NONE")
            label = "NONE"
        elif label != "NONE" and page and squash(line) not in squash(page["text"]):
            problems.append(f"{tag}: the sentence isn't in the ad, so it's NONE")
            label, line = "NONE", ""
        d = lc.parse_date((page or {}).get("dates", [None])[0] if (page or {}).get("dates") else a.get("date"), today)
        old = not d or (today - d).days > KEEP_DAYS
        tools = []
        for t in a.get("tools") or []:
            says, words = str(t.get("says") or "").upper(), str(t.get("sentence") or "")
            sure = says in ("KEEP", "ADD", "LEAVE") and squash(str(t.get("name"))) in squash(words) and words and (not page or squash(words) in squash(page["text"]))
            tools.append(f"{t.get('name')} {says if sure else 'UNKNOWN'}")
        second, two = a.get("second") or {}, None
        if second:
            why, two = check_fact(second, today, pages, own)
            if not why and same_page(second.get("source")) == same_page(src):
                why = "it's the same page, so it's the same reason"
            if why:
                problems.append(f"{tag}: the second reason doesn't count, {why}")
                two = None
        opener = str(a.get("open_with") or "")
        if SAW_HIRING.search(opener):
            problems.append(f"{tag}: don't open with \"I saw you're hiring\". Open with the task in their ad")
            opener = ""
        call = "SKIP" if label == "NONE" else "WRITE NOW" if label == "HIGH" and two and not old else "WAIT FOR A SECOND REASON" if label == "HIGH" and not old else "NOT YET"
        why = ("their ad is too old or has no date" if label == "HIGH" and old else "they don't say your problem out loud" if label == "WEAK" else "")
        out.append({"call": call, "company": name, "ad": str(a.get("title") or ""), "date": d.isoformat() if d else "", "label": label, "sentence": line, "source": src, "why": why,
                    "second": f"{second.get('reason') or second.get('quote')} ({when_of(two)})" if two else "", "second_source": two["source"] if two else "", "tools": ", ".join(tools), "open_with": opener,
                    "proof": "found in the ad" if page else "read by the agent, not double-checked"})
    order = ("WRITE NOW", "WAIT FOR A SECOND REASON", "NOT YET", "SKIP")
    out.sort(key=lambda r: (order.index(r["call"]), r["date"] and -int(r["date"].replace("-", "")) or 0))
    print(f"\n  {len(out)} ads read. " + ", ".join(f"{sum(r['label'] == l for r in out)} {l}" for l in ("HIGH", "WEAK", "NONE")))
    for call in order:
        rows = [r for r in out if r["call"] == call]
        if not rows:
            continue
        print(f"\n  {call}")
        if call == "SKIP":
            print("  " + ", ".join(dict.fromkeys(f"{r['company']} ({r['ad']})" for r in rows)))
            continue
        for name in dict.fromkeys(r["company"] for r in rows):
            same = [r for r in rows if r["company"] == name]
            r = same[0]
            more = f", and {len(same) - 1} more ad{'s' * (len(same) > 2)}" if len(same) > 1 else ""
            print(f"  - {name}, {r['ad']}, {r['date'] or 'no date'}{more}: \"{r['sentence']}\"" + (f" ({r['why']})" if r["why"] else ""))
            for k, v in (("second reason", r["second"]), ("tools", ", ".join(dict.fromkeys(x["tools"] for x in same if x["tools"]))), ("open with", r["open_with"])):
                if v:
                    print(f"      {k}: {v}")
    lc.write_csv("ads-read.csv", list(out[0]), [[lc.safe_cell(v) for v in r.values()] for r in out], ",")
    print(f"\n  {path('ads-read.csv')}  saved")
    for p in problems:
        print("FIX: " + p)


# ---------------------------------------------------------------- the first emails

# 32 phrases that make people stop reading: 16 sound like AI wrote them, 16 sound like an ad. Our own list, no study behind it.
SOUNDS_AI = ("finds you well", "hope you're doing well", "hope all is well", "I'm reaching out to", "In today's digital landscape", "In an ever-evolving",
             "Take your business to the next level", "Unlock the full potential", "Harness the power of", "Look no further", "Imagine a world where", "State-of-the-art",
             "Cutting-edge", "Game-changing", "As an AI", "I'm an AI assistant")
SOUNDS_AD = ("Don't miss out", "Last chance", "Offer ends", "While supplies last", "For a limited time", "Sign up today", "Order now", "Book your spot", "Best price", "Money back",
             "100% guaranteed", "No strings attached", "Save big", "Once in a lifetime", "You've been selected", "Skyrocket your")
# Words people say they spot.
ALSO = ("leverage", "streamline", "elevate", "delve", "utilize", "synergize", "synergy", "comprehensive", "furthermore", "moreover", "seamless", "seamlessly", "I was impressed by", "I came across",
        "I would love to", "I'd love to", "drive growth", "just following up", "just checking in", "reaching out because", "just wanted to", "quick question", "touch base", "circle back")
MOST_WORDS = {1: 50, 2: 75, 3: 40}
GREETING = re.compile(r"^\s*(?:hi|hello|hey|dear)\b[^\n,!]*[,!]?\s*", re.I)


def phrases(text):
    """[(words as written, why)]. Plain matching, no AI."""
    flat = re.sub(r"\s+", " ", text.replace("\u2019", "'").replace("\u2018", "'").replace("\u2011", "-"))
    found, spans = [], []
    for group, why in ((SOUNDS_AI, "sounds like AI"), (SOUNDS_AD, "sounds like an ad"), (ALSO, "everyone's AI writes this")):
        for p in group:
            m = re.search(r"(?<!\w)" + re.escape(p) + r"(?!\w)", flat, re.I)
            if m and not any(m.start() < b and a < m.end() for a, b in spans):
                found.append((m[0], why))
                spans.append(m.span())
    return found


NUMBER = {w: str(n) for n, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}
NUMBER.update({"fifteen": "15", "twenty": "20", "thirty": "30", "forty": "40", "fifty": "50", "sixty": "60", "seventy": "70", "eighty": "80", "ninety": "90",
               "hundred": "100", "hundreds": "100", "thousand": "1000", "thousands": "1000", "million": "1000000", "millions": "1000000", "half": "half", "twice": "twice", "double": "twice"})
COUNTED = re.compile(r"[\s-]*(?:%|percent|times|x\b|(?:business |working )?(?:minute|hour|day|night|week|month|quarter|year|people|person|customer|client|shop|store|hotel|company|companies|team|euro|dollar|pound|order|ticket|question)s?\b)", re.I)


def numbers(text):
    """[(as written, its value, True when it counts something)], in digits or in words."""
    out = []
    for m in re.finditer(r"\d+(?:[.,]\d+)*|\b(?:" + "|".join(NUMBER) + r")\b", text, re.I):
        value = NUMBER.get(m[0].lower()) or re.sub(r"[.,](?=\d{3}\b)", "", m[0])
        single = m[0].lower() == "one" and not re.match(r"[\s-]*(?:%|percent|(?:minute|hour|week|month|quarter|year)s?\b)", text[m.end():], re.I)
        out.append((m[0], value, bool(COUNTED.match(text[m.end():])) and not single))
    return out


def lint(subject, body, n=1, company="", product="", first="", known=None):
    """Every reason to stop this email. It never fixes one: a fix is a new draft."""
    subject, body = subject.strip(), body.strip()
    text, bad = subject + "\n" + body, []
    say = lambda words, why: bad.append((words, why))
    bad += phrases(text)
    for m in re.findall(r"\{\{[^}]*\}\}|\{(?!first_name\})[^}]*\}|\[[^\]]*\]|<[A-Za-z][^>]*>", text):
        say(m, "a gap nobody filled in")
    count = len(re.findall(r"\S+", body))
    if count > MOST_WORDS[n]:
        say(f"{count} words", f"the day {(0, 3, 10)[n - 1]} email gets {MOST_WORDS[n]} at most")
    links = re.findall(r"https?://\S+|\bwww\.\S+", body)
    if len(links) > (0 if n == 1 else 1):
        say(links[-1], "no link in the first email" if n == 1 else "one link at most")
    if body.count("?") > 1:
        say(f"{body.count('?')} questions", "ask one")
    if n == 1:
        start = re.search(r"\w[\w']*", GREETING.sub("", body, count=1).replace("\u2019", "'"))
        if start and start[0].lower().split("'")[0] in ("i", "we", "my", "our"):
            say(start[0], "the first word is about you, not them")
        m = SAW_HIRING.search(body)
        if m:
            say(m[0], "everyone opens with their job ad. Open with the task in it")
        if product and re.search(r"(?<!\w)" + re.escape(product) + r"(?!\w)", text, re.I):
            say(product, "no product name in the first email")
    m = re.search(r"[^\n]{0,18}(?:\u2014|\u2013| -- | - )[^\n]{0,18}", text)
    if m:
        say(m[0].strip(), "a long dash. Use a full stop")
    if re.search(r"(?m)^\s*(?:[-*\u2022]|\d+[.)])\s", body):
        say("a list", "write it like a person, in lines")
    if re.search(r"\*\*|__|<b>", text):
        say("bold", "plain text only")
    if "!" in text:
        say("!", "no exclamation marks")
    if n == 2:
        if first and subject != "Re: " + first:
            say(subject or "no subject", f"same thread, so it should be \"Re: {first}\"")
    elif re.match(r"\s*(?:re|fwd?)\s*:", subject, re.I):
        say(subject, "a fake reply")
    elif not subject or subject != subject.lower() or not 2 <= len(subject.split()) <= 5:
        say(subject or "no subject", "the subject gets 2 to 5 words, all lowercase")
    elif "{first_name}" in subject or (company and lc.name_key(company).split() and re.search(r"\b" + re.escape(lc.name_key(company)) + r"\b", squash(subject))):
        say(subject, "no names in the subject")
    if known is not None:
        have = {v for _, v, _ in numbers(known)}
        for num, value, counted in dict.fromkeys(numbers(text)):
            # "The top 3" is fine. "Three days" is a claim.
            if value not in have and (counted or value not in ("1", "2", "3")):
                say(num, "no source for this number. Is it about you? Add it to \"ours\"")
    return bad


def not_on_page(text, g, r):
    """Numbers in an opening line that no saved page of theirs shows. Nothing saved, nothing to say."""
    own = [p["text"] for p in saved().values() if g["domain"] and lc.domain_of(p["url"]) == g["domain"]]
    mine = load(f"pages/{g['id']}.json") or {"pages": [], "jobs": []}
    own += [p["text"] for p in mine["pages"]] + [j["title"] + " " + j["text"] for j in mine["jobs"]]
    if not own:
        return []
    have = {v for _, v, _ in numbers(" ".join(own + [r.get("quote") or ""]))} | {str(len(mine["jobs"]))}
    return [f'"{w}"' for w, v, counted in dict.fromkeys(numbers(text)) if v not in have and (counted or v not in ("1", "2", "3"))]


def split_mail(text):
    m = re.match(r"\s*subject:[ \t]*([^\n]*)\n", text, re.I)
    return (m[1], text[m.end():]) if m else ("", text)


def cmd_emails(args):
    if args.check:
        try:
            with open(args.check, encoding="utf-8-sig") as f:
                subject, body = split_mail(f.read())
        except OSError as e:
            fail(f"can't read {args.check}: {e.strerror}")
        bad = [b for b in lint(subject, body, args.number, product=args.product or "") if subject or "subject" not in b[1]]
        print(f"STOP. {len(bad)} thing{'s' * (len(bad) != 1)} to fix:" if bad else "Nothing found. Now ask: could you film the thing it talks about? If not, it's still too vague.")
        for words, why in bad:
            print(f"  \"{words}\": {why}")
        claims = [w for w, v, counted in dict.fromkeys(numbers(subject + "\n" + body)) if counted or v not in ("1", "2", "3")]
        if claims:
            print(f"  Where do these come from? {', '.join(claims)}. A number needs a page or the person's word.")
        return
    today, pages = today_of(args), saved()
    files, problems = read_files("emails")
    if not files:
        fail(f"write the drafts to {path('emails', '1.json')} first." + (" " + "; ".join(problems) if problems else ""))
    meta = load("companies.json")
    by_id, res, joined, _ = lc.results(meta) if meta else ({}, {}, {}, [])
    people = contacts(meta, joined) if meta else {}
    place = lc.write_order(res, by_id) if meta else {}
    good, bad, product, seen = [], [], args.product or "", set()
    for f, data in files:
        data = {"drafts": data} if isinstance(data, list) else data
        product, ours = data.get("product") or product, " ".join(map(str, data.get("ours") or []))
        for d in data.get("drafts") or []:
            cid = int(d["id"]) if str(d.get("id") or "").isdigit() else None
            cid = joined.get(cid, cid)
            g = by_id.get(cid) or {}
            name, own, stops = str(g.get("name") or d.get("company") or "?"), g.get("domain") or lc.domain_of(d.get("website")), []
            if cid is not None and cid not in by_id:
                stops.append((0, str(cid), "no company with this number in your check"))
            elif cid is not None and res[cid]["verdict"] != "WRITE":
                stops.append((0, name, f"the check says {res[cid]['verdict']}: {res[cid]['why']}"))
            if name in seen:
                stops.append((0, name, "there's already a draft for this company"))
            seen.add(name)
            facts = []
            for x in d.get("facts") or []:
                r = res.get(cid) or {}
                if not x.get("date") and r.get("quote") and squash(r["quote"]) == squash(x.get("quote")):
                    x = {**x, "date": r.get("newest")}
                why, c = check_fact(x, today, pages, own)
                if why:
                    stops.append((0, str(x.get("quote") or "a fact")[:60], why))
                else:
                    facts.append(c)
            if not d.get("facts"):
                stops.append((0, name, "no proof, so don't write"))
            if not str(d.get("reason") or "").strip():
                stops.append((0, name, "no reason to write this month"))
            mails = d.get("emails") or []
            if not 1 <= len(mails) <= 3:
                stops.append((0, name, "write 1 to 3 emails, then stop"))
            known = " ".join([x["quote"] for x in facts] + [day(datetime.date.fromisoformat(x["date"])) for x in facts if x["date"]] + [ours])
            first = str((mails[0] if mails else {}).get("subject") or "").strip()
            for n, m in enumerate(mails[:3], 1):
                stops += [(n, w, y) for w, y in lint(str(m.get("subject") or ""), str(m.get("body") or ""), n, name, product, first, known)]
            row = {"id": cid, "company": name, "reason": str(d.get("reason") or "").strip(), "role": re.sub(r"^the ", "", str(d.get("role") or "").strip(), flags=re.I), "facts": facts, "emails": mails[:3], "stops": stops}
            (bad if stops else good).append(row)
    good.sort(key=lambda r: place.get(r["id"], 10 ** 6))
    groups = {}
    for r in good:
        groups.setdefault(r["reason"].lower(), []).append(r)
    for rows in groups.values():
        for n, r in enumerate(rows):
            r["group"] = rows[0]["reason"] + (f", batch {n // PER_REASON + 1}" if len(rows) > PER_REASON else "")
    table = []
    for rows in groups.values():
        for r in rows:
            first, address, job = people.get(r["id"], ("", "", ""))
            cells = [r["group"], r["company"], r["role"], first, address, job]
            for n in range(3):
                m = r["emails"][n] if n < len(r["emails"]) else {}
                cells += [str(m.get("subject") or ""), fill(str(m.get("body") or ""), first)]
            table.append([lc.safe_cell(c) if "\n" not in str(c) else ("'" if str(c)[:1] in "=+-@" else "") + str(c) for c in cells] + [" | ".join(x["source"] for x in r["facts"])])
    lc.write_csv("first-emails.csv", ["reason", "company", "write_to", "first_name", "email", "their_job", "day_0_subject", "day_0", "day_3_subject", "day_3", "day_10_subject", "day_10", "proof"], table, ",")
    print(f"\n  {len(good) + len(bad)} compan{'y' if len(good) + len(bad) == 1 else 'ies'}. {len(good)} ready for you to read, {len(bad)} stopped. Nothing was sent.")
    shown = 0
    for rows in groups.values():
        print(f"\n  WHY NOW: {rows[0]['reason']} ({len(rows)})" + (f". {PER_REASON} at a time, so {-(-len(rows) // PER_REASON)} batches" if len(rows) > PER_REASON else ""))
        for r in rows[:max(0, 5 - shown)]:
            shown += 1
            print(f"\n    {r['company']}" + (f". Write to: {r['role']}" if r["role"] else ""))
            for n, m in enumerate(r["emails"]):
                print(f"\n    Day {(0, 3, 10)[n]}. Subject: {m.get('subject')}\n      " + re.sub(r"\n+", "\n      ", str(m.get("body")).strip()))
    if bad:
        print("\n  STOPPED, fix these")
        for r in bad[:20]:
            print(f"  - {r['company']}")
            for n, w, why in r["stops"]:
                print(f"      {'email ' + str(n) + ': ' if n else ''}\"{w}\": {why}")
        if len(bad) > 20:
            print(f"  and {len(bad) - 20} more. Fix these first, then run it again")
    if len(good) > shown:
        print(f"\n  and {len(good) - shown} more in {path('first-emails.html')}")
    if any(people.get(r["id"], ("", "", ""))[1] and r["role"] for r in good):
        print("\n  The address is the first person your list has at each company. Check it's the right one: \"write_to\" is who should get it.")
    if any(x["again"] for r in good for x in r["facts"]):
        print("\n  Open these again before you send, the fact is over 30 days old: " + ", ".join(r["company"] for r in good if any(x["again"] for x in r["facts"])))
    loose = [r["company"] for r in good if any(x["proof"] != "found on the page" for x in r["facts"])]
    if loose:
        print(f"\n  The script couldn't double-check the quote for: {', '.join(loose[:10])}")
    if not product:
        print("\n  Add \"product\": \"its name\" to the file, so the first email never says it.")
    e = html.escape
    body = "".join(f"<h2>{e(rows[0]['reason'])}</h2><p>{len(rows)} compan{'y' if len(rows) == 1 else 'ies'}</p>" + "".join(
        f"<h3>{e(r['company'])}<small>{e('Write to: ' + r['role'] + '. ' if r['role'] else '')}Proof: " + ", ".join(f"<q>{e(x['quote'])}</q> {link(x['source'])}, {e(when_of(x))}" for x in r["facts"]) + "</small></h3><div class=three>"
        + "".join(f"<div class=mail><small>Day {(0, 3, 10)[n]}</small><b>{e(str(m.get('subject') or ''))}</b>{e(fill(str(m.get('body') or '').strip(), people.get(r['id'], ('', '', ''))[0]))}</div>" for n, m in enumerate(r["emails"])) + "</div>"
        for r in rows) for rows in groups.values())
    if bad:
        body += "<h2>Stopped</h2><p>Not ready. The words, and why.</p><ul class=n>" + "".join(
            f"<li>{e(r['company'])}" + "".join(f"<br><small class=bad>{e(w)}: {e(why)}</small>" for _, w, why in r["stops"]) + "</li>" for r in bad) + "</ul>"
    with open(path("first-emails.html"), "w", encoding="utf-8") as fh:
        fh.write(doc(f"{len(good)} first emails to read", "Drafts. Nothing was sent. You read them, you press send.", body))
    print(f"\n  {path('first-emails.html')}  to read them\n  {path('first-emails.csv')}   to load in your own email tool")
    for p in problems:
        print("FIX: " + p)


def fill(body, first):
    """The name goes in here, on your computer, so the agent never has to open that column."""
    return body.replace("{first_name}", first) if first else re.sub(r" \{first_name\}", "", body)


def contacts(meta, joined):
    """{company: (first name, email, their own job)} of the first person per company, like write-now.csv."""
    try:
        header, rows, _, _ = lc.read_table(meta["list"])
    except SystemExit:
        return {}
    low = [lc.plain(h) for h in header]
    at = lambda *names: next((low.index(n) for n in names if n in low), None)
    first, whole, mail = at("first name", "given name", "contact first name"), at("full name", "contact name", "name", "contact", "person name"), at(*lc.COLUMNS["email"])
    _, theirs = lc.find_columns(header, "")
    job = header.index(theirs) if theirs else None
    home = {}
    for g in meta["companies"]:
        for n in g["rows"]:
            home[n] = joined.get(g["id"], g["id"])
    out = {}
    for n in sorted(home):
        if home[n] in out or n >= len(rows):
            continue
        name = rows[n][first] if first is not None else (rows[n][whole].split() or [""])[0] if whole is not None else ""
        out[home[n]] = (name.strip().title() if name.isupper() or name.islower() else name.strip(), rows[n][mail].strip() if mail is not None else "", rows[n][job].strip() if job is not None else "")
    return out


def add_commands(sub, argparse):
    a = sub.add_parser("open", help="read pages and keep them, so quotes can be checked")
    a.add_argument("url", nargs="+")
    a.add_argument("--find", help="only the lines about these words, with commas")
    a.add_argument("--chars", type=int, default=5000)
    a.set_defaults(run=cmd_open)
    a = sub.add_parser("research", help="check the facts about one company and print them")
    a.add_argument("file", nargs="?")
    a.set_defaults(run=cmd_research)
    a = sub.add_parser("rank", help="score the real leads and put the best first")
    a.add_argument("--budget", action="store_true", help="use the 6 budget questions")
    a.add_argument("--add", action="store_true", help="add the next companies to scores.csv")
    a.add_argument("--batch", type=int, default=10)
    a.add_argument("--wait", action="store_true", help="score the WAIT companies too")
    a.set_defaults(run=cmd_rank)
    a = sub.add_parser("ads", help="read their job ads against your problem")
    a.add_argument("--find", help="words your problem goes by, with commas")
    a.add_argument("--only", help="company numbers, with commas")
    a.add_argument("--batch", type=int, default=10)
    a.add_argument("--each", type=int, default=4)
    a.add_argument("--chars", type=int, default=1800)
    a.add_argument("--report", action="store_true", help="check what you read and print the result")
    a.set_defaults(run=cmd_ads)
    a = sub.add_parser("emails", help="check your first email drafts. It never sends them")
    a.add_argument("--check", metavar="FILE", help="check one email in a text file")
    a.add_argument("--number", type=int, choices=(1, 2, 3), default=1)
    a.add_argument("--product", help="your product's name, so the first email never says it")
    a.set_defaults(run=cmd_emails)
    for name in ("open", "research", "rank", "ads", "emails"):
        sub.choices[name].add_argument("--today", help=argparse.SUPPRESS)
