# AI-assistance review log

This project was built with Claude Code. This file records real problems in the AI-written output that were
caught during the build, and how each was fixed. Add your own entries when you find more.

## 1. Unrealistic growth in the generated data (caught by reading the KPI output)
- **What the AI produced:** `generate_data.py` placed each order at a random date between signup and the as-of date.
- **Symptom:** the dashboard finding said MRR was **+563% year on year**, and new orders rose steeply every month.
- **Cause:** orders were spread uniformly over a window that grows with time, so the business appeared to ramp up
  artificially. This is a generator flaw, not a SQL bug (SQL and the independent check agreed with each other).
- **Fix:** first order within 30 days of signup, repeat orders afterwards. YoY MRR growth became +103%.
- **Lesson:** a validated query can still report an implausible business. Check results against plausibility, not only against another calculation.

## 2. On-time delivery implausibly low (42%)
- **What the AI produced:** delivery-delay parameters that made most orders late.
- **Symptom:** company-wide on-time delivery of 42.5%, Delhi 25.9%.
- **Fix:** shifted the delay distribution. Now 87.2% overall, Delhi 76.4%. The city ranking is a deliberate property of the generator.

## 3. A circular validation test
- **What the AI produced:** a check `raw rows = clean rows + excluded rows` where "excluded" was computed as `raw - clean`. It can never fail.
- **Fix:** replaced with a comparison of the SQL clean row count against an independently derived Python count.

## Design decisions worth being able to explain
- Negative payment amounts are **excluded and reported**, not converted with `ABS()`: a sign flip cannot be proven from the data.
- Collection rate is computed on **matured** months only. Otherwise the latest month always looks bad simply because invoices are still within the payment window.
- Churn is defined as non-renewal at `end_date` because no renewal records exist in the data.
