import math
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from service.llmService import LLMService
from utils.amountUtil import parse_amount

IST = timezone(timedelta(hours=5, minutes=30))

ESSENTIAL_CATEGORIES = {"Groceries", "Bills", "Health"}
COMMUTE_KEYWORDS = [
    "rapido", "uber", "ola", "metro", "bmtc", "bus", "train", "irctc", "indian railway",
    "petrol", "fuel", "hpcl", "bpcl", "iocl", "indian oil", "parking", "fastag",
]
ESSENTIAL_FOOD_KEYWORDS = [
    "canteen", "tiffin", "mess", "office", "cafeteria", "meals", "meal box", "lunchbox",
    "home kitchen", "paratha", "thali",
]
DISCRETIONARY_MERCHANT_KEYWORDS = [
    "zomato", "swiggy", "dominos", "pizza", "kfc", "mcdonald", "burger king", "starbucks",
    "cafe", "coffee", "barbeque", "pub", "brewery", "bar ", "movie", "pvr", "inox", "bookmyshow",
    "netflix", "spotify", "prime video", "hotstar", "amazon", "flipkart", "myntra", "ajio", "nykaa",
]


def _num(value, default=0.0) -> float:
    parsed = parse_amount(value)
    return float(parsed) if parsed is not None else float(default)


def _round(value: float) -> float:
    return round(float(value), 2)


def _parse_date_str(value) -> Optional[date]:
    if not value:
        return None
    text = str(value).strip()[:10]
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        return None


def _parse_created_at(value) -> Optional[datetime]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        # epoch millis vs seconds
        ms = value if value > 1e11 else value * 1000
        return datetime.fromtimestamp(ms / 1000.0, tz=timezone.utc).astimezone(IST)
    text = str(value).strip()
    try:
        normalized = text.replace("Z", "+00:00")
        dt = datetime.fromisoformat(normalized)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=IST)
        return dt.astimezone(IST)
    except ValueError:
        return None


def next_birthday(birthday_str: Optional[str], today: date) -> Optional[date]:
    if not birthday_str:
        return None
    parts = str(birthday_str).strip().split("-")
    try:
        if len(parts) == 2:
            month, day = int(parts[0]), int(parts[1])
        elif len(parts) == 3:
            month, day = int(parts[1]), int(parts[2])
        else:
            return None
        candidate = date(today.year, month, day)
        if candidate <= today:
            candidate = date(today.year + 1, month, day)
        return candidate
    except ValueError:
        return None


def add_months(d: date, months: int) -> date:
    month_index = d.month - 1 + months
    year = d.year + month_index // 12
    month = month_index % 12 + 1
    # clamp day
    next_month_first = date(year + (1 if month == 12 else 0), 1 if month == 12 else month + 1, 1)
    last_day = (next_month_first - timedelta(days=1)).day
    return date(year, month, min(d.day, last_day))


def classify_expense(exp: Dict[str, Any]) -> str:
    category = str(exp.get("category") or "Other")
    merchant = str(exp.get("merchant") or "").lower()
    dt = _parse_created_at(exp.get("created_at"))

    if any(k in merchant for k in COMMUTE_KEYWORDS):
        return "essential"
    if category in ESSENTIAL_CATEGORIES:
        return "essential"
    if category == "Food":
        if any(k in merchant for k in ESSENTIAL_FOOD_KEYWORDS):
            return "essential"
        if any(k in merchant for k in DISCRETIONARY_MERCHANT_KEYWORDS):
            return "discretionary"
        # Weekday daytime food is typically office lunch; evening / weekend dining is discretionary
        if dt is not None and dt.weekday() < 5 and 10 <= dt.hour <= 16:
            return "essential"
        return "discretionary"
    if category == "Travel":
        # Non-commute travel (flights, outstation cabs) treated as lifestyle
        return "discretionary"
    if category in ("Shopping", "Entertainment"):
        return "discretionary"
    if category == "Transfer":
        return "transfer"
    return "discretionary"


class PlannerService:
    def __init__(self):
        self.llmService = LLMService()

    def resolve_target_date(self, profile: Dict[str, Any], today: date) -> Tuple[date, str]:
        explicit = _parse_date_str(profile.get("target_date"))
        if explicit and explicit > today:
            return explicit, explicit.isoformat()

        desc = str(profile.get("target_description") or "").lower()
        birthday = _parse_date_str(profile.get("birthday")) or profile.get("birthday")
        if "birthday" in desc or (not profile.get("target_date") and profile.get("birthday") and profile.get("goal_amount")):
            if "birthday" in desc or not explicit:
                nb = next_birthday(str(birthday) if birthday else None, today)
                if nb:
                    return nb, nb.isoformat()

        if "6 month" in desc or "six month" in desc:
            t = add_months(today, 6)
            return t, t.isoformat()
        if "2 year" in desc:
            t = add_months(today, 24)
            return t, t.isoformat()

        # Default: 12 months from today
        t = add_months(today, 12)
        return t, t.isoformat()

    def build_plan(self, profile: Dict[str, Any], expenses: List[Dict[str, Any]]) -> Dict[str, Any]:
        now = datetime.now(IST)
        today = now.date()

        income = _num(profile.get("monthly_income"))
        rent = _num(profile.get("rent_amount"))
        family = _num(profile.get("family_support_amount"))
        other_fixed = _num(profile.get("other_fixed_amount"))
        fixed_total = rent + family + other_fixed
        disposable = max(0.0, income - fixed_total)

        goal_name = (profile.get("goal_name") or "your goal").strip() or "your goal"
        goal_amount = _num(profile.get("goal_amount"))

        target_date, target_iso = self.resolve_target_date(profile, today)
        days_left = max(1, (target_date - today).days)
        months_left_exact = max(1.0, days_left / 30.44)
        months_left_int = max(1, math.ceil(months_left_exact))

        goal_monthly_required = (goal_amount / months_left_exact) if goal_amount > 0 else 0.0
        goal_feasible = goal_monthly_required <= disposable
        # If the raw goal would starve everyday spending, still give a realistic 40% savings plan for budgets
        planned_monthly_savings = goal_monthly_required if goal_feasible else (disposable * 0.40 if goal_amount > 0 else disposable * 0.20)
        monthly_spend_budget = max(0.0, disposable - planned_monthly_savings)

        # Months in current month
        next_month_first = date(today.year + (1 if today.month == 12 else 0), 1 if today.month == 12 else today.month + 1, 1)
        days_in_month = (next_month_first - date(today.year, today.month, 1)).days
        days_remaining_in_month = days_in_month - today.day + 1
        daily_budget = monthly_spend_budget / days_in_month if monthly_spend_budget > 0 else 0.0
        weekly_budget = daily_budget * 7

        # Current month spend + historical analysis
        month_key = f"{today.year:04d}-{today.month:02d}"
        debit_expenses = []
        for e in (expenses or []):
            t_type = str(e.get("transaction_type") or "debit").lower()
            if t_type == "credit":
                continue
            amt = _num(e.get("amount"), 0.0)
            if amt <= 0:
                continue
            item = dict(e)
            item["_amount"] = amt
            item["_dt"] = _parse_created_at(e.get("created_at")) or now
            item["_kind"] = classify_expense(e)
            debit_expenses.append(item)

        # Last 30 days window for realistic monthly baseline
        window_start = now - timedelta(days=30)
        last30 = [e for e in debit_expenses if e["_dt"] >= window_start]
        month_expenses = [e for e in debit_expenses if e["_dt"].strftime("%Y-%m") == month_key]

        total_30d = sum(e["_amount"] for e in last30) or sum(e["_amount"] for e in debit_expenses)
        essential_30d = sum(e["_amount"] for e in last30 if e["_kind"] == "essential")
        discretionary_30d = sum(e["_amount"] for e in last30 if e["_kind"] == "discretionary")

        # Per-occurrence & monthly commute / food breakdown (detects e.g. Rapido 200, office food 150)
        merchant_totals: Dict[str, Dict[str, Any]] = {}
        cat_totals: Dict[str, float] = defaultdict(float)
        daily_totals: Dict[str, float] = defaultdict(float)
        weekend_spend = 0.0
        weekend_days_seen = set()
        weekday_spend = 0.0
        weekday_days_seen = set()

        source_list = last30 if last30 else debit_expenses
        for e in source_list:
            m = (e.get("merchant") or "Other").strip()
            key = m.lower()
            entry = merchant_totals.setdefault(key, {"merchant": m, "total": 0.0, "count": 0, "kind": e["_kind"], "category": e.get("category") or "Other"})
            entry["total"] += e["_amount"]
            entry["count"] += 1
            cat_totals[str(e.get("category") or "Other")] += e["_amount"]

            day_key = e["_dt"].strftime("%Y-%m-%d")
            daily_totals[day_key] += e["_amount"]
            if e["_dt"].weekday() >= 5:
                weekend_spend += e["_amount"]
                weekend_days_seen.add(day_key)
            else:
                weekday_spend += e["_amount"]
                weekday_days_seen.add(day_key)

        for m in merchant_totals.values():
            m["avg_per_transaction"] = _round(m["total"] / max(1, m["count"]))
            m["total"] = _round(m["total"])

        all_merchants_ranked = sorted(merchant_totals.values(), key=lambda x: x["total"], reverse=True)
        top_merchants = all_merchants_ranked[:6]

        protected_essentials = [
            {
                "merchant": m["merchant"],
                "monthly_total": m["total"],
                "avg_per_transaction": m.get("avg_per_transaction", _round(m["total"] / max(1, m["count"]))),
                "transactions": m["count"],
                "category": m["category"],
            }
            for m in all_merchants_ranked
            if m["kind"] == "essential"
        ][:5]

        # Weekend average per weekend day (over ~4 weeks) vs weekday average
        observed_days = max(1, (now - min((e["_dt"] for e in source_list), default=now)).days + 1) if source_list else 30
        scale_factor = 30.0 / max(7.0, min(30.0, float(observed_days))) if source_list else 1.0
        # Simpler robust averages: spend per weekend day that had spend, or total weekend / 8.6 weekend days per month
        weekend_days_count = len(weekend_days_seen)
        avg_weekend_active_day = (weekend_spend / weekend_days_count) if weekend_days_count else 0.0
        est_weekend_days_per_month = 8.6
        monthly_weekend_spend_est = (weekend_spend / max(1.0, (observed_days / 30.4))) if observed_days >= 7 else weekend_spend

        cat_monthly = []
        for cat, total in sorted(cat_totals.items(), key=lambda kv: kv[1], reverse=True):
            monthly_avg = total * (30.0 / max(7.0, min(30.0, float(observed_days)))) if observed_days < 25 else total
            share = (total / total_30d * 100) if total_30d > 0 else 0
            cat_monthly.append({
                "category": cat,
                "monthly_avg": _round(monthly_avg),
                "share_pct": round(share, 1),
            })

        current_month_spend = _round(sum(e["_amount"] for e in month_expenses))
        goal_shortfall = max(0.0, goal_monthly_required - disposable)

        # Discretionary-only per-category totals so Rapido/office-lunch essentials are NEVER trimmed via category caps
        disc_cat_totals: Dict[str, float] = defaultdict(float)
        ess_cat_totals: Dict[str, float] = defaultdict(float)
        for e in source_list:
            cat = str(e.get("category") or "Other")
            if e["_kind"] == "essential":
                ess_cat_totals[cat] += e["_amount"]
            elif e["_kind"] == "discretionary":
                disc_cat_totals[cat] += e["_amount"]

        scale = (30.0 / max(7.0, min(30.0, float(observed_days)))) if observed_days < 25 else 1.0
        suggested_limits = []
        limit_cap_pool = monthly_spend_budget if monthly_spend_budget > 0 else disposable
        disc_cats = [
            (cat, total * scale)
            for cat, total in sorted(disc_cat_totals.items(), key=lambda kv: kv[1], reverse=True)
            if cat in ("Food", "Shopping", "Entertainment", "Other", "Travel") and total > 0
        ]
        disc_total_avg = sum(avg for _, avg in disc_cats)

        for cat, avg in disc_cats:
            avg = _round(avg)
            if limit_cap_pool > 0 and disc_total_avg > limit_cap_pool * 0.65 and disc_total_avg > 0:
                target_budget = limit_cap_pool * 0.65 * (avg / disc_total_avg)
                suggested = min(avg, target_budget * 1.05)
            else:
                suggested = avg * 0.85
            suggested = max(min(avg, 500.0), round(suggested / 50.0) * 50.0) if avg > 0 else 0
            ess_in_cat = ess_cat_totals.get(cat, 0) * scale
            reason = "Trim weekend dining, delivery orders & impulse spends"
            if ess_in_cat > 0:
                reason = f"Excludes protected essentials (~Rs {int(ess_in_cat)}/mo kept safe); trim only extras"
            suggested_limits.append({
                "category": cat,
                "monthly_limit": float(suggested),
                "current_monthly_avg": avg,
                "reason": reason,
            })

        for cat, total in sorted(ess_cat_totals.items(), key=lambda kv: kv[1], reverse=True):
            if cat not in [s["category"] for s in suggested_limits] and total > 0:
                protected_avg = _round(total * scale)
                suggested_limits.append({
                    "category": cat,
                    "monthly_limit": protected_avg,
                    "current_monthly_avg": protected_avg,
                    "reason": "Protected essentials (commute / office meals / bills) - keep as needed",
                })

        context = {
            "today": today.isoformat(),
            "currency": "INR",
            "monthly_income": _round(income),
            "fixed_commitments": {"rent": _round(rent), "family_support": _round(family), "other_fixed": _round(other_fixed), "total": _round(fixed_total)},
            "disposable_after_fixed": _round(disposable),
            "goal": {
                "name": goal_name,
                "cost": _round(goal_amount),
                "target_date": target_iso,
                "months_left": months_left_int,
                "monthly_required_savings": _round(goal_monthly_required),
                "planned_monthly_savings": _round(planned_monthly_savings),
                "is_feasible": goal_feasible,
                "monthly_shortfall": _round(goal_shortfall),
            },
            "monthly_spend_budget": _round(monthly_spend_budget),
            "daily_budget": _round(daily_budget),
            "weekly_budget": _round(weekly_budget),
            "days_remaining_in_month": days_remaining_in_month,
            "spend_snapshot": {
                "current_month_spent_so_far": current_month_spend,
                "avg_monthly_essential": _round(essential_30d),
                "avg_monthly_discretionary": _round(discretionary_30d),
                "avg_spend_on_active_weekend_days": _round(avg_weekend_active_day),
                "estimated_monthly_weekend_spend": _round(monthly_weekend_spend_est),
                "protected_essential_merchants": protected_essentials,
                "top_categories": cat_monthly[:5],
                "top_merchants": top_merchants[:5],
            },
            "computed_category_limits": suggested_limits[:7],
        }

        ai_data = None
        ai_error = None
        try:
            advice = self.llmService.runFinancialAdvice(context)
            ai_data = advice.model_dump() if hasattr(advice, "model_dump") else dict(advice)
        except Exception as exc:  # rate limits, network, schema errors -> deterministic fallback
            ai_error = str(exc)[:200]
            print(f"FinancialAdvice Groq call failed, using fallback: {ai_error}", flush=True)

        fallback = self._fallback_advice(context)
        if goal_amount > 0 and not goal_feasible:
            fallback["monthly_budget_advice"] = (
                f"Your dream goal of Rs {int(goal_amount):,} by {target_iso} needs Rs {int(goal_monthly_required):,}/month, which is more than your Rs {int(disposable):,} disposable income. "
                f"A realistic starting plan is to save Rs {int(planned_monthly_savings):,}/month (40% of what's left) and keep Rs {int(monthly_spend_budget):,} ({int(daily_budget)}/day) for monthly spending. "
                f"To hit the full goal on time, extend the target date to around {add_months(today, max(1, math.ceil(goal_amount / max(1.0, planned_monthly_savings)))).isoformat()} or lower the goal budget."
            )
        summary = (ai_data or {}).get("summary") or fallback["summary"]
        monthly_budget_advice = (ai_data or {}).get("monthly_budget_advice") or fallback["monthly_budget_advice"]
        if not ai_data and goal_amount > 0 and not goal_feasible:
            monthly_budget_advice = fallback["monthly_budget_advice"]
        suggestions = (ai_data or {}).get("suggestions") or fallback["suggestions"]
        weekend_tips = (ai_data or {}).get("weekend_tips") or fallback["weekend_tips"]
        llm_limits = (ai_data or {}).get("category_limits") or []

        # Merge AI reasons into computed limits while keeping numbers sane (cap at spend budget)
        final_limits = suggested_limits
        if llm_limits:
            reason_map = {str(x.get("category", "")).lower(): x.get("reason") for x in llm_limits if isinstance(x, dict)}
            limit_map = {str(x.get("category", "")).lower(): x.get("monthly_limit") for x in llm_limits if isinstance(x, dict)}
            for item in final_limits:
                key = item["category"].lower()
                if reason_map.get(key):
                    item["reason"] = reason_map[key]
                # Only accept LLM limit if reasonable (not more than 25% above current avg and within budget)
                llm_lim = limit_map.get(key)
                if isinstance(llm_lim, (int, float)) and llm_lim > 0:
                    upper = item["current_monthly_avg"] * 1.25 if item["current_monthly_avg"] > 0 else llm_lim
                    capped = min(llm_lim, max(upper, item["monthly_limit"]))
                    item["monthly_limit"] = _round(capped)

        return {
            "currency": "INR",
            "generated_on": today.isoformat(),
            "monthly_income": _round(income),
            "rent": _round(rent),
            "family_support": _round(family),
            "other_fixed": _round(other_fixed),
            "fixed_total": _round(fixed_total),
            "disposable_income": _round(disposable),
            "monthly_spend_budget": _round(monthly_spend_budget),
            "daily_budget": _round(daily_budget),
            "weekly_budget": _round(weekly_budget),
            "days_in_month": days_in_month,
            "day_of_month": today.day,
            "days_remaining_in_month": days_remaining_in_month,
            "goal": {
                "name": goal_name if goal_amount > 0 else None,
                "amount": _round(goal_amount),
                "target_date": target_iso,
                "days_left": days_left,
                "months_left": months_left_int,
                "monthly_required": _round(goal_monthly_required),
                "feasible": goal_feasible,
                "monthly_shortfall": _round(goal_shortfall),
                "planned_monthly_savings": _round(planned_monthly_savings),
            },
            "spend_snapshot": {
                "current_month_spent": current_month_spend,
                "monthly_avg_total": _round(essential_30d + discretionary_30d),
                "monthly_avg_essential": _round(essential_30d),
                "monthly_avg_discretionary": _round(discretionary_30d),
                "avg_spend_on_active_weekend_days": _round(avg_weekend_active_day),
                "estimated_monthly_weekend_spend": _round(monthly_weekend_spend_est),
                "protected_essentials": protected_essentials,
                "top_categories": cat_monthly[:5],
                "top_merchants": top_merchants[:5],
            },
            "category_limits": final_limits,
            "summary": summary,
            "monthly_budget_advice": monthly_budget_advice,
            "suggestions": suggestions,
            "weekend_tips": weekend_tips,
            "ai_powered": ai_data is not None,
            "ai_note": None if ai_data is not None else "Showing smart rule-based plan (AI coach temporarily unavailable).",
        }

    def _fallback_advice(self, ctx: Dict[str, Any]) -> Dict[str, Any]:
        income = ctx["monthly_income"]
        fixed = ctx["fixed_commitments"]["total"]
        disposable = ctx["disposable_after_fixed"]
        spend_budget = ctx["monthly_spend_budget"]
        daily = ctx["daily_budget"]
        goal = ctx["goal"]
        goal_monthly = goal.get("monthly_required_savings", goal.get("monthly_required", 0)) or 0
        snap = ctx["spend_snapshot"]
        currency = "Rs. "

        if goal["cost"] > 0:
            summary = (
                f"After {currency}{int(fixed):,} in fixed commitments, you have {currency}{int(disposable):,} left from your "
                f"{currency}{int(income):,} income. To buy {goal['name']} ({currency}{int(goal['cost']):,}) by {goal['target_date']} "
                f"({goal['months_left']} months), you need to save {currency}{int(goal_monthly):,} every month."
            )
        else:
            summary = (
                f"After {currency}{int(fixed):,} in fixed commitments, you have {currency}{int(disposable):,} left each month. "
                f"Keeping daily spending around {currency}{int(daily):,} helps you stay consistent and build savings."
            )

        if not goal["is_feasible"] and goal["cost"] > 0:
            monthly_budget_advice = (
                f"Your goal needs {currency}{int(goal_monthly):,}/month but only {currency}{int(disposable):,} remains after fixed costs. "
                f"Either extend your target date, reduce the goal budget, or review fixed commitments."
            )
        else:
            monthly_budget_advice = (
                f"Use a 3-bucket split: {currency}{int(fixed):,} fixed commitments, {currency}{int(goal_monthly):,} goal savings set aside "
                f"on salary day, and {currency}{int(spend_budget):,} ({currency}{int(daily):,}/day) for all flexible monthly spending."
            )

        disc_avg = snap.get("avg_monthly_discretionary", snap.get("monthly_avg_discretionary", 0)) or 0
        ess_avg = snap.get("avg_monthly_essential", snap.get("monthly_avg_essential", 0)) or 0
        suggestions = [
            f"Protect essentials first: keep {currency}{int(ess_avg):,}/month aside for groceries, bills, commute and weekday meals - do not cut these.",
            f"Cap discretionary categories at around {currency}{int(max(500, min(spend_budget * 0.5, disc_avg * 0.85))):,}/month combined instead of cutting essentials.",
            "Transfer your goal savings to a separate savings account or RD on the day salary arrives so it is never accidentally spent.",
            f"Set a hard daily alert at {currency}{int(daily):,}; if you cross it one day, keep the next day under {currency}{int(daily * 0.5):,}.",
            "Review subscriptions and auto-debits once a month and pause anything unused for 30 days.",
        ]
        if disc_avg > spend_budget * 0.5 and spend_budget > 0:
            suggestions.insert(1, f"Your flexible/discretionary spending (~{currency}{int(disc_avg):,}/mo) is higher than your goal-friendly budget - trimming 20% here alone saves ~{currency}{int(disc_avg * 0.2):,}/month.")

        wknd = snap["avg_spend_on_active_weekend_days"]
        weekend_tips = [
            f"Give yourself a weekend cap of {currency}{int(weekly_cap := max(500.0, daily * 4.5)):,} for both Saturday and Sunday combined.",
            "Cook one weekend meal at home instead of ordering in - swapping just 2 restaurant orders a weekend can save Rs. 1,200-2,000/month.",
            "Choose free/low-cost weekend plans (walk, park, home movie night, visiting friends) at least one weekend in two.",
            "Use metro/bus or shared rides for weekend outings instead of multiple private cab hops.",
        ]
        if wknd > 0:
            weekend_tips[0] = f"You currently spend about {currency}{int(wknd):,} on days you go out on weekends - target {currency}{int(min(wknd * 0.7, weekly_cap)):,} per weekend day (20-30% lower) without cancelling plans entirely."

        return {
            "summary": summary,
            "monthly_budget_advice": monthly_budget_advice,
            "suggestions": suggestions[:5],
            "weekend_tips": weekend_tips[:4],
        }
