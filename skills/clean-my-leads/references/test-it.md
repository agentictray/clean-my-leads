# Test the checker on your own list

Any tool can look right. Find out how often it's wrong, on your leads.

1. `python3 SKILL_DIR/scripts/clean_my_leads.py sample` picks 20 random companies and writes `clean-my-leads/label-me.csv`.
2. The person opens each site and writes `buyer` or `not` in the last column. They do it **before** they see the report. Once you've read someone's answer, you agree with it. If they've seen the report already, say that the result will flatter it.
3. `python3 SKILL_DIR/scripts/clean_my_leads.py score clean-my-leads/label-me.csv`

It prints three numbers:

| Number | What to do |
|---|---|
| Right when it said buyer | Low? You'd write to the wrong people. Look for one kind of company it keeps missing |
| Real buyers it threw away | The one nobody shows you. Every one is a lost sale. Read each miss |
| Left as UNSURE | Many? Open those pages with a web tool and judge again |

Never label for them. You wrote the verdicts, so you'd mark your own homework.

Every miss is a new rule. Tell the person what it was in one line and use it for the rest of the list.
