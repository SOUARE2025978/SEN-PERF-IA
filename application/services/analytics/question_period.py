import calendar
import re
from datetime import date, timedelta


MONTHS = 'janvier fevrier mars avril mai juin juillet aout septembre octobre novembre decembre'.split()
DAY = timedelta(days=1)


def question_period(q, today, default_days=30):
    """Dates inclusives. Les mois nommés sont des mois civils."""
    month_names = '|'.join(MONTHS)
    pattern = (r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4}|"
               r"\d{1,2}(?:er)?\s+(?:" + month_names + r")\s+\d{4})\b")
    date_tokens = list(re.finditer(pattern, q))
    if date_tokens:
        def parse(token):
            value = token.group()
            if '/' in value:
                day, month, year = map(int, value.split('/'))
                return date(year, month, day)
            if '-' in value:
                return date.fromisoformat(value)
            day, month, year = value.split()
            return date(int(year), MONTHS.index(month) + 1, int(day.removesuffix('er')))
        if len(date_tokens) > 2:
            raise ValueError
        start, end = parse(date_tokens[0]), parse(date_tokens[-1])
        if len(date_tokens) == 1:
            prefix = q[:date_tokens[0].start()]
            if re.search(r'\bdepuis(?:\s+le)?\s*$', prefix):
                end = today
            elif (re.search(r'\b(?:entre|depuis|jusqu)\b', prefix)
                  or re.match(r'\s+au\b', q[date_tokens[0].end():])):
                raise ValueError
        if start > end or end > today or start.year < 1900:
            raise ValueError
        return start, end
    if len(re.findall(r'\b(?:' + month_names + r')\b', q)) > 1:
        raise ValueError
    if re.search(r'\b\d{1,2}(?:er)?\s+(?:' + month_names + r')\b', q):
        raise ValueError
    month = re.search(r'\b(' + '|'.join(MONTHS) + r')(?:\s+(\d{4}))?\b', q)
    first = today.replace(day=1)
    if month:
        number = MONTHS.index(month[1]) + 1
        year = int(month[2]) if month[2] else today.year - (number > today.month)
        start = date(year, number, 1)
        if start > today or year < 1900:
            raise ValueError
        if re.search(r'\bdepuis(?:\s+le\s+mois\s+de)?\s*$', q[:month.start()]):
            return start, today
        return start, min(today, start.replace(day=calendar.monthrange(year, number)[1]))
    if 'mois dernier' in q or 'mois precedent' in q:
        end = first - DAY
        return end.replace(day=1), end
    if 'ce mois' in q:
        return first, today
    monday = today - today.weekday() * DAY
    if 'semaine derniere' in q or 'semaine passee' in q:
        return monday - 7*DAY, monday - DAY
    if 'cette semaine' in q:
        return monday, today
    if 'avant-hier' in q:
        return today - 2*DAY, today - 2*DAY
    if 'hier' in q.split():
        return today - DAY, today - DAY
    if 'aujourd' in q:
        return today, today
    if re.search(r'\b(?:ce trimestre|trimestre en cours|trimestre dernier|dernier trimestre|trimestre precedent)\b', q):
        first = date(today.year, 3 * ((today.month-1) // 3) + 1, 1)
        if re.search(r'\b(?:dernier|precedent)\b', q):
            last = first - DAY
            return last.replace(month=last.month - 2, day=1), last
        return first, today
    single_day = re.search(r'\bil y a (\d+) jours?\b', q)
    if single_day:
        day = today - int(single_day[1]) * DAY
        if day.year < 1900:
            raise ValueError
        return day, day
    if 'cette annee' in q:
        return date(today.year, 1, 1), today
    year = re.search(r'\b(20\d{2})\b', q)
    if year:
        y = int(year[1])
        if y > today.year:
            raise ValueError
        return date(y, 1, 1), min(today, date(y, 12, 31))
    rolling = re.search(r'\b(\d+)\s+(?:derniers?\s+)?jours?\b', q)
    days = int(rolling[1]) if rolling else (90 if 'trimestre' in q or '3 mois' in q else default_days)
    if not 1 <= days <= 3660:
        raise ValueError
    if not rolling and re.search(r'\b(?:\d+ (?:mois|semaines?|ans?)|depuis|dernier trimestre|trimestre dernier)\b', q) and '3 mois' not in q:
        raise ValueError
    return today - (days - 1) * DAY, today
