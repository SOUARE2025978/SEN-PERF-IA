from .utils import get_active_membership
from services.analytics.alerts import visible_alerts
from .preferences import PALETTES, preferences_for

def active_company(request):
    membership=get_active_membership(request)
    config = preferences_for(request.user)
    if not membership: return {'active_company':None,'active_membership':None,'company_memberships':[],'user_preferences':config,'nuancier':PALETTES,'unread_notifications':0}
    try:
        from services.analytics.alerts import ensure_alerts
        ensure_alerts(membership.company)
    except Exception:
        pass
    name=getattr(request.resolver_match,'url_name','')
    show=name in {'sales','sales_ledger','finance','customers','products','stocks','scores','reports',
                  'anomalies','simulator','alerts','recommendations','objectives','predictions','diagnostic'}
    import ollama_bridge
    return {'local_ai':ollama_bridge.status(),'period_days':request.period_days,'period_start':request.period_start,'period_end':request.period_end,
            'show_period':show,'active_company':membership.company,'active_membership':membership,
            'company_memberships':request.user.memberships.filter(is_active=True).select_related('company'),
            'user_preferences':config,'nuancier':PALETTES,
            'unread_notifications':visible_alerts(membership.company,membership.role).filter(is_read=False,resolved=False).count()}
