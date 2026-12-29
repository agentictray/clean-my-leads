"""Run with: python3 -m unittest discover -s tests"""
import csv
import datetime
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPT = os.path.join(ROOT, "skills", "clean-my-leads", "scripts", "clean_my_leads.py")
DEMO = os.path.join(ROOT, "examples", "demo-list")
spec = importlib.util.spec_from_file_location("clean_my_leads", SCRIPT)
lc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lc)
TODAY = datetime.date(2026, 12, 28)


class Dates(unittest.TestCase):
    def test_formats(self):
        for text in ("2026-12-03", "2026-12-03T09:00:00Z", "3 Dec 2026", "Dec 3, 2026", "3 December 2026", "03/12/2026", "1796256000", "1796256000000"):
            self.assertEqual(lc.parse_date(text, TODAY), datetime.date(2026, 12, 3), text)

    def test_relative(self):
        self.assertEqual(lc.parse_date("3 days ago", TODAY), datetime.date(2026, 12, 25))
        self.assertEqual(lc.parse_date("today", TODAY), TODAY)
        self.assertGreater((TODAY - lc.parse_date("30+ days ago", TODAY)).days, lc.FRESH_DAYS)

    def test_unclear_order_is_never_guessed(self):
        self.assertIsNone(lc.day_first(["03/04/2026", "05/06/2026"]))
        self.assertIsNone(lc.parse_date("03/04/2026", TODAY, None))
        self.assertTrue(lc.day_first(["03/04/2026", "28/12/2026"]))
        self.assertFalse(lc.day_first(["03/04/2026", "12/28/2026"]))

    def test_nonsense(self):
        for text in ("", "soon", "45/45/2026", "2026-13-40", None):
            self.assertIsNone(lc.parse_date(text, TODAY), text)


class Names(unittest.TestCase):
    def test_domain(self):
        for value, want in {"https://www.acme.com/about": "acme.com", "shop.acme.co.uk": "acme.co.uk", "ACME.com": "acme.com",
                            "n/a": "", "not a site": "", "10.0.0.1": "", "": ""}.items():
            self.assertEqual(lc.domain_of(value), want, value)

    def test_legal_ending(self):
        self.assertEqual(lc.name_key("Fernhill Outdoor Ltd."), lc.name_key("Fernhill Outdoor"))

    def test_test_ads(self):
        for title in ("HRIS TEST Opening 2 (Copy)", "Standard, Remote, FTE (Copy)", "Test job", "Do not apply", "test 2"):
            self.assertEqual(lc.ad_kind(title), "test", title)
        for title in ("Test Engineer", "Demo Specialist", "Copywriter", "Customer Support Specialist", "Manager, Test Automation"):
            self.assertEqual(lc.ad_kind(title), "ok", title)
        self.assertEqual(lc.ad_kind("Join our talent pool"), "pool")


class Pages(unittest.TestCase):
    def test_board_links(self):
        for text, want in {
            '<a href="https://boards.greenhouse.io/acme">': ("greenhouse", "acme"),
            '<script src="https://boards.greenhouse.io/embed/job_board/js?for=acme">': ("greenhouse", "acme"),
            "https://job-boards.eu.greenhouse.io/acme/jobs/1": ("greenhouse", "acme"),
            "https://jobs.eu.lever.co/acme/123": ("lever", "acme"),
            "https://jobs.ashbyhq.com/Acme": ("ashby", "Acme"),
        }.items():
            self.assertEqual(lc.find_board(text)[:2], want, text)
        self.assertIsNone(lc.find_board("https://acme.com/careers"))

    def test_greenhouse_uses_first_published(self):
        feed = json.dumps({"jobs": [{"title": "Support", "first_published": "2026-10-30T09:00:00-05:00", "updated_at": "2026-12-22T09:00:00-05:00"}]})
        self.assertEqual(lc.read_feed("greenhouse", feed, TODAY)[0]["date"], "2026-10-30")

    def test_private_addresses_are_refused(self):
        for url in ("http://localhost/", "http://127.0.0.1/", "http://169.254.169.254/latest", "file:///etc/passwd"):
            with self.assertRaises(lc.Refused):
                lc.raw_get(url)


class Run(unittest.TestCase):
    """The whole thing, on a list, in a temporary folder."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)

    def run_script(self, *args, ok=True):
        r = subprocess.run([sys.executable, SCRIPT, *args], cwd=self.dir, capture_output=True, text=True, encoding="utf-8",
                           env={**os.environ, "CLEAN_MY_LEADS_SNAPSHOT": getattr(self, "web", os.path.join(DEMO, "pages")), "PYTHONIOENCODING": "utf-8"})
        self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def write(self, name, text):
        full = os.path.join(self.dir, name)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(text)
        return full

    def verdict(self, *items):
        self.write("clean-my-leads/verdicts/1.json", json.dumps(items))

    def read(self, name):
        with open(os.path.join(self.dir, "clean-my-leads", name), encoding="utf-8-sig") as f:
            return json.load(f) if name.endswith("json") else list(csv.DictReader(f))

    def prepare(self, text, *args, ok=True):
        return self.run_script("prepare", self.write("in.csv", text), "--today", "2026-12-28", *args, ok=ok)

    def test_demo_list(self):
        self.run_script("prepare", os.path.join(DEMO, "leads.csv"), "--today", "2026-12-28", "--jobs", "customer support,customer service", "--problem", "support automation")
        self.run_script("boards")
        sites = {s["id"]: s for s in self.read("sites.json")}
        ids = {c["name"]: c["id"] for c in self.read("companies.json")["companies"]}
        site = lambda n: sites[ids[n]]
        flags = lambda n: {f["code"] for f in site(n)["flags"]}
        self.assertEqual(len(ids), 21)
        self.assertIn("other_board", flags("Juno"))
        self.assertIn("moved", flags("Plumline"))
        self.assertIn("site_down", flags("Ledgerly"))
        self.assertIn("one_ad_everywhere", flags("Peakline"))
        self.assertNotIn("one_ad_everywhere", flags("Kestrel Games"))
        self.assertEqual(site("Brightcart")["newest_match"], "2026-10-30")
        self.assertEqual(site("Odalys Travel")["counts"]["match"], 0)
        self.assertEqual(site("Corvid Systems")["counts"]["test"], 3)
        self.assertEqual(site("Tidewell Hotels")["newest_match"], "2026-12-13")
        self.assertTrue(site("Fernhill Outdoor")["hot"])
        everything = json.dumps(self.read("companies.json")) + json.dumps(list(sites.values()))
        for private in ("Reyes", "ana.", "@"):
            self.assertNotIn(private, everything)

    def test_rules(self):
        self.prepare("company,website,job title,date\nFresh,fresh.example,Support,2026-12-20\nOlder,older.example,Support,2026-11-01\n"
                     "Dead,dead.example,Support,2024-01-01\nNodate,nodate.example,Support,\nAgency,agency.example,Support,2026-12-27\n"
                     "Rival,rival.example,Support,2026-12-27\nNoquote,noquote.example,Support,2026-12-27\nUnread,unread.example,Support,2026-12-27\n"
                     "Future,future.example,Support,2027-06-01\n")
        ids = {c["name"]: c["id"] for c in self.read("companies.json")["companies"]}
        own = lambda n, **k: {"id": ids[n], "hires_for": "itself", "quote": "our customers", "source": "https://a.example/", **k}
        self.verdict(own("Fresh"), own("Older"), own("Dead"), own("Nodate"), own("Agency", hires_for="others"), own("Rival", rival=True), own("Noquote", quote=""), own("Future"))
        out = self.run_script("report")
        got = {r["company"]: r["check_verdict"] for r in self.read("leads-checked.csv")}
        self.assertEqual(got, {"Fresh": "WRITE", "Older": "WAIT", "Dead": "DROP", "Nodate": "UNSURE", "Agency": "DROP", "Rival": "DROP",
                               "Noquote": "UNSURE", "Unread": "UNSURE", "Future": "UNSURE"})
        self.assertIn("Write to 1", out)
        self.assertEqual([r["company"] for r in self.read("write-now.csv")], ["Fresh"])

    def test_made_up_quote_is_refused(self):
        self.prepare("company,website,job title,date\nQuillbank,quillbank.example,Customer Support Associate,2026-12-15\n")
        self.run_script("boards")
        url = "https://jobs.lever.co/quillbank/quillbank-0"
        self.verdict({"id": 1, "hires_for": "itself", "quote": "We love our users and need AI now", "source": url})
        self.assertIn("REFUSED", self.run_script("report"))
        self.assertEqual(self.read("leads-checked.csv")[0]["check_verdict"], "UNSURE")
        self.verdict({"id": 1, "hires_for": "itself", "quote": "Help our customers when a payment gets stuck", "source": url})
        self.assertNotIn("REFUSED", self.run_script("report"))
        self.assertEqual(self.read("leads-checked.csv")[0]["check_verdict"], "WRITE")

    def test_quote_nobody_can_check_is_marked(self):
        self.prepare("company,website,job title,date\nVantle,vantle.example,Customer Support Agent,2026-12-20\n")
        self.run_script("boards")
        self.verdict({"id": 1, "hires_for": "itself", "quote": "Our customers love us", "source": "https://vantle.example/somewhere-else"})
        self.assertIn("couldn't double-check them: Vantle", self.run_script("report"))
        self.assertIn("not double-checked", self.read("leads-checked.csv")[0]["check_proof"])

    def test_only_test_ads_needs_no_verdict(self):
        self.prepare("company,website,job title,date\nCorvid,corvid.example,Support TEST (Copy),2026-12-11\n")
        self.run_script("boards")
        self.assertIn("Only settled ones left. Run report.", self.run_script("next"))
        self.run_script("report")
        self.assertEqual(self.read("leads-checked.csv")[0]["check_verdict"], "WAIT")

    def test_board_page_when_the_feed_is_closed(self):
        web = {"acme.example/index.html": '<a href="https://jobs.ashbyhq.com/acme">Jobs</a><a href="https://beta.example">x</a>', "beta.example/index.html": '<a href="https://boards.greenhouse.io/beta">Jobs</a>',
               "jobs.ashbyhq.com/acme.html": 'window.__appData = {"jobBoard":{"jobPostings":[{"id":"a1","title":"Support Lead","locationName":"Rome"},{"id":"a2","title":"Chef"}]}};',
               "jobs.ashbyhq.com/acme/a1.html": '<script type="application/ld+json">{"@type":"JobPosting","title":"Support Lead","datePosted":"2026-12-20","description":"<p>You answer our customers.</p>"}</script>',
               "job-boards.greenhouse.io/beta.html": 'x = {"jobPosts":{"total_pages":1,"data":[{"title":"Support Rep","published_at":"2026-12-21T10:00:00-05:00","updated_at":"2026-12-27","location":"Rome","absolute_url":"https://job-boards.greenhouse.io/beta/jobs/1"}]}}',
               "job-boards.greenhouse.io/beta/jobs/1.html": "<p>You answer our members.</p>"}
        for name, text in web.items():
            self.write("web/" + name, text)
        self.web = os.path.join(self.dir, "web")
        self.prepare("company,website\nAcme,acme.example\nBeta,beta.example\n", "--jobs", "support")
        self.run_script("boards")
        got = {s["id"]: (s["counts"]["match"], s["newest_match"], s["itself"][0]["quote"]) for s in self.read("sites.json")}
        self.assertEqual(got, {1: (1, "2026-12-20", "You answer our customers."), 2: (1, "2026-12-21", "You answer our members.")})
        self.assertIn("You answer our customers.", self.run_script("open", "https://jobs.ashbyhq.com/acme/a1"))

    def test_new_name(self):
        self.prepare("company,website\nPlumline,plumline.example\n")
        self.verdict({"id": 1, "hires_for": "itself", "quote": "our own customers", "source": "https://bigplumb.example/", "new_name": "Bigplumb"})
        self.assertIn("1. Bigplumb", self.run_script("report"))

    def test_missing_quote_is_said_out_loud(self):
        self.prepare("company,website\nAcme,acme.example\n")
        self.verdict({"id": 1, "hires_for": "itself"})
        self.assertIn("REFUSED: [1] Acme: it needs a quote", self.run_script("report"))

    def test_same_company_and_namesakes(self):
        self.prepare("company,website\nAcme,acme.example\nAcme Inc,https://www.acme.example/x\nAcme,\nJuno,juno-a.example\nJuno,juno-b.example\nJuno,\n")
        cs = self.read("companies.json")["companies"]
        self.assertEqual(sorted(len(c["rows"]) for c in cs if c["name"] == "Acme"), [3])
        self.assertEqual(len([c for c in cs if c["name"] == "Juno"]), 3)

    def test_same_as_and_contacts(self):
        self.prepare("company,website,email\nNorthgate Life,ng.example,a@ng.example\nNorthgate Life Dallas,ngd.example,b@ngd.example\nNorthgate Life,ng.example,c@ng.example\n")
        ids = {c["domain"]: c["id"] for c in self.read("companies.json")["companies"]}
        self.verdict({"id": ids["ng.example"], "hires_for": "itself", "quote": "x", "source": "https://ng.example/"}, {"id": ids["ngd.example"], "same_as": ids["ng.example"]})
        self.run_script("report")
        rows = self.read("leads-checked.csv")
        self.assertEqual({r["check_verdict"] for r in rows}, {"WRITE"})
        self.assertEqual([r["check_contact"] for r in rows], ["1 of 3", "2 of 3", "3 of 3"])
        self.assertEqual(len(self.read("write-now.csv")), 1)

    def test_lists_people_really_have(self):
        self.prepare("Employer;Site;Posted\nAcme;acme.example;3/4/2026\n", ok=True)
        self.assertEqual(self.read("companies.json")["companies"][0]["newest"], None)
        self.prepare("Who,Where\nAcme,acme.example\n", ok=False)
        self.prepare("Who,Where\nAcme,acme.example\n", "--columns", "company=Who,website=Where")
        self.prepare("company\n", ok=False)
        self.prepare("Company,Title,First name\nAcme,Head of Sales,Ana\n")
        self.assertEqual(self.read("companies.json")["signal"], "none")
        self.prepare("Company,Website,Openings\nAcme,https://boards.greenhouse.io/acme,4\n,,2\n")
        meta = self.read("companies.json")
        self.assertEqual((meta["companies"][0]["domain"], meta["companies"][0]["ads"], meta["no_company"]), ("", 4, [1]))

    def test_lists_of_people(self):
        # LinkedIn's connections file: notes on top, a profile link, and the person's own job.
        self.prepare('Notes:\n"When exporting your data, some emails may be missing, or empty."\n\nFirst Name,Last Name,URL,Email Address,Company,Position,Connected On\n'
                     "Ana,Reyes,https://www.linkedin.com/in/ana-reyes,,Acme,Head of Support,04 Dec 2026\nBo,Lind,https://www.linkedin.com/in/bo-lind,,Beta,Customer Support Lead,01 Dec 2026\n")
        meta = self.read("companies.json")
        self.assertEqual((meta["signal"], [c["name"] for c in meta["companies"]]), ("none", ["Acme", "Beta"]))
        self.assertEqual([(c["ads"], c["titles"], c["newest"], c["boards"], c["domain"]) for c in meta["companies"]], [(0, [], None, [], "")] * 2)
        for private in ("Reyes", "ana-", "Head of Support"):
            self.assertNotIn(private, json.dumps(meta))
        self.verdict({"id": 1, "hires_for": "unsure"})
        self.run_script("report")
        self.assertEqual(self.read("leads-checked.csv")[0]["Position"], "Head of Support")
        # HubSpot style: "Job Title" is the person's too.
        out = self.prepare("First Name,Last Name,Email,Job Title,Company Name\nAna,Reyes,a@acme.example,CEO,Acme\n", "--fresh")
        self.assertIn('"Job Title" is each person\'s own job', out)
        # Contacts next to a job ad: the title is the ad.
        self.prepare("First name,Email,Company,Job title,Job URL,Date posted\nAna,a@acme.example,Acme,Support Lead,https://jobs.lever.co/acme,2026-12-20\n", "--fresh")
        self.assertEqual(self.read("companies.json")["companies"][0]["titles"], ["Support Lead"])
        self.prepare("Name,Company,Role\nAna,Acme,Support Lead\n", "--fresh", "--columns", "title=Role")
        self.assertEqual(self.read("companies.json")["signal"], "jobs")
        self.assertIn("people and no companies", self.prepare("First Name,Last Name,URL,Connected On\nAna,Reyes,https://www.linkedin.com/in/ana,04 Dec 2026\n", "--fresh", ok=False))

    def test_old_check_is_not_overwritten(self):
        self.prepare("company\nAcme\n")
        self.verdict({"id": 1, "hires_for": "unsure"})
        self.prepare("company\nBeta\n", ok=False)
        self.prepare("company\nBeta\n", "--fresh")
        self.assertFalse(os.listdir(os.path.join(self.dir, "clean-my-leads", "verdicts")))

    def test_formulas_and_html_are_harmless(self):
        self.prepare('company,website\n"<script>x</script>",bad.example\n')
        self.verdict({"id": 1, "hires_for": "itself", "quote": "=HYPERLINK(1)", "source": "https://bad.example/", "open_with": "+1"})
        self.run_script("report")
        row = self.read("leads-checked.csv")[0]
        self.assertEqual((row["check_quote"], row["check_open_with"]), ("'=HYPERLINK(1)", "'+1"))
        with open(os.path.join(self.dir, "clean-my-leads", "report.html"), encoding="utf-8") as f:
            self.assertNotIn("<script>x", f.read())

    def test_score(self):
        self.prepare("company,website\nA,a.example\nB,b.example\nC,c.example\n")
        q = {"quote": "x", "source": "https://z.example/"}
        self.verdict({"id": 1, "hires_for": "itself", **q}, {"id": 2, "hires_for": "others", **q}, {"id": 3, "hires_for": "unsure"})
        self.run_script("sample")
        labels = self.write("labels.csv", "id,company,website,your_answer\n1,A,,not\n2,B,,buyer\n3,C,,buyer\n")
        out = self.run_script("score", labels)
        for line in ("Right when it said buyer: 0 of 1", "Real buyers it threw away: 1 of 2", "Left as UNSURE: 1, and 1 of those are buyers"):
            self.assertIn(line, out)


if __name__ == "__main__":
    unittest.main()
