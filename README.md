# Query Stakes

A Slack prediction game for data teams. Every question includes a data source and the SQL that defines the answer. Teammates make private picks, and the leaderboard updates when the owner records the query result.

The owner runs the SQL in their own warehouse. Query Stakes needs only Slack credentials.

## Play in Slack

1. Run `/querystakes` and choose yes/no, multiple choice, or numeric.
2. Write the question, name the data source, and paste the SQL. Use a query that returns one value matching the answer format.
3. Set the deadline and points. Teammates can change their picks until the deadline.
4. After the deadline, run the posted query and select **Record SQL result** on the question card. Enter the returned value to settle the question.

For example, ask **How many dbt tests will fail in Monday’s CI run?** and choose your analytics warehouse as the source.

```sql
SELECT COUNT(*)
FROM dbt_test_results
WHERE run_id = 'monday-ci'
  AND status = 'fail';
```

Use `/querystakes leaderboard` to see workspace standings. App admins can use `/querystakes settings` to set the points cap and allowed numeric payout rules. The author or an app admin can settle a question. Numeric questions can award points for the closest guess, any guess within a margin, or exact guesses.

## Run your own Slack app

You’ll need Python 3.10 or newer, [uv](https://docs.astral.sh/uv/), and permission to install an app in your Slack workspace.

1. At [Slack API Apps](https://api.slack.com/apps), create an app **From a manifest** using [`slack-manifest.json`](slack-manifest.json), then install it in your workspace.
2. Copy the **Bot User OAuth Token** (`xoxb-…`) from **OAuth & Permissions**. Under **Basic Information → App-Level Tokens**, generate an app token (`xapp-…`) with the `connections:write` scope.
3. Copy [`.env.example`](.env.example) to `.env` and fill in the two tokens. Optionally set `QUERY_STAKES_ADMINS` to a comma-separated list of Slack member IDs.
4. Start the bot and invite it to a Slack channel.

```sh
uv run --env-file .env --script app.py
```

The bot connects to Slack over Socket Mode. It stores questions and scores in memory, so restarting the process resets them.

## Try the scoring locally

Run `python3 demo.py`. Try `pick 2 lee 3`, `pick 2 sam 5`, `close`, then `settle 2 4` to see both players earn points for tied closest guesses.

## License

[MIT](LICENSE)
