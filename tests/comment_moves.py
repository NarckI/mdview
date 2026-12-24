"""Before and after texts for finding commented passages again, used by test_comments.py.

MOVES: (name, text before, text after). Lines that start with ">> " are the passage: in the text before the commented one,
in the text after where the comment has to be. No such line in the text after: the comment must be stale. A comment on the
wrong passage is worse than a stale one, because it is pasted into a prompt without anybody noticing."""

PEOPLE = ("Alice", "Bob", "Carol", "Dave", "Eve")


def review(names, on=None, own=False, status="Status: done", title=None):
    """A section for each name with the same line in it, the one of `on` marked."""
    parts = []
    for name in names:
        parts += ["## " + (title or {}).get(name, name),
                  (">> " + status) if name == on else "Status: done"] + ["About %s." % name] * own
    return "# Review\n\n" + "\n\n".join(parts) + "\n"


def without(name, names=PEOPLE):
    return [n for n in names if n != name]


COMMANDS = """# Steps

## Web

```sh
npm install
npm test
```

## Api

```sh
>> npm install
npm test
```

## Docs

```sh
npm install
npm test
```
"""

TASKS = """# Tasks

- [ ] Set up the project
>> - [ ] Add tests for the parser
- [ ] Write the release notes
- [ ] Tag the release

## Later

- [ ] Tidy up
"""

STEPS = "1. Create the user\n>> 2. Create the database\n3. Create the backup\n4. Start\n"

PLAN = """# Plan

Intro text here.

>> We store the session tokens in the database and delete them after a day.

The server runs on one machine.

## Security

Nothing yet.
"""

TABLE = "| Name | Port |\n|---|---|\n| web | 80 |\n>> | database | 5432 |\n| mail | 25 |\n"

LIST = "# T\n\n- buy milk\n>> - call the bank\n- fix the login bug\n- ship it\n"

SAME = "Same\n\nWords here\n\nEnd\n\n"

MOVES = [
    # the same line in several sections
    *[("section of %s removed" % n, review(PEOPLE, n), review(without(n))) for n in PEOPLE],
    *[("section of %s removed, all with a text of their own" % n, review(PEOPLE, n, True), review(without(n), None, True))
      for n in PEOPLE],
    ("neighbour above removed", review(PEOPLE, "Bob"), review(without("Alice"), "Bob")),
    ("neighbour below removed", review(PEOPLE, "Bob"), review(without("Carol"), "Bob")),
    ("both neighbours removed", review(PEOPLE, "Bob"), review(("Bob", "Dave", "Eve"), "Bob")),
    ("section moved to the end", review(PEOPLE, "Bob"), review(("Alice", "Carol", "Dave", "Eve", "Bob"), "Bob")),
    ("section moved to the top", review(PEOPLE, "Dave"), review(("Dave", "Alice", "Bob", "Carol", "Eve"), "Dave")),
    ("a section added above", review(PEOPLE, "Bob"), review(("Zoe",) + PEOPLE, "Bob")),
    ("a section added between", review(PEOPLE, "Bob"), review(("Alice", "Zoe", "Bob", "Carol", "Dave", "Eve"), "Bob")),
    ("heading renamed", review(PEOPLE, "Bob"), review(PEOPLE, "Bob", title={"Bob": "Robert"})),
    ("the repeated line itself edited", review(PEOPLE, "Bob"), review(PEOPLE, "Bob", status="Status: open")),
    ("another one edited", review(PEOPLE, "Bob"), review(PEOPLE, "Bob").replace("Alice\n\nStatus: done", "Alice\n\nStatus: open")),
    ("only the line removed, not the section", review(PEOPLE, "Bob"), review(PEOPLE).replace("## Bob\n\nStatus: done", "## Bob")),
    ("unchanged", review(PEOPLE, "Bob"), review(PEOPLE, "Bob")),
    # equal blocks with the same line before them
    ("command: its section removed", COMMANDS, COMMANDS.replace("## Api\n\n```sh\n>> npm install\nnpm test\n```\n\n", "")),
    ("command: the section above removed", COMMANDS, COMMANDS.replace("## Web\n\n```sh\nnpm install\nnpm test\n```\n\n", "")),
    ("command edited", COMMANDS, COMMANDS.replace(">> npm install", ">> npm install --omit=dev")),
    ("equal blocks: one of three removed", SAME * 1 + SAME.replace("Words", ">> Words") + SAME, SAME * 2),
    # the same line number as before, but half of what was around it is gone
    ("same line number, other section", "## Bob\n\n>> Status: done\n\n## Carol\n\nStatus: done\n\nEnd\n",
     "## Carol\n\nStatus: done\n\nEnd\n"),
    ("same line number, one side equal", "Intro\n\n- one\n>> - same\n- two\n\nMiddle\n\n- three\n- same\n- two\n",
     "Middle\n\n- three\n- same\n- two\n"),
    # moved unchanged, and something similar is now where it was
    ("task moved, a similar one in its place", TASKS,
     TASKS.replace(">> - [ ] Add tests for the parser", "- [ ] Add tests for the exporter") + ">> - [ ] Add tests for the parser\n"),
    ("paragraph moved, a similar one in its place", PLAN,
     PLAN.replace(">> We store the session tokens in the database and delete them after a day.",
                  "We store the user names in the database and keep them for a year.")
     .replace("Nothing yet.", ">> We store the session tokens in the database and delete them after a day.")),
    # removed, and the next line takes its place
    ("step removed", STEPS, "1. Create the user\n2. Create the backup\n3. Start\n"),
    ("step removed, the others not renumbered", STEPS, STEPS.replace(">> 2. Create the database\n", "")),
    ("last step removed", "1. Create the user\n2. Create the backup\n>> 3. Create the database\n",
     "1. Create the user\n2. Create the backup\n"),
    ("step added above", STEPS, "1. Create the user\n2. Create the network\n>> 3. Create the database\n4. Create the backup\n5. Start\n"),
    ("steps swapped", STEPS, "1. Create the user\n2. Create the backup\n>> 3. Create the database\n4. Start\n"),
    ("step edited", STEPS, STEPS.replace("the database", "the test database")),
    ("task removed", TASKS, TASKS.replace(">> - [ ] Add tests for the parser\n", "")),
    ("table row removed", TABLE, TABLE.replace(">> | database | 5432 |\n", "")),
    # only reformatted
    *[("list: " + name, LIST, LIST.replace(">> - ", ">>" + " " + new).replace("\n- ", "\n" + new))
      for name, new in (("- to *", "* "), ("- to 1.", "1. "), ("- to [ ]", "- [ ] "), ("- to [x]", "- [x] "),
                        ("indented", "    - "))],
    ("very short item", "- buy milk\n- fix the bug\n>> - ship it\n", "- [ ] buy milk\n- [ ] fix the bug\n>> - [ ] ship it\n"),
    ("task ticked", TASKS, TASKS.replace(">> - [ ]", ">> - [x]")),
    ("table column added", TABLE, "| Name | Port | State |\n|---|---|---|\n| web | 80 | up |\n>> | database | 5432 | up |\n"
                                  "| mail | 25 | up |\n"),
    ("table realigned", TABLE, "| Name     | Port |\n|----------|------|\n| web      | 80   |\n>> | database | 5432 |\n"
                               "| mail     | 25   |\n"),
    ("table sorted", TABLE, "| Name | Port |\n|---|---|\n>> | database | 5432 |\n| mail | 25 |\n| web | 80 |\n"),
    ("reformatted, but there twice now", LIST, "# T\n\n* call the bank\n\n## Other\n\n* call the bank\n"),
]


def parse(text):
    """(the text without the marks, first marked line or None, end)"""
    lines = text.split("\n")
    marked = [n for n, line in enumerate(lines) if line.startswith(">> ")]
    plain = "\n".join(line[3:] if line.startswith(">> ") else line for line in lines)
    return (plain, marked[0], marked[-1] + 1) if marked else (plain, None, None)
