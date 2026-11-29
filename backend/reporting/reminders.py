from datetime import datetime, time, timedelta

from django.utils import timezone

DEFAULT_SUBJECT_TEMPLATE = "周报提醒 · {year} 年第 {week} 周"
DEFAULT_BODY_TEMPLATE = "{name}，你好！\n\n你本周的周报仍待提交，请在 {deadline} 前完成。\n提交周报：{link}\n"


def scheduled_time(week_start, config):
    day = week_start + timedelta(days=config["weekday"] - 1)
    return timezone.make_aware(datetime.combine(day, time.fromisoformat(config["time"])))


def _render_template(template: str, variables: dict[str, str]) -> str:
    result = template
    for key, val in variables.items():
        result = result.replace("{" + key + "}", val)
    return result


def reminder_message(period, name, site_url, config=None):
    deadline = timezone.localtime(period.deadline).strftime("%m 月 %d 日 %H:%M")
    link = site_url.rstrip("/") + "/reports/current"
    variables = {
        "name": str(name),
        "year": str(period.iso_year),
        "week": str(period.iso_week),
        "deadline": deadline,
        "link": link,
    }
    subject_tpl = ((config or {}).get("subject_template") or "").strip() or DEFAULT_SUBJECT_TEMPLATE
    body_tpl = ((config or {}).get("body_template") or "").strip() or DEFAULT_BODY_TEMPLATE
    subject = _render_template(subject_tpl, variables).replace("\r", " ").replace("\n", " ").strip()
    body = _render_template(body_tpl, variables)
    if not body.endswith("\n"):
        body += "\n"
    return subject, body
