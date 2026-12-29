# How to judge a company

One question decides most of them: **if they bought this product, would they use it for themselves?**

## Hires for others

- Recruiters and staffing firms: "our client is looking for", "on behalf of our client"
- Virtual assistants and remote teams for rent: "you'll work full time for one of our clients"
- Outsourced call centres: "contact centre services", "you answer calls for a retail brand"
- Job boards and talent marketplaces: the ads name other employers
- Commission-only sales: "1099", "be your own boss", "unlimited earnings". The "job" is the product they sell

An agency can still be a buyer if this product is made for agencies. Ask who the person sells to, and flip it.

## Looks like it, isn't

- **Software for staffing agencies.** The word "staffing" is all over the site, and they hire their own support team.
- **The same job in many languages or regions.** "Customer Support, Korean" and "Customer Support, Middle East" is one company with users everywhere. In our test, a small model got this wrong until the prompt said so.
- **"Our clients" at a law firm, a bank or an agency.** That's just their word for customers. Ask who the new hire works for.
- **A name with "legal staffing" or "partners" in it.** Read the jobs. If they're hiring their own couriers and clerks, they hire for themselves.
- **"Contractor" alone.** Plenty of companies hire contractors for their own work.

## The same company or not

- Same website: already merged for you.
- `May be the same company`: look for the parent's name in the footer, the about page or the terms. A local agency that sells the group's product under its name goes under it with `same_as`. A franchise with its own team and its own tools stays separate.
- Two websites, one name: different companies until a page says otherwise.

## The website and the ad don't match

- `Your list points to X, their site links to Y`: read both. If X belongs to someone else, set `wrong_company`.
- `NOT linked from their site`: open the board. Does it show their website or product? If it doesn't, it's `unsure`.
- `now sends you to`: sold or renamed. Judge the company that's there now, and say the new name in `open_with`.
- An email at another domain: often the parent company. It matters when the two sites sell different things.

## Dates

- The newest **matching** ad counts, not the newest ad.
- Greenhouse keeps two dates. `updated_at` moves whenever someone edits the ad, so a two-month-old ad can look like today's. The script uses the day it was first published.
- "30+ days ago" is old. You don't know how old, so it can't be fresh.
- No date isn't the same as an old date. Open the ad and look. Put what you find in `newest`.

## Titles that say there's a budget

For `--problem`. The person usually knows better words, so use theirs first.

| They sell | Words to look for |
|---|---|
| Support software | support automation, support operations, head of support, knowledge base |
| Sales tools | first sales hire, sales operations, revenue operations, sales enablement |
| Payroll or HR | payroll, people operations, first HR hire, employer of record |
| Security | compliance, security questionnaire, SOC 2, first security hire |
| Data tools | analytics engineer, data platform, first data hire |
| Accounting | controller, first finance hire, accounts payable |

## Lists without job ads

The script says `Signal: dated` (funding, a launch, a visit) or `Signal: none`. Same checks, one change: skip the ones about ads. Read the site and ask if they'd buy this for themselves, if it's the right company, and if they're a rival. With no date, WRITE means "right kind of company", and the report says so.

For a funding list, drop funds, holding companies and single-property vehicles. They raise money and have nobody to use the product.
