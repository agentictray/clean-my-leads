# Research one company

What comes back: up to 5 things they said or did, each with the exact words, a link and a day. Then what you couldn't find. An honest hole beats a nice guess, because the person will say this to someone who knows the truth.

## 1. Open their pages

```
python3 SKILL_DIR/scripts/clean_my_leads.py open acme.com acme.com/careers acme.com/pricing
python3 SKILL_DIR/scripts/clean_my_leads.py open acme.com/news --find "slow,wait,support"
```

`open` prints the page, the dates it carries and links worth opening. It also keeps a copy, so your quotes can be checked. It didn't open? Use your web tool. Those quotes get marked "not double-checked". Don't guess addresses: follow the links it prints, and use a web search for reviews and interviews.

Look here, in this order:

1. **Careers page and job ads.** What they're hiring for is what hurts. Look at every team, not just yours.
2. **News, press and updates.** What changed in the last 60 days.
3. **Pricing, help and status pages.** What they promise customers today.
4. **Customer reviews.** What goes wrong, in a customer's words.
5. **What the boss wrote or said in public.** A blog post, an interview, a shareholder letter.

Skip awards, praise, "we're excited to" and news about their industry. Skip paid databases, private pages and anything behind a login: you can't say where you found it.

Stop at 3 good facts from 2 kinds of page. 5 is the most. Nothing after 40 pages? Stop and say so.

## 2. Write down what you found

`clean-my-leads/research/acme.json`, best fact first:

```json
{
  "company": "Fernhill Outdoor", "website": "fernhill.example", "pages_opened": 6,
  "facts": [
    {"fact": "They told customers why answers got slow", "quote": "In November you waited three days for an answer.",
     "source": "https://fernhill.example/news", "date": "2026-12-10", "kind": "news", "own_words": true,
     "problem": "The January sale brings the same wait back"}
  ],
  "not_found": [{"looked_for": "The support tool they use today", "where": "careers page, 3 job ads, help page", "result": "no name anywhere"}],
  "questions": ["What do you answer customers with today?", "How many of the 900 a week are about sizes?"],
  "guess": {"text": "About 450 questions a week are about sizes", "math": ["900 a week, and half of the ones on their help page are about sizes"]},
  "opinion": "Write this week, before the sale. Talk about the wait, not about AI."
}
```

| Field | Rule |
|---|---|
| `quote` | Word for word, from the page in `source` |
| `date` | The day on the page. No day, no fact. The exception is a page of their own with no date, like prices, help or about: write `"live"`, and it's shown as "no date". Best for things they'd change if they stopped being true |
| `kind` | `job ad`, `news`, `review`, `pricing`, `help`, `own post`. Anything else counts as `their site`. Two different kinds is what makes it solid |
| `own_words` | `true` when someone who runs the company said it. Give the role, never the name |
| `problem` | What it probably costs them. Your reading, and it's shown as one |
| `not_found` | Everything you looked for and didn't get. If this is empty, you didn't look |
| `questions` | Turn the 2 biggest holes into questions for the first call |
| `guess` | One at most, or leave it out. Two separate ways to the same number make it MEDIUM. One way is WEAK, and never goes in an email |

## 3. Check it

```
python3 SKILL_DIR/scripts/clean_my_leads.py research
```

It throws out facts with no day, older than 60 days, or with words that aren't on the page. Over 30 days it says CHECK AGAIN. Fix what it prints, then show the result as printed.

Fewer than 3 facts? It says NOT ENOUGH. That's an answer: tell the person to ask, not to pitch. Never fill up with a slogan from the homepage.

Don't write the email unless they asked for it. First they read this. Is the company in a list you checked? Put the best fact in its `open_with` and run `report` again.
