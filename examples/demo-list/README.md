# Example: a list with every trap in it

24 example leads went in. 7 are worth writing to. Run on 28 December 2026.

- [The list before](leads.csv), and [after](run/leads-checked.csv)
- [The 7 to write to](run/write-now.csv), and [their scores](run/call-list.csv)
- [Their job ads, read](run/ads-read.csv)
- [Everything it prints](output.txt)
- To open in your browser: [the report](run/report.html), [one company](run/research/fernhill.html), [the first emails](run/first-emails.html)

Want to know how often it's right on your list? [Test it on 20 of your leads](../../skills/clean-my-leads/references/test-it.md).

Run it yourself from this folder, no network needed:

```bash
export CLEAN_MY_LEADS_SNAPSHOT=pages
python3 ../../skills/clean-my-leads/scripts/clean_my_leads.py prepare leads.csv --today 2026-12-28 \
  --jobs "customer support,customer service" --problem "support automation"
python3 ../../skills/clean-my-leads/scripts/clean_my_leads.py boards
python3 ../../skills/clean-my-leads/scripts/clean_my_leads.py next
```
