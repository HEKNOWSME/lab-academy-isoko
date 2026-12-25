"""
A budget with three alarms (Lab 10 of the course), in the pretend cloud: moto_server -H 127.0.0.1 -p 8300

    python budget.py                            make the budget, read it back, and ask the November bill when each alarm rings

It has no filter on tags: a budget that sees only what has a tag misses exactly the things that nobody planned.
bill_2026-11.csv comes with the downloaded lesson. The pretend cloud keeps the budget, but it never sends a mail.
"""
import csv
from collections import Counter

from cloud import client

ACCOUNT, NAME = "123456789012", "isoko-everything"
budgets = client("budgets")


def alarm(kind, percent):
    return {"Notification": {"NotificationType": kind, "ComparisonOperator": "GREATER_THAN", "Threshold": percent, "ThresholdType": "PERCENTAGE"},
            "Subscribers": [{"SubscriptionType": "EMAIL", "Address": "union@example.com"}]}


if NAME in [b["BudgetName"] for b in budgets.describe_budgets(AccountId=ACCOUNT).get("Budgets", [])]:
    budgets.delete_budget(AccountId=ACCOUNT, BudgetName=NAME)
budgets.create_budget(
    AccountId=ACCOUNT, Budget={"BudgetName": NAME, "BudgetLimit": {"Amount": "50", "Unit": "USD"}, "TimeUnit": "MONTHLY", "BudgetType": "COST"},
    NotificationsWithSubscribers=[alarm("ACTUAL", 25), alarm("ACTUAL", 80), alarm("FORECASTED", 100)])

days = Counter()
with open("bill_2026-11.csv", encoding="utf-8") as f:
    for line in csv.DictReader(f):
        days[int(line["ChargePeriodStart"][8:])] += float(line["BilledCost"])
limit = float(budgets.describe_budget(AccountId=ACCOUNT, BudgetName=NAME)["Budget"]["BudgetLimit"]["Amount"])
print(f"budget {NAME}: {limit:.0f} dollars a month")
for rule in budgets.describe_notifications_for_budget(AccountId=ACCOUNT, BudgetName=NAME)["Notifications"]:
    spent, day_of = 0, None
    for day, cost in days.items():
        spent += cost
        value = spent if rule["NotificationType"] == "ACTUAL" else spent / day * 30        # our own simple forecast
        if value > limit * rule["Threshold"] / 100:
            day_of = day
            break
    words = f"rings on day {day_of}, with {spent:.2f} dollars on the bill" if day_of else "never rings"
    print(f"  {rule['NotificationType'].lower():<11}{rule['Threshold']:>5.0f} %   {words}")
