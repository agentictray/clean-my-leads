# Read their job ads against your problem

A job ad is the one page where a company says what hurts, in detail, with a date. But the right word in an ad isn't the right problem.

You need one sentence from the person: the problem they fix, as a customer would say it.

## 1. Read

```
python3 SKILL_DIR/scripts/clean_my_leads.py ads --find "repeat questions,returns,tickets"
```

It prints the ads it saved for every company that isn't a DROP, the ones with those words first. Read the other teams' ads too: the problem often sits in operations, not in the team you'd expect. One ad by itself? `open` its link.

## 2. Label each ad

| Label | When |
|---|---|
| HIGH | The ad describes the exact problem this person fixes, as work someone has to do |
| WEAK | Right kind of job, but the ad never says the problem ("answer our guests by phone"). Or the word is only in the "about us" part or in another team's ad |
| NONE | Nothing |

Copy the sentence that decided it. No sentence, no label. The same ad in nine languages? Label one. Nothing in the other ads? One line for all of them: `{"id": 5, "rest": "NONE"}`.

`clean-my-leads/ads/1.json`:

```json
[
  {"id": 5, "title": "Support Automation Manager", "source": "https://boards.greenhouse.io/fernhill/jobs/4101", "label": "HIGH",
   "sentence": "Choose and run the tools that answer repeat questions about sizes and returns.",
   "second": {"reason": "Told customers answers take three days", "quote": "In November you waited three days for an answer.",
              "source": "https://fernhill.example/news", "date": "2026-12-10"},
   "tools": [{"name": "Zendesk", "says": "KEEP", "sentence": "You know Zendesk inside out"}],
   "open_with": "Someone has to answer the same questions about sizes all day."}
]
```

- `second`: another reason from the last 60 days, on another page. New money, a new boss, a new shop, a bad review. One reason is a hint, two is a plan. Look for it on their news page and in reviews. Not there? Leave it out, and the company waits.
- `tools`: what the ad says about a tool they name. KEEP (you'll use it), ADD (they're choosing one) or LEAVE (moving off it). Just listed under "nice to have"? Leave `says` empty and it shows as UNKNOWN.
- `open_with`: the task in their ad. Never "I saw you're hiring".

A company outside the list? Use `"company"` and `"website"` in place of `id`, and add the ad's `date`.

## 3. Report

```
python3 SKILL_DIR/scripts/clean_my_leads.py ads --report
```

WRITE NOW means a HIGH ad and a second reason, both under 60 days old. WAIT means only the ad. NOT YET means a WEAK ad: they're still a real lead, but this ad is no reason to write. A fresh reason from their news page is. Show it as printed, and fix every line that starts with `FIX`.
