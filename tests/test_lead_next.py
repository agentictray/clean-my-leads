"""What comes after the check. Run with: python3 -m unittest discover -s tests"""
import csv
import datetime
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), "skills", "clean-my-leads", "scripts")]
import lead_next as nx
from test_clean_my_leads import Run as Base

T = "2026-12-28"
NEWS = "https://fernhill.example/news"
AD = "https://boards.greenhouse.io/fernhill/jobs/4101"
WAITED = "In November you waited three days for an answer."
GOOD = ("your three day wait", "Hi {first_name},\n\nYour news page says customers waited three days for an answer in November. That usually means the January sale brings it back. "
                               "We answer sizes and returns questions for shops. Want to see it on yours?")


class Lint(unittest.TestCase):
    def why(self, subject=GOOD[0], body=GOOD[1], n=1, **k):
        return " / ".join(y for _, y in nx.lint(subject, body, n, **k))

    def test_a_good_email_passes(self):
        self.assertEqual(nx.lint(*GOOD, 1, "Fernhill Outdoor", "Botly", known=WAITED), [])

    def test_all_32_phrases(self):
        self.assertEqual(len(nx.SOUNDS_AI + nx.SOUNDS_AD), 32)
        for p in nx.SOUNDS_AI + nx.SOUNDS_AD:
            self.assertTrue(nx.phrases(f"Hello. {p.upper()} now."), p)
        self.assertTrue(nx.phrases("In today\u2019s digital\nlandscape"))
        for fine in ("The dinner was good", "He is a prominent winnersh local", "We double yours"):
            self.assertEqual(nx.phrases(fine), [], fine)

    def test_every_rule(self):
        for part, k in {
            "nobody filled in": dict(body="Your {{company}} page"), "day 0 email gets 50": dict(body="word " * 51), "no link": dict(body="Your page https://a.example"), "ask one": dict(body="Yours? Really?"),
            "about you, not them": dict(body="Hi Ana, we've built a thing"), "no product name": dict(body="Try Botly", product="Botly"), "long dash": dict(body="Your page \u2014 slow"),
            "write it like a person": dict(body="Your page:\n- slow"), "plain text": dict(body="Your **page**"), "exclamation": dict(body="Your page!"), "a fake reply": dict(subject="Re: your page"),
            "all lowercase": dict(subject="Your Page"), "2 to 5 words": dict(subject="page"), "no names": dict(subject="fernhill outdoor returns", company="Fernhill Outdoor Ltd"),
            "no source for this number": dict(body="Your 900 questions", known="nothing"), "opens with their job ad": dict(body="Hi Ana, saw that you're hiring a rep"),
            "same thread": dict(subject="hello again", n=2, first="your page")}.items():
            self.assertIn(part, self.why(**k), part)

    def test_follow_ups(self):
        self.assertEqual(self.why("Re: your page", "Hi Ana, I made it anyway. See https://a.example/1. Want the rest?", 2, first="your page"), "")
        self.assertEqual(self.why("right person?", "Hi {first_name}, I may be writing to the wrong person. Who looks after returns?", 3), "")

    def test_numbers_in_words(self):
        for body, known, stopped in (("You waited nine weeks", WAITED, True), ("You waited three days", WAITED, False), ("You waited 3 days", WAITED, False), ("You waited two days", WAITED, True),
                                     ("The top 3 are boots, tents and hats", "", False), ("One of your ads", "", False), ("Half of it is returns", "", True), ("You see 11,000 patients", "11000 patients", False)):
            self.assertEqual("no source" in self.why(body=body, subject="your slow page", known=known), stopped, body)

    def test_name_goes_in_here(self):
        self.assertEqual((nx.fill("Hi {first_name},", "Ana"), nx.fill("Hi {first_name},", "")), ("Hi Ana,", "Hi,"))


class Facts(unittest.TestCase):
    today = datetime.date(2026, 12, 28)
    pages = {"a.example/news": {"url": "https://a.example/news", "text": "News\n10 December 2026\nWe ran out of people.", "dates": [], "kind": "page"}}

    def test_a_page_with_many_dates(self):
        log = {"a.example/log": {"url": "https://a.example/log", "text": "Changelog\nDec 23, 2026\nNew login page.\nDec 2, 2026\nWe answer tickets faster now.\nNov 3, 2026\nDark mode for all.", "dates": [], "kind": "page"}}
        ask = lambda date: nx.check_fact({"quote": "We answer tickets faster", "source": "https://a.example/log", "date": date}, self.today, log)[0]
        self.assertEqual(ask("2026-12-02"), "")
        self.assertIn("shows 2 Dec 2026, not 23 Dec 2026", ask("2026-12-23"))

    def check(self, **k):
        return nx.check_fact({"quote": "We ran out of people", "source": "https://www.a.example/news/", "date": "2026-12-10", **k}, self.today, self.pages, "a.example")

    def test_facts(self):
        self.assertEqual((self.check()[0], self.check()[1]["proof"]), ("", "found on the page"))
        for part, k in {"isn't on the page": dict(quote="We are out of money"), "doesn't show 11 Dec 2026": dict(date="2026-12-11"), "no date": dict(date=""), "days old": dict(date="2026-05-10", source="https://b.example/"),
                        "in the future": dict(date="2027-05-10"), "3 words": dict(quote="people"), "own website": dict(date="live", source="https://b.example/")}.items():
            self.assertIn(part, self.check(**k)[0])
        self.assertEqual((self.check(date="live")[0], self.check(date="live")[1]["live"]), ("", True))
        self.assertTrue(self.check(date="2026-11-10", source="https://b.example/")[1]["again"])
        self.assertIn("not double-checked", self.check(source="https://b.example/")[1]["proof"])


class After(Base):
    def setUp(self):
        super().setUp()
        self.prepare("First name,Email,Company,Website,Job title,Job URL,Date posted\nLEO,leo@fernhill.example,Fernhill Outdoor,fernhill.example,Customer Support Specialist,https://boards.greenhouse.io/fernhill,2026-12-18\n"
                     "Ana,ana@quillbank.example,Quillbank,quillbank.example,Customer Support Associate,https://jobs.lever.co/quillbank,2026-12-15\nBo,bo@peakline.example,Peakline,peakline.example,Customer Support Representative,https://jobs.lever.co/peakline,2026-12-27\n",
                     "--problem", "repeat questions")
        self.run_script("boards")
        self.id = {c["name"]: c["id"] for c in self.read("companies.json")["companies"]}
        self.verdict({"id": self.id["Fernhill Outdoor"], "hires_for": "itself", "quote": "You answer our customers by chat and email.", "source": "https://boards.greenhouse.io/fernhill/jobs/4100"},
                     {"id": self.id["Quillbank"], "hires_for": "itself", "quote": "Help our customers when a payment gets stuck.", "source": "https://jobs.lever.co/quillbank/quillbank-0"},
                     {"id": self.id["Peakline"], "hires_for": "others", "quote": "Our client, a home security brand", "source": "https://jobs.lever.co/peakline/peakline-0"})
        self.run_script("report")

    def put(self, name, data):
        self.write("clean-my-leads/" + name, json.dumps(data))

    def test_research(self):
        out = self.run_script("open", "fernhill.example/news", "https://nowhere.example")
        self.assertIn("2026-12-10", out)
        self.assertIn("x https://nowhere.example", out)
        fact = lambda f, q, s, d, k: {"fact": f, "quote": q, "source": s, "date": d, "kind": k}
        good = [fact("Slow", WAITED, NEWS, T.replace("28", "10"), "news"), fact("Tools", "Choose and run the tools that answer repeat questions", AD, "", "job ad"), fact("Volume", "We get about 900 questions a week in winter.", AD.replace("4101", "4100"), "", "job ad")]
        self.put("research/fernhill.json", {"company": "Fernhill Outdoor", "website": "fernhill.example", "facts": good + [fact("Made up", "We raised ten million", NEWS, "2026-12-10", "news")],
                                            "guess": {"text": "450 a week", "math": ["900 x half"]}, "not_found": [{"looked_for": "Their tool", "where": "3 ads"}], "questions": ["a?", "b?"]})
        out = self.run_script("research")
        for part in ("3 facts from 2 kinds of page. Enough", 'REFUSED: fact 4, "Made up": the quote isn\'t on the page', "WEAK", "Their tool. Looked in: 3 ads. Got: nothing", "words of someone who runs it"):
            self.assertIn(part, out)
        self.put("research/fernhill.json", {"company": "Fernhill Outdoor", "website": "fernhill.example", "facts": good[:1]})
        out = self.run_script("research")
        self.assertIn("NOT ENOUGH", out)
        self.assertIn('"not_found" is empty', out)

    def test_budget_score(self):
        self.run_script("rank", ok=False)
        self.run_script("rank", "--budget")
        rows = self.read("scores.csv")
        self.assertEqual((len(rows), {r["company"] for r in rows}), (12, {"Fernhill Outdoor", "Quillbank"}))
        for r in rows:
            if r["company"] == "Quillbank":
                r.update(score="yes", source="https://quillbank.example/", why=r["question"], quote="Used by freelancers in 9 countries", date="2026-12-01")
            elif r["question"] in ("size", "volume"):
                r.update(score="yes", source="" if r["question"] == "size" else AD, quote="Choose and run the tools", date="2026-12-01")
        rows.append({**rows[0], "id": self.id["Peakline"], "company": "Peakline", "score": "yes"})
        self.run_script("open", AD)
        rows[0]["score"], rows[0]["quote"], rows[0]["source"], rows[0]["date"] = "yes", "We already pay for robots", AD, "2026-12-01"
        self.save_scores(rows)
        out = self.run_script("rank")
        self.assertIn("the quote isn't on the page it names", out)
        for part in ("6 of 6", "1 of 6", "a yes needs a link and the exact words", "Peakline isn't a real lead in your check (DROP)", "Start with the 1 that scored 4 or more"):
            self.assertIn(part, out)
        self.assertEqual([r["Company"] for r in self.read("write-now.csv")], ["Quillbank", "Fernhill Outdoor"])

    def save_scores(self, rows):
        with open(os.path.join(self.dir, "clean-my-leads", "scores.csv"), "w", newline="") as f:
            w = csv.DictWriter(f, rows[0].keys())
            w.writeheader()
            w.writerows(rows)

    def test_own_score(self):
        q = [{"id": "size", "ask": "How big?", "weight": 60, "1": "small", "5": "big"}, {"id": "pain", "ask": "Does it hurt?", "weight": 30, "1": "no", "5": "yes"}]
        self.put("rubric.json", {"lists": [{"name": "Shops", "questions": q}]})
        self.assertIn("add up to 90", self.run_script("rank", ok=False))
        q[1]["weight"] = 40
        self.put("rubric.json", {"lists": [{"name": "Shops", "questions": q}]})
        f, b = self.id["Fernhill Outdoor"], self.id["Quillbank"]
        self.write("clean-my-leads/scores.csv", f"id,company,list,question,score,why,quote,source,date\n{f},F,Shops,size,3,mid,,,\n{f},F,Shops,pain,2,,,,\n{b},Q,Shops,size,?,,,,\n{b},Q,Shops,pain,5,hurts,it hurts a lot,https://q.example/,\n")
        out = self.run_script("rank")
        rows = self.read("call-list.csv")
        self.assertEqual([(r["company"], r["score"], r["known_percent"]) for r in rows], [("Fernhill Outdoor", "52", "100"), ("Quillbank", "52", "40")])
        self.assertIn("40% of the questions answered", out)

    def test_job_ads(self):
        out = self.run_script("ads")
        self.assertLess(out.index("Support Automation Manager"), out.index("Warehouse Lead"))
        self.assertNotIn("Peakline", out)
        self.run_script("open", NEWS)
        f, b = self.id["Fernhill Outdoor"], self.id["Quillbank"]
        base = {"id": f, "title": "Support Automation Manager", "source": AD, "label": "HIGH", "sentence": "Choose and run the tools that answer repeat questions about sizes and returns."}
        self.put("ads/1.json", [{**base, "second": {"reason": "Slow answers", "quote": WAITED, "source": NEWS, "date": "2026-12-10"}, "tools": [{"name": "Zendesk", "says": "KEEP", "sentence": "We use Zendesk"}]},
                                {**base, "id": b, "title": "Made up", "source": "https://jobs.lever.co/quillbank/quillbank-0"},
                                {"id": b, "title": "Associate", "source": "https://jobs.lever.co/quillbank/quillbank-0", "label": "HIGH", "sentence": "You work the weekend queue.", "open_with": "Saw you're hiring"}])
        out = self.run_script("ads", "--report")
        self.put("ads/2.json", [{"id": f, "rest": "NONE"}])
        self.assertNotIn("Fernhill", self.run_script("ads"))
        self.assertRegex(out, r"WRITE NOW\n  - Fernhill Outdoor(.|\n)*WAIT FOR A SECOND REASON\n  - Quillbank, Associate(.|\n)*SKIP\n  Quillbank \(Made up\)")
        for part in ("Zendesk UNKNOWN", "the sentence isn't in the ad", "don't open with"):
            self.assertIn(part, out)

    def test_one_day_is_not_a_claim(self):
        self.assertEqual(nx.numbers("One day you will reply")[0][2], False)
        self.assertEqual(nx.numbers("It takes one week")[0][2], True)

    def test_emails(self):
        self.run_script("open", NEWS)
        fact = {"quote": WAITED, "source": NEWS, "date": "2026-12-10"}
        mail = [{"subject": GOOD[0], "body": GOOD[1]}]
        self.put("emails/1.json", {"product": "Botly", "drafts": [
            {"id": self.id["Fernhill Outdoor"], "reason": "Slow answers", "facts": [fact], "emails": mail},
            {"id": self.id["Quillbank"], "reason": "Slow answers", "facts": [{"quote": "We love robots here", "source": "https://jobs.lever.co/quillbank/quillbank-0"}], "emails": mail},
            {"id": self.id["Peakline"], "reason": "Slow answers", "facts": [fact], "emails": mail}]})
        out = self.run_script("emails")
        for part in ("1 ready for you to read, 2 stopped. Nothing was sent.", "the check says DROP", "the quote isn't on the page it names"):
            self.assertIn(part, out)
        self.assertNotIn("Leo", out)
        rows = self.read("first-emails.csv")
        self.assertEqual([(r["company"], r["first_name"], r["email"]) for r in rows], [("Fernhill Outdoor", "Leo", "leo@fernhill.example")])
        self.assertTrue(rows[0]["day_0"].startswith("Hi Leo,\n\nYour news page"))

    def test_50_per_reason(self):
        self.put("emails/1.json", {"product": "B", "drafts": [{"company": f"C{n}", "reason": "r", "facts": [{"quote": "we ran out", "source": "https://c.example/", "date": "2026-12-20"}],
                                                              "emails": [{"subject": "your slow page", "body": "Your page is slow."}]} for n in range(51)]})
        self.assertIn("2 batches", self.run_script("emails"))
        self.assertEqual(self.read("first-emails.csv")[-1]["reason"], "r, batch 2")

    def test_opening_line_needs_its_numbers(self):
        v = {"id": self.id["Fernhill Outdoor"], "hires_for": "itself", "quote": "You answer our customers by chat and email.", "source": "https://boards.greenhouse.io/fernhill/jobs/4100"}
        self.verdict({**v, "open_with": "They get 900 questions a week."})
        self.assertNotIn("open_with says", self.run_script("report"))
        self.verdict({**v, "open_with": "They get 9,000 questions a week."})
        out = self.run_script("report")
        self.assertIn('open_with says "9,000"', out)
        self.assertNotIn("They get 9,000 questions a week.", out)

    def test_contacts_with_a_website_found_later(self):
        self.prepare("First Name,Company,Position,URL\nIvy,Tidewell Hotels,Manager,https://www.linkedin.com/in/ivy\nBo,Tidewell,Clerk,https://www.linkedin.com/in/bo\n", "--fresh", "--jobs", "customer service")
        ids = {c["name"]: c["id"] for c in self.read("companies.json")["companies"]}
        out = self.run_script("website", f"{ids['Tidewell Hotels']}=https://www.tidewell.example", f"{ids['Tidewell']}=tidewell.example")
        self.assertIn('"same_as"', out)
        self.run_script("website", "99=a.example", ok=False)
        self.run_script("boards")
        self.verdict({"id": ids["Tidewell Hotels"], "hires_for": "itself", "quote": "Answer our guests at night", "source": "https://tidewell.example/careers"}, {"id": ids["Tidewell"], "same_as": ids["Tidewell Hotels"]})
        self.assertIn("Hiring for it too, newest ad: 13 Dec 2026", self.run_script("report"))

    def test_one_pasted_email(self):
        f = self.write("mail.txt", "Subject: quick idea\nHi Ana,\nI hope this finds you well.")
        self.assertIn('"finds you well": sounds like AI', self.run_script("emails", "--check", f))
        self.assertIn("Where do these come from? 200", self.run_script("emails", "--check", self.write("m2.txt", "Your page is slow. 200 clinics use us.")))

    def test_new_list_clears_what_goes_by_number(self):
        self.put("emails/1.json", [])
        self.run_script("rank", "--budget")
        self.prepare("company\nBeta\n", ok=False)
        self.prepare("company\nBeta\n", "--fresh")
        self.assertFalse(os.path.exists(os.path.join(self.dir, "clean-my-leads", "scores.csv")) or os.listdir(os.path.join(self.dir, "clean-my-leads", "emails")))


for name in [n for n in dir(Base) if n.startswith("test_")]:
    setattr(After, name, None)  # those already run in test_clean_my_leads.py
del Base

if __name__ == "__main__":
    unittest.main()
