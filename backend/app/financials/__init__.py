"""Financial calculations: from tagged facts in SEC filings to standard, comparable metrics.

Everything here is plain, deterministic Python: no network, no database, no web framework. The
same input always gives the same output, which is what makes it testable.

    facts.py       read the SEC's file into typed facts, keeping only trustworthy ones
    periods.py     work out fiscal years and quarters, and which report covers which period
    rules.py       the mapping: which tags stand for which metric
    debt.py        the rule for total debt, which needs the most care
    picks.py       what a rule returns, and helpers the rules share
    statements.py  apply the rules to every period and record where each number came from
    ratios.py      figures calculated from the metrics: growth, margins, EBITDA, free cash flow
    checks.py      look for problems in the result and describe them

The mapping is explained in docs/DATA_MAPPING.md.
"""
