"""Monthly cost and usage email for this app (EventBridge schedule -> this function -> SNS topic).

Costs come from Cost Explorer, filtered on the app=<APP_TAG> cost allocation tag (about $0.01 per request).
"""
import datetime as dt
import os

import boto3

import db
import storage

APP_TAG = os.environ.get("APP_TAG", "rbncompare")
TOPIC = os.environ.get("ALERT_TOPIC_ARN", "")
BUDGET = os.environ.get("APP_BUDGET_USD", "20")
SITE = os.environ.get("SITE_URL", "")


def costs(start, end):
    ce = boto3.client("ce", region_name="us-east-1")
    r = ce.get_cost_and_usage(TimePeriod={"Start": start.isoformat(), "End": end.isoformat()}, Granularity="MONTHLY",
                              Metrics=["UnblendedCost"], Filter={"Tags": {"Key": "app", "Values": [APP_TAG]}},
                              GroupBy=[{"Type": "DIMENSION", "Key": "SERVICE"}])
    rows = []
    for p in r["ResultsByTime"]:
        for g in p["Groups"]:
            rows.append((g["Keys"][0], float(g["Metrics"]["UnblendedCost"]["Amount"])))
    return sorted(rows, key=lambda x: -x[1])


def report(event=None):
    today = dt.date.today()
    first = today.replace(day=1)
    last_first = (first - dt.timedelta(days=1)).replace(day=1)
    lines = [f"rbncompare monthly report ({SITE})", ""]
    for label, s, e in [(f"{last_first:%B %Y}", last_first, first), (f"{first:%B %Y} to date", first, today)]:
        if s >= e:
            continue
        try:
            rows = costs(s, e)
            total = sum(v for _, v in rows)
            lines.append(f"{label}: ${total:.2f} (budget ${BUDGET}/month)")
            lines += [f"    {k}: ${v:.2f}" for k, v in rows if v >= 0.005]
        except Exception as ex:
            lines.append(f"{label}: cost lookup failed ({ex})")
        lines.append("")
    for label, month in [("Last month", f"{last_first:%Y-%m}"), ("This month", f"{first:%Y-%m}")]:
        items = db.query(f"USAGE#{month}", "", limit=50)
        if items:
            lines.append(f"{label} usage: " + ", ".join(f"{i['sk']} {int(i['n'])}" for i in items))
    days = storage.list_prefixes("rbn/parquet/")
    lines += ["", f"RBN days stored: {len(days)}" + (f" ({days[0]} to {days[-1]})" if days else "")]
    text = "\n".join(lines)
    print(text)
    if TOPIC:
        boto3.client("sns").publish(TopicArn=TOPIC, Subject=f"rbncompare report {today:%Y-%m-%d}", Message=text)
    return {"ok": True}
