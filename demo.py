"""Play the Query Stakes scoring loop locally with sample SQL definitions."""

import sys

from game import RULES, Question, leaderboard, parse_number


questions = {
    "1": Question("Will the dbt migration ship by Friday?", "Snowflake · PROD_ANALYTICS",
                  "SELECT count(*) > 0 FROM deploy_log WHERE project = 'dbt' AND run_date <= '2026-12-04'", "yes_no",
                  "ana", "data", 1, 1, options=("Yes", "No")),
    "2": Question("How many dbt tests will fail on Monday?", "Snowflake · PROD_ANALYTICS",
                  "SELECT count(*) FROM dbt_test_results WHERE run_date = '2026-12-07' AND status = 'fail'", "number",
                  "ana", "data", 1, 2, rule="closest"),
    "3": Question("Which source will miss its freshness SLA first?", "Snowflake · PROD_ANALYTICS",
                  "SELECT source_name FROM freshness_failures ORDER BY failed_at, source_name LIMIT 1", "choice",
                  "ana", "data", 1, 3, options=("Stripe", "Salesforce", "Product events")),
}


def read_answer(question, text):
    if question.kind == "number":
        return parse_number(text)
    for index, option in enumerate(question.options):
        if text.casefold() == option.casefold():
            return index
    raise ValueError("Enter one of the listed choices.")


def main():
    now, notice = 0, "Try `pick 2 lee 3`, `pick 2 sam 5`, `close`, then `settle 2 4`."
    while True:
        if sys.stdout.isatty():
            print("\033[2J\033[H", end="")
        print("QUERY STAKES · LOCAL DEMO\n")
        for key, question in questions.items():
            if question.result is not None:
                status = f"Result: {question.answer_text(question.result)}"
            else:
                status = "Closed" if now >= question.closes_at else "Open"
            choices = ", ".join(question.options) or RULES[question.rule]
            print(f"{key}. {question.title}\n   {status} · {question.points} pt per winner · {choices}\n"
                  f"   {question.source}\n   {question.sql}")
        scores = ", ".join(f"{user} {points}" for user, points in leaderboard(questions.values()))
        print(f"\nWorkspace leaderboard · {scores or 'No points awarded yet.'}\n\n{notice}")
        try:
            command, *args = input("[pick ID NAME ANSWER] [close] [settle ID ANSWER] [quit] > ").split(maxsplit=1)
        except (EOFError, KeyboardInterrupt):
            break
        except ValueError:
            continue
        if command == "quit":
            break
        try:
            if command == "close":
                now = 1
                notice = "Deadline reached. The author can run each query and record its result."
            elif command == "pick":
                key, user, answer = args[0].split(maxsplit=2)
                question = questions[key]
                question.pick(user, read_answer(question, answer), now)
                notice = f"Pick saved for {user}."
            elif command == "settle":
                key, answer = args[0].split(maxsplit=1)
                question = questions[key]
                question.settle("ana", False, read_answer(question, answer), now)
                notice = "SQL result recorded. The leaderboard has been updated."
            else:
                notice = "Choose pick, close, settle or quit."
        except (IndexError, KeyError):
            notice = "Choose a question ID from 1–3 and include an answer."
        except ValueError as error:
            notice = str(error)


if __name__ == "__main__":
    main()
