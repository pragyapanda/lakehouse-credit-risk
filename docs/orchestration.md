# Orchestration: how the job runs, and why

The pipeline runs as one Lakeflow Job, defined in `databricks.yml` and deployed with Databricks Asset Bundles. This page explains the shape of the job and the product decisions behind it.

```
file lands in /Volumes/.../landing
        │  (file arrival trigger)
        ▼
setup ─► bronze ─► silver ─► quality_gate ─► gate_passed?
         (retries)                              │
                                   false ◄──────┴──────► true
                                     │                     │
                               quality_alert             gold
                            (log + fail + email)           │
                                                 ┌─────────┴─────────┐
                                          country_review       ml_late_payment
                                     (for each of 6 markets,
                                        2 at a time)
```

## Who this is for

Two people care about this job. The **credit analyst** opens the dashboard on Monday and needs numbers they can trust. The **data owner** gets paged when something breaks and needs to know what broke, fast. Every choice below is about one of them.

## Decisions

### Start on file arrival, not on a schedule

The supplier sends its extract when its own month-end closes, which drifts by a day or two. A fixed schedule either runs too early on old data or wastes a run. A file arrival trigger on the landing volume starts the job when the data is actually there. It waits five minutes after the last change, so a half-copied file does not start a run, and allows at most one start per fifteen minutes.

In the `dev` target the trigger is paused automatically, so deploying from a laptop never fires a real run.

### Route bad batches instead of failing them

The first version failed the silver task when more than 5% of invoices were quarantined. That protected gold, but the data owner only saw "silver failed" and had to dig into logs to learn why.

Now silver only fails on broken invariants (duplicate keys, payments without invoices). How much of the batch was quarantined is a judgement call, so a separate `quality_gate` task measures it per table and publishes a task value. A condition task reads that value:

- **pass:** continue to gold as normal.
- **fail:** run `quality_alert`, which writes the reason to `ops_quality_alerts` and then fails on purpose, so the failure email names the table and the rate.

Gold is not rebuilt on a bad batch, so the analyst keeps seeing last week's good numbers rather than a half-broken refresh. The threshold is a bundle variable, so a market with messier data can get its own limit without a code change.

### Fan out per country with for-each

Each market has its own credit team. A for-each task runs `country_review` once per country, two at a time, and each run replaces only its own country's row. If Poland fails, the other five markets still get their review, and only Poland is retried. One loop task is easier to read in the run view than six copies of the same task.

### Retries only where they help

Bronze reads files that may still be settling, so it retries twice, two minutes apart. Silver and gold are deterministic: retrying the same input gives the same failure, so they do not retry and fail fast instead.

### Tell people before it is a problem

The job emails the owner on failure, and also when a run passes 30 minutes, which is about three times a normal run. A slow run is usually the first sign of a data volume change, and it is cheaper to hear about it before the run times out at one hour.

### One definition, two environments

`dev` and `prod` share the same job definition. Prod changes the schema and the alert address, and lives in a shared workspace path. CI checks the bundle on every pull request (`scripts/validate_bundle.py` against the CLI's JSON schema, plus the pytest suite), and only `main` is deployed to prod.

## What I would measure if this were a product

| Question | Metric |
| --- | --- |
| Do runs start when data arrives? | Minutes from file landing to run start |
| Do bad batches stay out of gold? | Share of failed gates that reached gold (target zero) |
| Can the owner act on an alert? | Time from failure email to fix, and how often the email alone was enough |
| Is the job getting slower? | Run duration trend against the 30 minute warning |

## Not done here

This repo is not deployed to a live workspace by the build. The bundle is checked against the official schema offline, and the logic behind every task is covered by local tests. A real deployment would add `run_as` for a service principal and job permissions in the `prod` target.
