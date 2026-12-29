# Score the real leads

Only companies that passed the check get a score. A perfect score for a recruiter is still a wasted email.

Two ways. If the person has customers already, use their own list of what makes a good one. If not, use the 6 budget questions.

## The 6 budget questions

One point each, only with a link. No proof, no point.

1. Are they in finance, healthcare or retail?
2. Do they have 50 to 249 people?
3. Do they already pay for AI?
4. Does someone there do the task 100 times a month or more?
5. Do they pay an outside company for it today?
6. Do you know which role runs it?

They're made for selling AI that does a job. The person named their own markets, or sells something else? Run the command below once, then change those questions in `clean-my-leads/rubric.json`. Keep the `id`, change the `ask`, and say which you changed.

```
python3 SKILL_DIR/scripts/clean_my_leads.py rank --budget
```

That writes `clean-my-leads/scores.csv` with the first 10 companies. Fill in `score` (yes, no or ?), `why`, `quote`, `source` and `date`. The quote is word for word, and the script looks it up on every page it has read. The proof has to be from the last 6 months. No date on the page? Use the day you opened it.

- Question 4: a number on a page, or someone hired full time to do only this. 100 a month is 5 a working day. Write the task in `why`.
- Question 6: write the role in `why`, never the name.
- Questions 2, 3 and 5 are rarely on their own site. Try one web search each, then leave the `?`. A list where the best has 3 of 6 is normal, and says how little anyone can know from outside.

## Their own score

Ask for their 5 best and 5 worst customers and what set them apart. No answer? Work it out from the customer stories on their site, and say so. Write `clean-my-leads/rubric.json`:

```json
{"lists": [{"name": "Shops", "questions": [
  {"id": "size", "ask": "How many orders a month?", "weight": 30, "1": "Under 500", "5": "Over 10,000"},
  {"id": "pain", "ask": "Do they say it hurts?", "weight": 25, "1": "Nothing found", "5": "An ad or a review names the problem"}
]}]}
```

- 5 questions, weights that add up to 100. More questions only hide the ones that matter.
- Only things you can look up. "Good culture" can't be looked up.
- Two kinds of buyer? Two lists. A law firm and a factory don't compare. Rows in `scores.csv` start on the first list, so change the `list` and the questions for the others.

Then `rank`, and give 1 to 5. A 4 or 5 needs a link and the exact words in `quote`, or it isn't counted.

## Either way

1. `?` means you don't know. It counts as the lowest score, so a guess never moves a company up.
2. Fill in 10, run `rank`, and look at the top and the bottom. Does the wrong one win? Change a weight, not a score.
3. `rank --add` for the next 10, until all have one. `--wait` adds the WAIT companies.
4. Show what it prints. For the first 10, add one line each: which task to sell, and which role to write to. A tie means a tie. Say so.
