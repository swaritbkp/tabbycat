# Hello60: formulas and worked examples (version 4, frozen)

Dec 28, 2026. This is the one set of rules: config/assumptions.yaml (version 4), the code and this page agree, and tests/test_docs_match.py fails if they drift. Version 3 keeps version 2's planning methods and adds three rules from Pankaj's review: nothing unasked is assumed, monthly spend includes EMIs (counted once), and a gap that saving can't close is handed to the host, not turned into a monthly figure. Version 4 refreshes the return bands from market data (Swarit's yes, Dec 28): equity 8 / 11 / 13%, fixed income 6 / 7 / 8%. Every number comes from hello60/calc.py and is locked by tests/test_worked_examples.py; tests/test_independent.py re-computes every persona with a second implementation (month by month, year by year) that shares no code with calc.py. Amounts in rupees, rounded to the rupee. Sources for each method are in rules/rules.yaml under the rule id shown.

## Assumptions (config/assumptions.yaml, version 4)

| Name | Value | Rule |
|---|---|---|
| Inflation, living costs | 6% a year | R-INFLATION-6 |
| Inflation, health costs | 10% a year; 8% of retirement spending is health | R-MEDICAL-INFLATION, R-RETIRE-SPEND |
| Equity return (low / mid / high) | 8% / 11% / 13% | R-RETURN-BANDS |
| Fixed income return (low / mid / high) | 6% / 7% / 8% | R-RETURN-BANDS |
| Mix before stopping | One tap (10%, 25%, 50%, 75%); skipped: 100 minus age, kept between 30% and 70% | |
| Mix after stopping | 30% equity, 70% fixed income | |
| Sequence risk | First 5 years after stopping earn the low band, whatever the band | R-SEQUENCE-RISK |
| Plan to age | 90 | R-PLAN-TO-90 |
| Child costs end | When the youngest turns 22 | R-RETIRE-SPEND |
| Emergency fund | Months of monthly spend (EMIs are inside spend) by income type and household; table below. Unknown income type or household: the range across what fits | R-EMERGENCY-MONTHS |
| Term cover | Needs method; 20% self share; support until youngest is 25 (10 to 30 years; 20 if unknown); payout earns 7% | R-TERM-NEEDS |
| Health cover | By city tier, family and age; table below | R-HEALTH-SIZE |
| EMIs to take-home | Up to 30% comfortable, 30 to 40% watch, 40 to 50% heavy, above 50% strain | R-FOIR-LEVELS |

**Emergency months** (household: single, dual income, sole earner, single parent)

| Income | Single | Dual income | Sole earner | Single parent |
|---|---|---|---|---|
| Salaried | 3 | 4 | 6 | 9 |
| Variable pay | 6 | 6 | 9 | 12 |
| Self-employed or gig | 9 | 9 | 12 | 12 |

**Health cover suggested** (plus ₹5 lakh from age 45)

| | Metro | Tier 2 | Tier 3 |
|---|---|---|---|
| One person | ₹10 lakh | ₹7.5 lakh | ₹5 lakh |
| Family | ₹30 lakh | ₹20 lakh | ₹10 lakh |

Own base policy: a third of the suggestion to the nearest lakh, between ₹5 lakh and ₹10 lakh, kept even with employer cover (which ends with the job).

## What is never assumed

Monthly spend is everything the home spends, EMIs included, as the chat asks it. Anything from the money check that was not asked or was skipped stays unknown and is said as unknown ("I don't know your term cover yet"); zero is only zero when they say so. In particular:

- No dependants answer: no term estimate. No current cover: a need but no gap.
- No city, or no household and no dependants answer: no health suggestion. No current health cover: a suggestion but no gap.
- No take-home pay: no EMI share and no surplus. Take-home of zero: said plainly, no share.
- No cash answer: no idle or short.
- No household or income type: the emergency fund is the range across the households and income types that fit.

## Formulas

| Id | Formula |
|---|---|
| r | e × equity + (1 - e) × fixed, per band |
| FV monthly | Saving S at each month end, rising by step-up s once a year: sum over y of S × (1 + s)^y × F12 × (1 + r)^(n-1-y), F12 = ((1 + rm)^12 - 1) / rm, rm = (1 + r)^(1/12) - 1 |
| Retirement base | Monthly spend minus EMIs (they end before the stop age unless told otherwise), minus child costs if the youngest will be 22 by the stop age; 8% of it is health |
| Spend in year at age a | 12 × (living × 1.06^(a - age) + health × 1.10^(a - age)), plus 12 × EMIs if EMIs still run at age a |
| Corpus needed at stop age R | Sum over t = 0..(89 - R) of spend(R + t) ÷ product of (1 + r_k) for k < t, where r_k is the low band for k < 5, else the chosen band (all at the 30/70 mix) |
| SIXTY_A, SIXTY_B | Wealth at 60 in today's rupees (÷ 1.06^years), low to high band, without and with the 10% step-up |
| FREEDOM | Smallest age x with wealth at x ≥ corpus needed at x; high band gives the earliest, low band the latest; after 75 shows "after 75" |
| GAP | At the stop age, mid band: gap = need - wealth; extra monthly saving = gap ÷ FV monthly of ₹1 |
| IDLE | Target = months × spend (EMIs inside); with a range of months, short = bottom target - cash, idle = cash - top target, each only if above 0 |
| COVER, term | With dependants (or as sole earner or single parent): PV of 12 × (0.8 × (spend - EMIs) - spouse income) growing at 6% and discounted at 7%, for the support years; plus loans; minus cash and non-retirement savings (EPF, PPF, NPS excluded; if the split is unknown, cash only). Without dependants: loans minus cash. Never below 0. Gap only if current cover is given. Life value check (with income above 0): PV of 12 × (income - 0.2 × (spend - EMIs)) to the stop age |
| COVER, health | Suggested by table when city and family are known; own-base gap and total gap only when the covers are given |
| DEBT | EMIs ÷ take-home, only when take-home is given and above 0 (never estimated); surplus = take-home - spend - saving |
| Hand-off | If closing the gap needs more extra saving a month than the whole monthly spend, or the stop age is 10 years away or less with savings under a year of spend: the person hears a kind hand-off to the host; the figures go to the host's brief |
| Already free | Savings today ≥ corpus needed if work stopped now, at the low band |

## Worked examples

**1. Money parser.** Unchanged: "15k" ₹15,000; "1.5L" ₹1,50,000; "dedh lakh" ₹1,50,000; "18 LPA" ₹1,50,000 a month; "1.5" asks "Did you mean ₹1,500 or ₹1,50,000?".

**2. Blended returns.** Riya taps "about half": low 0.5 × 8 + 0.5 × 6 = **7%**; mid **9%**; high **10.5%**. After stopping (30/70): 6.6%, 8.2%, 9.5%.

**3, 4, 6. Growth checks** (independent of the bands). ₹10,000 a month at 9% for 10 years = **₹18,97,187**; ₹5,00,000 at 9% for 10 years = **₹11,83,682**; ₹10,000 a month rising 10% a year, 9%, 3 years = **₹4,49,181**.

**5. Corpus needed.** Age 30, spend ₹50,000, stop at 60, mid band. Living ₹46,000 grows at 6%, health ₹4,000 at 10%: first-year spend at 60 = **₹40,07,978**. With the first five years at 6.6% and the rest at 8.2%, need = **₹11,10,95,425** (₹1.9 crore in today's rupees). Health inflation and sequence risk add about 40% to a plain estimate.

**7. Riya's Sixty** (26, spend ₹45,000, saving ₹30,000, savings ₹3 lakh, about half in equity). In today's rupees: Sixty A **₹69.8 lakh to ₹1.5 crore** (mid ₹1,09,51,809); with a 10% yearly step-up, **₹2.7 crore to ₹4.6 crore**.

**8. Riya's freedom age and gap.** Freedom **61 to after 75** (mid 70); with step-up **48 to 57**. Mid check: at 70, wealth ₹19,36,88,277 ≥ need ₹18,54,78,421; at 69, ₹17,73,51,980 < ₹18,07,64,294. Her goal of 45: need ₹6,64,76,778, wealth ₹1,87,81,886, gap **₹4,76,94,893** (₹1.6 crore today); closing it takes **₹82,999 a month** more. Retiring at 45 is far harder than version 1 showed.

**9. Arjun's cash and debt** (dual income, salaried, spend ₹1,02,000 of which EMIs ₹42,000, cash ₹8 lakh). 4 months × ₹1,02,000 = **₹4,08,000**; idle **₹3,92,000**. He didn't give his take-home pay, so no EMI share is shown. (Version 2 guessed "sole earner" from his dependants, though his wife works, and estimated his pay: both were assumptions.)

**10. Arjun's cover** (2 dependants, youngest age not given, loans ₹45 lakh, term cover ₹50 lakh, employer health ₹5 lakh, metro). Support 20 years of 12 × 0.8 × (1,02,000 - 42,000) = ₹5,76,000 a year: PV **₹1,05,52,338**; + loans ₹45,00,000 - cash ₹8,00,000 = need **₹1,42,52,338**; gap **₹92,52,338**. Version 1 subtracted all his ₹18 lakh savings; version 2 counts only cash, because the split into EPF and PPF is unknown. Health: suggested ₹30 lakh; own base ₹10 lakh (gap ₹10 lakh); total gap ₹25 lakh, of which ₹20 lakh is above the own base.

**11. Kavita, single parent** (36, Nagpur, 2 children, youngest 6, child costs ₹12,000 of ₹45,000, income ₹60,000). Emergency 9 months: short **₹2,55,000**. Term: 19 years to the youngest's 25th birthday; need **₹74,02,841**, gap ₹49,02,841 against ₹25 lakh cover; life value check ₹1,32,12,459. In retirement her base drops to **₹33,000** as child costs end. Health: ₹20 lakh suggested, own base ₹7 lakh, ₹13 lakh above it.

**12. Vikas and Suresh.** Vikas takes home ₹95,000 but spends ₹93,000 (₹18,000 of it EMIs) and saves ₹15,000: **₹13,000 a month short**. Suresh's ₹70,000 EMIs (inside his ₹1,20,000 spend) are **53.8%** of ₹1,30,000: strain. His EMIs end at 55, before he stops at 60, so retirement spending excludes them (first year at 55: ₹17,29,025).

**13. Rajesh, 57.** Freedom **64 to 69** against his plan of 60; closing the gap of ₹56,59,556 (today's rupees) in three years would take ₹1,66,990 a month, so Hello60 doesn't show him that figure: he hears a kind hand-off to the host, and the figure goes to the host's brief.

**14. Ananya, already free; Tanvi, no dependants.** Ananya's ₹6.5 crore covers the ₹4,36,80,782 needed if she stopped today, even at the low band. Tanvi (dual income, no dependants, variable pay): term need ₹0; emergency 6 months.

*Code: hello60/calc.py. Second implementation: tests/test_independent.py. Run: make test.*
