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

## Deploy to Vercel

Import this repository in Vercel and connect a Neon Postgres database through the Storage tab. The Neon integration adds `DATABASE_URL`. Query Stakes creates its own table on first use. It stores prediction data and the SQL definition, and the question owner executes that SQL in their own warehouse.

Set these production variables, then deploy. Keep the bot token, signing secret, and database URL in Vercel’s encrypted environment settings.

| Variable | Value |
| --- | --- |
| `DATABASE_URL` | Neon’s pooled Postgres URL. |
| `SLACK_BOT_TOKEN` | The **Bot User OAuth Token** (`xoxb-…`) from **OAuth & Permissions**. |
| `SLACK_SIGNING_SECRET` | The **Signing Secret** under **Basic Information → App Credentials**. |
| `SLACK_TEAM_ID` | The ID of the Slack workspace allowed to use the deployment. |
| `QUERY_STAKES_ADMINS` | Optional comma-separated Slack member IDs. |

### Connect Slack

1. At [Slack API Apps](https://api.slack.com/apps), create an app **From a manifest** using [`slack-manifest.json`](slack-manifest.json). Replace both sample URLs with your deployed `/api/slack` URL.
2. Install the app in the target workspace, then set the Slack environment variables in Vercel.
3. Invite **Query Stakes** to a channel and try `/querystakes`.

For an existing Socket Mode installation, update the slash command and Interactivity request URLs, then disable Socket Mode. The backend also accepts the original `/datapicks` command.

Questions, picks, and scores persist in Neon across deployments. The database starts empty for a fresh deployment.

## Try the scoring locally

Run `python3 demo.py`. Try `pick 2 lee 3`, `pick 2 sam 5`, `close`, then `settle 2 4` to see both players earn points for tied closest guesses.

## License

[MIT](LICENSE)
