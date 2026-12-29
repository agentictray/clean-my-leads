# clean-my-leads

**Finds the companies in your list that will never buy, then writes the first email to the real ones.**

![Four companies checked: Tidewell Hotels is a buyer, Peakline is a recruiter, Fernhill Outdoor is a buyer, HelperHive is an agency](assets/clean-my-leads.jpg)

## Install

Paste this to your AI agent:

```
Install the skill from https://github.com/agentictray/clean-my-leads and run it on leads.csv
```

Or in your terminal:

```bash
npx skills add agentictray/clean-my-leads
```

Free. Works in Claude Code, Codex and Cursor.

## What you get

- Every company marked WRITE, WAIT, UNSURE or DROP, with the sentence that gave it away.
- A score, so you know who to write to first.
- Up to 5 fresh facts about a company, each with its date and link.
- 3 emails for each company: day 0, day 3 and day 10. You press send.

## Ask it

- `Run clean-my-leads on leads.csv. We sell payroll software`
- `Score the real ones and tell me who to write to first`
- `Write the first emails for the top 5`
- `Does this email sound like AI?`

## Good to know

- We had Claude check 100 "hot leads". 58 were never going to buy: recruiters, call centers and agencies hiring for someone else.
- It doesn't find new leads. You bring the list, like an export from LinkedIn or your CRM.
- It never sends an email or contacts anyone.
- It can be wrong. Look at the UNSURE ones before you throw them away.

[See a full run](examples/demo-list). [How to spot a fake lead yourself](skills/clean-my-leads/references/spot-a-fake.md). [Where the numbers come from](skills/clean-my-leads/references/evidence.md).

MIT license. Made by [Traiano](https://github.com/agentictray).
