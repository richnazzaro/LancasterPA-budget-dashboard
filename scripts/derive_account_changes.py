"""Drafter for mapping/account_changes.csv (scripts/derive.py protocol).

Source: the books' printed line items (line_items_<book>.csv, the budget reader's output), one row per department
account and printed column, plus each book's YAML (`years`, `book_year`, `source_doc`). Nothing here names a
government, year, fund, department, account code or file.

A row says: from `first_book` on, the older accounts print no money and `to_account` carries it instead, so the site
compares both years as one combined line. Two ways the books show that, and a row needs one of them:

  restated   two consecutive books print the same year. An account has money in the older book's column for that
             year and none in the newer book's column, and in every department where it had money one account's
             amount for that year rose by exactly that account's amount. The newer book restates the year, so the
             arithmetic is printed twice and must agree to the dollar.

  retired    the newer book's own year. An account has money in the older book's own-year column and none anywhere
             in the newer book's own-year column; the accounts that disappear that way are taken together by the
             leading digits of their code (siblings that differ only in the last digit, the book's object group). One
             surviving sibling must cover their combined money: it rises in every department they were budgeted in,
             by at least their total. Only when exactly one sibling covers the whole group is the group drafted; two
             candidates, or a group only partly explained, are left to a person (the books re-cut codes as well as
             merge them, and a guess would put a false merge on the site).

A restated row wins over a retired row for the same key. Every department the accounts print in is covered, so the
row's `department_scope` is the whole government. `evidence` is the arithmetic, from the printed columns.

Reads data/processed/** and config only. A cell it cannot fill is "".
"""
from __future__ import annotations

import csv
from collections import defaultdict

import govconfig

CLAIMS = "mapping/account_changes.csv"
KEY = ("first_book", "to_account")
COLUMNS = ["first_book", "department_scope", "from_accounts", "to_account", "to_name", "evidence"]

YEAR_PREFIX = "budget_"          # a printed column of line_items_<book>.csv: budget_<year>
EXPENDITURE = "expense"          # the side the account codes belong to (revenue lines carry fund-level codes)
ALL_DEPARTMENTS = "all"          # department_scope when the merge covers every department the accounts print in
SIBLING_DIGITS = 1               # object-group siblings: account codes equal but for their last digit


def applies(gov) -> bool:
    """A government that keeps a merge table: a fold between books is a decision a person has made once, and the
    file's columns are that table's."""
    return gov.path(CLAIMS).exists()


def _books(gov) -> list[dict]:
    """The government's books that have printed line items, oldest first: their year columns, rows and document."""
    out = []
    for stem, cfg in govconfig.load_books(gov.id).items():
        path = gov.processed / f"line_items_{stem}.csv"
        if not path.exists():
            continue
        with path.open(newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            fields = reader.fieldnames or []
            if not {"department_code", "account", "side"} <= set(fields):
                continue
            columns = [c for c in fields if c.startswith(YEAR_PREFIX)]
            rows = [r for r in reader if r.get("side") == EXPENDITURE]
        years = sorted(int(c[len(YEAR_PREFIX):]) for c in columns if c[len(YEAR_PREFIX):].isdigit())
        if len(years) < 2 or not rows:
            continue
        for r in rows:
            r["_doc"] = cfg["source_doc"]
        out.append({"doc": cfg["source_doc"], "book_year": int(cfg.get("book_year") or years[-1]),
                    "years": years, "rows": rows})
    # One book year printed as several files (a report per section) is one book here: pairing its files with each
    # other would read one file's accounts as dropped by the next.
    by_year = defaultdict(list)
    for b in sorted(out, key=lambda b: (b["book_year"], b["doc"])):
        by_year[b["book_year"]].append(b)
    return [parts[0] if len(parts) == 1 else
            {"doc": None, "docs": [b["doc"] for b in parts], "book_year": year,
             "years": sorted(set().union(*(b["years"] for b in parts))), "rows": [r for b in parts for r in b["rows"]]}
            for year, parts in sorted(by_year.items())]


def _name(book: dict) -> str:
    """How the evidence names a book: its file, or a book year's files joined."""
    return book["doc"] or " and ".join(book["docs"])


def _first_book(newer: dict, account: str) -> str:
    """The file a merge is first printed in: the book, or, for a book year printed as several files, the file that
    carries most of the surviving account's money in its own year."""
    if newer["doc"]:
        return newer["doc"]
    year = newer["years"][-1]
    money = defaultdict(float)
    for r in newer["rows"]:
        if (r.get("account") or "").strip() == account:
            money[r["_doc"]] += _money(r.get(YEAR_PREFIX + str(year)))
    return max(sorted(money), key=lambda d: money[d]) if money else newer["docs"][0]


def _money(text) -> float:
    text = (text or "").strip()
    return float(text) if text else 0.0


def _cents(v: float) -> int:
    """Money as printed is dollars and cents: compare whole cents, so a float sum cannot miss a cent."""
    return int(round(v * 100))


def _column(book: dict, year: int) -> tuple[dict, dict, dict]:
    """One printed column: ({(department, account): amount}, {account: {department: amount}},
    {(account, printed name): amount}). Amounts add up over funds; a department's accounts are what the row is
    about, and the books print the same object codes in every fund."""
    by_dept, by_account, by_name = defaultdict(float), defaultdict(lambda: defaultdict(float)), defaultdict(float)
    for r in book["rows"]:
        dept, acct = (r.get("department_code") or "").strip(), (r.get("account") or "").strip()
        if not dept or not acct:
            continue
        amount = _money(r.get(YEAR_PREFIX + str(year)))
        by_dept[(dept, acct)] += amount
        by_account[acct][dept] += amount
        by_name[(acct, (r.get("account_name") or "").strip())] += amount
    return dict(by_dept), {a: dict(d) for a, d in by_account.items()}, dict(by_name)


def _printed_name(names: dict, account: str) -> str:
    """The name the book prints for an account: the one on the most money (a book may print two spellings)."""
    got = {name: amount for (acct, name), amount in names.items() if acct == account and name}
    return max(sorted(got), key=lambda n: got[n]) if got else ""


def _count(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _amount(v: float) -> str:
    return f"{int(round(v)):,}"


def _restated(older: dict, newer: dict) -> list[dict]:
    """Rows the newer book proves by restating a year it shares with the older book (exact, department by
    department)."""
    rows = []
    for year in sorted(set(older["years"]) & set(newer["years"])):
        before, by_account, _names = _column(older, year)
        after, _after_by_account, after_names = _column(newer, year)
        after_by_dept = defaultdict(dict)
        for (dept, acct), value in after.items():
            after_by_dept[dept][acct] = value
        gone = sorted({acct for (_dept, acct), amount in before.items() if amount and not after.get((_dept, acct))})
        for acct in gone:
            depts = {d for d, amount in by_account.get(acct, {}).items() if amount}
            if not depts:
                continue
            hit = defaultdict(set)
            for dept in depts:
                amount = by_account[acct][dept]
                for other_acct, value in after_by_dept.get(dept, {}).items():
                    if other_acct == acct:
                        continue
                    if _cents(value) - _cents(before.get((dept, other_acct), 0.0)) == _cents(amount):
                        hit[other_acct].add(dept)
            full = sorted(a for a, seen in hit.items() if seen >= depts)
            if len(full) != 1:
                continue
            to = full[0]
            total = sum(by_account[acct].get(d, 0.0) for d in depts)
            evidence = (f"{year} column: {acct} " +
                        " + ".join(f"{d} {_amount(by_account[acct][d])}" for d in sorted(depts)) +
                        f" = {_amount(total)} in {_count(len(depts), 'department')}; "
                        f"{_name(newer)} prints no {acct} there and {to} is {_amount(total)} higher in the same "
                        f"{_count(len(depts), 'department')}.")
            rows.append({"first_book": _first_book(newer, to), "department_scope": ALL_DEPARTMENTS, "from_accounts": acct,
                         "to_account": to, "to_name": _printed_name(after_names, to), "evidence": evidence})
    return rows


def _retired(older: dict, newer: dict) -> list[dict]:
    """Rows for account groups the newer book stops budgeting in its own year and folds into one surviving sibling."""
    older_year, newer_year = older["years"][-1], newer["years"][-1]
    _before, by_account, _names = _column(older, older_year)
    _after, after_account, after_names = _column(newer, newer_year)
    gone = {a for a, d in by_account.items() if sum(d.values()) > 0 and not sum(after_account.get(a, {}).values())}
    groups = defaultdict(list)
    for acct in gone:
        groups[acct[:-SIBLING_DIGITS]].append(acct)

    rows = []
    for _prefix, accounts in sorted(groups.items()):
        accounts = sorted(accounts)
        total = sum(sum(by_account[a].values()) for a in accounts)
        depts = {d for a in accounts for d, amount in by_account[a].items() if amount}
        kids = {a for a in by_account if a[:-SIBLING_DIGITS] == accounts[0][:-SIBLING_DIGITS]}
        candidates = []
        for survivor in sorted(kids - set(accounts)):
            was, now = by_account.get(survivor, {}), after_account.get(survivor, {})
            if not sum(now.values()) or not sum(was.values()):
                continue
            if not depts <= set(now):
                continue
            if not all(_cents(now[d]) - _cents(was.get(d, 0.0)) > 0 for d in depts):
                continue
            if _cents(sum(now.values())) - _cents(sum(was.values())) < _cents(total):
                continue
            candidates.append(survivor)
        if len(candidates) != 1:
            continue
        to = candidates[0]
        rise = sum(after_account[to].values()) - sum(by_account[to].values())
        evidence = (f"{older_year}: " +
                    " and ".join(f"{a} {_amount(sum(by_account[a].values()))} "
                                 f"({_count(len([d for d, v in by_account[a].items() if v]), 'department')})"
                                 for a in accounts) +
                    f" = {_amount(total)}; {_name(newer)} budgets no {newer_year} money in " +
                    (accounts[0] if len(accounts) == 1 else ", ".join(accounts[:-1]) + " or " + accounts[-1]) +
                    f", and {to} rises {_amount(rise)}.")
        rows.append({"first_book": _first_book(newer, to), "department_scope": ALL_DEPARTMENTS,
                     "from_accounts": ";".join(accounts), "to_account": to,
                     "to_name": _printed_name(after_names, to), "evidence": evidence})
    return rows


def generate(gov) -> list[dict]:
    """One row per merge the books print, a restated row winning over a retired row for the same key."""
    rows = {}
    books = _books(gov)
    for older, newer in zip(books, books[1:]):
        for row in _restated(older, newer) + _retired(older, newer):
            rows.setdefault((row["first_book"], row["to_account"]), row)
    return list(rows.values())
