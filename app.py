"""Slack interactions for Query Stakes."""

import logging
import re
from datetime import datetime, timezone
from time import time

from game import FORMATS, RULES, Policy, Question, leaderboard, parse_number
from store import Draft


def plain(text):
    return {"type": "plain_text", "text": text}


def text_block(text):
    return {"type": "section", "text": plain(text)}


def query_blocks(question):
    return [
        text_block(f"Locked SQL · {question.source}"),
        {"type": "rich_text", "elements": [{
            "type": "rich_text_preformatted",
            "elements": [{"type": "text", "text": question.sql}],
        }]},
    ]


def slack_text(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def button(label, action, value):
    return {"type": "button", "text": plain(label), "action_id": action, "value": value}


def actions(*elements):
    return {"type": "actions", "elements": elements}


def option(label, value):
    return {"text": plain(label), "value": value}


def select(options, **fields):
    return {"type": "static_select", "options": options, **fields}


def input_block(key, label, kind="plain_text_input", *, optional=False, hint=None, **fields):
    block = {
        "type": "input", "block_id": key, "label": plain(label), "optional": optional,
        "element": {"type": kind, "action_id": "value", **fields},
    }
    if hint:
        block["hint"] = plain(hint)
    return block


def modal(title, callback, metadata, blocks, submit=None):
    view = {
        "type": "modal", "title": plain(title), "callback_id": callback,
        "private_metadata": metadata, "blocks": blocks,
    }
    if submit:
        view["submit"] = plain(submit)
    return view


def read_field(view, key, field="value"):
    return view["state"]["values"].get(key, {}).get("value", {}).get(field)


def format_picker(channel, policy):
    return modal("New prediction", "format", channel, [actions(*(
        button(label, "format_" + kind, kind) for kind, label in FORMATS.items()
        if kind != "number" or policy.numeric_rules
    ))])


def slack_date(timestamp):
    fallback = datetime.fromtimestamp(timestamp, tz=timezone.utc).strftime("%d %b %Y %H:%M UTC")
    return f"<!date^{timestamp}^{{date_short}} at {{time}}|{fallback}>"


def measurement_fields(question=None):
    defaults = {}
    if question:
        defaults = {key: {"initial_value": getattr(question, key)} for key in ("source", "sql")
                    if getattr(question, key)}
    return [
        input_block("source", "Data source", optional=question is None, max_length=180,
                    placeholder=plain("Snowflake · PROD_ANALYTICS"), **defaults.get("source", {})),
        input_block("sql", "SQL query", optional=question is None, max_length=2000, multiline=True,
                    placeholder=plain("SELECT …"),
                    hint="Return one value. The data source and SQL lock when you post.",
                    **defaults.get("sql", {})),
    ]


def question_form(channel, kind, policy):
    examples = {
        "yes_no": "Will we reach 1,000 sign-ups in launch week?",
        "choice": "Which region will hit its sales target first?",
        "number": "How many sign-ups will we get in launch week?",
    }
    blocks = [
        input_block("title", "Question", max_length=180, placeholder=plain(examples[kind])),
        input_block("helper", "Ask someone for SQL help", "users_select", optional=True,
                    hint="Choose a teammate to start a private draft. Otherwise, enter the source and SQL yourself."),
        *measurement_fields(),
        input_block("deadline", "Picks close", "datetimepicker", initial_date_time=int(time()) + 86400),
        input_block("check_at", "Result check time", "datetimepicker", optional=True,
                    hint="We’ll send a Slack reminder at this time. Defaults to when picks close."),
        input_block("result_owner", "Who should check the result?", "users_select", optional=True,
                    hint="Defaults to you."),
        input_block("points", "Points per winner (1–" + str(policy.max_points) + ")", "number_input",
                    is_decimal_allowed=False, min_value="1", max_value=str(policy.max_points), initial_value="1"),
    ]
    if kind == "choice":
        blocks.append(input_block("choices", "Answer choices (2–5, one per line)", multiline=True,
                                  max_length=360))
    if kind == "number":
        options = [option(RULES[key], key) for key in policy.numeric_rules]
        blocks.append(input_block("rule", "Payout rule", "static_select",
                                  options=options, initial_option=options[0]))
        if "within" in policy.numeric_rules:
            blocks.append(input_block("margin", "Margin in the question’s units (within rule only)",
                                      optional=True, max_length=20))
    return modal("New prediction", "create", f"{channel}:{kind}", blocks, "Continue")


def card(question_id, question):
    payout = f"{question.points} pt per winner"
    if question.rule:
        payout += f" · {RULES[question.rule]}"
    if question.margin is not None:
        payout += f" · ±{format(question.margin, 'f')}"
    timing = [{"type": "mrkdwn", "text": f"Picks close {slack_date(question.closes_at)}"}]
    if question.check_at is not None:
        timing.append({"type": "mrkdwn", "text": f"Results due {slack_date(question.check_at)} · <@{question.runner}>"})
    blocks = [
        {"type": "header", "text": plain(question.title)} if len(question.title) <= 150
        else text_block(question.title),
        *query_blocks(question),
        {"type": "context", "elements": [
            plain(payout), *timing,
        ]},
    ]
    if question.result is not None:
        winners = len(question.winners())
        blocks.append(text_block(f"SQL result: {question.answer_text(question.result)}\n"
                                 f"{winners} of {len(question.picks)} players earned points."))
        return blocks
    if question.kind == "number":
        pick_controls = [button("Enter or change guess", "pick_number", question_id)]
    elif question.kind == "yes_no":
        pick_controls = [button(label, f"pick_{index}", f"{question_id}:{index}")
                         for index, label in enumerate(question.options)]
    else:
        options = [option(label, f"{question_id}:{index}") for index, label in enumerate(question.options)]
        pick_controls = [select(options, action_id="pick_choice", placeholder=plain("Choose your answer"))]
    return [*blocks, actions(*pick_controls, button("Record SQL result", "settle", question_id))]


def settings_form(policy):
    rule_fields = {"options": [option(label, key) for key, label in RULES.items()]}
    if policy.numeric_rules:
        rule_fields["initial_options"] = [option(RULES[key], key) for key in policy.numeric_rules]
    return modal("Scoring settings", "settings", "", [
        input_block("max_points", "Maximum points per winner", "number_input", is_decimal_allowed=False,
                    min_value="1", initial_value=str(policy.max_points)),
        input_block("rules", "Allowed numeric payout rules", "checkboxes", optional=True, **rule_fields),
    ], "Save settings")


def read_question(view, channel, kind, owner, policy, helper=None):
    title, source, sql = ((read_field(view, key) or "").strip() for key in ("title", "source", "sql"))
    deadline = read_field(view, "deadline", "selected_date_time")
    points = int(read_field(view, "points"))
    errors = {}
    if not title:
        errors["title"] = "Enter a question."
    if not source and not helper:
        errors["source"] = "Name the data source you will query."
    if not sql and not helper:
        errors["sql"] = "Enter the SQL query you will use to determine the result."
    if deadline <= time():
        errors["deadline"] = "Pick a time in the future."
    if not 1 <= points <= policy.max_points:
        errors["points"] = f"The current limit is {policy.max_points} points."
    check_at = read_field(view, "check_at", "selected_date_time")
    if check_at is not None and check_at < deadline:
        errors["check_at"] = "Choose a result check time at or after picks close."
    question = Question(title, source, sql, kind, owner, channel, deadline, points,
                        check_at=check_at if check_at is not None else deadline,
                        result_owner=read_field(view, "result_owner", "selected_user"))
    if kind == "yes_no":
        question.options = ("Yes", "No")
    if kind == "choice":
        choices = tuple(line.strip() for line in read_field(view, "choices").splitlines() if line.strip())
        if (not 2 <= len(choices) <= 5 or any(len(choice) > 75 for choice in choices)
                or len({choice.casefold() for choice in choices}) != len(choices)):
            errors["choices"] = "Enter 2–5 distinct choices, up to 75 characters per choice."
        question.options = choices
    if kind == "number":
        question.rule = read_field(view, "rule", "selected_option")["value"]
        if question.rule not in policy.numeric_rules:
            errors["rule"] = "This rule is no longer allowed. Reopen the form to see current rules."
        if question.rule == "within":
            try:
                question.margin = parse_number(read_field(view, "margin") or "")
                if question.margin <= 0:
                    raise ValueError("Enter a margin greater than zero.")
            except ValueError as error:
                errors["margin"] = str(error)
    return question, errors


def create_app(*, signing_secret, database, installations, oauth_settings, defer):
    from slack_bolt import App
    from slack_bolt.authorization import AuthorizeResult
    from slack_bolt.authorization.authorize import CallableAuthorize
    from slack_sdk import WebClient
    from slack_sdk.errors import SlackApiError

    def authorize(context, team_id):
        installation = installations.lookup(team_id) if team_id else None
        if installation is None:
            return None
        bot, admin = installation
        context["query_stakes_admin"] = admin
        return AuthorizeResult(
            enterprise_id=bot.enterprise_id, team_id=team_id, bot_token=bot.bot_token,
            bot_id=bot.bot_id, bot_user_id=bot.bot_user_id, bot_scopes=bot.bot_scopes,
        )

    app = App(
        signing_secret=signing_secret, process_before_response=True,
        authorize=CallableAuthorize(logger=logging.getLogger(__name__), func=authorize),
        oauth_settings=oauth_settings, client=WebClient(timeout=8),
    )

    def show_result(client, question_id, question):
        result = question.answer_text(question.result)
        client.chat_update(channel=question.channel, ts=question.message_ts,
                           text=slack_text(f"Prediction settled. {question.title} SQL result: {result}"),
                           blocks=card(question_id, question))

    def tell(client, channel, user, text):
        text = slack_text(text)
        try:
            client.chat_postEphemeral(channel=channel, user=user, text=text)
        except SlackApiError:
            client.chat_postMessage(channel=user, text=text)

    def show_leaderboard(store, respond):
        standings = leaderboard(store.read().questions.values())
        lines = [f"• <@{member}> · {points} pts" for member, points in standings[:20]]
        title = "Query Stakes leaderboard" + (" · top 20" if len(standings) > 20 else "")
        respond(text=f"*{title}*\n" + ("\n".join(lines) or "No points awarded yet."))

    def show_open(store, channel, respond):
        now = time()
        questions = sorted(
            (question for question in store.read().questions.values()
             if question.channel == channel and question.message_ts
             and question.closes_at > now and question.result is None),
            key=lambda question: question.closes_at,
        )
        lines = []
        for question in questions[:12]:
            message = question.message_ts.replace(".", "")
            link = f"https://app.slack.com/archives/{channel}/p{message}"
            lines.append(f"• <{link}|{slack_text(question.title)}> · closes {slack_date(question.closes_at)}")
        if len(questions) > 12:
            lines.append(f"Showing the next 12 of {len(questions)} by deadline.")
        respond(text="*Open bets in this channel*\n" + ("\n".join(lines) or "No open bets yet."))

    def open_form(store, client, trigger, channel, settings):
        policy = store.read().policy
        view = settings_form(policy) if settings else format_picker(channel, policy)
        client.views_open(trigger_id=trigger, view=view)

    @app.command(re.compile(r"^/(querystakes|datapicks)$"))
    def command(ack, command, client, respond, context):
        store = database.workspace(context.team_id)
        user, channel = command["user_id"], command["channel_id"]
        subcommand = command["text"].strip().lower()
        if subcommand == "open":
            ack()
            defer(show_open, store, channel, respond)
            return
        if subcommand == "leaderboard":
            ack()
            defer(show_leaderboard, store, respond)
            return
        if subcommand == "settings" and user != context["query_stakes_admin"]:
            ack(text="Only a Query Stakes admin can change scoring settings.")
            return
        if subcommand not in ("", "settings"):
            slash_command = command["command"]
            ack(text=f"Use `/invite @Query Stakes` to add the app to this channel.\n"
                     f"`{slash_command}` to start a bet, `{slash_command} open` to list open bets here, "
                     f"or `{slash_command} leaderboard` to see scores.")
            return
        ack()
        defer(open_form, store, client, command["trigger_id"], channel, subcommand == "settings")

    def update_form(store, client, view, kind):
        policy = store.read().policy
        channel = view["private_metadata"]
        if kind == "number" and not policy.numeric_rules:
            replacement = format_picker(channel, policy)
        else:
            replacement = question_form(channel, kind, policy)
        client.views_update(view_id=view["id"], hash=view["hash"], view=replacement)

    @app.action(re.compile(r"^format_"))
    def choose_format(ack, body, action, client, context):
        ack()
        defer(update_form, database.workspace(context.team_id), client, body["view"], action["value"])

    @app.view("settings")
    def save_settings(ack, body, view, context):
        if body["user"]["id"] != context["query_stakes_admin"]:
            ack(response_action="errors", errors={"max_points": "Only an app admin can make changes."})
            return
        maximum = int(read_field(view, "max_points"))
        if maximum < 1:
            ack(response_action="errors", errors={"max_points": "Enter at least one point."})
            return
        flags = read_field(view, "rules", "selected_options") or []
        with database.workspace(context.team_id).edit() as state:
            state.policy = Policy(maximum, tuple(entry["value"] for entry in flags))
        ack()

    def publish_question(store, client, question_id):
        with store.publishing(question_id) as acquired:
            if not acquired:
                return
            question = store.read().questions.get(question_id)
            if question is None or question.message_ts:
                return
            try:
                response = client.chat_postMessage(channel=question.channel, text=question.title, mrkdwn=False,
                                                   unfurl_links=False, unfurl_media=False,
                                                   blocks=card(question_id, question))
            except SlackApiError:
                with store.edit() as state:
                    del state.questions[question_id]
                tell(client, question.channel, question.owner, "Couldn’t post. Invite Query Stakes to this channel and try again.")
                return
            with store.edit() as state:
                state.questions[question_id].message_ts = response["ts"]

    def send_draft(client, recipient, text, question, draft_id, action, label):
        client.chat_postMessage(
            channel=recipient, text=text,
            blocks=[text_block(text), text_block(question.title), actions(button(label, action, draft_id))],
        )

    def request_help(client, question_id, draft):
        question = draft.question
        try:
            send_draft(client, draft.helper, "You’ve been asked to write SQL for this Query Stakes draft.",
                       question, question_id, "draft_sql", "Add source and SQL")
        except SlackApiError:
            tell(client, question.channel, question.owner, "Slack couldn’t deliver the SQL request to that teammate.")
        send_draft(client, question.owner, "Your bet is saved as a private draft.",
                   question, question_id, "draft_review", "Review draft")

    @app.view("create")
    def create_question(ack, body, view, client, context):
        store = database.workspace(context.team_id)
        channel, kind = view["private_metadata"].split(":", 1)
        question_id, user = view["id"], body["user"]["id"]
        helper = read_field(view, "helper", "selected_user")
        draft = None
        with store.edit() as state:
            if question_id in state.drafts:
                ack()
                return
            if question_id not in state.questions:
                question, errors = read_question(view, channel, kind, user, state.policy, helper)
                if errors:
                    ack(response_action="errors", errors=errors)
                    return
                if helper:
                    draft = Draft(question, helper)
                    state.drafts[question_id] = draft
                else:
                    state.questions[question_id] = question
        ack()
        if draft:
            defer(request_help, client, question_id, draft)
        else:
            defer(publish_question, store, client, question_id)

    def open_draft(store, client, body, action):
        draft_id, user = action["value"], body["user"]["id"]
        draft = store.read().drafts.get(draft_id)
        reviewing = action["action_id"] == "draft_review"
        if draft is None or user != (draft.question.owner if reviewing else draft.helper):
            tell(client, body["channel"]["id"], user, "This draft is unavailable to you.")
            return
        question = draft.question
        blocks = [text_block(question.title), *measurement_fields(question)]
        if reviewing:
            blocks.extend([
                input_block("deadline", "Picks close", "datetimepicker", initial_date_time=question.closes_at),
                input_block("check_at", "Result check time", "datetimepicker", optional=True,
                            initial_date_time=question.check_at or question.closes_at),
            ])
        view = modal("Review your bet" if reviewing else "Write the SQL",
                     "post_draft" if reviewing else "save_draft_sql", draft_id, blocks,
                     "Post bet" if reviewing else "Send to author")
        client.views_open(trigger_id=body["trigger_id"], view=view)

    @app.action(re.compile(r"^draft_(sql|review)$"))
    def draft_action(ack, body, action, client, context):
        ack()
        defer(open_draft, database.workspace(context.team_id), client, body, action)

    @app.view(re.compile(r"^(post_draft|save_draft_sql)$"))
    def save_draft(ack, body, view, client, context):
        store = database.workspace(context.team_id)
        draft_id, user = view["private_metadata"], body["user"]["id"]
        posting = view["callback_id"] == "post_draft"
        with store.edit() as state:
            draft = state.drafts.get(draft_id)
            if draft is None or user != (draft.question.owner if posting else draft.helper):
                ack(response_action="errors", errors={"sql": "This draft is unavailable to you."})
                return
            source = (read_field(view, "source") or "").strip()
            sql = (read_field(view, "sql") or "").strip()
            errors = {}
            if not source:
                errors["source"] = "Enter the data source."
            if not sql:
                errors["sql"] = "Enter the SQL query."
            if posting:
                deadline = read_field(view, "deadline", "selected_date_time")
                check_at = read_field(view, "check_at", "selected_date_time") or deadline
                if deadline <= time():
                    errors["deadline"] = "Choose a future close time."
                if check_at < deadline:
                    errors["check_at"] = "Choose a result check time at or after picks close."
            if errors:
                ack(response_action="errors", errors=errors)
                return
            question = draft.question
            question.source, question.sql = source, sql
            if posting:
                question.closes_at, question.check_at = deadline, check_at
                state.questions[draft_id] = question
                del state.drafts[draft_id]
        ack()
        if posting:
            defer(publish_question, store, client, draft_id)
        else:
            defer(send_draft, client, question.owner, "Your teammate supplied the SQL. Review it and post when ready.",
                  question, draft_id, "draft_review", "Review and post")

    def record_choice(store, client, user, channel, value):
        question_id, index = value.split(":", 1)
        with store.edit() as state:
            question = state.questions.get(question_id)
            try:
                if question is None:
                    raise ValueError("This question is no longer available.")
                question.pick(user, int(index), time())
                reply = f"Pick saved: {question.options[int(index)]}. You can change it until the deadline."
            except ValueError as error:
                reply = str(error)
        tell(client, channel, user, reply)

    @app.action(re.compile(r"^(pick_[01]|pick_choice)$"))
    def pick_choice(ack, body, action, client, context):
        ack()
        selected = action.get("selected_option")
        value = selected["value"] if selected else action.get("value")
        if value:
            defer(record_choice, database.workspace(context.team_id), client, body["user"]["id"], body["channel"]["id"], value)

    def answer_form(store, admin, body, action, client):
        question_id, user = action["value"], body["user"]["id"]
        channel = body["channel"]["id"]
        question = store.read().questions.get(question_id)
        if question is None:
            tell(client, channel, user, "This question is no longer available.")
            return
        settling = action["action_id"] == "settle"
        if settling:
            if not question.can_settle(user, user == admin):
                tell(client, channel, user, "The author, assigned result checker, or an app admin can settle this question.")
                return
            if question.result is not None:
                show_result(client, question_id, question)
                return
            if time() < question.closes_at:
                tell(client, channel, user, "You can settle this question after the deadline.")
                return
        elif time() >= question.closes_at or question.result is not None:
            tell(client, channel, user, "Picks are closed for this question.")
            return

        label = "Result from the query" if settling else "Your guess"
        if question.kind == "number":
            prior = question.picks.get(user) if not settling else None
            fields = {"initial_value": format(prior, "f")} if prior is not None else {}
            answer = input_block("answer", label, max_length=20, **fields)
        else:
            answer = input_block("answer", label, "static_select",
                                 options=[option(label, str(i)) for i, label in enumerate(question.options)])
        details = [text_block(question.title)]
        if settling:
            details.extend(query_blocks(question))
            details.append(text_block("Run the SQL on the source above, then record the value it returns."))
        view = modal("Record SQL result" if settling else "Make a prediction",
                     "save_result" if settling else "save_guess", question_id,
                     [*details, answer], "Record result" if settling else "Save guess")
        client.views_open(trigger_id=body["trigger_id"], view=view)

    @app.action(re.compile(r"^(pick_number|settle)$"))
    def open_answer(ack, body, action, client, context):
        ack()
        defer(answer_form, database.workspace(context.team_id), context["query_stakes_admin"], body, action, client)

    def publish_result(client, question_id, user, question):
        try:
            show_result(client, question_id, question)
        except SlackApiError:
            tell(client, question.channel, user, "Result recorded. Click Record SQL result again to refresh the card.")

    @app.view(re.compile(r"^save_(guess|result)$"))
    def save_answer(ack, body, view, client, context):
        store = database.workspace(context.team_id)
        question_id, user = view["private_metadata"], body["user"]["id"]
        settling = view["callback_id"] == "save_result"
        with store.edit() as state:
            question = state.questions.get(question_id)
            try:
                if question is None:
                    raise ValueError("This question is no longer available.")
                if question.kind == "number":
                    answer = parse_number(read_field(view, "answer"))
                else:
                    answer = int(read_field(view, "answer", "selected_option")["value"])
                if settling:
                    question.settle(user, user == context["query_stakes_admin"], answer, time())
                else:
                    question.pick(user, answer, time())
            except ValueError as error:
                ack(response_action="errors", errors={"answer": str(error)})
                return
        ack()
        if settling:
            defer(publish_result, client, question_id, user, question)
        else:
            defer(tell, client, question.channel, user, f"Guess saved: {question.answer_text(answer)}.")

    return app
