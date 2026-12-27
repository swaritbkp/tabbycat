# Hello60: formulas and 10 worked examples

For Pankaj to check by hand. Dec 27, 2026. Every number comes from code in hello60/calc.py and hello60/money.py in the starter pack. Every result below is locked by tests/test_worked_examples.py, so this file and the code cannot drift apart. Amounts in rupees, rounded to the rupee.


## Assumptions

| Name | Value | Used for |
|---|---|---|
| Inflation | 6% a year | Spending growth; today's rupees |
| Equity return (low / mid / high) | 9% / 11% / 12% a year | Growth bands |
| Fixed income return (low / mid / high) | 6.5% / 7% / 7.5% a year | EPF, PPF, FD, debt. EPF's 8.25% is treated as upside. |
| Savings mix before stopping work | One tap: "How much of your savings is in mutual funds or shares?" Hardly any 10%, about a quarter 25%, about half 50%, most 75% | Growth before stopping |
| Mix if the question is skipped | 100 minus age, kept between 30% and 70% (age 26: 70%; 34: 66%; 46: 54%) | Fallback |
| Mix after stopping work | 30% equity, 70% fixed income | Corpus needed |
| Plan to age | 90 | Money must last to 90 |
| Path B step-up | Monthly saving rises 10% each year | Second Sixty |
| Freedom age search | From next birthday up to 75 | Beyond 75 shows "after 75" |
| Emergency fund | 6 months of spend plus EMIs | Idle cash |
| Term cover need | With dependants: 15 years of household spend + loans outstanding - savings so far. Without: loans outstanding - savings so far. Never below 0. | Cover check |
| Health cover rule of thumb | ₹10 lakh for a family, ₹5 lakh for one person | Cover check |


## Formulas

| Id | Formula |
|---|---|
| r (blended) | r = e × equity return + (1 - e) × fixed return, per band; e from the one-tap answer, else min(70%, max(30%, 100 - age)) |
| rm (monthly) | rm = (1 + r)^(1/12) - 1 |
| FV lump | W0 × (1 + r)^n |
| FV monthly | Saving S at the end of each month for n years: S × ((1 + rm)^(12n) - 1) / rm. With step-up s: sum over years y = 0..n-1 of S × (1 + s)^y × F12 × (1 + r)^(n-1-y), where F12 = ((1 + rm)^12 - 1) / rm |
| Wealth at age x | FV lump of savings so far + FV monthly of monthly saving, for n = x - age |
| Today's rupees | Amount / 1.06^n |
| Corpus needed at stop age R | P1 = 12 × monthly spend × 1.06^(R - age); rp = blended return after stopping; g = 1.06 / (1 + rp); N = 90 - R; need = P1 × (1 - g^N) / (1 - g). Spending is drawn at the start of each year. |
| SIXTY_A, SIXTY_B | Wealth at 60 in today's rupees, low and high band, without and with the 10% step-up |
| FREEDOM | Smallest age x with wealth at x ≥ corpus needed at x. Range: high band (earliest) to low band (latest) |
| GAP | At the person's own stop age, mid band: gap = need - wealth; extra monthly saving = gap / FV monthly of ₹1 |
| IDLE | Emergency target = 6 × (spend + EMIs); idle = liquid cash - target, if above 0 |
| COVER | Term gap = term need - term cover, if above 0; health flags if own cover is 0 or total is below the rule of thumb |


## Worked examples

**1. Money parser.**

| Typed | Read as | Read back |
|---|---|---|
| 15k | ₹15,000 | So, ₹15,000? |
| 1.5L | ₹1,50,000 | So, ₹1,50,000? |
| dedh lakh | ₹1,50,000 | So, ₹1,50,000? |
| sava lakh | ₹1,25,000 | So, ₹1,25,000? |
| 12,50,000 | ₹12,50,000 | So, ₹12,50,000? |
| 2 cr | ₹2,00,00,000 | So, ₹2,00,00,000? |
| 18 LPA | ₹18,00,000 a year = ₹1,50,000 a month | So, ₹18,00,000 a year? |
| 9 lakh a year | ₹9,00,000 a year = ₹75,000 a month | So, ₹9,00,000 a year? |
| 20-25k | ₹22,500 (midpoint) | Must confirm |
| 1.5 | Not used yet | Did you mean ₹1,500 or ₹1,50,000? |

**2. Savings mix and blended returns.** Riya taps "about half": e = 50%. Low 0.5 × 9 + 0.5 × 6.5 = **7.75%**; mid 0.5 × 11 + 0.5 × 7 = **9%**; high 0.5 × 12 + 0.5 × 7.5 = **9.75%**. If she skips the question at 26: 100 - 26 = 74%, capped to **70%**. Sanjay skipping at 46: **54%**. After stopping work (30/70): 7.25%, 8.2%, 8.85%.

**3. FV of a monthly saving.** ₹10,000 a month, 9%, 10 years. rm = 1.09^(1/12) - 1 = 0.0072073. (1 + rm)^120 = 2.367364 (equal to 1.09^10). Factor = 1.367364 / 0.0072073 = 189.72. FV = **₹18,97,187**.

**4. FV of savings so far.** ₹5,00,000 at 9% for 10 years: 5,00,000 × 2.367364 = **₹11,83,682**.

**5. Corpus needed.** Age 30, spend ₹50,000 a month, stop at 60, mid band. P1 = 12 × 50,000 × 1.06^30 (5.743491) = ₹34,46,095. rp = 8.2%; g = 1.06 / 1.082 = 0.979667; N = 30; g^30 = 0.539956. Factor = 0.460044 / 0.020333 = 22.626. Need = **₹7,79,70,701** (₹7.8 crore), or **₹1.36 crore** in today's rupees (÷ 5.743491).

**6. Step-up.** ₹10,000 a month rising 10% a year, 9%, 3 years. F12 = 0.09 / 0.0072073 = 12.4873. FV = 10,000 × 12.4873 × (1.09² + 1.1 × 1.09 + 1.1²) = 1,24,873 × (1.1881 + 1.199 + 1.21) = 1,24,873 × 3.5971 = **₹4,49,181**.

**7. Riya's Sixty** (age 26, spend ₹45,000, saving ₹30,000, savings ₹3,00,000, mix "about half"). Mid band 9%, 34 years: lump 3,00,000 × 1.09^34 (18.728411) = ₹56,18,523; monthly 30,000 × ((18.728411 - 1) / 0.0072073 = 2,459.78) = ₹7,37,93,322; total ₹7,94,11,845; ÷ 1.06^34 (7.251025) = **₹1,09,51,809** in today's rupees. Shown as ranges: Sixty A **₹82.5 lakh to ₹1.3 crore**; Sixty B with step-up **₹3 crore to ₹4 crore**.

**8. Riya's freedom age and gap.** Freedom age range **58 to 70** (mid 62); with step-up 46 to 51. Check at mid: age 62, wealth ₹9,51,32,167 ≥ need ₹9,46,42,614 (passes); age 61, wealth ₹8,69,33,530 < need ₹9,16,20,555 (fails). Her own goal is 45: P1 = 12 × 45,000 × 1.06^19 (3.025600) = ₹16,33,824; g^45 = 0.396769; factor 29.668; need ₹4,84,72,317. Wealth at 45 = 3,00,000 × 1.09^19 (5.141661) = ₹15,42,498 plus 30,000 × 574.646 = ₹1,72,39,387, total ₹1,87,81,886. Gap **₹2,96,90,431** (₹98.1 lakh today); extra saving to close it = gap / 574.646 = **₹51,667 a month**.

**9. Arjun's idle cash** (spend ₹60,000, EMIs ₹42,000, savings account and FDs ₹8,00,000). Target 6 × 1,02,000 = ₹6,12,000. Idle = 8,00,000 - 6,12,000 = **₹1,88,000**.

**10. Arjun's cover** (two dependants, loans outstanding ₹45,00,000, savings so far ₹18,00,000, term cover ₹50,00,000, health cover only ₹5,00,000 from employer). Term need = 15 × 12 × 60,000 + 45,00,000 - 18,00,000 = **₹1,35,00,000**; gap = **₹85,00,000**. Health flags: only employer cover; total ₹5 lakh below the ₹10 lakh family rule of thumb.

*Code: hello60/money.py, hello60/calc.py, hello60/engine.py (traced tools), hello60/tracing.py (Future AGI traceAI when keys are set). Run: python3 -m pytest -q.*
