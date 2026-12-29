# Write the first emails

Drafts for the person to read and send. You never send, not even a test.

Write only to companies the check marked WRITE, one person each. Start with 5 and show them before you write 50.

## What makes one good

- **One reason, this month, that anyone can see.** Group the list by it: "told customers their answers are slow", "opens a seventh hotel in March". No reason? Don't write, take the next company on the list and say you skipped one. 50 per reason at most.
- **Say where you saw it.** "Your careers page says", not "I noticed". Something from a paid database or a private page? Leave it out, it feels like spying.
- **Never "I saw you're hiring".** Everyone sends that. Open with the task inside the ad.
- **Say what it costs them, then what you do, in 10 words.** Then one small thing they can look at. The cost is your guess, so write it like one: "that usually means", never a number.
- **Don't make them sound bigger than they are.** No customers yet? "We built a tool that answers sizes and returns", not "we answer them for shops".
- **Could you film it?** "Customers waited three days" yes. "Drive efficiency" no. Write what you could film.
- A fact marked CHECK AGAIN: open the page once more first. A WEAK guess from the research never goes in.

## The three emails

**Day 0, 50 words at most.** Subject: `your [thing you saw]`, 2 to 5 words, lowercase, no names.

> Hi {first_name},
>
> Your [page] says [fact]. That usually means [problem]. We [what they do]. Want to see [small thing]?

**Day 3, same thread, 75 words at most.** Subject: `Re: ` and the first subject.

> Hi {first_name},
>
> I made [small thing] anyway. Top 3: [one], [two], [three]. [Which one costs them most, and why]. Want the rest?

Only if the person has really made it. Not made yet, or you don't know? Use this one, and don't list a top 3 nobody has seen:

> Hi {first_name},
>
> I can make [small thing] for you this week, with your own [questions, pages, orders]. It takes you [nothing, one link]. Want it?

**Day 10, the last one, 40 words at most.** Subject: `right person?`

> Hi {first_name},
>
> I may be writing to the wrong person. Who looks after [the job]? If it's you and the timing is bad, reply with a month. If it's a no, reply "no" and I'll stop.

Then stop.

## Check them

Write them to `clean-my-leads/emails/1.json`:

```json
{
  "product": "Botly",
  "ours": ["We built a tool that answers sizes and returns questions", "The demo answers 10 real questions"],
  "drafts": [
    {"id": 5, "reason": "Told customers their answers are slow", "role": "head of operations",
     "facts": [{"quote": "In November you waited three days for an answer.", "source": "https://fernhill.example/news", "date": "2026-12-10"}],
     "emails": [{"subject": "your three day wait", "body": "Hi {first_name},\n\nYour news page says..."}, {"subject": "Re: your three day wait", "body": "..."}, {"subject": "right person?", "body": "..."}]}
  ]
}
```

- `{first_name}` stays as it is. The script fills it in from the list, on their computer, so you never open that column.
- `ours`: what the person told you about their product. A number in an email has to be in a quote or in here.
- `facts`: the same rules as research. A quote from the check needs no date.
- `role`: who should get it, like `head of operations`. Don't know? Leave it out. The address in the list may be someone else's, so tell the person to check.
- One company and no list? Use `"company"` and `"website"` in place of `id`.

```
python3 SKILL_DIR/scripts/clean_my_leads.py emails
```

Plain code, no AI, reads every word. It stops an email for: 32 phrases that sound like AI or an ad, words every AI writes, a gap like `[name]`, too many words, a link in the first email, two questions, a first word like "I" or "We", a fake "Re:", a long dash, an exclamation mark, the product's name in the first email, a number with no source ("three days" counts too), and a fact it can't find. It never fixes one. Write a new line yourself, don't swap one word for another.

Show the first 5 as printed. Say that `first-emails.html` has them all and `first-emails.csv` loads into their email tool. Then say what they have to do before sending: read each one, add their address and a way to say no (many countries require both), and check the rules where the company is.

## One email they paste in

"Does this sound like AI?" Save it to a text file, with `Subject:` on the first line, and run `emails --check mail.txt` (`--number 2` or `3` for a follow-up). Show what it found, then offer a rewrite that says one thing you could film. No proof in it? The email names a company, so open its site (`open`, as in [research.md](research.md)) and look for one fact first. Nothing there? Ask the person. Then run your rewrite through the full `emails` command with that fact, because `--check` can only ask where a number comes from.
