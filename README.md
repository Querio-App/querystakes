# Query Stakes

A Slack prediction game for data teams. Every question includes a data source and the SQL that defines the answer. Teammates make private picks, and the leaderboard updates when the owner records the query result.

The owner runs the SQL in their own warehouse. Query Stakes needs only Slack credentials.

## Play in Slack

1. Run `/querystakes` and choose yes/no, multiple choice, or numeric.
2. Write the question, name the data source, and paste a query that returns one value matching the answer format. The data source and SQL are visible on the question card and lock when you post.
3. Set the points and when picks close. Pick who should check the result and when they should get a Slack DM. Both default to the author and the pick deadline, respectively. Vercel checks for reminders every 15 minutes.
4. After the deadline, run the posted query and select **Record SQL result** on the question card. Enter the returned value to settle the question.

For example, ask **How many dbt tests will fail in Monday’s CI run?** and choose your analytics warehouse as the source.

```sql
SELECT COUNT(*)
FROM dbt_test_results
WHERE run_id = 'monday-ci'
  AND status = 'fail';
```

Use `/querystakes open` in a channel to see its open bets and jump to their Slack messages. Use `/querystakes leaderboard` to see workspace standings. App admins can use `/querystakes settings` to set the points cap and allowed numeric payout rules. The author or an app admin can settle a question. Numeric questions can award points for the closest guess, any guess within a margin, or exact guesses.

To get help defining the answer, choose a teammate under **Ask someone for SQL help**. They get a private draft and enter the source and query. The author can review the draft and post it in Slack. The source and query lock at that point.

## Install in Slack

On [querystakes.com](https://querystakes.com), choose **Add to Slack**, select your workspace, and approve access. Copy `/invite @Query Stakes` from the success page and run it in the channel where you want to play. Then run `/querystakes`. Use your existing Slack account throughout. If your workspace requires app approval, a Slack admin can approve the installation.

The person who installs Query Stakes can manage its scoring rules. The app asks Slack for `commands` and `chat:write` to handle interactions and post predictions. Query data stays in your warehouse. The service stores the SQL definitions, picks, scores, and an encrypted bot token for each workspace.

## Hosting a copy

Operators can deploy this repository to Vercel and attach a Neon Postgres database. The 15-minute reminder schedule uses Vercel Pro cron. These steps are for the operator of the service. People installing from the hosted site use the Slack flow above.

1. In [Slack API Apps](https://api.slack.com/apps), create an app using [`slack-manifest.json`](slack-manifest.json). Replace the sample host in the command URL, interactivity URL, and OAuth redirect URL with the same public HTTPS host.
2. In Vercel, import the repository and attach a Neon database. Set these production environment variables and deploy. Keep the Slack secret values and token encryption key in Vercel’s secret settings.
3. Test **Add to Slack** with your own workspace. For other workspaces, enable distribution under **Manage Distribution** in Slack’s app dashboard.

| Variable | Value |
| --- | --- |
| `PUBLIC_BASE_URL` | The canonical HTTPS origin for the install flow, such as `https://querystakes.com`. |
| `DATABASE_URL` | Neon’s pooled Postgres URL. |
| `SLACK_CLIENT_ID` | The Slack app’s **Client ID**. |
| `SLACK_CLIENT_SECRET` | The Slack app’s **Client Secret**. |
| `SLACK_SIGNING_SECRET` | The Slack app’s **Signing Secret**. |
| `CRON_SECRET` | A random secret for Vercel’s reminder requests. |
| `INSTALLATION_ENCRYPTION_KEY` | A Fernet key generated once for encrypting stored bot tokens. Run `uv run python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'` to generate it. |

Query Stakes creates its own tables. Questions, picks, and scores are scoped to the Slack workspace and survive deployments. For an existing Socket Mode app, set both HTTP request URLs and disable Socket Mode. The backend also accepts the original `/datapicks` command.

## Try the scoring locally

Run `python3 demo.py`. Try `pick 2 lee 3`, `pick 2 sam 5`, `close`, then `settle 2 4` to see both players earn points for tied closest guesses.

## License

[MIT](LICENSE)
